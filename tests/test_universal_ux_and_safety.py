"""Unit tests for universal OS/GPU safety, zero-jargon error humanizer,
anti-lag threading, CUDA OOM fallback, and strict processing lock UI.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

from core import transcriber as tr
from core.error_humanizer import humanize_error
from core.win_process import low_priority_subprocess_kwargs


def _write_test_wav(path: Path, seconds: float = 0.3, sample_rate: int = 16000) -> None:
    n = int(seconds * sample_rate)
    t = np.linspace(0, seconds, n, endpoint=False)
    samples = (np.sin(2 * np.pi * 440.0 * t) * 16000.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())


class ErrorHumanizerTests(unittest.TestCase):
    def test_humanize_all_core_categories_without_raw_jargon(self) -> None:
        cases = [
            ("Library cublas64_12.dll is not found or cannot be loaded", "", "cuda_missing", "CPU"),
            ("RuntimeError: CUDA out of memory. Tried to allocate 2.00 GiB", "", "cuda_oom", "memory"),
            ("401 Unauthorized: invalid_api_key for groq gsk_1234567890abcdefghij", "api_key:groq", "auth_key", "Groq"),
            ("HTTP 429 Too Many Requests: rate_limit_exceeded", "openai", "rate_limit", "OpenAI"),
            ("ConnectionError: getaddrinfo failed on api.groq.com", "", "network", "internet"),
            ("Failed to connect to http://127.0.0.1:11434 ollama refused", "ollama", "ollama_unavailable", "Models"),
            ("OSError: [Errno 28] No space left on device (ENOSPC)", "", "disk_or_file", "disk space"),
            ("PermissionError: [WinError 32] The process cannot access the file because it is being used by another process", "", "disk_or_file", "Close"),
            ("invalid_grant: Token has been expired or revoked.", "", "youtube_oauth", "YouTube"),
            ("Traceback (most recent call last):\n  File 'x.py', line 1\nRuntimeError: boom sk-99999999999999999999", "", "unknown", "Log Folder"),
        ]
        for raw, ctx, expected_cat, expected_word in cases:
            with self.subTest(cat=expected_cat, raw=raw[:32]):
                he = humanize_error(raw, context=ctx)
                self.assertEqual(he.category, expected_cat)
                self.assertTrue(he.title)
                self.assertTrue(he.summary)
                self.assertTrue(he.action)
                body = he.format_dialog_body()
                self.assertIn(expected_word.lower(), body.lower())
                # Never leak raw tracebacks, WinError codes, or API keys into main user copy
                self.assertNotIn("Traceback", body)
                self.assertNotIn("RuntimeError", body)
                self.assertNotIn("WinError", body)
                self.assertNotIn("gsk_1234567890abcdefghij", body)
                self.assertNotIn("gsk_1234567890abcdefghij", he.technical_detail)
                self.assertNotIn("sk-99999999999999999999", body)
                self.assertNotIn("sk-99999999999999999999", he.technical_detail)


class ThreadingAndCudaOomTests(unittest.TestCase):
    def test_recommended_whisper_cpu_threads_leaves_cores_free(self) -> None:
        self.assertEqual(tr.recommended_whisper_cpu_threads(1), 1)
        self.assertEqual(tr.recommended_whisper_cpu_threads(2), 1)
        self.assertEqual(tr.recommended_whisper_cpu_threads(4), 3)
        self.assertEqual(tr.recommended_whisper_cpu_threads(6), 4)
        self.assertEqual(tr.recommended_whisper_cpu_threads(8), 6)
        self.assertEqual(tr.recommended_whisper_cpu_threads(16), 8)

    def test_low_priority_subprocess_kwargs(self) -> None:
        with mock.patch("core.win_process.sys.platform", "win32"):
            kw = low_priority_subprocess_kwargs()
            self.assertIn("creationflags", kw)
            expected = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
                subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000
            )
            self.assertEqual(kw["creationflags"], expected)

        with mock.patch("core.win_process.sys.platform", "linux"):
            kw = low_priority_subprocess_kwargs()
            self.assertIn("preexec_fn", kw)
            self.assertTrue(callable(kw["preexec_fn"]))

    def test_cuda_oom_midrun_falls_back_to_cpu_with_cpu_threads(self) -> None:
        class _Seg:
            start = 0.0
            end = 0.3
            text = "OOM recovery succeeded"

        class _Info:
            duration = 0.3
            language = "en"

        class _OomModel:
            def transcribe(self, audio, **kwargs):
                raise RuntimeError("CUDA out of memory. Tried to allocate 1.50 GiB")

        class _CpuModel:
            def transcribe(self, audio, **kwargs):
                return iter([_Seg()]), _Info()

        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "oom.wav"
            _write_test_wav(wav_path)

            vt = tr.VideoTranscriber.__new__(tr.VideoTranscriber)
            vt.model_size = "medium"
            vt.device = "cuda"
            vt.compute_type = "float16"
            vt.download_root = None
            vt.cpu_threads = 6
            vt.model = _OomModel()

            msgs = []
            reload_kwargs = []

            def _fake_model(**kwargs):
                reload_kwargs.append(kwargs)
                return _CpuModel()

            with mock.patch.object(tr, "WhisperModel", side_effect=_fake_model), mock.patch.object(
                vt, "_resolve_model_load", return_value=("medium", None)
            ):
                res = vt.transcribe(
                    str(wav_path),
                    language="en",
                    progress_callback=lambda _p, m: msgs.append(m),
                )

            self.assertEqual(res["device_used"], "cpu")
            self.assertEqual(res["text"], "OOM recovery succeeded")
            self.assertEqual(len(reload_kwargs), 1)
            self.assertEqual(reload_kwargs[0]["device"], "cpu")
            self.assertEqual(reload_kwargs[0]["compute_type"], "int8")
            self.assertEqual(reload_kwargs[0]["cpu_threads"], 6)
            self.assertTrue(any("out of video memory" in m.lower() for m in msgs))
            self.assertFalse(any("Silero VAD unavailable" in m for m in msgs))


class ProcessingLockUiTests(unittest.TestCase):
    def test_set_processing_lock_disables_mutators_and_restores_cleanly(self) -> None:
        from PyQt6.QtWidgets import QApplication, QPushButton
        from ui.desktop_app import DesktopMainWindow

        _ = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        try:
            # Initially unlocked
            self.assertTrue(win.lbl_settings_lock_banner.isHidden())
            self.assertTrue(win.models_hub.lbl_models_lock_banner.isHidden())
            self.assertTrue(win.btn_mode_cloud.isEnabled())
            self.assertTrue(win.models_hub.btn_change_models_dir.isEnabled())

            # Lock active
            win.set_processing_lock(True)
            self.assertFalse(win.lbl_settings_lock_banner.isHidden())
            self.assertIn("Processing in progress", win.lbl_settings_lock_banner.text())
            self.assertFalse(win.models_hub.lbl_models_lock_banner.isHidden())
            self.assertIn("Processing in progress", win.models_hub.lbl_models_lock_banner.text())

            # Settings & Models mutators must be disabled
            for attr in (
                "channel_dna_widget",
                "btn_mode_cloud",
                "btn_mode_hybrid",
                "btn_mode_offline",
                "model_combo",
                "device_combo",
                "btn_auto_whisper",
                "btn_rerun_wizard",
                "btn_fresh_profile",
                "btn_open_yt_settings",
                "btn_guided_google",
            ):
                widget = getattr(win, attr)
                self.assertFalse(widget.isEnabled(), f"{attr} should be disabled while locked")

            self.assertFalse(win.models_hub.btn_change_models_dir.isEnabled())
            self.assertFalse(win.models_hub.btn_reset_models_dir.isEnabled())
            self.assertFalse(win.models_hub.model_manager.btn_download.isEnabled())
            self.assertFalse(win.models_hub.model_manager.btn_delete.isEnabled())
            for r in range(win.models_hub.model_manager.table.rowCount()):
                cw = win.models_hub.model_manager.table.cellWidget(r, 4)
                if cw is not None:
                    for b in cw.findChildren(QPushButton):
                        self.assertFalse(b.isEnabled(), f"Row {r} button {b.text()} should be locked")

            # Read-only diagnostics stay accessible
            self.assertTrue(win.btn_open_logs.isEnabled())
            self.assertTrue(win.btn_open_data.isEnabled())
            self.assertTrue(win.models_hub.btn_open_models_dir.isEnabled())

            # Guaranteed unlock restores controls cleanly
            win.set_processing_lock(False)
            self.assertTrue(win.lbl_settings_lock_banner.isHidden())
            self.assertTrue(win.models_hub.lbl_models_lock_banner.isHidden())
            for attr in (
                "channel_dna_widget",
                "btn_mode_cloud",
                "btn_mode_hybrid",
                "btn_mode_offline",
                "model_combo",
                "device_combo",
                "btn_auto_whisper",
                "btn_rerun_wizard",
                "btn_fresh_profile",
                "btn_open_yt_settings",
                "btn_guided_google",
            ):
                widget = getattr(win, attr)
                self.assertTrue(widget.isEnabled(), f"{attr} should be re-enabled after unlock")
            self.assertTrue(win.models_hub.btn_change_models_dir.isEnabled())
        finally:
            if hasattr(win, "monitor_timer"):
                win.monitor_timer.stop()
            if hasattr(win, "account_plan_card"):
                win.account_plan_card.stop_auto_refresh()
            if hasattr(win, "models_hub"):
                win.models_hub.shutdown_workers()
            win.close()


if __name__ == "__main__":
    unittest.main()
