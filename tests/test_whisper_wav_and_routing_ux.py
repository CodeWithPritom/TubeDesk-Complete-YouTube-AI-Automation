"""Unit tests for WAV NumPy Whisper loading (no av.open crash), 3-mode AI routing,
hard-paused Cloud mode, custom Whisper models directory, and ready-model UI actions.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

from core import ai_gate, model_manager, provider_router, user_settings
from core.transcriber import VideoTranscriber, load_audio_float32_16k

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")


def _write_test_wav(path: Path, seconds: float = 0.5, sample_rate: int = 16000) -> None:
    n = int(seconds * sample_rate)
    t = np.linspace(0, seconds, n, endpoint=False)
    samples = (np.sin(2 * np.pi * 440.0 * t) * 16000.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())


class WhisperWavAndRoutingTests(unittest.TestCase):
    def test_wav_loads_and_transcribes_even_when_av_open_raises_metadata_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "tubedesk_clean_sample.wav"
            _write_test_wav(wav_path, seconds=0.4)

            arr = load_audio_float32_16k(str(wav_path))
            self.assertIsInstance(arr, np.ndarray)
            self.assertEqual(arr.dtype, np.float32)
            self.assertEqual(arr.shape[0], 6400)
            self.assertLessEqual(float(np.max(np.abs(arr))), 1.0)

            seen_inputs = []

            class _FakeSeg:
                start = 0.0
                end = 0.4
                text = "Hello world test"

            class _FakeInfo:
                duration = 0.4
                language = "en"

            class _FakeModel:
                def transcribe(self, audio, **kwargs):
                    if isinstance(audio, (str, Path)):
                        raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")
                    seen_inputs.append((type(audio), kwargs.get("vad_filter")))
                    return iter([_FakeSeg()]), _FakeInfo()

            vt = VideoTranscriber.__new__(VideoTranscriber)
            vt.model_size = "tiny"
            vt.device = "cpu"
            vt.compute_type = "int8"
            vt.download_root = None
            vt.model = _FakeModel()

            with mock.patch("av.open", side_effect=TypeError("open() got an unexpected keyword argument 'metadata_errors'")):
                res = vt.transcribe(str(wav_path), language="en")

            self.assertEqual(res["text"], "Hello world test")
            self.assertEqual(len(seen_inputs), 1)
            self.assertIs(seen_inputs[0][0], np.ndarray)
            self.assertTrue(res["vad_used"])

    def test_vad_failure_degrades_gracefully_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "sample.wav"
            _write_test_wav(wav_path, seconds=0.3)

            class _FakeSeg:
                start = 0.0
                end = 0.3
                text = "Fallback works"

            class _FakeInfo:
                duration = 0.3
                language = "en"

            calls = []

            class _VadFailModel:
                def transcribe(self, audio, **kwargs):
                    calls.append(kwargs.get("vad_filter"))
                    if kwargs.get("vad_filter"):
                        raise RuntimeError("Silero VAD init failed")
                    return iter([_FakeSeg()]), _FakeInfo()

            vt = VideoTranscriber.__new__(VideoTranscriber)
            vt.model_size = "tiny"
            vt.device = "cpu"
            vt.compute_type = "int8"
            vt.download_root = None
            vt.model = _VadFailModel()

            res = vt.transcribe(str(wav_path), language="en")
            self.assertEqual(calls, [True, False])
            self.assertFalse(res["vad_used"])
            self.assertEqual(res["text"], "Fallback works")

    def test_three_mode_routing_summary_and_hard_pause_cloud(self) -> None:
        # Mode 1: TubeDesk Cloud
        s1 = ai_gate.get_routing_summary(
            settings={"execution_mode": "tubedesk_cloud", "thumbnail_mode": "api", "thumbnail_api_provider": "cloud"},
            cloud_status={"credits_remaining": 42},
        )
        self.assertEqual(s1["engine_mode"], "cloud")
        self.assertFalse(s1["cloud_paused"])
        self.assertIn("42 cr", s1["pipeline_strip_text"])

        # Mode 2: Hybrid BYO (Groq + Local Whisper) — Cloud PAUSED
        s2 = ai_gate.get_routing_summary(
            settings={
                "execution_mode": "local_byok",
                "ai_provider": "groq",
                "whisper_model": "medium",
                "whisper_device": "cuda",
                "thumbnail_mode": "browser",
                "thumbnail_browser_provider": "gemini",
            }
        )
        self.assertEqual(s2["engine_mode"], "hybrid_byo")
        self.assertTrue(s2["cloud_paused"])
        self.assertIn("PAUSED (0 cr)", s2["pipeline_strip_text"])
        self.assertIn("Groq API", s2["pipeline_strip_text"])
        self.assertIn("medium / CUDA", s2["pipeline_strip_text"])

        # Mode 3: 100% Offline PC (Ollama + Local Whisper) — Cloud PAUSED
        s3 = ai_gate.get_routing_summary(
            settings={
                "execution_mode": "local_byok",
                "ai_provider": "ollama",
                "ai_model": "llama3.1:8b",
                "whisper_model": "small",
                "whisper_device": "cpu",
                "thumbnail_mode": "local",
                "thumbnail_local_backend": "sd_forge",
            }
        )
        self.assertEqual(s3["engine_mode"], "offline_local")
        self.assertTrue(s3["cloud_paused"])
        self.assertIn("Ollama (llama3.1:8b)", s3["pipeline_strip_text"])

        # Hard-pause enforcement in provider_router: thumbnail cloud API blocked in local mode
        with mock.patch("core.provider_router.TubeDeskCloudClient") as mock_cloud:
            ok, msg = provider_router.generate_thumbnail_for_mode(
                mode="local_byok",
                seo_title="Test",
                thumbnail_prompt="Test prompt",
                output_path="unused.jpg",
                thumbnail_mode="api",
                thumbnail_api_provider="cloud",
            )
            self.assertFalse(ok)
            self.assertIn("PAUSED", msg)
            mock_cloud.assert_not_called()

    def test_account_plan_card_paused_mode_collapses_and_stops_polling(self) -> None:
        from PyQt6.QtWidgets import QApplication, QWidget
        from ui.account_plan_card import AccountPlanCard

        _ = QApplication.instance() or QApplication(sys.argv)
        win = QWidget()
        win.cloud_engine_panel = QWidget()
        win._open_cloud_usage_dialog = lambda: None
        win._verify_vidstudio_key = lambda: None
        win._open_vidstudio_trial = lambda: None
        win._toggle_vidstudio_key_visibility = lambda: None
        win._select_engine_mode = lambda _m: None
        card = AccountPlanCard(win)
        try:
            card.set_paused_mode(True)
            self.assertFalse(card.paused_strip.isHidden())
            self.assertTrue(card.signed_out_panel.isHidden())
            self.assertTrue(card.signed_in_panel.isHidden())
            self.assertTrue(card.btn_toggle_manual.isHidden())
            self.assertFalse(card._heartbeat_timer.isActive())

            card.set_paused_mode(False)
            self.assertTrue(card.paused_strip.isHidden())
            self.assertFalse(card.btn_toggle_manual.isHidden())
        finally:
            card.stop_auto_refresh()
            card.close()

    def test_custom_models_dir_and_ready_model_buttons_prevent_redownload(self) -> None:
        from PyQt6.QtWidgets import QApplication, QPushButton, QWidget
        from ui.model_manager_widget import ModelManagerWidget

        _ = QApplication.instance() or QApplication(sys.argv)
        with tempfile.TemporaryDirectory() as tmp:
            custom_dir = Path(tmp) / "custom_models"
            med_dir = custom_dir / "medium"
            med_dir.mkdir(parents=True)
            (med_dir / "model.bin").write_bytes(b"0" * 1024)
            (med_dir / "config.json").write_text("{}", encoding="utf-8")

            settings_file = Path(tmp) / "user_settings.json"
            with mock.patch.object(user_settings, "USER_SETTINGS_FILE", settings_file), mock.patch(
                "core.model_manager.MODELS_DIR", model_manager._DEFAULT_MODELS_DIR
            ), mock.patch(
                "core.model_manager.load_user_settings",
                side_effect=lambda: {"models_dir": str(custom_dir), "whisper_model": "medium"},
            ), mock.patch(
                "ui.model_manager_widget.load_user_settings",
                side_effect=lambda: {"models_dir": str(custom_dir), "whisper_model": "medium"},
            ), mock.patch.object(
                ModelManagerWidget, "start_hardware_scan", return_value=None
            ):
                self.assertEqual(model_manager.get_models_dir(), custom_dir.resolve())
                self.assertTrue(model_manager.local_model_ready("medium"))
                self.assertEqual(
                    Path(model_manager.resolve_whisper_model_path("medium")).resolve(),
                    med_dir.resolve(),
                )

                # Verify UI shows "Active ✓" and NOT "Download" for ready active model
                win = QWidget()
                mm = ModelManagerWidget(win)
                try:
                    # Find 'medium' row
                    med_row = next(
                        i for i, item in enumerate(model_manager.MODEL_CATALOG) if item["id"] == "medium"
                    )
                    cell_widget = mm.table.cellWidget(med_row, 4)
                    self.assertIsNotNone(cell_widget)
                    btn_texts = [b.text() for b in cell_widget.findChildren(QPushButton)]
                    self.assertIn("Active ✓", btn_texts)
                    self.assertIn("Delete", btn_texts)
                    self.assertNotIn("Download", btn_texts)

                    # Toolbar Download button disabled for already-ready selected model
                    mm.table.selectRow(med_row)
                    self.assertFalse(mm.btn_download.isEnabled())

                    # If active model is switched to 'small', 'medium' shows "Select / Use"
                    with mock.patch(
                        "ui.model_manager_widget.load_user_settings",
                        side_effect=lambda: {"models_dir": str(custom_dir), "whisper_model": "small"},
                    ):
                        mm.refresh_table()
                        cw2 = mm.table.cellWidget(med_row, 4)
                        btn_texts2 = [b.text() for b in cw2.findChildren(QPushButton)]
                        self.assertIn("Select / Use", btn_texts2)
                        self.assertNotIn("Download", btn_texts2)
                finally:
                    mm.close()


if __name__ == "__main__":
    unittest.main()
