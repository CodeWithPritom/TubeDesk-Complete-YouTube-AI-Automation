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
            with patch.dict(os.environ, {"LOCALAPPDATA": str(local)}), patch.object(
                sys, "platform", "win32"
            ):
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

    def test_spec_discovers_all_lazy_core_ui_portal_modules(self):
        spec_src = (ROOT / "build" / "tubedesk.spec").read_text(encoding="utf-8")
        self.assertIn("_discover_package_modules(\"core\")", spec_src)
        self.assertIn("_discover_package_modules(\"ui\", skip={\"ui.app\"})", spec_src)
        self.assertIn("_discover_package_modules(\"portal\")", spec_src)

        # Verify the exact discovery logic captures critical modules and skips ui.app
        def discover(pkg: str, skip: set[str] | None = None) -> set[str]:
            skip_set = skip or set()
            found: set[str] = set()
            for py_file in (ROOT / pkg).rglob("*.py"):
                parts = py_file.relative_to(ROOT).with_suffix("").parts
                mod = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
                if mod and mod not in skip_set and "__pycache__" not in parts:
                    found.add(mod)
            return found

        core_mods = discover("core")
        ui_mods = discover("ui", {"ui.app"})
        portal_mods = discover("portal")
        for expected in ("core.bundle_loader", "core.ai_gate", "core.channel_dna"):
            self.assertIn(expected, core_mods)
        for expected in (
            "ui.desktop_app",
            "ui.channel_dna_widget",
            "ui.ai_connect_dialog",
            "ui.queue_empty_state",
        ):
            self.assertIn(expected, ui_mods)
        self.assertNotIn("ui.app", ui_mods)
        self.assertIn("portal.server", portal_mods)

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
