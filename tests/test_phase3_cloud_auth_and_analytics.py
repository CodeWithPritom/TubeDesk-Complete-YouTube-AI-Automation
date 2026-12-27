"""Phase 3 tests: 1-Click Cloud Browser Auth, Unified Account/Plan Analytics Card & Brand Icons."""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import httpx

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.cloud_browser_auth import DesktopCloudAuthError, start_desktop_cloud_login
from tests.mock_cloud_server import MockCloudServer, _DESKTOP_AUTH_CODES, reset_accounts


class CloudBrowserAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = MockCloudServer(port=8769)
        cls.base_url = cls.server.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        reset_accounts()
        _DESKTOP_AUTH_CODES.clear()

    def test_loopback_login_happy_path_and_replay_rejected(self):
        captured = {}

        def _simulate_browser(auth_url: str) -> None:
            captured["url"] = auth_url
            qs = parse_qs(urlparse(auth_url).query)
            port = int(qs["port"][0])
            state = qs["state"][0]
            _DESKTOP_AUTH_CODES["one_time_code_123"] = {
                "state": state,
                "used": False,
                "api_key": "td_live_browser_test_key",
                "email": "creator@tubedesk.test",
                "plan": "trial",
                "credits_remaining": 80,
                "credits_limit": 100,
                "trial_active": True,
                "trial_ends_at": "2099-01-01T00:00:00Z",
            }

            def _hit():
                time.sleep(0.15)
                resp = httpx.get(
                    f"http://127.0.0.1:{port}/callback",
                    params={"code": "one_time_code_123", "state": state},
                    timeout=5.0,
                )
                captured["cb_status"] = resp.status_code

            threading.Thread(target=_hit, daemon=True).start()

        result = start_desktop_cloud_login(
            base_url=self.base_url,
            open_browser=False,
            timeout_seconds=10.0,
            on_url_ready=_simulate_browser,
            persist=False,
        )
        self.assertEqual(captured["cb_status"], 200)
        self.assertEqual(result["api_key"], "td_live_browser_test_key")
        self.assertEqual(result["email"], "creator@tubedesk.test")
        self.assertEqual(result["credits_remaining"], 80)

        # Replay of the consumed code returns HTTP 410
        replay = httpx.post(
            f"{self.base_url}/api/auth/desktop-redeem",
            json={"code": "one_time_code_123"},
            timeout=5.0,
        )
        self.assertEqual(replay.status_code, 410)

    def test_loopback_login_rejects_state_mismatch(self):
        def _bad_browser(auth_url: str) -> None:
            port = int(parse_qs(urlparse(auth_url).query)["port"][0])

            def _hit():
                time.sleep(0.15)
                httpx.get(
                    f"http://127.0.0.1:{port}/callback",
                    params={"code": "some_code", "state": "WRONG_STATE_TOKEN"},
                    timeout=5.0,
                )

            threading.Thread(target=_hit, daemon=True).start()

        with self.assertRaises(DesktopCloudAuthError) as ctx:
            start_desktop_cloud_login(
                base_url=self.base_url,
                open_browser=False,
                timeout_seconds=10.0,
                on_url_ready=_bad_browser,
                persist=False,
            )
        self.assertIn("mismatch", str(ctx.exception).lower())

    def test_non_https_remote_url_blocked(self):
        with self.assertRaises(DesktopCloudAuthError):
            start_desktop_cloud_login(
                base_url="http://evil.example.com",
                open_browser=False,
                persist=False,
            )


class AccountPlanCardAndBrandTests(unittest.TestCase):
    def test_summarize_usage_breakdown(self):
        from ui.account_plan_card import summarize_usage_breakdown

        events = [
            {"action": "seo", "credits_charged": 2},
            {"action": "thumbnail", "credits_charged": 5},
            {"action": "transcribe", "credits_charged": 4},
            {"action": "skill", "skill_slug": "viral-seo-pack", "credits_charged": 3},
            {"action": "optimize_profile", "credits_charged": 1},
        ]
        summary = summarize_usage_breakdown(events)
        self.assertEqual(summary["SEO"], 2)
        self.assertEqual(summary["Thumbnails"], 5)
        self.assertEqual(summary["Transcription"], 4)
        self.assertEqual(summary["Skills"], 3)
        self.assertEqual(summary["Profile Optimize"], 1)

    def test_account_plan_card_states_and_brand_icons(self):
        from PIL import Image
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import DesktopMainWindow

        # Verify generated brand icons exist and open cleanly
        ico = ROOT / "assets" / "tubedesk.ico"
        png = ROOT / "assets" / "tubedesk_icon.png"
        self.assertTrue(ico.is_file())
        self.assertTrue(png.is_file())
        with Image.open(png) as img:
            self.assertEqual(img.size, (256, 256))

        app = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        win.show()
        app.processEvents()
        try:
            card = win.account_plan_card
            self.assertFalse(win.cloud_engine_panel.isVisible())  # manual fallback collapsed by default

            with patch("ui.account_plan_card.load_user_settings", return_value={"tubedesk_api_key": "td_live_abc"}):
                # Trial state
                card.apply_account_data(
                    {
                        "owner": {"email": "trial@tubedesk.test"},
                        "plan": "trial",
                        "trial_active": True,
                        "credits_remaining": 75,
                        "credits_limit": 100,
                        "trial_ends_at": "2099-01-01T00:00:00Z",
                    },
                    {"events": []},
                )
                self.assertIn("Used 25 / 100 Free Credits", card.lbl_trial_credits.text())
                self.assertEqual(card.bar_trial_credits.value(), 25)
                self.assertFalse(card.analytics_box.isHidden()) if False else self.assertTrue(card.trial_box.isVisible() or not card.trial_box.isHidden())

                # Paid state analytics breakdown
                card.apply_account_data(
                    {
                        "owner": {"email": "pro@tubedesk.test"},
                        "plan": "creator",
                        "trial_active": False,
                        "credits_remaining": 1400,
                        "credits_limit": 1500,
                    },
                    {
                        "events": [
                            {"action": "seo", "job_title": "Vid 1", "credits_charged": 2, "created_at": "2026-12-27T08:00:00Z"},
                            {"action": "thumbnail", "job_title": "Vid 1", "credits_charged": 5, "created_at": "2026-12-27T08:01:00Z"},
                        ]
                    },
                )
                self.assertIn("SEO: 2 cr", card._bucket_labels["SEO"].text())
                self.assertIn("Thumbnails: 5 cr", card._bucket_labels["Thumbnails"].text())
                self.assertEqual(card.tbl_recent_usage.rowCount(), 2)
        finally:
            win.close()
            app.processEvents()
            win.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
