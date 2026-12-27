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
    def test_resolve_transcription_language_uses_channel_dna_fallback(self) -> None:
        from core.language_support import resolve_transcription_language

        # Explicit UI selection wins over Channel DNA
        self.assertEqual(
            resolve_transcription_language("Hindi (hi)", channel_dna_language="Bengali (bn)"),
            "hi",
        )
        # Auto-Detect falls back cleanly to Channel DNA primary_language
        self.assertEqual(
            resolve_transcription_language("Auto-Detect", channel_dna_language="Bengali (bn)"),
            "bn",
        )
        self.assertEqual(
            resolve_transcription_language("Auto-Detect", channel_dna_language="Bangla + English (Banglish)"),
            "bn",
        )
        self.assertEqual(
            resolve_transcription_language("Auto-Detect", channel_dna_language="English (en)"),
            "en",
        )
        self.assertIsNone(
            resolve_transcription_language("Auto-Detect", channel_dna_language="Auto-Detect")
        )
        # Reads active Channel DNA store when channel_dna_language is omitted
        with patch(
            "core.channel_dna.load_channel_dna",
            return_value={"dna": {"primary_language": "Bengali (bn)"}},
        ):
            self.assertEqual(resolve_transcription_language("Auto-Detect"), "bn")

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

    def test_cloud_mode_always_routes_thumbnail_to_cloud_even_when_mode_is_browser(self) -> None:
        from core.provider_router import generate_thumbnail_for_mode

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
                thumbnail_mode="browser",
                tubedesk_api_key="td_live_test_123456",
            )
            self.assertTrue(ok)
            self.assertEqual(path, "thumb.jpg")
            mock_inst.generate_thumbnail.assert_called_once()
            mock_browser.assert_not_called()
            self.assertEqual(generate_thumbnail_for_mode.last_receipt["credits_charged"], 5)
            self.assertEqual(generate_thumbnail_for_mode.last_receipt["credits_remaining"], 95)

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


if __name__ == "__main__":
    unittest.main()
