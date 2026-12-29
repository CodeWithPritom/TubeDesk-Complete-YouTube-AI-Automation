"""Multi-channel workspaces, DPAPI token storage, Cloud OAuth contract, upload safety."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.mock_cloud_server import MockCloudServer, reset_accounts, _OAUTH_INITS, _OAUTH_REFRESHES
from core.cloud_client import TubeDeskCloudClient
from core.secret_store import (
    dpapi_available,
    migrate_plaintext_token,
    read_secret_json,
    write_secret_file,
)
from core.channel_workspace import (
    ensure_channel_workspaces,
    get_description_footer,
    list_workspaces,
    load_token_payload,
    memory_path,
    read_active_channel_id,
    sanitize_channel_id,
    save_token_payload,
    set_active_channel,
    token_path,
    workspace_dir,
)
from core.chapter_validator import autofix_chapters, validate_chapters
from core.publish_pack import export_publish_pack
from core.youtube_oauth import (
    CloudBrokerCredentials,
    CloudKeyMissing,
    persist_cloud_redeem,
    start_cloud_oauth,
)
from core.youtube_uploader import YouTubeUploader, _synthetic_field_rejected
from core.user_settings import load_user_settings, save_user_settings


SHIPPED_DEFAULT_FILES = [
    ROOT / "config.py",
    ROOT / "ui" / "views.py",
    ROOT / "ui" / "desktop_app.py",
    ROOT / "ui" / "setup_wizard.py",
    ROOT / "portal" / "server.py",
    ROOT / "portal" / "ai_strategist.py",
    ROOT / "core" / "seo_generator.py",
    ROOT / "README.md",
]

LEAK_NEEDLES = [
    "CodeWithPritom",
    "catalyst-smart-classroom",
    "td_live_",
]


class MultiChannelAndSecurityTests(unittest.TestCase):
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

    def test_sanitize_channel_id_blocks_path_traversal(self):
        self.assertEqual(sanitize_channel_id("../evil"), "___evil")
        self.assertEqual(sanitize_channel_id("UC_ok-1"), "UC_ok-1")
        self.assertNotIn("..", sanitize_channel_id("..\\windows"))
        self.assertNotIn("/", sanitize_channel_id("a/b"))

    def test_dpapi_or_fallback_roundtrip_and_verified_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "token.dpapi"
            payload = {"token": "abc", "refresh_token": "xyz", "auth_mode": "cloud_oauth"}
            write_secret_file(dest, payload)
            raw = dest.read_bytes()
            self.assertNotIn(b"refresh_token", raw)
            restored = read_secret_json(dest)
            self.assertEqual(restored["refresh_token"], "xyz")
            if dpapi_available():
                self.assertFalse(raw.startswith(b"{"))

    def test_legacy_plaintext_token_migrates_only_after_verified_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "youtube_token.json"
            dest = Path(tmp) / "token.dpapi"
            legacy.write_text(json.dumps({"token": "plain", "refresh_token": "r1"}), encoding="utf-8")
            self.assertTrue(migrate_plaintext_token(legacy, dest))
            self.assertTrue(dest.is_file())
            self.assertFalse(legacy.exists())
            self.assertEqual(read_secret_json(dest)["token"], "plain")

    def test_workspace_isolation_and_live_active_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ensure_channel_workspaces(root)
            set_active_channel("UC_AAA", root)
            save_token_payload({"token": "a", "auth_mode": "byo_oauth"}, "UC_AAA", root)
            (workspace_dir("UC_AAA", root) / "description_footer.txt").write_text("footer-a", encoding="utf-8")
            set_active_channel("UC_BBB", root)
            save_token_payload({"token": "b", "auth_mode": "cloud_oauth"}, "UC_BBB", root)
            (workspace_dir("UC_BBB", root) / "description_footer.txt").write_text("footer-b", encoding="utf-8")

            self.assertEqual(read_active_channel_id(root), "UC_BBB")
            self.assertEqual(load_token_payload(None, root)["token"], "b")
            self.assertEqual(get_description_footer(root), "footer-b")
            set_active_channel("UC_AAA", root)
            self.assertEqual(load_token_payload(None, root)["token"], "a")
            self.assertEqual(get_description_footer(root), "footer-a")
            ids = {row["channel_id"] for row in list_workspaces(root)}
            self.assertIn("UC_AAA", ids)
            self.assertIn("UC_BBB", ids)
            self.assertTrue(str(token_path("UC_AAA", root)).endswith("token.dpapi"))
            self.assertTrue(memory_path("UC_AAA", root).name == "channel_memory.json")

    def test_legacy_migration_copies_without_wiping_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            memory = {
                "channel": {"id": "UC_FOUNDER", "title": "Local Dev Channel", "handle": "@local"},
                "agent_brief": "keep me",
            }
            (root / "data" / "channel_memory.json").write_text(json.dumps(memory), encoding="utf-8")
            (root / "data" / "description_footer.txt").write_text("local footer", encoding="utf-8")
            (root / "youtube_token.json").write_text(
                json.dumps({"token": "legacy", "refresh_token": "rr"}), encoding="utf-8"
            )
            cid = ensure_channel_workspaces(root)
            self.assertEqual(cid, "UC_FOUNDER")
            copied = json.loads(memory_path("UC_FOUNDER", root).read_text(encoding="utf-8"))
            self.assertEqual(copied["agent_brief"], "keep me")
            self.assertTrue((root / "data" / "channel_memory.json").is_file())
            self.assertTrue((root / "data" / "description_footer.txt").is_file())
            self.assertEqual(load_token_payload("UC_FOUNDER", root)["token"], "legacy")
            self.assertFalse((root / "youtube_token.json").exists())

    def test_oauth_init_uses_contract_state_field(self):
        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)
        data = client.init_youtube_oauth(callback_port=17865, state="desktop-csrf-state")
        self.assertTrue(data.get("ok"))
        self.assertIn("auth_url", data)
        self.assertNotIn("td_live_", data["auth_url"])
        self.assertEqual(_OAUTH_INITS[-1]["state"], "desktop-csrf-state")
        self.assertNotIn("desktop_state", _OAUTH_INITS[-1]["body"])

    def test_cloud_oauth_loopback_redeem_and_refresh(self):
        save_user_settings(tubedesk_api_key="td_live_test_trial", tubedesk_cloud_url=self.base_url)
        client = TubeDeskCloudClient(api_key="td_live_test_trial", base_url=self.base_url)

        def _open(url: str) -> None:
            urlopen(url, timeout=5).read()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("core.channel_workspace.user_data_root", return_value=root), patch(
                "core.youtube_oauth.save_token_payload",
                side_effect=lambda payload, channel_id=None, root=root: save_token_payload(
                    payload, channel_id, root
                ),
            ), patch(
                "core.youtube_oauth.save_meta",
                side_effect=lambda meta, root=root: __import__(
                    "core.channel_workspace", fromlist=["save_meta"]
                ).save_meta(meta, root),
            ), patch(
                "core.youtube_oauth.set_active_channel",
                side_effect=lambda cid, root=root: set_active_channel(cid, root),
            ):
                ensure_channel_workspaces(root)
                result = start_cloud_oauth(
                    open_browser=True,
                    timeout=8,
                    client=client,
                    browser_opener=_open,
                )
            self.assertTrue(result.get("ok"))
            self.assertEqual(result["channel"]["channel_id"], "UC_MOCK_CHANNEL")
            payload = load_token_payload("UC_MOCK_CHANNEL", root)
            self.assertEqual(payload["auth_mode"], "cloud_oauth")
            self.assertEqual(payload["refresh_token"], "mock-refresh-token")

        creds = CloudBrokerCredentials(
            token="old",
            refresh_token="mock-refresh-token",
            token_uri="https://oauth2.googleapis.com/token",
            client_id="tubedesk-cloud-broker",
            client_secret="unused",
            persist_channel_id="UC_MOCK_CHANNEL",
        )
        with patch("core.youtube_oauth.TubeDeskCloudClient", return_value=client), patch(
            "core.youtube_oauth.load_token_payload",
            return_value={
                "refresh_token": "mock-refresh-token",
                "auth_mode": "cloud_oauth",
                "token_binding": "mock-token-binding",
            },
        ), patch("core.youtube_oauth.save_token_payload") as saved:
            creds.refresh(None)
            self.assertEqual(creds.token, "mock-access-refreshed")
            saved.assert_called()
        self.assertIn("mock-refresh-token", _OAUTH_REFRESHES)

    def test_mode1_without_cloud_key_raises(self):
        save_user_settings(tubedesk_api_key="")
        with patch("core.youtube_oauth.cloud_key_configured", return_value=False):
            with self.assertRaises(CloudKeyMissing):
                start_cloud_oauth(open_browser=False)

    def test_playlist_and_upload_privacy_defaults(self):
        import inspect
        from core.youtube_uploader import YouTubeUploader as Uploader

        create_sig = inspect.signature(Uploader.create_playlist)
        self.assertEqual(create_sig.parameters["privacy_status"].default, "private")
        upload_sig = inspect.signature(Uploader.upload_video)
        self.assertEqual(upload_sig.parameters["privacy_status"].default, "private")
        self.assertEqual(upload_sig.parameters["contains_synthetic_media"].default, False)
        self.assertEqual(upload_sig.parameters["made_for_kids"].default, False)
        self.assertEqual(upload_sig.parameters["user_confirmed"].default, False)

    def test_contains_synthetic_media_retry_on_invalid_field(self):
        uploader = YouTubeUploader()
        uploader.service = MagicMock()
        calls = {"n": 0}

        class FakeHttpError(Exception):
            def __init__(self):
                self.resp = MagicMock(status=400)

            def __str__(self):
                return "HttpError 400 invalid containsSyntheticMedia"

        def insert(**kwargs):
            body = kwargs["body"]
            req = MagicMock()

            def next_chunk():
                calls["n"] += 1
                if body.get("status", {}).get("containsSyntheticMedia"):
                    raise FakeHttpError()
                return None, {"id": "vid123"}

            req.next_chunk.side_effect = next_chunk
            return req

        uploader.service.videos.return_value.insert.side_effect = insert
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "clip.mp4"
            video.write_bytes(b"fake-mp4")
            with patch.object(uploader, "authenticate", return_value=(True, "ok")), patch(
                "core.youtube_uploader.MediaFileUpload", return_value=MagicMock()
            ), patch("core.youtube_uploader._synthetic_field_rejected", return_value=True):
                result = uploader.upload_video(
                    video_path=str(video),
                    title="Demo",
                    description="Desc",
                    contains_synthetic_media=True,
                    user_confirmed=True,
                )
        self.assertTrue(result["success"])
        self.assertGreaterEqual(calls["n"], 2)
        self.assertTrue(_synthetic_field_rejected(FakeHttpError()))

    def test_chapter_validator_and_autofix(self):
        bad = "Intro\n00:05 - Start\n00:06 - Too close\n"
        report = validate_chapters(bad)
        self.assertFalse(report["ok"])
        fixed = autofix_chapters(bad)
        # Autofix rewrites stamps; caller still warns if fewer than 3 remain.
        self.assertIn("00:00", fixed)

    def test_publish_pack_disk_check_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "final.mp4"
            video.write_bytes(b"0123456789")
            dest = Path(tmp) / "packs"
            with patch("core.publish_pack._free_bytes", return_value=10):
                with self.assertRaises(OSError):
                    export_publish_pack(
                        {"video_path": str(video), "title": "Tiny"},
                        dest_root=dest,
                    )
            result = export_publish_pack(
                {
                    "video_path": str(video),
                    "title": "Tiny",
                    "description": "00:00 - A\n00:12 - B\n00:24 - C",
                    "privacy": "private",
                },
                dest_root=dest,
            )
            folder = Path(result["folder"])
            self.assertTrue((folder / "metadata_copy_paste.txt").is_file())
            self.assertTrue((folder / "final_video.mp4").is_file())

    def test_first_run_language_default_is_autodetect(self):
        from core.language_support import GLOBAL_LANGUAGES

        auto_at = GLOBAL_LANGUAGES.index("Auto-Detect")
        banglish_at = next(i for i, item in enumerate(GLOBAL_LANGUAGES) if "Banglish" in item)
        self.assertEqual(auto_at, 0)
        self.assertGreater(banglish_at, auto_at)
        settings = load_user_settings()
        if "whisper_language" not in (json.loads(Path(ROOT / "data" / "user_settings.json").read_text(encoding="utf-8")) if (ROOT / "data" / "user_settings.json").is_file() else {}):
            self.assertEqual(settings.get("whisper_language") or "Auto-Detect", "Auto-Detect")

    def test_shipped_defaults_have_no_personal_founder_leaks(self):
        public_repo_url = "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation"
        public_badge_url = "https://img.shields.io/github/v/release/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation"
        for path in SHIPPED_DEFAULT_FILES:
            text = path.read_text(encoding="utf-8")
            if path.name == "README.md":
                text = text.replace(public_repo_url, "").replace(public_badge_url, "")
            self.assertNotIn("CodeWithPritom", text, msg=str(path))
            self.assertNotIn("catalyst-smart-classroom", text, msg=str(path))
        config_src = (ROOT / "config.py").read_text(encoding="utf-8")
        self.assertNotIn("gsk_", config_src)
        self.assertIn('DEFAULT_YOUTUBE_PRIVACY = "private"', config_src)
        self.assertIn("Auto-Detect", (ROOT / "ui" / "views.py").read_text(encoding="utf-8"))
        views = (ROOT / "ui" / "views.py").read_text(encoding="utf-8")
        self.assertNotIn("(Recommended)", views)

    def test_persist_cloud_redeem_stores_dpapi_not_plaintext_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("core.channel_workspace.user_data_root", return_value=root):
                persist_cloud_redeem(
                    {
                        "channel": {"id": "UC_CLOUD", "title": "Cloud Chan", "custom_url": "@c"},
                        "access_token": "atk",
                        "refresh_token": "rtk",
                        "expires_in": 3600,
                        "scope": "youtube.upload",
                        "token_binding": "bind-abc",
                    }
                )
            dest = token_path("UC_CLOUD", root)
            self.assertTrue(dest.is_file())
            self.assertFalse((root / "youtube_token.json").exists())
            payload = load_token_payload("UC_CLOUD", root)
            self.assertEqual(payload["auth_mode"], "cloud_oauth")
            self.assertEqual(payload["token_binding"], "bind-abc")


if __name__ == "__main__":
    unittest.main()
