"""Unit tests for UpdateBanner visibility, cache-busting, diagnostics redaction,
privacy-first telemetry opt-out/schema, and FeedbackDialog sign-in gating.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")


class TestUpdaterFeedbackAndTelemetry(unittest.TestCase):
    def test_update_banner_visibility_and_manual_cache_bust(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from core.updater import UpdateInfo, check_for_update_detailed
        from ui.desktop_app import DesktopMainWindow

        # 1. Verify cache-busting query param & no-cache header when bust_cache=True
        captured = {}

        def _handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["cache_control"] = request.headers.get("cache-control", "")
            return httpx.Response(
                200,
                json={
                    "version": "0.7.5",
                    "download_url": (
                        "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/"
                        "releases/download/v0.7.5/TubeDesk-Setup-x64.exe"
                    ),
                    "sha256": "A" * 64,
                    "release_notes": "Instant sync fix.",
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(_handler), follow_redirects=False)
        try:
            info, summary = check_for_update_detailed(
                "0.7.4",
                cloud_url="https://tubedesk-cloud.vercel.app",
                skipped_version="",
                bust_cache=True,
                client=client,
            )
            self.assertIsNotNone(info)
            self.assertEqual(summary["status"], "update_available")
            self.assertEqual(summary["latest"], "0.7.5")
            self.assertIn("ts=", captured["url"])
            self.assertIn("no-cache", captured["cache_control"].lower())
        finally:
            client.close()

        # 2. Verify UpdateBanner is hidden when equal and visibly rendered when newer
        app = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        try:
            win.show()
            app.processEvents()
            self.assertFalse(win.update_banner.isVisible())

            # Equal/no update keeps banner hidden
            win._on_update_check_result(None)
            app.processEvents()
            self.assertFalse(win.update_banner.isVisible())

            # Newer update makes banner visible with non-zero height
            newer = UpdateInfo(
                version="9.9.9",
                download_url=(
                    "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/"
                    "releases/download/v9.9.9/TubeDesk-Setup-x64.exe"
                ),
            )
            win._on_update_check_result(newer)
            app.processEvents()
            self.assertTrue(win.update_banner.isVisible())
            self.assertGreaterEqual(win.update_banner.height(), 40)
            self.assertIn("9.9.9", win.update_banner._label.text())
        finally:
            if getattr(win, "monitor_timer", None) is not None:
                win.monitor_timer.stop()
            win.close()
            win.deleteLater()
            app.processEvents()

    def test_diagnostics_redacts_secrets_emails_and_paths(self) -> None:
        from core.diagnostics import collect_diagnostics

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_dir = root / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "tubedesk.log").write_text(
                "\n".join(
                    [
                        "INFO Loaded C:\\Users\\Alice\\Videos\\clip.mp4 for alice@example.com",
                        "ERROR Auth failed Bearer td_live_supersecret_999999",
                        "WARN Groq key gsk_mysecretgroqkey123456789",
                        "WARN Gemini key AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz12345",
                        "WARN OpenAI key sk-abcdefghijklmnopqrstuvwxyz12345",
                        "INFO macOS path /Users/bob/Desktop/demo.mov",
                    ]
                ),
                encoding="utf-8",
            )
            with patch(
                "core.channel_dna.load_channel_dna",
                return_value={"dna": {"primary_language": "Bengali (bn)"}, "auto_attach_intro": True},
            ):
                diag = collect_diagnostics(root=root, max_log_lines=30)

            serialized = json.dumps(diag)
            self.assertNotIn("td_live_supersecret", serialized)
            self.assertNotIn("gsk_mysecret", serialized)
            self.assertNotIn("AIzaSy", serialized)
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", serialized)
            self.assertNotIn("alice@example.com", serialized)
            self.assertNotIn("C:\\\\Users\\\\Alice", serialized)
            self.assertNotIn("/Users/bob/", serialized)
            self.assertIn("[redacted-email]", serialized)
            self.assertIn("<user>", serialized)
            self.assertIsInstance(diag["youtube_connected"], bool)
            self.assertNotIn("channel_id", diag)
            self.assertNotIn("channel_name", diag)
            self.assertLessEqual(len(serialized), 14 * 1024)

    def test_telemetry_opt_out_and_zero_pii_payload(self) -> None:
        from core.telemetry import TelemetryClient, build_event_payload

        sent = []

        def _fake_post(url: str, payload: dict) -> None:
            sent.append((url, payload))

        client = TelemetryClient(batch_size=5, post_fn=_fake_post)

        # Opt-out: ZERO events queued or sent
        with patch(
            "core.telemetry.load_user_settings",
            return_value={"telemetry_enabled": False, "tubedesk_cloud_url": "https://tubedesk-cloud.vercel.app"},
        ):
            self.assertFalse(client.track("app_started", flush_now=True))
            self.assertEqual(client.flush_sync(), 0)
            self.assertEqual(sent, [])

        # Env kill switch: TUBEDESK_DISABLE_TELEMETRY=1 overrides even an opt-in profile
        with patch.dict(os.environ, {"TUBEDESK_DISABLE_TELEMETRY": "1"}, clear=False), patch(
            "core.telemetry.load_user_settings",
            return_value={
                "telemetry_enabled": True,
                "install_id": "550e8400-e29b-41d4-a716-446655440000",
                "execution_mode": "tubedesk_cloud",
                "tubedesk_cloud_url": "https://tubedesk-cloud.vercel.app",
            },
        ):
            self.assertFalse(client.track("app_started", flush_now=True))
            self.assertEqual(sent, [])

        # Opt-in: valid random UUIDv4 + strictly zero-PII fields (clear CI disable env)
        with patch.dict(os.environ, {"TUBEDESK_DISABLE_TELEMETRY": ""}, clear=False), patch(
            "core.telemetry.load_user_settings",
            return_value={
                "telemetry_enabled": True,
                "install_id": "550e8400-e29b-41d4-a716-446655440000",
                "execution_mode": "tubedesk_cloud",
                "tubedesk_cloud_url": "https://tubedesk-cloud.vercel.app",
            },
        ):
            ok = client.track(
                "error_code",
                component="thumbnails",
                error_code="C:\\Users\\Alice\\secret.mp4",  # must be stripped!
                flush_now=False,
            )
            self.assertTrue(ok)
            flushed = client.flush_sync()
            self.assertEqual(flushed, 1)
            self.assertEqual(len(sent), 1)
            url, body = sent[0]
            self.assertTrue(url.endswith("/api/v1/telemetry"))
            ev = body["events"][0]
            self.assertEqual(ev["error_code"], "")
            self.assertEqual(ev["component"], "thumbnails")
            self.assertEqual(ev["execution_mode"], "cloud")

        # Invalid event type rejected cleanly
        self.assertIsNone(build_event_payload("private_transcript"))

    def test_feedback_dialog_signin_gate_and_unlocked_form(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from ui.feedback_dialog import FeedbackDialog

        app = QApplication.instance() or QApplication(sys.argv)

        # Signed out -> shows gate page (index 0)
        with patch("ui.feedback_dialog.load_user_settings", return_value={"tubedesk_api_key": ""}):
            dlg_out = FeedbackDialog(None)
            try:
                self.assertEqual(dlg_out.stack.currentIndex(), 0)
                self.assertIn("Connect Free Account", dlg_out.btn_connect_account.text())
            finally:
                dlg_out.close()
                dlg_out.deleteLater()
                app.processEvents()

        # Signed in -> unlocks form page (index 1) with diagnostics checked by default
        with patch(
            "ui.feedback_dialog.load_user_settings",
            return_value={"tubedesk_api_key": "td_live_test_123456"},
        ):
            dlg_in = FeedbackDialog(None)
            try:
                self.assertEqual(dlg_in.stack.currentIndex(), 1)
                self.assertTrue(dlg_in.chk_attach_diag.isChecked())
                self.assertTrue(dlg_in.radio_bug.isChecked())
                dlg_in.radio_feature.setChecked(True)
                self.assertFalse(dlg_in.txt_steps.isVisible())
            finally:
                dlg_in.close()
                dlg_in.deleteLater()
                app.processEvents()


if __name__ == "__main__":
    unittest.main()
