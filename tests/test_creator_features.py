"""Captions export, CTR preview, Shorts cutter, and Publish Pack caption copy."""

from __future__ import annotations

import inspect
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["TUBEDESK_SKIP_WIZARD"] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.publish_pack import export_publish_pack
from core.shorts_cutter import (
    FRAME_BLUR,
    FRAME_CROP,
    ShortsCancelled,
    build_ffmpeg_command,
    build_filtergraph,
    duration_flag,
    parse_skill_clips,
    parse_timecode,
    render_short_clip,
    terminate_ffmpeg,
)
from core.subtitle_exporter import (
    format_srt_timestamp,
    format_vtt_timestamp,
    normalize_caption_language,
    parse_srt,
    segments_to_srt,
    segments_to_vtt,
    shift_srt_for_clip,
    transcript_plain_text,
    wrap_caption_text,
    write_caption_files,
)
from core.video_editor import get_ffmpeg_path
from core.win_process import windows_no_window_kwargs
from core.youtube_uploader import YouTubeUploader


class SubtitleExporterTests(unittest.TestCase):
    def test_srt_and_vtt_timestamps(self):
        self.assertEqual(format_srt_timestamp(3661.234), "01:01:01,234")
        self.assertEqual(format_vtt_timestamp(3661.234), "01:01:01.234")

    def test_wrap_caption_two_lines(self):
        wrapped = wrap_caption_text(
            "This caption line is intentionally longer than forty two characters so it wraps."
        )
        lines = wrapped.split("\n")
        self.assertLessEqual(len(lines), 2)
        self.assertTrue(all(len(line) <= 90 for line in lines))

    def test_language_normalize(self):
        self.assertEqual(normalize_caption_language(""), "en")
        self.assertEqual(normalize_caption_language("auto"), "en")
        self.assertEqual(normalize_caption_language("unknown"), "en")
        self.assertEqual(normalize_caption_language("Bengali"), "bn")
        self.assertEqual(normalize_caption_language("hi"), "hi")
        self.assertEqual(normalize_caption_language("en-US"), "en-US")

    def test_dict_transcript_plain_text(self):
        payload = {
            "text": "",
            "segments": [{"start": 0, "end": 1, "text": "Hello"}, {"start": 1, "end": 2, "text": "world"}],
        }
        self.assertEqual(transcript_plain_text(payload), "Hello world")
        self.assertEqual(transcript_plain_text({"text": "Full line"}), "Full line")
        self.assertNotIn("{", transcript_plain_text(payload))

    def test_write_caption_files_utf8(self):
        transcript = {
            "language": "bn",
            "duration": 4.0,
            "text": "আসসালামু আলাইকুম. Welcome back.",
            "segments": [
                {"start": 0.0, "end": 1.8, "text": "আসসালামু আলাইকুম"},
                {"start": 1.8, "end": 3.6, "text": "Welcome back."},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            info = write_caption_files(tmp, transcript)
            srt = Path(info["srt"]).read_text(encoding="utf-8")
            vtt = Path(info["vtt"]).read_text(encoding="utf-8")
            self.assertEqual(info["language"], "bn")
            self.assertIn("-->", srt)
            self.assertTrue(vtt.startswith("WEBVTT"))
            self.assertIn("আসসালামু", srt)
            self.assertIn("00:00:00,000", srt)

    def test_shift_srt_resets_to_zero(self):
        srt = segments_to_srt(
            [
                {"start": 10.0, "end": 12.0, "text": "before"},
                {"start": 12.5, "end": 14.0, "text": "inside"},
                {"start": 20.0, "end": 22.0, "text": "after"},
            ]
        )
        shifted = shift_srt_for_clip(srt, 12.0, 16.0)
        cues = parse_srt(shifted)
        self.assertEqual(len(cues), 1)
        self.assertAlmostEqual(cues[0]["start"], 0.5, places=2)
        self.assertIn("inside", cues[0]["text"])


class PublishPackCaptionTests(unittest.TestCase):
    def test_publish_pack_extracts_dict_transcript_and_copies_captions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "clip.mp4"
            video.write_bytes(b"fake-mp4-bytes")
            bundle = root / "bundle"
            bundle.mkdir()
            write_caption_files(
                bundle,
                {
                    "language": "en",
                    "segments": [{"start": 0, "end": 1.2, "text": "Caption line"}],
                    "text": "Caption line",
                },
            )
            dest = root / "packs"
            result = export_publish_pack(
                {
                    "video_path": str(video),
                    "title": "Pack Demo",
                    "description": "Desc",
                    "transcript": {
                        "text": "",
                        "segments": [{"text": "Dict transcript body"}],
                    },
                    "bundle_folder": str(bundle),
                },
                dest_root=dest,
            )
            pack = Path(result["folder"])
            body = (pack / "transcript.txt").read_text(encoding="utf-8")
            self.assertEqual(body, "Dict transcript body")
            self.assertNotIn("segments", body)
            self.assertTrue((pack / "captions.srt").is_file())
            self.assertTrue((pack / "captions.vtt").is_file())


class ShortsCutterCoreTests(unittest.TestCase):
    def test_blur_graph_uses_decrease_and_yuv420p(self):
        graph = build_filtergraph(FRAME_BLUR)
        self.assertIn("scale=1080:1920:force_original_aspect_ratio=decrease", graph)
        self.assertNotIn("scale=1080:-2", graph)
        self.assertIn("setsar=1,format=yuv420p", graph)
        crop = build_filtergraph(FRAME_CROP)
        self.assertIn("setsar=1,format=yuv420p", crop)

    def test_command_seeks_before_input_and_uses_duration(self):
        cmd = build_ffmpeg_command(
            ffmpeg="ffmpeg",
            input_path="in.mp4",
            output_path="out.mp4",
            start=12.5,
            duration=8.0,
            framing=FRAME_BLUR,
        )
        self.assertLess(cmd.index("-ss"), cmd.index("-i"))
        self.assertIn("-t", cmd)
        self.assertEqual(cmd[cmd.index("-t") + 1], "8.000")
        self.assertEqual(cmd[cmd.index("-ss") + 1], "12.500")

    def test_burn_in_style_and_safe_zone(self):
        graph = build_filtergraph(FRAME_BLUR, burn_subtitles=True)
        self.assertIn("subtitles=clip_sub.srt", graph)
        self.assertIn("MarginV=55", graph)
        self.assertIn("Alignment=2", graph)
        self.assertIn("FontSize=16", graph)

    def test_duration_flags(self):
        self.assertEqual(duration_flag(45), "ok")
        self.assertEqual(duration_flag(61), "over_60")
        self.assertEqual(duration_flag(181), "over_shorts_max")

    def test_parse_skill_clips_json_and_markdown(self):
        clips = parse_skill_clips(
            {"clips": [{"start": "00:12", "end": "00:28", "title": "Hook"}]}
        )
        self.assertEqual(len(clips), 1)
        self.assertAlmostEqual(clips[0]["start"], 12.0)
        self.assertAlmostEqual(parse_timecode("01:02:03"), 3723.0)
        md = parse_skill_clips("00:10 - 00:25 Opening beat\n01:00 to 01:20 Payoff")
        self.assertGreaterEqual(len(md), 2)

    def test_terminate_then_wait_before_cleanup_contract(self):
        src = inspect.getsource(terminate_ffmpeg)
        self.assertIn("proc.terminate()", src)
        self.assertIn("timeout=3", src)
        self.assertIn("proc.kill()", src)
        self.assertIn("timeout=2", src)

    def test_real_ffmpeg_short_cut_if_available(self):
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            self.skipTest("FFmpeg not available")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.mp4"
            dest = Path(tmp) / "short.mp4"
            gen = [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=1280x720:d=2",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(src),
            ]
            proc = subprocess.run(gen, capture_output=True, text=True, **windows_no_window_kwargs())
            if proc.returncode != 0 or not src.is_file():
                self.skipTest(f"Could not synthesize source clip: {proc.stderr[-200:]}")
            result = render_short_clip(
                video_path=str(src),
                output_path=str(dest),
                start=0.0,
                end=1.5,
                framing=FRAME_BLUR,
                burn_subtitles=False,
            )
            self.assertTrue(result.get("ok"))
            self.assertTrue(dest.is_file())
            self.assertGreater(dest.stat().st_size, 1000)

    def test_cancel_deletes_partial_after_terminate(self):
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            self.skipTest("FFmpeg not available")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.mp4"
            dest = Path(tmp) / "partial.mp4"
            gen = [
                ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=red:s=640x360:d=4",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src),
            ]
            proc = subprocess.run(gen, capture_output=True, **windows_no_window_kwargs())
            if proc.returncode != 0:
                self.skipTest("Could not synthesize cancel source")
            started = {"t": time.time()}

            def _cancel() -> bool:
                return (time.time() - started["t"]) > 0.05

            with self.assertRaises(ShortsCancelled):
                render_short_clip(
                    video_path=str(src),
                    output_path=str(dest),
                    start=0.0,
                    end=3.5,
                    check_cancel=_cancel,
                )
            self.assertFalse(dest.exists())


class CaptionUploadTests(unittest.TestCase):
    def test_upload_video_captions_default_off(self):
        sig = inspect.signature(YouTubeUploader.upload_video)
        self.assertEqual(sig.parameters["upload_captions"].default, False)

    def test_captions_insert_normalizes_language(self):
        uploader = YouTubeUploader()
        uploader.service = MagicMock()
        captured = {}

        def insert(**kwargs):
            captured.update(kwargs)
            req = MagicMock()
            req.execute.return_value = {"id": "cap1"}
            return req

        uploader.service.captions.return_value.insert.side_effect = insert
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "captions.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
            with patch("core.youtube_uploader.MediaFileUpload", return_value=MagicMock()):
                ok = uploader.upload_captions("vid123", str(srt), language="auto")
        self.assertTrue(ok)
        self.assertEqual(captured["body"]["snippet"]["language"], "en")
        self.assertEqual(captured["part"], "snippet")


class CtrPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_offline_dialog_and_title_cutoff(self):
        from ui.ctr_preview_dialog import (
            CtrPreviewDialog,
            local_channel_avatar_path,
            title_is_cut_off,
        )

        self.assertFalse(title_is_cut_off("Short title", "desktop"))
        self.assertTrue(title_is_cut_off("X" * 80, "desktop"))
        self.assertTrue(title_is_cut_off("Y" * 50, "mobile"))
        avatar = local_channel_avatar_path()
        self.assertTrue(avatar == "" or Path(avatar).is_file())
        dialog = CtrPreviewDialog(title="A practical Python arrays walkthrough for beginners", theme="dark")
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.current_title(), "A practical Python arrays walkthrough for beginners")
        dialog.combo_layout.setCurrentIndex(1)
        self.app.processEvents()
        self.assertTrue(dialog.lbl_cutoff.text())
        applied = []
        dialog.title_applied.connect(applied.append)
        dialog.title_edit.setText("Applied CTR title")
        dialog._apply()
        self.assertEqual(applied, ["Applied CTR title"])
        dialog.close()

    def test_desktop_window_creator_buttons(self):
        from ui.desktop_app import DesktopMainWindow

        window = DesktopMainWindow()
        window.show()
        self.app.processEvents()
        self.assertTrue(hasattr(window, "btn_shorts_cutter"))
        self.assertTrue(hasattr(window, "btn_ctr_preview"))
        self.assertTrue(hasattr(window, "btn_settings_ctr_preview"))
        self.assertTrue(hasattr(window, "chk_auto_captions"))
        self.assertFalse(window.chk_auto_captions.isChecked())
        self.assertIn("400 quota", window.chk_auto_captions.text())
        window.insp_title.setText("Original title")
        window.processed_results[0] = {
            "seo": {"title": "Original title"},
            "final_video_path": "C:/tmp/demo.mp4",
        }
        window.combo_inspect_video.blockSignals(True)
        window.combo_inspect_video.clear()
        window.combo_inspect_video.addItem("[1] demo")
        window.combo_inspect_video.setCurrentIndex(0)
        window.combo_inspect_video.blockSignals(False)
        window.youtube_upload_items.append({"video_path": "C:/tmp/demo.mp4", "title": "Original title"})
        window._apply_ctr_title("Feed-ready title")
        self.assertEqual(window.insp_title.text(), "Feed-ready title")
        self.assertEqual(window.processed_results[0]["seo"]["title"], "Feed-ready title")
        self.assertEqual(window.youtube_upload_items[0]["title"], "Feed-ready title")
        window.close()
        self.app.processEvents()
        window.deleteLater()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
