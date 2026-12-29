"""Automated SEV-0 Zero-Silent-Upload Safety Guard tests.

Proves that:
  1. ProcessingWorker (Process Queue) makes 0 calls to YouTubeUploader.upload_video,
     even if a hostile "Full Auto-Pilot (generate + upload private)" workflow_mode is passed.
  2. VideoOptimizeWorker (Optimize Video) makes 0 calls to YouTubeUploader.upload_video.
  3. Send to Publish (_send_current_to_uploader) only stages the bundle & switches to Publish
     with 0 calls to YouTubeUploader.upload_video.
  4. Calling YouTubeUploader.upload_video without user_confirmed=True raises
     UploadNotConfirmedError; YouTubeUploadWorker(user_confirmed=False) makes 0 uploads;
     cancelling ConfirmUploadDialog blocks upload completely (Cancel is default focus).
  5. Only clicking the Publish tab's explicit "Upload to YouTube" flow AND confirming
     ConfirmUploadDialog invokes YouTubeUploader.upload_video(..., user_confirmed=True).
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog

from core.youtube_uploader import UploadNotConfirmedError, YouTubeUploader
from ui.channel_dna_widget import VideoOptimizeWorker
from ui.confirm_upload_dialog import ConfirmUploadDialog
from ui.desktop_app import DesktopMainWindow, ProcessingWorker, YouTubeUploadWorker


class TestUploadSafetyGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_01_processing_worker_never_uploads_even_with_autopilot_string(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tubedesk_guard_") as tmp:
            vp = Path(tmp) / "demo.mp4"
            vp.write_bytes(b"fake-video-bytes")
            out_dir = Path(tmp) / "out"
            out_dir.mkdir()

            fake_transcript = {
                "text": "Hello world tutorial.",
                "timestamped_text": "00:00 - Hello world tutorial.",
                "segments": [{"start": 0.0, "end": 3.0, "text": "Hello world tutorial.", "timestamp": "00:00"}],
                "duration": 3.0,
                "language": "en",
            }
            fake_seo = {
                "title": "Demo Video Title",
                "summary": "Summary",
                "description": "00:00 Intro",
                "tags": "demo",
                "thumbnail_prompt": "Bold 16:9 tech scene, no text",
            }

            worker = ProcessingWorker(
                video_queue=[{"path": str(vp), "name": "demo.mp4", "queue_index": 0}],
                workflow_mode="Full Auto-Pilot (generate + upload private)",
                whisper_model="small",
                whisper_device="cpu",
                whisper_compute_type="int8",
                language_choice="English (en)",
                groq_keys=["gsk_fake"],
                groq_model="openai/gpt-oss-20b",
                auto_bundle=False,
                auto_rename=False,
                auto_export=False,
                auto_thumbnail=False,
                skip_ai=False,
                execution_mode="local_byok",
                deep_audio_analysis=False,
                speech_audio_cleanup=False,
            )

            with patch.object(YouTubeUploader, "upload_video") as mock_upload, patch(
                "ui.desktop_app.transcribe_for_mode", return_value=(fake_transcript, None)
            ), patch(
                "ui.desktop_app.generate_seo_for_mode", return_value=(fake_seo, None)
            ):
                worker.run()
                self.assertEqual(mock_upload.call_count, 0)

    def test_02_video_optimize_worker_never_uploads(self) -> None:
        worker = VideoOptimizeWorker(
            video_index=0,
            filename="demo.mp4",
            transcript="00:00 Demo transcript",
            duration_seconds=30.0,
        )
        with patch.object(YouTubeUploader, "upload_video") as mock_upload, patch(
            "ui.channel_dna_widget.generate_seo_for_mode",
            return_value=({"title": "Opt Title", "description": "desc", "tags": "py"}, None),
        ), patch(
            "ui.channel_dna_widget.load_user_settings",
            return_value={"execution_mode": "local_byok"},
        ), patch(
            "ui.channel_dna_widget.get_active_byo_credentials",
            return_value={"provider": "groq", "api_key": "gsk_fake"},
        ):
            worker.run()
            self.assertEqual(mock_upload.call_count, 0)

    def test_03_send_to_publish_only_stages_and_switches_tab(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tubedesk_stage_") as tmp:
            vp = Path(tmp) / "staged.mp4"
            vp.write_bytes(b"video")

            fake_win = MagicMock()
            fake_win.combo_inspect_video.currentIndex.return_value = 0
            fake_win.processed_results = {
                0: {
                    "final_video_path": str(vp),
                    "filename": "staged.mp4",
                    "seo": {"title": "Staged Video", "description": "d", "tags": "t"},
                    "transcript": {"language": "en"},
                    "thumbnail_image": "",
                }
            }
            fake_win.youtube_upload_items = []

            with patch.object(YouTubeUploader, "upload_video") as mock_upload:
                DesktopMainWindow._send_current_to_uploader(fake_win)
                self.assertEqual(mock_upload.call_count, 0)

            self.assertEqual(len(fake_win.youtube_upload_items), 1)
            self.assertEqual(fake_win.youtube_upload_items[0]["title"], "Staged Video")
            fake_win._refresh_youtube_table.assert_called_once()
            fake_win._switch_workspace.assert_called_once_with("publish")

    def test_04_unconfirmed_upload_blocked_at_every_layer(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tubedesk_block_") as tmp:
            vp = Path(tmp) / "clip.mp4"
            vp.write_bytes(b"mp4")

            # 4a. Direct YouTubeUploader.upload_video without user_confirmed=True raises
            uploader = YouTubeUploader()
            uploader.service = MagicMock()
            with self.assertRaises(UploadNotConfirmedError):
                uploader.upload_video(
                    video_path=str(vp),
                    title="Blocked",
                    description="Should never upload",
                )
            self.assertEqual(uploader.service.videos.return_value.insert.call_count, 0)

            # 4b. YouTubeUploadWorker with user_confirmed=False blocks immediately
            worker = YouTubeUploadWorker(
                [{"video_path": str(vp), "title": "Blocked", "privacy": "private"}],
                user_confirmed=False,
            )
            with patch.object(worker.uploader, "upload_video") as mock_upload:
                worker.run()
                self.assertEqual(mock_upload.call_count, 0)

            # 4c. ConfirmUploadDialog shows channel/title/visibility/thumbnail & Cancel is default
            dlg = ConfirmUploadDialog(
                [
                    {
                        "video_path": str(vp),
                        "title": "My Real Video",
                        "privacy": "private",
                        "thumbnail_path": "",
                    }
                ],
                channel_display="CodeWithPritom (@CodeWithPritom)",
            )
            self.assertTrue(dlg.btn_cancel.isDefault())
            self.assertFalse(dlg.btn_confirm.isDefault())
            dlg.close()

            # 4d. Cancelling ConfirmUploadDialog inside _start_youtube_upload aborts with 0 uploads
            fake_win = MagicMock()
            fake_win.youtube_upload_items = [
                {"video_path": str(vp), "title": "My Real Video", "privacy": "private"}
            ]
            fake_win.youtube_uploader = uploader
            fake_win.youtube_uploader.service = MagicMock()
            fake_win.yt_table.rowCount.return_value = 0
            fake_win.lbl_channel_name.text.return_value = "CodeWithPritom"

            with patch("ui.confirm_upload_dialog.ConfirmUploadDialog", return_value=MagicMock(exec=MagicMock(return_value=QDialog.DialogCode.Rejected))), patch.object(
                YouTubeUploader, "upload_video"
            ) as mock_upload, patch("ui.desktop_app.YouTubeUploadWorker") as mock_worker_cls:
                DesktopMainWindow._start_youtube_upload(fake_win)
                self.assertEqual(mock_upload.call_count, 0)
                self.assertEqual(mock_worker_cls.call_count, 0)

    def test_05_confirmed_publish_tab_upload_calls_uploader_once(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tubedesk_ok_") as tmp:
            vp = Path(tmp) / "approved.mp4"
            vp.write_bytes(b"mp4")

            captured_workers = []

            class _FakeWorker:
                def __init__(self, items, *, user_confirmed=False, trigger_source=""):
                    self.items = items
                    self.user_confirmed = user_confirmed
                    self.trigger_source = trigger_source
                    self.progress_signal = MagicMock()
                    self.log_signal = MagicMock()
                    self.item_done_signal = MagicMock()
                    self.queue_done_signal = MagicMock()
                    self.started = False
                    captured_workers.append(self)

                def start(self):
                    self.started = True

            fake_win = MagicMock()
            fake_win.youtube_upload_items = [
                {"video_path": str(vp), "title": "Approved Upload", "privacy": "private"}
            ]
            fake_win.youtube_uploader = MagicMock()
            fake_win.youtube_uploader.service = MagicMock()
            fake_win.yt_table.rowCount.return_value = 0
            fake_win.lbl_channel_name.text.return_value = "CodeWithPritom"

            with patch("ui.confirm_upload_dialog.ConfirmUploadDialog", return_value=MagicMock(exec=MagicMock(return_value=QDialog.DialogCode.Accepted))), patch(
                "ui.desktop_app.YouTubeUploadWorker", side_effect=_FakeWorker
            ):
                DesktopMainWindow._start_youtube_upload(fake_win)

            self.assertEqual(len(captured_workers), 1)
            self.assertTrue(captured_workers[0].started)
            self.assertTrue(captured_workers[0].user_confirmed)
            self.assertEqual(captured_workers[0].trigger_source, "publish_tab_confirm_dialog")

            # Verify confirmed YouTubeUploadWorker passes user_confirmed=True to uploader
            real_worker = YouTubeUploadWorker(
                fake_win.youtube_upload_items,
                user_confirmed=True,
                trigger_source="publish_tab_confirm_dialog",
            )
            with patch.object(
                real_worker.uploader,
                "upload_video",
                return_value={"success": True, "video_url": "https://youtu.be/abc123"},
            ) as mock_upload:
                real_worker.run()
                self.assertEqual(mock_upload.call_count, 1)
                self.assertTrue(mock_upload.call_args.kwargs["user_confirmed"])


if __name__ == "__main__":
    unittest.main()
