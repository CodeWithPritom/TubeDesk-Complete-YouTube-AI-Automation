"""Offscreen desktop smoke for Milestone 4A shell, wizard X-close, settings widgets."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["TUBEDESK_SKIP_WIZARD"] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication

from config import BASE_DIR, USER_SETTINGS_FILE
from ui.desktop_app import DesktopMainWindow
from ui.setup_wizard import SetupWizard
from ui.splash import SplashScreen


class Desktop4ASmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls._settings_path = Path(USER_SETTINGS_FILE)
        cls._settings_backup = (
            cls._settings_path.read_text(encoding="utf-8") if cls._settings_path.exists() else None
        )
        cls._env_path = BASE_DIR / ".env"
        cls._env_backup = cls._env_path.read_text(encoding="utf-8") if cls._env_path.exists() else None

    @classmethod
    def tearDownClass(cls):
        if cls._settings_backup is None:
            if cls._settings_path.exists():
                cls._settings_path.unlink()
        else:
            cls._settings_path.write_text(cls._settings_backup, encoding="utf-8")
        if cls._env_backup is not None:
            cls._env_path.write_text(cls._env_backup, encoding="utf-8")

    def setUp(self):
        self.window = DesktopMainWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        mm = getattr(self.window, "model_manager", None)
        scan = getattr(mm, "_scan", None) if mm is not None else None
        if scan is not None and scan.isRunning():
            scan.wait(3000)
        stats = getattr(self.window, "_stats_worker", None)
        if stats is not None and stats.isRunning():
            stats.wait(3000)
        self.app.processEvents()
        self.window.deleteLater()
        self.app.processEvents()

    def test_main_window_and_settings_widgets(self):
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.window.windowTitle(), "TubeDesk — YouTube Automation")
        self.assertNotIn("VidStudio", self.window.windowTitle())
        self.assertTrue(hasattr(self.window, "model_combo"))
        self.assertTrue(hasattr(self.window, "device_combo"))
        self.assertTrue(hasattr(self.window, "compute_combo"))
        self.assertTrue(hasattr(self.window, "model_manager"))
        self.assertTrue(hasattr(self.window, "btn_open_data"))
        self.assertTrue(hasattr(self.window, "btn_fresh_profile"))
        self.assertTrue(hasattr(self.window, "btn_add_channel"))
        self.assertTrue(hasattr(self.window, "cloud_skills_panel"))
        chip = self.window.lbl_channel_chip.text()
        self.assertNotIn("publish_pack", chip)
        self.assertNotIn("byo_oauth", chip)
        self.assertNotIn("cloud_oauth", chip)
        self.assertGreaterEqual(self.window.model_combo.findText("large-v3-turbo"), 0)
        self.assertEqual(self.window.model_manager.table.rowCount(), 5)

    def test_splash_offscreen(self):
        splash = SplashScreen()
        splash.show()
        splash.set_status("Checking environment…")
        self.app.processEvents()
        self.assertTrue(splash.isVisible())
        splash.finish()
        self.app.processEvents()

    def test_wizard_x_close_keeps_main_window(self):
        wizard = SetupWizard(self.window)
        wizard.show()
        self.app.processEvents()
        self.assertTrue(wizard.isVisible())
        wizard.close()
        self.app.processEvents()
        self.assertFalse(wizard.isVisible())
        self.assertTrue(self.window.isVisible())
        self.assertIsNotNone(QApplication.instance())

    def test_settings_can_reopen_wizard(self):
        self.assertTrue(hasattr(self.window, "btn_rerun_wizard"))
        self.assertTrue(hasattr(self.window, "_open_setup_wizard"))
        wizard = SetupWizard(self.window)
        wizard.show()
        self.app.processEvents()
        wizard.reject()
        self.app.processEvents()
        self.assertTrue(self.window.isVisible())


if __name__ == "__main__":
    unittest.main()
