"""
Comprehensive QA Unit Test Suite for AI Thumbnail Generation, Retries & Fallbacks.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from core.image_generator import (
    clean_prompt_for_image_api,
    generate_branded_fallback_thumbnail,
    generate_pollinations_thumbnail,
    generate_ai_thumbnail,
)


class TestThumbnailResilience(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()

    def tearDown(self):
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_clean_prompt_for_image_api(self):
        raw = "Educational YouTube thumbnail --ar 16:9 --v 6.0 --chaos 20 vibrant"
        cleaned = clean_prompt_for_image_api(raw)
        self.assertNotIn("--ar", cleaned)
        self.assertNotIn("--v", cleaned)
        self.assertIn("vibrant", cleaned)

    def test_generate_branded_fallback_thumbnail(self):
        out_path = os.path.join(self.test_dir, "test_branded_thumb.jpg")
        char_path = str(Path(__file__).resolve().parent / "character" / "cartoonize image.jpeg")
        
        ok, res_path = generate_branded_fallback_thumbnail(
            title="Demand and Supply Explained (Bengali)",
            output_path=out_path,
            character_image_path=char_path,
            badge_text="FULL GUIDE"
        )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_path))
        self.assertGreater(os.path.getsize(out_path), 5000)

    def test_generate_branded_fallback_thumbnail_without_character(self):
        out_path = os.path.join(self.test_dir, "test_no_char_thumb.jpg")
        ok, res_path = generate_branded_fallback_thumbnail(
            title="Python Tutorial Lecture 1",
            output_path=out_path,
            character_image_path="/non_existent/avatar.png"
        )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_path))
        self.assertGreater(os.path.getsize(out_path), 3000)

    @patch("urllib.request.urlopen")
    def test_pollinations_with_online_failure_falls_back_to_branded(self, mock_urlopen):
        mock_urlopen.side_effect = Exception("HTTP Error 402: Payment Required")
        out_path = os.path.join(self.test_dir, "fallback_thumb.jpg")

        progress_msgs = []
        def _cb(pct, msg):
            progress_msgs.append(msg)

        ok, path = generate_pollinations_thumbnail(
            prompt="Market forces and price equilibrium",
            output_path=out_path,
            progress_callback=_cb,
            fallback_title="Market Forces & Price Equilibrium"
        )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_path))
        self.assertGreater(os.path.getsize(out_path), 3000)
        self.assertTrue(any("Online AI notice" in m or "Generating high-definition" in m for m in progress_msgs))

    @patch("core.image_generator.generate_chatgpt_thumbnail")
    def test_generate_ai_thumbnail_chatgpt_retry_on_attempt1_failure(self, mock_chatgpt):
        out_path = os.path.join(self.test_dir, "chatgpt_retry.jpg")

        # Attempt 1 fails, Attempt 2 succeeds
        def mock_effect(*args, **kwargs):
            if mock_chatgpt.call_count == 1:
                return False, "Temporary connection timeout"
            # Second call writes dummy file and succeeds
            with open(out_path, "wb") as f:
                f.write(b"fake_image_bytes_1234567890" * 300)
            return True, out_path

        mock_chatgpt.side_effect = mock_effect

        progress_msgs = []
        def _cb(pct, msg):
            progress_msgs.append(msg)

        ok, path = generate_ai_thumbnail(
            seo_title="Lecture 1: Microeconomics",
            thumbnail_prompt="Microeconomics board diagram",
            output_path=out_path,
            engine_choice="chatgpt",
            progress_callback=_cb
        )
        self.assertTrue(ok)
        self.assertEqual(mock_chatgpt.call_count, 2)
        self.assertTrue(any("Retrying ChatGPT" in m for m in progress_msgs))


if __name__ == "__main__":
    unittest.main()
