"""Tests for the interactive Studio Quick Start Launchpad inside ui/queue_empty_state.py."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication, QLabel  # noqa: E402

from ui.queue_empty_state import QueueEmptyStateWidget  # noqa: E402


class QuickStartLaunchpadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication(sys.argv)
        self.calls = []
        with patch("core.user_settings.load_user_settings", return_value={"quick_start_hidden": False}):
            self.widget = QueueEmptyStateWidget(
                on_add_video=lambda: self.calls.append("add_video"),
                on_add_folder=lambda: self.calls.append("add_folder"),
                on_step_channel=lambda: self.calls.append("channel"),
                on_step_ai=lambda: self.calls.append("ai"),
                on_step_media=lambda: self.calls.append("media"),
                on_step_youtube=lambda: self.calls.append("youtube"),
            )
        self.widget.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.widget.close()
        self.widget.deleteLater()
        self.app.processEvents()

    def test_status_transitions_and_smart_next_step_highlight(self):
        # 0 of 4 ready -> channel is Next
        self.widget.refresh_status({
            "channel_ready": False,
            "channel_summary": "Set your niche, language & tone once",
            "ai_ready": False,
            "ai_summary": "Use free local Ollama, API key, or 1-click Cloud",
            "media_ready": False,
            "media_summary": "Download Whisper or sign in to Gemini",
            "youtube_ready": False,
            "youtube_summary": "Export ready folders offline, or link for 1-click upload",
        })
        self.assertEqual(self.widget.lbl_qs_progress.text(), "0 of 4 Ready")
        self.assertEqual(self.widget.quick_start_progress.value(), 0)
        self.assertEqual(self.widget.card_channel.property("nextStep"), "true")
        self.assertEqual(self.widget.card_channel.lbl_badge.text(), "Set up →")
        self.assertEqual(self.widget.card_ai.property("nextStep"), "false")
        self.assertEqual(self.widget.card_youtube.lbl_badge.text(), "Optional")

        # 1 of 4 ready -> ai becomes Next
        self.widget.refresh_status({
            "channel_ready": True,
            "channel_summary": "Tech Studio · English",
            "ai_ready": False,
            "media_ready": False,
            "youtube_ready": False,
        })
        self.assertEqual(self.widget.lbl_qs_progress.text(), "1 of 4 Ready")
        self.assertEqual(self.widget.card_channel.property("ready"), "true")
        self.assertEqual(self.widget.card_channel.lbl_badge.text(), "✓ Ready")
        self.assertEqual(self.widget.card_ai.property("nextStep"), "true")
        self.assertEqual(self.widget.card_ai.lbl_badge.text(), "Set up →")

        # 2 of 4 ready -> media becomes Next
        self.widget.refresh_status({
            "channel_ready": True,
            "ai_ready": True,
            "ai_summary": "Ollama · qwen2.5:7b",
            "media_ready": False,
            "media_summary": "Whisper Ready · Gemini Sign-in Required",
            "youtube_ready": False,
        })
        self.assertEqual(self.widget.lbl_qs_progress.text(), "2 of 4 Ready")
        self.assertEqual(self.widget.card_media.property("nextStep"), "true")

        # 3 of 4 ready -> youtube becomes Next
        self.widget.refresh_status({
            "channel_ready": True,
            "ai_ready": True,
            "media_ready": True,
            "media_summary": "Whisper Ready · Gemini Signed In",
            "youtube_ready": False,
        })
        self.assertEqual(self.widget.lbl_qs_progress.text(), "3 of 4 Ready")
        self.assertEqual(self.widget.card_youtube.property("nextStep"), "true")

        # 4 of 4 ready -> All Set — Ready to Create!
        self.widget.refresh_status({
            "channel_ready": True,
            "ai_ready": True,
            "media_ready": True,
            "youtube_ready": True,
            "youtube_summary": "Connected · Tech Studio",
        })
        self.assertEqual(self.widget.lbl_qs_progress.text(), "All Set — Ready to Create!")
        self.assertEqual(self.widget.quick_start_progress.value(), 4)
        self.assertEqual(self.widget.quick_start_progress.property("allReady"), "true")
        for card in self.widget.step_cards.values():
            self.assertEqual(card.property("nextStep"), "false")
            self.assertEqual(card.property("ready"), "true")

    def test_hide_show_toggle_persists_setting(self):
        with patch("core.user_settings.save_user_settings") as mock_save:
            self.assertFalse(self.widget.is_quick_start_hidden())
            self.assertTrue(self.widget.qs_grid_wrap.isVisible())
            self.widget.btn_toggle_qs.click()
            self.app.processEvents()
            self.assertTrue(self.widget.is_quick_start_hidden())
            self.assertFalse(self.widget.qs_grid_wrap.isVisible())
            self.assertEqual(self.widget.btn_toggle_qs.text(), "Show Quick Start")
            mock_save.assert_called_with(quick_start_hidden=True)

            self.widget.btn_toggle_qs.click()
            self.app.processEvents()
            self.assertFalse(self.widget.is_quick_start_hidden())
            self.assertTrue(self.widget.qs_grid_wrap.isVisible())
            self.assertEqual(self.widget.btn_toggle_qs.text(), "Hide")
            mock_save.assert_called_with(quick_start_hidden=False)

    def test_drag_active_feedback_and_theme_switch_and_no_jargon(self):
        self.widget.set_drag_active(True)
        self.assertEqual(self.widget.drop_card.property("dragActive"), "true")
        self.widget.set_drag_active(False)
        self.assertEqual(self.widget.drop_card.property("dragActive"), "false")

        self.widget.apply_theme("light")
        self.app.processEvents()
        self.widget.apply_theme("dark")
        self.app.processEvents()

        blob = "\n".join(w.text() for w in self.widget.findChildren(QLabel))
        for banned in ("OAuth", "BYOK", "HF cache"):
            self.assertNotIn(banned, blob)


if __name__ == "__main__":
    unittest.main()
