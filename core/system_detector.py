"""Non-blocking system & dependency detector for TubeDesk Local AI Hub.

Strictly probes loopback services only (127.0.0.1) with short timeouts.
Never uses shell=True and never freezes the GUI thread.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict

import httpx

from core.ollama_client import (
    OLLAMA_BASE_URL,
    OLLAMA_DOWNLOAD_URL,
    find_ollama_executable,
    is_running as ollama_is_running,
    list_installed_models as ollama_list_installed,
)

COMFYUI_URL = "http://127.0.0.1:8188"
SD_FORGE_URL = "http://127.0.0.1:7860"
CHROME_DOWNLOAD_URL = "https://www.google.com/chrome/"
COMFYUI_GUIDE_URL = "https://github.com/comfyanonymous/ComfyUI"


def find_system_browsers() -> Dict[str, str]:
    """Detect installed Google Chrome, Chromium, and Microsoft Edge paths across OSes."""
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        prog_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")

        chrome_candidates = [
            Path(prog) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(prog_x86) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
        edge_candidates = [
            Path(prog_x86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(prog) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ]
        chrome = next((str(p) for p in chrome_candidates if p and p.is_file()), "")
        edge = next((str(p) for p in edge_candidates if p and p.is_file()), "")
        return {"chrome": chrome, "edge": edge}

    if sys.platform == "darwin":
        chrome_candidates = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
        edge_candidates = [
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            Path.home() / "Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
        chrome = next((str(p) for p in chrome_candidates if p.is_file()), "") or (
            shutil.which("google-chrome") or shutil.which("chromium") or ""
        )
        edge = next((str(p) for p in edge_candidates if p.is_file()), "") or (
            shutil.which("microsoft-edge") or ""
        )
        return {"chrome": chrome, "edge": edge}

    chrome = (
        shutil.which("google-chrome")
        or shutil.which("google-chrome-stable")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
        or ""
    )
    edge = shutil.which("microsoft-edge") or shutil.which("microsoft-edge-stable") or ""
    return {"chrome": chrome, "edge": edge}


def _probe_loopback(url: str, *, timeout: float = 0.8) -> bool:
    try:
        resp = httpx.get(url, timeout=timeout)
        return resp.status_code < 500
    except Exception:
        return False


def detect_system_dependencies(*, include_hardware: bool = True) -> Dict[str, Any]:
    """Inspect FFmpeg, GPU/CUDA, Ollama, Browser Automation & Local Image engines."""
    # 1. FFmpeg
    ffmpeg_path = ""
    ffmpeg_hint = "FFmpeg not found"
    try:
        from core.video_editor import ffmpeg_install_hint, get_ffmpeg_path

        ffmpeg_path = get_ffmpeg_path() or ""
        ffmpeg_hint = ffmpeg_install_hint()
    except Exception:
        ffmpeg_path = ""
    ffmpeg_ok = bool(ffmpeg_path and Path(ffmpeg_path).exists())
    ffmpeg_info = {
        "installed": ffmpeg_ok,
        "path": ffmpeg_path,
        "status": "Ready" if ffmpeg_ok else "Missing",
        "detail": Path(ffmpeg_path).name if ffmpeg_ok else ffmpeg_hint,
    }

    # 2. GPU / CUDA
    gpu_info: Dict[str, Any] = {
        "available": False,
        "name": "CPU Mode",
        "vram_total_gb": 0.0,
        "vram_used_gb": 0.0,
        "ram_total_gb": 0.0,
        "ram_used_gb": 0.0,
        "cuda_usable": False,
        "status": "CPU Mode",
        "detail": "No NVIDIA GPU detected",
    }
    if include_hardware:
        try:
            from core.hardware_profiler import profile_hardware
            from core.system_monitor import get_system_stats

            hw = profile_hardware(force=False) or {}
            stats = get_system_stats() or {}
            gpu_stats = stats.get("gpu") or {}
            available = bool(gpu_stats.get("available") or hw.get("cuda_usable"))
            name = str(gpu_stats.get("name") or hw.get("gpu_name") or "CPU Mode")
            vram_total = float(gpu_stats.get("vram_total_gb") or hw.get("vram_total_gb") or 0.0)
            vram_used = float(gpu_stats.get("vram_used_gb") or 0.0)
            ram_total = float(stats.get("ram_total_gb") or 0.0)
            ram_used = float(stats.get("ram_used_gb") or 0.0)
            cuda_usable = bool(hw.get("cuda_usable"))
            cuda_dll_missing = bool(hw.get("cuda_dll_missing"))
            if cuda_dll_missing:
                g_status = "CPU Mode"
                g_detail = (
                    f"{name} ({vram_total:.1f} GB) — CUDA 12 DLLs not installed, using CPU"
                    if vram_total
                    else f"{name} — CUDA 12 DLLs not installed, using CPU"
                )
            elif available:
                g_status = "Ready (GPU)"
                g_detail = (
                    f"{name} · {vram_total:.1f} GB VRAM"
                    if vram_total
                    else "Running in GPU mode"
                )
            else:
                g_status = "CPU Mode"
                g_detail = "Running in CPU mode"
            gpu_info.update(
                {
                    "available": available,
                    "name": name if available else "CPU Mode",
                    "vram_total_gb": round(vram_total, 2),
                    "vram_used_gb": round(vram_used, 2),
                    "ram_total_gb": round(ram_total, 1),
                    "ram_used_gb": round(ram_used, 1),
                    "cuda_usable": cuda_usable,
                    "cuda_dll_missing": cuda_dll_missing,
                    "status": g_status,
                    "detail": g_detail,
                }
            )
        except Exception:
            pass

    # 3. Ollama (local LLM)
    ollama_exe = find_ollama_executable() or ""
    running, ver = ollama_is_running(OLLAMA_BASE_URL, timeout=0.6)
    installed_count = len(ollama_list_installed(OLLAMA_BASE_URL, timeout=1.2)) if running else 0
    if running:
        o_status = "Running"
        o_detail = f"v{ver} · {installed_count} model(s) on 127.0.0.1:11434"
    elif ollama_exe:
        o_status = "Stopped"
        o_detail = "Installed — click Start Ollama to enable local AI"
    else:
        o_status = "Not Installed"
        o_detail = "Optional — free offline 8B+ AI for SEO & scripts"
    ollama_info = {
        "installed": bool(ollama_exe or running),
        "running": running,
        "path": ollama_exe,
        "version": ver,
        "installed_models_count": installed_count,
        "status": o_status,
        "detail": o_detail,
        "download_url": OLLAMA_DOWNLOAD_URL,
    }

    # 4. Browser Automation (Chrome / Edge + Playwright driver)
    browsers = find_system_browsers()
    pw_ok = bool(importlib.util.find_spec("playwright"))
    has_browser = bool(browsers["chrome"] or browsers["edge"])
    browser_ready = has_browser and pw_ok
    if browsers["chrome"]:
        b_name = "Google Chrome"
    elif browsers["edge"]:
        b_name = "Microsoft Edge"
    else:
        b_name = "No Chrome/Edge found"
    if browser_ready:
        b_status = "Ready"
        b_detail = f"{b_name} + Playwright driver ready"
    elif has_browser and not pw_ok:
        b_status = "Driver Missing"
        b_detail = f"{b_name} found, Playwright driver not installed"
    else:
        b_status = "Browser Missing"
        b_detail = "Install Google Chrome for visible thumbnail automation"
    browser_info = {
        "chrome_path": browsers["chrome"],
        "edge_path": browsers["edge"],
        "playwright_installed": pw_ok,
        "ready": browser_ready,
        "status": b_status,
        "detail": b_detail,
        "download_url": CHROME_DOWNLOAD_URL,
    }

    # 5. Local Image Engines (ComfyUI / SD WebUI / Forge)
    comfy_up = _probe_loopback(f"{COMFYUI_URL}/system_stats", timeout=0.6)
    forge_up = _probe_loopback(f"{SD_FORGE_URL}/sdapi/v1/sd-models", timeout=0.6)
    if forge_up:
        active_img = "sd_forge"
        img_status = "Running"
        img_detail = "SD WebUI / Forge detected on 127.0.0.1:7860"
    elif comfy_up:
        active_img = "comfyui"
        img_status = "Running"
        img_detail = "ComfyUI detected on 127.0.0.1:8188"
    else:
        active_img = ""
        img_status = "Not Detected"
        img_detail = "Optional — start ComfyUI (8188) or SD Forge (7860)"
    local_img_info = {
        "comfyui_running": comfy_up,
        "comfyui_url": COMFYUI_URL,
        "sd_forge_running": forge_up,
        "sd_forge_url": SD_FORGE_URL,
        "active_backend": active_img,
        "status": img_status,
        "detail": img_detail,
        "guide_url": COMFYUI_GUIDE_URL,
    }

    return {
        "ffmpeg": ffmpeg_info,
        "gpu": gpu_info,
        "ollama": ollama_info,
        "browser": browser_info,
        "local_image": local_img_info,
    }
