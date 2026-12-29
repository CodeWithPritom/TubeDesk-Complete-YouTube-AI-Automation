"""Pre-release safe local load/concurrency test & full QA matrix for TubeDesk.

All load and stress checks run strictly against a local loopback server with
mocked upstream handlers — ZERO live YouTube, Vercel, Appwrite, or AI traffic.
"""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn

from config import APP_VERSION
from core.cloud_client import CloudAPIError, TubeDeskCloudClient
from core.file_manager import sanitize_filename
from core.language_support import normalize_language_code
from core.telemetry import TelemetryClient
from core.updater import check_for_update_detailed
from portal.growth_engine import audit_video_packaging
import portal.server as portal_server
from portal.youtube_analytics import parse_competitor_identifier


def _find_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


class TestGrowthStudioLoadAndGuards(unittest.TestCase):
    """Real loopback uvicorn server concurrency, cache, race-safety & guard tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="tubedesk_qa_load_")
        cls._env_patch = patch.dict(
            os.environ,
            {
                "TUBEDESK_USER_DATA_ROOT": cls._tmp.name,
                "TUBEDESK_DISABLE_TELEMETRY": "1",
            },
            clear=False,
        )
        cls._env_patch.start()

        # Reset portal service caches to isolated temp state
        portal_server.analytics_service.clear_cache()
        portal_server.analytics_service.channel_handle = "ownerchannel"
        portal_server.analytics_service._competitor_cache.clear()
        portal_server.analytics_service._competitor_inflight.clear()

        cls.port = _find_free_loopback_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        config = uvicorn.Config(
            portal_server.app,
            host="127.0.0.1",
            port=cls.port,
            log_level="error",
            access_log=False,
        )
        cls._server = uvicorn.Server(config)
        cls._thread = threading.Thread(target=cls._server.run, daemon=True)
        cls._thread.start()

        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            try:
                r = httpx.get(f"{cls.base_url}/api/health", timeout=0.5)
                if r.status_code == 200:
                    return
            except Exception:
                time.sleep(0.05)
        raise RuntimeError("Local QA portal server failed to start in time.")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._server.should_exit = True
        cls._thread.join(timeout=5.0)
        cls._env_patch.stop()
        cls._tmp.cleanup()

    def test_concurrent_load_singleflight_cache_and_race_safety(self) -> None:
        fake_channel = {
            "connected": True,
            "is_demo": False,
            "needs_reauth": False,
            "id": "UC0000000000000000000001",
            "title": "Owner Channel",
            "custom_url": "@ownerchannel",
            "subscriber_count": 1200,
            "view_count": 50000,
            "video_count": 12,
            "auth_status": "OAuth2 Connected",
        }
        fake_videos = [
            {
                "id": f"vid{i}",
                "title": f"Tutorial {i}: Gauss\u2011Jordan Explained",
                "description": "0:00 Intro\n1:00 Step 1\n2:00 Summary\nSubscribe for more!" * 6,
                "published_at": "2026-12-20T12:00:00Z",
                "duration": "6:30",
                "view_count": 1000 * (i + 1),
                "like_count": 80 * (i + 1),
                "comment_count": 12 * (i + 1),
                "engagement_rate": 9.2,
                "tags": ["math", "linear algebra", "tutorial", "gauss", "jordan", "matrices", "stem", "study"],
            }
            for i in range(6)
        ]

        spy_fetch_calls = 0
        spy_lock = threading.Lock()

        def fake_fetch(handle_override=None):
            nonlocal spy_fetch_calls
            if handle_override:
                with spy_lock:
                    spy_fetch_calls += 1
                time.sleep(0.08)  # Simulate upstream latency so concurrent requests race
                return (
                    {
                        **fake_channel,
                        "id": "UC0000000000000000000002",
                        "title": "Benchmark Channel",
                        "custom_url": f"@{handle_override}",
                    },
                    fake_videos,
                )
            return fake_channel, fake_videos

        def fake_title_lab(draft_title: str, topic_notes: str = ""):
            portal_server.ai_service._last_cloud_receipt = {
                "credits_charged": 2,
                "credits_remaining": 48,
            }
            return {
                "original_title": draft_title,
                "draft_score": 78,
                "draft_diagnosis": "Strong clarity.",
                "variants": [{"angle": "Curiosity Gap", "title": f"Why {draft_title} Works"}],
                "opening_hook_10s": "Stop solving this the slow way.",
            }

        portal_server.analytics_service._competitor_cache.clear()
        portal_server.analytics_service._competitor_inflight.clear()
        portal_server.analytics_service.channel_handle = "ownerchannel"

        with (
            patch.object(portal_server.analytics_service, "_get_authenticated_service", return_value=(None, "offline")),
            patch.object(portal_server.analytics_service, "_fetch_live_authentic_data", side_effect=fake_fetch),
            patch.object(portal_server.analytics_service, "get_channel_info", return_value=fake_channel),
            patch.object(portal_server.analytics_service, "get_channel_videos", return_value=fake_videos),
            patch.object(portal_server.ai_service, "score_and_rewrite_title", side_effect=fake_title_lab),
            patch.object(portal_server, "_get_live_cloud_status", return_value={"credits_remaining": 50}),
            patch("portal.server.get_ai_status", return_value={"ready": True, "mode": "cloud", "provider": "cloud", "label": "Cloud"}),
        ):
            def call_health(_: int):
                t0 = time.perf_counter()
                r = httpx.get(f"{self.base_url}/api/health", timeout=5.0)
                ok = r.status_code == 200 and r.json().get("version") == APP_VERSION
                return ("health", ok, (time.perf_counter() - t0) * 1000.0)

            def call_status(_: int):
                t0 = time.perf_counter()
                r = httpx.get(f"{self.base_url}/api/status", timeout=5.0)
                ok = r.status_code == 200 and r.json().get("version") == APP_VERSION
                return ("status", ok, (time.perf_counter() - t0) * 1000.0)

            def call_videos(_: int):
                t0 = time.perf_counter()
                r = httpx.get(f"{self.base_url}/api/videos", timeout=5.0)
                ok = r.status_code == 200 and r.json().get("count") == 6
                return ("videos", ok, (time.perf_counter() - t0) * 1000.0)

            def call_spy(_: int):
                t0 = time.perf_counter()
                r = httpx.post(
                    f"{self.base_url}/api/competitor/spy",
                    json={"query": "@benchmarkchannel", "max_results": 10},
                    timeout=8.0,
                )
                ok = r.status_code == 200 and r.json().get("success") is True
                return ("spy", ok, (time.perf_counter() - t0) * 1000.0)

            def call_title_lab(idx: int):
                t0 = time.perf_counter()
                r = httpx.post(
                    f"{self.base_url}/api/ai/title-lab",
                    json={"draft_title": f"Gauss\u2011Jordan Method #{idx}"},
                    timeout=5.0,
                )
                body = r.json()
                ok = r.status_code == 200 and body.get("credits_remaining") == 48
                return ("title_lab", ok, (time.perf_counter() - t0) * 1000.0)

            def call_save_idea(idx: int):
                t0 = time.perf_counter()
                r = httpx.post(
                    f"{self.base_url}/api/ideas/saved",
                    json={"title": f"গাউস\u2011জর্ডান আইডিয়া #{idx}", "source": "qa_load"},
                    timeout=5.0,
                )
                ok = r.status_code == 200 and r.json().get("success") is True
                return ("save_idea", ok, (time.perf_counter() - t0) * 1000.0)

            tasks = []
            with ThreadPoolExecutor(max_workers=16) as pool:
                for i in range(10):
                    tasks.append(pool.submit(call_health, i))
                for i in range(10):
                    tasks.append(pool.submit(call_status, i))
                for i in range(10):
                    tasks.append(pool.submit(call_videos, i))
                for i in range(20):
                    tasks.append(pool.submit(call_spy, i))
                for i in range(10):
                    tasks.append(pool.submit(call_title_lab, i))
                for i in range(20):
                    tasks.append(pool.submit(call_save_idea, i))

                results = [f.result() for f in as_completed(tasks)]

            # Concurrent GET + DELETE race check on saved ideas
            listed = httpx.get(f"{self.base_url}/api/ideas/saved", timeout=5.0)
            self.assertEqual(listed.status_code, 200)
            items = listed.json().get("data") or []
            self.assertEqual(len(items), 20, "All 20 concurrent saved ideas must persist with zero lost writes")
            self.assertEqual(portal_server.analytics_service.channel_handle, "ownerchannel")
            self.assertEqual(spy_fetch_calls, 1, "Single-flight cache must prevent duplicate upstream scrapes")

            # Verify valid JSON on disk
            saved_path = portal_server._saved_ideas_path()
            parsed_disk = json.loads(saved_path.read_text(encoding="utf-8"))
            self.assertEqual(len(parsed_disk), 20)

            # Delete 5 concurrently while reading
            def del_one(idea_id: str) -> int:
                return httpx.delete(f"{self.base_url}/api/ideas/saved/{idea_id}", timeout=5.0).status_code

            with ThreadPoolExecutor(max_workers=6) as pool:
                del_codes = [f.result() for f in [pool.submit(del_one, item["id"]) for item in items[:5]]]
            self.assertTrue(all(c == 200 for c in del_codes))
            after = httpx.get(f"{self.base_url}/api/ideas/saved", timeout=5.0).json()
            self.assertEqual(after.get("count"), 15)

            latencies = sorted(r[2] for r in results)
            failures = [r for r in results if not r[1]]
            err_rate = (len(failures) / len(results)) * 100.0
            p50 = _percentile(latencies, 50)
            p95 = _percentile(latencies, 95)
            mx = max(latencies)
            print(
                f"\n[LOAD METRICS] requests={len(results)} workers=16 "
                f"error_rate={err_rate:.2f}% p50={p50:.1f}ms p95={p95:.1f}ms max={mx:.1f}ms "
                f"spy_upstream_calls={spy_fetch_calls}/20"
            )
            self.assertEqual(len(failures), 0, f"Unexpected load failures: {failures}")

    def test_malformed_oversized_and_ssrf_requests_rejected_4xx(self) -> None:
        # Malformed JSON
        r_bad_json = httpx.post(
            f"{self.base_url}/api/ai/title-lab",
            content=b"{not valid json",
            headers={"Content-Type": "application/json"},
            timeout=5.0,
        )
        self.assertIn(r_bad_json.status_code, (400, 422))

        # Oversized body (>256 KB)
        big_payload = json.dumps({"draft_title": "x" * (300 * 1024)}).encode("utf-8")
        r_big = httpx.post(
            f"{self.base_url}/api/ai/title-lab",
            content=big_payload,
            headers={"Content-Type": "application/json"},
            timeout=5.0,
        )
        self.assertEqual(r_big.status_code, 413)
        self.assertEqual(r_big.json().get("code"), "payload_too_large")

        # SSRF & spoofed URL rejection
        ssrf_targets = [
            "http://127.0.0.1:8000",
            "http://169.254.169.254/latest/meta-data",
            "file:///C:/Windows/win.ini",
            "https://youtube.com@evil.com/@bad",
            "https://evil.com/@bad",
            "https://user:pass@www.youtube.com/@bad",
        ]
        for target in ssrf_targets:
            with self.assertRaises(ValueError, msg=f"Should reject {target}"):
                parse_competitor_identifier(target)
            r = httpx.post(
                f"{self.base_url}/api/competitor/spy",
                json={"query": target},
                timeout=5.0,
            )
            self.assertEqual(r.status_code, 400, f"Expected 400 for SSRF target {target}")

    def test_dna_optimize_and_thumbnail_credit_propagation(self) -> None:
        fake_opt = {"positioning": "Sharp STEM creator", "keyword_pillars": ["math", "physics"]}

        def fake_opt_fn(_raw):
            fake_opt_fn.last_receipt = {"credits_charged": 1, "credits_remaining": 41}
            return fake_opt

        fake_opt_fn.last_receipt = {}

        with (
            patch("portal.server.get_ai_status", return_value={"ready": True, "mode": "cloud", "provider": "cloud", "label": "Cloud"}),
            patch("portal.server.optimize_channel_dna_with_ai", fake_opt_fn),
            patch("portal.server.save_channel_dna"),
            patch("portal.server.load_channel_dna", return_value={"dna": fake_opt}),
        ):
            r = httpx.post(f"{self.base_url}/api/dna/optimize", json={"niche": "STEM"}, timeout=5.0)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json().get("credits_remaining"), 41)

        def fake_thumb_gen(**_kwargs):
            fake_thumb_gen.last_receipt = {"credits_charged": 5, "credits_remaining": 36}
            return True, "ok.jpg"

        fake_thumb_gen.last_receipt = {}

        with (
            patch(
                "portal.server.load_user_settings",
                return_value={
                    "execution_mode": "tubedesk_cloud",
                    "thumbnail_mode": "api",
                    "thumbnail_api_provider": "cloud",
                    "tubedesk_api_key": "td_live_test",
                },
            ),
            patch("portal.server.generate_thumbnail_for_mode", fake_thumb_gen),
        ):
            r2 = httpx.post(
                f"{self.base_url}/api/thumbnails/generate",
                json={"title": "Clean STEM Thumbnail", "prompt": "minimal studio lamp"},
                timeout=5.0,
            )
            self.assertEqual(r2.status_code, 200)
            body2 = r2.json()
            self.assertEqual(body2.get("engine_mode"), "api")
            self.assertEqual(body2.get("provider"), "cloud")
            self.assertEqual(body2.get("credits_remaining"), 36)

    def test_portal_html_contains_open_source_mit_link(self) -> None:
        r = httpx.get(f"{self.base_url}/", timeout=5.0)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Open Source (MIT)", r.text)
        self.assertIn("https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation", r.text)


class TestNonJsonOfflineUnicodeAndOpenSource(unittest.TestCase):
    """Non-JSON 502/504 handling, offline safety, Unicode stress & OSS readiness."""

    def test_cloud_client_handles_vercel_html_502_504_cleanly(self) -> None:
        for code in (502, 504):
            html = f"<!DOCTYPE html><html><head><title>{code}</title></head><body><h1>{code} Gateway Error</h1></body></html>"
            transport = httpx.MockTransport(
                lambda req, _c=code, _h=html: httpx.Response(_c, text=_h, headers={"Content-Type": "text/html"})
            )
            real_client = httpx.Client

            def patched_client(*args, **kwargs):
                kwargs["transport"] = transport
                return real_client(*args, **kwargs)

            client = TubeDeskCloudClient(api_key="td_live_unit_test", base_url="https://mock.tubedesk.local")
            with patch("core.cloud_client.httpx.Client", side_effect=patched_client):
                with self.assertRaises(CloudAPIError) as ctx1:
                    client.get_account_status()
                self.assertEqual(ctx1.exception.status_code, code)
                self.assertNotIn("<html", str(ctx1.exception).lower())
                self.assertNotIn("<h1>", str(ctx1.exception).lower())

                with self.assertRaises(CloudAPIError) as ctx2:
                    client.generate_seo(filename="test.mp4", transcript="hello")
                self.assertEqual(ctx2.exception.status_code, code)
                self.assertNotIn("<html", str(ctx2.exception).lower())

                with self.assertRaises(CloudAPIError) as ctx3:
                    client.run_skill("viral-seo-pack", topic="test")
                self.assertEqual(ctx3.exception.status_code, code)

                with self.assertRaises(CloudAPIError) as ctx4:
                    client.optimize_channel_profile({"channel_name": "Test"})
                self.assertEqual(ctx4.exception.status_code, code)

        # HTTP 200 with malformed HTML body also raises clean CloudAPIError (never JSONDecodeError)
        transport_200 = httpx.MockTransport(
            lambda req: httpx.Response(200, text="<html><body>Proxy Login</body></html>", headers={"Content-Type": "text/html"})
        )
        real_client = httpx.Client
        with patch("core.cloud_client.httpx.Client", side_effect=lambda *a, **kw: real_client(*a, transport=transport_200, **kw)):
            client = TubeDeskCloudClient(api_key="td_live_unit_test", base_url="https://mock.tubedesk.local")
            with self.assertRaises(CloudAPIError) as ctx:
                client.get_account_status()
            self.assertEqual(ctx.exception.code, "bad_response")
            self.assertNotIn("<html>", str(ctx.exception).lower())

    def test_updater_and_telemetry_fail_silently_offline(self) -> None:
        def raise_dns(req: httpx.Request):
            raise httpx.ConnectError("DNS resolution failed", request=req)

        with httpx.Client(transport=httpx.MockTransport(raise_dns)) as http:
            info, summary = check_for_update_detailed(
                "0.7.5",
                cloud_url="https://mock.tubedesk.local",
                client=http,
            )
        self.assertIsNone(info)
        self.assertEqual(summary["status"], "offline")

        def raise_net(_url: str, _payload: dict):
            raise RuntimeError("offline")

        tc = TelemetryClient(batch_size=10, post_fn=raise_net)
        with patch("core.telemetry.load_user_settings", return_value={"telemetry_enabled": True}):
            tc.track("app_started")
            self.assertEqual(tc.flush_sync(), 0)

    def test_unicode_multilingual_stress(self) -> None:
        raw_name = "গাউস\u2011জর্ডান Tutorial 🚀 (Final).mp4"
        safe = sanitize_filename(raw_name)
        self.assertNotIn("\u2011", safe)
        self.assertIn("-", safe)

        self.assertEqual(normalize_language_code("Bengali (bn)"), "bn")
        self.assertEqual(normalize_language_code("Hindi (hi)"), "hi")
        self.assertIsNone(normalize_language_code("Auto-Detect"))

        audit = audit_video_packaging(
            {
                "title": "গাউস\u2011জর্ডান পদ্ধতিতে সমীকরণ সমাধান 🚀",
                "description": "0:00 ভূমিকা\n1:00 ধাপ ১\n2:30 উদাহরণ\nসাবস্ক্রাইব করুন!",
                "tags": ["math", "bengali", "gauss-jordan", "algebra"],
                "view_count": 2500,
                "like_count": 180,
                "comment_count": 25,
                "duration": "5:10",
            },
            median_views=1000.0,
        )
        self.assertGreaterEqual(audit["score"], 60)
        self.assertTrue(audit["is_outlier"])

    def test_open_source_repo_files_and_desktop_attribution_ui(self) -> None:
        root = Path(__file__).resolve().parent.parent
        required = [
            "LICENSE",
            "SECURITY.md",
            "CODE_OF_CONDUCT.md",
            "CONTRIBUTING.md",
            "README.md",
            ".github/ISSUE_TEMPLATE/bug_report.yml",
            ".github/ISSUE_TEMPLATE/feature_request.yml",
            ".github/ISSUE_TEMPLATE/config.yml",
            ".github/CODEOWNERS",
            ".github/workflows/ci.yml",
            ".github/PULL_REQUEST_TEMPLATE.md",
        ]
        for rel in required:
            self.assertTrue((root / rel).is_file(), f"Missing open-source file: {rel}")

        lic_text = (root / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", lic_text)
        self.assertIn("2026 Arup Bhowmik Pritom", lic_text)

        readme = (root / "README.md").read_text(encoding="utf-8")
        self.assertIn("MIT", readme)
        self.assertIn("Transparent Network", readme)
        self.assertIn("Get-FileHash", readme)
        self.assertNotIn("AGPL", readme)

        contrib = (root / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("MIT License", contrib)
        self.assertNotIn("AGPL", contrib)

        # Offscreen Desktop UI check for Settings -> Advanced -> Open Source & About TubeDesk
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication, QWidget
        from types import SimpleNamespace
        from ui.views import build_settings_workspace

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        stub = QWidget()
        noop = lambda *a, **kw: None
        for name in (
            "_add_youtube_channel",
            "_auto_configure_whisper",
            "_browse_intro_dialog",
            "_check_for_updates_manual",
            "_fresh_user_test_help",
            "_on_channel_dna_saved",
            "_on_execution_mode_changed",
            "_on_intro_path_changed",
            "_on_telemetry_toggled",
            "_open_ai_connect_dialog",
            "_open_data_folder",
            "_open_feedback_dialog",
            "_open_log_folder",
            "_open_setup_wizard",
            "_reload_intro_from_workspace",
            "_reset_character_image",
            "_reset_intro_dialog",
            "_select_character_image_dialog",
            "_select_secrets_file",
            "_toggle_intro_options",
            "_update_character_ui",
            "_update_groq_hint",
            "_launch_chatgpt_login",
            "_launch_gemini_login",
            "_open_cloud_usage_dialog",
            "_open_ctr_preview",
            "_open_vidstudio_trial",
            "_refresh_ai_status_ui",
            "_refresh_cloud_status_bar",
            "_refresh_engine_billing_ui",
            "_refresh_queue_cost_estimate",
            "_switch_workspace",
            "_sync_ai_widgets_after_connect",
            "_toggle_vidstudio_key_visibility",
            "_verify_vidstudio_key",
        ):
            setattr(stub, name, noop)
        stub.current_theme = "dark"
        stub.intro_video_path = ""
        stub.auto_attach_intro = False
        stub._cloud_account_status = None
        stub._cloud_offline = False
        stub.channel_dna_widget = SimpleNamespace()
        panel = build_settings_workspace(stub)

        try:
            self.assertIn("MIT License", stub.lbl_open_source_title.text())
            for btn_name in ("btn_os_github", "btn_os_license", "btn_os_contribute", "btn_os_notices"):
                self.assertTrue(hasattr(stub, btn_name), f"Missing Settings attribution button: {btn_name}")
        finally:
            if hasattr(stub, "account_plan_card") and hasattr(stub.account_plan_card, "shutdown_workers"):
                stub.account_plan_card.shutdown_workers()
            if hasattr(stub, "thumbnail_engine_card") and hasattr(stub.thumbnail_engine_card, "shutdown_workers"):
                stub.thumbnail_engine_card.shutdown_workers()
            panel.close()
            stub.close()


if __name__ == "__main__":
    unittest.main()
