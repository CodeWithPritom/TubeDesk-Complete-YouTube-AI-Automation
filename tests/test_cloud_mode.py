"""
Hybrid Cloud mode tests against the local mock TubeDesk API.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.mock_cloud_server import (
    MockCloudServer,
    reset_accounts,
    COSTS,
    _TRANSCRIBE_CALLS,
    _SKILL_CALLS,
)
from core.cloud_client import (
    CHUNK_TARGET_BYTES,
    CloudAPIError,
    TubeDeskCloudClient,
    estimate_queue_credits,
    format_account_badge,
    format_engine_banner,
    merge_chunk_transcripts,
    split_audio_for_cloud,
)
from core.video_editor import get_ffmpeg_path
from core.user_settings import save_user_settings, load_user_settings
from config import EXECUTION_MODE_CLOUD, EXECUTION_MODE_LOCAL


class CloudModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from config import BASE_DIR, USER_SETTINGS_FILE

        cls._settings_path = Path(USER_SETTINGS_FILE)
        cls._settings_backup = (
            cls._settings_path.read_text(encoding="utf-8") if cls._settings_path.exists() else None
        )
        cls._env_path = BASE_DIR / ".env"
        cls._env_backup = cls._env_path.read_text(encoding="utf-8") if cls._env_path.exists() else None
        cls.server = MockCloudServer(port=8765)
        cls.base_url = cls.server.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()
        if cls._settings_backup is None:
            if cls._settings_path.exists():
                cls._settings_path.unlink()
        else:
            cls._settings_path.write_text(cls._settings_backup, encoding="utf-8")
        if cls._env_backup is not None:
            cls._env_path.write_text(cls._env_backup, encoding="utf-8")

    def setUp(self):
        reset_accounts()

    def test_account_status_trial_key(self):
        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
        status = client.get_account_status()
        self.assertTrue(status.get("trial_active"))
        self.assertEqual(status.get("credits_remaining"), 100)
        self.assertEqual(status.get("owner", {}).get("email"), "mock@tubedesk.test")
        self.assertEqual(status.get("key", {}).get("label"), "Desktop test key")
        self.assertIn("preview", status.get("key") or {})
        self.assertIn("pricing", status)
        badge = format_account_badge(status)
        self.assertIn("cr", badge.lower())
        banner = format_engine_banner(cloud=True, status=status, verified=True)
        self.assertIn("Desktop test key", banner)
        self.assertIn("mock@tubedesk.test", banner)

    def test_invalid_key_401(self):
        client = TubeDeskCloudClient(api_key="td_live_invalid", base_url=self.base_url)
        with self.assertRaises(CloudAPIError) as ctx:
            client.get_account_status()
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.code, "unauthorized")
        self.assertTrue(ctx.exception.upgrade_url)

    def test_expired_trial_402(self):
        client = TubeDeskCloudClient(api_key="td_live_test_expired", base_url=self.base_url)
        with self.assertRaises(CloudAPIError) as ctx:
            client.get_account_status()
        self.assertEqual(ctx.exception.status_code, 402)
        self.assertEqual(ctx.exception.code, "payment_required")

    def test_usage_and_job_title_header(self):
        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
        seo = client.generate_seo(
            filename="demo.mp4",
            transcript="Hello",
            job_title="My Demo Job",
        )
        self.assertEqual(seo.get("credits_charged"), COSTS["seo"])
        usage = client.get_usage_history(limit=10)
        self.assertIn("events", usage)
        self.assertIn("key_breakdown", usage)
        self.assertTrue(usage["events"])
        self.assertEqual(usage["events"][0].get("job_title"), "My Demo Job")
        self.assertIn("skill_slug", usage["events"][0])
        self.assertEqual(usage["events"][0].get("skill_slug"), "")
        self.assertTrue(usage["key_breakdown"])

    def test_list_and_run_skills(self):
        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
        listed = client.list_skills()
        self.assertTrue(listed.get("skills"))
        slugs = [s.get("slug") for s in listed["skills"]]
        self.assertIn("retention-hook-doctor", slugs)
        self.assertEqual(listed.get("key", {}).get("label"), "Desktop test key")
        self.assertEqual(listed.get("owner", {}).get("email"), "mock@tubedesk.test")
        cached = client.list_skills()
        self.assertEqual(cached, listed)
        refreshed = client.list_skills(force_refresh=True)
        self.assertEqual(len(refreshed.get("skills") or []), len(listed.get("skills") or []))

        ran = client.run_skill(
            "retention-hook-doctor",
            transcript="Hello arrays",
            topic="Python arrays",
            language="en",
            channel_memory={"entity": {"brand_name": "Demo"}},
            extra_context="",
            job_title="arrays.mp4",
        )
        self.assertTrue(ran.get("ok"))
        self.assertEqual(ran.get("skill_slug"), "retention-hook-doctor")
        self.assertIn("rewritten_hook", ran.get("result") or {})
        self.assertEqual(ran.get("credits_charged"), 2)
        self.assertEqual(ran.get("credits_remaining"), 98)
        self.assertEqual(ran.get("key", {}).get("preview"), "td_live_…trial")
        self.assertEqual(ran.get("owner", {}).get("email"), "mock@tubedesk.test")
        self.assertTrue(_SKILL_CALLS)
        self.assertEqual(_SKILL_CALLS[0].get("header_job"), "arrays.mp4")
        self.assertEqual(_SKILL_CALLS[0].get("job_title"), "arrays.mp4")

        usage = client.get_usage_history(limit=10)
        self.assertEqual(usage["events"][0].get("skill_slug"), "retention-hook-doctor")
        self.assertEqual(usage["events"][0].get("action"), "skill")
        self.assertNotIn("provider_key_id", usage["events"][0])
        self.assertNotIn("estimated_cogs_usd", usage["events"][0])

    def test_credit_deduction_across_calls(self):
        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
        # SEO (no audio needed)
        seo = client.generate_seo(
            filename="demo.mp4",
            transcript="Hello world transcript about arrays.",
            channel_memory={"entity": {"brand_name": "Demo"}},
        )
        self.assertIn("title", seo)
        status = client.get_account_status()
        self.assertEqual(
            status["credits_remaining"],
            100 - COSTS["seo"],
        )

        # Thumbnail
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "thumb.jpg")
            ok, path = client.generate_thumbnail(prompt="PYTHON ARRAYS", output_path=out)
            self.assertTrue(ok)
            self.assertTrue(Path(path).exists())
            self.assertGreater(Path(path).stat().st_size, 500)

        status = client.get_account_status()
        self.assertEqual(
            status["credits_remaining"],
            100 - COSTS["seo"] - COSTS["thumbnail"],
        )

    def test_user_settings_default_local(self):
        # Ensure default remains local_byok when explicitly saved
        data = save_user_settings(execution_mode=EXECUTION_MODE_LOCAL, tubedesk_api_key="")
        self.assertEqual(data["execution_mode"], EXECUTION_MODE_LOCAL)
        loaded = load_user_settings()
        self.assertEqual(loaded["execution_mode"], EXECUTION_MODE_LOCAL)

    def test_provider_router_cloud_seo(self):
        from core.provider_router import generate_seo_for_mode

        os.environ["TUBEDESK_CLOUD_URL"] = self.base_url
        result, gen = generate_seo_for_mode(
            mode=EXECUTION_MODE_CLOUD,
            filename="arrays.mp4",
            timestamped_transcript="00:00 - arrays explained",
            tubedesk_api_key="td_live_test_trial",
            cloud_url=self.base_url,
        )
        self.assertIsNone(gen)
        self.assertTrue(result.get("title"))
        self.assertEqual(result.get("source"), "tubedesk_cloud")

    def test_merge_chunk_transcripts_offsets_timestamps(self):
        merged = merge_chunk_transcripts(
            [
                {
                    "offset_seconds": 0,
                    "result": {
                        "text": "hello",
                        "segments": [{"start": 0.0, "end": 1.5, "text": "hello"}],
                        "duration": 2.0,
                        "language": "en",
                        "credits_charged": 1,
                        "credits_remaining": 99,
                    },
                },
                {
                    "offset_seconds": 120,
                    "result": {
                        "text": "world",
                        "segments": [{"start": 0.5, "end": 2.0, "text": "world"}],
                        "duration": 2.0,
                        "language": "en",
                        "credits_charged": 1,
                        "credits_remaining": 98,
                    },
                },
            ]
        )
        self.assertEqual(merged["text"], "hello world")
        self.assertEqual(merged["segments"][1]["start"], 120.5)
        self.assertEqual(merged["credits_charged"], 2)
        self.assertEqual(merged["credits_remaining"], 98)
        self.assertEqual(merged["chunk_count"], 2)

    def test_queue_cost_estimate_local_vs_cloud_math(self):
        est = estimate_queue_credits(
            [{"duration": 90, "selected": True}, {"duration": 30, "selected": True}],
            do_transcribe=True,
            do_seo=True,
            do_thumbnail=True,
        )
        # 90s -> 2 min, 30s -> 1 min; +2 SEO +5 thumb each
        self.assertEqual(est["transcribe"], 3)
        self.assertEqual(est["seo"], 4)
        self.assertEqual(est["thumbnail"], 10)
        self.assertEqual(est["total"], 17)

    def test_chunked_transcribe_over_3_8_mb(self):
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            self.skipTest("ffmpeg not available")

        with tempfile.TemporaryDirectory() as tmp:
            audio = str(Path(tmp) / "long.wav")
            # PCM 16 kHz mono is ~32 KB/s; 180s ≈ 5.7 MB, over the 3.8 MB chunk target.
            # Opus silence compresses too well to trip the splitter.
            import subprocess

            cmd = [
                ffmpeg, "-y",
                "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
                "-t", "180",
                "-c:a", "pcm_s16le",
                audio,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if proc.returncode != 0 or not Path(audio).exists():
                self.skipTest("could not synthesize long opus fixture")
            size = Path(audio).stat().st_size
            self.assertGreater(size, CHUNK_TARGET_BYTES)

            chunks = split_audio_for_cloud(audio)
            try:
                self.assertGreater(len(chunks), 1)
                for chunk in chunks:
                    self.assertLessEqual(Path(chunk["path"]).stat().st_size, CHUNK_TARGET_BYTES)
            finally:
                for chunk in chunks:
                    if chunk.get("owned"):
                        Path(chunk["path"]).unlink(missing_ok=True)

            # Drive the client transcribe path by stubbing video extraction to this fixture.
            import core.cloud_client as cc

            original = cc.extract_audio_for_cloud

            def _fake_extract(video_path, **kwargs):
                dest = str(Path(tmp) / "extracted.wav")
                Path(dest).write_bytes(Path(audio).read_bytes())
                return dest

            cc.extract_audio_for_cloud = _fake_extract
            try:
                client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
                dummy_video = str(Path(tmp) / "long-video.mp4")
                Path(dummy_video).write_bytes(b"not-a-real-video")
                result = client.transcribe(dummy_video, job_title="long-video.mp4")
            finally:
                cc.extract_audio_for_cloud = original

            self.assertGreaterEqual(len(_TRANSCRIBE_CALLS), 2)
            self.assertTrue(all(c.get("job_title") == "long-video.mp4" for c in _TRANSCRIBE_CALLS))
            self.assertGreaterEqual(result.get("chunk_count") or 0, 2)
            self.assertTrue(result.get("text"))
            # temps from fake extract + chunks must be gone
            self.assertFalse(Path(tmp, "extracted.wav").exists())

    def test_skills_widget_and_usage_dialog_offscreen(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ["TUBEDESK_SKIP_WIZARD"] = "1"
        from PyQt6.QtWidgets import QApplication

        from config import BASE_DIR, USER_SETTINGS_FILE
        from ui.cloud_dialogs import CloudUsageDialog
        from ui.cloud_skills_widget import CloudSkillsPanel, attribution_line, format_skill_result
        from ui.desktop_app import DesktopMainWindow

        settings_path = Path(USER_SETTINGS_FILE)
        backup = settings_path.read_text(encoding="utf-8") if settings_path.exists() else None
        env_path = BASE_DIR / ".env"
        env_backup = env_path.read_text(encoding="utf-8") if env_path.exists() else None
        app = QApplication.instance() or QApplication(sys.argv)
        window = None
        dialog = None
        try:
            save_user_settings(execution_mode=EXECUTION_MODE_LOCAL, tubedesk_api_key="")
            window = DesktopMainWindow()
            window.show()
            app.processEvents()
            self.assertTrue(hasattr(window, "cloud_skills_panel"))
            panel = window.cloud_skills_panel
            self.assertIsInstance(panel, CloudSkillsPanel)
            self.assertIn("3-Day Free Trial", panel.lbl_hint.text())
            self.assertIn("Local / BYOK", panel.lbl_attribution.text())

            save_user_settings(
                execution_mode=EXECUTION_MODE_CLOUD,
                tubedesk_api_key="td_live_test_trial",
                tubedesk_cloud_url=self.base_url,
            )
            os.environ["TUBEDESK_CLOUD_URL"] = self.base_url
            panel.refresh_from_host(force_refresh=True)
            worker = panel._list_worker
            if worker is not None:
                worker.wait(8000)
            app.processEvents()
            self.assertTrue(panel._skills)
            billed_bits = [panel.lbl_attribution.text(), str(panel._key)]
            for i in range(panel.cards_layout.count()):
                widget = panel.cards_layout.itemAt(i).widget()
                if widget is None:
                    continue
                for lab in widget.findChildren(type(panel.lbl_attribution)):
                    billed_bits.append(lab.text())
            billed_blob = " ".join(billed_bits)
            self.assertIn("Desktop test key", billed_blob)
            self.assertIn("Billed to Key:", billed_blob)
            self.assertIn("Cost:", billed_blob)
            line = attribution_line(
                key={"label": "Desktop test key", "preview": "td_live_…trial"},
                owner={"email": "mock@tubedesk.test"},
                cost=2,
            )
            self.assertIn('Billed to Key: "Desktop test key"', line)
            self.assertIn("Cost: 2 cr", line)
            md = format_skill_result({"rewritten_hook": "Hello", "pattern_interrupts": ["A"]})
            self.assertIn("Rewritten Hook", md)

            client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
            client.generate_seo(
                filename="demo.mp4",
                transcript="Hello",
                job_title="Classic SEO Job",
            )
            client.run_skill(
                "retention-hook-doctor",
                transcript="Hello arrays",
                topic="Python arrays",
                language="en",
                channel_memory={"entity": {"brand_name": "Demo"}},
                extra_context="",
                job_title="arrays.mp4",
            )
            dialog = CloudUsageDialog(
                window,
                api_key="td_live_test_trial",
                base_url=self.base_url,
            )
            headers = [
                dialog.tbl_events.horizontalHeaderItem(i).text()
                for i in range(dialog.tbl_events.columnCount())
            ]
            self.assertIn("Skill", headers)
            skill_col = headers.index("Skill")
            action_col = headers.index("Action")
            skill_values = []
            action_values = []
            for row in range(dialog.tbl_events.rowCount()):
                skill_item = dialog.tbl_events.item(row, skill_col)
                action_item = dialog.tbl_events.item(row, action_col)
                skill_values.append("" if skill_item is None else skill_item.text())
                action_values.append("" if action_item is None else action_item.text())
            self.assertIn("retention-hook-doctor", skill_values)
            classic_rows = [i for i, action in enumerate(action_values) if action == "seo"]
            self.assertTrue(classic_rows)
            self.assertEqual(skill_values[classic_rows[0]], "seo")
            dialog.close()
        finally:
            if dialog is not None:
                dialog.close()
            if window is not None:
                window.close()
            app.processEvents()
            if backup is None:
                if settings_path.exists():
                    settings_path.unlink()
            else:
                settings_path.write_text(backup, encoding="utf-8")
            if env_backup is not None:
                env_path.write_text(env_backup, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
