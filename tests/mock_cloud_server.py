"""
Local mock TubeDesk Cloud API for desktop hybrid-mode tests.

Mirrors the public Next.js /api/v1 contract consumed by core/cloud_client.py:
  - Authorization: Bearer td_live_…
  - X-TubeDesk-Job header (optional job_title attribution)
  - Error JSON: message, code, credits_remaining, upgrade_url
  - Enhanced GET /v1/account/status + GET /v1/usage (includes skill_slug)
  - GET /v1/skills + POST /v1/skills/run

Run:
  python -m tests.mock_cloud_server
  # listens on http://127.0.0.1:8765

Test keys:
  td_live_test_trial   — valid trial, starts with 100 credits
  td_live_test_expired — always HTTP 402
  vs_live_test_trial / vs_live_test_expired — temporary legacy fallbacks
  anything else        — HTTP 401
"""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = 8765
EXPIRED_KEYS = {"td_live_test_expired", "vs_live_test_expired"}
UPGRADE_URL = "https://tubedesk.app/pricing"
MAX_AUDIO_BYTES = int(4.2 * 1024 * 1024)
_TRANSCRIBE_CALLS: List[Dict] = []
_SKILL_CALLS: List[Dict] = []
_OAUTH_INITS: List[Dict] = []
_OAUTH_SESSIONS: Dict[str, Dict] = {}
_OAUTH_HANDOFFS: Dict[str, Dict] = {}
_OAUTH_REFRESHES: List[str] = []
_DESKTOP_AUTH_CODES: Dict[str, Dict] = {}

MOCK_SKILLS = [
    {
        "slug": "viral-seo-pack",
        "name": "Viral SEO Pack",
        "category": "seo",
        "description": "High-CTR YouTube title, description, tags, chapters, and thumbnail prompt.",
        "credit_cost": 2,
        "version": 1,
    },
    {
        "slug": "retention-hook-doctor",
        "name": "Retention Hook Doctor",
        "category": "retention",
        "description": "Diagnose the first 30 seconds and rewrite a stronger cold open.",
        "credit_cost": 2,
        "version": 1,
    },
    {
        "slug": "shorts-clip-finder",
        "name": "Shorts Clip Finder",
        "category": "repurpose",
        "description": "Find short-form moments with timestamps and captions.",
        "credit_cost": 3,
        "version": 1,
    },
]


def _normalize_path(path: str) -> str:
    if path.startswith("/api/v1"):
        return "/v1" + path[len("/api/v1") :]
    return path

# In-memory account ledger (per-key credits)
_ACCOUNTS: Dict[str, Dict] = {}
_USAGE: List[Dict] = []


def _default_trial() -> Dict:
    return {
        "plan": "trial",
        "trial_active": True,
        "trial_ends_at": "2099-01-01T00:00:00Z",
        "credits_remaining": 100,
        "credits_limit": 100,
        "owner": {"name": "Mock User", "email": "mock@tubedesk.test"},
        "key": {
            "id": "key_trial",
            "label": "Desktop test key",
            "preview": "td_live_…trial",
            "credits_spent_by_this_key": 0,
            "last_used_at": None,
        },
        "total_credits_spent": 0,
        "pricing": {
            "transcribe_per_min": 1,
            "seo_per_video": 2,
            "thumbnail_per_image": 5,
        },
    }


def _default_expired() -> Dict:
    return {
        "plan": "trial",
        "trial_active": False,
        "trial_ends_at": "2020-01-01T00:00:00Z",
        "credits_remaining": 0,
        "credits_limit": 100,
        "owner": {"name": "Expired User", "email": "expired@tubedesk.test"},
        "key": {
            "id": "key_expired",
            "label": "Expired key",
            "preview": "td_live_…expired",
            "credits_spent_by_this_key": 100,
            "last_used_at": "2020-01-01T00:00:00Z",
        },
        "total_credits_spent": 100,
        "pricing": {
            "transcribe_per_min": 1,
            "seo_per_video": 2,
            "thumbnail_per_image": 5,
        },
    }


COSTS = {
    "transcribe": 10,
    "seo": 5,
    "thumbnail": 15,
    "skill": 2,
}


def _build_jpeg() -> bytes:
    try:
        from io import BytesIO
        from PIL import Image

        img = Image.new("RGB", (320, 180), color=(20, 115, 230))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=85)
        return buf.getvalue()
    except Exception:
        return base64.b64decode(
            "/9j/4AAQSkZJRgABAQAAAQABAAD/2wCEAAkGBxISEhUSEhIVFhUVFRUVFRUVFRUWFxUYHSggGBol"
            "GxMVITEhJSkrLi4uFx8zODMtNygtLisBCgoKDg0OGxAQGy0lHyUtLS0tLS0tLS0tLS0tLS0tLS0t"
            "LS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLf/AABEIAAEAAQMBIgACEQEDEQH/xAAXAAADAQAA"
            "AAAAAAAAAAAAAAAAAQIDBP/EABQBAQAAAAAAAAAAAAAAAAAAAAD/2gAMAwEAAhEDEQA/AL+gA//Z"
        ) + (b"\xff" * 600)


_TINY_JPEG = _build_jpeg()


def reset_accounts() -> None:
    global _USAGE
    _ACCOUNTS.clear()
    _ACCOUNTS["td_live_test_trial"] = _default_trial()
    _ACCOUNTS["td_live_test_expired"] = _default_expired()
    _ACCOUNTS["vs_live_test_trial"] = _default_trial()
    _ACCOUNTS["vs_live_test_expired"] = _default_expired()
    _USAGE = []
    _TRANSCRIBE_CALLS.clear()
    _SKILL_CALLS.clear()
    _OAUTH_INITS.clear()
    _OAUTH_SESSIONS.clear()
    _OAUTH_HANDOFFS.clear()
    _OAUTH_REFRESHES.clear()


def _auth_key(handler: BaseHTTPRequestHandler) -> str:
    auth = handler.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _job_title(handler: BaseHTTPRequestHandler) -> str:
    return (
        handler.headers.get("X-TubeDesk-Job") or handler.headers.get("X-VidStudio-Job") or ""
    ).strip()[:200]


class MockCloudHandler(BaseHTTPRequestHandler):
    server_version = "TubeDeskMock/1.0"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _err(self, status: int, code: str, message: str, credits_remaining: int = 0) -> None:
        self._json(
            status,
            {
                "message": message,
                "code": code,
                "credits_remaining": credits_remaining,
                "upgrade_url": UPGRADE_URL,
            },
        )

    def _reject(self, key: str) -> bool:
        if key in EXPIRED_KEYS:
            self._err(402, "payment_required", "Trial expired or credits exhausted.", 0)
            return True
        if key not in _ACCOUNTS:
            self._err(401, "unauthorized", "Invalid or revoked API key.")
            return True
        acct = _ACCOUNTS[key]
        if int(acct.get("credits_remaining") or 0) <= 0:
            self._err(402, "payment_required", "No credits remaining.", 0)
            return True
        return False

    def _charge(
        self,
        key: str,
        action: str,
        job_title: str = "",
        *,
        skill_slug: str = "",
        cost: Optional[int] = None,
    ) -> Tuple[bool, int, int]:
        cost = int(cost if cost is not None else COSTS[action])
        acct = _ACCOUNTS[key]
        remaining = int(acct["credits_remaining"])
        if remaining < cost:
            return False, remaining, cost
        acct["credits_remaining"] = remaining - cost
        spent = int(acct.get("total_credits_spent") or 0) + cost
        acct["total_credits_spent"] = spent
        key_meta = acct.get("key") or {}
        key_meta["credits_spent_by_this_key"] = int(key_meta.get("credits_spent_by_this_key") or 0) + cost
        key_meta["last_used_at"] = "2099-01-01T12:00:00Z"
        acct["key"] = key_meta
        _USAGE.insert(
            0,
            {
                "id": f"evt_{len(_USAGE)+1}",
                "api_key_id": key_meta.get("id"),
                "api_key_label": key_meta.get("label"),
                "api_key_preview": key_meta.get("preview"),
                "action": action if action != "seo" else "seo",
                "job_title": job_title,
                "units": 1,
                "credits_charged": cost,
                "status": "settled",
                "skill_slug": skill_slug,
                "created_at": "2099-01-01T12:00:00Z",
            },
        )
        return True, acct["credits_remaining"], cost

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = _normalize_path(parsed.path)
        key = _auth_key(self)
        if path == "/v1/account/status":
            if key in EXPIRED_KEYS:
                self._err(402, "payment_required", "Trial expired.", 0)
                return
            if key not in _ACCOUNTS:
                self._err(401, "unauthorized", "Invalid or revoked API key.")
                return
            self._json(200, dict(_ACCOUNTS[key]))
            return
        if path == "/v1/usage":
            if self._reject(key):
                return
            qs = parse_qs(parsed.query)
            try:
                limit = max(1, min(100, int((qs.get("limit") or ["25"])[0])))
            except ValueError:
                limit = 25
            acct = _ACCOUNTS[key]
            key_meta = acct.get("key") or {}
            self._json(
                200,
                {
                    "events": _USAGE[:limit],
                    "key_breakdown": [
                        {
                            "id": key_meta.get("id"),
                            "label": key_meta.get("label"),
                            "preview": key_meta.get("preview"),
                            "status": "active",
                            "credits_spent": key_meta.get("credits_spent_by_this_key") or 0,
                            "last_used_at": key_meta.get("last_used_at"),
                        }
                    ],
                },
            )
            return
        if path == "/v1/skills":
            if self._reject(key):
                return
            acct = _ACCOUNTS[key]
            key_meta = acct.get("key") or {}
            owner = acct.get("owner") or {}
            self._json(
                200,
                {
                    "skills": list(MOCK_SKILLS),
                    "key": {"label": key_meta.get("label"), "preview": key_meta.get("preview")},
                    "owner": {"email": owner.get("email")},
                },
            )
            return
        if path == "/health" or path == "/v1/health":
            self._json(200, {"ok": True, "service": "tubedesk-cloud", "version": "0.1.0"})
            return
        if path == "/v1/youtube/oauth/start":
            qs = parse_qs(parsed.query)
            token = (qs.get("token") or [""])[0]
            session = _OAUTH_SESSIONS.get(token)
            if not session:
                self._err(400, "error", "Invalid OAuth session.")
                return
            handoff = f"mock-handoff-{token}"
            _OAUTH_HANDOFFS[handoff] = {
                "state": session["state"],
                "used": False,
            }
            location = (
                f"http://127.0.0.1:{session['port']}/callback"
                f"?handoff={handoff}&state={session['state']}"
            )
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()
            return
        self._err(404, "error", "Not found")

    def do_POST(self) -> None:
        path = _normalize_path(urlparse(self.path).path)
        key = _auth_key(self)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        job = _job_title(self)

        if path == "/api/auth/desktop-redeem":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._err(400, "invalid_code", "Invalid JSON.")
                return
            code = str(body.get("code") or "").strip()
            state = str(body.get("state") or "").strip()
            entry = _DESKTOP_AUTH_CODES.get(code)
            if not entry:
                self._err(400, "invalid_code", "Invalid desktop login code.")
                return
            if entry.get("used"):
                self._err(410, "code_used", "This desktop login code has already been used.")
                return
            if state and entry.get("state") != state:
                self._err(400, "state_mismatch", "Desktop login state mismatch.")
                return
            entry["used"] = True
            self._json(
                200,
                {
                    "api_key": entry.get("api_key", "td_live_test_trial"),
                    "email": entry.get("email", "mock@tubedesk.test"),
                    "plan": entry.get("plan", "trial"),
                    "credits_remaining": entry.get("credits_remaining", 100),
                    "credits_limit": entry.get("credits_limit", 100),
                    "trial_active": entry.get("trial_active", True),
                    "trial_ends_at": entry.get("trial_ends_at", "2099-01-01T00:00:00Z"),
                },
            )
            return

        if self._reject(key):
            return

        if path == "/v1/transcribe":
            if length > MAX_AUDIO_BYTES:
                self._err(
                    413,
                    "payload_too_large",
                    f"Audio exceeds 4.2 MB Vercel-safe limit ({length / 1024 / 1024:.2f} MB).",
                )
                return
            _TRANSCRIBE_CALLS.append(
                {
                    "job_title": job,
                    "bytes": length,
                    "chunk_index": raw.find(b"chunk_index"),
                }
            )
            ok, remaining, charged = self._charge(key, "transcribe", job)
            if not ok:
                self._err(402, "payment_required", "Insufficient credits.", remaining)
                return
            self._json(
                200,
                {
                    "text": "Mock cloud transcript about Python arrays.",
                    "timestamped_text": "00:00 - Mock cloud transcript about Python arrays.",
                    "segments": [
                        {
                            "start": 0.0,
                            "end": 3.0,
                            "text": "Mock cloud transcript about Python arrays.",
                            "timestamp": "00:00",
                        }
                    ],
                    "duration": 3.0,
                    "language": "en",
                    "credits_charged": charged,
                    "credits_remaining": remaining,
                },
            )
            return

        if path == "/v1/seo/generate":
            ok, remaining, charged = self._charge(key, "seo", job)
            if not ok:
                self._err(402, "payment_required", "Insufficient credits.", remaining)
                return
            self._json(
                200,
                {
                    "title": "Python Arrays Explained: Quick Guide",
                    "summary": "A short mock summary.",
                    "description": "📌 SUMMARY:\nMock description from TubeDesk Cloud.",
                    "tags": "python, arrays, tutorial",
                    "thumbnail_prompt": "Bold text PYTHON ARRAYS, 16:9",
                    "category_suggestion": "Education",
                    "credits_charged": charged,
                    "credits_remaining": remaining,
                },
            )
            return

        if path == "/v1/skills/run":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body = {}
            if not isinstance(body, dict):
                body = {}
            slug = str(body.get("skill_slug") or "").strip()
            if not slug:
                self._err(400, "error", "skill_slug is required.")
                return
            skill = next((s for s in MOCK_SKILLS if s["slug"] == slug), None)
            if not skill:
                self._err(404, "error", "Skill is not available.")
                return
            job_title = job or str(body.get("job_title") or "")[:200]
            _SKILL_CALLS.append(
                {
                    "skill_slug": slug,
                    "job_title": job_title,
                    "header_job": job,
                    "transcript": body.get("transcript") or "",
                    "channel_memory": body.get("channel_memory") or {},
                }
            )
            ok, remaining, charged = self._charge(
                key,
                "skill",
                job_title,
                skill_slug=slug,
                cost=int(skill.get("credit_cost") or 2),
            )
            if not ok:
                self._err(402, "payment_required", "Insufficient credits.", remaining)
                return
            acct = _ACCOUNTS[key]
            key_meta = acct.get("key") or {}
            owner = acct.get("owner") or {}
            self._json(
                200,
                {
                    "ok": True,
                    "skill_slug": slug,
                    "result": {
                        "diagnosis": "Mock hook is too slow.",
                        "rewritten_hook": "Stop scrolling — arrays in 20 seconds.",
                        "pattern_interrupts": ["Show the bug", "Reveal the fix"],
                        "on_screen_text": ["ARRAYS"],
                    },
                    "credits_charged": charged,
                    "credits_remaining": remaining,
                    "key": {"label": key_meta.get("label"), "preview": key_meta.get("preview")},
                    "owner": {"email": owner.get("email")},
                },
            )
            return

        if path == "/v1/youtube/oauth/init":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body = {}
            port = int(body.get("callback_port") or 0)
            state = str(body.get("state") or "")
            if port < 1024 or port > 65535 or not (8 <= len(state) <= 256):
                self._err(400, "error", "callback_port and state are required.")
                return
            if "desktop_state" in body and "state" not in body:
                self._err(400, "error", "Use contract field state.")
                return
            token = f"mock-{state}"
            _OAUTH_SESSIONS[token] = {"port": port, "state": state, "key": key}
            _OAUTH_INITS.append({"callback_port": port, "state": state, "body": body})
            host = self.headers.get("Host") or "127.0.0.1:8765"
            self._json(
                200,
                {
                    "ok": True,
                    "auth_url": f"http://{host}/api/v1/youtube/oauth/start?token={token}",
                },
            )
            return

        if path == "/v1/youtube/oauth/redeem":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body = {}
            handoff = str(body.get("handoff") or "")
            record = _OAUTH_HANDOFFS.get(handoff)
            if not record or record.get("used"):
                self._err(409, "error", "This YouTube handoff was already redeemed.")
                return
            record["used"] = True
            self._json(
                200,
                {
                    "ok": True,
                    "channel": {
                        "id": "UC_MOCK_CHANNEL",
                        "title": "Mock Channel",
                        "custom_url": "@mockchannel",
                        "thumbnail": "",
                    },
                    "access_token": "mock-access-token",
                    "refresh_token": "mock-refresh-token",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                    "scope": "https://www.googleapis.com/auth/youtube.upload",
                    "state": record.get("state"),
                    "token_binding": "mock-token-binding",
                },
            )
            return

        if path == "/v1/youtube/oauth/refresh":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body = {}
            refresh_token = str(body.get("refresh_token") or "")
            binding = str(body.get("token_binding") or "")
            if not refresh_token:
                self._err(400, "error", "refresh_token is required.")
                return
            if binding != "mock-token-binding":
                self._err(403, "error", "YouTube token binding is invalid. Reconnect YouTube.")
                return
            _OAUTH_REFRESHES.append(refresh_token)
            self._json(200, {"ok": True, "access_token": "mock-access-refreshed", "expires_in": 3599})
            return

        if path == "/v1/youtube/oauth/revoke":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body = {}
            if str(body.get("token_binding") or "") != "mock-token-binding":
                self._err(403, "error", "YouTube token binding is invalid. Reconnect YouTube.")
                return
            self._json(200, {"ok": True})
            return

        if path == "/v1/channel/optimize-profile":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body = {}
            ok, remaining, charged = self._charge(key, "skill", job or "Channel DNA", skill_slug="channel-dna-optimizer", cost=2)
            if not ok:
                self._err(402, "payment_required", "Insufficient credits.", remaining)
                return
            name = str(body.get("channel_name") or "Your Channel").strip()
            niche = str(body.get("niche") or "Creator Content").strip()
            audience = str(body.get("target_audience") or f"Viewers interested in {niche}").strip()
            self._json(
                200,
                {
                    "ok": True,
                    "profile": {
                        "positioning": f"{name} helps {audience.lower()} get clear, actionable results in {niche}.",
                        "target_audience": audience,
                        "keyword_pillars": [niche, f"{niche} tips", f"{niche} guide"],
                        "hook_style": "Lead with the outcome in the first 8 seconds, then show the proof.",
                        "description_template": "Thanks for watching! Subscribe for new weekly videos.",
                    },
                    "credits_charged": charged,
                    "credits_remaining": remaining,
                },
            )
            return

        if path == "/v1/thumbnail/generate":
            ok, remaining, charged = self._charge(key, "thumbnail", job)
            if not ok:
                self._err(402, "payment_required", "Insufficient credits.", remaining)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("X-Credits-Remaining", str(remaining))
            self.send_header("X-Credits-Charged", str(charged))
            self.send_header("Content-Length", str(len(_TINY_JPEG)))
            self.end_headers()
            self.wfile.write(_TINY_JPEG)
            return

        self._err(404, "error", f"Unknown route {path}")


class MockCloudServer:
    def __init__(self, host: str = HOST, port: int = PORT):
        self.host = host
        self.port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> str:
        reset_accounts()
        self._httpd = ThreadingHTTPServer((self.host, self.port), MockCloudHandler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
        self._httpd = None
        self._thread = None


def main() -> None:
    server = MockCloudServer()
    url = server.start()
    print(f"Mock TubeDesk Cloud listening on {url}")
    print("Keys: td_live_test_trial | td_live_test_expired")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
