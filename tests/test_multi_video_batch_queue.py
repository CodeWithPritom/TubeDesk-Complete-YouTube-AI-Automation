"""End-to-end sequential multi-video batch queue integration test.

Simulates dropping 4 videos into Queue at once on a Bengali Channel DNA workspace:
1. Video 1: Bengali tutorial (dynamic bn detection + intro attach + Bengali SEO + thumbnail)
2. Video 2: English coding video (dynamic en detection on same Bengali DNA + English SEO, zero bleed)
3. Video 3: Transient decode error (marks Failed without crashing worker thread)
4. Video 4: Spanish video (queue auto-continues, detects es dynamically, finishes cleanly)
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TestMultiVideoBatchQueue(unittest.TestCase):
    def test_four_video_sequential_batch_dynamic_language_and_fault_isolation(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import ProcessingWorker

        app = QApplication.instance() or QApplication([])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            intro_file = root / "channel_intro.mp4"
            intro_file.write_bytes(b"\x00" * 512)

            v1 = root / "bengali_gauss_jordan.mp4"
            v2 = root / "python_async_tutorial.mp4"
            v3 = root / "corrupted_video.mp4"
            v4 = root / "spanish_editing_tips.mp4"
            for vp in (v1, v2, v3, v4):
                vp.write_bytes(b"\x00" * 512)

            queue = [
                {"path": str(v1), "name": v1.name, "queue_index": 0, "selected": True},
                {"path": str(v2), "name": v2.name, "queue_index": 1, "selected": True},
                {"path": str(v3), "name": v3.name, "queue_index": 2, "selected": True},
                {"path": str(v4), "name": v4.name, "queue_index": 3, "selected": True},
            ]

            call_order: list[str] = []
            seo_languages_seen: dict[str, str | None] = {}
            transcribe_languages_passed: dict[str, str | None] = {}

            def _fake_transcribe(**kwargs):
                name = Path(kwargs["video_path"]).name
                call_order.append(f"transcribe:{name}")
                transcribe_languages_passed[name] = kwargs.get("language")
                if name == v1.name:
                    return (
                        {
                            "text": "আজকে আমরা গাউস জর্ডান পদ্ধতি শিখব।",
                            "timestamped_text": "00:00 - আজকে আমরা গাউস জর্ডান পদ্ধতি শিখব।",
                            "segments": [{"start": 0.0, "end": 5.0, "timestamp": "00:00", "text": "আজকে আমরা গাউস জর্ডান পদ্ধতি শিখব।"}],
                            "duration": 60.0,
                            "language": "bn",
                            "credits_charged": 5,
                            "credits_remaining": 95,
                        },
                        None,
                    )
                if name == v2.name:
                    return (
                        {
                            "text": "Today we learn Python asyncio in five minutes.",
                            "timestamped_text": "00:00 - Today we learn Python asyncio in five minutes.",
                            "segments": [{"start": 0.0, "end": 5.0, "timestamp": "00:00", "text": "Today we learn Python asyncio in five minutes."}],
                            "duration": 60.0,
                            "language": "en",
                            "credits_charged": 1,
                            "credits_remaining": 87,
                        },
                        None,
                    )
                if name == v3.name:
                    raise RuntimeError("Simulated decode failure")
                return (
                    {
                        "text": "Hoy aprendemos trucos rápidos de edición de video.",
                        "timestamped_text": "00:00 - Hoy aprendemos trucos rápidos de edición de video.",
                        "segments": [{"start": 0.0, "end": 5.0, "timestamp": "00:00", "text": "Hoy aprendemos trucos rápidos de edición de video."}],
                        "duration": 60.0,
                        "language": "es",
                        "credits_charged": 1,
                        "credits_remaining": 79,
                    },
                    None,
                )

            def _fake_merge_intro(**kwargs):
                dest = Path(kwargs["output_path"])
                dest.write_bytes(b"\x00" * 768)
                return True, str(dest), {"mode": "fast", "encoder": "mock", "intro_duration": 5.0}

            def _fake_seo(**kwargs):
                fname = kwargs["filename"]
                lang = kwargs.get("language")
                seo_languages_seen[fname] = lang
                call_order.append(f"seo:{fname}")
                if v1.name.replace(".mp4", "") in fname:
                    return (
                        {
                            "title": "গাউস জর্ডান পদ্ধতিতে সমীকরণ সমাধান",
                            "summary": "সহজ বাংলায় সমীকরণ সমাধান।",
                            "description": "বাংলা টিউটোরিয়াল",
                            "tags": "math, bengali, gauss jordan",
                            "thumbnail_prompt": "Glowing abstract math matrix background, no text",
                            "credits_charged": 2,
                            "credits_remaining": 93,
                        },
                        None,
                    )
                if v2.name.replace(".mp4", "") in fname:
                    return (
                        {
                            "title": "Master Python Asyncio in 5 Minutes",
                            "summary": "Clean async patterns for Python developers.",
                            "description": "English Python tutorial",
                            "tags": "python, asyncio, coding",
                            "thumbnail_prompt": "Sleek glowing Python code terminal visual, no text",
                            "credits_charged": 2,
                            "credits_remaining": 85,
                        },
                        None,
                    )
                return (
                    {
                        "title": "Trucos Rápidos de Edición de Video",
                        "summary": "Edita más rápido con estos consejos.",
                        "description": "Tutorial de edición en español",
                        "tags": "edicion, video, tutorial",
                        "thumbnail_prompt": "Vibrant video editing timeline aesthetic, no text",
                        "credits_charged": 2,
                        "credits_remaining": 77,
                    },
                    None,
                )

            thumb_remaining_seq = iter([88, 80, 72])
            mock_thumb_holder: dict = {}

            def _fake_thumb(**kwargs):
                out_p = Path(kwargs["output_path"])
                out_p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (1280, 720), (20, 115, 230)).save(out_p, format="JPEG", quality=92)
                rem = next(thumb_remaining_seq)
                mock_thumb_holder["fn"].last_receipt = {"credits_charged": 5, "credits_remaining": rem}
                return True, str(out_p)

            done_events: list[dict] = []
            errors_seen: list[tuple[str, str]] = []
            credits_seen: list[int] = []
            queue_finished = {"flag": False}

            worker = ProcessingWorker(
                video_queue=queue,
                workflow_mode="Review first",
                whisper_model="large-v3-turbo",
                whisper_device="cpu",
                whisper_compute_type="int8",
                language_choice="Auto-Detect (Dynamic per video)",
                groq_keys=[],
                groq_model="",
                auto_bundle=True,
                auto_rename=True,
                auto_export=True,
                auto_thumbnail=True,
                thumbnail_engine="Gemini",
                show_browser=False,
                auto_attach_intro=True,
                intro_video_path=str(intro_file),
                execution_mode="tubedesk_cloud",
                tubedesk_api_key="td_live_test_batch_123",
                thumbnail_mode="api",
                thumbnail_api_provider="cloud",
                video_language_mode="auto_dynamic",
                pin_seo_language_to_dna=False,
            )
            worker.video_done_signal.connect(lambda p: done_events.append(p))
            worker.error_signal.connect(lambda f, e: errors_seen.append((f, e)))
            worker.credits_updated_signal.connect(lambda c: credits_seen.append(c))
            worker.queue_done_signal.connect(lambda: queue_finished.__setitem__("flag", True))

            with (
                patch("core.language_support.get_channel_dna_language", return_value="bn"),
                patch("ui.desktop_app.transcribe_for_mode", side_effect=_fake_transcribe),
                patch("ui.desktop_app.merge_intro_with_video", side_effect=_fake_merge_intro),
                patch("ui.desktop_app.generate_seo_for_mode", side_effect=_fake_seo),
                patch("ui.desktop_app.generate_thumbnail_for_mode", side_effect=_fake_thumb) as mock_thumb,
            ):
                mock_thumb_holder["fn"] = mock_thumb
                worker.run()
            app.processEvents()

            # 1. Exact sequential order & clean teardown
            self.assertTrue(queue_finished["flag"])
            self.assertEqual([d["video_index"] for d in done_events], [0, 1, 2, 3])
            self.assertEqual(
                [c for c in call_order if c.startswith("transcribe:")],
                [
                    f"transcribe:{v1.name}",
                    f"transcribe:{v2.name}",
                    f"transcribe:{v3.name}",
                    f"transcribe:{v4.name}",
                ],
            )

            # 2. Whisper NEVER had Bengali forced under Auto-Detect dynamic mode
            for vname in (v1.name, v2.name, v3.name, v4.name):
                self.assertIsNone(transcribe_languages_passed[vname], f"Forced language on {vname}")

            # 3. Video 3 failed cleanly without crashing Video 4
            self.assertEqual(len(errors_seen), 1)
            self.assertEqual(errors_seen[0][0], v3.name)
            self.assertIn("Simulated decode failure", errors_seen[0][1])
            self.assertTrue(done_events[2]["status"].startswith("Failed:"))
            self.assertEqual(done_events[3]["status"], "Success")

            # 4. Separate output bundles & zero cross-language bleed
            b1, b2, b4 = Path(done_events[0]["bundle_folder"]), Path(done_events[1]["bundle_folder"]), Path(done_events[3]["bundle_folder"])
            self.assertEqual(len({b1.resolve(), b2.resolve(), b4.resolve()}), 3)
            for b in (b1, b2, b4):
                self.assertTrue((b / "captions.srt").exists())
                self.assertTrue((b / "captions.vtt").exists())

            self.assertEqual(done_events[0]["caption_language"], "bn")
            self.assertEqual(done_events[1]["caption_language"], "en")
            self.assertEqual(done_events[3]["caption_language"], "es")

            # Verify SEO received each video's own detected language (NOT forced bn!)
            self.assertIn("bn", seo_languages_seen.values())
            self.assertIn("en", seo_languages_seen.values())
            self.assertIn("es", seo_languages_seen.values())

            # Verify thumbnails isolated & 1280x720
            for idx in (0, 1, 3):
                tpath = Path(done_events[idx]["thumbnail_image"])
                self.assertTrue(tpath.exists())
                with Image.open(tpath) as im:
                    self.assertEqual(im.size, (1280, 720))

            # Verify transcripts did not bleed between videos
            self.assertIn("গাউস জর্ডান", done_events[0]["transcript"]["text"])
            self.assertNotIn("Python asyncio", done_events[0]["transcript"]["text"])
            self.assertIn("Python asyncio", done_events[1]["transcript"]["text"])
            self.assertNotIn("গাউস জর্ডান", done_events[1]["transcript"]["text"])
            self.assertIn("edición de video", done_events[3]["transcript"]["text"])

            # 5. Live monotonic credit updates across all completed steps
            self.assertEqual(credits_seen, [95, 93, 88, 87, 85, 80, 79, 77, 72])


if __name__ == "__main__":
    unittest.main()
