"""Focused regression tests for v0.8.4 P0 & P1 audit fixes."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")
os.environ.setdefault("TUBEDESK_DISABLE_TELEMETRY", "1")

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class SilentVideoIntroMergeTests(unittest.TestCase):
    def test_silent_main_video_merges_prepend_and_split(self) -> None:
        from core.video_editor import get_ffmpeg_path, merge_intro_with_video

        ffmpeg = get_ffmpeg_path()
        self.assertTrue(ffmpeg and Path(ffmpeg).exists())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silent_main = root / "silent_main.mp4"
            intro = root / "intro.mp4"
            for out_p, dur, color in ((silent_main, "0.6", "blue"), (intro, "0.3", "red")):
                proc = subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=c={color}:s=320x240:r=25:d={dur}",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        str(out_p),
                    ],
                    capture_output=True,
                    check=False,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))

            out_prepend = root / "merged_prepend.mp4"
            ok_p, path_p, _ = merge_intro_with_video(
                main_video_path=str(silent_main),
                intro_video_path=str(intro),
                split_timestamp=0.0,
                output_path=str(out_prepend),
                use_nvenc=False,
            )
            self.assertTrue(ok_p, f"Prepend merge failed: {path_p}")
            self.assertTrue(out_prepend.is_file() and out_prepend.stat().st_size > 1000)

            out_split = root / "merged_split.mp4"
            ok_s, path_s, _ = merge_intro_with_video(
                main_video_path=str(silent_main),
                intro_video_path=str(intro),
                split_timestamp=0.25,
                output_path=str(out_split),
                use_nvenc=False,
            )
            self.assertTrue(ok_s, f"Split merge failed: {path_s}")
            self.assertTrue(out_split.is_file() and out_split.stat().st_size > 1000)


class CheckpointAndSecretStoreTests(unittest.TestCase):
    def test_unicode_checkpoint_stems_are_unique(self) -> None:
        from core.job_checkpoint import _safe_stem

        s1 = _safe_stem("ক্লাস ১.mp4")
        s2 = _safe_stem("ক্লাস ২.mp4")
        self.assertNotEqual(s1, s2)
        self.assertTrue(len(s1) <= 80 and len(s2) <= 80)
        self.assertTrue(_safe_stem("COM1.mp4").startswith("video_"))
        # Deterministic across calls
        self.assertEqual(s1, _safe_stem("ক্লাস ১.mp4"))

    def test_atomic_posix_machine_key_uses_o_excl_0600_and_unique_tmp(self) -> None:
        from core import secret_store

        with tempfile.TemporaryDirectory() as tmp:
            key_path = Path(tmp) / ".machine_key"
            open_calls = []
            real_open = os.open

            def _spy_open(path, flags, mode=0o777, *args, **kwargs):
                open_calls.append((path, flags, mode))
                return real_open(path, flags, mode, *args, **kwargs)

            with (
                mock.patch.object(secret_store, "_machine_key_path", return_value=key_path),
                mock.patch.object(secret_store.os, "name", "posix"),
                mock.patch.object(secret_store.os, "open", side_effect=_spy_open),
            ):
                key = secret_store._load_or_create_machine_key()

            self.assertEqual(len(key), secret_store._KEY_LEN)
            self.assertTrue(key_path.is_file())
            self.assertEqual(key_path.read_bytes(), key)
            self.assertEqual(len(open_calls), 1)
            tmp_path_str, flags, mode = open_calls[0]
            self.assertIn(".machine_key.", Path(tmp_path_str).name)
            self.assertTrue(flags & os.O_EXCL)
            self.assertTrue(flags & os.O_CREAT)
            self.assertEqual(mode, 0o600)


class BrowserSessionAndCsrfTests(unittest.TestCase):
    def test_dangling_symlink_lock_removed_and_macos_edge_detected(self) -> None:
        from core import browser_session as bs

        with tempfile.TemporaryDirectory() as tmp:
            prof = Path(tmp)
            fake_lock = prof / "SingletonLock"
            unlinked = []

            def _fake_is_symlink(self_p: Path) -> bool:
                return self_p == fake_lock

            def _fake_unlink(self_p: Path) -> None:
                unlinked.append(self_p.name)

            with (
                mock.patch.object(bs, "is_profile_in_use", return_value=False),
                mock.patch.object(Path, "is_symlink", _fake_is_symlink),
                mock.patch.object(Path, "unlink", _fake_unlink),
            ):
                bs.ensure_profile_unlocked(prof)

            self.assertIn("SingletonLock", unlinked)

        class _FakeProc:
            def __init__(self, name: str, cmdline: list[str]):
                self.info = {"pid": 999, "name": name, "cmdline": cmdline}

        with tempfile.TemporaryDirectory() as tmp:
            prof = Path(tmp)
            fake_edge = _FakeProc("Microsoft Edge", ["/Applications/Microsoft Edge.app", f"--user-data-dir={prof.resolve()}"])
            with mock.patch("psutil.process_iter", return_value=[fake_edge]):
                self.assertTrue(bs.is_profile_in_use(prof))

    def test_port_strict_localhost_csrf(self) -> None:
        from fastapi.testclient import TestClient
        from portal import server as portal_server

        client = TestClient(portal_server.app)

        # Reject cross-port localhost origins & referers
        for hdrs in (
            {"Origin": "http://127.0.0.1:3000"},
            {"Origin": "http://localhost:5173"},
            {"Referer": "http://localhost:3000/preview"},
            {"Host": "127.0.0.1:8005", "Origin": "http://127.0.0.1:8000"},
        ):
            resp = client.post("/api/ideas/saved", json={"title": "x"}, headers=hdrs)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for {hdrs}, got {resp.status_code}")
            self.assertEqual(resp.json().get("code"), "csrf_blocked")

        # Matching port succeeds
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            from core import channel_workspace as cw

            cw.ensure_channel_workspaces(root)
            with mock.patch("core.channel_workspace.user_data_root", return_value=root):
                ok_default = client.post(
                    "/api/dna",
                    json={"channel_name": "Same Port Default"},
                    headers={"Origin": "http://127.0.0.1:8000"},
                )
                ok_custom = client.post(
                    "/api/dna",
                    json={"channel_name": "Same Port 8005"},
                    headers={"Host": "127.0.0.1:8005", "Origin": "http://127.0.0.1:8005"},
                )
        self.assertEqual(ok_default.status_code, 200)
        self.assertEqual(ok_custom.status_code, 200)


class DesktopLifecycleAndTelemetryTests(unittest.TestCase):
    def test_setup_wizard_has_single_show_event_calling_titlebar(self) -> None:
        src = (REPO_ROOT / "ui" / "setup_wizard.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        cls_node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SetupWizard")
        show_events = [n for n in cls_node.body if isinstance(n, ast.FunctionDef) and n.name == "showEvent"]
        self.assertEqual(len(show_events), 1, "SetupWizard must have exactly one showEvent method")
        body_src = ast.get_source_segment(src, show_events[0]) or ""
        self.assertIn("_apply_titlebar", body_src)

    def test_on_video_done_updates_queue_path_and_emits_nested_telemetry(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import DesktopMainWindow

        _ = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        try:
            old_path = str(REPO_ROOT / "old_name.mp4")
            new_path = str(REPO_ROOT / "SEO Title" / "SEO Title.mp4")
            win.video_queue = [{"path": old_path, "name": "old_name.mp4", "selected": True}]
            win.table.setRowCount(1)
            events = []

            with (
                mock.patch("core.telemetry.track_event", side_effect=lambda ev, **kw: events.append((ev, kw))),
                mock.patch.object(win, "_display_video_deliverables"),
            ):
                win._on_video_done(
                    {
                        "video_index": 0,
                        "status": "Success",
                        "final_video_path": new_path,
                        "seo": {"title": "SEO Title", "ai_skipped": False},
                        "thumbnail_image": str(REPO_ROOT / "SEO Title" / "thumb.jpg"),
                    }
                )
            self.assertEqual(win.video_queue[0]["path"], new_path)
            self.assertEqual(win.video_queue[0]["name"], "SEO Title.mp4")
            steps = [kw.get("step") for ev, kw in events if ev == "funnel_step"]
            self.assertIn("process_completed", steps)
            self.assertIn("seo_generated", steps)
            self.assertIn("thumbnail_generated", steps)

            # ai_skipped=True must NOT emit seo_generated
            events.clear()
            with (
                mock.patch("core.telemetry.track_event", side_effect=lambda ev, **kw: events.append((ev, kw))),
                mock.patch.object(win, "_display_video_deliverables"),
            ):
                win._on_video_done(
                    {
                        "video_index": 0,
                        "status": "Captions ready",
                        "final_video_path": new_path,
                        "seo": {"title": "Raw Stem", "ai_skipped": True},
                        "thumbnail_image": "",
                    }
                )
            steps2 = [kw.get("step") for ev, kw in events if ev == "funnel_step"]
            self.assertNotIn("seo_generated", steps2)
            self.assertNotIn("thumbnail_generated", steps2)
        finally:
            win.prepare_for_update_exit()
            win.close()

    def test_processing_worker_unloads_transcriber_on_exit_and_error(self) -> None:
        from ui.desktop_app import ProcessingWorker

        fake_transcriber = mock.Mock()
        for label, side_effect in (("normal", None), ("error", RuntimeError("boom"))):
            with self.subTest(case=label):
                fake_transcriber.reset_mock()
                worker = ProcessingWorker(
                    video_queue=[],
                    workflow_mode="local",
                    whisper_model="tiny",
                    whisper_device="cpu",
                    whisper_compute_type="int8",
                    language_choice="Auto-Detect",
                    groq_keys=[],
                    groq_model="openai/gpt-oss-20b",
                    auto_bundle=False,
                    auto_rename=False,
                    auto_export=False,
                    auto_thumbnail=False,
                )
                worker._active_transcriber = fake_transcriber
                if side_effect is not None:
                    with mock.patch.object(worker, "_run_queue_body", side_effect=side_effect):
                        with self.assertRaises(RuntimeError):
                            worker.run()
                else:
                    worker.run()
                fake_transcriber.unload.assert_called_once()

    def test_prepare_for_update_exit_waits_on_stats_optimize_and_conn_workers(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import DesktopMainWindow

        _ = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        try:
            def _make_running_worker():
                w = mock.Mock()
                w.isRunning.return_value = True
                return w

            w_stats = _make_running_worker()
            w_opt = _make_running_worker()
            w_conn = _make_running_worker()
            win._stats_worker = w_stats
            win._video_optimize_worker = w_opt
            win._conn_test_workers = [w_conn]
            win._shutdown_prepared = False
            win.prepare_for_update_exit()

            w_stats.wait.assert_called_with(2000)
            w_opt.wait.assert_called_with(2000)
            w_conn.wait.assert_called_with(2000)
        finally:
            win.close()

    def test_monitor_timer_battery_intervals_and_minimized_skip(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from ui.desktop_app import DesktopMainWindow

        _ = QApplication.instance() or QApplication(sys.argv)
        win = DesktopMainWindow()
        try:
            self.assertEqual(win.monitor_timer.interval(), 5000)

            with mock.patch.object(win, "models_hub") as mock_hub:
                mock_hub.refresh_all = mock.Mock()
                win._switch_workspace("models")
            self.assertEqual(win.monitor_timer.interval(), 2000)

            win._switch_workspace("queue")
            self.assertEqual(win.monitor_timer.interval(), 5000)

            win.set_processing_lock(True)
            self.assertEqual(win.monitor_timer.interval(), 2000)

            win.set_processing_lock(False)
            self.assertEqual(win.monitor_timer.interval(), 5000)

            win._stats_worker = None
            with mock.patch.object(win, "isMinimized", return_value=True):
                win._poll_system_stats()
            self.assertIsNone(win._stats_worker)
        finally:
            win.prepare_for_update_exit()
            win.close()


if __name__ == "__main__":
    unittest.main()
