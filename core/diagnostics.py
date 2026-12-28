"""Anonymized technical diagnostics collector for TubeDesk bug reports.

Strictly strips API keys, tokens, emails, and user home/profile paths so
submitted diagnostics never leak personal identity or secrets.
"""

from __future__ import annotations

import json
import platform
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import APP_VERSION, EXECUTION_MODE_CLOUD
from core.app_paths import is_frozen, user_data_root
from core.log_redact import redact_secrets

MAX_DIAGNOSTICS_BYTES = 14 * 1024

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_WIN_USER_RE = re.compile(r"(?i)([A-Za-z]:\\Users\\)[^\\/\s\"']+")
_MAC_USER_RE = re.compile(r"(/Users/)[^/\s\"']+")
_LINUX_USER_RE = re.compile(r"(/home/)[^/\s\"']+")
_BEARER_RE = re.compile(r"(?i)(\bbearer\s+)[^\s,;\"']+")


def sanitize_diagnostics_text(text: str) -> str:
    """Redact secrets, emails, and local user profile directory names."""
    value = redact_secrets(str(text or ""))
    value = _BEARER_RE.sub(r"\1[redacted]", value)
    value = _EMAIL_RE.sub("[redacted-email]", value)
    try:
        home_str = str(Path.home())
        if home_str and len(home_str) >= 4:
            value = value.replace(home_str, "<user_home>")
            value = value.replace(home_str.replace("\\", "/"), "<user_home>")
    except Exception:
        pass
    value = _WIN_USER_RE.sub(r"\1<user>", value)
    value = _MAC_USER_RE.sub(r"\1<user>", value)
    value = _LINUX_USER_RE.sub(r"\1<user>", value)
    return value


def _hardware_summary() -> str:
    try:
        from core.system_monitor import get_system_stats

        stats = get_system_stats() or {}
        gpu = stats.get("gpu") or {}
        gpu_part = f"GPU:{gpu.get('name', 'CUDA')}" if gpu.get("available") else "GPU:none"
        vram = gpu.get("vram_total_mb")
        if vram:
            gpu_part += f" ({round(float(vram) / 1024, 1)}GB VRAM)"
        ram_used = stats.get("ram_used_gb")
        ram_total = stats.get("ram_total_gb")
        ram_part = f"RAM:{ram_used}/{ram_total}GB" if ram_total else "RAM:unknown"
        return sanitize_diagnostics_text(f"{gpu_part} | {ram_part}")[:160]
    except Exception:
        return "unavailable"


def _read_redacted_log_tail(root: Optional[Path] = None, max_lines: int = 30) -> List[str]:
    base = Path(root) if root is not None else user_data_root()
    candidates = [base / "logs" / "tubedesk.log"]
    for path in candidates:
        if path.is_file():
            try:
                raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                tail = raw_lines[-max(1, min(50, int(max_lines))):]
                return [sanitize_diagnostics_text(line)[:300] for line in tail]
            except OSError:
                return []
    return []


def collect_diagnostics(
    win: Any = None,
    *,
    root: Optional[Path] = None,
    max_log_lines: int = 30,
) -> Dict[str, Any]:
    """Collect a compact, strictly anonymized diagnostics dictionary."""
    from core.channel_dna import load_channel_dna
    from core.user_settings import load_user_settings

    settings: Dict[str, Any] = {}
    try:
        settings = load_user_settings()
    except Exception:
        settings = {}

    raw_mode = str(settings.get("execution_mode") or "local_byok").strip().lower()
    if raw_mode == EXECUTION_MODE_CLOUD:
        exec_mode = "cloud"
    elif str(settings.get("ai_provider") or "").strip().lower() == "ollama":
        exec_mode = "local"
    else:
        exec_mode = "byo"

    dna_lang = "Auto-Detect"
    intro_enabled = False
    try:
        info = load_channel_dna(root=root)
        dna = info.get("dna") or {}
        dna_lang = str(dna.get("primary_language") or "Auto-Detect")
        intro_enabled = bool(info.get("auto_attach_intro", False))
    except Exception:
        pass

    youtube_connected = False
    if win is not None:
        try:
            yt = getattr(win, "youtube_uploader", None)
            if yt is not None and getattr(yt, "service", None) is not None:
                youtube_connected = True
            else:
                from core.channel_workspace import load_token_payload

                youtube_connected = load_token_payload() is not None
        except Exception:
            youtube_connected = False
    else:
        try:
            from core.channel_workspace import load_token_payload

            youtube_connected = load_token_payload() is not None
        except Exception:
            youtube_connected = False

    active_tab = "unknown"
    if win is not None:
        active_tab = str(getattr(win, "active_workspace", "queue") or "queue")

    payload: Dict[str, Any] = {
        "app_version": str(APP_VERSION),
        "os_platform": sanitize_diagnostics_text(f"{platform.system()} {platform.release()} ({platform.machine()})"),
        "python_frozen": bool(is_frozen()),
        "gpu_vram_ram_summary": _hardware_summary(),
        "execution_mode": exec_mode,
        "active_tab": active_tab[:32],
        "whisper_model": str(settings.get("whisper_model") or "medium")[:40],
        "channel_primary_language": dna_lang[:64],
        "youtube_connected": bool(youtube_connected),
        "intro_enabled": bool(intro_enabled),
        "recent_logs": _read_redacted_log_tail(root=root, max_lines=max_log_lines),
    }

    encoded = json.dumps(payload)
    if len(encoded) > MAX_DIAGNOSTICS_BYTES:
        payload["recent_logs"] = payload["recent_logs"][-12:]
    return payload
