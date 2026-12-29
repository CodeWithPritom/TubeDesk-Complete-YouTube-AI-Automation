"""1-Click TubeDesk Cloud browser login via ephemeral 127.0.0.1 loopback callback.

Pure Python (no PyQt6 import). Never puts raw td_live_ API keys in browser URLs:
the browser receives only a single-use 120-second encrypted handoff `code`, which
this module redeems directly via POST <cloud_url>/api/auth/desktop-redeem.
"""

from __future__ import annotations

import hmac
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Callable, Dict, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from config import EXECUTION_MODE_CLOUD, TUBEDESK_CLOUD_URL
from core.user_settings import load_user_settings, save_user_settings

_SUCCESS_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>TubeDesk Connected</title></head>
<body style="background:#1d1d1d;color:#f5f5f5;font-family:'Segoe UI',sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="background:#262626;border:1px solid #3e3e3e;border-radius:10px;padding:28px 32px;max-width:420px;text-align:center;">
    <div style="color:#2d9d78;font-size:28px;font-weight:700;margin-bottom:8px;">Connected!</div>
    <p style="color:#b1b1b1;margin:0;line-height:1.5;">You can close this tab and return to TubeDesk Desktop.</p>
  </div>
</body></html>"""

_ERROR_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>TubeDesk Sign-In Error</title></head>
<body style="background:#1d1d1d;color:#f5f5f5;font-family:'Segoe UI',sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="background:#262626;border:1px solid #e34850;border-radius:10px;padding:28px 32px;max-width:420px;text-align:center;">
    <div style="color:#e34850;font-size:22px;font-weight:700;margin-bottom:8px;">Sign-In Did Not Finish</div>
    <p style="color:#b1b1b1;margin:0;line-height:1.5;">Please return to TubeDesk Desktop and try again.</p>
  </div>
</body></html>"""


class DesktopCloudAuthError(Exception):
    """Raised when browser sign-in fails, times out, or is cancelled."""


def _resolve_base_url(base_url: Optional[str]) -> str:
    raw = str(
        base_url
        or load_user_settings().get("tubedesk_cloud_url")
        or TUBEDESK_CLOUD_URL
        or "https://tubedesk-cloud.vercel.app"
    ).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme == "http" and (parsed.hostname or "").lower() not in ("127.0.0.1", "localhost"):
        raise DesktopCloudAuthError("Cloud sign-in requires HTTPS (except on localhost).")
    if parsed.scheme not in ("http", "https"):
        raise DesktopCloudAuthError(f"Unsupported Cloud URL scheme: {parsed.scheme!r}")
    return raw


def start_desktop_cloud_login(
    *,
    base_url: Optional[str] = None,
    open_browser: bool = True,
    timeout_seconds: float = 180.0,
    check_cancel: Optional[Callable[[], bool]] = None,
    on_url_ready: Optional[Callable[[str], None]] = None,
    persist: bool = True,
) -> Dict[str, Any]:
    """Run ephemeral 127.0.0.1 callback server, redeem handoff code, and persist key."""
    clean_base = _resolve_base_url(base_url)
    expected_state = secrets.token_urlsafe(24)  # 32 URL-safe chars
    result_box: Dict[str, Any] = {}

    class _CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            got_code = str((qs.get("code") or [""])[0]).strip()
            got_state = str((qs.get("state") or [""])[0]).strip()
            got_err = str((qs.get("error") or [""])[0]).strip()

            if got_err:
                result_box["error"] = f"Sign-in cancelled or failed ({got_err})."
                body = _ERROR_HTML.encode("utf-8")
                self.send_response(400)
            elif not got_code or not got_state or not hmac.compare_digest(got_state, expected_state):
                result_box["error"] = "Login state mismatch or missing code."
                body = _ERROR_HTML.encode("utf-8")
                self.send_response(400)
            else:
                result_box["code"] = got_code
                result_box["state"] = got_state
                body = _SUCCESS_HTML.encode("utf-8")
                self.send_response(200)

            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
    server.timeout = 0.5
    port = int(server.server_address[1])
    auth_url = f"{clean_base}/desktop-auth?{urlencode({'port': port, 'state': expected_state})}"

    try:
        if on_url_ready:
            on_url_ready(auth_url)
        if open_browser:
            from core.net_guard import safe_open_url

            safe_open_url(auth_url)

        deadline = time.monotonic() + max(2.0, float(timeout_seconds))
        while time.monotonic() < deadline:
            if check_cancel and check_cancel():
                raise DesktopCloudAuthError("Browser sign-in cancelled.")
            server.handle_request()
            if "error" in result_box:
                raise DesktopCloudAuthError(result_box["error"])
            if "code" in result_box:
                break
        else:
            raise DesktopCloudAuthError("Browser sign-in timed out. Please try again.")
    finally:
        try:
            server.server_close()
        except Exception:
            pass

    code = str(result_box.get("code") or "")
    try:
        resp = httpx.post(
            f"{clean_base}/api/auth/desktop-redeem",
            json={"code": code, "state": expected_state},
            timeout=20.0,
        )
    except Exception as exc:
        raise DesktopCloudAuthError(f"Could not complete sign-in with TubeDesk Cloud: {exc}") from exc

    data = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        msg = str(data.get("message") or data.get("error") or f"HTTP {resp.status_code}")
        raise DesktopCloudAuthError(msg)

    api_key = str(data.get("api_key") or "").strip()
    if not api_key:
        raise DesktopCloudAuthError("Cloud returned no API key.")

    if persist:
        save_user_settings(
            execution_mode=EXECUTION_MODE_CLOUD,
            tubedesk_api_key=api_key,
            tubedesk_cloud_url=clean_base,
        )
    return {
        "api_key": api_key,
        "email": str(data.get("email") or ""),
        "plan": str(data.get("plan") or "trial"),
        "credits_remaining": data.get("credits_remaining"),
        "credits_limit": data.get("credits_limit"),
        "trial_active": bool(data.get("trial_active", False)),
        "trial_ends_at": data.get("trial_ends_at"),
    }
