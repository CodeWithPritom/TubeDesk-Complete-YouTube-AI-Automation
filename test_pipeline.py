import os
import sys
import tempfile
import unittest
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.file_manager import sanitize_filename, safe_rename_video, export_seo_metadata
from core.seo_generator import SEOGenerator, clean_youtube_text
from core.image_generator import clean_prompt_for_image_api


class TestYouTubeSEOPipeline(unittest.TestCase):
    
    def test_sanitize_filename(self):
        dirty_title = 'How To Build AI Apps? <2026> | Step-by-Step "Complete" Guide: Free*'
        clean = sanitize_filename(dirty_title)
        self.assertNotIn("?", clean)
        self.assertNotIn("<", clean)
        self.assertNotIn(">", clean)
        self.assertNotIn("|", clean)
        self.assertNotIn('"', clean)
        self.assertNotIn(":", clean)
        self.assertNotIn("*", clean)
        self.assertEqual(clean, "How To Build AI Apps 2026 Step-by-Step Complete Guide Free")

    def test_safe_rename_and_export(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a mock video file
            mock_video = Path(tmpdir) / "original_video.mp4"
            mock_video.write_bytes(b"dummy video data")

            # Test renaming
            new_title = "My Super Viral Video: 100x Growth"
            success, new_path, msg = safe_rename_video(str(mock_video), new_title)
            self.assertTrue(success)
            self.assertTrue(Path(new_path).exists())
            self.assertEqual(Path(new_path).name, "My Super Viral Video 100x Growth.mp4")

            # Test collision handling: create another file with old name and rename to same title
            mock_video_2 = Path(tmpdir) / "original_video_2.mp4"
            mock_video_2.write_bytes(b"dummy video data 2")
            success_2, new_path_2, _ = safe_rename_video(str(mock_video_2), new_title)
            self.assertTrue(success_2)
            self.assertEqual(Path(new_path_2).name, "My Super Viral Video 100x Growth (1).mp4")

            # Test export metadata
            dummy_seo = {
                "title": "My Super Viral Video 100x Growth",
                "description": "00:00 - Intro\n01:30 - Strategy",
                "tags": "growth, youtube, ai",
                "thumbnail_prompt": "Cinematic portrait with neon lighting",
                "category_suggestion": "Science & Technology"
            }
            dummy_transcript = {
                "text": "Welcome everyone to today's video where we talk about AI growth.",
                "duration": 90.0
            }

            txt_p, json_p = export_seo_metadata(new_path, dummy_seo, dummy_transcript)
            self.assertTrue(Path(txt_p).exists())
            self.assertTrue(Path(json_p).exists())

    def test_seo_json_parsing(self):
        generator = SEOGenerator(api_key="test_key")
        mock_groq_json = """```json
{
  "title": "Build AI Agents in Python (Full 2026 Tutorial)",
  "summary": "Learn how to build AI agents from scratch using Python.",
  "description": "00:00 - Intro\\n02:15 - Architecture\\n05:00 - Code",
  "tags": ["python", "ai agents", "machine learning"],
  "thumbnail_prompt": "Futuristic robot coding at desktop, dramatic blue lighting",
  "category_suggestion": "Education"
}
```"""
        parsed = generator._parse_json_response(mock_groq_json)
        self.assertEqual(parsed["title"], "Build AI Agents in Python (Full 2026 Tutorial)")
        self.assertIn("00:00 - Intro", parsed["description"])

    def test_clean_youtube_text(self):
        dirty_desc = "**Summary**\nThis is a lecture.\n\n**Key Takeaways**\n- Point 1\n\n**Timestamps**\n00:00 - Intro"
        cleaned = clean_youtube_text(dirty_desc)
        self.assertNotIn("**", cleaned)
        self.assertIn("📌 SUMMARY", cleaned)
        self.assertIn("⏱️ TIMESTAMPS", cleaned)

    def test_clean_prompt_for_image_api(self):
        mj_prompt = "Professional studio, presenter pointing to board, 8k resolution --ar 16:9 --v 6.0"
        cleaned = clean_prompt_for_image_api(mj_prompt)
        self.assertNotIn("--ar", cleaned)
        self.assertNotIn("--v", cleaned)
        self.assertIn("Professional studio", cleaned)

    def test_organize_video_bundle(self):
        from core.file_manager import organize_video_bundle
        with tempfile.TemporaryDirectory() as tmpdir:
            test_vid = Path(tmpdir) / "lecture1.mp4"
            test_vid.write_bytes(b"dummy mp4 data")

            dummy_seo = {
                "title": "Demand and Supply Explained Market Forces in 13 Minutes",
                "description": "📌 SUMMARY\nComplete lecture.",
                "tags": "economics, microeconomics",
                "thumbnail_prompt": "Classroom chalkboard diagram --ar 16:9 --v 6.0",
                "category_suggestion": "Education"
            }
            dummy_trans = {"text": "Hello world lecture", "duration": 120.0}

            res = organize_video_bundle(
                video_path=str(test_vid),
                seo_title=dummy_seo["title"],
                seo_data=dummy_seo,
                transcript_data=dummy_trans
            )

            bundle_dir = Path(res["bundle_dir"])
            self.assertTrue(bundle_dir.exists())
            self.assertTrue(bundle_dir.is_dir())
            self.assertTrue(Path(res["video_path"]).exists())
            self.assertTrue(Path(res["txt_path"]).exists())
            self.assertTrue(Path(res["json_path"]).exists())
            self.assertEqual(Path(res["video_path"]).parent, bundle_dir)


    def test_bundle_loader(self):
        from core.bundle_loader import scan_processed_bundle_folders
        with tempfile.TemporaryDirectory() as tmpdir:
            bundle_folder = Path(tmpdir) / "Microeconomics 101"
            bundle_folder.mkdir()
            (bundle_folder / "Microeconomics 101.mp4").write_bytes(b"dummy video")
            (bundle_folder / "Microeconomics 101_metadata.json").write_text(
                '{"seo": {"title": "Microeconomics 101 Explained", "description": "Lecture", "tags": "economics"}}',
                encoding="utf-8"
            )
            (bundle_folder / "Microeconomics 101_thumbnail.jpg").write_bytes(b"dummy image")

            bundles = scan_processed_bundle_folders(tmpdir)
            self.assertEqual(len(bundles), 1)
            self.assertEqual(bundles[0]["title"], "Microeconomics 101 Explained")
            self.assertTrue(bundles[0]["thumbnail_path"].endswith("thumbnail.jpg"))


if __name__ == "__main__":
    unittest.main()
