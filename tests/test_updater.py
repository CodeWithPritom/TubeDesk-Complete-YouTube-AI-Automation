"""Unit tests for the secure TubeDesk in-app auto-updater."""

from __future__ import annotations

import hashlib
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import httpx

from core.updater import (
    UpdateCancelledError,
    UpdateInfo,
    UpdateSecurityError,
    check_for_update,
    download_and_verify_installer,
    extract_sha256_from_text,
    is_allowed_redirect_host,
    is_allowed_update_url,
    is_newer_version,
    parse_semver,
    safe_installer_filename,
)

OFFICIAL_EXE_URL = (
    "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/"
    "releases/download/v0.7.2/TubeDesk-Setup-x64.exe"
)
FAKE_PE_BYTES = b"MZ" + b"\x90" * 1022
FAKE_PE_SHA256 = hashlib.sha256(FAKE_PE_BYTES).hexdigest().upper()


class UpdaterUnitTests(unittest.TestCase):
    def test_semver_parsing_and_comparison(self) -> None:
        self.assertEqual(parse_semver("0.7.1"), (0, 7, 1))
        self.assertEqual(parse_semver("v0.7.2"), (0, 7, 2))
        self.assertEqual(parse_semver("V1.2"), (1, 2, 0))
        self.assertEqual(parse_semver("0.8.0-beta.1"), (0, 8, 0))
        self.assertEqual(parse_semver("invalid"), ())

        self.assertTrue(is_newer_version("0.7.2", "0.7.1"))
        self.assertTrue(is_newer_version("v0.8.0", "0.7.9"))
        self.assertTrue(is_newer_version("1.0.0", "0.99.99"))
        self.assertFalse(is_newer_version("0.7.1", "0.7.1"))
        self.assertFalse(is_newer_version("v0.7.1", "0.7.1"))
        self.assertFalse(is_newer_version("0.7.0", "0.7.1"))
        self.assertFalse(is_newer_version("", "0.7.1"))
        self.assertFalse(is_newer_version("not-a-ver", "0.7.1"))

    def test_url_and_redirect_allowlists(self) -> None:
        self.assertTrue(is_allowed_update_url(OFFICIAL_EXE_URL))
        self.assertFalse(is_allowed_update_url(OFFICIAL_EXE_URL.replace("https://", "http://")))
        self.assertFalse(
            is_allowed_update_url(
                "https://github.com/CodeWithPritom/tubedesk-Complete-Automation-/releases/download/v0.7.2/TubeDesk-Setup-x64.exe"
            )
        )
        self.assertFalse(
            is_allowed_update_url(
                "https://evil.example.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/download/v0.7.2/x.exe"
            )
        )
        self.assertFalse(
            is_allowed_update_url(
                "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/latest"
            )
        )
        self.assertFalse(
            is_allowed_update_url(
                "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/download/v0.7.2/../evil.exe"
            )
        )
        self.assertFalse(
            is_allowed_update_url(
                "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/download/v0.7.2/payload.zip"
            )
        )
        self.assertFalse(
            is_allowed_update_url(
                "https://user:pass@github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/download/v0.7.2/a.exe"
            )
        )

        self.assertTrue(is_allowed_redirect_host("https://github.com/foo/bar"))
        self.assertTrue(is_allowed_redirect_host("https://objects.githubusercontent.com/bucket/a.exe"))
        self.assertTrue(is_allowed_redirect_host("https://release-assets.githubusercontent.com/x/a.exe"))
        self.assertFalse(is_allowed_redirect_host("http://objects.githubusercontent.com/bucket/a.exe"))
        self.assertFalse(is_allowed_redirect_host("https://evil.example.com/a.exe"))

    def test_extract_sha256_and_safe_filename(self) -> None:
        h = "ad3204e69f13b1b8d3d0b34bc7379d635b33a46f25db3905a41ffb897e56281b"
        self.assertEqual(extract_sha256_from_text(f"sha256:{h}"), h.upper())
        self.assertEqual(extract_sha256_from_text(f"Installer SHA-256: `{h}`\nEnjoy!"), h.upper())
        self.assertEqual(extract_sha256_from_text(f"Checksum {h}"), h.upper())
        self.assertEqual(extract_sha256_from_text("No checksum here"), "")
        self.assertEqual(safe_installer_filename("v0.7.2"), "TubeDesk-Setup-0.7.2.exe")
        self.assertEqual(safe_installer_filename("../../bad"), "TubeDesk-Setup-bad.exe")

    def test_download_valid_sha256_and_allowed_redirect(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "github.com":
                return httpx.Response(
                    302,
                    headers={"Location": "https://objects.githubusercontent.com/tubedesk/TubeDesk-Setup-x64.exe"},
                )
            self.assertEqual(request.url.host, "objects.githubusercontent.com")
            return httpx.Response(
                200,
                content=FAKE_PE_BYTES,
                headers={"Content-Type": "application/octet-stream", "Content-Length": str(len(FAKE_PE_BYTES))},
            )

        with tempfile.TemporaryDirectory() as tmp, mock.patch(
            "core.updater.sys.platform", "win32"
        ):
            progress_events = []
            client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
            try:
                out = download_and_verify_installer(
                    UpdateInfo(version="0.7.2", download_url=OFFICIAL_EXE_URL, sha256=FAKE_PE_SHA256),
                    dest_dir=Path(tmp),
                    progress_cb=lambda d, t: progress_events.append((d, t)),
                    client=client,
                )
            finally:
                client.close()

            self.assertTrue(out.is_file())
            self.assertEqual(out.read_bytes(), FAKE_PE_BYTES)
            self.assertEqual(list(Path(tmp).glob("*.part")), [])
            self.assertTrue(progress_events)

    def test_download_sha256_mismatch_deletes_temp_file(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                content=FAKE_PE_BYTES,
                headers={"Content-Type": "application/octet-stream"},
            )

        with tempfile.TemporaryDirectory() as tmp, mock.patch(
            "core.updater.sys.platform", "win32"
        ):
            client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
            try:
                with self.assertRaises(UpdateSecurityError):
                    download_and_verify_installer(
                        UpdateInfo(version="0.7.2", download_url=OFFICIAL_EXE_URL, sha256="0" * 64),
                        dest_dir=Path(tmp),
                        client=client,
                    )
            finally:
                client.close()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_download_rejects_untrusted_redirect_html_size_and_cancel(self) -> None:
        # Untrusted redirect host
        bad_redir = httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(302, headers={"Location": "https://evil.example.com/setup.exe"})
            ),
            follow_redirects=False,
        )
        # HTML response disguised as exe
        html_client = httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, content=b"<html>oops</html>", headers={"Content-Type": "text/html"})
            ),
            follow_redirects=False,
        )
        # Valid bytes exceeding cap
        big_client = httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200, content=FAKE_PE_BYTES, headers={"Content-Type": "application/octet-stream"}
                )
            ),
            follow_redirects=False,
        )
        with tempfile.TemporaryDirectory() as tmp, mock.patch(
            "core.updater.sys.platform", "win32"
        ):
            try:
                with self.assertRaises(UpdateSecurityError):
                    download_and_verify_installer(
                        UpdateInfo(version="0.7.2", download_url=OFFICIAL_EXE_URL, sha256=FAKE_PE_SHA256),
                        dest_dir=Path(tmp),
                        client=bad_redir,
                    )
                with self.assertRaises(UpdateSecurityError):
                    download_and_verify_installer(
                        UpdateInfo(version="0.7.2", download_url=OFFICIAL_EXE_URL, sha256=FAKE_PE_SHA256),
                        dest_dir=Path(tmp),
                        client=html_client,
                    )
                with self.assertRaises(UpdateSecurityError):
                    download_and_verify_installer(
                        UpdateInfo(version="0.7.2", download_url=OFFICIAL_EXE_URL, sha256=FAKE_PE_SHA256),
                        dest_dir=Path(tmp),
                        max_bytes=100,
                        client=big_client,
                    )
                ev = threading.Event()
                ev.set()
                with self.assertRaises(UpdateCancelledError):
                    download_and_verify_installer(
                        UpdateInfo(version="0.7.2", download_url=OFFICIAL_EXE_URL, sha256=FAKE_PE_SHA256),
                        dest_dir=Path(tmp),
                        cancel_event=ev,
                        client=big_client,
                    )
            finally:
                bad_redir.close()
                html_client.close()
                big_client.close()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_download_fails_closed_when_sha256_missing(self) -> None:
        called = {"count": 0}

        def handler(_request: httpx.Request) -> httpx.Response:
            called["count"] += 1
            return httpx.Response(200, content=FAKE_PE_BYTES)

        with tempfile.TemporaryDirectory() as tmp:
            client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
            try:
                with self.assertRaises(UpdateSecurityError):
                    download_and_verify_installer(
                        UpdateInfo(version="0.7.2", download_url=OFFICIAL_EXE_URL, sha256=""),
                        dest_dir=Path(tmp),
                        client=client,
                    )
            finally:
                client.close()
            self.assertEqual(called["count"], 0)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_check_for_update_cloud_enrich_fallback_and_skip(self) -> None:
        # 1. Cloud returns version + exe URL without sha256 -> enriches from GitHub
        def enrich_handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "tubedesk-cloud.vercel.app":
                return httpx.Response(
                    200,
                    json={
                        "version": "0.7.2",
                        "download_url": OFFICIAL_EXE_URL,
                        "sha256": "",
                        "release_notes": "",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "tag_name": "v0.7.2",
                    "body": f"Bug fixes.\nSHA-256: `{FAKE_PE_SHA256}`",
                    "assets": [
                        {
                            "name": "TubeDesk-Setup-x64.exe",
                            "browser_download_url": OFFICIAL_EXE_URL,
                            "size": 123456,
                        }
                    ],
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(enrich_handler), follow_redirects=False)
        try:
            info = check_for_update(
                "0.7.1",
                cloud_url="https://tubedesk-cloud.vercel.app",
                skipped_version="",
                client=client,
            )
            self.assertIsNotNone(info)
            assert info is not None
            self.assertEqual(info.version, "0.7.2")
            self.assertEqual(info.sha256, FAKE_PE_SHA256)
            self.assertEqual(info.source, "cloud+github")
            self.assertIn("Bug fixes", info.release_notes)

            # Respects skipped_update_version on auto-check
            skipped = check_for_update(
                "0.7.1",
                cloud_url="https://tubedesk-cloud.vercel.app",
                skipped_version="v0.7.2",
                ignore_skipped=False,
                client=client,
            )
            self.assertIsNone(skipped)

            # Ignores skipped_update_version on manual check
            manual = check_for_update(
                "0.7.1",
                cloud_url="https://tubedesk-cloud.vercel.app",
                skipped_version="v0.7.2",
                ignore_skipped=True,
                client=client,
            )
            self.assertIsNotNone(manual)
        finally:
            client.close()

        # 2. Cloud down (500) -> falls back cleanly to GitHub Releases API
        def fallback_handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "tubedesk-cloud.vercel.app":
                return httpx.Response(500)
            return httpx.Response(
                200,
                json={
                    "tag_name": "v0.8.0",
                    "body": "Major update",
                    "assets": [
                        {
                            "name": "TubeDesk-Setup-x64.exe",
                            "browser_download_url": OFFICIAL_EXE_URL.replace("v0.7.2", "v0.8.0"),
                            "digest": f"sha256:{FAKE_PE_SHA256.lower()}",
                        }
                    ],
                },
            )

        fb_client = httpx.Client(transport=httpx.MockTransport(fallback_handler), follow_redirects=False)
        try:
            fb_info = check_for_update(
                "0.7.1",
                cloud_url="https://tubedesk-cloud.vercel.app",
                skipped_version="",
                client=fb_client,
            )
            self.assertIsNotNone(fb_info)
            assert fb_info is not None
            self.assertEqual(fb_info.version, "0.8.0")
            self.assertEqual(fb_info.source, "github")
            self.assertEqual(fb_info.sha256, FAKE_PE_SHA256)
        finally:
            fb_client.close()

        # 3. Both offline -> silently returns None
        def offline_handler(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        off_client = httpx.Client(transport=httpx.MockTransport(offline_handler), follow_redirects=False)
        try:
            self.assertIsNone(
                check_for_update(
                    "0.7.1",
                    cloud_url="https://tubedesk-cloud.vercel.app",
                    skipped_version="",
                    client=off_client,
                )
            )
        finally:
            off_client.close()

    def test_installer_iss_supports_silent_auto_relaunch(self) -> None:
        iss_path = Path(__file__).resolve().parent.parent / "build" / "tubedesk_installer.iss"
        text = iss_path.read_text(encoding="utf-8")
        self.assertIn("RestartApplications=yes", text)
        self.assertIn("CloseApplications=yes", text)
        self.assertIn("skipifnotsilent", text)
        self.assertIn("skipifsilent", text)
        self.assertIn("PrepareToInstall", text)
        self.assertIn("taskkill.exe", text)
        self.assertIn("/F /T /IM {#MyAppExeName}", text)

    def test_launch_installer_uses_force_close_and_dialog_prepares_exit(self) -> None:
        import os
        from core import updater
        from ui.update_dialog import UpdateDialog

        with tempfile.TemporaryDirectory() as tmp, mock.patch(
            "core.updater.sys.platform", "win32"
        ):
            fake_exe = Path(tmp) / "TubeDesk-Setup-x64.exe"
            fake_exe.write_bytes(FAKE_PE_BYTES)
            with mock.patch("core.updater.subprocess.Popen") as mock_popen:
                updater.launch_installer(fake_exe)
                args = mock_popen.call_args.args[0]
                self.assertIn("/CLOSEAPPLICATIONS", args)
                self.assertIn("/FORCECLOSEAPPLICATIONS", args)
                self.assertIn("/RESTARTAPPLICATIONS", args)

            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PyQt6.QtWidgets import QApplication, QWidget

            app = QApplication.instance() or QApplication([])
            _ = app
            fake_parent = QWidget()
            prep_called = {"count": 0}
            fake_parent.prepare_for_update_exit = lambda: prep_called.__setitem__(
                "count", prep_called["count"] + 1
            )
            dlg = UpdateDialog(UpdateInfo(version="0.7.7", download_url=OFFICIAL_EXE_URL), parent=fake_parent)
            call_order: list[str] = []
            fake_parent.prepare_for_update_exit = lambda: call_order.append("prepare")
            with (
                mock.patch("ui.update_dialog.launch_installer", side_effect=lambda _p: call_order.append("launch")),
                mock.patch("ui.update_dialog.QApplication.quit"),
            ):
                dlg._on_finished_ok(str(fake_exe))
            self.assertEqual(call_order, ["prepare", "launch"])

    def test_user_settings_persists_skipped_update_version(self) -> None:
        from core import user_settings

        with tempfile.TemporaryDirectory() as tmp:
            settings_file = Path(tmp) / "user_settings.json"
            with mock.patch.object(user_settings, "USER_SETTINGS_FILE", settings_file), mock.patch(
                "core.app_paths.user_data_root", return_value=Path(tmp)
            ):
                saved = user_settings.save_user_settings(skipped_update_version="v0.7.2")
                self.assertEqual(saved["skipped_update_version"], "0.7.2")
                loaded = user_settings.load_user_settings()
                self.assertEqual(loaded["skipped_update_version"], "0.7.2")


if __name__ == "__main__":
    unittest.main()
