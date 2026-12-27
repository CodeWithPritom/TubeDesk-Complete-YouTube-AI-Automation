"""Phase 1 Creator UX, Channel DNA, AI Key Gate & Multi-Provider Security tests."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "build") not in sys.path:
    sys.path.insert(0, str(ROOT / "build"))

from config import SEO_SYSTEM_PROMPT
from core.ai_gate import (
    ai_keys_vault_path,
    get_active_byo_credentials,
    get_ai_status,
    save_byo_key,
)
from core.channel_dna import (
    channel_dna_is_configured,
    load_channel_dna,
    optimize_channel_dna_with_ai,
    save_channel_dna,
)
from core.channel_memory import ChannelMemoryStore
from core.channel_workspace import (
    footer_path,
    memory_path,
    set_active_channel,
    workspace_dir,
)
from core.cloud_client import CloudAPIError, TubeDeskCloudClient
from core.log_redact import redact_secrets
from scan_release import scan_dist
from tests.mock_cloud_server import MockCloudServer, reset_accounts


class MultiProviderSecurityTests(unittest.TestCase):
    def test_log_redaction_covers_gemini_openai_groq_and_cloud_keys(self):
        gemini_fake = "AIza" + "AbCdEfGhIjKlMnOpQrStUvWx"
        openai_fake = "sk-" + "1234567890abcdefghijklmno"
        groq_fake = "gsk_" + "AbCdEfGhIjKlMnOpQrStUvWx"
        cloud_fake = "td_live_" + "abcdefghijklmnopqrstuv"
        line = f"keys: {gemini_fake} {openai_fake} {groq_fake} {cloud_fake}"
        redacted = redact_secrets(line)
        for token in (gemini_fake, openai_fake, groq_fake, cloud_fake):
            self.assertNotIn(token, redacted)
        self.assertIn("[redacted]", redacted)

    def test_leak_guard_flags_ai_keys_dpapi_and_provider_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "TubeDesk"
            dist.mkdir()
            (dist / "ai_keys.dpapi").write_bytes(b"cipher")
            (dist / "note1.txt").write_text("AIza" + "Z" * 28, encoding="utf-8")
            (dist / "note2.txt").write_text("sk-" + "x" * 28, encoding="utf-8")
            findings = scan_dist(dist, ROOT)
            names = {item[0] for item in findings}
            self.assertIn("ai_keys.dpapi", names)
            self.assertIn("note1.txt", names)
            self.assertIn("note2.txt", names)

    def test_byo_dpapi_vault_roundtrip_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = "AIza" + "TestKeyValue0123456789"
            save_byo_key("gemini", secret, model="gemini-2.0-flash", root=root)
            vault_file = ai_keys_vault_path(root)
            self.assertTrue(vault_file.is_file())
            raw_bytes = vault_file.read_bytes()
            if sys.platform == "win32":
                self.assertNotIn(secret.encode("utf-8"), raw_bytes)
            creds = get_active_byo_credentials(root=root)
            self.assertEqual(creds["provider"], "gemini")
            self.assertEqual(creds["api_key"], secret)
            self.assertEqual(creds["model"], "gemini-2.0-flash")
            status = get_ai_status(root=root)
            self.assertTrue(status["ready"])
            self.assertEqual(status["pill_text"], "AI: Ready")


class ChannelDNATests(unittest.TestCase):
    def test_dna_isolation_across_channel_workspaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace_dir("UC_ALPHA", root)
            workspace_dir("UC_BETA", root)

            set_active_channel("UC_ALPHA", root)
            save_channel_dna(
                {
                    "channel_name": "Alpha Gaming",
                    "niche": "Gaming",
                    "primary_language": "English",
                    "voice_tone": "Energetic",
                    "target_audience": "FPS players",
                    "keyword_pillars": "fps tips, ranked guides",
                },
                description_footer="Alpha footer link",
                channel_id="UC_ALPHA",
                root=root,
            )

            set_active_channel("UC_BETA", root)
            beta = load_channel_dna(channel_id="UC_BETA", root=root)
            self.assertNotEqual(beta["dna"]["channel_name"], "Alpha Gaming")
            self.assertEqual(beta["description_footer"], "")
            self.assertFalse(channel_dna_is_configured(channel_id="UC_BETA", root=root))

            alpha = load_channel_dna(channel_id="UC_ALPHA", root=root)
            self.assertEqual(alpha["dna"]["channel_name"], "Alpha Gaming")
            self.assertEqual(alpha["dna"]["keyword_pillars"], ["fps tips", "ranked guides"])
            self.assertEqual(alpha["description_footer"], "Alpha footer link")
            self.assertTrue(footer_path("UC_ALPHA", root).is_file())
            self.assertTrue(channel_dna_is_configured(channel_id="UC_ALPHA", root=root))

    def test_v1_channel_memory_upgrades_cleanly_with_dna_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "channel_memory.json"
            p.write_text(
                json.dumps({"version": 1, "channel": {"title": "Legacy Channel"}, "agent_brief": "Legacy brief"}),
                encoding="utf-8",
            )
            store = ChannelMemoryStore(p)
            mem = store.load()
            self.assertIn("dna", mem)
            self.assertEqual(mem["channel"]["title"], "Legacy Channel")
            self.assertTrue(store.is_ready())

    def test_universal_defaults_have_no_niche_hardcoding(self):
        lowered = SEO_SYSTEM_PROMPT.lower()
        self.assertNotIn("cartoon presenter avatar", lowered)
        self.assertNotIn("(bengali)", lowered)
        self.assertIn("channel dna", lowered)


class CloudOptimizeProfileContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = MockCloudServer(port=8767)
        cls.base_url = cls.server.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        reset_accounts()

    def test_optimize_profile_against_mock_cloud(self):
        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
        result = optimize_channel_dna_with_ai(
            {
                "channel_name": "RoastLab",
                "niche": "Coffee Brewing",
                "primary_language": "English",
                "voice_tone": "Casual",
                "rough_notes": "Pour-over tips for home baristas.",
            },
            cloud_client=client,
        )
        self.assertIn("RoastLab", result["positioning"])
        self.assertIn("Coffee Brewing", result["keyword_pillars"])
        self.assertTrue(result["ai_optimized_at"])

    def test_optimize_profile_404_gives_friendly_error(self):
        from unittest.mock import MagicMock, patch

        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
        fake_resp = MagicMock()
        fake_resp.status_code = 404
        with patch.object(client, "_request", return_value=fake_resp):
            with self.assertRaises(CloudAPIError) as ctx:
                client.optimize_channel_profile({"channel_name": "Test"})
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, "endpoint_not_deployed")
        self.assertIn("save your profile manually", str(ctx.exception).lower())


class CreatorUXSmokeTests(unittest.TestCase):
    def test_empty_state_collapsed_log_and_no_jargon_on_launch(self):
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import DesktopMainWindow

        app = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        win.show()
        app.processEvents()
        try:
            # Activity log collapsed by default
            self.assertFalse(win.activity_log.is_expanded())
            self.assertFalse(win.console_log.isVisible())
            # Empty state visible, action bar hidden while queue empty
            self.assertEqual(win.queue_view_stack.currentIndex(), 0)
            self.assertFalse(win.queue_action_bar.isVisible())
            # 3-tab Settings
            self.assertEqual(win.settings_tabs.count(), 3)
            self.assertEqual(win.settings_tabs.tabText(0), "Channel DNA")
            self.assertEqual(win.settings_tabs.tabText(1), "AI && Connections")
            self.assertEqual(win.settings_tabs.tabText(2), "Advanced")
            # No jargon in top bar / status bar / queue estimate
            self.assertNotIn("Local BYOK", win.lbl_status_cloud.text())
            self.assertNotIn("0 TubeDesk credits", win.lbl_queue_cost_estimate.text())
            self.assertTrue(hasattr(win, "btn_optimize_video"))
            self.assertTrue(hasattr(win, "btn_channel_switcher"))
            self.assertTrue(hasattr(win, "btn_ai_status"))
            self.assertTrue(hasattr(win, "channel_dna_widget"))
        finally:
            win.close()
            app.processEvents()
            win.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
