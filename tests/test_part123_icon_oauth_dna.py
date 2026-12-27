"""Tests for Part 1 (multi-res icon + installer refresh), Part 2 (OAuth JSON validator),
and Part 3 (YouTube Channel DNA deterministic & AI auto-fill orchestrator).
"""

from __future__ import annotations

import json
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


class TestPart1BrandIconAndInstaller(unittest.TestCase):
    def test_tubedesk_ico_has_7_sizes_and_no_stale_vidstudio_ico(self):
        from PIL import Image
        import numpy as np

        ico_path = ROOT / "assets" / "tubedesk.ico"
        png_path = ROOT / "assets" / "tubedesk_icon.png"
        stale_path = ROOT / "assets" / "vidstudio.ico"

        self.assertTrue(ico_path.is_file(), "assets/tubedesk.ico missing")
        self.assertTrue(png_path.is_file(), "assets/tubedesk_icon.png missing")
        self.assertFalse(stale_path.exists(), "Stale assets/vidstudio.ico should be removed")

        with Image.open(ico_path) as ico, Image.open(png_path) as raw_png:
            png = raw_png.convert("RGBA")
            found_sizes = set(ico.info.get("sizes") or [])
            expected = {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)}
            self.assertTrue(expected.issubset(found_sizes), f"ICO missing sizes: {expected - found_sizes}")

            a = np.array(ico.convert("RGBA").resize((64, 64)), dtype=float)
            b = np.array(png.resize((64, 64)), dtype=float)
            diff = float(np.mean(np.abs(a - b)))
            self.assertLess(diff, 1.0, f"ICO diverges from Play-D PNG (diff={diff})")

    def test_installer_refreshes_explorer_icon_cache(self):
        iss = (ROOT / "build" / "tubedesk_installer.iss").read_text(encoding="utf-8")
        self.assertIn("SetupIconFile=..\\assets\\tubedesk.ico", iss)
        self.assertIn("ChangesAssociations=yes", iss)
        self.assertIn("SHChangeNotify", iss)
        self.assertIn("ssPostInstall", iss)
        self.assertNotIn("vidstudio.ico", iss.lower())


class TestPart2OAuthJsonValidator(unittest.TestCase):
    def test_rejects_web_client_with_desktop_app_guidance(self):
        from core.youtube_oauth import validate_client_secrets

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "web_client.json"
            p.write_text(
                json.dumps({"web": {"client_id": "abc.apps.googleusercontent.com", "client_secret": "xyz"}}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx:
                validate_client_secrets(str(p))
            msg = str(ctx.exception)
            self.assertIn("Web application", msg)
            self.assertIn("Desktop app", msg)
            self.assertIn("Google Auth Platform", msg)

    def test_accepts_installed_desktop_client(self):
        from core.youtube_oauth import validate_client_secrets

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "desktop_client.json"
            payload = {"installed": {"client_id": "123.apps.googleusercontent.com", "client_secret": "sec"}}
            p.write_text(json.dumps(payload), encoding="utf-8")
            result = validate_client_secrets(str(p))
            self.assertEqual(result["installed"]["client_id"], "123.apps.googleusercontent.com")

    def test_rejects_malformed_and_missing_secret(self):
        from core.youtube_oauth import validate_client_secrets

        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_client_secrets(str(bad))

            missing_sec = Path(tmp) / "nosec.json"
            missing_sec.write_text(
                json.dumps({"installed": {"client_id": "123.apps.googleusercontent.com"}}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx:
                validate_client_secrets(str(missing_sec))
            self.assertIn("client_secret", str(ctx.exception))


class TestPart3ChannelAnalyzerAndAutoFill(unittest.TestCase):
    def test_language_script_detection(self):
        from core.channel_analyzer import detect_channel_language

        self.assertEqual(
            detect_channel_language({"recent_videos": [{"title": "বাংলায় পাইথন টিউটোরিয়াল পর্ব ১"}]}),
            "Bengali (bn)",
        )
        self.assertEqual(
            detect_channel_language(
                {"recent_videos": [{"title": "বাংলায় Python Complete Tutorial for Beginners"}]}
            ),
            "Bangla + English (Banglish)",
        )
        self.assertEqual(
            detect_channel_language({"recent_videos": [{"title": "पायथन सीखें आसान भाषा में"}]}),
            "Hindi (hi)",
        )
        self.assertEqual(
            detect_channel_language({"default_language": "es", "recent_videos": [{"title": "Curso de Python"}]}),
            "Spanish (es)",
        )
        self.assertEqual(
            detect_channel_language({"recent_videos": [{"title": "Top 10 Camera Settings for YouTube"}]}),
            "English (en)",
        )

    def test_deterministic_extractor_and_common_footer(self):
        from core.channel_analyzer import (
            extract_channel_dna_deterministic,
            extract_common_description_footer,
        )

        shared = "Subscribe for weekly videos!\nFollow us: https://example.com/@maker"
        descriptions = [
            f"Video {i} unique summary about cameras and editing.\n\n{shared}"
            for i in range(6)
        ]
        footer = extract_common_description_footer(descriptions)
        self.assertIn("Subscribe for weekly videos!", footer)
        self.assertIn("https://example.com/@maker", footer)
        self.assertNotIn("Video 0 unique summary", footer)

        snap = {
            "title": "MakerLab Studio",
            "description": "Weekly hardware builds and tutorials.",
            "keywords": ["3d printing", "electronics"],
            "subscriber_count": 12000,
            "video_count": 85,
            "recent_videos": [
                {"title": f"Build #{i}", "tags": ["arduino", "3d printing", "diy"], "description": descriptions[i]}
                for i in range(6)
            ],
        }
        out = extract_channel_dna_deterministic(snap)
        dna = out["dna"]
        self.assertEqual(dna["channel_name"], "MakerLab Studio")
        self.assertEqual(dna["primary_language"], "English (en)")
        self.assertIn("3d printing", [p.lower() for p in dna["keyword_pillars"]])
        self.assertIn("arduino", [p.lower() for p in dna["keyword_pillars"]])
        self.assertIn("Subscribe for weekly videos!", out["description_footer"])

    def test_autofill_orchestrator_ai_and_no_ai_paths(self):
        from core.channel_analyzer import analyze_channel_dna_from_snapshot

        snap = {
            "title": "PixelCraft",
            "description": "Camera reviews for creators.",
            "keywords": ["cameras", "filmmaking"],
            "subscriber_count": 5000,
            "video_count": 40,
            "recent_videos": [
                {"title": "Best Lens 2026", "tags": ["cameras", "lens"], "description": "Review.\n\nSub!\nLinks"}
                for _ in range(4)
            ],
        }

        # No-AI path: succeeds cleanly without exceptions
        with patch("core.channel_analyzer.has_active_ai_backend", return_value=(False, "none")):
            res_no_ai = analyze_channel_dna_from_snapshot(snap)
        self.assertEqual(res_no_ai["mode"], "youtube_only")
        self.assertEqual(res_no_ai["dna"]["channel_name"], "PixelCraft")
        self.assertIn("Sync & Analyze from YouTube", res_no_ai["notice"])

        # AI-ready path: merges AI positioning/hook/niche while preserving deterministic footer
        def _fake_ai(_dna, youtube_snapshot=None, **_kw):
            assert youtube_snapshot and youtube_snapshot["channel_title"] == "PixelCraft"
            return {
                "niche": "Camera & Gear Reviews",
                "voice_tone": "Energetic",
                "thumbnail_style": "Clean studio product close-up",
                "positioning": "Honest gear tests for indie filmmakers.",
                "hook_style": "Start with the final sample shot in 3 seconds.",
                "target_audience": "Beginner YouTubers upgrading their camera",
                "keyword_pillars": ["camera reviews", "filmmaking", "best lenses"],
                "ai_optimized_at": "2026-12-27T00:00:00Z",
            }

        res_ai = analyze_channel_dna_from_snapshot(snap, ai_optimizer=_fake_ai)
        self.assertEqual(res_ai["mode"], "ai")
        self.assertEqual(res_ai["dna"]["niche"], "Camera & Gear Reviews")
        self.assertEqual(res_ai["dna"]["positioning"], "Honest gear tests for indie filmmakers.")
        self.assertIn("Sub!", res_ai["description_footer"])

    def test_widget_is_non_destructive_when_dna_already_saved(self):
        from PyQt6.QtWidgets import QApplication
        from ui.channel_dna_widget import ChannelDNAWidget

        app = QApplication.instance() or QApplication(sys.argv)

        class _DummyHost:
            pass

        with (
            patch("ui.channel_dna_widget.load_channel_dna") as mock_load,
            patch("ui.channel_dna_widget.is_channel_dna_blank", return_value=False),
        ):
            mock_load.return_value = {
                "channel_id": "UC_TEST",
                "dna": {
                    "channel_name": "My Existing Channel",
                    "niche": "Cooking",
                    "positioning": "Custom saved promise",
                    "keyword_pillars": ["recipes"],
                },
                "description_footer": "Existing footer",
            }
            w = ChannelDNAWidget(None)
            w.show()
            app.processEvents()
            try:
                outcome = w.handle_youtube_connected("My Existing Channel", start_worker=False)
                self.assertEqual(outcome, "prompt_refresh")
                self.assertTrue(w.sync_banner.isVisible())
                self.assertTrue(w.btn_banner_sync.isVisible())
                self.assertEqual(w.txt_positioning.text(), "Custom saved promise")
                self.assertEqual(w.txt_footer.toPlainText(), "Existing footer")
            finally:
                w.close()
                w.deleteLater()
                app.processEvents()

    def test_fetch_snapshot_unpacks_uploader_authenticate_tuple(self):
        from core.channel_analyzer import fetch_youtube_channel_snapshot

        class _Exec:
            def __init__(self, data):
                self._data = data

            def execute(self):
                return self._data

        class _ChannelsRes:
            def list(self, **_kw):
                return _Exec(
                    {
                        "items": [
                            {
                                "id": "UC_REAL_123",
                                "snippet": {
                                    "title": "CodeWithPritom",
                                    "description": "Web & Python tutorials",
                                    "country": "US",
                                    "defaultLanguage": "en",
                                    "thumbnails": {"high": {"url": "https://yt3.ggpht.com/avatar.jpg"}},
                                },
                                "brandingSettings": {"channel": {"keywords": 'python "web dev" tutorials'}},
                                "statistics": {"subscriberCount": "12500", "videoCount": "64"},
                                "contentDetails": {"relatedPlaylists": {"uploads": "UU_REAL_123"}},
                            }
                        ]
                    }
                )

        class _PlaylistItemsRes:
            def list(self, **_kw):
                return _Exec({"items": [{"contentDetails": {"videoId": "vid_1"}}]})

        class _VideosRes:
            def list(self, **_kw):
                return _Exec(
                    {
                        "items": [
                            {
                                "snippet": {
                                    "title": "FastAPI Full Course",
                                    "description": "Learn FastAPI.\n\nSubscribe!",
                                    "tags": ["fastapi", "python"],
                                    "defaultLanguage": "en",
                                },
                                "statistics": {"viewCount": "4200"},
                            }
                        ]
                    }
                )

        class _FakeService:
            def channels(self):
                return _ChannelsRes()

            def playlistItems(self):
                return _PlaylistItemsRes()

            def videos(self):
                return _VideosRes()

        class _FakeUploaderOk:
            def __init__(self):
                self.service = None

            def authenticate(self, silent_only=False):
                assert silent_only is True
                self.service = _FakeService()
                return True, "YouTube Authentication successful!"

        class _FakeUploaderNoToken:
            def __init__(self):
                self.service = None

            def authenticate(self, silent_only=False):
                return False, "No valid cached token found."

        class _FakeUploaderExpired:
            def __init__(self):
                self.service = None

            def authenticate(self, silent_only=False):
                return False, "Cloud YouTube session expired. Reconnect with 1-Click Connect."

        with patch("core.youtube_uploader.YouTubeUploader", _FakeUploaderOk):
            snap = fetch_youtube_channel_snapshot(max_videos=15)
        self.assertEqual(snap["title"], "CodeWithPritom")
        self.assertEqual(snap["subscriber_count"], 12500)
        self.assertIn("python", [k.lower() for k in snap["keywords"]])
        self.assertEqual(len(snap["recent_videos"]), 1)
        self.assertEqual(snap["recent_videos"][0]["title"], "FastAPI Full Course")

        with patch("core.youtube_uploader.YouTubeUploader", _FakeUploaderNoToken):
            with self.assertRaises(RuntimeError) as ctx_no_tok:
                fetch_youtube_channel_snapshot()
        self.assertIn("Connect a YouTube channel first", str(ctx_no_tok.exception))

        with patch("core.youtube_uploader.YouTubeUploader", _FakeUploaderExpired):
            with self.assertRaises(RuntimeError) as ctx_exp:
                fetch_youtube_channel_snapshot()
        self.assertIn("Cloud YouTube session expired", str(ctx_exp.exception))

    def test_cloud_optimize_channel_profile_forwards_youtube_snapshot(self):
        import httpx
        from core.cloud_client import TubeDeskCloudClient

        captured = {}

        def _fake_request(method, path, **kwargs):
            captured["method"] = method
            captured["path"] = path
            captured["json"] = kwargs.get("json")
            return httpx.Response(
                200,
                json={"ok": True, "profile": {"positioning": "Clear tutorials"}, "credits_charged": 1},
            )

        client = TubeDeskCloudClient(api_key="td_live_test_123456", base_url="https://tubedesk-cloud.vercel.app")
        with patch.object(client, "_request", side_effect=_fake_request):
            client.optimize_channel_profile(
                {
                    "channel_name": "CodeWithPritom",
                    "youtube_snapshot": {
                        "channel_title": "CodeWithPritom",
                        "description": "Coding channel",
                        "country": "US",
                        "language": "English (en)",
                        "subscriber_count": 12500,
                        "video_count": 64,
                        "keywords": ["python", "web dev"],
                        "recent_videos": [
                            {"title": "FastAPI Full Course", "tags": ["fastapi", "python"], "views": 4200}
                        ],
                    },
                },
                job_title="CodeWithPritom",
            )

        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["path"], "/channel/optimize-profile")
        sent_snap = captured["json"].get("youtube_snapshot")
        self.assertIsInstance(sent_snap, dict)
        self.assertEqual(sent_snap["channel_title"], "CodeWithPritom")
        self.assertEqual(sent_snap["subscriber_count"], 12500)
        self.assertEqual(sent_snap["recent_videos"][0]["title"], "FastAPI Full Course")


if __name__ == "__main__":
    unittest.main()
