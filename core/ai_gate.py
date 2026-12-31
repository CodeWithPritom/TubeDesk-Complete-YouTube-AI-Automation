"""
AI Key Gate & DPAPI-encrypted BYO API key vault.

Zero default keys ever ship with TubeDesk. Non-AI local tools (Whisper captions,
FFmpeg Shorts Cutter, Intro Merger, CTR Preview, Publish Pack) always work free.
AI features check ``get_ai_status()`` and open the 30-second Connect AI dialog
when no key is configured.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

from core.app_paths import is_fresh_profile, user_data_root
from core.secret_store import read_secret_json, write_secret_file

VAULT_REL = Path("data") / "ai_keys.dpapi"

PROVIDERS: Dict[str, Dict[str, str]] = {
    "groq": {
        "label": "Groq (Free & Fast)",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "openai/gpt-oss-20b",
        "env_key": "GROQ_API_KEY",
        "fallback_env_key": "GROQ_FALLBACK_KEY",
        "signup_url": "https://console.groq.com/keys",
        "placeholder": "gsk_…",
    },
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.0-flash",
        "env_key": "GEMINI_API_KEY",
        "fallback_env_key": "",
        "signup_url": "https://aistudio.google.com/apikey",
        "placeholder": "AIza…",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "env_key": "OPENAI_API_KEY",
        "fallback_env_key": "",
        "signup_url": "https://platform.openai.com/api-keys",
        "placeholder": "sk-…",
    },
    "ollama": {
        "label": "Ollama (Local Offline AI)",
        "base_url": "http://127.0.0.1:11434",
        "default_model": "llama3.1:8b",
        "env_key": "",
        "fallback_env_key": "",
        "signup_url": "https://ollama.com/download",
        "placeholder": "No API key needed",
    },
}

IMAGE_API_PROVIDERS: Dict[str, Dict[str, str]] = {
    "fal": {
        "label": "Fal.ai (Flux Schnell)",
        "env_key": "FAL_API_KEY",
        "placeholder": "fal_… or key_id:secret",
    },
    "gemini": {
        "label": "Google Gemini Image API",
        "env_key": "GEMINI_API_KEY",
        "placeholder": "AIza…",
    },
    "openai": {
        "label": "OpenAI Image API",
        "env_key": "OPENAI_API_KEY",
        "placeholder": "sk-…",
    },
}

DEFAULT_PROVIDER = "groq"


def normalize_provider(provider: Optional[str]) -> str:
    raw = str(provider or DEFAULT_PROVIDER).strip().lower()
    if raw in ("google", "google_gemini", "gemini"):
        return "gemini"
    if raw in ("openai", "gpt"):
        return "openai"
    if raw in ("ollama", "local_ollama"):
        return "ollama"
    return "groq"


def ai_keys_vault_path(root: Optional[Path] = None) -> Path:
    base = Path(root) if root is not None else user_data_root()
    return base / VAULT_REL


def load_byo_vault(root: Optional[Path] = None) -> Dict[str, Any]:
    """Load DPAPI-encrypted BYO key vault. Never raises on missing/corrupt files."""
    path = ai_keys_vault_path(root)
    if not path.is_file():
        return {"active_provider": DEFAULT_PROVIDER, "keys": {}}
    try:
        data = read_secret_json(path) or {}
    except Exception:
        return {"active_provider": DEFAULT_PROVIDER, "keys": {}}
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    image_keys = data.get("image_keys") if isinstance(data.get("image_keys"), dict) else {}
    return {
        "active_provider": normalize_provider(data.get("active_provider")),
        "keys": keys,
        "image_keys": image_keys,
    }


def save_ollama_selection(model: str = "llama3.1:8b", *, root: Optional[Path] = None) -> Dict[str, Any]:
    """Activate local Ollama as the primary AI provider (no API key stored)."""
    clean_model = str(model or "llama3.1:8b").strip() or "llama3.1:8b"
    vault = load_byo_vault(root)
    keys = dict(vault.get("keys") or {})
    keys["ollama"] = {"api_key": "", "fallback_key": "", "model": clean_model}
    payload = {
        "active_provider": "ollama",
        "keys": keys,
        "image_keys": dict(vault.get("image_keys") or {}),
    }
    write_secret_file(ai_keys_vault_path(root), payload)
    if root is None:
        from core.user_settings import save_user_settings

        save_user_settings(
            execution_mode="local_byok",
            ai_provider="ollama",
            ai_model=clean_model,
        )
    return payload


def save_image_api_key(
    provider: str,
    api_key: str,
    *,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Store an encrypted Image API key (fal / gemini / openai) in data/ai_keys.dpapi."""
    prov = str(provider or "").strip().lower()
    if prov not in IMAGE_API_PROVIDERS:
        raise ValueError(f"Unsupported image API provider: {provider!r}")
    clean_key = str(api_key or "").strip()
    vault = load_byo_vault(root)
    image_keys = dict(vault.get("image_keys") or {})
    if clean_key:
        image_keys[prov] = clean_key
    else:
        image_keys.pop(prov, None)
    payload = {
        "active_provider": vault.get("active_provider") or DEFAULT_PROVIDER,
        "keys": dict(vault.get("keys") or {}),
        "image_keys": image_keys,
    }
    write_secret_file(ai_keys_vault_path(root), payload)
    return payload


def get_image_api_key(provider: str, *, root: Optional[Path] = None) -> str:
    """Resolve an encrypted Image API key (with BYO text key & env fallback)."""
    prov = str(provider or "").strip().lower()
    if prov not in IMAGE_API_PROVIDERS:
        return ""
    vault = load_byo_vault(root)
    image_keys = vault.get("image_keys") or {}
    saved = str(image_keys.get(prov) or "").strip()
    if saved:
        return saved
    if prov in ("gemini", "openai"):
        entry = (vault.get("keys") or {}).get(prov)
        if isinstance(entry, dict) and str(entry.get("api_key") or "").strip():
            return str(entry.get("api_key") or "").strip()
    if root is not None and is_fresh_profile():
        return ""
    env_name = IMAGE_API_PROVIDERS[prov]["env_key"]
    return (os.getenv(env_name) or "").strip()


def save_byo_key(
    provider: str,
    api_key: str,
    *,
    fallback_key: str = "",
    model: str = "",
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persist a BYO AI key encrypted via Windows DPAPI (or non-Windows fallback)."""
    prov = normalize_provider(provider)
    clean_key = str(api_key or "").strip()
    clean_fallback = str(fallback_key or "").strip()
    clean_model = str(model or "").strip() or PROVIDERS[prov]["default_model"]

    vault = load_byo_vault(root)
    keys = dict(vault.get("keys") or {})
    if clean_key:
        keys[prov] = {
            "api_key": clean_key,
            "fallback_key": clean_fallback,
            "model": clean_model,
        }
    else:
        keys.pop(prov, None)

    payload = {
        "active_provider": prov,
        "keys": keys,
        "image_keys": dict(vault.get("image_keys") or {}),
    }
    write_secret_file(ai_keys_vault_path(root), payload)

    # Mirror non-secret selection in user_settings.json (never write raw keys there)
    if root is None:
        from core.user_settings import save_user_settings

        save_user_settings(
            execution_mode="local_byok",
            ai_provider=prov,
            ai_model=clean_model,
        )
    return payload


def clear_byo_keys(root: Optional[Path] = None) -> None:
    path = ai_keys_vault_path(root)
    if path.is_file():
        path.unlink(missing_ok=True)


def get_active_byo_credentials(root: Optional[Path] = None) -> Dict[str, str]:
    """Resolve active BYO provider/key/model from DPAPI vault, then env fallback."""
    vault = load_byo_vault(root)
    settings_prov = ""
    settings_model = ""
    if root is None:
        try:
            from core.user_settings import load_user_settings

            settings = load_user_settings()
            settings_prov = str(settings.get("ai_provider") or "").strip()
            settings_model = str(settings.get("ai_model") or "").strip()
        except Exception:
            pass

    preferred = normalize_provider(settings_prov or vault.get("active_provider"))
    keys = vault.get("keys") or {}

    if preferred == "ollama":
        entry = keys.get("ollama") if isinstance(keys.get("ollama"), dict) else {}
        model_name = (
            settings_model
            or str(entry.get("model") or "").strip()
            or PROVIDERS["ollama"]["default_model"]
        )
        return {
            "provider": "ollama",
            "api_key": "",
            "fallback_key": "",
            "model": model_name,
        }

    def _from_entry(prov: str) -> Optional[Dict[str, str]]:
        entry = keys.get(prov)
        if isinstance(entry, dict) and str(entry.get("api_key") or "").strip():
            return {
                "provider": prov,
                "api_key": str(entry.get("api_key") or "").strip(),
                "fallback_key": str(entry.get("fallback_key") or "").strip(),
                "model": str(entry.get("model") or "").strip()
                or (settings_model if prov == preferred and settings_model else "")
                or PROVIDERS[prov]["default_model"],
            }
        # Env fallback only when not isolated or when caller explicitly injected env
        if root is not None and is_fresh_profile():
            return None
        meta = PROVIDERS[prov]
        env_key = (os.getenv(meta["env_key"]) or "").strip()
        if env_key:
            fb_key = (os.getenv(meta["fallback_env_key"]) or "").strip() if meta["fallback_env_key"] else ""
            return {
                "provider": prov,
                "api_key": env_key,
                "fallback_key": fb_key,
                "model": (settings_model if prov == preferred and settings_model else "") or meta["default_model"],
            }
        return None

    # Check preferred provider first, then any other configured provider
    found = _from_entry(preferred)
    if found:
        return found
    for prov in ("groq", "gemini", "openai"):
        if prov == preferred:
            continue
        found = _from_entry(prov)
        if found:
            return found

    return {
        "provider": preferred,
        "api_key": "",
        "fallback_key": "",
        "model": settings_model or PROVIDERS[preferred]["default_model"],
    }


def get_ai_status(
    *,
    root: Optional[Path] = None,
    cloud_status: Optional[Dict[str, Any]] = None,
    cloud_offline: bool = False,
) -> Dict[str, Any]:
    """Return creator-friendly AI readiness state without developer jargon."""
    from config import EXECUTION_MODE_CLOUD
    from core.user_settings import load_user_settings

    settings = load_user_settings() if root is None else {}
    mode = str(settings.get("execution_mode") or "local_byok").strip().lower()
    cloud_key = str(settings.get("tubedesk_api_key") or "").strip()

    if mode == EXECUTION_MODE_CLOUD and cloud_key:
        credits = None
        if isinstance(cloud_status, dict):
            credits = cloud_status.get("credits_remaining")
        if cloud_offline:
            bal_note = f" Last known balance: {credits} cr." if credits is not None else ""
            return {
                "ready": False,
                "offline": True,
                "mode": "cloud",
                "provider": "tubedesk_cloud",
                "label": "TubeDesk Cloud (Offline)",
                "pill_text": "Cloud: Offline",
                "tooltip": (
                    "Offline — waiting for internet (auto-syncs when reconnected)."
                    f"{bal_note}"
                ),
            }
        pill = f"AI: Ready ({credits} cr)" if credits is not None else "AI: Ready"
        return {
            "ready": True,
            "offline": False,
            "mode": "cloud",
            "provider": "tubedesk_cloud",
            "label": "TubeDesk Cloud",
            "pill_text": pill,
            "tooltip": (
                f"TubeDesk Cloud connected · {credits} credits remaining. Click to manage AI settings."
                if credits is not None
                else "TubeDesk Cloud key saved. Click to verify or view usage."
            ),
        }

    creds = get_active_byo_credentials(root=root)
    if creds.get("provider") == "ollama":
        model_name = creds.get("model") or "llama3.1:8b"
        try:
            from core.ollama_client import is_running as ollama_is_running

            running, _ = ollama_is_running(timeout=0.45)
        except Exception:
            running = False
        if running:
            return {
                "ready": True,
                "mode": "ollama",
                "provider": "ollama",
                "label": f"Ollama ({model_name})",
                "pill_text": "AI: Ready (Local)",
                "tooltip": f"Local Ollama running ({model_name}) — 100% free & private.",
            }
        return {
            "ready": False,
            "mode": "ollama",
            "provider": "ollama",
            "label": f"Ollama ({model_name})",
            "pill_text": "AI: Ollama Stopped",
            "tooltip": "Ollama is selected but not running. Open the Models tab to start Ollama.",
        }

    if creds.get("api_key"):
        prov = creds["provider"]
        label = PROVIDERS.get(prov, {}).get("label", prov.title())
        return {
            "ready": True,
            "mode": "byo",
            "provider": prov,
            "label": label,
            "pill_text": "AI: Ready",
            "tooltip": f"Connected via {label} (stored encrypted on this PC). Click to change.",
        }

    return {
        "ready": False,
        "mode": "none",
        "provider": "",
        "label": "Not connected",
        "pill_text": "AI: Setup Needed",
        "tooltip": (
            "Optional for Captions & Shorts. Click to connect a free AI key "
            "or TubeDesk Cloud in 30 seconds."
        ),
    }


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = str(raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {"result": parsed}
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        raise ValueError("AI response did not contain valid JSON.")


def test_byo_key_with_timing(
    provider: str,
    api_key: str,
    *,
    timeout: float = 10.0,
) -> Tuple[bool, str, int]:
    """Validate a BYO API key against /models and return (ok, message, elapsed_ms)."""
    import time

    prov = normalize_provider(provider)
    clean_key = str(api_key or "").strip()
    if not clean_key:
        return False, "Please paste an API key first.", 0
    meta = PROVIDERS[prov]
    url = f"{meta['base_url'].rstrip('/')}/models"
    t0 = time.perf_counter()
    try:
        resp = httpx.get(
            url,
            headers={"Authorization": f"Bearer {clean_key}"},
            timeout=timeout,
        )
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        return False, f"Could not reach {meta['label']}: {exc}", ms
    ms = int((time.perf_counter() - t0) * 1000)
    short_name = {"groq": "Groq", "gemini": "Gemini", "openai": "OpenAI"}.get(prov, meta["label"])
    if resp.status_code == 200:
        return True, f"✓ Connected ({short_name} · {ms}ms)", ms
    if resp.status_code in (401, 403):
        return False, f"{short_name} rejected this key (HTTP {resp.status_code}). Check your key.", ms
    return False, f"{short_name} returned HTTP {resp.status_code}. Please retry.", ms


def test_byo_key(provider: str, api_key: str, *, timeout: float = 15.0) -> Tuple[bool, str]:
    """Validate a BYO API key against the provider's /models endpoint."""
    ok, msg, _ms = test_byo_key_with_timing(provider, api_key, timeout=timeout)
    return ok, msg


def get_routing_summary(
    *,
    settings: Optional[Dict[str, Any]] = None,
    cloud_status: Optional[Dict[str, Any]] = None,
    cloud_offline: bool = False,
) -> Dict[str, Any]:
    """Return exact active vs. paused routing labels across Cloud, Speech, SEO & Thumbnails."""
    from config import EXECUTION_MODE_CLOUD
    from core.user_settings import load_user_settings

    cfg = settings if isinstance(settings, dict) else load_user_settings()
    exec_mode = str(cfg.get("execution_mode") or "local_byok").strip().lower()
    ai_prov = normalize_provider(cfg.get("ai_provider") or "groq")
    whisper_model = str(cfg.get("whisper_model") or "medium").strip()
    whisper_dev = str(cfg.get("whisper_device") or "cpu").strip().upper()
    t_mode = str(cfg.get("thumbnail_mode") or "browser").strip().lower()
    t_bprov = str(cfg.get("thumbnail_browser_provider") or "gemini").strip().lower()
    t_aprov = str(cfg.get("thumbnail_api_provider") or "cloud").strip().lower()
    t_loc = str(cfg.get("thumbnail_local_backend") or "auto").strip().lower()

    if exec_mode == EXECUTION_MODE_CLOUD:
        engine_mode = "cloud"
        credits = cloud_status.get("credits_remaining") if isinstance(cloud_status, dict) else None
        if cloud_offline:
            cloud_label = "Offline"
        elif credits is not None:
            cloud_label = f"ACTIVE ({credits} cr)"
        else:
            cloud_label = "ACTIVE"
        speech_label = "TubeDesk Cloud Whisper"
        seo_label = "TubeDesk Cloud SEO"
    elif ai_prov == "ollama":
        engine_mode = "offline_local"
        cloud_label = "PAUSED (0 cr)"
        speech_label = f"Local Whisper ({whisper_model} / {whisper_dev})"
        seo_model = str(cfg.get("ai_model") or PROVIDERS["ollama"]["default_model"]).strip()
        seo_label = f"Ollama ({seo_model})"
    else:
        engine_mode = "hybrid_byo"
        cloud_label = "PAUSED (0 cr)"
        speech_label = f"Local Whisper ({whisper_model} / {whisper_dev})"
        short_seo = {"groq": "Groq API", "gemini": "Gemini API", "openai": "OpenAI API"}.get(ai_prov, ai_prov.title())
        seo_label = short_seo

    if t_mode == "browser":
        b_lbl = "ChatGPT" if t_bprov == "chatgpt" else "Gemini"
        thumb_label = f"Browser ({b_lbl})"
    elif t_mode == "local":
        l_lbl = {"comfyui": "ComfyUI", "sd_forge": "SD Forge"}.get(t_loc, "Local Engine")
        thumb_label = l_lbl
    elif t_mode == "api":
        if t_aprov in ("", "cloud"):
            thumb_label = "TubeDesk Cloud" if engine_mode == "cloud" else "Paused (Cloud)"
        else:
            thumb_label = {"fal": "Fal.ai API", "gemini": "Gemini Image API", "openai": "OpenAI Image API"}.get(
                t_aprov, t_aprov.title()
            )
    else:
        thumb_label = "Off / Local"

    pipeline_strip_text = (
        f"Cloud: {cloud_label} · Speech: {speech_label} · SEO: {seo_label} · Thumbnails: {thumb_label}"
    )
    return {
        "engine_mode": engine_mode,
        "cloud_paused": engine_mode != "cloud",
        "cloud_label": cloud_label,
        "speech_label": speech_label,
        "seo_label": seo_label,
        "thumbnail_label": thumb_label,
        "pipeline_strip_text": pipeline_strip_text,
    }


def chat_json_byo(
    provider: str,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    *,
    model: str = "",
    temperature: float = 0.6,
    max_tokens: int = 3000,
    timeout: float = 60.0,
) -> Dict[str, Any]:
    """Call any supported OpenAI-compatible BYO provider and return parsed JSON."""
    prov = normalize_provider(provider)
    clean_key = str(api_key or "").strip()
    if not clean_key:
        raise ValueError("No AI API key configured.")
    meta = PROVIDERS[prov]
    target_model = str(model or "").strip() or meta["default_model"]
    url = f"{meta['base_url'].rstrip('/')}/chat/completions"

    body: Dict[str, Any] = {
        "model": target_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if prov in ("groq", "openai"):
        body["response_format"] = {"type": "json_object"}

    resp = httpx.post(
        url,
        headers={
            "Authorization": f"Bearer {clean_key}",
            "Content-Type": "application/json",
        },
        json=body,
        timeout=timeout,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"{meta['label']} error (HTTP {resp.status_code}): {resp.text[:240]}")
    data = resp.json()
    choices = data.get("choices") or []
    content = ""
    if choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") or {}
        content = str(msg.get("content") or "")
    if not content:
        raise RuntimeError(f"{meta['label']} returned an empty response.")
    return _extract_json_object(content)
