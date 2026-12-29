"""Transparent, privacy-first anonymous product telemetry for TubeDesk.

- Opt-out toggle persisted in `user_settings.json` (`telemetry_enabled`).
- Uses a purely random UUIDv4 `install_id` (never derived from hardware/MAC/user).
- Strictly forbids PII, video titles, transcripts, channel names, file paths, or secrets.
- Batches and flushes asynchronously on a daemon thread; fails silently when offline.
"""

from __future__ import annotations

import json
import os
import platform
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import httpx

from config import APP_VERSION, EXECUTION_MODE_CLOUD, TUBEDESK_CLOUD_URL
from core.user_settings import load_user_settings, save_user_settings

ALLOWED_EVENT_TYPES = frozenset({"app_started", "tab_viewed", "funnel_step", "error_code"})
ALLOWED_OS_FAMILIES = frozenset({"windows", "macos", "linux", "other"})
ALLOWED_EXECUTION_MODES = frozenset({"cloud", "local", "byo", ""})
ALLOWED_TABS = frozenset({"queue", "seo", "publish", "models", "insights", "settings", ""})
ALLOWED_FUNNEL_STEPS = frozenset(
    {
        "video_added",
        "process_started",
        "process_completed",
        "process_failed",
        "seo_generated",
        "thumbnail_generated",
        "skill_run",
        "youtube_connected",
        "youtube_uploaded",
        "channel_dna_synced",
        "insights_opened",
        "competitor_spy_used",
        "update_prompted",
        "update_started",
        "",
    }
)

_SAFE_CODE_RE = re.compile(r"^[A-Za-z0-9_.\-]{0,64}$")
_UUID4_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)


def _os_family() -> str:
    sys_name = platform.system().lower()
    if "windows" in sys_name:
        return "windows"
    if "darwin" in sys_name or "mac" in sys_name:
        return "macos"
    if "linux" in sys_name:
        return "linux"
    return "other"


def _execution_mode_label(settings: Dict[str, Any]) -> str:
    raw = str(settings.get("execution_mode") or "").strip().lower()
    if raw == EXECUTION_MODE_CLOUD:
        return "cloud"
    if str(settings.get("ai_provider") or "").strip().lower() == "ollama":
        return "local"
    return "byo"


def _sanitize_code(raw: str) -> str:
    val = str(raw or "").strip()
    if not val or len(val) > 64:
        return ""
    if any(ch in val for ch in ("@", "/", "\\", ":")):
        return ""
    if not _SAFE_CODE_RE.match(val):
        return ""
    return val


def is_telemetry_enabled(settings: Optional[Dict[str, Any]] = None) -> bool:
    if os.environ.get("TUBEDESK_DISABLE_TELEMETRY", "").strip() == "1":
        return False
    cfg = settings if settings is not None else load_user_settings()
    return bool(cfg.get("telemetry_enabled", True))


def get_or_create_install_id(settings: Optional[Dict[str, Any]] = None) -> str:
    cfg = settings if settings is not None else load_user_settings()
    current = str(cfg.get("install_id") or "").strip()
    if _UUID4_RE.match(current):
        return current
    new_id = str(uuid.uuid4())
    try:
        save_user_settings(install_id=new_id)
    except Exception:
        pass
    return new_id


def build_event_payload(
    event_type: str,
    *,
    app_version: str = APP_VERSION,
    execution_mode: str = "",
    tab: str = "",
    step: str = "",
    error_code: str = "",
    component: str = "",
    os_family: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    """Build a strictly allowlisted zero-PII event dict (or None if invalid)."""
    if event_type not in ALLOWED_EVENT_TYPES:
        return None
    clean_os = os_family if os_family in ALLOWED_OS_FAMILIES else _os_family()
    clean_mode = execution_mode if execution_mode in ALLOWED_EXECUTION_MODES else ""
    clean_tab = tab if tab in ALLOWED_TABS else ""
    clean_step = step if step in ALLOWED_FUNNEL_STEPS else ""
    clean_ver = str(app_version or APP_VERSION).strip().lstrip("vV")[:24] or APP_VERSION

    ev: Dict[str, str] = {
        "event_type": event_type,
        "app_version": clean_ver,
        "os_family": clean_os,
        "execution_mode": clean_mode,
        "tab": clean_tab,
        "step": clean_step,
        "error_code": _sanitize_code(error_code),
        "component": _sanitize_code(component),
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return ev


class TelemetryClient:
    """Thread-safe non-blocking batched anonymous telemetry sender."""

    def __init__(
        self,
        *,
        batch_size: int = 8,
        post_fn: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ):
        self._lock = threading.Lock()
        self._queue: List[Dict[str, str]] = []
        self._batch_size = max(1, int(batch_size))
        self._post_fn = post_fn

    def track(
        self,
        event_type: str,
        *,
        tab: str = "",
        step: str = "",
        error_code: str = "",
        component: str = "",
        execution_mode: str = "",
        flush_now: bool = False,
    ) -> bool:
        try:
            settings = load_user_settings()
        except Exception:
            return False
        if not is_telemetry_enabled(settings):
            with self._lock:
                self._queue.clear()
            return False

        ev = build_event_payload(
            event_type,
            execution_mode=execution_mode or _execution_mode_label(settings),
            tab=tab,
            step=step,
            error_code=error_code,
            component=component,
        )
        if ev is None:
            return False

        should_flush = flush_now
        with self._lock:
            self._queue.append(ev)
            if len(self._queue) >= self._batch_size:
                should_flush = True
        if should_flush:
            self.flush_async()
        return True

    def pending_events(self) -> List[Dict[str, str]]:
        with self._lock:
            return list(self._queue)

    def flush_sync(self) -> int:
        try:
            settings = load_user_settings()
        except Exception:
            return 0
        if not is_telemetry_enabled(settings):
            with self._lock:
                self._queue.clear()
            return 0

        with self._lock:
            if not self._queue:
                return 0
            batch = self._queue[:30]
            del self._queue[:30]

        install_id = get_or_create_install_id(settings)
        cloud_base = str(settings.get("tubedesk_cloud_url") or TUBEDESK_CLOUD_URL).rstrip("/")
        url = f"{cloud_base}/api/v1/telemetry"
        payload = {"install_id": install_id, "events": batch}

        try:
            if self._post_fn is not None:
                self._post_fn(url, payload)
            else:
                with httpx.Client(timeout=4.0) as client:
                    client.post(
                        url,
                        content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                        headers={"Content-Type": "application/json; charset=utf-8"},
                    )
            return len(batch)
        except Exception:
            return 0

    def flush_async(self) -> None:
        thread = threading.Thread(target=self.flush_sync, daemon=True)
        thread.start()


_default_client = TelemetryClient()


def track_event(
    event_type: str,
    *,
    tab: str = "",
    step: str = "",
    error_code: str = "",
    component: str = "",
    execution_mode: str = "",
    flush_now: bool = False,
) -> bool:
    return _default_client.track(
        event_type,
        tab=tab,
        step=step,
        error_code=error_code,
        component=component,
        execution_mode=execution_mode,
        flush_now=flush_now,
    )


def flush_telemetry(*, sync: bool = False) -> None:
    if sync:
        _default_client.flush_sync()
    else:
        _default_client.flush_async()
