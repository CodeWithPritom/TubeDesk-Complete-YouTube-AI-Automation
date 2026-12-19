import os
import sys
import json
import tempfile
import unittest
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.file_manager import (
    sanitize_filename,
    safe_rename_video,
    export_seo_metadata,
    organize_video_bundle,
    scan_directory_for_videos,
)
from core.seo_generator import (
    SEOGenerator,
    clean_youtube_text,
    smart_truncate_transcript,
)
from core.image_generator import (
    clean_prompt_for_image_api,
)
from core.bundle_loader import (
    scan_processed_bundle_folders,
)
from core.system_monitor import (
    get_system_stats,
)
from core.youtube_uploader import (
    YouTubeUploader,
)
from config import (
    find_client_secrets_file,
    CUSTOM_DESCRIPTION_FOOTER,
)


class ComprehensiveQATestSuite(unittest.TestCase):
    """
    Complete Quality Assurance test suite verifying all core functions,
    edge cases, error handling, and data integrity.
    """

    # ----------------------------------------------------------------------
    # 1. FILE MANAGER & SANITIZATION TESTS
    # ----------------------------------------------------------------------
    def test_sanitize_filename_edge_cases(self):
        # Test extreme symbols and Windows forbidden characters
        test_cases = [
            ('How To Code: Part 1? <New> "2026" | Free / Fast * Guide', 'How To Code Part 1 New 2026 Free Fast Guide'),
            ('...Leading and Trailing Dots...', 'Leading and Trailing Dots'),
            ('   Extra    Spaces   Everywhere   ', 'Extra Spaces Everywhere'),
            ('বাংলা ও English লেকচার: ১০০% কার্যকরী!', 'বাংলা ও English লেকচার ১০০% কার্যকরী!'),
            ('CON.mp4', 'CON.mp4'),  # Windows reserved device name handling
            ('', 'Untitled_Video'),  # Empty string handling
            ('   ', 'Untitled_Video'),  # Whitespace only handling
        ]
        for dirty, expected_sub in test_cases:
            cleaned = sanitize_filename(dirty)
            self.assertNotIn("?", cleaned)
            self.assertNotIn("<", cleaned)
            self.assertNotIn(">", cleaned)
            self.assertNotIn("|", cleaned)
            self.assertNotIn('"', cleaned)
            self.assertNotIn(":", cleaned)
            self.assertNotIn("*", cleaned)
            self.assertNotIn("/", cleaned)
            self.assertNotIn("\\", cleaned)
            self.assertTrue(len(cleaned) > 0)

    def test_organize_video_bundle_complete_workflow(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            video_file = tmp_path / "raw_lecture_video.mp4"
            video_file.write_bytes(b"Simulated MP4 binary stream")

            seo_data = {
                "title": "Demand & Supply Explained: Market Forces in 13 Minutes",
                "summary": "Learn market equilibrium in microeconomics.",
                "description": "📌 SUMMARY\nDetailed overview.\n\n📚 KEY TAKEAWAYS\n- Shift in demand",
                "tags": "economics, microeconomics, demand, supply",
                "thumbnail_prompt": "Clean lecture blackboard --ar 16:9 --v 6.0",
                "category_suggestion": "Education"
            }
            trans_data = {
                "text": "Hello and welcome to microeconomics lecture 5 on demand and supply.",
                "duration": 180.5
            }

            res = organize_video_bundle(
                video_path=str(video_file),
                seo_title=seo_data["title"],
                seo_data=seo_data,
                transcript_data=trans_data,
                auto_rename=True,
                auto_export=True
            )

            bundle_dir = Path(res["bundle_dir"])
            self.assertTrue(bundle_dir.exists())
            self.assertTrue(bundle_dir.is_dir())

            # Check video file moved and renamed into bundle folder
            dest_video = Path(res["video_path"])
            self.assertTrue(dest_video.exists())
            self.assertEqual(dest_video.parent, bundle_dir)
            self.assertEqual(dest_video.name, "Demand & Supply Explained Market Forces in 13 Minutes.mp4")

            # Check TXT SEO card generated
            txt_card = Path(res["txt_path"])
            self.assertTrue(txt_card.exists())
            content = txt_card.read_text(encoding="utf-8")
            self.assertIn("Demand & Supply Explained", content)
            self.assertIn("KEY TAKEAWAYS", content)

            # Check JSON metadata generated
            json_card = Path(res["json_path"])
            self.assertTrue(json_card.exists())
            with open(json_card, "r", encoding="utf-8") as f:
                loaded_json = json.load(f)
            self.assertEqual(loaded_json["seo"]["title"], seo_data["title"])

    # ----------------------------------------------------------------------
    # 2. SEO GENERATOR & MARKDOWN SANITIZER TESTS
    # ----------------------------------------------------------------------
    def test_clean_youtube_text(self):
        dirty_inputs = [
            ("**Summary**\nThis is a summary.\n\n**Key Takeaways**\n- Item 1\n**Timestamps**\n00:00 - Start\n**Hashtags**\n#Tag",
             ["📌 SUMMARY", "📚 KEY TAKEAWAYS", "⏱️ TIMESTAMPS", "🏷️ HASHTAGS"]),
            ("### Header 3\n# Big Header\n__Bold text__ and **More Bold**",
             ["Header 3", "Big Header", "Bold text", "More Bold"]),
            (None, []),
            ("", [])
        ]

        for dirty, expected_keywords in dirty_inputs:
            cleaned = clean_youtube_text(dirty)
            if dirty:
                self.assertNotIn("**", cleaned)
                self.assertNotIn("__", cleaned)
                for kw in expected_keywords:
                    self.assertIn(kw, cleaned)

    def test_smart_truncate_transcript(self):
        # Short transcript test
        short_text = "[00:00] Intro\n[01:00] Point 1\n[02:00] Outro"
        self.assertEqual(smart_truncate_transcript(short_text, max_chars=1000), short_text)

        # Huge transcript test (simulate 50,000 character lecture)
        huge_lines = [f"[{i:02d}:00] Line number {i} with detailed lecture notes and explanations." for i in range(500)]
        huge_text = "\n".join(huge_lines)
        truncated = smart_truncate_transcript(huge_text, max_chars=5000)
        self.assertLessEqual(len(truncated), 5000)
        self.assertIn("[00:00]", truncated)  # Intro preserved
        self.assertIn("Transcript sampled for token optimization", truncated)  # Sample marker

    def test_seo_json_robust_parsing(self):
        generator = SEOGenerator(api_key="test_dummy_key")
        
        # Test 1: Markdown wrapped JSON
        json_markdown = """```json
{
  "title": "Clean Title Here",
  "summary": "Engaging synopsis",
  "description": "Full description",
  "tags": ["tag1", "tag2", "tag3"],
  "thumbnail_prompt": "Clean studio portrait --ar 16:9 --v 6.0",
  "category_suggestion": "Education"
}
```"""
        p1 = generator._parse_json_response(json_markdown)
        self.assertEqual(p1["title"], "Clean Title Here")
        self.assertEqual(p1["tags"], "tag1, tag2, tag3")

        # Test 2: Raw JSON with extra whitespace
        json_raw = '   { "title": "Raw Title", "summary": "s", "description": "d", "tags": "t1, t2" }   '
        p2 = generator._parse_json_response(json_raw)
        self.assertEqual(p2["title"], "Raw Title")

    # ----------------------------------------------------------------------
    # 3. AI THUMBNAIL PROMPT CLEANER TESTS
    # ----------------------------------------------------------------------
    def test_clean_prompt_for_image_api(self):
        prompts = [
            ("Academic chalkboard diagram of Consumer Surplus, studio lighting --ar 16:9 --v 6.0",
             "Academic chalkboard diagram of Consumer Surplus, studio lighting"),
            ("Tech presenter pointing to cloud diagram --ar 16:9 --stylize 250 --chaos 10 --v 5.2",
             "Tech presenter pointing to cloud diagram"),
            ("", "Educational YouTube thumbnail, professional studio lighting, 16:9 widescreen")
        ]
        for dirty, expected_clean in prompts:
            res = clean_prompt_for_image_api(dirty)
            self.assertNotIn("--ar", res)
            self.assertNotIn("--v", res)
            self.assertNotIn("--stylize", res)
            self.assertNotIn("--chaos", res)
            self.assertEqual(res, expected_clean)

    # ----------------------------------------------------------------------
    # 4. BUNDLE LOADER BATCH SCANNING TESTS
    # ----------------------------------------------------------------------
    def test_bundle_loader_directory_scanning(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)

            # Folder 1: Valid Bundle
            b1 = tmp_path / "Lecture 1 Demand"
            b1.mkdir()
            (b1 / "Lecture 1 Demand.mp4").write_bytes(b"vid1")
            (b1 / "Lecture 1 Demand_metadata.json").write_text(
                json.dumps({
                    "seo": {
                        "title": "Demand & Supply Masterclass",
                        "description": "Full lecture notes",
                        "tags": "demand, supply"
                    }
                }),
                encoding="utf-8"
            )
            (b1 / "Lecture 1 Demand_thumbnail.jpg").write_bytes(b"img1")

            # Folder 2: Valid Bundle
            b2 = tmp_path / "Lecture 2 Elasticity"
            b2.mkdir()
            (b2 / "Lecture 2 Elasticity.mp4").write_bytes(b"vid2")
            (b2 / "Lecture 2 Elasticity_SEO.txt").write_text("[📌 TITLE]\nPrice Elasticity Guide\n---\nNotes", encoding="utf-8")

            # Folder 3: Empty/Invalid Folder (should be ignored)
            b3 = tmp_path / "Random_Empty_Folder"
            b3.mkdir()

            bundles = scan_processed_bundle_folders(str(tmp_path))
            self.assertEqual(len(bundles), 2)
            
            titles = [b["title"] for b in bundles]
            self.assertIn("Demand & Supply Masterclass", titles)
            self.assertIn("Price Elasticity Guide", titles)

    # ----------------------------------------------------------------------
    # 5. CONFIGURATION & CLIENT SECRETS AUTO-DISCOVERY
    # ----------------------------------------------------------------------
    def test_client_secrets_auto_discovery(self):
        detected_path = find_client_secrets_file()
        self.assertTrue(len(detected_path) > 0)
        self.assertTrue(Path(detected_path).exists())

    # ----------------------------------------------------------------------
    # 6. SYSTEM MONITOR HEALTH CHECK
    # ----------------------------------------------------------------------
    def test_system_stats_structure(self):
        stats = get_system_stats()
        self.assertIn("cpu_pct", stats)
        self.assertIn("ram_used_gb", stats)
        self.assertIn("ram_total_gb", stats)
        self.assertIn("gpu", stats)
        self.assertIn("available", stats["gpu"])


if __name__ == "__main__":
    unittest.main()
