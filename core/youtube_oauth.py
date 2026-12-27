"""
Three-mode YouTube connection helpers.

Mode 1 uses the TubeDesk Cloud OAuth broker and never ships GOOGLE_CLIENT_SECRET.
Mode 2 uses the creator's own client_secrets.json.
Mode 3 is handled by core/publish_pack.py (no login).
"""

from __future__ import annotations

import json
import secrets
import socket
import threading
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import parse_qs, urlparse

from core.channel_workspace import (
    load_token_payload,
    read_active_channel_id,
    save_meta,
    save_token_payload,
    secrets_path,
    set_active_channel,
)
from core.cloud_client import CloudAPIError, TubeDeskCloudClient
from core.user_settings import load_user_settings

LOOPBACK_TIMEOUT_SEC = 180


class CloudOAuthNotConfigured(Exception):
    """Cloud broker returned 503 cloud_youtube_oauth_not_configured."""


class CloudKeyMissing(Exception):
    """Mode 1 requires a TubeDesk Cloud API key."""


def _free_loopback_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    if port < 1024:
        raise RuntimeError("Could not allocate a loopback port.")
    return port


class _LoopbackState:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.params: Dict[str, str] = {}


def _make_handler(state: _LoopbackState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
            return

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            state.params = {k: (v[0] if v else "") for k, v in qs.items()}
            body = (
                b"<html><body style='font-family:Segoe UI;background:#1d1d1d;color:#f5f5f5'>"
                b"<h2>TubeDesk</h2><p>You can close this tab and return to the app.</p>"
                b"</body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            state.event.set()

    return Handler


def run_loopback_wait(port: int, timeout: float = LOOPBACK_TIMEOUT_SEC) -> Dict[str, str]:
    state = _LoopbackState()
    server = ThreadingHTTPServer(("127.0.0.1", port), _make_handler(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        finished = state.event.wait(timeout)
        if not finished:
            raise TimeoutError("YouTube sign-in timed out. Try Connect again.")
        return dict(state.params)
    finally:
        server.shutdown()
        server.server_close()


def human_oauth_error(code: str) -> str:
    key = (code or "").strip().lower()
    mapping = {
        "access_denied": "You cancelled Google sign-in. No channel was connected.",
        "no_youtube_channel": "This Google account has no YouTube channel yet. Create a channel on YouTube, then connect again.",
        "missing_code": "Google did not return an authorization code. Try Connect again.",
        "missing_refresh_token": "Google did not return a refresh token. Reconnect and approve offline access.",
        "oauth_failed": "YouTube authorization failed. Try again or use BYO OAuth / Publish Pack.",
    }
    return mapping.get(key, f"YouTube authorization failed ({code}).")


def validate_client_secrets(path: str) -> Dict[str, Any]:
    try:
        raw = Path(path).read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            "This file is not a valid Google OAuth JSON file. "
            "Download the JSON directly from Google Auth Platform → Clients."
        ) from exc
    if not isinstance(data, dict):
        raise ValueError(
            "Invalid Google OAuth JSON format. "
            "Download a Desktop app client JSON from Google Auth Platform → Clients."
        )
    installed = data.get("installed")
    if not isinstance(installed, dict) or not installed:
        if isinstance(data.get("web"), dict):
            raise ValueError(
                "This is a 'Web application' OAuth file. TubeDesk requires a 'Desktop app' client. "
                "Go to Google Auth Platform → Clients → Create client → pick Application type: "
                "Desktop app → Download JSON."
            )
        raise ValueError(
            "Missing 'installed' Desktop app credentials in this JSON file. "
            "Create a Desktop app OAuth client in Google Auth Platform and download its JSON."
        )
    client_id = str(installed.get("client_id") or "").strip()
    client_secret = str(installed.get("client_secret") or "").strip()
    if not client_id:
        raise ValueError(
            "This OAuth JSON is missing 'client_id' inside 'installed'. "
            "Re-download the Desktop app JSON from Google Auth Platform → Clients."
        )
    if not client_secret:
        raise ValueError(
            "This OAuth JSON is missing 'client_secret' inside 'installed'. "
            "Re-download the Desktop app JSON from Google Auth Platform → Clients."
        )
    return data


def import_client_secrets(src: str, dest: Path) -> Path:
    validate_client_secrets(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(Path(src).read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def cloud_key_configured() -> bool:
    settings = load_user_settings()
    return bool(str(settings.get("tubedesk_api_key") or "").strip())


def start_cloud_oauth(
    *,
    open_browser: bool = True,
    timeout: float = LOOPBACK_TIMEOUT_SEC,
    client: Optional[TubeDeskCloudClient] = None,
    browser_opener: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    if not cloud_key_configured() and client is None:
        raise CloudKeyMissing(
            "1-Click Connect needs a TubeDesk Cloud API key. "
            "Add a td_live_ key in Settings, or use BYO OAuth / Publish Pack."
        )
    port = _free_loopback_port()
    desktop_state = secrets.token_urlsafe(24)
    api = client or TubeDeskCloudClient()
    try:
        init = api.init_youtube_oauth(callback_port=port, state=desktop_state)
    except CloudAPIError as err:
        if err.status_code == 503 or err.code == "cloud_youtube_oauth_not_configured":
            raise CloudOAuthNotConfigured(
                "Cloud YouTube Connect is not configured on the server yet. "
                "Use BYO Google OAuth or Export Publish Pack instead."
            ) from err
        raise
    auth_url = str(init.get("auth_url") or "")
    if not auth_url:
        raise RuntimeError("Cloud OAuth init did not return auth_url.")
    if "td_live_" in auth_url:
        raise RuntimeError("Refusing to open an auth URL that contains an API key.")

    result_box: Dict[str, Any] = {}
    error_box: Dict[str, BaseException] = {}

    def _wait() -> None:
        try:
            result_box["params"] = run_loopback_wait(port, timeout=timeout)
        except BaseException as exc:  # noqa: BLE001
            error_box["err"] = exc

    waiter = threading.Thread(target=_wait, daemon=True)
    waiter.start()
    # Give the loopback server a moment to bind before opening the browser.
    time.sleep(0.15)
    if open_browser:
        opener = browser_opener or webbrowser.open
        opener(auth_url)
    waiter.join(timeout + 5)
    if "err" in error_box:
        raise error_box["err"]
    params = result_box.get("params") or {}
    if str(params.get("state") or "") != desktop_state:
        raise RuntimeError("OAuth state mismatch. Start Connect again.")
    if params.get("error"):
        raise RuntimeError(human_oauth_error(str(params.get("error"))))
    handoff = str(params.get("handoff") or "")
    if not handoff:
        raise RuntimeError("OAuth callback did not include a handoff.")
    redeemed = api.redeem_youtube_oauth(handoff)
    return persist_cloud_redeem(redeemed)


def persist_cloud_redeem(redeemed: Dict[str, Any]) -> Dict[str, Any]:
    channel = redeemed.get("channel") or {}
    channel_id = str(channel.get("id") or "").strip()
    if not channel_id:
        raise RuntimeError(human_oauth_error("no_youtube_channel"))
    expires_in = int(redeemed.get("expires_in") or 3600)
    expiry = datetime.now(timezone.utc) + timedelta(seconds=max(60, expires_in - 30))
    payload = {
        "token": redeemed.get("access_token"),
        "refresh_token": redeemed.get("refresh_token"),
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "",
        "client_secret": "",
        "scopes": str(redeemed.get("scope") or "").split(),
        "expiry": expiry.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "auth_mode": "cloud_oauth",
        "token_binding": str(redeemed.get("token_binding") or ""),
    }
    save_token_payload(payload, channel_id)
    meta = save_meta(
        {
            "channel_id": channel_id,
            "title": channel.get("title") or "",
            "handle": channel.get("custom_url") or channel.get("handle") or "",
            "thumbnail_url": channel.get("thumbnail") or "",
            "auth_mode": "cloud_oauth",
        }
    )
    set_active_channel(channel_id)
    return {"ok": True, "channel": meta, "auth_mode": "cloud_oauth"}


def persist_byo_credentials(creds_json: Dict[str, Any], channel: Dict[str, Any]) -> Dict[str, Any]:
    channel_id = str(channel.get("id") or "").strip()
    if not channel_id:
        raise RuntimeError(human_oauth_error("no_youtube_channel"))
    payload = dict(creds_json)
    payload["auth_mode"] = "byo_oauth"
    save_token_payload(payload, channel_id)
    meta = save_meta(
        {
            "channel_id": channel_id,
            "title": channel.get("title") or "",
            "handle": channel.get("custom_url") or channel.get("handle") or "",
            "thumbnail_url": channel.get("avatar") or channel.get("thumbnail") or "",
            "auth_mode": "byo_oauth",
        }
    )
    set_active_channel(channel_id)
    return {"ok": True, "channel": meta, "auth_mode": "byo_oauth"}


def revoke_active_token() -> None:
    payload = load_token_payload() or {}
    token = str(payload.get("refresh_token") or payload.get("token") or "")
    mode = str(payload.get("auth_mode") or "")
    if token and mode == "cloud_oauth":
        try:
            TubeDeskCloudClient().revoke_youtube_oauth(token, str(payload.get("token_binding") or ""))
        except Exception:
            pass
    elif token:
        try:
            import httpx

            httpx.post("https://oauth2.googleapis.com/revoke", data={"token": token}, timeout=15.0)
        except Exception:
            pass
    from core.channel_workspace import delete_token

    delete_token()


try:
    from google.oauth2.credentials import Credentials
except ImportError:  # pragma: no cover
    Credentials = object  # type: ignore


class CloudBrokerCredentials(Credentials):  # type: ignore[misc]
    """google.oauth2 Credentials that refresh through TubeDesk Cloud, not a local client secret."""

    def __init__(self, *args: Any, persist_channel_id: str = "", **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._persist_channel_id = persist_channel_id

    def refresh(self, request) -> None:  # noqa: ANN001
        refresh_token = self.refresh_token
        if not refresh_token:
            raise RuntimeError("Cloud OAuth refresh token is missing. Reconnect YouTube.")
        payload = load_token_payload(self._persist_channel_id or None) or {}
        binding = str(payload.get("token_binding") or "")
        if not binding:
            raise RuntimeError("Cloud OAuth token binding is missing. Reconnect YouTube.")
        data = TubeDeskCloudClient().refresh_youtube_oauth(refresh_token, binding)
        self.token = str(data.get("access_token") or "")
        expires_in = int(data.get("expires_in") or 3600)
        self.expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=max(60, expires_in - 30))
        payload.update(
            {
                "token": self.token,
                "refresh_token": refresh_token,
                "expiry": self.expiry.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "auth_mode": "cloud_oauth",
                "token_binding": binding,
            }
        )
        save_token_payload(payload, self._persist_channel_id or None)


def resolve_client_secrets(explicit: Optional[str] = None) -> str:
    if explicit and Path(explicit).is_file():
        return explicit
    workspace_secrets = secrets_path()
    if workspace_secrets.is_file():
        return str(workspace_secrets)
    from config import find_client_secrets_file

    return find_client_secrets_file()


def start_byo_oauth(secrets_file: Optional[str] = None) -> Dict[str, Any]:
    """Mode 2: creator-owned Google OAuth client. Stores token.dpapi in the channel workspace."""
    from config import YOUTUBE_SCOPES
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    src = resolve_client_secrets(secrets_file)
    if not Path(src).is_file():
        raise FileNotFoundError(
            "BYO OAuth needs your client_secrets.json from Google Cloud Console."
        )
    validate_client_secrets(src)
    dest = secrets_path()
    if Path(src).resolve() != dest.resolve():
        import_client_secrets(src, dest)
    flow = InstalledAppFlow.from_client_secrets_file(str(dest if dest.is_file() else src), scopes=YOUTUBE_SCOPES)
    creds = flow.run_local_server(host="127.0.0.1", port=0, prompt="consent")
    service = build("youtube", "v3", credentials=creds)
    response = service.channels().list(part="snippet", mine=True).execute()
    items = response.get("items") or []
    if not items:
        raise RuntimeError(human_oauth_error("no_youtube_channel"))
    item = items[0]
    snippet = item.get("snippet") or {}
    creds_json = json.loads(creds.to_json())
    return persist_byo_credentials(
        creds_json,
        {
            "id": item.get("id") or "",
            "title": snippet.get("title") or "",
            "custom_url": snippet.get("customUrl") or "",
            "avatar": ((snippet.get("thumbnails") or {}).get("default") or {}).get("url") or "",
        },
    )


def credentials_from_payload(payload: Dict[str, Any], channel_id: str = ""):
    scopes = payload.get("scopes") or None
    mode = str(payload.get("auth_mode") or "")
    if mode == "cloud_oauth":
        creds = CloudBrokerCredentials(
            token=payload.get("token"),
            refresh_token=payload.get("refresh_token"),
            token_uri=payload.get("token_uri") or "https://oauth2.googleapis.com/token",
            client_id=payload.get("client_id") or "tubedesk-cloud-broker",
            client_secret=payload.get("client_secret") or "unused",
            scopes=scopes,
            persist_channel_id=channel_id or read_active_channel_id(),
        )
        raw_exp = payload.get("expiry")
        if raw_exp:
            try:
                creds.expiry = datetime.fromisoformat(str(raw_exp).replace("Z", "+00:00")).replace(tzinfo=None)
            except Exception:
                pass
        return creds
    from google.oauth2.credentials import Credentials as GoogleCredentials

    info = {k: v for k, v in payload.items() if k != "auth_mode"}
    return GoogleCredentials.from_authorized_user_info(info, scopes)
