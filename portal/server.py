"""TubeDesk Insights Portal — FastAPI server dynamically synced with Desktop."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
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

from config import APP_VERSION, EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY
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
    workspace_dir,
    workspace_display_name,
)
from core.cloud_client import CloudAPIError, TubeDeskCloudClient
from core.language_support import GLOBAL_LANGUAGES
from core.log_redact import redact_secrets
from core.path_guard import safe_child
from core.provider_router import generate_thumbnail_for_mode
from core.telemetry import track_event
from core.user_settings import load_user_settings
from core.youtube_oauth import revoke_active_token
from core.youtube_uploader import YouTubeUploader
from portal.ai_strategist import AINotConfiguredError, AIStrategist
from portal.growth_engine import enrich_videos_with_intel
from portal.youtube_analytics import YouTubeAnalytics

app = FastAPI(
    title="TubeDesk Insights Portal",
    description="Local YouTube Channel Intelligence & Creator Studio synced with TubeDesk Desktop",
    version=APP_VERSION,
)

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_ALLOWED_THUMB_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_SAFE_IDEA_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_PORTAL_BODY_BYTES = 256 * 1024

_PORTAL_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https://yt3.ggpht.com https://i.ytimg.com https://*.googleusercontent.com; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "form-action 'self'"
)

def _active_portal_port() -> int:
    raw = os.environ.get("TUBEDESK_PORTAL_PORT", "8000").strip()
    try:
        val = int(raw)
        if 1024 <= val <= 65535:
            return val
    except ValueError:
        pass
    return 8000


_PORTAL_PORT = _active_portal_port()
_ALLOWED_ORIGINS = (
    ["http://127.0.0.1:8000", "http://localhost:8000"]
    if _PORTAL_PORT == 8000
    else [f"http://127.0.0.1:{_PORTAL_PORT}", f"http://localhost:{_PORTAL_PORT}"]
)

# CORS middleware (exact portal localhost origin & port only, no credentials)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "X-Requested-With"],
)

PORTAL_DIR = bundle_root() / "portal"
STATIC_DIR = PORTAL_DIR / "static"
TEMPLATES_DIR = PORTAL_DIR / "templates"


def _portal_thumbs_dir() -> Path:
    folder = user_data_root() / "temp" / "portal_thumbs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _is_allowed_local_host(raw_host: str, client_host: str = "") -> bool:
    """Strict DNS-rebinding guard for the Host header."""
    value = str(raw_host or "").strip().lower()
    if not value:
        return False
    if any(ch in value for ch in (" ", "\t", "\r", "\n", "@", "/", "\\")) or any(ord(ch) < 32 for ch in value):
        return False
    if value.startswith("["):
        end = value.find("]")
        if end < 0:
            return False
        hostname = value[1:end]
        rest = value[end + 1:]
        if rest:
            if not rest.startswith(":"):
                return False
            port_str = rest[1:]
            if not port_str.isdigit() or not (1 <= int(port_str) <= 65535):
                return False
    elif ":" in value:
        parts = value.split(":")
        if len(parts) != 2:
            return False
        hostname, port_str = parts
        if not port_str.isdigit() or not (1 <= int(port_str) <= 65535):
            return False
    else:
        hostname = value

    if hostname in _LOCAL_HOSTS:
        return True
    if hostname == "testserver" and client_host == "testclient":
        return True
    return False


def _extract_request_host_port(raw_host: str, client_host: str = "") -> Optional[int]:
    """Return the port implied by the validated Host header (supports TestClient)."""
    value = str(raw_host or "").strip().lower()
    if not value:
        return None
    if value.startswith("["):
        end = value.find("]")
        if end < 0:
            return None
        hostname = value[1:end]
        rest = value[end + 1 :]
        if rest.startswith(":") and rest[1:].isdigit():
            return int(rest[1:])
        return 80
    if ":" in value:
        parts = value.split(":")
        if len(parts) == 2 and parts[1].isdigit():
            return int(parts[1])
        return None
    if value == "testserver" and client_host == "testclient":
        return _active_portal_port()
    return 80


def _is_allowed_local_url(raw_url: str, *, expected_port: Optional[int] = None) -> bool:
    value = str(raw_url or "").strip()
    if not value or value.lower() == "null":
        return False
    try:
        parsed = urlparse(value)
    except Exception:
        return False
    if parsed.username or parsed.password:
        return False
    if parsed.scheme != "http" or (parsed.hostname or "").lower() not in _LOCAL_HOSTS:
        return False
    if expected_port is not None:
        origin_port = parsed.port if parsed.port is not None else 80
        if origin_port != expected_port:
            return False
    return True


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
        if sec_fetch_site and sec_fetch_site not in {"same-origin", "same-site", "none"}:
            return JSONResponse(
                status_code=403,
                content={"success": False, "code": "csrf_blocked", "detail": "Cross-site request blocked."},
                headers={"Cache-Control": "no-store, private, max-age=0"},
            )
        expected_port = _extract_request_host_port(
            request.headers.get("host") or "",
            client_host=request.client.host if request.client else "",
        )
        origin = request.headers.get("origin")
        if origin is not None and not _is_allowed_local_url(origin, expected_port=expected_port):
            return JSONResponse(
                status_code=403,
                content={"success": False, "code": "csrf_blocked", "detail": "Foreign or cross-port Origin blocked."},
                headers={"Cache-Control": "no-store, private, max-age=0"},
            )
        referer = request.headers.get("referer")
        if referer is not None and not _is_allowed_local_url(referer, expected_port=expected_port):
            return JSONResponse(
                status_code=403,
                content={"success": False, "code": "csrf_blocked", "detail": "Foreign or cross-port Referer blocked."},
                headers={"Cache-Control": "no-store, private, max-age=0"},
            )
    return await call_next(request)


@app.middleware("http")
async def _dns_rebinding_host_guard(request: Request, call_next):
    host_hdr = request.headers.get("host") or ""
    client_host = request.client.host if request.client else ""
    if not _is_allowed_local_host(host_hdr, client_host=client_host):
        return JSONResponse(
            status_code=403,
            content={"success": False, "code": "invalid_host", "detail": "Host header not allowed."},
            headers={"Cache-Control": "no-store, private, max-age=0"},
        )
    return await call_next(request)


@app.middleware("http")
async def _portal_body_limit_guard(request: Request, call_next):
    if request.method.upper() in {"POST", "PUT", "PATCH"}:
        cl_raw = request.headers.get("content-length")
        if cl_raw is not None:
            try:
                if int(cl_raw) > MAX_PORTAL_BODY_BYTES:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "success": False,
                            "code": "payload_too_large",
                            "detail": "Request payload is too large (max 256 KB).",
                        },
                        headers={"Cache-Control": "no-store, private, max-age=0"},
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={
                        "success": False,
                        "code": "invalid_content_length",
                        "detail": "Invalid Content-Length header.",
                    },
                    headers={"Cache-Control": "no-store, private, max-age=0"},
                )
        body = await request.body()
        if len(body) > MAX_PORTAL_BODY_BYTES:
            return JSONResponse(
                status_code=413,
                content={
                    "success": False,
                    "code": "payload_too_large",
                    "detail": "Request payload is too large (max 256 KB).",
                },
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
async def _security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = _PORTAL_CSP
    path = request.url.path
    if path == "/" or path.startswith("/static/") or path.startswith("/api/") or response.status_code >= 400:
        response.headers["Cache-Control"] = "no-store, private, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Analytics service (re-binds active workspace on every request) + stateless AI router
analytics_service = YouTubeAnalytics()
ai_service = AIStrategist()


_CLOUD_STATUS_LOCK = threading.Lock()
_CLOUD_STATUS_CACHE: Dict[str, Any] = {"key_fp": "", "ts": 0.0, "data": None}
_CLOUD_STATUS_TTL = 60.0
_SAVED_IDEAS_LOCK = threading.Lock()
_DEFAULT_CREDIT_COSTS: Dict[str, int] = {
    "ideas": 2,
    "strategy": 2,
    "script": 4,
    "title_lab": 2,
    "fix_video": 2,
    "adapt_outlier": 2,
    "thumbnail": 5,
    "prompts": 2,
    "dna_optimize": 1,
}


def _cloud_key_fingerprint(api_key: str, base_url: str) -> str:
    if not api_key:
        return ""
    return hashlib.sha256(f"{base_url}|{api_key}".encode("utf-8")).hexdigest()[:16]


def _get_live_cloud_status(*, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
    settings = load_user_settings()
    raw_mode = str(settings.get("execution_mode") or "local_byok").strip().lower()
    if raw_mode not in (EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY):
        return None
    api_key = str(settings.get("tubedesk_api_key") or "").strip()
    if not api_key:
        return None
    base_url = str(settings.get("tubedesk_cloud_url") or "https://tubedesk-cloud.vercel.app").rstrip("/")
    fp = _cloud_key_fingerprint(api_key, base_url)
    now = time.time()
    with _CLOUD_STATUS_LOCK:
        if (
            not force_refresh
            and _CLOUD_STATUS_CACHE.get("key_fp") == fp
            and _CLOUD_STATUS_CACHE.get("data") is not None
            and (now - float(_CLOUD_STATUS_CACHE.get("ts") or 0.0)) < _CLOUD_STATUS_TTL
        ):
            return dict(_CLOUD_STATUS_CACHE["data"])
    try:
        client = TubeDeskCloudClient(api_key=api_key, base_url=base_url, timeout=8.0)
        data = client.get_account_status()
        if isinstance(data, dict):
            with _CLOUD_STATUS_LOCK:
                _CLOUD_STATUS_CACHE["key_fp"] = fp
                _CLOUD_STATUS_CACHE["ts"] = time.time()
                _CLOUD_STATUS_CACHE["data"] = dict(data)
            return dict(data)
    except Exception:
        with _CLOUD_STATUS_LOCK:
            if _CLOUD_STATUS_CACHE.get("key_fp") == fp and isinstance(_CLOUD_STATUS_CACHE.get("data"), dict):
                return dict(_CLOUD_STATUS_CACHE["data"])
    return None


def _update_cached_credits(credits_remaining: Any) -> Optional[int]:
    if credits_remaining is None:
        return None
    try:
        val = int(credits_remaining)
    except (TypeError, ValueError):
        return None
    with _CLOUD_STATUS_LOCK:
        if isinstance(_CLOUD_STATUS_CACHE.get("data"), dict):
            _CLOUD_STATUS_CACHE["data"]["credits_remaining"] = val
            _CLOUD_STATUS_CACHE["ts"] = time.time()
        else:
            settings = load_user_settings()
            api_key = str(settings.get("tubedesk_api_key") or "").strip()
            base_url = str(settings.get("tubedesk_cloud_url") or "https://tubedesk-cloud.vercel.app").rstrip("/")
            _CLOUD_STATUS_CACHE["key_fp"] = _cloud_key_fingerprint(api_key, base_url)
            _CLOUD_STATUS_CACHE["ts"] = time.time()
            _CLOUD_STATUS_CACHE["data"] = {"credits_remaining": val}
    return val


def _extract_credits_remaining(fallback: Any = None) -> Optional[int]:
    receipt = getattr(ai_service, "last_cloud_receipt", None) or {}
    val = receipt.get("credits_remaining") if receipt.get("credits_remaining") is not None else fallback
    updated = _update_cached_credits(val)
    if updated is not None:
        return updated
    with _CLOUD_STATUS_LOCK:
        if isinstance(_CLOUD_STATUS_CACHE.get("data"), dict):
            cached = _CLOUD_STATUS_CACHE["data"].get("credits_remaining")
            if cached is not None:
                try:
                    return int(cached)
                except (TypeError, ValueError):
                    return None
    return None


def _saved_ideas_path() -> Path:
    ensure_channel_workspaces()
    cid = read_active_channel_id()
    return safe_child(workspace_dir(cid), "saved_ideas.json")


def _load_saved_ideas() -> List[Dict[str, Any]]:
    path = _saved_ideas_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def _write_saved_ideas(items: List[Dict[str, Any]]) -> None:
    path = _saved_ideas_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(items[:100], indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


# --------------------------------------------------------------------------
# Safe status & structured error helpers (zero secret exposure)
# --------------------------------------------------------------------------
def _safe_ai_status(*, force_refresh: bool = False) -> Dict[str, Any]:
    raw = get_ai_status()
    creds = get_active_byo_credentials()
    mode = str(raw.get("mode") or "none")
    provider = str(raw.get("provider") or "")
    model = str(creds.get("model") or "") if mode in ("ollama", "byo") else ""
    credits_remaining: Optional[int] = None

    if mode == "ollama":
        pill_text = f"AI: Ollama · {model}" if raw.get("ready") else "AI: Ollama Stopped"
    elif mode == "cloud":
        cloud_status = _get_live_cloud_status(force_refresh=force_refresh) if raw.get("ready") else None
        if isinstance(cloud_status, dict) and cloud_status.get("credits_remaining") is not None:
            try:
                credits_remaining = int(cloud_status["credits_remaining"])
            except (TypeError, ValueError):
                credits_remaining = None
        pill_text = (
            f"AI: TubeDesk Cloud · {credits_remaining} cr"
            if credits_remaining is not None
            else "AI: TubeDesk Cloud"
        )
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
        "credits_remaining": credits_remaining,
        "label": str(raw.get("label") or "Not connected"),
        "pill_text": pill_text,
        "tooltip": redact_secrets(str(raw.get("tooltip") or "")),
    }


def _safe_thumbnail_status() -> Dict[str, Any]:
    settings = load_user_settings()
    t_mode = str(settings.get("thumbnail_mode") or "browser").strip().lower()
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


class CompetitorSpyRequest(BaseModel):
    query: str
    max_results: Optional[int] = 20
    force_refresh: Optional[bool] = False


class AdaptOutlierRequest(BaseModel):
    title: str
    channel_title: Optional[str] = ""
    outlier_multiplier: Optional[float] = 0.0
    view_count: Optional[int] = 0


class TitleLabRequest(BaseModel):
    draft_title: str
    topic_notes: Optional[str] = ""


class FixVideoRequest(BaseModel):
    video_id: Optional[str] = ""
    title: str
    description: Optional[str] = ""
    tags: Optional[List[str]] = None
    audit: Optional[Dict[str, Any]] = None


class SaveIdeaRequest(BaseModel):
    title: str
    source: Optional[str] = "ideas"
    hook: Optional[str] = ""
    category: Optional[str] = ""
    notes: Optional[str] = ""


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
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "channel": channel_info or {},
            "asset_v": _asset_version(),
        },
        headers={"Cache-Control": "no-store, private, max-age=0"},
    )


@app.get("/api/health")
def health_check():
    return {"status": "online", "service": "TubeDesk Insights Portal", "version": APP_VERSION}


@app.get("/api/status")
def portal_status_endpoint(force_refresh: bool = False):
    """Return live, zero-secret sync state for AI, Thumbnails, Workspace, Theme & Languages."""
    settings = load_user_settings()
    dna_info = load_channel_dna()
    dna = dna_info.get("dna") or {}
    channel = analytics_service.get_channel_info(force_refresh=False)
    theme = str(settings.get("ui_theme") or "dark").strip().lower()
    if theme not in ("dark", "light"):
        theme = "dark"
    return {
        "success": True,
        "version": APP_VERSION,
        "theme": theme,
        "channel_connected": bool(channel.get("connected")),
        "ai": _safe_ai_status(force_refresh=force_refresh),
        "thumbnail": _safe_thumbnail_status(),
        "workspace": _safe_workspaces_payload(),
        "credit_costs": dict(_DEFAULT_CREDIT_COSTS),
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
        clamped_max = max(1, min(50, int(max_results or 30)))
        videos = analytics_service.get_channel_videos(max_results=clamped_max, force_refresh=force_refresh)
        intel = enrich_videos_with_intel(videos)
        return {
            "success": True,
            "count": len(intel["videos"]),
            "median_views": intel["median_views"],
            "avg_audit_score": intel["avg_audit_score"],
            "outlier_count": len(intel["outliers"]),
            "data": intel["videos"],
        }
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
        dna_receipt = getattr(optimize_channel_dna_with_ai, "last_receipt", None) or {}
        return {
            "success": True,
            "data": optimized,
            "dna": load_channel_dna(),
            "credits_remaining": _update_cached_credits(dna_receipt.get("credits_remaining")),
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
        return {"success": True, "data": result, "credits_remaining": _extract_credits_remaining()}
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
        return {"success": True, "data": result, "credits_remaining": _extract_credits_remaining()}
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
        return {
            "success": True,
            "count": len(ideas),
            "data": ideas,
            "full_research": result,
            "credits_remaining": _extract_credits_remaining(),
        }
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
        return {"success": True, "data": script, "credits_remaining": _extract_credits_remaining()}
    except Exception as e:
        return _ai_error_response(e)


@app.post("/api/ai/prompts")
def generate_prompts_endpoint(payload: PromptsRequest):
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Topic is required.")
    try:
        prompts = ai_service.generate_prompts(topic_or_title=payload.topic.strip())
        return {"success": True, "data": prompts, "credits_remaining": _extract_credits_remaining()}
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
        return {
            "success": True,
            "data": insights,
            "niche_used": resolved_niche,
            "credits_remaining": _extract_credits_remaining(),
        }
    except Exception as e:
        return _ai_error_response(e)


# --------------------------------------------------------------------------
# Growth Studio: Competitor Spy, Title A/B Lab, 1-Click Audit Fix & Saved Ideas
# --------------------------------------------------------------------------
@app.post("/api/competitor/spy")
def competitor_spy_endpoint(payload: CompetitorSpyRequest):
    try:
        result = analytics_service.inspect_competitor_channel(
            payload.query,
            max_results=payload.max_results or 20,
            force_refresh=bool(payload.force_refresh),
        )
        try:
            # Zero PII: never send competitor handles, URLs, or titles!
            track_event("funnel_step", step="competitor_spy_used")
        except Exception:
            pass
        return {"success": True, "data": result}
    except ValueError as exc:
        return JSONResponse(
            status_code=400,
            content={"success": False, "code": "invalid_channel", "detail": str(exc)},
        )
    except Exception as exc:
        return _ai_error_response(exc)


@app.post("/api/ai/adapt-outlier")
def adapt_outlier_endpoint(payload: AdaptOutlierRequest):
    if not str(payload.title or "").strip():
        return JSONResponse(
            status_code=400,
            content={"success": False, "code": "missing_title", "detail": "Outlier video title is required."},
        )
    try:
        result = ai_service.adapt_competitor_outlier(payload.model_dump())
        return {"success": True, "data": result, "credits_remaining": _extract_credits_remaining()}
    except Exception as exc:
        return _ai_error_response(exc)


@app.post("/api/ai/title-lab")
def title_lab_endpoint(payload: TitleLabRequest):
    if not str(payload.draft_title or "").strip():
        return JSONResponse(
            status_code=400,
            content={"success": False, "code": "missing_title", "detail": "Enter a draft title to score and rewrite."},
        )
    try:
        result = ai_service.score_and_rewrite_title(
            draft_title=payload.draft_title.strip(),
            topic_notes=str(payload.topic_notes or "").strip(),
        )
        return {"success": True, "data": result, "credits_remaining": _extract_credits_remaining()}
    except Exception as exc:
        return _ai_error_response(exc)


@app.post("/api/ai/fix-video")
def fix_video_endpoint(payload: FixVideoRequest):
    if not str(payload.title or "").strip():
        return JSONResponse(
            status_code=400,
            content={"success": False, "code": "missing_title", "detail": "Video title is required."},
        )
    try:
        result = ai_service.fix_video_seo(
            video={
                "id": payload.video_id or "",
                "title": payload.title,
                "description": payload.description or "",
                "tags": payload.tags or [],
            },
            audit=payload.audit,
        )
        return {"success": True, "data": result, "credits_remaining": _extract_credits_remaining()}
    except Exception as exc:
        return _ai_error_response(exc)


@app.get("/api/ideas/saved")
def list_saved_ideas_endpoint():
    with _SAVED_IDEAS_LOCK:
        items = _load_saved_ideas()
    return {"success": True, "count": len(items), "data": items}


@app.post("/api/ideas/saved")
def save_idea_endpoint(payload: SaveIdeaRequest):
    title = str(payload.title or "").strip()
    if not title:
        return JSONResponse(
            status_code=400,
            content={"success": False, "code": "missing_title", "detail": "Idea title is required."},
        )
    idea = {
        "id": uuid.uuid4().hex[:10],
        "title": title[:160],
        "source": str(payload.source or "ideas")[:40],
        "hook": str(payload.hook or "")[:500],
        "category": str(payload.category or "")[:60],
        "notes": str(payload.notes or "")[:600],
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with _SAVED_IDEAS_LOCK:
        items = _load_saved_ideas()
        items.insert(0, idea)
        _write_saved_ideas(items)
        total = len(items)
    return {"success": True, "data": idea, "count": total}


@app.delete("/api/ideas/saved/{idea_id}")
def delete_saved_idea_endpoint(idea_id: str):
    clean_id = str(idea_id or "").strip()
    if not _SAFE_IDEA_ID_RE.match(clean_id):
        raise HTTPException(status_code=400, detail="Invalid idea id.")
    with _SAVED_IDEAS_LOCK:
        items = _load_saved_ideas()
        kept = [item for item in items if str(item.get("id") or "") != clean_id]
        if len(kept) == len(items):
            raise HTTPException(status_code=404, detail="Saved idea not found.")
        _write_saved_ideas(kept)
        total = len(kept)
    return {"success": True, "count": total}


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

    effective_mode = t_mode
    effective_provider = (
        b_prov if effective_mode == "browser" else (api_prov if effective_mode == "api" else local_backend)
    )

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
            thumbnail_mode=effective_mode,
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

    credits_rem = None
    if effective_mode == "api" and api_prov in ("", "cloud"):
        thumb_receipt = getattr(generate_thumbnail_for_mode, "last_receipt", None) or {}
        credits_rem = _update_cached_credits(thumb_receipt.get("credits_remaining"))
    return {
        "success": True,
        "filename": filename,
        "preview_url": f"/api/thumbnails/preview/{filename}",
        "engine_mode": effective_mode,
        "provider": effective_provider,
        "credits_remaining": credits_rem,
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
