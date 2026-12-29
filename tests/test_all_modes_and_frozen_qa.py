"""Comprehensive 7-Bug Resolution & 3-Mode (Local / BYO / Cloud / Frozen) QA Suite."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import imageio_ffmpeg

from core.audio_analyzer import (
    analyze_audio,
    build_whisper_initial_prompt,
    cleanup_temp_audio,
    prepare_clean_speech_audio,
    segment_audio_topics,
)
from core.browser_session import safe_playwright_stdio
from core.cloud_client import (
    CHUNK_OVERLAP_SECONDS,
    TubeDeskCloudClient,
    merge_chunk_transcripts,
    split_audio_for_cloud,
)
from core.job_checkpoint import JobCheckpoint
from core.long_video_pipeline import (
    _build_title_variants,
    extract_deterministic_viral_clips,
    run_audio_seo_pipeline,
    shift_audio_intelligence_for_intro,
    shift_viral_clips_for_intro,
)
from core.provider_router import generate_seo_for_mode, transcribe_for_mode
from core.win_process import windows_no_window_kwargs
from portal.youtube_analytics import parse_channel_keywords


def _make_quiet_mp4(dest: Path, duration: float = 8.0, volume: float = 0.05) -> Path:
    """Create a quiet (~-28 LUFS) synthetic MP4 via FFmpeg."""
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s=320x180:r=15:d={duration}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration},volume={volume}",
        "-c:v",
        "mpeg4",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-ar",
        "44100",
        str(dest),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, **windows_no_window_kwargs())
    if proc.returncode != 0 or not dest.is_file():
        raise RuntimeError(f"FFmpeg fixture failed: {proc.stderr}")
    return dest


class _NoFilenoStream:
    encoding = "utf-8"
    errors = "replace"

    def write(self, data):
        return len(data) if data else 0

    def flush(self):
        pass

    def isatty(self):
        return False

    def fileno(self):
        raise io.UnsupportedOperation("TubeDesk log stream has no fileno")


class TestAllModesAndFrozenQA(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="tubedesk_qa_v081_")
        cls.tmp_dir = Path(cls._tmp.name)
        cls.quiet_mp4 = _make_quiet_mp4(cls.tmp_dir / "quiet_bengali_demo.mp4", duration=8.0, volume=0.04)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_01_local_mode_loudnorm_script_prompt_stopwords_intro_sync(self) -> None:
        # 1a. Quiet (-28 LUFS) audio rises cleanly near -16 LUFS via broadcast loudnorm (no soft-speech wipe)
        before = analyze_audio(str(self.quiet_mp4))
        clean_wav = prepare_clean_speech_audio(
            str(self.quiet_mp4),
            enable_cleanup=True,
            temp_dir=str(self.tmp_dir),
        )
        try:
            after = analyze_audio(clean_wav)
        finally:
            cleanup_temp_audio(clean_wav)
        print(
            f"\n[QA] Loudnorm quiet-mic rescue: before={before['integrated_lufs']:.1f} LUFS "
            f"-> after={after['integrated_lufs']:.1f} LUFS"
        )
        self.assertGreater(after["integrated_lufs"], before["integrated_lufs"] + 4.0)
        self.assertGreater(after["integrated_lufs"], -20.0)

        # 1b. Script-aware initial_prompt stays short (<= 120 chars) & drops English prose for Bengali
        bn_prompt = build_whisper_initial_prompt(
            "Gauss Jordan Elimination Tutorial Final 1080p.mp4",
            language="bn",
            channel_dna={
                "dna": {
                    "channel_name": "CodeWithPritom",
                    "primary_language": "Bengali (bn)",
                    "keyword_pillars": ["Python", "FastAPI", "Full-stack engineering tutorials in Bengali"],
                    "positioning": "Learn coding, PC tricks, digital marketing, and career tips in clear friendly English prose.",
                }
            },
        )
        self.assertLessEqual(len(bn_prompt), 120)
        self.assertNotIn("Learn coding", bn_prompt)
        self.assertIn("CodeWithPritom", bn_prompt)

        # 1c. Local transcriber uses gentler VAD threshold (0.38) and preserves quiet segments
        from core.transcriber import VideoTranscriber

        vt = VideoTranscriber(model_size="small", device="cpu", compute_type="int8")
        captured_kwargs = {}

        def fake_transcribe(path, **kwargs):
            captured_kwargs.update(kwargs)
            seg = SimpleNamespace(start=0.0, end=4.0, text="পাইথন কোডিং টিউটোরিয়াল", avg_logprob=-0.3)
            return [seg], SimpleNamespace(duration=4.0, language="bn")

        vt.model = SimpleNamespace(transcribe=fake_transcribe)
        res = vt.transcribe(str(self.quiet_mp4), language="bn", initial_prompt=bn_prompt)
        self.assertTrue(captured_kwargs["vad_filter"])
        self.assertAlmostEqual(captured_kwargs["vad_parameters"]["threshold"], 0.38, places=2)
        self.assertEqual(captured_kwargs["initial_prompt"], bn_prompt)
        self.assertEqual(len(res["segments"]), 1)

        # 1d. Bengali filler stopwords excluded from TF-IDF topic titles
        bn_segs = [
            {"start": 0.0, "end": 20.0, "text": "আছা তো এখানে করো দেখি আপনে ম্যাট্রিক্স সমীকরণ গাউস জর্ডান"},
            {"start": 20.5, "end": 42.0, "text": "আচ্ছা মানে তাই করো ম্যাট্রিক্স সমীকরণ গাউস জর্ডান এলিমিনেশন"},
            {"start": 44.0, "end": 64.0, "text": "এখানে দেখি হছে পাইথন সার্ভার ফাস্টএপিআই রাউটিং ডাটাবেজ"},
            {"start": 64.5, "end": 85.0, "text": "করো আপনে ভালো পাইথন সার্ভার ফাস্টএপিআই ডাটাবেজ কোড"},
            {"start": 87.0, "end": 108.0, "text": "আপনি দেখুন আজকে ভিডিওতে থাম্বনেইল ইউটিউব রিটেনশন টাইটেল"},
            {"start": 108.5, "end": 130.0, "text": "আসলে এভাবে ভিডিও থাম্বনেইল ইউটিউব টাইটেল রিটেনশন"},
        ]
        topics = segment_audio_topics(bn_segs, [{"start": 42.2, "end": 43.8, "duration": 1.6, "mid": 43.0}], duration_sec=130.0)
        for tb in topics["topic_boundaries"]:
            for filler in ("করো", "দেখি", "আছা", "আচ্ছা", "আপনে", "এখানে", "হছে"):
                self.assertNotIn(filler, tb["top_terms"])

        # 1e. Intro exclusion + +intro_duration timestamp sync for Viral Clips
        aa = {
            "metadata": {"duration_sec": 180.0},
            "silences": [{"start": 50.0, "end": 51.0, "duration": 1.0, "mid": 50.5}],
            "energy_peaks": [
                {"time": 3.0, "seconds": 3.0, "timestamp": "00:03", "loudness_lufs": -9.1, "score": 100.0},
                {"time": 75.0, "seconds": 75.0, "timestamp": "01:15", "loudness_lufs": -12.0, "score": 88.0},
                {"time": 140.0, "seconds": 140.0, "timestamp": "02:20", "loudness_lufs": -12.5, "score": 84.0},
            ],
        }
        shifted_aa, _ = shift_audio_intelligence_for_intro(aa, {"energy_peaks": aa["energy_peaks"]}, 0.0, 10.0)
        self.assertEqual(shifted_aa["metadata"]["duration_sec"], 190.0)
        self.assertEqual(shifted_aa["intro_window"], {"start": 0.0, "end": 10.0})
        clips = extract_deterministic_viral_clips(shifted_aa, [], intro_window=shifted_aa["intro_window"])
        self.assertGreaterEqual(len(clips), 1)
        for c in clips:
            self.assertGreaterEqual(c["start"], 15.0)
        shifted_clips = shift_viral_clips_for_intro([{"start": 60.0, "end": 95.0, "title": "Peak"}], 0.0, 10.0, max_duration=190.0)
        self.assertEqual(shifted_clips[0]["start"], 70.0)
        self.assertEqual(shifted_clips[0]["end"], 105.0)

        # 1f. Clean grammatical title_variants fallback & duration honesty rule in prompt
        variants = _build_title_variants("Fast Gauss-Jordan Elimination Tutorial")
        self.assertTrue(all("How to Fast " not in v for v in variants))
        self.assertGreaterEqual(len(variants), 3)

        captured_extra = {}

        def fake_seo(**kwargs):
            captured_extra.update(kwargs)
            return {"title": "Fast Gauss-Jordan Guide", "description": "00:00 Intro", "tags": "math"}, None

        run_audio_seo_pipeline(
            mode="local_byok",
            filename="gauss.mp4",
            transcript_result={"text": "demo", "duration": 447.0, "segments": []},
            audio_analysis={"metadata": {"duration_sec": 447.0}},
            seo_caller_fn=fake_seo,
        )
        self.assertIn("7 min 27 sec", captured_extra["extra_instructions"])
        self.assertIn("NEVER invent a shorter time promise", captured_extra["extra_instructions"])

        # 1g. Local mode checkpoint resume prevents duplicate runs
        cp_file = self.tmp_dir / "local_cp.json"
        cp = JobCheckpoint(str(self.quiet_mp4), state_path=cp_file)
        cp.mark_stage_done("audio_analyze", {"score": 82})
        cp2 = JobCheckpoint(str(self.quiet_mp4), state_path=cp_file)
        self.assertTrue(cp2.is_stage_done("audio_analyze"))
        self.assertEqual(cp2.get_stage_data("audio_analyze")["score"], 82)

    def test_02_byo_key_mode_routing_and_error_safety(self) -> None:
        mock_gen = MagicMock()
        mock_gen.generate_seo.return_value = {"title": "BYO Title", "description": "ok", "tags": "py"}
        with patch("core.provider_router.SEOGenerator", return_value=mock_gen):
            res, _ = generate_seo_for_mode(
                mode="local_byok",
                filename="demo.mp4",
                timestamped_transcript="00:00 Hello",
                video_duration_seconds=120.0,
                groq_keys=["gsk_fake_test"],
                byo_provider="groq",
                language="en",
            )
        self.assertEqual(res["title"], "BYO Title")
        mock_gen.generate_seo.assert_called_once()

    def test_03_cloud_mode_chunk_overlap_and_deduplication(self) -> None:
        self.assertEqual(CHUNK_OVERLAP_SECONDS, 2.0)

        # Make a dummy oversized audio file & mock _encode_chunk / probe_media_duration to test overlap math
        dummy = self.tmp_dir / "big.opus"
        dummy.write_bytes(b"X" * 1000)
        created_offsets = []

        def fake_encode(ffmpeg, src, *, start, duration, sample_rate=16000):
            p = self.tmp_dir / f"fake_chunk_{len(created_offsets)}.opus"
            p.write_bytes(b"Y" * 200)
            created_offsets.append((round(start, 2), round(duration, 2)))
            return str(p)

        with patch("core.cloud_client.get_ffmpeg_path", return_value="ffmpeg"), patch(
            "core.cloud_client.probe_media_duration", return_value=100.0
        ), patch("core.cloud_client._encode_chunk", side_effect=fake_encode):
            chunks = split_audio_for_cloud(str(dummy), target_bytes=400)
        try:
            self.assertGreaterEqual(len(chunks), 2)
            # Second chunk MUST overlap first chunk by 2.0s
            first_end = chunks[0]["offset_seconds"] + chunks[0]["duration_seconds"]
            # Check step used in created_offsets: next start == prev start + length - 2.0
            self.assertAlmostEqual(created_offsets[1][0], created_offsets[0][0] + created_offsets[0][1] - 2.0, places=1)
            self.assertEqual(chunks[0]["overlap_seconds"], 2.0)
            _ = first_end
        finally:
            for c in chunks:
                Path(c["path"]).unlink(missing_ok=True)

        # Deduplication in merge_chunk_transcripts across 2s overlap
        merged = merge_chunk_transcripts(
            [
                {
                    "offset_seconds": 0.0,
                    "duration_seconds": 60.0,
                    "result": {
                        "language": "bn",
                        "segments": [
                            {"start": 0.0, "end": 30.0, "text": "Part one intro"},
                            {"start": 57.5, "end": 60.0, "text": "Overlap sentence here"},
                        ],
                    },
                },
                {
                    "offset_seconds": 58.0,
                    "duration_seconds": 40.0,
                    "result": {
                        "language": "bn",
                        "segments": [
                            {"start": 0.0, "end": 2.0, "text": "Overlap sentence here"},
                            {"start": 2.1, "end": 18.0, "text": "Continuation quiet speech"},
                        ],
                    },
                },
            ]
        )
        texts = [s["text"] for s in merged["segments"]]
        self.assertEqual(texts.count("Overlap sentence here"), 1)
        self.assertIn("Continuation quiet speech", texts)

    def test_04_frozen_playwright_no_fileno_regression(self) -> None:
        orig_out, orig_err = sys.stdout, sys.stderr
        sys.stdout = _NoFilenoStream()  # type: ignore[assignment]
        sys.stderr = _NoFilenoStream()  # type: ignore[assignment]
        try:
            # Verify raw stream indeed raises UnsupportedOperation
            with self.assertRaises(io.UnsupportedOperation):
                sys.stdout.fileno()

            with safe_playwright_stdio():
                self.assertIsInstance(sys.stdout.fileno(), int)
                self.assertGreaterEqual(sys.stdout.fileno(), 0)
                self.assertIsInstance(sys.stderr.fileno(), int)
                from playwright.sync_api import sync_playwright

                pw = sync_playwright().start()
                pw.stop()

            # Original streams restored cleanly
            with self.assertRaises(io.UnsupportedOperation):
                sys.stdout.fileno()
        finally:
            sys.stdout = orig_out
            sys.stderr = orig_err

    def test_05_seo_workspace_layout_no_overlap_at_1280x720(self) -> None:
        from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget
        from ui.views import build_seo_workspace

        app = QApplication.instance() or QApplication([])
        win = QMainWindow()
        win.resize(1280, 720)
        win._on_inspect_combo_changed = lambda *a, **k: None
        win._optimize_current_video = lambda *a, **k: None
        win._open_ctr_preview = lambda *a, **k: None
        win._save_inspector_edits = lambda *a, **k: None
        win._open_current_video_folder = lambda *a, **k: None
        win._send_current_to_uploader = lambda *a, **k: None
        win._open_growth_studio = lambda *a, **k: None
        win._open_insights_for_current = lambda *a, **k: None
        win._import_manual_transcript_dialog = lambda *a, **k: None
        win._copy_to_clipboard = lambda *a, **k: None
        win._load_inspected_video = lambda *a, **k: None
        win._open_shorts_cutter = lambda *a, **k: None
        win._open_analytics_portal = lambda *a, **k: None
        win._open_ai_portal = lambda *a, **k: None

        page = build_seo_workspace(win)
        win.setCentralWidget(page)
        win.show()
        app.processEvents()

        # AudioIntelligencePanel MUST start collapsed
        self.assertFalse(win.audio_intel_panel._expanded)
        win.audio_intel_panel.update_from_result(
            {
                "audio_analysis": {"integrated_lufs": -22.0, "dead_air_pct": 9.0, "audio_health": {"score": 64, "tips": ["Boost loudness"]}},
                "topic_analysis": {"avg_wpm": 55.0, "topic_boundaries": [{"timestamp": "01:00", "seconds": 60.0}]},
                "seo": {"description": "00:00 Intro\n01:00 Demo"},
                "title_variants": ["Angle A", "Angle B", "Angle C"],
                "viral_clips": [{"title": "Strong Hook", "start": 30.0, "end": 65.0, "hook_reason": "Energy peak", "energy_wpm_score": 89.0}],
            }
        )
        # Still collapsed after update_from_result!
        self.assertFalse(win.audio_intel_panel._expanded)
        win.audio_intel_panel._toggle_expanded()
        self.assertTrue(win.audio_intel_panel._expanded)
        app.processEvents()

        # Check non-overlap between Description editor, Audio Intelligence panel, and Cloud Skills panel
        desc_rect = win.insp_desc.geometry()
        self.assertGreaterEqual(desc_rect.height(), 140)
        ai_y = win.audio_intel_panel.mapTo(win.audio_intel_panel.parentWidget(), win.audio_intel_panel.rect().topLeft()).y()
        ai_bottom = ai_y + win.audio_intel_panel.height()
        cs_y = win.cloud_skills_panel.mapTo(win.cloud_skills_panel.parentWidget(), win.cloud_skills_panel.rect().topLeft()).y()
        self.assertLessEqual(ai_bottom, cs_y + 2)

        # Verify Title Variant & Send to Shorts Cutter button minimum heights >= 28px
        for i in range(win.audio_intel_panel.variants_box.count()):
            btn = win.audio_intel_panel.variants_box.itemAt(i).widget()
            if btn:
                self.assertGreaterEqual(btn.minimumHeight(), 28)

        # Verify CloudSkillsPanel card layout non-overlap (render runnable cards)
        win.cloud_skills_panel._key = {"label": "Test Key", "preview": "td_live_1234"}
        win.cloud_skills_panel._owner = {"email": "creator@example.com"}
        win.cloud_skills_panel._render_cards(
            [
                {"slug": "s1", "name": "Skill One", "category": "seo", "description": "Desc 1", "credit_cost": 2},
                {"slug": "s2", "name": "Skill Two", "category": "seo", "description": "Desc 2", "credit_cost": 3},
            ],
            runnable=True,
        )
        app.processEvents()
        c0 = win.cloud_skills_panel.cards_layout.itemAt(0).widget()
        c1 = win.cloud_skills_panel.cards_layout.itemAt(1).widget()
        self.assertLessEqual(c0.geometry().bottom(), c1.geometry().top() + 2)
        win.close()

    def test_06_growth_studio_keywords_and_avatar_referrer_policy(self) -> None:
        parsed = parse_channel_keywords('"CSE student" "software engineering" coding "full stack"')
        self.assertEqual(parsed, ["CSE student", "software engineering", "coding", "full stack"])
        self.assertTrue(all('"' not in kw for kw in parsed))

        # Unmatched quote fallback must not crash
        parsed_bad = parse_channel_keywords('"unterminated quote here')
        self.assertTrue(len(parsed_bad) >= 1)
        self.assertTrue(all('"' not in kw for kw in parsed_bad))

        html = Path("portal/templates/index.html").read_text(encoding="utf-8")
        js = Path("portal/static/js/portal.js").read_text(encoding="utf-8")
        self.assertIn('id="header-avatar" class="account-avatar" referrerpolicy="no-referrer"', html)
        self.assertIn('id="hero-avatar" class="hero-avatar" referrerpolicy="no-referrer"', html)
        self.assertIn('id="comp-avatar" class="hero-avatar" referrerpolicy="no-referrer"', html)
        self.assertIn("setAvatarWithFallback", js)
        self.assertIn("parseKeywordsSafe", js)
        self.assertIn('referrerpolicy="no-referrer"', js)


if __name__ == "__main__":
    unittest.main()
