"""First-class local Ollama client (strictly bound to loopback 127.0.0.1 / localhost).

Never connects to remote hosts. Never uses shell=True. All subprocess calls use
``windows_no_window_kwargs()``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from core.win_process import windows_no_window_kwargs

OLLAMA_BASE_URL = "http://127.0.0.1:11434"
OLLAMA_DOWNLOAD_URL = "https://ollama.com/download"
_ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

CURATED_OLLAMA_MODELS: List[Dict[str, Any]] = [
    {
        "name": "llama3.1:8b",
        "size_gb": 4.9,
        "min_vram_gb": 6.0,
        "best_for": "Fast all-round SEO & scripts (8 core languages)",
        "badge": "All-Round 8B",
    },
    {
        "name": "qwen2.5:7b",
        "size_gb": 4.7,
        "min_vram_gb": 6.0,
        "best_for": "Best for 29+ languages & structured JSON SEO",
        "badge": "Multilingual 7B",
    },
    {
        "name": "qwen2.5:14b",
        "size_gb": 9.0,
        "min_vram_gb": 11.0,
        "best_for": "Pro 29+ language SEO & long transcripts",
        "badge": "Pro 14B",
    },
    {
        "name": "gemma3:12b",
        "size_gb": 8.1,
        "min_vram_gb": 10.0,
        "best_for": "140+ languages, viral titles & hooks",
        "badge": "Global 12B",
    },
]


def _validate_loopback_url(base_url: Optional[str]) -> str:
    raw = str(base_url or OLLAMA_BASE_URL).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported Ollama URL scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_HOSTS:
        raise ValueError(
            f"Ollama URL must stay strictly on loopback (127.0.0.1/localhost), got {host!r}."
        )
    return raw


def hardware_fit_badge(size_gb: float, vram_gb: float, ram_gb: float) -> str:
    """Estimate how well an Ollama model fits this PC's VRAM and RAM."""
    if vram_gb >= size_gb + 1.0:
        return "Fits GPU"
    if vram_gb >= 4.0 and (vram_gb + ram_gb * 0.5) >= size_gb:
        return "GPU + RAM Split"
    if ram_gb >= size_gb + 4.0:
        return "CPU Mode (Slower)"
    return "Tight Memory"


def find_ollama_executable() -> Optional[str]:
    """Locate the local Ollama executable across Windows, macOS, and Linux."""
    found = shutil.which("ollama")
    if found:
        return found
    if os.name == "nt":
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("PROGRAMFILES", "")) / "Ollama" / "ollama.exe",
        ]
    else:
        candidates = [
            Path("/opt/homebrew/bin/ollama"),
            Path("/usr/local/bin/ollama"),
            Path("/usr/bin/ollama"),
            Path("/Applications/Ollama.app/Contents/Resources/ollama"),
        ]
    for path in candidates:
        if path and path.is_file():
            return str(path)
    return None


def is_running(base_url: str = OLLAMA_BASE_URL, *, timeout: float = 1.0) -> Tuple[bool, str]:
    """Return (running, version_string) from GET /api/version."""
    url = _validate_loopback_url(base_url)
    try:
        resp = httpx.get(f"{url}/api/version", timeout=timeout)
        if resp.status_code == 200:
            data = resp.json() if resp.content else {}
            return True, str(data.get("version") or "running")
        return False, ""
    except Exception:
        return False, ""


def start_ollama(base_url: str = OLLAMA_BASE_URL, *, wait_seconds: float = 5.0) -> Tuple[bool, str]:
    """Start local Ollama server detached if not already running."""
    url = _validate_loopback_url(base_url)
    running, ver = is_running(url, timeout=0.6)
    if running:
        return True, f"Ollama is already running (v{ver})."
    exe = find_ollama_executable()
    if not exe:
        return False, "Ollama is not installed on this PC. Download it from ollama.com/download."
    try:
        kwargs = windows_no_window_kwargs()
        if os.name == "nt":
            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP so server survives cleanly
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | 0x00000008 | 0x00000200
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(
            [exe, "serve"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **kwargs,
        )
    except Exception as exc:
        return False, f"Could not start Ollama: {exc}"

    deadline = time.monotonic() + max(0.5, float(wait_seconds))
    while time.monotonic() < deadline:
        running, ver = is_running(url, timeout=0.6)
        if running:
            return True, f"Ollama started (v{ver})."
        time.sleep(0.35)
    return False, "Ollama launch timed out. Check if another process is blocking port 11434."


def stop_ollama(base_url: str = OLLAMA_BASE_URL) -> Tuple[bool, str]:
    """Unload active models and stop local Ollama server processes cleanly."""
    url = _validate_loopback_url(base_url)
    unloaded = 0
    running, _ = is_running(url, timeout=0.6)
    if running:
        unloaded = unload_all_models(base_url=url)

    killed = 0
    try:
        import psutil

        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = str(proc.info.get("name") or "").lower()
                if name in ("ollama.exe", "ollama", "ollama app.exe"):
                    proc.terminate()
                    killed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        if killed:
            time.sleep(0.4)
    except Exception as exc:
        return False, f"Unloaded {unloaded} model(s), but could not stop Ollama process: {exc}"

    if killed:
        return True, f"Stopped Ollama server (unloaded {unloaded} model(s))."
    if running:
        return True, f"Unloaded {unloaded} model(s)."
    return True, "Ollama was not running."


def list_installed_models(
    base_url: str = OLLAMA_BASE_URL,
    *,
    timeout: float = 3.0,
) -> List[Dict[str, Any]]:
    """Return normalized list of pulled models from GET /api/tags."""
    url = _validate_loopback_url(base_url)
    try:
        resp = httpx.get(f"{url}/api/tags", timeout=timeout)
        if resp.status_code != 200:
            return []
        raw_models = resp.json().get("models") or []
    except Exception:
        return []

    out: List[Dict[str, Any]] = []
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        size_bytes = int(item.get("size") or 0)
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        out.append(
            {
                "name": str(item.get("name") or item.get("model") or "").strip(),
                "size_bytes": size_bytes,
                "size_gb": round(size_bytes / (1024 ** 3), 2) if size_bytes else 0.0,
                "modified_at": str(item.get("modified_at") or ""),
                "parameter_size": str(details.get("parameter_size") or ""),
            }
        )
    return [m for m in out if m["name"]]


def list_running_models(
    base_url: str = OLLAMA_BASE_URL,
    *,
    timeout: float = 2.0,
) -> List[Dict[str, Any]]:
    """Return currently loaded models and VRAM/RAM usage from GET /api/ps."""
    url = _validate_loopback_url(base_url)
    try:
        resp = httpx.get(f"{url}/api/ps", timeout=timeout)
        if resp.status_code != 200:
            return []
        raw_models = resp.json().get("models") or []
    except Exception:
        return []

    out: List[Dict[str, Any]] = []
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        size_bytes = int(item.get("size") or 0)
        vram_bytes = int(item.get("size_vram") or 0)
        out.append(
            {
                "name": str(item.get("name") or item.get("model") or "").strip(),
                "size_bytes": size_bytes,
                "size_vram_bytes": vram_bytes,
                "size_gb": round(size_bytes / (1024 ** 3), 2) if size_bytes else 0.0,
                "vram_gb": round(vram_bytes / (1024 ** 3), 2) if vram_bytes else 0.0,
                "expires_at": str(item.get("expires_at") or ""),
            }
        )
    return [m for m in out if m["name"]]


def pull_model(
    model: str,
    *,
    base_url: str = OLLAMA_BASE_URL,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    check_cancel: Optional[Callable[[], bool]] = None,
    timeout: float = 600.0,
) -> Tuple[bool, str]:
    """Stream NDJSON pull progress from POST /api/pull with cancellation support."""
    clean_model = str(model or "").strip()
    if not clean_model:
        return False, "Model name is required."
    url = _validate_loopback_url(base_url)
    try:
        with httpx.stream(
            "POST",
            f"{url}/api/pull",
            json={"name": clean_model, "stream": True},
            timeout=timeout,
        ) as resp:
            if resp.status_code >= 400:
                body = resp.read().decode("utf-8", errors="ignore")[:200]
                return False, f"Ollama pull failed (HTTP {resp.status_code}): {body}"
            last_pct = 0
            for line in resp.iter_lines():
                if check_cancel and check_cancel():
                    return False, "Download cancelled."
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("error"):
                    return False, str(event["error"])
                status = str(event.get("status") or "Downloading…")
                total = int(event.get("total") or 0)
                completed = int(event.get("completed") or 0)
                if total > 0:
                    last_pct = min(99, int((completed / total) * 100))
                    done_gb = completed / (1024 ** 3)
                    total_gb = total / (1024 ** 3)
                    label = f"{status} ({done_gb:.2f} / {total_gb:.2f} GB)"
                elif status.lower() == "success":
                    last_pct = 100
                    label = f"{clean_model} ready!"
                else:
                    label = status
                if progress_cb:
                    progress_cb(last_pct, label)
            if progress_cb:
                progress_cb(100, f"{clean_model} downloaded and ready.")
            return True, f"{clean_model} downloaded and ready."
    except Exception as exc:
        return False, f"Could not download {clean_model}: {exc}"


def delete_model(
    model: str,
    *,
    base_url: str = OLLAMA_BASE_URL,
    timeout: float = 30.0,
) -> Tuple[bool, str]:
    """Delete a pulled Ollama model via DELETE /api/delete."""
    clean_model = str(model or "").strip()
    if not clean_model:
        return False, "Model name is required."
    url = _validate_loopback_url(base_url)
    try:
        resp = httpx.request(
            "DELETE",
            f"{url}/api/delete",
            json={"name": clean_model},
            timeout=timeout,
        )
        if resp.status_code == 200:
            return True, f"Deleted {clean_model}."
        return False, f"Ollama delete failed (HTTP {resp.status_code}): {resp.text[:160]}"
    except Exception as exc:
        return False, f"Could not delete {clean_model}: {exc}"


def warm_up_model(
    model: str,
    *,
    keep_alive: str = "10m",
    base_url: str = OLLAMA_BASE_URL,
    timeout: float = 120.0,
) -> Tuple[bool, str]:
    """Preload a model into VRAM/RAM using POST /api/generate."""
    clean_model = str(model or "").strip()
    if not clean_model:
        return False, "Model name is required."
    url = _validate_loopback_url(base_url)
    try:
        resp = httpx.post(
            f"{url}/api/generate",
            json={"model": clean_model, "prompt": "", "stream": False, "keep_alive": keep_alive},
            timeout=timeout,
        )
        if resp.status_code == 200:
            return True, f"{clean_model} loaded into memory."
        return False, f"Could not load {clean_model} (HTTP {resp.status_code}): {resp.text[:160]}"
    except Exception as exc:
        return False, f"Could not load {clean_model}: {exc}"


def unload_model(
    model: str,
    *,
    base_url: str = OLLAMA_BASE_URL,
    timeout: float = 15.0,
) -> Tuple[bool, str]:
    """Immediately release VRAM/RAM for an Ollama model (keep_alive=0)."""
    clean_model = str(model or "").strip()
    if not clean_model:
        return False, "Model name is required."
    url = _validate_loopback_url(base_url)
    try:
        resp = httpx.post(
            f"{url}/api/generate",
            json={"model": clean_model, "prompt": "", "stream": False, "keep_alive": 0},
            timeout=timeout,
        )
        if resp.status_code == 200:
            return True, f"Unloaded {clean_model} from memory."
        return False, f"Could not unload {clean_model} (HTTP {resp.status_code})."
    except Exception as exc:
        return False, f"Could not unload {clean_model}: {exc}"


def unload_all_models(base_url: str = OLLAMA_BASE_URL) -> int:
    """Unload every currently running Ollama model and return count unloaded."""
    url = _validate_loopback_url(base_url)
    count = 0
    for model in list_running_models(base_url=url):
        ok, _ = unload_model(model["name"], base_url=url)
        if ok:
            count += 1
    return count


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
        raise ValueError("Ollama response did not contain valid JSON.")


def chat_json_ollama(
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.6,
    timeout: float = 120.0,
    base_url: str = OLLAMA_BASE_URL,
) -> Dict[str, Any]:
    """Call local Ollama /api/chat with format='json' and recover fenced JSON."""
    clean_model = str(model or "llama3.1:8b").strip()
    url = _validate_loopback_url(base_url)
    resp = httpx.post(
        f"{url}/api/chat",
        json={
            "model": clean_model,
            "stream": False,
            "format": "json",
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
        timeout=timeout,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Ollama error (HTTP {resp.status_code}): {resp.text[:240]}")
    data = resp.json() if resp.content else {}
    msg = data.get("message") if isinstance(data.get("message"), dict) else {}
    content = str(msg.get("content") or "")
    if not content:
        raise RuntimeError("Ollama returned an empty response.")
    return _extract_json_object(content)
