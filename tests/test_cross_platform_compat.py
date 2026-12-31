"""Cross-platform compatibility tests for Windows, macOS, and Linux."""

from __future__ import annotations

import importlib
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from core import app_paths, ollama_client, secret_store, system_detector, updater, video_editor, win_process

REPO_ROOT = Path(__file__).resolve().parent.parent
OFFICIAL_EXE_URL = (
    "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/"
    "releases/download/v0.8.2/TubeDesk-Setup-x64.exe"
)


class CrossPlatformCompatTests(unittest.TestCase):
    def tearDown(self) -> None:
        if hasattr(sys, "frozen"):
            delattr(sys, "frozen")
        if hasattr(sys, "_MEIPASS"):
            delattr(sys, "_MEIPASS")
        importlib.reload(app_paths)

    def test_posix_aes_gcm_secret_storage_and_legacy_fallback_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "cfg" / ".machine_key"
            secret_file = Path(tmp) / "ai_keys.dpapi"
            payload = {"groq": "gsk_test_secret_value_123456"}

            with mock.patch.dict(os.environ, {"TUBEDESK_SECRET_KEY_PATH": str(key_file)}), mock.patch.object(
                sys, "platform", "linux"
            ):
                self.assertFalse(secret_store.dpapi_available())
                secret_store.write_secret_file(secret_file, payload)
                cipher = secret_file.read_bytes()
                self.assertTrue(cipher.startswith(secret_store._GCM_MAGIC))
                self.assertNotIn(b"gsk_test_secret_value_123456", cipher)
                self.assertTrue(key_file.is_file())
                self.assertEqual(len(key_file.read_bytes()), 32)
                restored = secret_store.read_secret_file(secret_file)
                self.assertIsNotNone(restored)
                self.assertIn(b"gsk_test_secret_value_123456", restored)

                # Legacy TDPLAIN1: stays readable for seamless migration
                self.assertEqual(secret_store.unprotect_bytes(b"TDPLAIN1:legacy"), b"legacy")

                # POSIX file permissions enforced when not on nt
                if os.name != "nt":
                    self.assertEqual(stat.S_IMODE(key_file.stat().st_mode), 0o600)
                    self.assertEqual(stat.S_IMODE(secret_file.stat().st_mode), 0o600)

    def test_windows_no_window_kwargs_and_open_local_path_dispatch(self) -> None:
        with mock.patch.object(sys, "platform", "win32"):
            self.assertIn("creationflags", win_process.windows_no_window_kwargs())
        for posix in ("darwin", "linux"):
            with mock.patch.object(sys, "platform", posix):
                self.assertEqual(win_process.windows_no_window_kwargs(), {})

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            self.assertFalse(win_process.open_local_path(target / "does_not_exist"))
            self.assertFalse(win_process.open_local_path(f"{target}\n/evil"))

            with mock.patch.object(sys, "platform", "darwin"), mock.patch(
                "core.win_process.subprocess.Popen"
            ) as mock_popen:
                self.assertTrue(win_process.open_local_path(target))
                self.assertEqual(mock_popen.call_args.args[0][0], "open")

            with mock.patch.object(sys, "platform", "linux"), mock.patch(
                "core.win_process.subprocess.Popen"
            ) as mock_popen:
                self.assertTrue(win_process.open_local_path(target))
                self.assertEqual(mock_popen.call_args.args[0][0], "xdg-open")

            with mock.patch.object(sys, "platform", "win32"), mock.patch(
                "core.win_process.os.startfile", create=True
            ) as mock_startfile:
                self.assertTrue(win_process.open_local_path(target))
                mock_startfile.assert_called_once()

    def test_frozen_user_data_root_per_os(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            xdg = Path(tmp) / "xdg_data"
            home.mkdir()
            xdg.mkdir()
            sys.frozen = True  # type: ignore[attr-defined]
            with mock.patch.dict(os.environ, {"TUBEDESK_USER_DATA_ROOT": "", "XDG_DATA_HOME": ""}):
                with mock.patch.object(Path, "home", return_value=home):
                    with mock.patch.object(sys, "platform", "darwin"):
                        self.assertEqual(
                            app_paths.user_data_root(),
                            home / "Library" / "Application Support" / "TubeDesk",
                        )
                    with mock.patch.object(sys, "platform", "linux"):
                        self.assertEqual(
                            app_paths.user_data_root(),
                            home / ".local" / "share" / "tubedesk",
                        )
            with mock.patch.dict(os.environ, {"TUBEDESK_USER_DATA_ROOT": "", "XDG_DATA_HOME": str(xdg)}):
                with mock.patch.object(sys, "platform", "linux"):
                    self.assertEqual(app_paths.user_data_root(), xdg / "tubedesk")

    def test_ffmpeg_ffprobe_browsers_and_ollama_non_windows(self) -> None:
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertIn("brew install ffmpeg", video_editor.ffmpeg_install_hint())
        with mock.patch.object(sys, "platform", "linux"):
            self.assertIn("apt install ffmpeg", video_editor.ffmpeg_install_hint())

        with mock.patch.object(video_editor.shutil, "which", return_value="/usr/local/bin/ffprobe"), mock.patch(
            "core.video_editor.os.path.exists", return_value=True
        ):
            self.assertIsNotNone(video_editor.get_ffprobe_path())

        with mock.patch.object(sys, "platform", "linux"), mock.patch.object(
            system_detector.shutil,
            "which",
            side_effect=lambda name: "/usr/bin/chromium" if name == "chromium" else None,
        ):
            browsers = system_detector.find_system_browsers()
            self.assertEqual(browsers["chrome"], "/usr/bin/chromium")
            self.assertEqual(browsers["edge"], "")

        with mock.patch.object(ollama_client.shutil, "which", return_value="/opt/homebrew/bin/ollama"):
            self.assertEqual(ollama_client.find_ollama_executable(), "/opt/homebrew/bin/ollama")

    def test_updater_non_windows_fails_closed_and_shows_manual_release(self) -> None:
        info = updater.UpdateInfo(version="0.9.0", download_url=OFFICIAL_EXE_URL, sha256="A" * 64)
        self.assertTrue(updater.get_manual_update_url(info).endswith("/releases/tag/v0.9.0"))
        self.assertIn("git pull && ./install.sh", updater.get_platform_update_instructions(info))

        with mock.patch.object(updater.sys, "platform", "darwin"):
            self.assertFalse(updater.is_windows_installer_supported())
            with tempfile.TemporaryDirectory() as tmp:
                client = httpx.Client(
                    transport=httpx.MockTransport(lambda _r: httpx.Response(500)),
                    follow_redirects=False,
                )
                try:
                    with self.assertRaises(updater.UpdateSecurityError):
                        updater.download_and_verify_installer(
                            info, dest_dir=Path(tmp), client=client
                        )
                finally:
                    client.close()
                fake_exe = Path(tmp) / "TubeDesk-Setup-x64.exe"
                fake_exe.write_bytes(b"MZ" + b"\x00" * 64)
                with self.assertRaises(updater.UpdateSecurityError):
                    updater.launch_installer(fake_exe)

            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PyQt6.QtWidgets import QApplication
            from ui.update_dialog import UpdateDialog

            _ = QApplication.instance() or QApplication([])
            dlg = UpdateDialog(info)
            self.assertEqual(dlg.btn_start.text(), "Open GitHub Release")

    def test_install_script_and_3os_ci_workflow(self) -> None:
        install_sh = REPO_ROOT / "install.sh"
        self.assertTrue(install_sh.is_file())
        raw = install_sh.read_bytes()
        self.assertNotIn(b"\r\n", raw, "install.sh must use LF line endings")
        text = raw.decode("utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env bash"))
        self.assertIn("python3", text)
        self.assertIn("brew install ffmpeg", text)
        self.assertIn("apt install -y ffmpeg", text)
        self.assertIn("main.py --self-check", text)

        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for needle in (
            "windows-latest",
            "macos-latest",
            "ubuntu-latest",
            "contents: read",
            "QT_QPA_PLATFORM: offscreen",
            "scan_release.py",
        ):
            self.assertIn(needle, ci_text)


if __name__ == "__main__":
    unittest.main()
