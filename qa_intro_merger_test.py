import os
import sys
import unittest
import tempfile
import shutil
from pathlib import Path

# Add project root to sys.path
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.video_editor import (
    find_intro_split_point,
    adjust_transcript_timestamps_for_intro,
    get_ffmpeg_path,
    is_nvenc_available,
    get_video_metadata,
    merge_intro_with_video,
    merge_intro_moviepy,
    DEFAULT_INTRO_TRIGGER_PHRASES,
)
from config import DEFAULT_AUTO_ATTACH_INTRO, DEFAULT_INTRO_PATH, INTRO_TRIGGER_PHRASES


class TestIntroMergerLogic(unittest.TestCase):
    def setUp(self):
        self.sample_segments = [
            {"start": 0.0, "end": 4.5, "timestamp": "00:00", "text": "হ্যালো বন্ধুরা কেমন আছেন সবাই"},
            {"start": 4.5, "end": 12.0, "timestamp": "00:04", "text": "আজকের ক্লাসে আমরা মাইক্রোইকোনমিক্স শিখবো"},
            {"start": 12.0, "end": 15.8, "timestamp": "00:12", "text": "তাহলে চলুন শুরু করা যাক আজকের মূল টপিক!"},
            {"start": 15.8, "end": 35.0, "timestamp": "00:15", "text": "ডিমান্ড এবং সাপ্লাই মূলত বাজারের দুটি মূল চালিকাশক্তি"},
        ]

    def test_find_intro_split_point_found(self):
        split_t, phrase, seg = find_intro_split_point(self.sample_segments)
        self.assertIsNotNone(phrase)
        self.assertIn("চলুন শুরু করা যাক", phrase)
        self.assertAlmostEqual(split_t, 15.8)
        self.assertEqual(seg["text"], "তাহলে চলুন শুরু করা যাক আজকের মূল টপিক!")

    def test_find_intro_split_point_various_triggers(self):
        triggers = [
            ("আজকের ভিডিও শুরু করা যাক বন্ধুরা", "ভিডিও শুরু করা যাক"),
            ("আমাদের আজকের টপিক হলো পাইথন প্রোগ্রামিং", "আজকের টপিক"),
            ("চলুন তবে শুরু করি", "চলুন তবে শুরু করি"),
        ]
        for text, expected_trigger in triggers:
            segs = [{"start": 5.0, "end": 10.2, "timestamp": "00:05", "text": text}]
            split_t, phrase, _ = find_intro_split_point(segs)
            self.assertAlmostEqual(split_t, 10.2)
            self.assertEqual(phrase, expected_trigger)

    def test_banglish_trigger_variations(self):
        banglish_cases = [
            ("Hello everyone, cholun shuru kora jak ajker video.", 5.0, "cholun shuru kora jak"),
            ("Cholo shuru kori bondhura.", 4.2, "cholo shuru kori"),
            ("video shuru kora jak tahole.", 6.1, "video shuru kora jak"),
            ("ajker topic holo python hooks.", 3.8, "ajker topic"),
            ("shuru kori ajker lecture.", 7.0, "shuru kori"),
            ("suru kori bondhura.", 4.5, "suru kori"),
            ("cholun start kori shobai.", 5.5, "cholun start kori"),
            ("start kora jak tahole.", 6.0, "start kora jak"),
        ]
        for text, end_time, expected_match in banglish_cases:
            segs = [{"start": 1.0, "end": end_time, "timestamp": "00:01", "text": text}]
            split_t, phrase, _ = find_intro_split_point(segs)
            self.assertAlmostEqual(split_t, end_time, msg=f"Failed on Banglish: {text}")
            self.assertIsNotNone(phrase, msg=f"Phrase None on Banglish: {text}")
            self.assertIn(expected_match, phrase.lower())

    def test_english_trigger_variations(self):
        english_cases = [
            ("Hey guys, let's get started with today's tutorial.", 4.5, "let's get started"),
            ("Alright lets get started.", 3.0, "lets get started"),
            ("Today's topic is machine learning.", 5.2, "today's topic"),
            ("Without further ado, let's dive in.", 4.0, "let's dive in"),
            ("Welcome to today's video everyone.", 3.5, "welcome to today's video"),
            ("Let us begin our lecture.", 4.8, "let us begin"),
        ]
        for text, end_time, expected_match in english_cases:
            segs = [{"start": 1.0, "end": end_time, "timestamp": "00:01", "text": text}]
            split_t, phrase, _ = find_intro_split_point(segs)
            self.assertAlmostEqual(split_t, end_time, msg=f"Failed on English: {text}")
            self.assertIsNotNone(phrase, msg=f"Phrase None on English: {text}")
            self.assertIn(expected_match, phrase.lower())

    def test_sliding_window_segment_split(self):
        # Whisper split across 2 segments: "দেরি না করে চলুন" (seg 1) + "শুরু করা যাক" (seg 2)
        segs = [
            {"start": 0.0, "end": 2.0, "text": "হ্যালো বন্ধুরা কেমন আছেন"},
            {"start": 2.1, "end": 3.5, "text": "দেরি না করে চলুন"},
            {"start": 3.6, "end": 5.8, "text": "শুরু করা যাক আজকের ভিডিও।"},
            {"start": 5.9, "end": 10.0, "text": "মূল আলোচনায় যাওয়া যাক।"},
        ]
        split_t, phrase, matched_seg = find_intro_split_point(segs)
        self.assertAlmostEqual(split_t, 5.8)
        self.assertIsNotNone(phrase)
        self.assertEqual(matched_seg["text"], "শুরু করা যাক আজকের ভিডিও।")

    def test_custom_triggers_parameter(self):
        # Test custom phrase passing
        custom_phrase = "চলেন আজ কোডিং করি"
        segs = [
            {"start": 0.0, "end": 3.0, "text": "ওয়েলকাম এভরিওয়ান"},
            {"start": 3.1, "end": 7.4, "text": "চলেন আজ কোডিং করি সবাই মিলে"},
        ]
        split_t, phrase, _ = find_intro_split_point(segs, trigger_phrases=[custom_phrase])
        self.assertAlmostEqual(split_t, 7.4)
        self.assertEqual(phrase, custom_phrase)

    def test_find_intro_split_point_after_300s_ignored(self):
        # Triggers after 300s should NOT trigger mid-video split
        segs = [
            {"start": 310.0, "end": 315.0, "timestamp": "05:10", "text": "চলুন শুরু করা যাক"}
        ]
        split_t, phrase, seg = find_intro_split_point(segs)
        self.assertEqual(split_t, 0.0)
        self.assertIsNone(phrase)
        self.assertIsNone(seg)

    def test_find_intro_split_point_not_found(self):
        segs = [
            {"start": 0.0, "end": 10.0, "timestamp": "00:00", "text": "সাধারণ ভূমিকা কোনো ট্রিগার ছাড়া"}
        ]
        split_t, phrase, seg = find_intro_split_point(segs)
        self.assertEqual(split_t, 0.0)
        self.assertIsNone(phrase)
        self.assertIsNone(seg)

    def test_adjust_transcript_timestamps(self):
        transcript = {
            "duration": 40.0,
            "segments": [
                {"start": 0.0, "end": 10.0, "timestamp": "00:00", "text": "Part 1"},
                {"start": 10.0, "end": 20.0, "timestamp": "00:10", "text": "চলুন শুরু করা যাক"},
                {"start": 20.0, "end": 40.0, "timestamp": "00:20", "text": "Part 2 Main Content"},
            ],
            "timestamped_text": "[00:00] Part 1\n[00:10] চলুন শুরু করা যাক\n[00:20] Part 2 Main Content",
        }
        intro_dur = 5.0
        split_t = 20.0

        adjusted = adjust_transcript_timestamps_for_intro(transcript, split_point=split_t, intro_duration=intro_dur)
        self.assertEqual(adjusted["duration"], 45.0)

        segs = adjusted["segments"]
        # Segment 0: unchanged
        self.assertEqual(segs[0]["start"], 0.0)
        # Segment 1: unchanged
        self.assertEqual(segs[1]["start"], 10.0)
        # Segment 2: Intro marker at 20.0
        self.assertEqual(segs[2]["start"], 20.0)
        self.assertEqual(segs[2]["end"], 25.0)
        self.assertIn("Channel Intro", segs[2]["text"])
        # Segment 3: Shifted by +5.0s -> 25.0 to 45.0
        self.assertEqual(segs[3]["start"], 25.0)
        self.assertEqual(segs[3]["end"], 45.0)
        self.assertEqual(segs[3]["timestamp"], "00:25")


class TestNVENCAndFFmpegHardware(unittest.TestCase):
    def test_ffmpeg_detected(self):
        exe = get_ffmpeg_path()
        self.assertIsNotNone(exe)
        self.assertTrue(os.path.exists(exe))

    def test_nvenc_acceleration_available(self):
        # The user has an NVIDIA RTX GPU
        nvenc = is_nvenc_available()
        print(f"\n[Hardware Check] NVIDIA NVENC GPU Acceleration Available: {nvenc}")
        self.assertTrue(nvenc, "NVIDIA NVENC hardware encoder should be operational on this machine.")


class TestVideoEditorRendering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.mkdtemp()
        cls.ffmpeg = get_ffmpeg_path()
        import subprocess

        cls.intro_path = os.path.join(cls.temp_dir, "test_intro.mp4")
        cls.main_path = os.path.join(cls.temp_dir, "test_main.mp4")
        cls.intro_no_audio = os.path.join(cls.temp_dir, "test_intro_no_audio.mp4")

        # 1. Generate 2s intro clip (red, 44.1kHz audio)
        subprocess.run([
            cls.ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=red:s=1280x720:d=2",
            "-f", "lavfi", "-i", "sine=f=440:d=2",
            "-c:v", "h264_nvenc", "-c:a", "aac", "-ar", "44100",
            cls.intro_path
        ], check=True, capture_output=True)

        # 2. Generate 2s intro clip WITHOUT audio
        subprocess.run([
            cls.ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=magenta:s=1280x720:d=2",
            "-c:v", "h264_nvenc", "-an",
            cls.intro_no_audio
        ], check=True, capture_output=True)

        # 3. Generate 6s main clip (blue, 48kHz audio)
        subprocess.run([
            cls.ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=1280x720:d=6",
            "-f", "lavfi", "-i", "sine=f=880:d=6",
            "-c:v", "h264_nvenc", "-c:a", "aac", "-ar", "48000",
            cls.main_path
        ], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.temp_dir, ignore_errors=True)

    def test_metadata_extraction(self):
        meta = get_video_metadata(self.main_path)
        self.assertEqual(meta["width"], 1280)
        self.assertEqual(meta["height"], 720)
        self.assertTrue(meta["has_audio"])
        self.assertAlmostEqual(meta["duration"], 6.0, delta=0.5)

    def test_merge_intro_mid_video_nvenc(self):
        out_path = os.path.join(self.temp_dir, "out_mid_nvenc.mp4")
        progress_events = []

        def _cb(pct, msg):
            progress_events.append((pct, msg))

        ok, out, info = merge_intro_with_video(
            main_video_path=self.main_path,
            intro_video_path=self.intro_path,
            split_timestamp=2.5,
            output_path=out_path,
            use_nvenc=True,
            progress_callback=_cb
        )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_path))
        self.assertGreater(os.path.getsize(out_path), 50000)
        self.assertEqual(info["mode"], "split_insert")
        self.assertTrue(info["nvenc_used"])
        self.assertGreater(len(progress_events), 0)

        # Verify output duration is ~8.0s (6s main + 2s intro)
        meta = get_video_metadata(out_path)
        self.assertAlmostEqual(meta["duration"], 8.0, delta=0.6)

    def test_merge_intro_prepend_beginning(self):
        out_path = os.path.join(self.temp_dir, "out_prepend.mp4")
        ok, out, info = merge_intro_with_video(
            main_video_path=self.main_path,
            intro_video_path=self.intro_path,
            split_timestamp=0.0,
            output_path=out_path,
            use_nvenc=True
        )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_path))
        self.assertEqual(info["mode"], "prepend")
        meta = get_video_metadata(out_path)
        self.assertAlmostEqual(meta["duration"], 8.0, delta=0.6)

    def test_merge_intro_without_audio_track(self):
        out_path = os.path.join(self.temp_dir, "out_no_audio_intro.mp4")
        ok, out, info = merge_intro_with_video(
            main_video_path=self.main_path,
            intro_video_path=self.intro_no_audio,
            split_timestamp=2.0,
            output_path=out_path,
            use_nvenc=True
        )
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(out_path))
        meta = get_video_metadata(out_path)
        self.assertTrue(meta["has_audio"], "Output video must preserve continuous audio track")


class TestDesktopUIIntroIntegration(unittest.TestCase):
    def test_ui_components_exist(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import DesktopMainWindow

        app = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()

        # Checkboxes and controls
        self.assertTrue(hasattr(win, "chk_auto_intro"))
        self.assertTrue(hasattr(win, "txt_intro_path"))
        self.assertTrue(hasattr(win, "lbl_intro_status"))
        self.assertTrue(hasattr(win, "btn_browse_intro"))
        self.assertTrue(hasattr(win, "txt_custom_triggers"))
        self.assertTrue(hasattr(win, "lbl_triggers_info"))

        # Verify toggle behavior
        win.chk_auto_intro.setChecked(False)
        self.assertFalse(win.intro_card.isEnabled())
        win.chk_auto_intro.setChecked(True)
        self.assertTrue(win.intro_card.isEnabled())

        # Test path update
        test_path = r"E:\Websites\youtube_automation\intro\intro.mp4"
        win.txt_intro_path.setText(test_path)
        self.assertEqual(win.intro_video_path, test_path)

        win.close()


if __name__ == "__main__":
    unittest.main()
