"""TubeDesk Insights Portal — FastAPI server dynamically synced with Desktop."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from core.app_paths import bundle_root, user_data_root

# Ensure bundle root is on sys.path (repo root in dev, _MEIPASS when frozen)
PROJECT_ROOT = bundle_root()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
USER_DATA_ROOT = user_data_root()

from config import EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY
from core.ai_gate import PROVIDERS, get_active_byo_credentials, get_ai_status
from core.browser_session import PROFILE_LOCKED_MESSAGE, get_session_status
from core.channel_dna import (
    DEFAULT_VOICE_TONES,
    load_channel_dna,
    optimize_channel_dna_with_ai,
    save_channel_dna,
)
from core.channel_memory import (
    get_channel_memory_store,
    refresh_channel_memory,
    reset_channel_memory_store,
)
from core.channel_workspace import (
    ensure_channel_workspaces,
    list_workspaces,
    read_active_channel_id,
    set_active_channel,
    token_path,
    workspace_display_name,
)
from core.cloud_client import CloudAPIError
from core.language_support import GLOBAL_LANGUAGES
from core.log_redact import redact_secrets
from core.path_guard import safe_child
from core.provider_router import generate_thumbnail_for_mode
from core.user_settings import load_user_settings
from core.youtube_oauth import revoke_active_token
from core.youtube_uploader import YouTubeUploader
from portal.ai_strategist import AINotConfiguredError, AIStrategist
from portal.youtube_analytics import YouTubeAnalytics

app = FastAPI(
    title="TubeDesk Insights Portal",
    description="Local YouTube Channel Intelligence & Creator Studio synced with TubeDesk Desktop",
    version="0.7.1",
)

_LOCAL_HOSTS = {"127.0.0.1", "localhost"}
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_ALLOWED_THUMB_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

# CORS middleware (localhost only)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PORTAL_DIR = bundle_root() / "portal"
STATIC_DIR = PORTAL_DIR / "static"
TEMPLATES_DIR = PORTAL_DIR / "templates"


def _portal_thumbs_dir() -> Path:
    folder = user_data_root() / "temp" / "portal_thumbs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _is_allowed_local_url(raw_url: str) -> bool:
    value = str(raw_url or "").strip()
    if not value or value.lower() == "null":
        return False
    try:
        parsed = urlparse(value)
    except Exception:
        return False
    return (
        parsed.scheme == "http"
        and (parsed.hostname or "").lower() in _LOCAL_HOSTS
    )


def _asset_version() -> str:
    """Bust browser cache whenever portal CSS/JS changes."""
    stamps = []
    for rel in ("css/portal.css", "js/portal.js"):
        path = STATIC_DIR / rel
        try:
            stamps.append(int(path.stat().st_mtime))
        except OSError:
            stamps.append(0)
    return str(max(stamps) if stamps else 1)


@app.middleware("http")
async def _local_origin_csrf_guard(request: Request, call_next):
    if request.method.upper() in _MUTATING_METHODS:
        sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
        if sec_fetch_site == "cross-site":
            return JSONResponse(
                status_code=403,
                content={"success": False, "code": "csrf_blocked", "detail": "Cross-site request blocked."},
                headers={"Cache-Control": "no-store, private, max-age=0"},
            )
        origin = request.headers.get("origin")
        if origin is not None and not _is_allowed_local_url(origin):
            return JSONResponse(
                status_code=403,
                content={"success": False, "code": "csrf_blocked", "detail": "Foreign or null Origin blocked."},
                headers={"Cache-Control": "no-store, private, max-age=0"},
            )
        referer = request.headers.get("referer")
        if referer is not None and not _is_allowed_local_url(referer):
            return JSONResponse(
                status_code=403,
                content={"success": False, "code": "csrf_blocked", "detail": "Foreign Referer blocked."},
                headers={"Cache-Control": "no-store, private, max-age=0"},
            )
    return await call_next(request)


@app.middleware("http")
async def _bind_active_channel_workspace(request: Request, call_next):
    try:
        ensure_channel_workspaces()
        analytics_service.bind_active_workspace()
    except Exception:
        pass
    return await call_next(request)


@app.middleware("http")
async def _no_store_portal_assets(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/") or path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, private, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Analytics service (re-binds active workspace on every request) + stateless AI router
analytics_service = YouTubeAnalytics()
ai_service = AIStrategist()


# --------------------------------------------------------------------------
# Safe status & structured error helpers (zero secret exposure)
# --------------------------------------------------------------------------
def _safe_ai_status() -> Dict[str, Any]:
    raw = get_ai_status()
    creds = get_active_byo_credentials()
    mode = str(raw.get("mode") or "none")
    provider = str(raw.get("provider") or "")
    model = str(creds.get("model") or "") if mode in ("ollama", "byo") else ""

    if mode == "ollama":
        pill_text = f"AI: Ollama · {model}" if raw.get("ready") else "AI: Ollama Stopped"
    elif mode == "cloud":
        pill_text = "AI: TubeDesk Cloud"
    elif mode == "byo" and raw.get("ready"):
        short_label = {
            "groq": "Groq",
            "gemini": "Gemini",
            "openai": "OpenAI",
        }.get(provider, provider.title())
        pill_text = f"AI: {short_label}"
    else:
        pill_text = "AI: Setup Needed"

    return {
        "ready": bool(raw.get("ready")),
        "mode": mode,
        "provider": provider,
        "model": model,
        "label": str(raw.get("label") or "Not connected"),
        "pill_text": pill_text,
        "tooltip": redact_secrets(str(raw.get("tooltip") or "")),
    }


def _safe_thumbnail_status() -> Dict[str, Any]:
    settings = load_user_settings()
    raw_exec = str(settings.get("execution_mode") or "local_byok").strip().lower()
    t_mode = str(settings.get("thumbnail_mode") or "browser").strip().lower()
    if raw_exec in (EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY):
        t_mode = "api"
    b_prov = str(settings.get("thumbnail_browser_provider") or "gemini").strip().lower()
    api_prov = str(settings.get("thumbnail_api_provider") or "cloud").strip().lower()
    local_backend = str(settings.get("thumbnail_local_backend") or "auto").strip().lower()

    g = get_session_status("gemini")
    c = get_session_status("chatgpt")
    sessions = {
        "gemini": {"signed_in": bool(g["signed_in"]), "label": g["label"]},
        "chatgpt": {"signed_in": bool(c["signed_in"]), "label": c["label"]},
    }

    if t_mode == "api":
        lbl_map = {"cloud": "TubeDesk Cloud", "fal": "Fal.ai", "gemini": "Gemini API", "openai": "OpenAI API"}
        label = f"Fast Image API ({lbl_map.get(api_prov, api_prov.title())})"
        active_provider = api_prov
    elif t_mode == "local":
        lbl_map = {"auto": "Auto-Detect (ComfyUI / SD Forge)", "comfyui": "ComfyUI", "sd_forge": "SD Forge"}
        label = f"Local Image Engine ({lbl_map.get(local_backend, local_backend)})"
        active_provider = local_backend
    else:
        sess = sessions.get(b_prov, sessions["gemini"])
        p_name = "Google Gemini" if b_prov == "gemini" else "ChatGPT"
        label = f"Visible Browser ({p_name} · {sess['label']})"
        active_provider = b_prov

    return {
        "mode": t_mode,
        "provider": active_provider,
        "browser_provider": b_prov,
        "api_provider": api_prov,
        "local_backend": local_backend,
        "label": label,
        "sessions": sessions,
    }


def _safe_workspaces_payload() -> Dict[str, Any]:
    ensure_channel_workspaces()
    active_id = read_active_channel_id()
    items: List[Dict[str, Any]] = []
    for meta in list_workspaces():
        cid = str(meta.get("channel_id") or "")
        if not cid:
            continue
        items.append({
            "id": cid,
            "name": workspace_display_name(meta),
            "handle": str(meta.get("handle") or ""),
            "connected": bool(token_path(cid).is_file()),
        })
    active_name = next((w["name"] for w in items if w["id"] == active_id), "My Channel")
    return {
        "active_id": active_id,
        "active_name": active_name,
        "connected": token_path(active_id).is_file(),
        "workspaces": items,
    }


def _ai_error_response(exc: Exception) -> JSONResponse:
    if isinstance(exc, AINotConfiguredError):
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "code": exc.code,
                "detail": redact_secrets(str(exc)),
                "ai_status": _safe_ai_status(),
            },
        )
    if isinstance(exc, CloudAPIError):
        if exc.status_code == 402:
            return JSONResponse(
                status_code=402,
                content={
                    "success": False,
                    "code": "insufficient_credits",
                    "detail": (
                        "Your TubeDesk Cloud credits are used up. Upgrade your plan or switch "
                        "to Local Ollama / Free AI Key in TubeDesk Desktop → Settings."
                    ),
                    "upgrade_url": exc.upgrade_url,
                },
            )
        if exc.status_code == 401:
            return JSONResponse(
                status_code=401,
                content={
                    "success": False,
                    "code": "cloud_auth_error",
                    "detail": (
                        "Your TubeDesk Cloud key is invalid or expired. Sign in again in "
                        "TubeDesk Desktop → Settings → AI & Connections."
                    ),
                },
            )
        if exc.status_code == 429:
            return JSONResponse(
                status_code=429,
                content={
                    "success": False,
                    "code": "rate_limited",
                    "detail": redact_secrets(str(exc) or "Rate limit reached. Please retry shortly."),
                },
            )
        return JSONResponse(
            status_code=exc.status_code if 400 <= exc.status_code < 600 else 502,
            content={
                "success": False,
                "code": exc.code or "cloud_error",
                "detail": redact_secrets(str(exc)),
            },
        )
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "code": "error",
            "detail": redact_secrets(str(exc)),
        },
    )


# --------------------------------------------------------------------------
# Request Models
# --------------------------------------------------------------------------
class AutoResearchRequest(BaseModel):
    custom_override: Optional[str] = None


class IdeasRequest(BaseModel):
    niche: Optional[str] = None
    count: Optional[int] = 10


class ScriptRequest(BaseModel):
    topic: str
    language: Optional[str] = None
    target_minutes: Optional[int] = 8


class PromptsRequest(BaseModel):
    topic: str


class ThumbnailGenerateRequest(BaseModel):
    title: str = ""
    prompt: str = ""


class DnaUpdateRequest(BaseModel):
    channel_name: Optional[str] = None
    niche: Optional[str] = None
    primary_language: Optional[str] = None
    voice_tone: Optional[str] = None
    target_audience: Optional[str] = None
    thumbnail_style: Optional[str] = None
    rough_notes: Optional[str] = None
    positioning: Optional[str] = None
    hook_style: Optional[str] = None
    keyword_pillars: Optional[Any] = None
    description_footer: Optional[str] = None


class WorkspaceSwitchRequest(BaseModel):
    channel_id: str


# --------------------------------------------------------------------------
# Web, Brand Assets & Unified Status Routes
# --------------------------------------------------------------------------
@app.get("/brand/icon.png")
def serve_brand_icon():
    path = bundle_root() / "assets" / "tubedesk_icon.png"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Brand icon not found.")
    return FileResponse(str(path), media_type="image/png")


@app.get("/favicon.ico")
def serve_favicon():
    ico = bundle_root() / "assets" / "tubedesk.ico"
    if ico.is_file():
        return FileResponse(str(ico), media_type="image/x-icon")
    png = bundle_root() / "assets" / "tubedesk_icon.png"
    if png.is_file():
        return FileResponse(str(png), media_type="image/png")
    raise HTTPException(status_code=404, detail="Favicon not found.")


@app.get("/", response_class=HTMLResponse)
def serve_portal_home(request: Request):
    channel_info = analytics_service.get_channel_info(force_refresh=False)
    css_path = STATIC_DIR / "css" / "portal.css"
    try:
        portal_css = css_path.read_text(encoding="utf-8")
    except OSError:
        portal_css = ""
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "channel": channel_info or {},
            "asset_v": _asset_version(),
            "portal_css": portal_css,
        },
        headers={"Cache-Control": "no-store, private, max-age=0"},
    )


@app.get("/api/health")
def health_check():
    return {"status": "online", "service": "TubeDesk Insights Portal", "version": "0.7.1"}


@app.get("/api/status")
def portal_status_endpoint():
    """Return live, zero-secret sync state for AI, Thumbnails, Workspace, and Languages."""
    dna_info = load_channel_dna()
    dna = dna_info.get("dna") or {}
    return {
        "success": True,
        "version": "0.7.1",
        "ai": _safe_ai_status(),
        "thumbnail": _safe_thumbnail_status(),
        "workspace": _safe_workspaces_payload(),
        "languages": GLOBAL_LANGUAGES,
        "voice_tones": DEFAULT_VOICE_TONES,
        "active_language": str(dna.get("primary_language") or "Auto-Detect"),
    }


# --------------------------------------------------------------------------
# Channel, Analytics & Workspace Routes
# --------------------------------------------------------------------------
@app.get("/api/workspaces")
def list_workspaces_endpoint():
    return {"success": True, **_safe_workspaces_payload()}


@app.post("/api/workspaces/switch")
def switch_workspace_endpoint(payload: WorkspaceSwitchRequest):
    cid = str(payload.channel_id or "").strip()
    valid_ids = {str(w.get("channel_id") or "") for w in list_workspaces()}
    if cid not in valid_ids:
        raise HTTPException(status_code=404, detail="Channel workspace not found.")
    set_active_channel(cid)
    reset_channel_memory_store()
    analytics_service.clear_cache()
    analytics_service.bind_active_workspace()
    return {
        "success": True,
        "workspace": _safe_workspaces_payload(),
        "dna": load_channel_dna(),
    }


@app.get("/api/channel")
def get_channel_endpoint(force_refresh: bool = False):
    try:
        data = analytics_service.get_channel_info(force_refresh=force_refresh)
        return {"success": True, "data": data}
    except Exception as e:
        return _ai_error_response(e)


@app.get("/api/videos")
def get_videos_endpoint(max_results: int = 30, force_refresh: bool = False):
    try:
        videos = analytics_service.get_channel_videos(max_results=max_results, force_refresh=force_refresh)
        return {"success": True, "count": len(videos), "data": videos}
    except Exception as e:
        return _ai_error_response(e)


@app.get("/api/analytics")
def get_analytics_endpoint(force_refresh: bool = False):
    try:
        summary = analytics_service.get_analytics_summary(force_refresh=force_refresh)
        return {"success": True, "data": summary}
    except Exception as e:
        return _ai_error_response(e)


def _sync_channel_memory(force: bool = False) -> Dict[str, Any]:
    """Only refresh from YouTube when connected — never clobber offline Channel DNA."""
    store = get_channel_memory_store()
    channel = analytics_service.get_channel_info(force_refresh=force)
    if not channel.get("connected"):
        return store.load()
    videos = analytics_service.get_channel_videos(max_results=40, force_refresh=force)
    summary = analytics_service.get_analytics_summary(force_refresh=False)
    source = "oauth" if channel.get("auth_status") == "OAuth2 Connected" else "public_scrape"
    return refresh_channel_memory(channel, videos, summary, source=source)


# --------------------------------------------------------------------------
# Two-Way Channel DNA (v2) & Legacy Memory Endpoints
# --------------------------------------------------------------------------
@app.get("/api/dna")
def get_dna_endpoint():
    info = load_channel_dna()
    return {
        "success": True,
        "data": info,
        "languages": GLOBAL_LANGUAGES,
        "voice_tones": DEFAULT_VOICE_TONES,
    }


@app.post("/api/dna")
def save_dna_endpoint(payload: DnaUpdateRequest):
    raw = payload.model_dump(exclude_none=True)
    footer = raw.pop("description_footer", None)
    save_channel_dna(raw, description_footer=footer)
    return {
        "success": True,
        "data": load_channel_dna(),
        "workspace": _safe_workspaces_payload(),
    }


@app.post("/api/dna/optimize")
def optimize_dna_endpoint(payload: DnaUpdateRequest):
    try:
        status = _safe_ai_status()
        if not status["ready"]:
            code = "ollama_stopped" if status["mode"] == "ollama" else "ai_not_configured"
            msg = (
                "Local Ollama is selected but not running. Open TubeDesk Desktop → Models tab and click Start Ollama."
                if code == "ollama_stopped"
                else "No AI engine configured yet. Connect a free AI key, Local Ollama, or TubeDesk Cloud in TubeDesk Desktop → Settings."
            )
            raise AINotConfiguredError(msg, code=code, ai_status=status)

        raw = payload.model_dump(exclude_none=True)
        footer = raw.pop("description_footer", None)
        optimized = optimize_channel_dna_with_ai(raw)
        merged = dict(raw)
        merged.update(optimized)
        effective_footer = footer
        if effective_footer is None and optimized.get("description_template"):
            effective_footer = optimized["description_template"]
        save_channel_dna(merged, description_footer=effective_footer)
        return {
            "success": True,
            "data": optimized,
            "dna": load_channel_dna(),
        }
    except Exception as exc:
        return _ai_error_response(exc)


@app.get("/api/memory")
def get_memory_endpoint():
    try:
        store = get_channel_memory_store()
        return {"success": True, "data": store.summary_for_ui(), "full": store.load()}
    except Exception as e:
        return _ai_error_response(e)


@app.post("/api/memory/refresh")
def refresh_memory_endpoint(force_refresh: bool = True):
    try:
        memory = _sync_channel_memory(force=force_refresh)
        return {
            "success": True,
            "data": get_channel_memory_store().summary_for_ui(),
            "agent_brief": memory.get("agent_brief", ""),
        }
    except Exception as e:
        return _ai_error_response(e)


# --------------------------------------------------------------------------
# Live AI Studio Routes (threadpool `def` handlers — never block event loop)
# --------------------------------------------------------------------------
@app.post("/api/ai/strategy")
def generate_strategy_endpoint():
    try:
        _sync_channel_memory(force=False)
        channel_info = analytics_service.get_channel_info()
        summary = analytics_service.get_analytics_summary()
        result = ai_service.analyze_channel_strategy(channel_info, summary)
        return {"success": True, "data": result}
    except Exception as e:
        return _ai_error_response(e)


@app.post("/api/ai/auto-ideas")
def auto_ideas_endpoint(payload: Optional[AutoResearchRequest] = None):
    try:
        _sync_channel_memory(force=False)
        channel = analytics_service.get_channel_info()
        recent = analytics_service.get_channel_videos(max_results=25) if channel.get("connected") else []
        analytics = analytics_service.get_analytics_summary() if channel.get("connected") else {}
        top_vids = analytics.get("top_performing", []) if isinstance(analytics, dict) else []
        custom = payload.custom_override if payload else None

        result = ai_service.auto_research_channel_ideas(
            channel_info=channel,
            recent_videos=recent,
            top_performing=top_vids,
            custom_override=custom,
        )
        return {"success": True, "data": result}
    except Exception as e:
        return _ai_error_response(e)


@app.post("/api/ai/ideas")
def generate_ideas_endpoint(payload: IdeasRequest):
    try:
        channel = analytics_service.get_channel_info()
        recent = analytics_service.get_channel_videos(max_results=25) if channel.get("connected") else []
        analytics = analytics_service.get_analytics_summary() if channel.get("connected") else {}
        top_vids = analytics.get("top_performing", []) if isinstance(analytics, dict) else []

        result = ai_service.auto_research_channel_ideas(
            channel_info=channel,
            recent_videos=recent,
            top_performing=top_vids,
            custom_override=payload.niche,
        )
        ideas = result.get("viral_ideas", [])
        return {"success": True, "count": len(ideas), "data": ideas, "full_research": result}
    except Exception as e:
        return _ai_error_response(e)


@app.post("/api/ai/script")
def generate_script_endpoint(payload: ScriptRequest):
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Topic is required.")
    try:
        script = ai_service.generate_full_script(
            topic=payload.topic.strip(),
            language=payload.language,
            target_minutes=payload.target_minutes or 8,
        )
        return {"success": True, "data": script}
    except Exception as e:
        return _ai_error_response(e)


@app.post("/api/ai/prompts")
def generate_prompts_endpoint(payload: PromptsRequest):
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Topic is required.")
    try:
        prompts = ai_service.generate_prompts(topic_or_title=payload.topic.strip())
        return {"success": True, "data": prompts}
    except Exception as e:
        return _ai_error_response(e)


@app.get("/api/ai/trending")
def get_trending_endpoint(niche: str = ""):
    try:
        dna = (load_channel_dna().get("dna") or {})
        resolved_niche = str(niche or "").strip() or str(dna.get("niche") or "").strip()
        if not resolved_niche:
            pillars = dna.get("keyword_pillars") or []
            resolved_niche = str(pillars[0]) if pillars else "YouTube Content Creation"
        insights = ai_service.get_trending_insights(niche=resolved_niche)
        return {"success": True, "data": insights, "niche_used": resolved_niche}
    except Exception as e:
        return _ai_error_response(e)


# --------------------------------------------------------------------------
# Live 3-Mode Thumbnail Generation & Safe Preview (threadpool `def` handler)
# --------------------------------------------------------------------------
@app.post("/api/thumbnails/generate")
def generate_thumbnail_endpoint(payload: ThumbnailGenerateRequest):
    title = str(payload.title or "").strip()
    prompt = str(payload.prompt or "").strip() or title
    if not prompt:
        return JSONResponse(
            status_code=400,
            content={"success": False, "code": "missing_prompt", "detail": "Enter a topic or thumbnail prompt first."},
        )

    settings = load_user_settings()
    exec_mode = str(settings.get("execution_mode") or "local_byok").strip().lower()
    t_mode = str(settings.get("thumbnail_mode") or "browser").strip().lower()
    b_prov = str(settings.get("thumbnail_browser_provider") or "gemini").strip().lower()
    engine_choice = "ChatGPT" if b_prov == "chatgpt" else "Gemini"
    headless = bool(settings.get("thumbnail_headless", False))
    api_prov = str(settings.get("thumbnail_api_provider") or "cloud").strip().lower()
    local_backend = str(settings.get("thumbnail_local_backend") or "auto").strip().lower()

    filename = f"thumb_{uuid.uuid4().hex[:12]}.jpg"
    out_path = safe_child(_portal_thumbs_dir(), filename)

    try:
        ok, result = generate_thumbnail_for_mode(
            mode=exec_mode,
            seo_title=title or prompt[:80],
            thumbnail_prompt=prompt,
            output_path=str(out_path),
            engine_choice=engine_choice,
            headless=headless,
            tubedesk_api_key=str(settings.get("tubedesk_api_key") or ""),
            cloud_url=settings.get("tubedesk_cloud_url") or None,
            thumbnail_mode="api" if exec_mode in (EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY) else t_mode,
            thumbnail_api_provider=api_prov,
            thumbnail_local_backend=local_backend,
        )
    except CloudAPIError as exc:
        return _ai_error_response(exc)
    except Exception as exc:
        return _ai_error_response(exc)

    if not ok:
        msg = redact_secrets(str(result or "Thumbnail generation failed."))
        if result == PROFILE_LOCKED_MESSAGE or "close the open tubedesk browser sign-in window" in msg.lower():
            return JSONResponse(
                status_code=409,
                content={"success": False, "code": "browser_profile_locked", "detail": PROFILE_LOCKED_MESSAGE},
            )
        if "sign-in required" in msg.lower():
            return JSONResponse(
                status_code=401,
                content={"success": False, "code": "browser_signin_required", "detail": msg},
            )
        return JSONResponse(
            status_code=400,
            content={"success": False, "code": "thumbnail_failed", "detail": msg},
        )

    return {
        "success": True,
        "filename": filename,
        "preview_url": f"/api/thumbnails/preview/{filename}",
        "engine_mode": t_mode,
        "provider": b_prov if t_mode == "browser" else (api_prov if t_mode == "api" else local_backend),
    }


@app.get("/api/thumbnails/preview/{filename}")
def preview_thumbnail_endpoint(filename: str):
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    try:
        path = safe_child(_portal_thumbs_dir(), filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    if path.suffix.lower() not in _ALLOWED_THUMB_EXTS or not path.is_file():
        raise HTTPException(status_code=404, detail="Thumbnail not found.")
    return FileResponse(str(path), headers={"Cache-Control": "no-store, private, max-age=0"})


# --------------------------------------------------------------------------
# YouTube Connection Routes
# --------------------------------------------------------------------------
def _run_oauth_auth(force_new: bool = False):
    if force_new:
        try:
            revoke_active_token()
        except Exception:
            pass
    analytics_service.clear_cache()
    uploader = YouTubeUploader()
    uploader.authenticate(silent_only=False)
    try:
        analytics_service.clear_cache()
        channel = analytics_service.get_channel_info(force_refresh=True)
        videos = analytics_service.get_channel_videos(max_results=40, force_refresh=True)
        summary = analytics_service.get_analytics_summary(force_refresh=False)
        if channel.get("connected"):
            refresh_channel_memory(channel, videos, summary, source="oauth")
    except Exception as e:
        print(f"Post-auth cache warm failed: {redact_secrets(str(e))}")


@app.get("/api/auth/status")
def auth_status_endpoint():
    channel = analytics_service.get_channel_info(force_refresh=False)
    analytics_service.bind_active_workspace()
    token_exists = token_path().is_file()
    return {
        "success": True,
        "connected": bool(channel.get("connected")),
        "token_present": token_exists,
        "auth_status": channel.get("auth_status", ""),
        "channel": {
            "id": channel.get("id", ""),
            "title": channel.get("title", ""),
            "handle": channel.get("custom_url", ""),
            "avatar": channel.get("avatar", ""),
            "subscriber_count": channel.get("subscriber_count", 0),
            "video_count": channel.get("video_count", 0),
            "view_count": channel.get("view_count", 0),
        },
    }


@app.post("/api/auth/connect")
def auth_connect_endpoint(background_tasks: BackgroundTasks):
    background_tasks.add_task(_run_oauth_auth, False)
    return {
        "success": True,
        "message": "Opening Google sign-in. Complete the prompt, then click Refresh on this page.",
    }


@app.post("/api/auth/switch")
def auth_switch_endpoint(background_tasks: BackgroundTasks):
    background_tasks.add_task(_run_oauth_auth, True)
    return {
        "success": True,
        "message": "Switching account — finish Google sign-in for your other channel, then click Refresh.",
    }


@app.post("/api/auth/disconnect")
def auth_disconnect_endpoint():
    removed = token_path().is_file()
    try:
        revoke_active_token()
    except Exception as e:
        return _ai_error_response(e)
    analytics_service.clear_cache()
    analytics_service.channel_handle = ""
    analytics_service._bound_channel_id = ""
    return {
        "success": True,
        "removed_token": removed,
        "message": "YouTube account detached. Connect again anytime.",
    }


@app.post("/api/auth/reauth")
def trigger_reauth_endpoint(background_tasks: BackgroundTasks):
    background_tasks.add_task(_run_oauth_auth, False)
    return {
        "success": True,
        "message": "Opening Google sign-in in your browser. Complete sign-in and refresh this page.",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("portal.server:app", host="127.0.0.1", port=8000, reload=True)
