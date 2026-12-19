"""
Master QA End-to-End Test Suite for YouTube SEO Automation Studio.
Validates all backend engines, AI pipelines, file operations, thumbnail managers, and UI components.
"""

import os
import sys
import json
import unittest
from pathlib import Path

# Force offscreen platform for headless test execution
os.environ["QT_QPA_PLATFORM"] = "offscreen"

# Ensure project root is in sys.path
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from PyQt6.QtWidgets import QApplication

from config import (
    DEFAULT_WHISPER_MODEL,
    DEFAULT_WHISPER_DEVICE,
    DEFAULT_WHISPER_COMPUTE_TYPE,
    DEFAULT_GROQ_MODEL,
    PRIMARY_GROQ_KEY,
    FALLBACK_GROQ_KEY,
    GROQ_API_KEYS,
    SEO_SYSTEM_PROMPT,
    CUSTOM_DESCRIPTION_FOOTER,
)
from core.system_monitor import get_system_stats
from core.transcriber import (
    clean_transcript_script,
    is_garbage_segment,
    format_timestamp,
    VideoTranscriber,
)
from core.seo_generator import (
    SEOGenerator,
    clean_youtube_text,
    smart_truncate_transcript,
)
from core.file_manager import (
    sanitize_filename,
    safe_rename_video,
    export_seo_metadata,
    organize_video_bundle,
)
from core.bundle_loader import scan_processed_bundle_folders
from core.image_generator import generate_ai_thumbnail
from core.gemini_thumbnail import GeminiThumbnailGenerator, _cleanup_profile_locks, _find_character_image
from core.chatgpt_thumbnail import ChatGPTThumbnailGenerator
from core.youtube_uploader import YouTubeUploader
from ui.desktop_app import DesktopMainWindow


class MasterBackendQATestSuite(unittest.TestCase):

    # ==========================================================================
    # 1. SYSTEM MONITOR & HARDWARE
    # ==========================================================================
    def test_01_system_monitor(self):
        stats = get_system_stats()
        self.assertIn("gpu", stats)
        self.assertIn("ram_total_gb", stats)
        self.assertIn("ram_used_gb", stats)
        self.assertIn("cpu_pct", stats)
        self.assertGreater(stats["ram_total_gb"], 0)

    # ==========================================================================
    # 2. CONFIGURATION & ENVIRONMENT
    # ==========================================================================
    def test_02_config_integrity(self):
        self.assertIsInstance(DEFAULT_WHISPER_MODEL, str)
        self.assertIsInstance(DEFAULT_WHISPER_DEVICE, str)
        self.assertIsInstance(DEFAULT_WHISPER_COMPUTE_TYPE, str)
        self.assertIsInstance(GROQ_API_KEYS, list)
        # Keys come only from env / UI — empty list is valid for OSS (BYOK)
        self.assertTrue(all(isinstance(k, str) and k for k in GROQ_API_KEYS))
        self.assertIsInstance(CUSTOM_DESCRIPTION_FOOTER, str)
        # Source must not embed secrets or a personal brand footer
        config_src = (ROOT_DIR / "config.py").read_text(encoding="utf-8")
        self.assertNotIn("gsk_", config_src)
        self.assertNotIn("CodeWithPritom", config_src)
        self.assertNotIn("catalyst-smart-classroom", config_src)

    # ==========================================================================
    # 3. TRANSCRIBER & SCRIPT CLEANERS
    # ==========================================================================
    def test_03_transcriber_script_cleaner(self):
        # Bengali preservation
        sample_bn = "আজকে আমরা শিখবো Consumer Surplus এবং Market Efficiency।"
        cleaned_bn = clean_transcript_script(sample_bn, "bn")
        self.assertIn("Consumer Surplus", cleaned_bn)
        self.assertIn("শিখবো", cleaned_bn)

        # Foreign script removal (Telugu/Kannada/Tamil removal)
        sample_mixed = "বাংলা কথা এবং Telugu అఆఇঈ এবং Kannada ಅಆಇ এবং Tamil தமிழ்"
        cleaned_mixed = clean_transcript_script(sample_mixed, "bn")
        self.assertIn("বাংলা কথা", cleaned_mixed)
        self.assertNotIn("అఆఇঈ", cleaned_mixed)
        self.assertNotIn("தமிழ்", cleaned_mixed)

        # Repetition loop collapse
        sample_loop = "deadweight deadweight deadweight deadweight deadweight"
        cleaned_loop = clean_transcript_script(sample_loop, "bn")
        self.assertEqual(cleaned_loop, "deadweight")

        # Bengali character loop collapse
        sample_char_loop = "বেরেররেররেররেররেররেররেররেররের"
        cleaned_char = clean_transcript_script(sample_char_loop, "bn")
        self.assertLess(len(cleaned_char), 10)

    def test_04_garbage_segment_detection(self):
        # Valid segments
        self.assertFalse(is_garbage_segment("Hello Good People, Welcome To My Channel"))
        self.assertFalse(is_garbage_segment("So what is consumer surplus"))
        self.assertFalse(is_garbage_segment("এই প্রশ্নটি নিজে সমাধান করার চেষ্টা করো"))

        # Pause noise / Unicode hallucinations
        self.assertTrue(is_garbage_segment("বের়্ো র ুু় র"))
        self.assertTrue(is_garbage_segment("ইূর"))
        self.assertTrue(is_garbage_segment("࠸ৎর"))
        self.assertTrue(is_garbage_segment("র"))
        self.assertTrue(is_garbage_segment("ࠤৈর"))
        self.assertTrue(is_garbage_segment("   "))

    def test_05_timestamp_formatting(self):
        self.assertEqual(format_timestamp(0), "00:00")
        self.assertEqual(format_timestamp(65), "01:05")
        self.assertEqual(format_timestamp(3665), "01:01:05")

    # ==========================================================================
    # 4. SEO GENERATOR & PARSING
    # ==========================================================================
    def test_06_clean_youtube_text(self):
        text_with_markdown = "**📌 SUMMARY:** This is a **bold** statement with *italics* and # Header"
        cleaned = clean_youtube_text(text_with_markdown)
        self.assertNotIn("**", cleaned)
        self.assertNotIn("`", cleaned)
        self.assertIn("SUMMARY:", cleaned)

    def test_07_smart_truncate_transcript(self):
        short_t = "Short transcript"
        self.assertEqual(smart_truncate_transcript(short_t, 1000), short_t)
        
        long_t = "\n".join([f"[{i:02d}:00] Line of speech {i}" for i in range(100)])
        truncated = smart_truncate_transcript(long_t, max_chars=400)
        self.assertLessEqual(len(truncated), 400)

    def test_08_seo_generator_instantiation(self):
        # Accepts multiple argument formats cleanly
        gen1 = SEOGenerator()
        self.assertIsNotNone(gen1)
        
        gen2 = SEOGenerator(api_keys=["gsk_test1", "gsk_test2"], default_model="llama-3.3-70b-versatile")
        self.assertEqual(gen2.model, "llama-3.3-70b-versatile")
        self.assertIn("gsk_test1", gen2.api_keys)

    # ==========================================================================
    # 5. FILE ORGANIZER & EXPORT
    # ==========================================================================
    def test_09_sanitize_filename(self):
        raw = 'Consumer vs. Producer: Surplus & Market / Impact? * "100%"'
        sanitized = sanitize_filename(raw)
        self.assertNotIn(":", sanitized)
        self.assertNotIn("/", sanitized)
        self.assertNotIn("?", sanitized)
        self.assertNotIn("*", sanitized)
        self.assertNotIn('"', sanitized)

    def test_10_organize_video_bundle_and_export(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            test_vid = Path(tmpdir) / "test_raw_video.mp4"
            test_vid.write_text("dummy video content")

            seo_title = "Python OOP Masterclass Full Guide Bengali"
            seo_data = {
                "title": seo_title,
                "summary": "Full overview of Python OOP",
                "description": "📌 SUMMARY:\nPython OOP Complete course.\n\n📚 KEY TAKEAWAYS:\n- Classes\n- Objects",
                "tags": "python, oop, classes, objects",
                "thumbnail_prompt": "Presenter pointing at Python code board --ar 16:9 --v 6.0",
                "category_suggestion": "Education"
            }
            transcript_data = {
                "text": "Complete transcript text",
                "timestamped_text": "[00:00] Intro\n[05:00] Classes"
            }

            res = organize_video_bundle(
                video_path=str(test_vid),
                seo_title=seo_title,
                seo_data=seo_data,
                transcript_data=transcript_data,
                auto_rename=True,
                auto_export=True
            )

            self.assertTrue(os.path.exists(res["bundle_dir"]))
            self.assertTrue(os.path.exists(res["video_path"]))
            self.assertTrue(os.path.exists(res["txt_path"]))
            self.assertTrue(os.path.exists(res["json_path"]))

            # Scan bundle folders
            found_bundles = scan_processed_bundle_folders(tmpdir)
            self.assertEqual(len(found_bundles), 1)
            self.assertEqual(found_bundles[0]["title"], seo_title)

    # ==========================================================================
    # 6. THUMBNAIL GENERATOR ENGINES & CHARACTER DETECTION
    # ==========================================================================
    def test_11_character_image_detection(self):
        char_img = _find_character_image()
        if os.path.exists("character"):
            self.assertIsNotNone(char_img)
            self.assertTrue(os.path.exists(char_img))

    def test_12_profile_lock_cleaner(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp_prof:
            lockfile = Path(tmp_prof) / "SingletonLock"
            lockfile.write_text("12345")
            self.assertTrue(lockfile.exists())
            
            _cleanup_profile_locks(tmp_prof)
            self.assertFalse(lockfile.exists())


class MasterUIQATestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.window = DesktopMainWindow()
        if hasattr(self.window, "monitor_timer"):
            self.window.monitor_timer.stop()

    def tearDown(self):
        self.window.close()

    def test_13_desktop_ui_integration(self):
        # Test theme toggle
        self.window._apply_theme("dark")
        self.assertEqual(self.window.current_theme, "dark")
        self.window._apply_theme("light")
        self.assertEqual(self.window.current_theme, "light")

        # Manually add item
        dummy_v = {"name": "test_video.mp4", "path": "E:/test_video.mp4", "size_mb": 50.0}
        self.window.video_queue.append(dummy_v)
        self.window._refresh_table()
        self.assertEqual(self.window.table.rowCount(), 1)

        # Test deliverable display
        dummy_deliverable = {
            "video_index": 0,
            "filename": "test_video.mp4",
            "original_path": "E:/test_video.mp4",
            "final_video_path": "E:/test_video.mp4",
            "bundle_folder": "E:/",
            "seo": {
                "title": "Master React Hooks in 15 Minutes",
                "description": "📌 SUMMARY:\nComplete React Hooks guide",
                "tags": "react, javascript, hooks",
                "thumbnail_prompt": "React code display --ar 16:9 --v 6.0"
            },
            "transcript": {"text": "All transcribed audio content here."},
            "status": "Success"
        }
        self.window.combo_inspect_video.addItem("test_video.mp4")
        self.window.combo_inspect_video.setCurrentIndex(0)
        self.window.processed_results[0] = dummy_deliverable
        self.window._display_video_deliverables(dummy_deliverable)

        self.assertEqual(self.window.insp_title.text(), "Master React Hooks in 15 Minutes")
        self.assertIn("React Hooks guide", self.window.insp_desc.toPlainText())
        self.assertEqual(self.window.insp_tags.toPlainText(), "react, javascript, hooks")

        # Test YouTube uploader queue
        self.window._send_current_to_uploader()
        self.assertEqual(len(self.window.youtube_upload_items), 1)
        self.assertEqual(self.window.yt_table.item(0, 1).text(), "⏳ Ready")
        self.assertEqual(self.window.yt_table.item(0, 2).text(), "Master React Hooks in 15 Minutes")

        # Test Intro Merger UI components
        self.assertTrue(hasattr(self.window, "chk_auto_intro"))
        self.assertTrue(hasattr(self.window, "txt_intro_path"))
        self.assertTrue(hasattr(self.window, "intro_card"))
        self.window.chk_auto_intro.setChecked(True)
        self.assertTrue(self.window.intro_card.isEnabled())
        self.window.chk_auto_intro.setChecked(False)
        self.assertFalse(self.window.intro_card.isEnabled())


if __name__ == "__main__":
    unittest.main()
