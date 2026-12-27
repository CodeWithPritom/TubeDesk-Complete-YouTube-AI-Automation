"""Unit tests for Channel Intro Clip UI, persistence, Clear, and toggle sync."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")


class TestIntroClipSettings(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "data").mkdir(parents=True, exist_ok=True)
        (self.root / "logs").mkdir(parents=True, exist_ok=True)

        self._env_patch = patch.dict(
            os.environ,
            {
                "TUBEDESK_USER_DATA_ROOT": str(self.root),
                "TUBEDESK_SKIP_WIZARD": "1",
                "QT_QPA_PLATFORM": "offscreen",
            },
        )
        self._env_patch.start()

        import core.app_paths as app_paths
        import core.channel_workspace as cw
        import core.channel_memory as cm
        import core.user_settings as us
        import config

        self._patches = [
            patch.object(app_paths, "USER_DATA_ROOT", self.root),
            patch.object(app_paths, "user_data_root", return_value=self.root),
            patch.object(config, "DEFAULT_INTRO_DIR", self.root / "intro"),
            patch.object(config, "DEFAULT_INTRO_PATH", ""),
            patch.object(us, "USER_SETTINGS_FILE", self.root / "data" / "user_settings.json"),
            patch("ui.desktop_app.DEFAULT_INTRO_DIR", self.root / "intro"),
            patch("ui.desktop_app.DEFAULT_INTRO_PATH", ""),
            patch("ui.desktop_app.is_nvenc_available", return_value=False),
            patch(
                "ui.desktop_app.get_video_metadata",
                return_value={"duration": 4.2, "width": 1920, "height": 1080, "fps": 30.0},
            ),
        ]
        for p in self._patches:
            p.start()

        cm.reset_channel_memory_store()
        cw.ensure_channel_workspaces(self.root)

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()
        self._env_patch.stop()
        self._tmp.cleanup()

    def test_browse_persist_save_clear_and_toggle_sync(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from core.channel_dna import load_channel_dna
        from core.channel_workspace import intro_dir
        from ui.desktop_app import DesktopMainWindow

        # Place a fallback file inside workspace intro/ to verify Clear does NOT resurrect it
        ws_intro = intro_dir(root=self.root) / "intro.mp4"
        ws_intro.write_bytes(b"\x00" * 4096)

        selected_mp4 = self.root / "my_channel_opener.mp4"
        selected_mp4.write_bytes(b"\x00" * (2 * 1024 * 1024 + 512))

        selected_mov = self.root / "opener_alt.mov"
        selected_mov.write_bytes(b"\x00" * 16384)

        app = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        try:
            # 1. Card & controls must ALWAYS stay enabled (never greyed out on launch)
            self.assertTrue(win.intro_card.isEnabled())
            self.assertTrue(win.btn_browse_intro.isEnabled())
            self.assertTrue(win.btn_reset_intro.isEnabled())
            self.assertTrue(win.txt_intro_path.isEnabled())
            self.assertEqual(win.chk_intro_enable_dna.isChecked(), win.chk_auto_intro.isChecked())

            # 2. Browse selects a valid .mp4 file -> green ready state + size + auto-enable + persisted
            with patch(
                "ui.desktop_app.QFileDialog.getOpenFileName",
                return_value=(str(selected_mp4), "Video Files (*.mp4 *.mov *.mkv *.webm)"),
            ):
                win._browse_intro_dialog()

            self.assertEqual(win.txt_intro_path.text(), str(selected_mp4))
            self.assertTrue(win.chk_intro_enable_dna.isChecked())
            self.assertTrue(win.chk_auto_intro.isChecked())
            status_html = win.lbl_intro_status.text()
            self.assertIn("my_channel_opener.mp4", status_html)
            self.assertIn("2.0 MB", status_html)
            self.assertIn("Auto-attach ON", status_html)
            self.assertIn("#059669", status_html)
            self.assertNotIn("No valid intro.mp4", status_html)

            # Check persisted state on disk and across reload
            saved = load_channel_dna(root=self.root)
            self.assertEqual(saved["intro_path"], str(selected_mp4))
            self.assertTrue(saved["auto_attach_intro"])

            win.txt_intro_path.blockSignals(True)
            win.txt_intro_path.setText("")
            win.txt_intro_path.blockSignals(False)
            win._reload_active_workspace_ui()
            self.assertEqual(win.txt_intro_path.text(), str(selected_mp4))
            self.assertTrue(win.chk_intro_enable_dna.isChecked())
            self.assertTrue(win.chk_auto_intro.isChecked())

            # 3. Clicking Save Channel Profile must preserve intro clip settings
            win.channel_dna_widget.txt_niche.setText("Tech Tutorials")
            win.channel_dna_widget._on_save_clicked()
            after_dna_save = load_channel_dna(root=self.root)
            self.assertEqual(after_dna_save["intro_path"], str(selected_mp4))
            self.assertTrue(after_dna_save["auto_attach_intro"])

            # 4. Toggle checkbox sync works both directions and keeps intro_card enabled
            win.chk_intro_enable_dna.setChecked(False)
            self.assertFalse(win.chk_auto_intro.isChecked())
            self.assertTrue(win.intro_card.isEnabled())
            self.assertIn("Auto-attach OFF", win.lbl_intro_status.text())
            self.assertFalse(load_channel_dna(root=self.root)["auto_attach_intro"])

            win.chk_auto_intro.setChecked(True)
            self.assertTrue(win.chk_intro_enable_dna.isChecked())
            self.assertTrue(load_channel_dna(root=self.root)["auto_attach_intro"])

            # 5. Non-mp4 (.mov) works identically
            with patch(
                "ui.desktop_app.QFileDialog.getOpenFileName",
                return_value=(str(selected_mov), "Video Files (*.mp4 *.mov *.mkv *.webm)"),
            ):
                win._browse_intro_dialog()
            self.assertIn("opener_alt.mov", win.lbl_intro_status.text())
            self.assertIn("16 KB", win.lbl_intro_status.text())
            self.assertIn("#059669", win.lbl_intro_status.text())

            # 6. Unsupported / missing path shows amber warning
            win.txt_intro_path.setText(str(self.root / "bad_file.txt"))
            self.assertIn("#f59e0b", win.lbl_intro_status.text())
            self.assertIn("unsupported format", win.lbl_intro_status.text().lower())

            # 7. Clear wipes path, unchecks both checkboxes, and stays cleared after reload
            win._reset_intro_dialog()
            self.assertEqual(win.txt_intro_path.text(), "")
            self.assertEqual(win.intro_video_path, "")
            self.assertFalse(win.chk_intro_enable_dna.isChecked())
            self.assertFalse(win.chk_auto_intro.isChecked())
            self.assertIn("Optional", win.lbl_intro_status.text())

            cleared = load_channel_dna(root=self.root)
            self.assertTrue(cleared["has_explicit_intro"])
            self.assertEqual(cleared["intro_path"], "")
            self.assertFalse(cleared["auto_attach_intro"])

            win._reload_active_workspace_ui()
            self.assertEqual(win.txt_intro_path.text(), "")
            self.assertFalse(win.chk_auto_intro.isChecked())
        finally:
            if getattr(win, "monitor_timer", None) is not None:
                win.monitor_timer.stop()
            win.close()
            win.deleteLater()
            app.processEvents()

    def test_find_workspace_intro_accepts_all_supported_formats(self) -> None:
        from core.channel_workspace import find_workspace_intro, intro_dir

        for ext in (".mp4", ".mov", ".mkv", ".webm"):
            sub = self.root / f"case_{ext[1:]}"
            folder = intro_dir(root=sub)
            sample = folder / f"clip{ext}"
            sample.write_bytes(b"\x00" * 1024)
            self.assertEqual(find_workspace_intro(root=sub), str(sample))


if __name__ == "__main__":
    unittest.main()
