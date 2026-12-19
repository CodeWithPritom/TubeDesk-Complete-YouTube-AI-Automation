import os
import sys
from pathlib import Path
from typing import Optional, Dict, Any

from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.app_paths import bundle_root, user_data_root

# Ensure bundle root is on sys.path (repo root in dev, _MEIPASS when frozen)
PROJECT_ROOT = bundle_root()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
USER_DATA_ROOT = user_data_root()

from portal.youtube_analytics import YouTubeAnalytics
from portal.ai_strategist import AIStrategist
from core.youtube_uploader import YouTubeUploader
from core.channel_memory import get_channel_memory_store, refresh_channel_memory
from core.channel_workspace import ensure_channel_workspaces, token_path
from core.youtube_oauth import revoke_active_token

app = FastAPI(
    title="YouTube Channel Intelligence Portal",
    description="AI-powered vidIQ-style YouTube Analytics & Strategy Studio",
    version="1.0.0"
)

# CORS middleware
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
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Analytics & AI service singletons
analytics_service = YouTubeAnalytics()
ai_service = AIStrategist()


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


# --------------------------------------------------------------------------
# Web & API Routes
# --------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def serve_portal_home(request: Request):
    # SPA boots empty; JS loads live OAuth channel — never inject a hardcoded brand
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
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/api/health")
async def health_check():
    return {"status": "online", "service": "YouTube Intelligence Portal", "version": "1.0.0"}


@app.get("/api/channel")
async def get_channel_endpoint(force_refresh: bool = False):
    try:
        data = analytics_service.get_channel_info(force_refresh=force_refresh)
        return {"success": True, "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/videos")
async def get_videos_endpoint(max_results: int = 30, force_refresh: bool = False):
    try:
        videos = analytics_service.get_channel_videos(max_results=max_results, force_refresh=force_refresh)
        return {"success": True, "count": len(videos), "data": videos}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/analytics")
async def get_analytics_endpoint(force_refresh: bool = False):
    try:
        summary = analytics_service.get_analytics_summary(force_refresh=force_refresh)
        return {"success": True, "data": summary}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _sync_channel_memory(force: bool = False) -> Dict[str, Any]:
    """Rebuild personalized agent memory from live channel catalogue."""
    store = get_channel_memory_store()
    if not force and store.is_ready():
        # Soft refresh if older than ~6 hours is handled by client force flag
        pass
    channel = analytics_service.get_channel_info(force_refresh=force)
    videos = analytics_service.get_channel_videos(max_results=40, force_refresh=force)
    summary = analytics_service.get_analytics_summary(force_refresh=False)
    source = "oauth" if channel.get("auth_status") == "OAuth2 Connected" else "public_scrape"
    memory = refresh_channel_memory(channel, videos, summary, source=source)
    return memory


@app.get("/api/memory")
async def get_memory_endpoint():
    try:
        store = get_channel_memory_store()
        return {"success": True, "data": store.summary_for_ui(), "full": store.load()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/memory/refresh")
async def refresh_memory_endpoint(force_refresh: bool = True):
    try:
        memory = _sync_channel_memory(force=force_refresh)
        return {
            "success": True,
            "data": get_channel_memory_store().summary_for_ui(),
            "agent_brief": memory.get("agent_brief", ""),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Memory refresh failed: {str(e)}")


@app.post("/api/ai/strategy")
async def generate_strategy_endpoint():
    try:
        _sync_channel_memory(force=False)
        channel_info = analytics_service.get_channel_info()
        summary = analytics_service.get_analytics_summary()
        result = ai_service.analyze_channel_strategy(channel_info, summary)
        return {"success": True, "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI Strategy Error: {str(e)}")


@app.post("/api/ai/auto-ideas")
async def auto_ideas_endpoint(payload: Optional[AutoResearchRequest] = None):
    """1-Click Auto Research & Video Strategy without manual niche typing."""
    try:
        _sync_channel_memory(force=False)
        channel = analytics_service.get_channel_info()
        recent = analytics_service.get_channel_videos(max_results=25)
        analytics = analytics_service.get_analytics_summary()
        top_vids = analytics.get("top_performing", [])
        custom = payload.custom_override if payload else None

        result = ai_service.auto_research_channel_ideas(
            channel_info=channel,
            recent_videos=recent,
            top_performing=top_vids,
            custom_override=custom
        )
        return {"success": True, "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Auto Research Error: {str(e)}")


@app.post("/api/ai/ideas")
async def generate_ideas_endpoint(payload: IdeasRequest):
    """Legacy or direct ideas endpoint with automatic fallback."""
    try:
        channel = analytics_service.get_channel_info()
        recent = analytics_service.get_channel_videos(max_results=25)
        analytics = analytics_service.get_analytics_summary()
        top_vids = analytics.get("top_performing", [])

        result = ai_service.auto_research_channel_ideas(
            channel_info=channel,
            recent_videos=recent,
            top_performing=top_vids,
            custom_override=payload.niche
        )
        # Flatten viral_ideas for backwards compatibility
        ideas = result.get("viral_ideas", [])
        return {"success": True, "count": len(ideas), "data": ideas, "full_research": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ideas Error: {str(e)}")


@app.post("/api/ai/script")
async def generate_script_endpoint(payload: ScriptRequest):
    if not payload.topic:
        raise HTTPException(status_code=400, detail="Topic is required.")
    try:
        mem = get_channel_memory_store().load()
        language = payload.language
        if not language:
            language = mem.get("entity", {}).get("primary_language") or "the video's spoken language"
        script = ai_service.generate_full_script(
            topic=payload.topic,
            language=language,
            target_minutes=payload.target_minutes or 8,
        )
        return {"success": True, "data": script}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Script Generation Error: {str(e)}")


@app.post("/api/ai/prompts")
async def generate_prompts_endpoint(payload: PromptsRequest):
    if not payload.topic:
        raise HTTPException(status_code=400, detail="Topic is required.")
    try:
        prompts = ai_service.generate_prompts(topic_or_title=payload.topic)
        return {"success": True, "data": prompts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Prompts Error: {str(e)}")


@app.get("/api/ai/trending")
async def get_trending_endpoint(niche: str = ""):
    try:
        mem = get_channel_memory_store().load()
        if not niche:
            pillars = mem.get("topics", {}).get("pillars") or []
            niche = pillars[0] if pillars else "Educational Technology"
        insights = ai_service.get_trending_insights(niche=niche)
        return {"success": True, "data": insights, "niche_used": niche}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Trending Insights Error: {str(e)}")


def _run_oauth_auth(force_new: bool = False):
    """Interactive OAuth via YouTubeUploader. force_new deletes cached token first."""
    if force_new:
        try:
            revoke_active_token()
        except Exception:
            pass
    analytics_service.clear_cache()
    uploader = YouTubeUploader()
    uploader.authenticate(silent_only=False)
    # Warm caches after auth
    try:
        analytics_service.clear_cache()
        channel = analytics_service.get_channel_info(force_refresh=True)
        videos = analytics_service.get_channel_videos(max_results=40, force_refresh=True)
        summary = analytics_service.get_analytics_summary(force_refresh=False)
        if channel.get("connected"):
            refresh_channel_memory(channel, videos, summary, source="oauth")
    except Exception as e:
        print(f"Post-auth cache warm failed: {e}")


@app.get("/api/auth/status")
async def auth_status_endpoint():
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
async def auth_connect_endpoint(background_tasks: BackgroundTasks):
    """Attach / connect the current Google account (uses existing token if valid)."""
    background_tasks.add_task(_run_oauth_auth, False)
    return {
        "success": True,
        "message": "Opening Google sign-in. Complete OAuth, then click Refresh on this page.",
    }


@app.post("/api/auth/switch")
async def auth_switch_endpoint(background_tasks: BackgroundTasks):
    """Switch YouTube account: clears token and forces new consent."""
    background_tasks.add_task(_run_oauth_auth, True)
    return {
        "success": True,
        "message": "Switching account — complete Google sign-in for the new channel, then Refresh.",
    }


@app.post("/api/auth/disconnect")
async def auth_disconnect_endpoint():
    """Detach channel: remove OAuth token and clear analytics/memory caches."""
    removed = token_path().is_file()
    try:
        revoke_active_token()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not remove token: {e}")
    analytics_service.clear_cache()
    analytics_service.channel_handle = ""
    analytics_service._bound_channel_id = ""
    return {
        "success": True,
        "removed_token": removed,
        "message": "YouTube account detached. Connect again to attach a channel.",
    }


@app.post("/api/auth/reauth")
async def trigger_reauth_endpoint(background_tasks: BackgroundTasks):
    """Legacy alias — same as connect."""
    background_tasks.add_task(_run_oauth_auth, False)
    return {
        "success": True,
        "message": "OAuth authentication launched in your default browser. Complete Google sign-in and refresh this page."
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("portal.server:app", host="127.0.0.1", port=8000, reload=True)
