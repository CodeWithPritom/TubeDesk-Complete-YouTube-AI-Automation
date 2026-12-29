"""Comprehensive QA & benchmark tests for TubeDesk v0.8.0 Audio-First Video Intelligence."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import imageio_ffmpeg

from core.audio_analyzer import (
    analyze_audio,
    build_whisper_initial_prompt,
    cleanup_temp_audio,
    compute_audio_health_score,
    prepare_clean_speech_audio,
    segment_audio_topics,
)
from core.cloud_client import TubeDeskCloudClient
from core.job_checkpoint import JobCheckpoint, PIPELINE_STAGES
from core.long_video_pipeline import (
    build_audio_intelligence_compact,
    run_audio_seo_pipeline,
)
from core.provider_router import transcribe_for_mode
from core.win_process import windows_no_window_kwargs


def _make_synthetic_noisy_clip(dest: Path) -> Path:
    """Create a ~10s synthetic MP4 with quiet tones, noise, silent pauses, and a loud emphasis peak."""
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    # Segment 1 (2.5s quiet tone + noise) | Silence (1.2s) | Segment 2 (2.5s loud peak) | Silence (1.2s) | Segment 3 (2.5s mid tone)
    filter_complex = (
        "sine=frequency=440:duration=2.5,volume=0.18[t1];"
        "anoisesrc=color=pink:duration=2.5:amplitude=0.05[n1];"
        "[t1][n1]amix=inputs=2:duration=shortest[s1];"
        "anullsrc=r=44100:cl=mono:d=1.2[sil1];"
        "sine=frequency=660:duration=2.5,volume=0.85[s2];"
        "anullsrc=r=44100:cl=mono:d=1.2[sil2];"
        "sine=frequency=520:duration=2.5,volume=0.30[s3];"
        "[s1][sil1][s2][sil2][s3]concat=n=5:v=0:a=1[aout]"
    )
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=320x180:r=15:d=9.9",
        "-filter_complex",
        filter_complex,
        "-map",
        "0:v",
        "-map",
        "[aout]",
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
        raise RuntimeError(f"FFmpeg synthetic fixture failed: {proc.stderr}")
    return dest


class TestAudioFirstIntelligence(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="tubedesk_audio_test_")
        cls.tmp_dir = Path(cls._tmp.name)
        cls.clip_path = _make_synthetic_noisy_clip(
            cls.tmp_dir / "Solve Linear Equations Fast Gauss\u2011Jordan.mp4"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_01_analyze_audio_fast_and_complete(self) -> None:
        out_dir = self.tmp_dir / "analysis_out"
        t0 = time.perf_counter()
        res = analyze_audio(str(self.clip_path), out_dir)
        elapsed = time.perf_counter() - t0
        print(f"\n[BENCHMARK] analyze_audio(-vn, 9.9s noisy MP4): {elapsed*1000:.1f} ms")

        self.assertLess(elapsed, 1.0, f"analyze_audio took too long: {elapsed:.3f}s")
        self.assertEqual(res["engine"], "audio_first")
        self.assertGreaterEqual(len(res["silences"]), 2)
        self.assertGreater(res["dead_air_pct"], 10.0)
        self.assertGreaterEqual(len(res["energy_peaks"]), 1)
        self.assertIsInstance(res["integrated_lufs"], float)
        health = res["audio_health"]
        self.assertIn(health["grade"], ("A", "B", "C", "D"))
        self.assertTrue(0 <= health["score"] <= 100)
        self.assertTrue(health["tips"])
        saved = out_dir / "audio_analysis.json"
        self.assertTrue(saved.is_file())
        parsed = json.loads(saved.read_text(encoding="utf-8"))
        self.assertNotIn("visual_summary", parsed)
        self.assertNotIn("storyboard_path", parsed)

        # Verify Audio Health scoring penalties
        clip_health = compute_audio_health_score(
            integrated_lufs=-6.0,
            true_peak_dbtp=-0.1,
            dead_air_pct=35.0,
            lra=18.0,
        )
        self.assertLess(clip_health["score"], 60)
        self.assertGreaterEqual(len(clip_health["tips"]), 2)

    def test_02_speech_cleanup_unicode_filename_and_temp_removal(self) -> None:
        t0 = time.perf_counter()
        clean_wav = prepare_clean_speech_audio(
            str(self.clip_path),
            enable_cleanup=True,
            temp_dir=str(self.tmp_dir),
        )
        elapsed = time.perf_counter() - t0
        print(f"[BENCHMARK] prepare_clean_speech_audio(16kHz mono WAV + cleanup): {elapsed*1000:.1f} ms")

        wav_path = Path(clean_wav)
        self.assertTrue(wav_path.is_file())
        self.assertTrue(wav_path.name.isascii())
        self.assertGreater(wav_path.stat().st_size, 10000)

        import wave

        with wave.open(str(wav_path), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getframerate(), 16000)
            self.assertEqual(wf.getsampwidth(), 2)

        cleanup_temp_audio(clean_wav)
        self.assertFalse(wav_path.exists())

    def test_03_whisper_initial_prompt_forwarded_local_and_cloud(self) -> None:
        prompt = build_whisper_initial_prompt(
            "Solve Linear Equations Fast Gauss\u2011Jordan_1080p_final.mp4",
            language="en",
            channel_dna={
                "dna": {
                    "channel_name": "CodeWithPritom",
                    "keyword_pillars": ["Python", "FastAPI", "Linear Algebra"],
                    "positioning": "Clear engineering tutorials for university students. More details here.",
                }
            },
        )
        self.assertLessEqual(len(prompt), 220)
        self.assertIn("CodeWithPritom", prompt)
        self.assertIn("Python", prompt)
        self.assertIn("Gauss-Jordan", prompt)
        self.assertNotIn("1080p", prompt.lower())

        # Local faster-whisper forwarding
        fake_local = MagicMock()
        fake_local.transcribe.return_value = {"text": "ok", "segments": [], "duration": 5.0, "language": "en"}
        transcribe_for_mode(
            mode="local_byok",
            video_path=str(self.clip_path),
            whisper_model="small",
            whisper_device="cpu",
            whisper_compute_type="int8",
            language="auto",
            initial_prompt=prompt,
            transcriber=fake_local,
        )
        _, call_kwargs = fake_local.transcribe.call_args
        self.assertEqual(call_kwargs["initial_prompt"], prompt)

        # Cloud POST /api/v1/transcribe forwarding (ASCII headers, UTF-8 prompt form field)
        captured_headers = {}
        captured_body = b""

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal captured_headers, captured_body
            for k, v in request.headers.items():
                k.encode("ascii")
                v.encode("ascii")
            captured_headers = dict(request.headers)
            captured_body = request.read()
            return httpx.Response(
                200,
                json={
                    "text": "Gauss-Jordan works",
                    "timestamped_text": "00:00 - Gauss-Jordan works",
                    "segments": [{"start": 0.0, "end": 3.0, "text": "Gauss-Jordan works", "timestamp": "00:00"}],
                    "duration": 3.0,
                    "language": "en",
                    "credits_charged": 1,
                    "credits_remaining": 49,
                },
            )

        real_client_cls = httpx.Client
        transport = httpx.MockTransport(handler)
        mock_client = TubeDeskCloudClient(api_key="td_live_test_key", base_url="https://mock.local")
        with patch(
            "core.cloud_client.httpx.Client",
            side_effect=lambda *a, **kw: real_client_cls(transport=transport, **{k: v for k, v in kw.items() if k != "transport"}),
        ), patch("core.cloud_client.extract_audio_for_cloud", return_value=str(self.clip_path)), patch(
            "core.cloud_client.split_audio_for_cloud",
            return_value=[{"path": str(self.clip_path), "index": 0, "offset_seconds": 0.0, "duration_seconds": 9.9, "owned": False}],
        ):
            res = mock_client.transcribe(
                str(self.clip_path),
                language="en",
                prompt=prompt,
                job_title="Solve Linear Equations Fast Gauss\u2011Jordan.mp4",
            )

        self.assertEqual(res["language"], "en")
        self.assertIn(b'name="prompt"', captured_body)
        self.assertIn(b"CodeWithPritom", captured_body)
        self.assertTrue(captured_headers)

    def test_04_multilingual_tfidf_topic_segmentation_snapped_to_silences(self) -> None:
        # Three distinct vocabulary blocks across English + Bengali
        segments = [
            {"start": 0.0, "end": 18.0, "text": "Gauss Jordan matrix elimination equations linear algebra pivot row swap solution"},
            {"start": 18.5, "end": 38.0, "text": "matrix row reduction pivot equations linear algebra Gauss Jordan inverse matrix"},
            {"start": 40.5, "end": 62.0, "text": "পাইথন প্রোগ্রামিং ফাস্টএপিআই সার্ভার রাউটিং ডাটাবেজ কোড প্রজেক্ট ডেপ্লয়মেন্ট"},
            {"start": 62.5, "end": 82.0, "text": "ফাস্টএপিআই পাইথন কোড সার্ভার ডাটাবেজ রাউটিং টিউটোরিয়াল ডেপ্লয়মেন্ট"},
            {"start": 84.5, "end": 105.0, "text": "youtube thumbnail clickthrough retention hook title audience analytics growth"},
            {"start": 105.5, "end": 125.0, "text": "thumbnail clickthrough youtube title retention analytics audience hook growth"},
        ]
        silences = [
            {"start": 38.2, "end": 40.2, "duration": 2.0, "mid": 39.2},
            {"start": 82.1, "end": 84.1, "duration": 2.0, "mid": 83.1},
        ]
        energy_peaks = [{"time": 45.0, "seconds": 45.0, "timestamp": "00:45", "loudness_lufs": -11.2, "score": 90.0}]

        res = segment_audio_topics(
            segments,
            silences,
            duration_sec=126.0,
            energy_peaks=energy_peaks,
        )
        print(f"[BENCHMARK] TF-IDF topics detected: {len(res['topic_boundaries'])}, avg_wpm={res['avg_wpm']}")
        self.assertGreater(res["avg_wpm"], 10.0)
        self.assertGreaterEqual(len(res["topic_boundaries"]), 2)
        self.assertTrue(all(tb["snapped_to_silence"] for tb in res["topic_boundaries"]))
        self.assertEqual(res["energy_peaks"][0]["wpm"] > 0, True)
        self.assertIn("WPM", res["pacing_summary"])

    def test_05_60min_audio_mapreduce_strict_clamping(self) -> None:
        duration_sec = 3600.0
        segments = []
        for idx in range(180):
            st = idx * 20.0
            en = st + 19.0
            topic_word = ("algebra" if idx < 60 else ("python" if idx < 120 else "deployment"))
            segments.append(
                {
                    "start": st,
                    "end": en,
                    "timestamp": f"{int(st // 60):02d}:{int(st % 60):02d}",
                    "text": f"Section {idx} explains {topic_word} fundamentals clearly for beginners.",
                }
            )
        audio_analysis = {
            "metadata": {"duration_sec": duration_sec},
            "silences": [{"start": 599.0, "end": 601.0, "duration": 2.0, "mid": 600.0}],
            "energy_peaks": [
                {"time": 420.0, "seconds": 420.0, "timestamp": "07:00", "loudness_lufs": -10.5, "score": 94.0},
                {"time": 1820.0, "seconds": 1820.0, "timestamp": "30:20", "loudness_lufs": -11.0, "score": 88.0},
                {"time": 2950.0, "seconds": 2950.0, "timestamp": "49:10", "loudness_lufs": -11.2, "score": 82.0},
            ],
            "audio_health": {"score": 91, "grade": "A", "tips": ["Clean levels."]},
        }
        topic_analysis = segment_audio_topics(
            segments,
            audio_analysis["silences"],
            duration_sec=duration_sec,
            energy_peaks=audio_analysis["energy_peaks"],
        )
        compact = build_audio_intelligence_compact(audio_analysis, topic_analysis)
        self.assertLessEqual(len(compact.get("topic_boundaries") or []), 24)
        self.assertLessEqual(len(compact.get("energy_peaks") or []), 10)
        self.assertNotIn("visual_summary", compact)

        captured_transcript_len = 0

        def fake_seo_caller(**kwargs):
            nonlocal captured_transcript_len
            captured_transcript_len = len(str(kwargs.get("timestamped_transcript") or ""))
            self.assertIn("audio_intelligence", kwargs)
            return (
                {
                    "title": "Master Algebra, Python & Deployment in 60 Minutes",
                    "description": (
                        "Complete guide.\n"
                        "00:00 Algebra Intro\n"
                        "20:00 Python Core\n"
                        "45:00 Deployment\n"
                        "1:15:00 Hallucinated Past End"
                    ),
                    "tags": "algebra, python, deployment",
                    "thumbnail_prompt": "Bold high-contrast 16:9 tech illustration, no text, no equations",
                },
                None,
            )

        seo_res, _ = run_audio_seo_pipeline(
            mode="local_byok",
            filename="masterclass_60min.mp4",
            transcript_result={"segments": segments, "text": " ".join(s["text"] for s in segments), "duration": duration_sec},
            audio_analysis=audio_analysis,
            topic_analysis=topic_analysis,
            seo_caller_fn=fake_seo_caller,
        )
        self.assertTrue(seo_res["mapreduce_used"])
        self.assertGreaterEqual(seo_res["chunk_count"], 6)
        self.assertLessEqual(captured_transcript_len, 11000)
        self.assertNotIn("1:15:00", seo_res["description"])
        self.assertIn("00:00 Algebra Intro", seo_res["description"])
        self.assertGreaterEqual(len(seo_res["title_variants"]), 3)
        self.assertEqual(len(seo_res["viral_clips"]), 3)
        self.assertTrue(all("energy_wpm_score" in c for c in seo_res["viral_clips"]))

    def test_06_5_video_resumable_batch_checkpoint_zero_duplicates(self) -> None:
        self.assertEqual(
            PIPELINE_STAGES,
            ("audio_analyze", "transcribe", "topic_segment", "seo_mapreduce", "thumbnail", "intro_merge", "done"),
        )
        batch_dir = self.tmp_dir / "batch_5"
        batch_dir.mkdir(exist_ok=True)
        videos = []
        for i in range(5):
            vp = batch_dir / f"video_{i + 1}.mp4"
            vp.write_bytes(f"fake-video-payload-{i}".encode("utf-8"))
            videos.append(vp)

        calls = {"audio_analyze": 0, "transcribe": 0, "seo_mapreduce": 0}

        def run_batch(interrupt_after: int | None = None):
            for idx, vp in enumerate(videos):
                cp = JobCheckpoint(str(vp))
                temp_wav = self.tmp_dir / f"tubedesk_clean_batch_{idx}.wav"
                try:
                    if not cp.is_stage_done("audio_analyze"):
                        calls["audio_analyze"] += 1
                        cp.mark_stage_done("audio_analyze", {"ok": True})
                    if not cp.is_stage_done("transcribe"):
                        temp_wav.write_bytes(b"WAV")
                        calls["transcribe"] += 1
                        cp.mark_stage_done("transcribe", {"text": f"hi {idx}"})
                    if interrupt_after is not None and idx == interrupt_after:
                        raise RuntimeError("Simulated mid-run power loss")
                    if not cp.is_stage_done("seo_mapreduce"):
                        calls["seo_mapreduce"] += 1
                        cp.mark_stage_done("seo_mapreduce", {"title": f"T{idx}"})
                    cp.mark_stage_done("done", {"ok": True})
                finally:
                    cleanup_temp_audio(str(temp_wav))

        with self.assertRaises(RuntimeError):
            run_batch(interrupt_after=2)

        # Resume batch cleanly — must NOT repeat completed stages
        run_batch(interrupt_after=None)
        self.assertEqual(calls["audio_analyze"], 5)
        self.assertEqual(calls["transcribe"], 5)
        self.assertEqual(calls["seo_mapreduce"], 5)
        leftovers = list(self.tmp_dir.glob("tubedesk_clean_*.wav"))
        self.assertEqual(leftovers, [])

    def test_07_audio_intelligence_panel_smoke(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from ui.audio_intelligence_panel import AudioIntelligencePanel

        app = QApplication.instance() or QApplication([])
        _ = app
        panel = AudioIntelligencePanel()
        applied_titles = []
        sent_clips = []
        panel.title_selected.connect(applied_titles.append)
        panel.send_clip_to_shorts.connect(lambda s, e, t: sent_clips.append((s, e, t)))

        panel.update_from_result(
            {
                "audio_analysis": {
                    "integrated_lufs": -14.2,
                    "dead_air_pct": 8.0,
                    "audio_health": {"score": 92, "grade": "A", "tips": ["Broadcast-clean audio."]},
                },
                "topic_analysis": {
                    "avg_wpm": 144.0,
                    "topic_boundaries": [{"timestamp": "01:20", "seconds": 80.0, "title": "Main Demo"}],
                },
                "seo": {"description": "00:00 Intro\n01:20 Main Demo"},
                "title_variants": ["Title A", "Title B", "Title C"],
                "viral_clips": [
                    {
                        "title": "Big Reveal",
                        "start": 40.0,
                        "end": 75.0,
                        "start_ts": "00:40",
                        "end_ts": "01:15",
                        "hook_reason": "Vocal energy peak",
                        "energy_wpm_score": 91.0,
                    }
                ],
            }
        )
        self.assertIn("92/100", panel.lbl_summary.text())
        self.assertIn("-14.2 LUFS", panel.lbl_summary.text())
        self.assertIn("144 WPM", panel.lbl_summary.text())
        panel.title_selected.emit("Title B")
        panel.send_clip_to_shorts.emit(40.0, 75.0, "Big Reveal")
        self.assertEqual(applied_titles, ["Title B"])
        self.assertEqual(sent_clips, [(40.0, 75.0, "Big Reveal")])


if __name__ == "__main__":
    unittest.main()
