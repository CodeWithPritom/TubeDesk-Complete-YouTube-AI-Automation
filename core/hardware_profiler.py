"""
Fast, cached PC hardware inspector for local Whisper recommendations.

All subprocess probes use CREATE_NO_WINDOW on Windows. Missing torch/CUDA
never raises to the caller.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import psutil

from config import BASE_DIR, MODELS_DIR
from core.win_process import windows_no_window_kwargs

_CACHE: Optional[Dict[str, Any]] = None


def _cpu_name() -> str:
    name = platform.processor() or ""
    if sys.platform == "win32":
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            )
            value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            winreg.CloseKey(key)
            if value:
                return str(value).strip()
        except Exception:
            pass
    return name.strip() or platform.machine() or "CPU"


def _nvidia_smi() -> Dict[str, Any]:
    info = {
        "name": "",
        "vram_total_gb": 0.0,
        "vram_free_gb": 0.0,
        "detected": False,
    }
    exe = shutil.which("nvidia-smi")
    if not exe:
        return info
    try:
        result = subprocess.run(
            [
                exe,
                "--query-gpu=name,memory.total,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
            **windows_no_window_kwargs(),
        )
        line = (result.stdout or "").strip().splitlines()
        if result.returncode != 0 or not line:
            return info
        parts = [p.strip() for p in line[0].split(",")]
        if len(parts) >= 3:
            info["name"] = parts[0]
            info["vram_total_gb"] = round(float(parts[1]) / 1024.0, 2)
            info["vram_free_gb"] = round(float(parts[2]) / 1024.0, 2)
            info["detected"] = True
    except Exception:
        return info
    return info


def _cuda_runtime() -> Dict[str, Any]:
    out = {
        "ctranslate2_cuda_devices": 0,
        "torch_cuda": False,
        "torch_name": "",
        "torch_vram_total_gb": 0.0,
    }
    try:
        import ctranslate2

        out["ctranslate2_cuda_devices"] = int(ctranslate2.get_cuda_device_count() or 0)
    except Exception:
        pass
    try:
        import torch

        if torch.cuda.is_available():
            out["torch_cuda"] = True
            out["torch_name"] = str(torch.cuda.get_device_name(0))
            props = torch.cuda.get_device_properties(0)
            out["torch_vram_total_gb"] = round(float(props.total_memory) / (1024 ** 3), 2)
    except Exception:
        pass
    return out


def _ffmpeg_ready() -> Dict[str, Any]:
    try:
        from core.video_editor import get_ffmpeg_path

        path = get_ffmpeg_path()
        return {"ready": bool(path), "path": path or ""}
    except Exception:
        return {"ready": False, "path": ""}


def profile_hardware(*, force: bool = False) -> Dict[str, Any]:
    """Return a cached hardware snapshot."""
    global _CACHE
    if _CACHE is not None and not force:
        return dict(_CACHE)

    vm = psutil.virtual_memory()
    models_drive = Path(MODELS_DIR)
    models_drive.mkdir(parents=True, exist_ok=True)
    disk = shutil.disk_usage(str(models_drive if models_drive.exists() else BASE_DIR))

    smi = _nvidia_smi()
    cuda = _cuda_runtime()
    ffmpeg = _ffmpeg_ready()

    cuda_usable = bool(cuda["ctranslate2_cuda_devices"] > 0 or cuda["torch_cuda"] or smi["detected"])
    # Transcription needs CTranslate2 CUDA when available; nvidia-smi alone is not enough.
    ctranslate_ok = cuda["ctranslate2_cuda_devices"] > 0
    if sys.platform == "win32" and (ctranslate_ok or smi["detected"]):
        try:
            from core.transcriber import ensure_cuda12_dlls_available

            cuda12_ok, cuda12_err = ensure_cuda12_dlls_available()
        except Exception as exc:
            cuda12_ok, cuda12_err = False, str(exc)
    else:
        cuda12_ok, cuda12_err = True, ""
    cuda_dll_missing = bool((ctranslate_ok or smi["detected"]) and not cuda12_ok)
    effective_cuda_usable = bool(ctranslate_ok and cuda12_ok)
    gpu_name = smi["name"] or cuda["torch_name"] or ("NVIDIA GPU" if cuda_usable else "")
    vram_total = smi["vram_total_gb"] or cuda["torch_vram_total_gb"]
    vram_free = smi["vram_free_gb"]

    logical_cores = psutil.cpu_count(logical=True) or 1
    try:
        from core.transcriber import recommended_whisper_cpu_threads

        cpu_threads_rec = recommended_whisper_cpu_threads(logical_cores)
    except Exception:
        cpu_threads_rec = max(1, logical_cores - 1) if logical_cores >= 2 else 1

    specs: Dict[str, Any] = {
        "cpu_name": _cpu_name(),
        "cpu_physical_cores": psutil.cpu_count(logical=False) or 1,
        "cpu_logical_cores": logical_cores,
        "cpu_threads_recommended": cpu_threads_rec,
        "platform_arch": platform.machine(),
        "ram_total_gb": round(vm.total / (1024 ** 3), 2),
        "ram_available_gb": round(vm.available / (1024 ** 3), 2),
        "gpu_name": gpu_name,
        "gpu_detected": bool(gpu_name or smi["detected"] or cuda_usable),
        "vram_total_gb": float(vram_total or 0.0),
        "vram_free_gb": float(vram_free or 0.0),
        "cuda_usable": effective_cuda_usable,
        "cuda_dll_missing": cuda_dll_missing,
        "cuda_dll_error": "" if cuda12_ok else cuda12_err,
        "ctranslate2_cuda_devices": cuda["ctranslate2_cuda_devices"],
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "ffmpeg_ready": bool(ffmpeg["ready"]),
        "ffmpeg_path": ffmpeg["path"],
        "models_dir": str(MODELS_DIR),
    }
    specs["recommendation"] = recommend_local_profile(specs)
    _CACHE = dict(specs)
    return dict(specs)


def recommend_local_profile(specs: Dict[str, Any]) -> Dict[str, Any]:
    """Map hardware specs to a local Whisper profile + optional Cloud hint."""
    cuda = bool(specs.get("cuda_usable"))
    vram = float(specs.get("vram_total_gb") or 0.0)
    ram = float(specs.get("ram_total_gb") or 0.0)
    cores = int(specs.get("cpu_physical_cores") or 1)

    profile: Dict[str, Any] = {
        "tier": "low_spec",
        "whisper_model": "base",
        "device": "cpu",
        "compute_type": "int8",
        "suggest_cloud": False,
        "reason": "",
        "chip": "",
    }

    if cuda and vram >= 8.0:
        profile.update(
            tier="optimal",
            whisper_model="large-v3-turbo",
            device="cuda",
            compute_type="float16",
            reason="CUDA GPU with 8 GB+ VRAM can run large-v3-turbo locally.",
        )
    elif cuda and vram >= 4.0:
        model = "medium" if vram >= 6.0 else "small"
        profile.update(
            tier="good",
            whisper_model=model,
            device="cuda",
            compute_type="int8_float16",
            reason=f"CUDA GPU with {vram:.1f} GB VRAM — {model} is the safe local fit.",
        )
    elif cuda and vram >= 2.0:
        profile.update(
            tier="moderate",
            whisper_model="small",
            device="cuda",
            compute_type="int8",
            reason="Entry CUDA GPU — small + int8 keeps VRAM in range.",
        )
    elif (not cuda) and sys.platform == "darwin" and str(specs.get("platform_arch") or platform.machine()).lower() in ("arm64", "aarch64") and ram >= 8.0:
        profile.update(
            tier="cpu_ok",
            whisper_model="small",
            device="cpu",
            compute_type="int8",
            reason="Apple Silicon detected — optimized multi-threaded CPU (int8) runs Whisper small smoothly.",
        )
    elif (not cuda) and ram >= 16.0 and cores >= 6:
        profile.update(
            tier="cpu_ok",
            whisper_model="small",
            device="cpu",
            compute_type="int8",
            reason="No usable CUDA, but this CPU/RAM can run Whisper small locally.",
        )
    else:
        model = "tiny" if ram <= 6.0 else "base"
        profile.update(
            tier="low_spec",
            whisper_model=model,
            device="cpu",
            compute_type="int8",
            suggest_cloud=True,
            reason=(
                "This PC has no usable CUDA and limited CPU/RAM, so local transcription "
                "will be slow. TubeDesk Cloud API can transcribe with a 3-day free trial "
                "and no model download. Local / BYOK still works if you prefer to stay offline."
            ),
        )

    gpu = specs.get("gpu_name") or "CPU"
    if profile["device"] == "cuda":
        profile["chip"] = (
            f"Auto-configured for {gpu} ({vram:.0f} GB) → CUDA · "
            f"{profile['compute_type']} · {profile['whisper_model']}"
        )
    elif bool(specs.get("cuda_dll_missing")):
        gpu_label = specs.get("gpu_name") or "NVIDIA GPU"
        profile["reason"] = (
            f"{gpu_label} detected, CUDA 12 DLLs (cublas64_12.dll) not installed — "
            f"using CPU ({profile['compute_type']}). "
            "Install NVIDIA CUDA 12 Toolkit to enable GPU acceleration."
        )
        profile["chip"] = (
            f"{gpu_label} detected, CUDA 12 DLLs not installed — "
            f"using CPU ({profile['compute_type']}) · {profile['whisper_model']}"
        )
    else:
        profile["chip"] = (
            f"Auto-configured for CPU · {cores} cores · {ram:.0f} GB RAM → "
            f"{profile['device']} · {profile['compute_type']} · {profile['whisper_model']}"
        )
    return profile


def disk_free_bytes(path: Optional[os.PathLike] = None) -> int:
    target = Path(path or MODELS_DIR)
    target.mkdir(parents=True, exist_ok=True)
    return int(shutil.disk_usage(str(target)).free)
