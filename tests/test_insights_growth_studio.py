"""Comprehensive end-to-end tests for TubeDesk Growth Studio & Desktop live bugfixes."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TUBEDESK_SKIP_WIZARD", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QToolButton  # noqa: E402

from core.cloud_client import TubeDeskCloudClient  # noqa: E402
from core.telemetry import build_event_payload  # noqa: E402
from portal import server as portal_server  # noqa: E402
from portal.growth_engine import (  # noqa: E402
    audit_video_packaging,
    compute_channel_health_score,
    enrich_videos_with_intel,
    parse_duration_seconds,
)
from portal.youtube_analytics import YouTubeAnalytics, parse_competitor_identifier  # noqa: E402


def _make_fake_response(status_code: int, payload: dict):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {"content-type": "application/json"}
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    resp.reason_phrase = "OK"
    return resp


class InsightsGrowthStudioTests(unittest.TestCase):
    def setUp(self) -> None:
        portal_server._CLOUD_STATUS_CACHE.update({"key_fp": "", "ts": 0.0, "data": None})
        self.client = TestClient(portal_server.app)

    def tearDown(self) -> None:
        self.client.close()

    def test_status_banners_hidden_and_live_cloud_credits_displayed(self):
        real_client = TubeDeskCloudClient(api_key="td_live_TESTKEY1234567890", base_url="https://example.invalid")
        with (
            patch.object(real_client, "_request", return_value=_make_fake_response(200, {"credits_remaining": 85, "plan": "trial"})),
            patch("portal.server.load_user_settings", return_value={"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_TESTKEY1234567890", "ui_theme": "light"}),
            patch("portal.server.get_ai_status", return_value={"ready": True, "mode": "cloud", "provider": "tubedesk_cloud", "label": "TubeDesk Cloud", "tooltip": "Ready"}),
            patch("portal.server.get_active_byo_credentials", return_value={"provider": "groq", "api_key": "", "model": ""}),
            patch("portal.server.TubeDeskCloudClient", return_value=real_client),
            patch.object(portal_server.analytics_service, "get_channel_info", return_value={"connected": True, "id": "UC123", "title": "My Studio"}),
        ):
            res = self.client.get("/api/status?force_refresh=true")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["ai"]["ready"])
        self.assertEqual(body["ai"]["credits_remaining"], 85)
        self.assertEqual(body["ai"]["pill_text"], "AI: TubeDesk Cloud · 85 cr")
        self.assertTrue(body["channel_connected"])
        self.assertEqual(body["theme"], "light")
        self.assertNotIn("td_live_TESTKEY1234567890", res.text)

        # Verify CSS [hidden] rule & JS banner guards permanently prevent contradictory banners
        css = (ROOT / "portal" / "static" / "css" / "portal.css").read_text(encoding="utf-8")
        js = (ROOT / "portal" / "static" / "js" / "portal.js").read_text(encoding="utf-8")
        self.assertIn("[hidden] { display: none !important; }", css)
        self.assertIn("if (banner) banner.hidden = connected;", js)
        self.assertIn("if (btnConnect) btnConnect.hidden = connected;", js)
        self.assertIn("if (ai.ready && !activeUserAlert)", js)
        self.assertIn("payload.hot_topics", js)

    def test_real_cloud_client_signatures_across_all_ai_routes(self):
        """Exercise EVERY AI Portal route using a REAL TubeDeskCloudClient (only HTTP mocked)."""
        cloud_calls = []

        def fake_http(method, suffix, **kwargs):
            cloud_calls.append((method, suffix, kwargs.get("json") or {}))
            if suffix == "/skills/run":
                slug = (kwargs.get("json") or {}).get("skill_slug")
                if slug == "viral-seo-pack":
                    return _make_fake_response(200, {
                        "ok": True,
                        "skill_slug": slug,
                        "credits_charged": 2,
                        "credits_remaining": 83,
                        "result": {
                            "title": "7 Camera Mistakes Ruining Your Videos",
                            "summary": "Fix exposure and audio fast.",
                            "description": "Learn 7 fixes.\n00:00 Intro\n01:20 Lighting\n03:00 Audio\nSubscribe for more!",
                            "tags": "camera tips, filmmaking, beginner lighting, youtube audio",
                            "thumbnail_prompt": "Bold creator portrait with dramatic studio rim lighting, clean empty space, NO text",
                            "category_suggestion": "Education",
                        },
                    })
                if slug == "retention-hook-doctor":
                    return _make_fake_response(200, {
                        "ok": True,
                        "skill_slug": slug,
                        "credits_charged": 2,
                        "credits_remaining": 81,
                        "result": {
                            "diagnosis": "Hook starts too slowly.",
                            "rewritten_hook": "Stop ruining your footage with this one setting.",
                            "pattern_interrupts": ["Zoom punch-in at 0:08", "Before/after comparison at 0:22"],
                            "on_screen_text": ["STOP THIS", "FIX NOW"],
                        },
                    })
                if slug == "script-broll-architect":
                    return _make_fake_response(200, {
                        "ok": True,
                        "skill_slug": slug,
                        "credits_charged": 4,
                        "credits_remaining": 77,
                        "result": {
                            "outline": ["Cold open", "Problem", "3 Fixes", "Wrap"],
                            "script": "Here is the exact reason your videos look flat.",
                            "broll": [{"beat": "Hook", "shot": "Side-by-side clip", "purpose": "Visual proof"}],
                            "cta": "Watch the audio guide next!",
                        },
                    })
                if slug == "thumbnail-art-director":
                    return _make_fake_response(200, {
                        "ok": True,
                        "skill_slug": slug,
                        "credits_charged": 2,
                        "credits_remaining": 75,
                        "result": {
                            "concept": "Split contrast portrait",
                            "composition": "Rule of thirds",
                            "facial_emotion": "Surprised",
                            "overlay_text": "BIG FIX",
                            "color_contrast": "Blue vs Amber",
                            "thumbnail_prompt": "High contrast cinematic studio scene, clean negative space, no text",
                        },
                    })
            raise AssertionError(f"Unexpected call: {method} {suffix}")

        real_client = TubeDeskCloudClient(api_key="td_live_TESTKEY", base_url="https://example.invalid")
        with (
            patch.object(real_client, "_request", side_effect=fake_http),
            patch("portal.ai_strategist.load_user_settings", return_value={"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_TESTKEY"}),
            patch("portal.server.load_user_settings", return_value={"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_TESTKEY"}),
            patch("portal.ai_strategist.TubeDeskCloudClient", return_value=real_client),
            patch.object(portal_server.analytics_service, "get_channel_info", return_value={"connected": False}),
            patch.object(portal_server.analytics_service, "get_analytics_summary", return_value={"median_views": 1200, "avg_audit_score": 68, "outliers": []}),
        ):
            r_ideas = self.client.post("/api/ai/auto-ideas", json={})
            self.assertEqual(r_ideas.status_code, 200)
            self.assertGreaterEqual(len(r_ideas.json()["data"]["viral_ideas"]), 4)
            self.assertEqual(r_ideas.json()["credits_remaining"], 83)

            r_strat = self.client.post("/api/ai/strategy")
            self.assertEqual(r_strat.status_code, 200)
            self.assertEqual(len(r_strat.json()["data"]["high_impact_30_day_plan"]), 4)
            self.assertEqual(r_strat.json()["credits_remaining"], 81)

            r_script = self.client.post("/api/ai/script", json={"topic": "Studio Lighting", "language": "English", "target_minutes": 8})
            self.assertEqual(r_script.status_code, 200)
            self.assertIn("# Studio Lighting", r_script.json()["data"]["markdown"])
            self.assertEqual(r_script.json()["credits_remaining"], 77)

            r_prompts = self.client.post("/api/ai/prompts", json={"topic": "Studio Lighting"})
            self.assertEqual(r_prompts.status_code, 200)
            self.assertIn("negative space", r_prompts.json()["data"]["thumbnail_flux_prompt"].lower())
            self.assertEqual(r_prompts.json()["credits_remaining"], 75)

            r_tl = self.client.post("/api/ai/title-lab", json={"draft_title": "How to fix lighting"})
            self.assertEqual(r_tl.status_code, 200)
            self.assertEqual(len(r_tl.json()["data"]["variants"]), 5)
            self.assertTrue(r_tl.json()["data"]["opening_hook_10s"])

            r_fix = self.client.post("/api/ai/fix-video", json={"title": "vid1", "description": "short", "tags": []})
            self.assertEqual(r_fix.status_code, 200)
            self.assertGreaterEqual(len(r_fix.json()["data"]["tags"]), 3)

            r_ad = self.client.post("/api/ai/adapt-outlier", json={"title": "Why 90% Quit YouTube", "channel_title": "BigCreator", "outlier_multiplier": 6.4, "view_count": 200000})
            self.assertEqual(r_ad.status_code, 200)
            self.assertEqual(len(r_ad.json()["data"]["title_options"]), 3)

            r_trend = self.client.get("/api/ai/trending?niche=Filmmaking")
            self.assertEqual(r_trend.status_code, 200)
            self.assertGreaterEqual(len(r_trend.json()["data"]["hot_topics"]), 2)

        # Ensure every single Cloud request sent skill_slug (never legacy 'slug')
        self.assertEqual(len(cloud_calls), 8)
        for _, suffix, body in cloud_calls:
            self.assertEqual(suffix, "/skills/run")
            self.assertIn("skill_slug", body)
            self.assertNotIn("slug", body)

    def test_deterministic_growth_engine_and_100_pt_audit(self):
        now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(parse_duration_seconds("PT12M34S"), 754)
        self.assertEqual(parse_duration_seconds("08:30"), 510)
        self.assertEqual(parse_duration_seconds("0:45"), 45)

        good_video = {
            "id": "v_good",
            "title": "7 Fast Editing Tricks That Save 2 Hours Every Week",
            "description": (
                "Learn the exact editing workflow top creators use.\n"
                "0:00 Hook\n1:10 Timeline shortcuts\n3:40 Audio preset\n6:00 Export\n"
                "Subscribe for weekly creator guides and watch the playlist: https://youtube.com/playlist"
            ) + (" extra context " * 16),
            "tags": ["editing", "premiere", "resolve", "shorts", "workflow", "youtube", "tutorial", "speed", "creator"],
            "view_count": 4200,
            "like_count": 240,
            "comment_count": 30,
            "duration": "08:30",
            "published_at": "2026-12-26T12:00:00Z",
        }
        weak_video = {
            "id": "v_weak",
            "title": "IMG_0042",
            "description": "test",
            "tags": [],
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 1,
            "duration": "10:00",
            "published_at": "2026-12-10T12:00:00Z",
        }
        short_video = {
            "id": "v_short",
            "title": "How to Cut a Hook in 10 Seconds (Pro Trick)",
            "description": "Quick hook demo. Subscribe for more tips! " + ("details " * 40),
            "tags": ["shorts", "hooks", "editing", "youtube", "tips", "viral", "retention", "creator"],
            "view_count": 1000,
            "like_count": 60,
            "comment_count": 5,
            "duration": "0:45",
            "published_at": "2026-12-20T12:00:00Z",
        }

        intel = enrich_videos_with_intel([good_video, weak_video, short_video], now_utc=now)
        self.assertEqual(intel["median_views"], 1000.0)
        by_id = {v["id"]: v for v in intel["videos"]}
        self.assertEqual(by_id["v_good"]["outlier_multiplier"], 4.2)
        self.assertTrue(by_id["v_good"]["is_outlier"])
        self.assertGreaterEqual(by_id["v_good"]["audit"]["score"], 90)
        self.assertLess(by_id["v_weak"]["audit"]["score"], 40)
        # Shorts (<= 60s) receive automatic full chapters points
        ch_check = next(c for c in by_id["v_short"]["audit"]["checks"] if c["id"] == "chapters")
        self.assertEqual(ch_check["points"], 15)
        self.assertEqual(by_id["v_good"]["views_per_hour"], 87.5)

        health = compute_channel_health_score({"connected": True}, intel["videos"])
        self.assertGreaterEqual(health["score"], 40)
        self.assertLessEqual(health["score"], 100)

    def test_competitor_spy_parsing_caching_and_saved_ideas_isolation(self):
        self.assertEqual(parse_competitor_identifier("@mkbhd"), ("handle", "mkbhd"))
        self.assertEqual(parse_competitor_identifier("https://www.youtube.com/@veritasium/videos"), ("handle", "veritasium"))
        self.assertEqual(parse_competitor_identifier("https://youtube.com/channel/UCBJycsmduvYEL83R_U4JriQ"), ("channel_id", "UCBJycsmduvYEL83R_U4JriQ"))
        with self.assertRaises(ValueError):
            parse_competitor_identifier("https://evil.example/@test")

        analytics = YouTubeAnalytics()
        fake_ch = {"id": "UC_COMP", "title": "Comp Studio", "custom_url": "@comp", "subscriber_count": 50000, "view_count": 500000, "video_count": 50}
        fake_vids = [
            {"id": "1", "title": "Normal Vid", "view_count": 1000, "like_count": 50, "comment_count": 5, "duration": "08:00", "published_at": "2026-12-20T00:00:00Z"},
            {"id": "2", "title": "Breakout Outlier!", "view_count": 5500, "like_count": 300, "comment_count": 40, "duration": "10:00", "published_at": "2026-12-22T00:00:00Z"},
            {"id": "3", "title": "Steady Vid", "view_count": 1000, "like_count": 40, "comment_count": 4, "duration": "09:00", "published_at": "2026-12-24T00:00:00Z"},
        ]

        with (
            patch.object(portal_server.analytics_service, "_get_authenticated_service", return_value=(None, "offline")),
            patch.object(portal_server.analytics_service, "_scrape_public_channel_by_handle", return_value=(fake_ch, fake_vids)) as mock_scrape,
            patch("portal.server.track_event") as mock_tel,
        ):
            portal_server.analytics_service._competitor_cache.clear()
            r1 = self.client.post("/api/competitor/spy", json={"query": "@compstudio"})
            self.assertEqual(r1.status_code, 200)
            self.assertFalse(r1.json()["data"]["cached"])
            self.assertEqual(r1.json()["data"]["outlier_count"], 1)
            self.assertEqual(mock_scrape.call_count, 1)
            mock_tel.assert_called_once_with("funnel_step", step="competitor_spy_used")

            # Second call hits 15-min quota-safe cache
            r2 = self.client.post("/api/competitor/spy", json={"query": "@compstudio"})
            self.assertEqual(r2.status_code, 200)
            self.assertTrue(r2.json()["data"]["cached"])
            self.assertEqual(mock_scrape.call_count, 1)

        # Saved ideas CRUD & invalid URL rejection
        r_bad = self.client.post("/api/competitor/spy", json={"query": "https://evil.example/@hack"})
        self.assertEqual(r_bad.status_code, 400)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            from core import channel_workspace as cw

            cw.ensure_channel_workspaces(root)
            with patch("core.channel_workspace.user_data_root", return_value=root):
                r_save = self.client.post("/api/ideas/saved", json={"title": "Top 5 Editing Moves", "source": "title_lab"})
                self.assertEqual(r_save.status_code, 200)
                idea_id = r_save.json()["data"]["id"]
                r_list = self.client.get("/api/ideas/saved")
                self.assertEqual(r_list.json()["count"], 1)
                r_del = self.client.delete(f"/api/ideas/saved/{idea_id}")
                self.assertEqual(r_del.status_code, 200)
                self.assertEqual(r_del.json()["count"], 0)

    def test_desktop_discoverability_settings_sync_and_telemetry(self):
        self.assertIsNotNone(build_event_payload("funnel_step", step="insights_opened"))
        self.assertIsNotNone(build_event_payload("funnel_step", step="competitor_spy_used"))

        app = QApplication.instance() or QApplication(sys.argv)
        from ui.desktop_app import DesktopMainWindow

        win = DesktopMainWindow()
        win.show()
        app.processEvents()
        try:
            # Featured Growth Studio sidebar item with FREE badge
            ins_btn = win.nav_buttons["insights"]
            self.assertIsInstance(ins_btn, QToolButton)
            self.assertEqual(ins_btn.property("featured"), "true")
            self.assertTrue(hasattr(ins_btn, "_free_badge"))
            self.assertIn("VidIQ", ins_btn.toolTip())

            # Hero Spotlight card on Home / Queue empty state (no banned jargon)
            qs = win.queue_empty_state
            self.assertTrue(hasattr(qs, "growth_spotlight_card"))
            self.assertTrue(hasattr(qs, "btn_launch_growth_studio"))
            spotlight_blob = "\n".join(w.text() for w in qs.growth_spotlight_card.findChildren(QLabel))
            for banned in ("OAuth", "BYOK", "HF cache"):
                self.assertNotIn(banned, spotlight_blob)

            with patch("core.user_settings.save_user_settings") as mock_save:
                qs.btn_toggle_spotlight.click()
                self.assertTrue(qs.is_growth_spotlight_hidden())
                mock_save.assert_called_with(growth_spotlight_hidden=True)

            # Contextual entry point on SEO tab
            self.assertTrue(hasattr(win, "btn_seo_growth_studio"))

            # Bug 3 fix: verified Cloud status sync + unclipped Sign Out & Show buttons
            win.account_plan_card.apply_account_data(
                {"owner": {"email": "creator@example.com"}, "plan": "trial", "credits_remaining": 85, "credits_limit": 100},
                {"events": []},
            )
            self.assertEqual(win.lbl_vidstudio_status.text(), "Cloud status: Verified (85 cr remaining)")
            self.assertGreaterEqual(win.account_plan_card.btn_sign_out.minimumWidth(), 80)
            self.assertGreaterEqual(win.btn_toggle_vidstudio_key.minimumWidth(), 68)
        finally:
            win.close()
            app.processEvents()
            win.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
