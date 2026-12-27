"""Tests for Global Language Compatibility, Non-Latin Transcription, and Honest Browser Sessions."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.browser_session import (  # noqa: E402
    BrowserProfileLockedError,
    PROFILE_LOCKED_MESSAGE,
    check_chatgpt_authenticated,
    check_gemini_authenticated,
    ensure_profile_unlocked,
    get_session_status,
    mark_session_verified,
)
from core.language_support import (  # noqa: E402
    GLOBAL_LANGUAGES,
    evaluate_llm_compatibility,
    evaluate_whisper_compatibility,
    format_compatibility_hint,
    normalize_language_code,
)
from core.transcriber import clean_transcript_script, is_garbage_segment  # noqa: E402


class GlobalLanguageAndTranscriberTests(unittest.TestCase):
    def test_non_latin_scripts_preserved_in_transcriber(self):
        samples = {
            "hi": "नमस्ते दोस्तों आज हम वीडियो बनाएंगे",
            "ar": "مرحبا بكم في هذا الدرس الجديد",
            "ja": "今日は新しいカメラを紹介します",
            "ko": "안녕하세요 오늘 영상 편집 팁입니다",
            "zh": "大家好今天我们学习剪辑技巧",
            "ru": "Привет всем сегодня разберем монтаж",
            "tr": "Merhaba arkadaşlar bugünkü video harika",
            "ur": "السلام علیکم آج ہم سیکھیں گے",
            "auto": "日本語と English mixed नमस्ते",
        }
        for lang, text in samples.items():
            cleaned = clean_transcript_script(text, target_language=lang)
            self.assertEqual(cleaned, text, f"Script stripped for lang={lang}")
            self.assertFalse(is_garbage_segment(text, target_language=lang), f"False garbage for lang={lang}")

    def test_bengali_hallucination_filtering_still_works(self):
        mixed = "আজকে আমরা Python सीखेंगे తెలుగు"
        cleaned = clean_transcript_script(mixed, target_language="bn")
        self.assertIn("আজকে", cleaned)
        self.assertIn("Python", cleaned)
        self.assertNotIn("सीखेंगे", cleaned)
        self.assertNotIn("తెలుగు", cleaned)
        self.assertTrue(is_garbage_segment("తెలుగు తెలుగు", target_language="bn"))

    def test_english_cleaning_keeps_ascii(self):
        cleaned = clean_transcript_script("Hello world café 2026", target_language="en")
        self.assertIn("Hello world", cleaned)
        self.assertIn("2026", cleaned)

    def test_language_normalization_and_global_list(self):
        self.assertEqual(GLOBAL_LANGUAGES[0], "Auto-Detect")
        self.assertGreaterEqual(len(GLOBAL_LANGUAGES), 15)
        self.assertIsNone(normalize_language_code("Auto-Detect"))
        self.assertEqual(normalize_language_code("Hindi (hi)"), "hi")
        self.assertEqual(normalize_language_code("Japanese (ja)"), "ja")
        self.assertEqual(normalize_language_code("Bangla + English (Banglish)"), "bn")
        self.assertEqual(normalize_language_code("Spanish (es)"), "es")

    def test_whisper_and_llm_compatibility_matrix(self):
        self.assertEqual(evaluate_whisper_compatibility("Hindi (hi)", "large-v3-turbo")["tier"], "excellent")
        self.assertEqual(evaluate_whisper_compatibility("Japanese (ja)", "small")["tier"], "limited")
        self.assertEqual(evaluate_whisper_compatibility("Spanish (es)", "small")["tier"], "good")
        self.assertEqual(evaluate_whisper_compatibility("Arabic (ar)", "base")["tier"], "limited")

        # Llama 3.1 official 8-language rule
        self.assertEqual(evaluate_llm_compatibility("Hindi (hi)", "llama3.1:8b")["tier"], "excellent")
        self.assertEqual(evaluate_llm_compatibility("Spanish (es)", "llama3.1:8b")["tier"], "excellent")
        self.assertEqual(evaluate_llm_compatibility("Bengali (bn)", "llama3.1:8b")["tier"], "limited")
        self.assertEqual(evaluate_llm_compatibility("Japanese (ja)", "llama3.1:8b")["tier"], "limited")

        # Qwen 2.5 29+ languages & Gemma 3 140+ languages
        self.assertEqual(evaluate_llm_compatibility("Japanese (ja)", "qwen2.5:7b")["tier"], "excellent")
        self.assertEqual(evaluate_llm_compatibility("Arabic (ar)", "qwen2.5:14b")["tier"], "excellent")
        self.assertEqual(evaluate_llm_compatibility("Bengali (bn)", "qwen2.5:7b")["tier"], "good")
        self.assertEqual(evaluate_llm_compatibility("Urdu (ur)", "gemma3:12b")["tier"], "excellent")
        self.assertIn("140+", evaluate_llm_compatibility("Urdu (ur)", "gemma3:12b")["label"])

        hint = format_compatibility_hint("Japanese (ja)", "large-v3-turbo", "qwen2.5:7b")
        self.assertIn("large-v3-turbo", hint)
        self.assertIn("qwen2.5:7b", hint)


class HonestBrowserSessionTests(unittest.TestCase):
    def test_cookies_alone_never_marks_signed_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            with patch("core.browser_session.user_data_root", return_value=fake_root):
                cookie_file = fake_root / "browser_profiles" / "gemini" / "Default" / "Network" / "Cookies"
                cookie_file.parent.mkdir(parents=True, exist_ok=True)
                cookie_file.write_bytes(b"sqlite-fake-bytes")

                status = get_session_status("gemini")
                self.assertTrue(status["has_cookies"])
                self.assertFalse(status["signed_in"])
                self.assertEqual(status["label"], "Sign-in Required")

                # Only flips to Signed In when BOTH verified AND cookies exist
                mark_session_verified("gemini", True, "DOM check passed")
                status_ok = get_session_status("gemini")
                self.assertTrue(status_ok["signed_in"])
                self.assertEqual(status_ok["label"], "Signed In ✓")

                # Flipping back on login wall
                mark_session_verified("gemini", False, "Login wall")
                status_off = get_session_status("gemini")
                self.assertFalse(status_off["signed_in"])
                self.assertEqual(status_off["label"], "Sign-in Required")

    def test_profile_lock_guard_and_stale_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            prof = Path(tmp) / "gemini"
            prof.mkdir()
            lock = prof / "SingletonLock"
            lock.write_text("1234", encoding="utf-8")

            with patch("core.browser_session.is_profile_in_use", return_value=True):
                with self.assertRaises(BrowserProfileLockedError) as ctx:
                    ensure_profile_unlocked(prof)
                self.assertEqual(str(ctx.exception), PROFILE_LOCKED_MESSAGE)
                self.assertTrue(lock.exists())

            with patch("core.browser_session.is_profile_in_use", return_value=False):
                ensure_profile_unlocked(prof)
                self.assertFalse(lock.exists())

    def test_strict_dom_checks_reject_guest_mode(self):
        # ChatGPT guest mode shows login button — must return False
        page_guest = MagicMock()
        page_guest.url = "https://chatgpt.com/"
        login_btn = MagicMock()
        login_btn.is_visible.return_value = True
        page_guest.query_selector.side_effect = lambda sel: login_btn if "login-button" in sel else None
        self.assertFalse(check_chatgpt_authenticated(page_guest))

        # ChatGPT signed in has profile-button and no login CTA
        page_authed = MagicMock()
        page_authed.url = "https://chatgpt.com/"
        profile_btn = MagicMock()
        profile_btn.is_visible.return_value = True
        page_authed.query_selector.side_effect = lambda sel: profile_btn if "profile-button" in sel else None
        self.assertTrue(check_chatgpt_authenticated(page_authed))

        # Gemini signed out / ServiceLogin redirect
        page_g_out = MagicMock()
        page_g_out.url = "https://accounts.google.com/v3/signin"
        self.assertFalse(check_gemini_authenticated(page_g_out))

    def test_thumbnail_generators_have_no_cartoon_hardcode_or_duplicate_method(self):
        g_src = (ROOT / "core" / "gemini_thumbnail.py").read_text(encoding="utf-8")
        c_src = (ROOT / "core" / "chatgpt_thumbnail.py").read_text(encoding="utf-8")
        self.assertEqual(g_src.count("def _wait_and_download_image("), 1)
        self.assertNotIn("cartoon character presenter", g_src)
        self.assertNotIn("cartoon character presenter", c_src)
        self.assertNotIn("@createimage", c_src)


class GlobalUiPolishTests(unittest.TestCase):
    def test_models_hub_button_states_and_browser_action(self):
        from PyQt6.QtWidgets import QApplication
        from ui.models_hub_view import ModelsHubView

        app = QApplication.instance() or QApplication(sys.argv)
        host = MagicMock()
        host.lang_combo.currentText.return_value = "Japanese (ja)"
        hub = ModelsHubView(host)
        try:
            # Undownloaded row selected
            hub._ollama_installed = []
            hub._populate_ollama_table()
            hub.tbl_ollama.selectRow(0)
            hub._sync_ollama_row_buttons()
            self.assertTrue(hub.btn_pull_ollama.isEnabled())
            self.assertFalse(hub.btn_use_ollama.isEnabled())
            self.assertFalse(hub.btn_warm_ollama.isEnabled())
            self.assertFalse(hub.btn_delete_ollama.isEnabled())

            # Installed row selected
            hub._ollama_installed = [{"name": "llama3.1:8b"}]
            hub._populate_ollama_table()
            hub.tbl_ollama.selectRow(0)
            hub._sync_ollama_row_buttons()
            self.assertFalse(hub.btn_pull_ollama.isEnabled())
            self.assertTrue(hub.btn_use_ollama.isEnabled())
            self.assertTrue(hub.btn_warm_ollama.isEnabled())
            self.assertTrue(hub.btn_delete_ollama.isEnabled())

            # Browser ready shows "Check / Sign In" instead of "Download Chrome"
            hub._deps = {
                "browser": {"ready": True, "status": "Ready", "detail": "Google Chrome + Playwright driver ready"},
                "ollama": {"installed": False, "running": False, "status": "Not Installed", "detail": ""},
            }
            hub._paint_dependencies()
            self.assertEqual(hub._dep_rows["browser"]["btn"].text(), "Check / Sign In")
        finally:
            hub.shutdown_workers()
            hub.close()
            hub.deleteLater()
            app.processEvents()

    def test_thumbnail_engine_card_defaults_and_honest_badges(self):
        from PyQt6.QtWidgets import QApplication
        from ui.thumbnail_engine_card import ThumbnailEngineCard

        app = QApplication.instance() or QApplication(sys.argv)
        host = MagicMock()
        with tempfile.TemporaryDirectory() as tmp:
            with patch("core.browser_session.user_data_root", return_value=Path(tmp)):
                card = ThumbnailEngineCard(host)
                try:
                    self.assertEqual(card.current_browser_provider(), "gemini")
                    self.assertTrue(hasattr(card, "btn_test_thumbnail"))
                    self.assertTrue(hasattr(card, "btn_verify_session"))
                    self.assertIn("Sign-in Required", card.lbl_gemini_status.text())
                    self.assertIn("Sign-in Required", card.lbl_chatgpt_status.text())
                finally:
                    card.shutdown_workers()
                    card.close()
                    card.deleteLater()
                    app.processEvents()

    def test_setup_wizard_installed_model_state_and_no_raw_compute(self):
        from PyQt6.QtWidgets import QApplication
        from ui.setup_wizard import SetupWizard

        app = QApplication.instance() or QApplication(sys.argv)
        wiz = SetupWizard()
        try:
            with patch("ui.setup_wizard.model_is_installed", return_value=True):
                wiz._on_scan(
                    {
                        "cpu_name": "Test CPU",
                        "cpu_physical_cores": 8,
                        "ram_total_gb": 16,
                        "disk_free_gb": 100,
                        "gpu_name": "Test GPU",
                        "vram_total_gb": 8,
                        "cuda_usable": True,
                        "ffmpeg_ready": True,
                        "recommendation": {
                            "chip": "GPU Ready",
                            "whisper_model": "medium",
                            "device": "cuda",
                            "compute_type": "int8_float16",
                            "suggest_cloud": False,
                        },
                    }
                )
            self.assertNotIn("int8_float16", wiz.lbl_model.text())
            self.assertIn("Ready on this PC", wiz.lbl_dl.text())
            self.assertEqual(wiz.dl_progress.value(), 100)
            self.assertFalse(wiz.btn_dl.isEnabled())
            self.assertFalse(wiz.btn_dl.isVisible())
        finally:
            wiz.close()
            wiz.deleteLater()
            app.processEvents()

    def test_model_manager_header_is_global(self):
        from PyQt6.QtWidgets import QApplication
        from ui.model_manager_widget import ModelManagerWidget

        app = QApplication.instance() or QApplication(sys.argv)
        mm = ModelManagerWidget(MagicMock())
        try:
            headers = [mm.table.horizontalHeaderItem(i).text() for i in range(mm.table.columnCount())]
            self.assertEqual(headers, ["Model", "Size", "Speed & Accuracy", "Status", "Action"])
        finally:
            if mm._scan is not None and mm._scan.isRunning():
                mm._scan.wait(2000)
            mm.close()
            mm.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
