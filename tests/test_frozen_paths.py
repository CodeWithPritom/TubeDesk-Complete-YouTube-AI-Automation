"""Frozen vs dev path resolution and CLI dispatch for Milestone 4B."""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class FrozenPathTests(unittest.TestCase):
    def tearDown(self):
        if hasattr(sys, "frozen"):
            delattr(sys, "frozen")
        if hasattr(sys, "_MEIPASS"):
            delattr(sys, "_MEIPASS")
        os.environ.pop("TUBEDESK_USER_DATA_ROOT", None)
        os.environ.pop("TUBEDESK_FRESH_PROFILE", None)
        import core.app_paths as app_paths

        importlib.reload(app_paths)

    def test_dev_roots_are_repo(self):
        import core.app_paths as app_paths

        importlib.reload(app_paths)
        self.assertFalse(app_paths.is_frozen())
        self.assertEqual(app_paths.bundle_root(), ROOT)
        self.assertEqual(app_paths.user_data_root(), ROOT)

    def test_frozen_roots_use_meipass_and_localappdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "meipass"
            local = Path(tmp) / "local"
            bundle.mkdir()
            local.mkdir()
            sys.frozen = True  # type: ignore[attr-defined]
            sys._MEIPASS = str(bundle)  # type: ignore[attr-defined]
            with patch.dict(os.environ, {"LOCALAPPDATA": str(local)}):
                import core.app_paths as app_paths

                importlib.reload(app_paths)
                self.assertTrue(app_paths.is_frozen())
                self.assertEqual(app_paths.bundle_root(), bundle)
                self.assertEqual(app_paths.user_data_root(), local / "TubeDesk")
                app_paths.ensure_user_data_dirs()
                self.assertTrue((local / "TubeDesk" / "data" / "models").is_dir())
                self.assertTrue((local / "TubeDesk" / "logs").is_dir())

    def test_cli_dispatch_without_qt(self):
        import main as main_mod

        self.assertEqual(main_mod.cli_mode(["TubeDesk.exe", "--portal-server"]), "portal")
        self.assertEqual(main_mod.cli_mode(["TubeDesk.exe", "--self-check"]), "self-check")
        self.assertEqual(main_mod.cli_mode(["TubeDesk.exe"]), "gui")

    def test_self_check_dev(self):
        import main as main_mod

        self.assertEqual(main_mod.run_self_check(), 0)

    def test_portal_runner_uses_direct_app_import(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("from portal.server import app as portal_app", source)
        self.assertIn("log_config=None", source)
        self.assertIn("access_log=False", source)
        self.assertNotIn('uvicorn.run(\n            "portal.server:app"', source)

    def test_playwright_missing_falls_back_cleanly(self):
        import builtins

        import core.chatgpt_thumbnail as chatgpt
        import core.gemini_thumbnail as gemini
        import core.image_generator as image_generator

        chatgpt._playwright_available = None
        gemini._playwright_available = None
        real_import = builtins.__import__

        def blocked(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "playwright" or str(name).startswith("playwright."):
                raise ModuleNotFoundError("No module named 'playwright'")
            return real_import(name, globals, locals, fromlist, level)

        try:
            with patch("builtins.__import__", side_effect=blocked):
                self.assertFalse(chatgpt._check_playwright())
                self.assertFalse(gemini._check_playwright())
                ok, msg = chatgpt.ChatGPTThumbnailGenerator().generate_thumbnail(
                    seo_title="Demo",
                    thumbnail_prompt="Demo thumbnail",
                    output_path=str(ROOT / "tmp_playwright_missing.jpg"),
                )
                self.assertFalse(ok)
                self.assertIn("Playwright", msg)
                self.assertFalse(image_generator._chatgpt_playwright())
                self.assertFalse(image_generator._gemini_playwright())
        finally:
            chatgpt._playwright_available = None
            gemini._playwright_available = None


if __name__ == "__main__":
    unittest.main()
