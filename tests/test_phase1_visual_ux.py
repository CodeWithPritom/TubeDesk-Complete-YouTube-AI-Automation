"""Phase 1 Visual UX, SVG Icons, DWM Titlebar, YouTube Wizard & AST '&' Guard tests."""

from __future__ import annotations

import ast
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

INTERACTIVE_QT_TARGETS = {
    "QPushButton",
    "QToolButton",
    "QCheckBox",
    "QRadioButton",
    "QGroupBox",
    "QAction",
    "addTab",
    "addAction",
}


class Phase1VisualUXTests(unittest.TestCase):
    def test_no_unescaped_qt_mnemonics_in_ui(self):
        """Fail if any interactive Qt widget label in ui/*.py has an unescaped single '&'."""
        ui_dir = ROOT / "ui"
        offenders = []
        for py_file in sorted(ui_dir.glob("*.py")):
            if py_file.name == "app.py":  # legacy Streamlit UI
                continue
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                target_name = ""
                if isinstance(node.func, ast.Name):
                    target_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    target_name = node.func.attr
                if target_name not in INTERACTIVE_QT_TARGETS:
                    continue

                for arg in node.args:
                    if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
                        continue
                    text = arg.value
                    if "http://" in text or "https://" in text:
                        continue
                    stripped = text.replace("&&", "")
                    if "&" in stripped:
                        offenders.append(f"{py_file.name}:{node.lineno}: {target_name}({text!r})")

        self.assertEqual(
            offenders,
            [],
            "Unescaped '&' mnemonic(s) found in interactive Qt widgets:\n" + "\n".join(offenders),
        )

    def test_svg_icons_render_dark_and_light(self):
        from PyQt6.QtSvg import QSvgRenderer  # noqa: F401
        from PyQt6.QtWidgets import QApplication
        from ui.icons import available_icon_names, nav_icon_pair, svg_pixmap
        from ui.theme import DARK, LIGHT

        _app = QApplication.instance() or QApplication(sys.argv)
        names = available_icon_names()
        self.assertGreaterEqual(len(names), 18)
        for name in names:
            for pal in (DARK, LIGHT):
                pm = svg_pixmap(name, pal["text_secondary"], size=20, dpr=2.0)
                self.assertFalse(pm.isNull(), f"Null pixmap for icon {name!r}")
                self.assertEqual(pm.width(), 40)
                self.assertEqual(pm.height(), 40)
        for ws_id in ("queue", "seo", "publish", "models", "insights", "settings"):
            inactive, active = nav_icon_pair(ws_id, "dark", 20)
            self.assertFalse(inactive.isNull())
            self.assertFalse(active.isNull())

    def test_hex_to_colorref_bgr_order(self):
        from ui.theme import _hex_to_colorref

        self.assertEqual(_hex_to_colorref("#1473e6"), 0x00E67314)
        self.assertEqual(_hex_to_colorref("#262626"), 0x00262626)
        self.assertEqual(_hex_to_colorref("#ffffff"), 0x00FFFFFF)
        self.assertEqual(_hex_to_colorref("#ff0000"), 0x000000FF)
        self.assertEqual(_hex_to_colorref("#0000ff"), 0x00FF0000)

    def test_whisper_table_settings_cleanup_and_nav_icons(self):
        from PyQt6.QtWidgets import QApplication, QToolButton
        from ui.desktop_app import DesktopMainWindow

        app = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        win.show()
        app.processEvents()
        try:
            # Left rail uses QToolButton with non-null SVG icons
            self.assertGreaterEqual(len(win.nav_buttons), 5)
            for ws_id, btn in win.nav_buttons.items():
                self.assertIsInstance(btn, QToolButton, f"Nav {ws_id} should be QToolButton")
                self.assertFalse(btn.icon().isNull(), f"Nav {ws_id} missing SVG icon")

            # Theme toggle re-tints without crashing
            win._toggle_theme()
            app.processEvents()
            self.assertEqual(win.current_theme, "light")
            win._toggle_theme()
            app.processEvents()
            self.assertEqual(win.current_theme, "dark")

            # Whisper table: 5 clean columns, no duplicate Installed column, no HF cache jargon
            tbl = win.model_manager.table
            self.assertEqual(tbl.columnCount(), 5)
            headers = [tbl.horizontalHeaderItem(i).text() for i in range(tbl.columnCount())]
            self.assertEqual(headers, ["Model", "Size", "Speed & Accuracy", "Status", "Action"])
            self.assertNotIn("Installed", headers)
            for r in range(tbl.rowCount()):
                for c in range(tbl.columnCount()):
                    item = tbl.item(r, c)
                    if item:
                        self.assertNotIn("HF cache", item.text())

            # Device & compute combos map friendly labels -> real engine values in itemData
            self.assertIn(win.device_combo.currentData(), ("cuda", "cpu"))
            self.assertTrue(bool(win.compute_combo.currentData()))

            # Groq model combo was moved out of Local Transcription (Whisper Engine)
            self.assertFalse(win.whisper_panel.isAncestorOf(win.groq_model_combo))
        finally:
            win.close()
            app.processEvents()
            win.deleteLater()
            app.processEvents()

    def test_youtube_wizard_has_4_steps_and_private_note(self):
        from PyQt6.QtWidgets import QApplication, QLabel, QPushButton
        from ui.youtube_connect_dialog import YouTubeConnectDialog

        app = QApplication.instance() or QApplication(sys.argv)
        dlg = YouTubeConnectDialog(add_mode=True)
        dlg.show()
        app.processEvents()
        try:
            # Expand 4-step guided wizard
            self.assertFalse(dlg.wizard_container.isVisible())
            dlg.btn_guide.click()
            app.processEvents()
            self.assertTrue(dlg.wizard_container.isVisible())
            self.assertTrue(hasattr(dlg, "json_drop_zone"))

            texts = [w.text() for w in dlg.findChildren(QLabel) + dlg.findChildren(QPushButton)]
            blob = "\n".join(texts)
            self.assertIn("Create or Select a Google Cloud Project", blob)
            self.assertIn("Enable YouTube Data API v3", blob)
            self.assertIn("Google Auth Platform", blob)
            self.assertIn("Desktop app", blob)
            self.assertIn("NOT Web application", blob)
            self.assertIn("Private-only uploads", blob)
        finally:
            dlg.close()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
