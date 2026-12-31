"""Regression tests for the Red-Team Security & Bug Audit (Desktop + Local Portal)."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from core.cloud_client import TubeDeskCloudClient
from core.file_manager import organize_video_bundle, sanitize_filename
from core.job_checkpoint import _safe_stem
from core.log_redact import redact_secrets
from core.net_guard import (
    assert_safe_public_https_url,
    download_capped_bytes,
    is_blocked_ip,
    is_safe_browser_url,
    safe_open_url,
)
from core.path_guard import is_windows_reserved_name, safe_child
from core.updater import (
    UpdateInfo,
    UpdateSecurityError,
    download_and_verify_installer,
    launch_installer,
)
from portal import server as portal_server
from portal.youtube_analytics import YouTubeAnalytics

REPO_ROOT = Path(__file__).resolve().parent.parent
OFFICIAL_EXE_URL = (
    "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/"
    "releases/download/v0.8.1/TubeDesk-Setup-x64.exe"
)


class RedTeamPortalHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(portal_server.app)

    def test_template_has_no_broken_inline_style_or_safe_filter(self) -> None:
        html = (REPO_ROOT / "portal" / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("portal_css", html)
        self.assertNotIn("| safe", html)
        self.assertNotIn("|safe", html)
        self.assertIn('/static/css/portal.css?v={{ asset_v }}', html)
        self.assertIsNone(re.search(r"\bon[a-z]+\s*=", html, flags=re.IGNORECASE))

    def test_portal_js_has_no_inline_handlers_and_escapes_single_quotes(self) -> None:
        js = (REPO_ROOT / "portal" / "static" / "js" / "portal.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bon(?:click|error|load|mouseover|focus|change|submit)\s*=\s*['\"]", js, flags=re.IGNORECASE))
        self.assertNotIn("insertAdjacentHTML", js)
        self.assertNotIn("document.write(", js)
        self.assertIn('.replace(/\'/g, "&#39;")', js)
        self.assertIn("function safeImgUrl(", js)
        self.assertIn('case "open-audit":', js)
        self.assertIn('case "delete-saved-idea":', js)

    def test_dns_rebinding_host_guard(self) -> None:
        # Allowed local hosts
        self.assertTrue(portal_server._is_allowed_local_host("127.0.0.1:8000"))
        self.assertTrue(portal_server._is_allowed_local_host("localhost:8000"))
        self.assertTrue(portal_server._is_allowed_local_host("[::1]:8000"))
        self.assertTrue(portal_server._is_allowed_local_host("testserver", client_host="testclient"))

        # Blocked hosts (including testserver from a real socket client)
        self.assertFalse(portal_server._is_allowed_local_host("testserver", client_host="127.0.0.1"))
        self.assertFalse(portal_server._is_allowed_local_host("evil.com:8000"))
        self.assertFalse(portal_server._is_allowed_local_host("169.254.169.254"))
        self.assertFalse(portal_server._is_allowed_local_host("127.0.0.1@evil.com"))
        self.assertFalse(portal_server._is_allowed_local_host("127.0.0.1:99999"))
        self.assertFalse(portal_server._is_allowed_local_host(""))

        evil_resp = self.client.get("/api/health", headers={"Host": "evil.com:8000"})
        self.assertEqual(evil_resp.status_code, 403)
        self.assertEqual(evil_resp.json().get("code"), "invalid_host")

        meta_resp = self.client.get("/api/health", headers={"Host": "169.254.169.254"})
        self.assertEqual(meta_resp.status_code, 403)

        ok_resp = self.client.get("/api/health", headers={"Host": "127.0.0.1:8000"})
        self.assertEqual(ok_resp.status_code, 200)

    def test_security_headers_present_on_html_api_and_403(self) -> None:
        responses = [
            self.client.get("/"),
            self.client.get("/api/health"),
            self.client.get("/api/health", headers={"Host": "evil.com:8000"}),
        ]
        for resp in responses:
            self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(resp.headers.get("x-frame-options"), "DENY")
            self.assertEqual(resp.headers.get("referrer-policy"), "no-referrer")
            csp = resp.headers.get("content-security-policy") or ""
            self.assertIn("script-src 'self'", csp)
            self.assertNotIn("unsafe-eval", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            self.assertIn("no-store", resp.headers.get("cache-control") or "")

    def test_csrf_and_cors_hardening(self) -> None:
        for hdrs in (
            {"Origin": "https://evil.example"},
            {"Origin": "null"},
            {"Origin": "http://user:pass@127.0.0.1:8000"},
            {"Referer": "https://evil.example/page"},
            {"Sec-Fetch-Site": "cross-site"},
        ):
            resp = self.client.post("/api/ideas/saved", json={"title": "x"}, headers=hdrs)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for {hdrs}")

        bad_id = self.client.delete("/api/ideas/saved/bad$id;rm")
        self.assertEqual(bad_id.status_code, 400)

        # Ensure CORS does not combine wildcard or arbitrary headers with credentials
        server_src = (REPO_ROOT / "portal" / "server.py").read_text(encoding="utf-8")
        self.assertIn("allow_credentials=False", server_src)


class RedTeamDesktopHardeningTests(unittest.TestCase):
    def test_updater_fails_closed_on_missing_sha256_and_invalid_exe(self) -> None:
        called = {"n": 0}

        def handler(_req: httpx.Request) -> httpx.Response:
            called["n"] += 1
            return httpx.Response(200, content=b"MZ" + b"\x00" * 64)

        with tempfile.TemporaryDirectory() as tmp, mock.patch("core.updater.sys.platform", "win32"):
            client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
            try:
                with self.assertRaises(UpdateSecurityError):
                    download_and_verify_installer(
                        UpdateInfo(version="0.8.2", download_url=OFFICIAL_EXE_URL, sha256=""),
                        dest_dir=Path(tmp),
                        client=client,
                    )
            finally:
                client.close()
            self.assertEqual(called["n"], 0)

            bad_exe = Path(tmp) / "fake.exe"
            bad_exe.write_bytes(b"NOT_A_PE_FILE")
            with self.assertRaises(UpdateSecurityError):
                launch_installer(bad_exe)

    def test_path_guard_windows_reserved_and_symlink_protection(self) -> None:
        for reserved in ("CON", "prn", "AUX.txt", "NUL.mp4", "COM1", "com9.json", "LPT1", "lpt9.log"):
            self.assertTrue(is_windows_reserved_name(reserved), reserved)
        self.assertFalse(is_windows_reserved_name("console_guide.mp4"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bad in ("../escape", "sub/file", "sub\\file", "CON", "NUL.txt", "foo\x00bar", "bad.", "a:b"):
                with self.assertRaises(ValueError, msg=f"Should block {bad!r}"):
                    safe_child(root, bad)

            ok = safe_child(root, "valid_file.json")
            self.assertEqual(ok.parent, root.resolve())

            self.assertTrue(sanitize_filename("CON").startswith("Video_"))
            self.assertTrue(sanitize_filename("NUL.mp4").startswith("Video_"))
            self.assertTrue(_safe_stem("COM1.mp4").startswith("video_"))
            self.assertNotIn("\x00", sanitize_filename("abc\x00def"))

            fake_vid = root / "sample.mp4"
            fake_vid.write_bytes(b"video")
            bundle = organize_video_bundle(
                str(fake_vid), "CON", seo_data=None, transcript_data=None, auto_rename=True, auto_export=False
            )
            self.assertTrue(Path(bundle["bundle_dir"]).resolve().is_relative_to(root.resolve()))

            # Test symlink escape guard when OS permits symlink creation
            outside = root.parent / f"{root.name}_outside"
            outside.mkdir(exist_ok=True)
            link = root / "sym_escape"
            try:
                os.symlink(outside, link, target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaises(ValueError):
                    safe_child(root, "sym_escape", "secret.txt")
            finally:
                try:
                    if link.is_symlink():
                        link.unlink()
                    if outside.exists():
                        outside.rmdir()
                except OSError:
                    pass

    def test_net_guard_ssrf_and_browser_url_allowlist(self) -> None:
        self.assertTrue(is_safe_browser_url("https://tubedesk-cloud.vercel.app/auth"))
        self.assertTrue(is_safe_browser_url("http://127.0.0.1:8000"))
        self.assertTrue(is_safe_browser_url("http://localhost:8000/"))
        for bad in (
            "file:///C:/Windows/System32/cmd.exe",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "http://evil.example.com",
            "https://user:pass@example.com",
            "https://example.com\r\nInjected: 1",
        ):
            self.assertFalse(is_safe_browser_url(bad), bad)
            opened: list[str] = []
            self.assertFalse(safe_open_url(bad, opener=opened.append))
            self.assertEqual(opened, [])

        for bad_ip in ("127.0.0.1", "10.0.0.1", "100.64.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "::1", "::ffff:127.0.0.1"):
            self.assertTrue(is_blocked_ip(bad_ip), bad_ip)
        self.assertFalse(is_blocked_ip("8.8.8.8"))

        for bad_url in (
            "http://example.com/a.png",
            "https://169.254.169.254/latest/meta-data/",
            "https://127.0.0.1/secret",
            "https://localhost/secret",
            "https://metadata.google.internal/",
            "https://user:pass@example.com/a.png",
        ):
            with self.assertRaises(ValueError, msg=bad_url):
                assert_safe_public_https_url(bad_url)

        # Capped download rejects oversized payload and bad redirect
        big_client = httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"A" * 2048)),
            follow_redirects=False,
        )
        redir_client = httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(302, headers={"Location": "https://169.254.169.254/meta"})
            ),
            follow_redirects=False,
        )
        try:
            with self.assertRaises(ValueError):
                download_capped_bytes(
                    "https://cdn.example.com/img.png",
                    max_bytes=100,
                    resolve_dns=False,
                    client=big_client,
                )
            with self.assertRaises(ValueError):
                download_capped_bytes(
                    "https://cdn.example.com/img.png",
                    resolve_dns=False,
                    client=redir_client,
                )
        finally:
            big_client.close()
            redir_client.close()

        # Cloud client rejects non-HTTPS remote base_url
        with self.assertRaises(ValueError):
            TubeDeskCloudClient(api_key="td_live_test", base_url="http://evil.example.com")

        # Analytics rejects malicious handle before network call
        ya = YouTubeAnalytics()
        with mock.patch("core.net_guard.download_capped_bytes") as mock_dl:
            info, vids = ya._fetch_live_authentic_data(handle_override="bad/../../handle")
            self.assertFalse(info["connected"])
            self.assertEqual(vids, [])
            mock_dl.assert_not_called()

    def test_log_redaction_covers_tokens_and_session_cookies(self) -> None:
        samples = [
            "gsk_abc123_XYZ789secret",
            "td_live_1234567890abcdef",
            "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz",
            "sk-1234567890abcdefghijklmno",
            "Cookie: td_session=super_secret_session_value; theme=dark",
            "x-api-key: my_private_key_123",
        ]
        for s in samples:
            red = redact_secrets(s)
            self.assertIn("[redacted]", red, s)
            self.assertNotIn("super_secret_session_value", red)
            self.assertNotIn("my_private_key_123", red)


if __name__ == "__main__":
    unittest.main()
