"""Regression tests for Cloud thumbnail routing, no-text prompts, and DNA language -> Whisper ISO."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TestThumbnailAndLanguageFixes(unittest.TestCase):
    def test_resolve_transcription_language_is_dynamic_by_default(self) -> None:
        from core.language_support import resolve_transcription_language

        # Explicit UI selection locks Whisper to that ISO code
        self.assertEqual(
            resolve_transcription_language("Hindi (hi)", channel_dna_language="Bengali (bn)"),
            "hi",
        )
        self.assertEqual(
            resolve_transcription_language("Bengali (bn)", channel_dna_language="English (en)"),
            "bn",
        )
        # Auto-Detect MUST return None so Whisper detects each video's spoken language dynamically
        # (even when Channel DNA primary_language is Bengali!)
        self.assertIsNone(
            resolve_transcription_language("Auto-Detect", channel_dna_language="Bengali (bn)")
        )
        self.assertIsNone(
            resolve_transcription_language(
                "Auto-Detect (Dynamic per video)",
                channel_dna_language="Bangla + English (Banglish)",
            )
        )
        self.assertIsNone(
            resolve_transcription_language("Auto-Detect", channel_dna_language="English (en)")
        )
        with patch(
            "core.channel_dna.load_channel_dna",
            return_value={"dna": {"primary_language": "Bengali (bn)"}},
        ):
            self.assertIsNone(resolve_transcription_language("Auto-Detect"))

    def test_bengali_hindi_disambiguation_guard(self) -> None:
        from core.language_support import should_retry_bengali_disambiguation

        # Phonetic Bangla transcribed in Devanagari on a Bengali channel -> retry with bn!
        self.assertTrue(
            should_retry_bengali_disambiguation(
                "hi",
                "आजके आमि आपनादेर देखाबो किछु गुरुत्वपूर्ण टिप्स",
                "bn",
            )
        )
        # High Devanagari ratio with zero Hindi grammar markers on Bengali DNA -> retry
        self.assertTrue(
            should_retry_bengali_disambiguation(
                "hi",
                "एइ ट्युटोरियल मधे प्रोथमे सेटअप कोर्बो",
                "bn",
            )
        )
        # Genuine Hindi video (even on a Bengali channel!) MUST stay Hindi
        self.assertFalse(
            should_retry_bengali_disambiguation(
                "hi",
                "नमस्ते दोस्तों आज हम कैसे सीख सकते हैं कि यह काम क्या है",
                "bn",
            )
        )
        # Non-Hindi languages or non-Bengali Channel DNA never trigger retry
        self.assertFalse(
            should_retry_bengali_disambiguation("en", "Today we learn Python", "bn")
        )
        self.assertFalse(
            should_retry_bengali_disambiguation("es", "Hoy aprendemos video", "bn")
        )
        self.assertFalse(
            should_retry_bengali_disambiguation(
                "hi",
                "आजके आमि आपनादेर देखाबो",
                "en",
            )
        )

    def test_transcribe_for_mode_forwards_iso_language_to_local_and_cloud(self) -> None:
        from core.cloud_client import TubeDeskCloudClient
        from core.provider_router import transcribe_for_mode

        # Cloud path: "Bengali (bn)" -> "bn", "Auto-Detect" -> None
        with patch("core.provider_router.TubeDeskCloudClient") as mock_cloud_cls:
            mock_inst = MagicMock()
            mock_inst.transcribe.return_value = {"text": "হ্যালো", "segments": []}
            mock_cloud_cls.return_value = mock_inst

            transcribe_for_mode(
                mode="tubedesk_cloud",
                video_path="lesson.mp4",
                whisper_model="medium",
                whisper_device="cpu",
                whisper_compute_type="int8",
                language="Bengali (bn)",
                initial_prompt=None,
                tubedesk_api_key="td_live_test_123456",
            )
            self.assertEqual(mock_inst.transcribe.call_args.kwargs["language"], "bn")

            transcribe_for_mode(
                mode="tubedesk_cloud",
                video_path="lesson.mp4",
                whisper_model="medium",
                whisper_device="cpu",
                whisper_compute_type="int8",
                language="Auto-Detect",
                initial_prompt=None,
                tubedesk_api_key="td_live_test_123456",
            )
            self.assertIsNone(mock_inst.transcribe.call_args.kwargs["language"])

        # Local path: "Bengali (bn)" -> "bn", "Auto-Detect" -> None
        fake_local = MagicMock()
        fake_local.transcribe.return_value = {"text": "হ্যালো", "segments": []}
        transcribe_for_mode(
            mode="local_byok",
            video_path="lesson.mp4",
            whisper_model="medium",
            whisper_device="cpu",
            whisper_compute_type="int8",
            language="Bengali (bn)",
            initial_prompt=None,
            transcriber=fake_local,
        )
        self.assertEqual(fake_local.transcribe.call_args.kwargs["language"], "bn")

        transcribe_for_mode(
            mode="local_byok",
            video_path="lesson.mp4",
            whisper_model="medium",
            whisper_device="cpu",
            whisper_compute_type="int8",
            language="Auto-Detect",
            initial_prompt=None,
            transcriber=fake_local,
        )
        self.assertIsNone(fake_local.transcribe.call_args.kwargs["language"])

        # Cloud chunk form-data normalization: "Bengali (bn)" -> "bn", "Auto-Detect" -> ""
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "chunk.opus"
            audio.write_bytes(b"OggS" + b"\x00" * 100)
            captured = {}

            def _fake_req(method, path, **kwargs):
                captured["data"] = kwargs.get("data")
                import httpx

                return httpx.Response(200, json={"text": "হ্যালো", "segments": []})

            client = TubeDeskCloudClient(api_key="td_live_test_123456")
            with patch.object(client, "_request", side_effect=_fake_req):
                client._post_transcribe_chunk(
                    str(audio),
                    language="Bengali (bn)",
                    job_title="lesson",
                    chunk_index=0,
                    chunk_count=1,
                    offset_seconds=0.0,
                )
                self.assertEqual(captured["data"]["language"], "bn")

                client._post_transcribe_chunk(
                    str(audio),
                    language="Auto-Detect",
                    job_title="lesson",
                    chunk_index=0,
                    chunk_count=1,
                    offset_seconds=0.0,
                )
                self.assertEqual(captured["data"]["language"], "")

    def test_explicit_thumbnail_mode_respected_under_cloud_mode(self) -> None:
        from core.provider_router import generate_thumbnail_for_mode

        # Mode 1 (browser) MUST NOT be forcibly overridden to TubeDesk Cloud FLUX!
        with (
            patch("core.provider_router.TubeDeskCloudClient") as mock_cloud_cls,
            patch("core.provider_router.generate_ai_thumbnail", return_value=(True, "browser_thumb.jpg")) as mock_browser,
            patch("core.browser_session.get_session_status", return_value={"signed_in": True}),
        ):
            ok, path = generate_thumbnail_for_mode(
                mode="tubedesk_cloud",
                seo_title="Gauss Jordan",
                thumbnail_prompt="Bold math studio scene",
                output_path="browser_thumb.jpg",
                thumbnail_mode="browser",
                engine_choice="Gemini",
                tubedesk_api_key="td_live_test_123456",
            )
            self.assertTrue(ok)
            self.assertEqual(path, "browser_thumb.jpg")
            mock_browser.assert_called_once()
            self.assertFalse(mock_browser.call_args.kwargs.get("allow_fallback", True))
            mock_cloud_cls.assert_not_called()
            self.assertIsNone(generate_thumbnail_for_mode.last_receipt)

        # Unverified browser session returns actionable error instead of silently swapping to Cloud
        with (
            patch("core.provider_router.TubeDeskCloudClient") as mock_cloud_cls,
            patch("core.provider_router.generate_ai_thumbnail") as mock_browser,
            patch("core.browser_session.get_session_status", return_value={"signed_in": False}),
        ):
            ok, msg = generate_thumbnail_for_mode(
                mode="tubedesk_cloud",
                seo_title="Gauss Jordan",
                thumbnail_prompt="Bold math studio scene",
                output_path="browser_thumb.jpg",
                thumbnail_mode="browser",
                engine_choice="Gemini",
                tubedesk_api_key="td_live_test_123456",
            )
            self.assertFalse(ok)
            self.assertIn("not verified yet", msg.lower())
            mock_cloud_cls.assert_not_called()
            mock_browser.assert_not_called()

        # Mode 2 (api + cloud) explicitly routes to TubeDeskCloudClient
        with (
            patch("core.provider_router.TubeDeskCloudClient") as mock_cloud_cls,
            patch("core.provider_router.generate_ai_thumbnail") as mock_browser,
        ):
            mock_inst = MagicMock()
            mock_inst.generate_thumbnail.return_value = (True, "thumb.jpg")
            mock_inst.last_credits_charged = 5
            mock_inst.last_credits_remaining = 95
            mock_cloud_cls.return_value = mock_inst

            ok, path = generate_thumbnail_for_mode(
                mode="tubedesk_cloud",
                seo_title="Gauss Jordan",
                thumbnail_prompt="Bold math studio scene",
                output_path="thumb.jpg",
                thumbnail_mode="api",
                thumbnail_api_provider="cloud",
                tubedesk_api_key="td_live_test_123456",
            )
            self.assertTrue(ok)
            self.assertEqual(path, "thumb.jpg")
            mock_inst.generate_thumbnail.assert_called_once()
            mock_browser.assert_not_called()
            self.assertEqual(generate_thumbnail_for_mode.last_receipt["credits_charged"], 5)
            self.assertEqual(generate_thumbnail_for_mode.last_receipt["credits_remaining"], 95)

    def test_verify_session_auto_closes_login_browser(self) -> None:
        from core import browser_session

        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            fake_page = MagicMock()
            fake_page.url = "https://gemini.google.com/app"
            fake_acct = MagicMock()
            fake_acct.is_visible.return_value = True
            fake_page.query_selector.side_effect = (
                lambda sel: fake_acct if "Google Account" in sel else None
            )
            fake_ctx = MagicMock()
            fake_ctx.pages = [fake_page]
            fake_pw = MagicMock()
            fake_pw.chromium.launch_persistent_context.return_value = fake_ctx
            fake_sync_pw = MagicMock()
            fake_sync_pw.return_value.start.return_value = fake_pw

            with (
                patch("core.browser_session.user_data_root", return_value=fake_root),
                patch("core.browser_session.is_profile_in_use", side_effect=[True, False]),
                patch("core.browser_session.close_login_browser", return_value=True) as mock_close,
                patch("playwright.sync_api.sync_playwright", fake_sync_pw),
            ):
                ok, msg = browser_session.verify_session_live("gemini", wait_seconds=2)

            self.assertTrue(ok)
            self.assertIn("Signed In", msg)
            mock_close.assert_called_once()

    def test_diffusion_prompt_strips_conflicting_text_and_whiteboard_phrases(self) -> None:
        from core.cloud_client import sanitize_diffusion_prompt

        dirty = (
            "Bright, minimal design with bold text overlay and whiteboard equations, "
            "code snippet or laptop icon, caption text --ar 16:9 --v 6.0"
        )
        cleaned = sanitize_diffusion_prompt(dirty)
        low = cleaned.lower()
        self.assertNotIn("bold text overlay", low)
        self.assertNotIn("whiteboard equations", low)
        self.assertNotIn("caption text", low)
        self.assertNotIn("--ar", low)
        self.assertIn("no text", low)
        self.assertIn("no equations", low)

    def test_avatar_status_updates_dynamically_by_thumbnail_mode(self) -> None:
        from types import SimpleNamespace
        from ui.desktop_app import DesktopMainWindow

        with tempfile.TemporaryDirectory() as tmp:
            avatar = Path(tmp) / "channel_avatar.jpg"
            avatar.write_bytes(b"\xff\xd8\xff" + b"\x00" * 2048)

            fake_card = MagicMock()
            fake_win = SimpleNamespace(
                character_image_path=str(avatar),
                lbl_char_name=MagicMock(),
                lbl_char_preview=MagicMock(),
                thumbnail_engine_card=fake_card,
            )

            fake_card.current_mode.return_value = "browser"
            fake_card.current_api_provider.return_value = "cloud"
            DesktopMainWindow._update_character_ui(fake_win)
            self.assertIn(
                "Used automatically in Gemini / ChatGPT Browser Automation",
                fake_win.lbl_char_name.setText.call_args.args[0],
            )

            fake_card.current_mode.return_value = "api"
            fake_card.current_api_provider.return_value = "cloud"
            DesktopMainWindow._update_character_ui(fake_win)
            self.assertIn(
                "Cloud FLUX is text-to-image only",
                fake_win.lbl_char_name.setText.call_args.args[0],
            )

    def test_cloud_thumbnail_crops_square_flux_output_to_16_9_and_tracks_remaining(self) -> None:
        import httpx
        from PIL import Image
        from core.cloud_client import TubeDeskCloudClient

        buf = io.BytesIO()
        Image.new("RGB", (1024, 1024), (20, 80, 160)).save(buf, format="PNG")
        png_bytes = buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "flux_thumb.jpg"
            client = TubeDeskCloudClient(api_key="td_live_test_123456")
            with patch.object(
                client,
                "_request",
                return_value=httpx.Response(
                    200,
                    content=png_bytes,
                    headers={
                        "Content-Type": "image/png",
                        "X-Credits-Charged": "5",
                        "X-Credits-Remaining": "90",
                    },
                ),
            ):
                ok, saved = client.generate_thumbnail(
                    prompt="Dramatic studio scene, no text",
                    output_path=str(out_path),
                )
            self.assertTrue(ok)
            self.assertEqual(saved, str(out_path))
            self.assertEqual(client.last_credits_charged, 5)
            self.assertEqual(client.last_credits_remaining, 90)
            with Image.open(out_path) as img:
                self.assertEqual(img.size, (1280, 720))

    def test_seo_system_prompt_forbids_on_image_text_and_equations(self) -> None:
        import config

        prompt_lower = config.SEO_SYSTEM_PROMPT.lower()
        self.assertIn("no text", prompt_lower)
        self.assertIn("no letters", prompt_lower)
        self.assertIn("no small equations", prompt_lower)
        self.assertIn("no watermarks", prompt_lower)
        self.assertNotIn("short text overlay '[topic text]'", prompt_lower)

    def test_cloud_client_unicode_titles_and_bengali_never_raise_ascii_error(self) -> None:
        import json
        import httpx
        from PIL import Image
        from core.cloud_client import TubeDeskCloudClient

        img_buf = io.BytesIO()
        Image.new("RGB", (1280, 720), (15, 118, 110)).save(img_buf, format="PNG")
        png_bytes = img_buf.getvalue()

        captured: list[dict] = []

        def _transport_handler(request: httpx.Request) -> httpx.Response:
            raw_headers = list(request.headers.raw)
            for k_bytes, v_bytes in raw_headers:
                k_bytes.decode("ascii")
                v_bytes.decode("ascii")
            captured.append(
                {
                    "method": request.method,
                    "url": str(request.url),
                    "headers": dict(request.headers),
                    "content": bytes(request.content),
                    "content_type": request.headers.get("content-type", ""),
                }
            )
            if request.url.path.endswith("/thumbnail/generate"):
                return httpx.Response(
                    200,
                    content=png_bytes,
                    headers={
                        "Content-Type": "image/png",
                        "X-Credits-Charged": "5",
                        "X-Credits-Remaining": "62",
                    },
                )
            if request.url.path.endswith("/seo/generate"):
                return httpx.Response(200, json={"title": "ok", "description": "d", "credits_remaining": 67})
            if request.url.path.endswith("/skills/run"):
                return httpx.Response(200, json={"ok": True, "result": {"text": "হ্যালো"}, "credits_remaining": 66})
            return httpx.Response(200, json={"text": "হ্যালো", "segments": [], "credits_remaining": 65})

        real_client_cls = httpx.Client

        def _mock_client_factory(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(_transport_handler)
            return real_client_cls(*args, **kwargs)

        titles = [
            "Solve Linear Equations Fast: Gauss\u2011Jordan Explained",
            "গাউস\u2011জর্ডান পদ্ধতিতে সমীকরণ সমাধান",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            char_img = Path(tmp) / "আমার_চরিত্র_গাউস\u2011জর্ডান.png"
            char_img.write_bytes(png_bytes)
            audio = Path(tmp) / "লেকচার_গাউস\u2011জর্ডান.opus"
            audio.write_bytes(b"OggS" + b"\x00" * 100)

            client = TubeDeskCloudClient(api_key="td_live_test_123456")
            with patch("core.cloud_client.httpx.Client", side_effect=_mock_client_factory):
                for idx, title in enumerate(titles):
                    out_thumb = Path(tmp) / f"out_{idx}.jpg"
                    ok, saved = client.generate_thumbnail(
                        prompt=f"Studio thumbnail for {title}",
                        output_path=str(out_thumb),
                        character_image_path=str(char_img),
                        job_title=title,
                    )
                    self.assertTrue(ok)
                    self.assertTrue(Path(saved).exists())

                    client.generate_seo(
                        filename=f"{title}.mp4",
                        transcript=f"Transcript: {title}",
                        job_title=title,
                    )
                    client.run_skill(
                        "title_lab",
                        transcript=f"Transcript: {title}",
                        topic=title,
                        job_title=title,
                    )
                    client._post_transcribe_chunk(
                        str(audio),
                        language="Bengali (bn)",
                        job_title=title,
                        chunk_index=0,
                        chunk_count=1,
                        offset_seconds=0.0,
                    )

        self.assertEqual(len(captured), 8)
        # Verify ASCII headers on every single request
        for rec in captured:
            for k, v in rec["headers"].items():
                k.encode("ascii")
                v.encode("ascii")
            job_hdr = rec["headers"].get("x-tubedesk-job", "")
            self.assertTrue(job_hdr)
            self.assertNotIn("\u2011", job_hdr)

        # Latin title normalizes \u2011 -> '-'
        self.assertEqual(
            captured[0]["headers"]["x-tubedesk-job"],
            "Solve Linear Equations Fast: Gauss-Jordan Explained",
        )
        # Pure Bengali title falls back to ASCII job-<hash>
        self.assertRegex(captured[4]["headers"]["x-tubedesk-job"], r"^job-[0-9a-f]{12}$")

        # JSON payloads are valid UTF-8 preserving original Unicode titles
        seo_latin = json.loads(captured[1]["content"].decode("utf-8"))
        self.assertIn("charset=utf-8", captured[1]["content_type"].lower())
        self.assertEqual(seo_latin["job_title"], titles[0])

        seo_bn = json.loads(captured[5]["content"].decode("utf-8"))
        self.assertIn("charset=utf-8", captured[5]["content_type"].lower())
        self.assertEqual(seo_bn["job_title"], titles[1])

        skill_bn = json.loads(captured[6]["content"].decode("utf-8"))
        self.assertEqual(skill_bn["topic"], titles[1])

        # Non-ASCII Idempotency-Key is hashed cleanly into pure ASCII
        client = TubeDeskCloudClient(api_key="td_live_test_123456")
        prepared = client._prepare_request_kwargs(
            {
                "headers": {
                    "Idempotency-Key": "গাউস\u2011জর্ডান-test",
                    "X-TubeDesk-Job": "গাউস\u2011জর্ডান",
                }
            }
        )
        idem = prepared["headers"]["Idempotency-Key"]
        idem.encode("ascii")
        self.assertRegex(idem, r"^idem-[0-9a-f]{32}$")
        self.assertRegex(prepared["headers"]["X-TubeDesk-Job"], r"^job-[0-9a-f]{12}$")

    def test_cloud_credit_update_syncs_topbar_pill_status_bar_and_queue_estimate(self) -> None:
        from types import SimpleNamespace
        from ui.desktop_app import DesktopMainWindow

        fake = SimpleNamespace()
        fake._cloud_account_status = {
            "credits_remaining": 81,
            "plan": "starter",
            "key": {"label": "TubeDesk Desktop", "preview": "td_live_..."},
            "owner": {"email": "creator@example.com"},
        }
        fake.lbl_status_cloud = MagicMock()
        fake.btn_ai_status = MagicMock()
        fake.lbl_engine_billing_banner = MagicMock()
        fake.lbl_vidstudio_status = MagicMock()
        fake.lbl_queue_cost_estimate = MagicMock()
        fake.video_queue = [{"path": "demo.mp4", "duration": 60.0, "selected": True}]
        fake._ensure_queue_durations = MagicMock()
        fake._refresh_empty_state_checklist = MagicMock()
        fake._refresh_ai_status_ui = lambda: DesktopMainWindow._refresh_ai_status_ui(fake)
        fake._refresh_engine_billing_ui = lambda: DesktopMainWindow._refresh_engine_billing_ui(fake)
        fake._refresh_queue_cost_estimate = lambda: DesktopMainWindow._refresh_queue_cost_estimate(fake)

        with (
            patch("ui.desktop_app.get_execution_mode", return_value="tubedesk_cloud"),
            patch(
                "core.ai_gate.get_ai_status",
                side_effect=lambda cloud_status=None, cloud_offline=False: {
                    "ready": not cloud_offline,
                    "pill_text": "Cloud: Offline" if cloud_offline else f"AI: Ready ({(cloud_status or {}).get('credits_remaining')} cr)",
                    "tooltip": "Cloud ready",
                },
            ),
            patch("ui.desktop_app.update_cloud_status_label") as mock_status_lbl,
            patch("ui.desktop_app.update_ai_status_pill") as mock_pill,
        ):
            DesktopMainWindow._on_cloud_credits_updated(fake, 67)

        self.assertEqual(fake._cloud_account_status["credits_remaining"], 67)
        self.assertEqual(mock_status_lbl.call_args.kwargs["text"], "Cloud: TubeDesk Desktop · 67 cr")
        self.assertEqual(mock_pill.call_args.kwargs["text"], "AI: Ready (67 cr)")
        queue_text = fake.lbl_queue_cost_estimate.setText.call_args.args[0]
        self.assertIn("(you have 67 cr)", queue_text)
        self.assertIn("67 cr remaining", fake.lbl_vidstudio_status.setText.call_args.args[0])

    def test_transcribe_and_bundle_organizer_handle_non_breaking_hyphen_filename(self) -> None:
        import httpx
        from core.cloud_client import TubeDeskCloudClient
        from core.file_manager import organize_video_bundle, sanitize_filename

        unicode_name = "Solve Linear Equations Fast Gauss\u2011Jordan Elimination Explained.mp4"
        expected_clean_stem = "Solve Linear Equations Fast Gauss-Jordan Elimination Explained"

        self.assertEqual(sanitize_filename(Path(unicode_name).stem), expected_clean_stem)
        self.assertNotIn("\u2011", sanitize_filename(unicode_name))

        captured_headers: list[tuple[bytes, bytes]] = []

        def _handler(request: httpx.Request) -> httpx.Response:
            for kb, vb in request.headers.raw:
                kb.decode("ascii")
                vb.decode("ascii")
                captured_headers.append((kb, vb))
            return httpx.Response(
                200,
                json={
                    "text": "Gauss Jordan tutorial",
                    "segments": [{"start": 0.0, "end": 2.0, "text": "Gauss Jordan"}],
                    "duration": 2.0,
                    "language": "bn",
                    "credits_charged": 1,
                    "credits_remaining": 66,
                },
            )

        real_cls = httpx.Client

        def _mock_client(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(_handler)
            return real_cls(*args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            video_file = Path(tmp) / unicode_name
            video_file.write_bytes(b"\x00" * 512)
            audio_file = Path(tmp) / "chunk.opus"
            audio_file.write_bytes(b"OggS" + b"\x00" * 200)

            client = TubeDeskCloudClient(api_key="td_live_test_123456")
            with (
                patch("core.cloud_client.extract_audio_for_cloud", return_value=str(audio_file)),
                patch(
                    "core.cloud_client.split_audio_for_cloud",
                    return_value=[{"path": str(audio_file), "offset_seconds": 0.0, "duration_seconds": 2.0, "index": 0, "owned": False}],
                ),
                patch("core.cloud_client.httpx.Client", side_effect=_mock_client),
            ):
                tr_res = client.transcribe(str(video_file), language="Bengali (bn)", job_title=unicode_name)

            self.assertEqual(tr_res["language"], "bn")
            self.assertEqual(tr_res["credits_remaining"], 66)
            job_hdr = dict((k.decode("ascii").lower(), v.decode("ascii")) for k, v in captured_headers).get("x-tubedesk-job", "")
            self.assertEqual(job_hdr, expected_clean_stem + ".mp4")
            self.assertNotIn("\u2011", job_hdr)

            bundle = organize_video_bundle(
                video_path=str(video_file),
                seo_title="Solve Linear Equations Fast: Gauss\u2011Jordan Explained",
                seo_data={"title": "Solve Linear Equations Fast: Gauss\u2011Jordan Explained", "description": "d", "tags": "math"},
                transcript_data=tr_res,
                auto_rename=True,
                auto_export=True,
            )
            self.assertNotIn("\u2011", Path(bundle["bundle_folder"]).name)
            self.assertNotIn("\u2011", Path(bundle["video_path"]).name)
            self.assertTrue(Path(bundle["video_path"]).exists())

    def test_account_plan_card_silent_offline_and_auto_recovery(self) -> None:
        from types import SimpleNamespace
        from PyQt6.QtWidgets import QApplication
        from core.ai_gate import get_ai_status
        from ui.account_plan_card import AccountPlanCard

        app = QApplication.instance() or QApplication([])
        fake_win = SimpleNamespace()
        fake_win._cloud_account_status = {
            "owner": {"email": "creator@example.com"},
            "plan": "starter",
            "credits_remaining": 81,
            "credits_limit": 100,
        }
        fake_win._cloud_offline = False
        fake_win._open_cloud_usage_dialog = MagicMock()
        fake_win._toggle_vidstudio_key_visibility = MagicMock()
        fake_win._verify_vidstudio_key = MagicMock()
        fake_win._open_vidstudio_trial = MagicMock()
        fake_win._refresh_ai_status_ui = MagicMock()
        fake_win._refresh_engine_billing_ui = MagicMock()
        fake_win._refresh_queue_cost_estimate = MagicMock()

        saved = {"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_saved_key_123"}
        with patch("ui.account_plan_card.load_user_settings", return_value=saved):
            card = AccountPlanCard(fake_win)
            card._last_refresh_silent = True
            # Simulate offline network outage (no popup, key preserved, credits preserved)
            card._on_refresh_fail("Network error: getaddrinfo failed", is_offline=True)

            self.assertTrue(card._is_offline)
            self.assertTrue(fake_win._cloud_offline)
            self.assertEqual(fake_win._cloud_account_status["credits_remaining"], 81)
            self.assertEqual(saved["tubedesk_api_key"], "td_live_saved_key_123")
            self.assertIn("Offline — waiting for internet", card.lbl_sync_status.text())
            self.assertFalse(card.lbl_sync_status.isHidden())

            with patch("core.user_settings.load_user_settings", return_value=saved):
                st_off = get_ai_status(cloud_status=fake_win._cloud_account_status, cloud_offline=True)
                self.assertFalse(st_off["ready"])
                self.assertTrue(st_off["offline"])
                self.assertEqual(st_off["pill_text"], "Cloud: Offline")
                self.assertIn("81 cr", st_off["tooltip"])

            # Simulate internet returning and silent refresh succeeding
            fresh_status = {
                "owner": {"email": "creator@example.com"},
                "plan": "starter",
                "credits_remaining": 67,
                "credits_limit": 100,
            }
            card._on_refresh_ok(fresh_status, {"events": []})
            self.assertFalse(card._is_offline)
            self.assertFalse(fake_win._cloud_offline)
            self.assertEqual(fake_win._cloud_account_status["credits_remaining"], 67)
            self.assertTrue(card.lbl_sync_status.isHidden())

            with patch("core.user_settings.load_user_settings", return_value=saved):
                st_on = get_ai_status(cloud_status=fake_win._cloud_account_status, cloud_offline=False)
                self.assertTrue(st_on["ready"])
                self.assertEqual(st_on["pill_text"], "AI: Ready (67 cr)")

            card.shutdown_workers()
        _ = app

    def test_account_plan_card_refresh_throttle_and_in_flight_guard(self) -> None:
        from types import SimpleNamespace
        from PyQt6.QtWidgets import QApplication
        from ui.account_plan_card import AccountPlanCard

        app = QApplication.instance() or QApplication([])
        fake_win = SimpleNamespace(
            _cloud_account_status=None,
            _cloud_offline=False,
            _open_cloud_usage_dialog=MagicMock(),
            _toggle_vidstudio_key_visibility=MagicMock(),
            _verify_vidstudio_key=MagicMock(),
            _open_vidstudio_trial=MagicMock(),
        )
        saved = {"execution_mode": "tubedesk_cloud", "tubedesk_api_key": "td_live_saved_key_123"}

        started_workers: list[MagicMock] = []

        def _fake_worker_ctor(*args, **kwargs):
            w = MagicMock()
            w.isRunning.return_value = True
            started_workers.append(w)
            return w

        with (
            patch("ui.account_plan_card.load_user_settings", return_value=saved),
            patch("ui.account_plan_card._AccountRefreshWorker", side_effect=_fake_worker_ctor),
            patch("ui.account_plan_card.time.monotonic", side_effect=[100.0, 105.0, 106.0, 132.0]),
        ):
            card = AccountPlanCard(fake_win)
            # First focus refresh starts
            self.assertTrue(card.maybe_refresh_on_focus())
            self.assertEqual(len(started_workers), 1)
            # Concurrent call while worker still running is blocked by in-flight guard
            self.assertFalse(card.refresh_account_async(silent=False, force=True))
            self.assertEqual(len(started_workers), 1)
            # Mark worker finished; rapid focus refresh within 25s is throttled
            started_workers[0].isRunning.return_value = False
            self.assertFalse(card.maybe_refresh_on_focus())
            self.assertEqual(len(started_workers), 1)
            # Manual force=True bypasses throttle when idle
            self.assertTrue(card.refresh_account_async(silent=False, force=True))
            self.assertEqual(len(started_workers), 2)
            # After 25s elapsed and idle, focus refresh fires again
            started_workers[1].isRunning.return_value = False
            self.assertTrue(card.maybe_refresh_on_focus())
            self.assertEqual(len(started_workers), 3)

            started_workers[2].isRunning.return_value = False
            card.shutdown_workers()
        _ = app


if __name__ == "__main__":
    unittest.main()
