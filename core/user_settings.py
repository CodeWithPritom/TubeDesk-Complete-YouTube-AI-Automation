"""
Gitignored local user settings for hybrid execution mode.

Persists execution mode + TubeDesk API key to data/user_settings.json
and mirrors into process env (never logged, never committed).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

from config import (
    DEFAULT_EXECUTION_MODE,
    DEFAULT_WHISPER_COMPUTE_TYPE,
    DEFAULT_WHISPER_DEVICE,
    DEFAULT_WHISPER_MODEL,
    EXECUTION_MODE_CLOUD,
    EXECUTION_MODE_CLOUD_LEGACY,
    EXECUTION_MODE_LOCAL,
    USER_SETTINGS_FILE,
    TUBEDESK_API_KEY,
    TUBEDESK_CLOUD_URL,
)


def _defaults() -> Dict[str, Any]:
    return {
        "execution_mode": DEFAULT_EXECUTION_MODE or EXECUTION_MODE_LOCAL,
        "tubedesk_api_key": TUBEDESK_API_KEY or "",
        "tubedesk_cloud_url": TUBEDESK_CLOUD_URL or "https://tubedesk-cloud.vercel.app",
        "onboarding_completed": False,
        "whisper_model": DEFAULT_WHISPER_MODEL or "medium",
        "models_dir": "",
        "whisper_device": DEFAULT_WHISPER_DEVICE or "cuda",
        "whisper_compute_type": DEFAULT_WHISPER_COMPUTE_TYPE or "float16",
        "whisper_language": "Auto-Detect",
        "video_language_mode": "auto_dynamic",
        "pin_seo_language_to_dna": False,
        "deep_audio_analysis": True,
        "speech_audio_cleanup": True,
        "workflow_mode": "review_first",
        "auto_upload_captions": False,
        "ai_provider": "groq",
        "ai_model": "",
        "thumbnail_mode": "browser",
        "thumbnail_browser_provider": "gemini",
        "thumbnail_headless": False,
        "thumbnail_api_provider": "cloud",
        "thumbnail_local_backend": "auto",
        "quick_start_hidden": False,
        "growth_spotlight_hidden": False,
        "ui_theme": "dark",
        "skipped_update_version": "",
        "telemetry_enabled": True,
        "install_id": "",
    }


def load_user_settings() -> Dict[str, Any]:
    data = _defaults()
    path = Path(USER_SETTINGS_FILE)
    raw: Dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
                data.update(raw)
        except Exception:
            pass

    mode = str(data.get("execution_mode") or EXECUTION_MODE_LOCAL).strip().lower()
    if mode == EXECUTION_MODE_CLOUD_LEGACY:
        mode = EXECUTION_MODE_CLOUD
    if mode not in (EXECUTION_MODE_LOCAL, EXECUTION_MODE_CLOUD):
        mode = EXECUTION_MODE_LOCAL
    data["execution_mode"] = mode
    data["tubedesk_api_key"] = str(
        data.get("tubedesk_api_key") or data.get("vidstudio_api_key") or ""
    ).strip()
    data["tubedesk_cloud_url"] = str(
        data.get("tubedesk_cloud_url")
        or data.get("vidstudio_cloud_url")
        or "https://tubedesk-cloud.vercel.app"
    ).rstrip("/")
    raw_onboard = data.get("onboarding_completed")
    data["onboarding_completed"] = raw_onboard is True or str(raw_onboard).strip().lower() in (
        "1",
        "true",
        "yes",
    )
    data["whisper_model"] = str(data.get("whisper_model") or DEFAULT_WHISPER_MODEL)
    data["models_dir"] = str(data.get("models_dir") or "").strip()
    data["whisper_device"] = str(data.get("whisper_device") or DEFAULT_WHISPER_DEVICE)
    data["whisper_compute_type"] = str(
        data.get("whisper_compute_type") or DEFAULT_WHISPER_COMPUTE_TYPE
    )
    data["whisper_language"] = str(data.get("whisper_language") or "Auto-Detect")
    v_lang_mode = str(data.get("video_language_mode") or "auto_dynamic").strip().lower()
    data["video_language_mode"] = v_lang_mode if v_lang_mode in ("auto_dynamic", "override") else "auto_dynamic"
    raw_pin = data.get("pin_seo_language_to_dna")
    data["pin_seo_language_to_dna"] = raw_pin is True or str(raw_pin).strip().lower() in (
        "1",
        "true",
        "yes",
    )
    raw_daa = data.get("deep_audio_analysis")
    data["deep_audio_analysis"] = (
        True
        if raw_daa is None
        else (raw_daa is True or str(raw_daa).strip().lower() in ("1", "true", "yes"))
    )
    raw_sac = data.get("speech_audio_cleanup")
    data["speech_audio_cleanup"] = (
        True
        if raw_sac is None
        else (raw_sac is True or str(raw_sac).strip().lower() in ("1", "true", "yes"))
    )
    raw_wf = str(data.get("workflow_mode") or "review_first").strip().lower()
    # Safety lock: Queue workflow is strictly local review_first (uploads only from Publish tab).
    data["workflow_mode"] = "review_first" if raw_wf != "review_first" else "review_first"
    raw_caps = data.get("auto_upload_captions")
    data["auto_upload_captions"] = raw_caps is True or str(raw_caps).strip().lower() in (
        "1",
        "true",
        "yes",
    )
    data["ai_provider"] = str(data.get("ai_provider") or "groq").strip().lower() or "groq"
    data["ai_model"] = str(data.get("ai_model") or "").strip()
    tmode = str(data.get("thumbnail_mode") or "browser").strip().lower()
    data["thumbnail_mode"] = tmode if tmode in ("browser", "api", "local") else "browser"
    tprov = str(data.get("thumbnail_browser_provider") or "gemini").strip().lower()
    data["thumbnail_browser_provider"] = tprov if tprov in ("gemini", "chatgpt") else "gemini"
    raw_hl = data.get("thumbnail_headless")
    data["thumbnail_headless"] = raw_hl is True or str(raw_hl).strip().lower() in ("1", "true", "yes")
    tapi = str(data.get("thumbnail_api_provider") or "cloud").strip().lower()
    data["thumbnail_api_provider"] = tapi if tapi in ("cloud", "fal", "gemini", "openai") else "cloud"
    tloc = str(data.get("thumbnail_local_backend") or "auto").strip().lower()
    data["thumbnail_local_backend"] = tloc if tloc in ("auto", "comfyui", "sd_forge") else "auto"
    raw_qs = data.get("quick_start_hidden")
    data["quick_start_hidden"] = raw_qs is True or str(raw_qs).strip().lower() in (
        "1",
        "true",
        "yes",
    )
    raw_gs = data.get("growth_spotlight_hidden")
    data["growth_spotlight_hidden"] = raw_gs is True or str(raw_gs).strip().lower() in (
        "1",
        "true",
        "yes",
    )
    raw_theme = str(data.get("ui_theme") or "dark").strip().lower()
    data["ui_theme"] = raw_theme if raw_theme in ("dark", "light") else "dark"
    data["skipped_update_version"] = str(data.get("skipped_update_version") or "").strip()
    raw_tel = data.get("telemetry_enabled")
    if raw_tel is None:
        data["telemetry_enabled"] = True
    else:
        data["telemetry_enabled"] = raw_tel is True or str(raw_tel).strip().lower() in (
            "1",
            "true",
            "yes",
        )
    data["install_id"] = str(data.get("install_id") or "").strip()

    # Prefer live env overrides when set for this process
    env_mode = (
        os.getenv("TUBEDESK_EXECUTION_MODE") or os.getenv("VIDSTUDIO_EXECUTION_MODE") or ""
    ).strip().lower()
    if env_mode == EXECUTION_MODE_CLOUD_LEGACY:
        env_mode = EXECUTION_MODE_CLOUD
    if env_mode in (EXECUTION_MODE_LOCAL, EXECUTION_MODE_CLOUD):
        data["execution_mode"] = env_mode
    env_key = (os.getenv("TUBEDESK_API_KEY") or os.getenv("VIDSTUDIO_API_KEY") or "").strip()
    if env_key:
        data["tubedesk_api_key"] = env_key
    env_url = (
        os.getenv("TUBEDESK_CLOUD_URL") or os.getenv("VIDSTUDIO_CLOUD_URL") or ""
    ).strip().rstrip("/")
    if env_url:
        data["tubedesk_cloud_url"] = env_url

    return data


def save_user_settings(
    *,
    execution_mode: str | None = None,
    tubedesk_api_key: str | None = None,
    tubedesk_cloud_url: str | None = None,
    onboarding_completed: bool | None = None,
    whisper_model: str | None = None,
    models_dir: str | None = None,
    whisper_device: str | None = None,
    whisper_compute_type: str | None = None,
    whisper_language: str | None = None,
    video_language_mode: str | None = None,
    pin_seo_language_to_dna: bool | None = None,
    deep_audio_analysis: bool | None = None,
    speech_audio_cleanup: bool | None = None,
    auto_upload_captions: bool | None = None,
    ai_provider: str | None = None,
    ai_model: str | None = None,
    thumbnail_mode: str | None = None,
    thumbnail_browser_provider: str | None = None,
    thumbnail_headless: bool | None = None,
    thumbnail_api_provider: str | None = None,
    thumbnail_local_backend: str | None = None,
    quick_start_hidden: bool | None = None,
    growth_spotlight_hidden: bool | None = None,
    ui_theme: str | None = None,
    skipped_update_version: str | None = None,
    telemetry_enabled: bool | None = None,
    install_id: str | None = None,
) -> Dict[str, Any]:
    data = load_user_settings()
    if execution_mode is not None:
        mode = execution_mode.strip().lower()
        if mode == EXECUTION_MODE_CLOUD_LEGACY:
            mode = EXECUTION_MODE_CLOUD
        if mode not in (EXECUTION_MODE_LOCAL, EXECUTION_MODE_CLOUD):
            mode = EXECUTION_MODE_LOCAL
        data["execution_mode"] = mode
    if tubedesk_api_key is not None:
        data["tubedesk_api_key"] = tubedesk_api_key.strip()
    if tubedesk_cloud_url is not None:
        data["tubedesk_cloud_url"] = tubedesk_cloud_url.strip().rstrip("/")
    if onboarding_completed is not None:
        data["onboarding_completed"] = bool(onboarding_completed)
    if whisper_model is not None:
        data["whisper_model"] = str(whisper_model).strip()
    if models_dir is not None:
        data["models_dir"] = str(models_dir).strip()
    if whisper_device is not None:
        data["whisper_device"] = str(whisper_device).strip()
    if whisper_compute_type is not None:
        data["whisper_compute_type"] = str(whisper_compute_type).strip()
    if whisper_language is not None:
        data["whisper_language"] = str(whisper_language).strip() or "Auto-Detect"
    if video_language_mode is not None:
        vlm = str(video_language_mode).strip().lower()
        data["video_language_mode"] = vlm if vlm in ("auto_dynamic", "override") else "auto_dynamic"
    if pin_seo_language_to_dna is not None:
        data["pin_seo_language_to_dna"] = bool(pin_seo_language_to_dna)
    if deep_audio_analysis is not None:
        data["deep_audio_analysis"] = bool(deep_audio_analysis)
    if speech_audio_cleanup is not None:
        data["speech_audio_cleanup"] = bool(speech_audio_cleanup)
    if auto_upload_captions is not None:
        data["auto_upload_captions"] = bool(auto_upload_captions)
    if ai_provider is not None:
        data["ai_provider"] = str(ai_provider).strip().lower() or "groq"
    if ai_model is not None:
        data["ai_model"] = str(ai_model).strip()
    if thumbnail_mode is not None:
        tm = str(thumbnail_mode).strip().lower()
        data["thumbnail_mode"] = tm if tm in ("browser", "api", "local") else "browser"
    if thumbnail_browser_provider is not None:
        tb = str(thumbnail_browser_provider).strip().lower()
        data["thumbnail_browser_provider"] = tb if tb in ("gemini", "chatgpt") else "gemini"
    if thumbnail_headless is not None:
        data["thumbnail_headless"] = bool(thumbnail_headless)
    if thumbnail_api_provider is not None:
        ta = str(thumbnail_api_provider).strip().lower()
        data["thumbnail_api_provider"] = ta if ta in ("cloud", "fal", "gemini", "openai") else "cloud"
    if thumbnail_local_backend is not None:
        tl = str(thumbnail_local_backend).strip().lower()
        data["thumbnail_local_backend"] = tl if tl in ("auto", "comfyui", "sd_forge") else "auto"
    if quick_start_hidden is not None:
        data["quick_start_hidden"] = bool(quick_start_hidden)
    if growth_spotlight_hidden is not None:
        data["growth_spotlight_hidden"] = bool(growth_spotlight_hidden)
    if ui_theme is not None:
        ut = str(ui_theme).strip().lower()
        data["ui_theme"] = ut if ut in ("dark", "light") else "dark"
    if skipped_update_version is not None:
        data["skipped_update_version"] = str(skipped_update_version).strip().lstrip("vV")
    if telemetry_enabled is not None:
        data["telemetry_enabled"] = bool(telemetry_enabled)
    if install_id is not None:
        data["install_id"] = str(install_id).strip()

    path = Path(USER_SETTINGS_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    # Mirror into process env for downstream readers (do not print values)
    os.environ["TUBEDESK_EXECUTION_MODE"] = data["execution_mode"]
    os.environ["TUBEDESK_API_KEY"] = data["tubedesk_api_key"]
    os.environ["TUBEDESK_CLOUD_URL"] = data["tubedesk_cloud_url"]
    os.environ["VIDSTUDIO_EXECUTION_MODE"] = data["execution_mode"]
    os.environ["VIDSTUDIO_API_KEY"] = data["tubedesk_api_key"]
    os.environ["VIDSTUDIO_CLOUD_URL"] = data["tubedesk_cloud_url"]

    _mirror_dotenv_keys(data)
    return data


def _mirror_dotenv_keys(data: Dict[str, Any]) -> None:
    """Best-effort update of .env keys without rewriting unrelated lines."""
    from core.app_paths import user_data_root

    env_path = user_data_root() / ".env"
    if not env_path.exists():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return

    updates = {
        "TUBEDESK_EXECUTION_MODE": data["execution_mode"],
        "TUBEDESK_API_KEY": data["tubedesk_api_key"],
        "TUBEDESK_CLOUD_URL": data["tubedesk_cloud_url"],
        "WHISPER_MODEL": data.get("whisper_model") or "",
        "WHISPER_DEVICE": data.get("whisper_device") or "",
        "WHISPER_COMPUTE_TYPE": data.get("whisper_compute_type") or "",
    }
    seen = set()
    out = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            out.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in updates:
            out.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            out.append(line)
    for key, value in updates.items():
        if key not in seen and value:
            out.append(f"{key}={value}")
    try:
        env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    except OSError:
        pass


def get_execution_mode() -> str:
    return load_user_settings()["execution_mode"]


def is_cloud_mode() -> bool:
    return get_execution_mode() == EXECUTION_MODE_CLOUD


def is_onboarding_completed() -> bool:
    return bool(load_user_settings().get("onboarding_completed"))


def mask_api_key(key: str) -> str:
    key = (key or "").strip()
    if len(key) <= 10:
        return "••••••••" if key else ""
    return f"{key[:8]}…{key[-4:]}"
