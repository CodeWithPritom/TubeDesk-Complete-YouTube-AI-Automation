"""Milestone 4A: hardware recommendations, model paths, logging, disk checks."""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.app_logging import AppLogStream
from core.hardware_profiler import recommend_local_profile
from core.model_manager import (
    ModelDownloadWorker,
    ensure_disk_space,
    local_model_dir,
    resolve_whisper_model_path,
    _wanted_repo_file,
)
from core.user_settings import load_user_settings, save_user_settings
from core.win_process import console_python, windows_no_window_kwargs
from config import BASE_DIR, USER_SETTINGS_FILE


class HardwareAndModelsTests(unittest.TestCase):
    def setUp(self):
        self._settings_path = Path(USER_SETTINGS_FILE)
        self._settings_backup = None
        if self._settings_path.exists():
            self._settings_backup = self._settings_path.read_text(encoding="utf-8")
        self._env_path = BASE_DIR / ".env"
        self._env_backup = self._env_path.read_text(encoding="utf-8") if self._env_path.exists() else None

    def tearDown(self):
        if self._settings_backup is None:
            if self._settings_path.exists():
                self._settings_path.unlink()
        else:
            self._settings_path.write_text(self._settings_backup, encoding="utf-8")
        if self._env_backup is not None:
            self._env_path.write_text(self._env_backup, encoding="utf-8")

    def test_applogstream_pythonw_contract(self):
        logger = logging.getLogger("tubedesk-test-stream")
        stream = AppLogStream(logger, logging.INFO)
        self.assertEqual(stream.encoding, "utf-8")
        self.assertFalse(stream.isatty())
        self.assertEqual(stream.write("hello\n"), 6)
        stream.flush()
        self.assertEqual(stream.write(b"bytes\n"), 6)

    def test_console_python_maps_pythonw(self):
        fake = str(Path(sys.executable).with_name("pythonw.exe"))
        with patch("core.win_process.sys.executable", fake):
            mapped = console_python()
        if Path(sys.executable).with_name("python.exe").exists() and Path(fake).name.lower() == "pythonw.exe":
            self.assertTrue(mapped.lower().endswith("python.exe"))
        kwargs = windows_no_window_kwargs()
        if sys.platform == "win32":
            self.assertIn("creationflags", kwargs)

    def test_recommend_tiers(self):
        optimal = recommend_local_profile(
            {"cuda_usable": True, "vram_total_gb": 8.0, "ram_total_gb": 32, "cpu_physical_cores": 8, "gpu_name": "RTX"}
        )
        self.assertEqual(optimal["tier"], "optimal")
        self.assertEqual(optimal["whisper_model"], "large-v3-turbo")
        self.assertEqual(optimal["device"], "cuda")

        good = recommend_local_profile(
            {"cuda_usable": True, "vram_total_gb": 6.0, "ram_total_gb": 16, "cpu_physical_cores": 6, "gpu_name": "RTX"}
        )
        self.assertEqual(good["tier"], "good")
        self.assertEqual(good["whisper_model"], "medium")

        moderate = recommend_local_profile(
            {"cuda_usable": True, "vram_total_gb": 2.5, "ram_total_gb": 16, "cpu_physical_cores": 4, "gpu_name": "GTX"}
        )
        self.assertEqual(moderate["tier"], "moderate")
        self.assertEqual(moderate["compute_type"], "int8")

        cpu_ok = recommend_local_profile(
            {"cuda_usable": False, "vram_total_gb": 0, "ram_total_gb": 16, "cpu_physical_cores": 8, "gpu_name": ""}
        )
        self.assertEqual(cpu_ok["tier"], "cpu_ok")
        self.assertEqual(cpu_ok["device"], "cpu")

        low = recommend_local_profile(
            {"cuda_usable": False, "vram_total_gb": 0, "ram_total_gb": 4, "cpu_physical_cores": 2, "gpu_name": ""}
        )
        self.assertEqual(low["tier"], "low_spec")
        self.assertTrue(low["suggest_cloud"])

    def test_wanted_ctranslate_files(self):
        for name in (
            "config.json",
            "model.bin",
            "tokenizer.json",
            "preprocessor_config.json",
            "vocabulary.txt",
            "vocabulary.json",
        ):
            self.assertTrue(_wanted_repo_file(name), name)
        self.assertFalse(_wanted_repo_file("README.md"))
        self.assertFalse(_wanted_repo_file("model.safetensors"))

    def test_resolve_local_model_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = Path(tmp)
            folder = models / "tiny"
            folder.mkdir()
            (folder / "model.bin").write_bytes(b"abc")
            (folder / "config.json").write_text("{}", encoding="utf-8")
            with patch("core.model_manager.MODELS_DIR", models):
                self.assertEqual(Path(resolve_whisper_model_path("tiny")).resolve(), folder.resolve())
                self.assertEqual(resolve_whisper_model_path("medium"), "medium")

    def test_disk_space_preflight(self):
        with patch("core.model_manager.disk_free_bytes", return_value=1024):
            with self.assertRaises(RuntimeError) as ctx:
                ensure_disk_space("medium")
            self.assertIn("disk space", str(ctx.exception).lower())

    def test_user_settings_persist_whisper_and_onboarding(self):
        save_user_settings(
            whisper_model="small",
            whisper_device="cpu",
            whisper_compute_type="int8",
            onboarding_completed=True,
        )
        data = load_user_settings()
        self.assertEqual(data["whisper_model"], "small")
        self.assertEqual(data["whisper_device"], "cpu")
        self.assertEqual(data["whisper_compute_type"], "int8")
        self.assertTrue(data["onboarding_completed"])
        raw = json.loads(Path(USER_SETTINGS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(raw["whisper_model"], "small")
        self.assertTrue(raw["onboarding_completed"])

    def test_download_cancel_deletes_part_files(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication(sys.argv)

        class _FakeResp:
            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size=256 * 1024):
                import time as _time
                for _ in range(40):
                    _time.sleep(0.04)
                    yield b"x" * 1024

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as tmp:
            models = Path(tmp)
            with patch("core.model_manager.MODELS_DIR", models), patch(
                "core.model_manager.ensure_disk_space", return_value=None
            ), patch(
                "core.model_manager.list_required_repo_files",
                return_value=[{"name": "model.bin", "rfilename": "model.bin", "size": 40 * 1024}],
            ), patch(
                "core.model_manager.hf_file_url", return_value="https://example.invalid/model.bin"
            ), patch(
                "requests.get", return_value=_FakeResp()
            ):
                worker = ModelDownloadWorker("tiny")
                flags = {"cancelled": False}

                def _mark():
                    flags["cancelled"] = True

                worker.cancelled.connect(_mark)
                worker.start()
                self.assertTrue(worker.wait(50) or worker.isRunning())
                worker.cancel()
                worker.wait(8000)
                app.processEvents()
                self.assertTrue(flags["cancelled"])
                folder = local_model_dir("tiny")
                self.assertFalse((folder / "model.bin.part").exists())
                self.assertFalse((folder / "model.bin").exists())


if __name__ == "__main__":
    unittest.main()
