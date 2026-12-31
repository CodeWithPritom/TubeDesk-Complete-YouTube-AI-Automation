"""
Route transcription / SEO / thumbnails by execution mode without bloating the UI.

Local/BYOK remains the default path and reuses existing core engines unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from config import EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY, EXECUTION_MODE_LOCAL
from core.cloud_client import CloudAPIError, TubeDeskCloudClient
from core.image_generator import (
    generate_ai_thumbnail,
    generate_fast_api_thumbnail,
    generate_local_image_thumbnail,
)
from core.seo_generator import SEOGenerator
from core.transcriber import VideoTranscriber
from core.user_settings import get_execution_mode, load_user_settings

ProgressCb = Optional[Callable[[float, str], None]]
CancelCb = Optional[Callable[[], bool]]


def resolve_mode(explicit: Optional[str] = None) -> str:
    mode = (explicit or get_execution_mode() or EXECUTION_MODE_LOCAL).strip().lower()
    if mode == EXECUTION_MODE_CLOUD_LEGACY:
        mode = EXECUTION_MODE_CLOUD
    if mode not in (EXECUTION_MODE_LOCAL, EXECUTION_MODE_CLOUD):
        return EXECUTION_MODE_LOCAL
    return mode


def transcribe_for_mode(
    *,
    mode: Optional[str],
    video_path: str,
    whisper_model: str,
    whisper_device: str,
    whisper_compute_type: str,
    language: Optional[str],
    initial_prompt: Optional[str],
    tubedesk_api_key: str = "",
    cloud_url: Optional[str] = None,
    progress_callback: ProgressCb = None,
    check_cancel: CancelCb = None,
    stream_callback: Optional[Callable] = None,
    transcriber: Optional[VideoTranscriber] = None,
    job_title: Optional[str] = None,
) -> Tuple[Dict[str, Any], Optional[VideoTranscriber]]:
    """Returns (transcript_result, local_transcriber_or_None)."""
    from core.language_support import normalize_language_code

    norm_lang = normalize_language_code(language)
    resolved = resolve_mode(mode)
    if resolved == EXECUTION_MODE_CLOUD:
        client = TubeDeskCloudClient(api_key=tubedesk_api_key, base_url=cloud_url)
        result = client.transcribe(
            video_path,
            language=norm_lang,
            prompt=initial_prompt,
            job_title=job_title or Path(video_path).name,
            progress_callback=progress_callback,
        )
        return result, None

    local = transcriber
    if local is None:
        local = VideoTranscriber(
            model_size=whisper_model,
            device=whisper_device,
            compute_type=whisper_compute_type,
        )
        local.load_model(progress_callback=progress_callback)
    result = local.transcribe(
        video_path=video_path,
        language=norm_lang,
        initial_prompt=initial_prompt,
        progress_callback=progress_callback,
        check_cancel=check_cancel,
        stream_callback=stream_callback,
    )
    return result, local


def generate_seo_for_mode(
    *,
    mode: Optional[str],
    filename: str,
    timestamped_transcript: str,
    video_duration_seconds: float = 0,
    extra_instructions: Optional[str] = None,
    groq_keys: Optional[List[str]] = None,
    groq_model: str = "",
    byo_provider: Optional[str] = None,
    language: Optional[str] = None,
    tubedesk_api_key: str = "",
    cloud_url: Optional[str] = None,
    seo_gen: Optional[SEOGenerator] = None,
    audio_intelligence: Optional[Dict[str, Any]] = None,
    progress_callback: ProgressCb = None,
) -> Tuple[Dict[str, Any], Optional[SEOGenerator]]:
    resolved = resolve_mode(mode)
    if resolved == EXECUTION_MODE_CLOUD:
        memory = None
        try:
            from core.channel_memory import get_channel_memory_store
            memory = get_channel_memory_store().load()
        except Exception:
            memory = None
        client = TubeDeskCloudClient(api_key=tubedesk_api_key, base_url=cloud_url)
        result = client.generate_seo(
            filename=filename,
            transcript=timestamped_transcript,
            channel_memory=memory,
            language=language,
            extra_instructions=extra_instructions,
            video_duration_seconds=video_duration_seconds,
            job_title=filename,
            audio_intelligence=audio_intelligence,
            progress_callback=progress_callback,
        )
        # Append local footer if configured (same as local SEOGenerator behavior)
        try:
            from config import get_custom_description_footer
            from core.seo_generator import clean_youtube_text
            desc = clean_youtube_text(result.get("description", ""))
            footer = (get_custom_description_footer() or "").strip()
            if footer and footer not in desc:
                result["description"] = f"{desc}\n\n{footer}"
            else:
                result["description"] = desc
            result["title"] = clean_youtube_text(result.get("title", ""))
            result["summary"] = clean_youtube_text(result.get("summary", ""))
        except Exception:
            pass
        return result, None

    prov = byo_provider or "groq"
    gen = seo_gen or SEOGenerator(api_keys=groq_keys or [], default_model=groq_model, provider=prov)
    result = gen.generate_seo(
        filename=filename,
        timestamped_transcript=timestamped_transcript,
        video_duration_seconds=video_duration_seconds,
        extra_instructions=extra_instructions,
        language=language,
        audio_intelligence=audio_intelligence,
    )
    return result, gen


def generate_thumbnail_for_mode(
    *,
    mode: Optional[str],
    seo_title: str,
    thumbnail_prompt: str,
    output_path: str,
    engine_choice: str = "Gemini",
    headless: bool = False,
    character_image_path: Optional[str] = None,
    tubedesk_api_key: str = "",
    cloud_url: Optional[str] = None,
    thumbnail_mode: Optional[str] = None,
    thumbnail_api_provider: Optional[str] = None,
    thumbnail_local_backend: Optional[str] = None,
    progress_callback: ProgressCb = None,
) -> Tuple[bool, str]:
    # Clear stale Cloud receipt before every run so Browser/Local runs never report old charges.
    generate_thumbnail_for_mode.last_receipt = None
    resolved = resolve_mode(mode)
    settings = load_user_settings() if (thumbnail_mode is None or thumbnail_api_provider is None) else {}
    t_mode = str(thumbnail_mode or "").strip().lower()
    if not t_mode:
        t_mode = str(
            settings.get("thumbnail_mode")
            or ("api" if resolved == EXECUTION_MODE_CLOUD else "browser")
        ).strip().lower()

    if t_mode == "local":
        backend = str(thumbnail_local_backend or settings.get("thumbnail_local_backend") or "auto").lower()
        return generate_local_image_thumbnail(
            prompt=thumbnail_prompt or seo_title,
            output_path=output_path,
            backend=backend,
            seo_title=seo_title,
            character_image_path=character_image_path,
            progress_callback=progress_callback,
        )

    if t_mode == "browser":
        # Respect explicit Mode 1 Visible Browser Automation even when EXECUTION_MODE_CLOUD is active.
        from core.browser_session import get_session_status

        browser_prov = "chatgpt" if "chatgpt" in str(engine_choice or "").lower() else "gemini"
        prov_label = "ChatGPT" if browser_prov == "chatgpt" else "Google Gemini"
        sess = get_session_status(browser_prov)
        if not sess.get("signed_in"):
            return False, (
                f"{prov_label} browser session is not verified yet. "
                "Open Settings → AI & Connections to Sign in & Verify Session, "
                "or switch to Mode 2: Fast Image API (TubeDesk Cloud)."
            )
        return generate_ai_thumbnail(
            seo_title=seo_title,
            thumbnail_prompt=thumbnail_prompt,
            output_path=output_path,
            engine_choice=engine_choice,
            headless=headless,
            character_image_path=character_image_path,
            progress_callback=progress_callback,
            allow_fallback=False,
        )

    api_prov = str(thumbnail_api_provider or settings.get("thumbnail_api_provider") or "cloud").lower()
    if t_mode == "api" and api_prov in ("", "cloud"):
        if resolved != EXECUTION_MODE_CLOUD:
            return (
                False,
                "TubeDesk Cloud is PAUSED (0 credits used). Switch to Mode 1: TubeDesk Cloud "
                "in Settings → AI & Connections, or pick a local/BYO thumbnail engine.",
            )
        client = TubeDeskCloudClient(api_key=tubedesk_api_key, base_url=cloud_url)
        ok, path = client.generate_thumbnail(
            prompt=thumbnail_prompt or seo_title,
            output_path=output_path,
            character_image_path=character_image_path,
            job_title=seo_title or Path(output_path).stem,
            progress_callback=progress_callback,
        )
        generate_thumbnail_for_mode.last_receipt = {
            "credits_charged": client.last_credits_charged,
            "credits_remaining": client.last_credits_remaining,
        }
        return ok, path

    if t_mode == "api":
        return generate_fast_api_thumbnail(
            provider=api_prov,
            prompt=thumbnail_prompt or seo_title,
            output_path=output_path,
            seo_title=seo_title,
            character_image_path=character_image_path,
            progress_callback=progress_callback,
        )

    # Fallback default: Visible Browser Automation (free — Chrome/Edge + Gemini/ChatGPT)
    return generate_ai_thumbnail(
        seo_title=seo_title,
        thumbnail_prompt=thumbnail_prompt,
        output_path=output_path,
        engine_choice=engine_choice,
        headless=headless,
        character_image_path=character_image_path,
        progress_callback=progress_callback,
        allow_fallback=False,
    )


__all__ = [
    "CloudAPIError",
    "resolve_mode",
    "transcribe_for_mode",
    "generate_seo_for_mode",
    "generate_thumbnail_for_mode",
]
