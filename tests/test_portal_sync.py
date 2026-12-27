"""Tests for Insights Portal live sync with TubeDesk Desktop settings, security & assets."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from core.browser_session import PROFILE_LOCKED_MESSAGE  # noqa: E402
from core.cloud_client import CloudAPIError  # noqa: E402
from portal import server as portal_server  # noqa: E402


class PortalSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(portal_server.app)

    def tearDown(self) -> None:
        self.client.close()

    def test_brand_icons_and_spec_bundling(self):
        r_png = self.client.get("/brand/icon.png")
        self.assertEqual(r_png.status_code, 200)
        self.assertIn("image/png", r_png.headers.get("content-type", ""))

        r_ico = self.client.get("/favicon.ico")
        self.assertEqual(r_ico.status_code, 200)

        spec_src = (ROOT / "build" / "tubedesk.spec").read_text(encoding="utf-8")
        self.assertIn('assets', spec_src)
        self.assertIn('portal/templates', spec_src)
        self.assertIn('portal/static', spec_src)
        self.assertIn('_discover_package_modules("portal")', spec_src)

    def test_csrf_guard_and_no_store_headers(self):
        # no-store on /api/* and /
        r_status = self.client.get("/api/health")
        self.assertEqual(r_status.status_code, 200)
        cc = r_status.headers.get("cache-control", "").lower()
        self.assertIn("no-store", cc)
        self.assertIn("private", cc)

        r_home = self.client.get("/")
        self.assertEqual(r_home.status_code, 200)
        self.assertIn("no-store", r_home.headers.get("cache-control", "").lower())
        self.assertIn("/brand/icon.png", r_home.text)
        self.assertNotIn("no demo channel identity", r_home.text.lower())
        self.assertIn("Channel DNA", r_home.text)

        # Reject cross-site Sec-Fetch-Site
        r_sfs = self.client.post(
            "/api/workspaces/switch",
            json={"channel_id": "local_workspace"},
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(r_sfs.status_code, 403)

        # Reject foreign Origin
        r_org = self.client.post(
            "/api/workspaces/switch",
            json={"channel_id": "local_workspace"},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(r_org.status_code, 403)

        # Reject Origin: null
        r_null = self.client.post(
            "/api/workspaces/switch",
            json={"channel_id": "local_workspace"},
            headers={"Origin": "null"},
        )
        self.assertEqual(r_null.status_code, 403)

        # Reject foreign Referer
        r_ref = self.client.post(
            "/api/workspaces/switch",
            json={"channel_id": "local_workspace"},
            headers={"Referer": "https://evil.example/attack"},
        )
        self.assertEqual(r_ref.status_code, 403)

        # Allow loopback Origin (isolated temp root)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            from core import channel_workspace as cw

            cw.ensure_channel_workspaces(root)
            with patch("core.channel_workspace.user_data_root", return_value=root):
                r_ok = self.client.post(
                    "/api/dna",
                    json={"channel_name": "Allowed Local"},
                    headers={"Origin": "http://127.0.0.1:8000"},
                )
        self.assertEqual(r_ok.status_code, 200)

    def test_status_zero_secret_leakage(self):
        fake_gsk = "gsk_TESTSECRET1234567890ABCDEFGHIJ"
        fake_aiza = "AIzaTESTSECRET1234567890ABCDEFGHIJ"
        fake_sk = "sk-TESTSECRET1234567890ABCDEFGHIJ"
        fake_td = "td_live_TESTSECRET1234567890ABCDEF"
        fake_fal = "fal_TESTSECRET1234567890ABCDEF"

        fake_settings = {
            "execution_mode": "local_byok",
            "ai_provider": "groq",
            "tubedesk_api_key": fake_td,
            "thumbnail_mode": "browser",
            "thumbnail_browser_provider": "gemini",
        }
        fake_creds = {"provider": "groq", "api_key": fake_gsk, "fallback_key": fake_sk, "model": "openai/gpt-oss-20b"}
        with (
            patch("portal.server.load_user_settings", return_value=fake_settings),
            patch("portal.server.get_active_byo_credentials", return_value=fake_creds),
            patch("portal.server.get_ai_status", return_value={"ready": True, "mode": "byo", "provider": "groq", "label": "Groq", "tooltip": f"bad {fake_aiza} {fake_fal}"}),
            patch("portal.server.get_session_status", return_value={"signed_in": False, "label": "Sign-in Required"}),
        ):
            res = self.client.get("/api/status")
        self.assertEqual(res.status_code, 200)
        raw = res.text
        for secret in (fake_gsk, fake_aiza, fake_sk, fake_td, fake_fal):
            self.assertNotIn(secret, raw)
        payload = res.json()
        self.assertEqual(payload["ai"]["pill_text"], "AI: Groq")
        self.assertGreaterEqual(len(payload["languages"]), 15)
        self.assertEqual(payload["thumbnail"]["sessions"]["gemini"]["label"], "Sign-in Required")

    def test_live_ai_provider_switching_and_error_codes(self):
        # 1. Unconfigured -> 503 ai_not_configured
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "local_byok"}),
            patch("portal.ai_strategist.get_active_byo_credentials", return_value={"provider": "groq", "api_key": "", "fallback_key": "", "model": ""}),
            patch("portal.ai_strategist.get_ai_status", return_value={"ready": False, "mode": "none"}),
            patch("portal.server.get_ai_status", return_value={"ready": False, "mode": "none"}),
            patch("portal.server.get_active_byo_credentials", return_value={"provider": "groq", "api_key": "", "model": ""}),
        ):
            r = self.client.post("/api/ai/prompts", json={"topic": "Camera Setup"})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["code"], "ai_not_configured")

        # 2. Ollama stopped -> 503 ollama_stopped
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "local_byok", "ai_provider": "ollama"}),
            patch("portal.ai_strategist.get_active_byo_credentials", return_value={"provider": "ollama", "api_key": "", "model": "qwen2.5:7b"}),
            patch("core.ollama_client.is_running", return_value=(False, "")),
            patch("portal.ai_strategist.get_ai_status", return_value={"ready": False, "mode": "ollama"}),
            patch("portal.server.get_ai_status", return_value={"ready": False, "mode": "ollama"}),
            patch("portal.server.get_active_byo_credentials", return_value={"provider": "ollama", "api_key": "", "model": "qwen2.5:7b"}),
        ):
            r = self.client.post("/api/ai/prompts", json={"topic": "Camera Setup"})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["code"], "ollama_stopped")

        # 3. Ollama running -> chat_json_ollama
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "local_byok", "ai_provider": "ollama"}),
            patch("portal.ai_strategist.get_active_byo_credentials", return_value={"provider": "ollama", "api_key": "", "model": "qwen2.5:7b"}),
            patch("core.ollama_client.is_running", return_value=(True, "0.6")),
            patch("core.ollama_client.chat_json_ollama", return_value={"thumbnail_flux_prompt": "ollama flux", "thumbnail_text_overlay": "GO!"}) as mock_ollama,
        ):
            r = self.client.post("/api/ai/prompts", json={"topic": "Camera Setup"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["thumbnail_flux_prompt"], "ollama flux")
        mock_ollama.assert_called_once()

        # 4. BYO Gemini -> chat_json_byo
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "local_byok", "ai_provider": "gemini"}),
            patch("portal.ai_strategist.get_active_byo_credentials", return_value={"provider": "gemini", "api_key": "AIza_mock_key_1234567890", "model": "gemini-2.0-flash"}),
            patch("portal.ai_strategist.chat_json_byo", return_value={"thumbnail_flux_prompt": "gemini flux", "thumbnail_text_overlay": "NEW"}) as mock_byo,
        ):
            r = self.client.post("/api/ai/prompts", json={"topic": "Lighting Guide"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["thumbnail_flux_prompt"], "gemini flux")
        self.assertEqual(mock_byo.call_args.args[0], "gemini")

        # 5. TubeDesk Cloud success -> run_skill
        mock_client = MagicMock()
        mock_client.run_skill.return_value = {
            "result": {
                "thumbnail_prompt": "cloud art prompt",
                "overlay_text": "WOW",
                "concept": "bold portrait",
                "color_contrast": "blue/amber",
                "composition": "rule of thirds",
                "facial_emotion": "curious",
            }
        }
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_abc"}),
            patch("portal.ai_strategist.TubeDeskCloudClient", return_value=mock_client),
        ):
            r = self.client.post("/api/ai/prompts", json={"topic": "Audio Tips"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["thumbnail_flux_prompt"], "cloud art prompt")
        mock_client.run_skill.assert_called_once()

        # 6. Cloud 402 -> insufficient_credits
        mock_client_402 = MagicMock()
        mock_client_402.run_skill.side_effect = CloudAPIError("out of credits", status_code=402)
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_abc"}),
            patch("portal.ai_strategist.TubeDeskCloudClient", return_value=mock_client_402),
        ):
            r = self.client.post("/api/ai/prompts", json={"topic": "Audio Tips"})
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.json()["code"], "insufficient_credits")

        # 7. Cloud 401 -> cloud_auth_error
        mock_client_401 = MagicMock()
        mock_client_401.run_skill.side_effect = CloudAPIError("invalid key", status_code=401)
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_abc"}),
            patch("portal.ai_strategist.TubeDeskCloudClient", return_value=mock_client_401),
        ):
            r = self.client.post("/api/ai/prompts", json={"topic": "Audio Tips"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["code"], "cloud_auth_error")

    def test_thumbnail_generate_and_safe_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            thumbs_dir = Path(tmp) / "temp" / "portal_thumbs"
            thumbs_dir.mkdir(parents=True, exist_ok=True)

            def fake_gen(**kwargs):
                out = Path(kwargs["output_path"])
                out.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 100)
                return True, str(out)

            with (
                patch("portal.server.user_data_root", return_value=Path(tmp)),
                patch("portal.server.generate_thumbnail_for_mode", side_effect=fake_gen),
            ):
                r = self.client.post("/api/thumbnails/generate", json={"title": "Test", "prompt": "Bright studio"})
                self.assertEqual(r.status_code, 200)
                url = r.json()["preview_url"]
                rp = self.client.get(url)
                self.assertEqual(rp.status_code, 200)
                self.assertIn("no-store", rp.headers.get("cache-control", "").lower())

                # Path traversal blocked
                r_bad = self.client.get("/api/thumbnails/preview/..secret.jpg")
                self.assertEqual(r_bad.status_code, 400)

            # Locked browser profile -> 409
            with (
                patch("portal.server.user_data_root", return_value=Path(tmp)),
                patch("portal.server.generate_thumbnail_for_mode", return_value=(False, PROFILE_LOCKED_MESSAGE)),
            ):
                r_lock = self.client.post("/api/thumbnails/generate", json={"title": "Test", "prompt": "Bright studio"})
                self.assertEqual(r_lock.status_code, 409)
                self.assertEqual(r_lock.json()["code"], "browser_profile_locked")

            # Sign-in required -> 401
            with (
                patch("portal.server.user_data_root", return_value=Path(tmp)),
                patch("portal.server.generate_thumbnail_for_mode", return_value=(False, "Gemini sign-in required. Please sign in first.")),
            ):
                r_auth = self.client.post("/api/thumbnails/generate", json={"title": "Test", "prompt": "Bright studio"})
                self.assertEqual(r_auth.status_code, 401)
                self.assertEqual(r_auth.json()["code"], "browser_signin_required")

    def test_two_way_dna_and_offline_sync_preserves_dna(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            from core import channel_workspace as cw

            cw.ensure_channel_workspaces(root)
            with (
                patch("core.channel_workspace.user_data_root", return_value=root),
                patch("portal.server.refresh_channel_memory") as mock_refresh,
                patch.object(portal_server.analytics_service, "get_channel_info", return_value={"connected": False}),
            ):
                # Save DNA via Portal
                save_res = self.client.post(
                    "/api/dna",
                    json={
                        "channel_name": "Global Lens",
                        "niche": "Photography Tutorials",
                        "primary_language": "Japanese (ja)",
                        "voice_tone": "Educational",
                        "keyword_pillars": "camera tips, lighting, framing",
                        "description_footer": "Subscribe for weekly tips",
                    },
                )
                self.assertEqual(save_res.status_code, 200)
                self.assertEqual(save_res.json()["data"]["dna"]["channel_name"], "Global Lens")
                self.assertEqual(save_res.json()["data"]["dna"]["primary_language"], "Japanese (ja)")

                # Read DNA back
                get_res = self.client.get("/api/dna")
                self.assertEqual(get_res.status_code, 200)
                self.assertEqual(get_res.json()["data"]["dna"]["niche"], "Photography Tutorials")

                # Offline _sync_channel_memory MUST NOT call refresh_channel_memory()
                portal_server._sync_channel_memory(force=False)
                mock_refresh.assert_not_called()

                # Switching to unknown workspace returns 404
                r_404 = self.client.post("/api/workspaces/switch", json={"channel_id": "nonexistent_ws"})
                self.assertEqual(r_404.status_code, 404)

    def test_trend_radar_hot_topics_contract(self):
        with (
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "local_byok", "ai_provider": "ollama"}),
            patch("portal.ai_strategist.get_active_byo_credentials", return_value={"provider": "ollama", "api_key": "", "model": "qwen2.5:7b"}),
            patch("core.ollama_client.is_running", return_value=(True, "0.6")),
            patch(
                "core.ollama_client.chat_json_ollama",
                return_value={
                    "trending_niche": "Cooking",
                    "hot_topics": [
                        {"topic": "10-Min Weeknight Pasta", "trend_velocity": "Rising", "search_intent": "Fast dinner", "recommended_angle": "One-pan method"}
                    ],
                },
            ),
        ):
            r = self.client.get("/api/ai/trending?niche=Cooking")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["hot_topics"][0]["topic"], "10-Min Weeknight Pasta")

        js_src = (ROOT / "portal" / "static" / "js" / "portal.js").read_text(encoding="utf-8")
        self.assertIn("payload.hot_topics", js_src)


if __name__ == "__main__":
    unittest.main()
