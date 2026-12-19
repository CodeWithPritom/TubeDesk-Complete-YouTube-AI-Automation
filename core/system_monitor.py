import shutil
import subprocess

import psutil

from core.win_process import windows_no_window_kwargs

_NVIDIA_SMI_MISSING = False


def _query_nvidia_smi() -> dict:
    """Live NVIDIA VRAM via nvidia-smi. Never imports torch."""
    global _NVIDIA_SMI_MISSING
    info = {
        "available": False,
        "name": "",
        "vram_used_gb": 0.0,
        "vram_total_gb": 0.0,
        "vram_pct": 0.0,
    }
    if _NVIDIA_SMI_MISSING:
        return info
    exe = shutil.which("nvidia-smi")
    if not exe:
        _NVIDIA_SMI_MISSING = True
        return info
    try:
        result = subprocess.run(
            [
                exe,
                "--query-gpu=name,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
            **windows_no_window_kwargs(),
        )
        line = (result.stdout or "").strip().splitlines()
        if result.returncode != 0 or not line:
            return info
        parts = [p.strip() for p in line[0].split(",")]
        if len(parts) < 3:
            return info
        used_mb = float(parts[1])
        total_mb = float(parts[2])
        used_gb = used_mb / 1024.0
        total_gb = total_mb / 1024.0
        info.update(
            {
                "available": True,
                "name": parts[0] or "NVIDIA GPU",
                "vram_used_gb": round(used_gb, 2),
                "vram_total_gb": round(total_gb, 2),
                "vram_pct": round((used_gb / total_gb) * 100.0, 1) if total_gb else 0.0,
            }
        )
        return info
    except FileNotFoundError:
        _NVIDIA_SMI_MISSING = True
        return info
    except Exception:
        return info


def parse_nvidia_smi_csv(line: str) -> dict:
    parts = [p.strip() for p in str(line or "").split(",")]
    if len(parts) < 3:
        return {"available": False, "name": "", "vram_used_gb": 0.0, "vram_total_gb": 0.0}
    used_gb = float(parts[1]) / 1024.0
    total_gb = float(parts[2]) / 1024.0
    return {
        "available": True,
        "name": parts[0],
        "vram_used_gb": round(used_gb, 2),
        "vram_total_gb": round(total_gb, 2),
        "memory_used_gb": round(used_gb, 2),
        "memory_total_gb": round(total_gb, 2),
    }


def get_system_stats() -> dict:
    """CPU, RAM, and NVIDIA VRAM. Safe on torch-free frozen builds."""
    cpu_pct = psutil.cpu_percent(interval=None)
    ram = psutil.virtual_memory()
    ram_used_gb = ram.used / (1024 ** 3)
    ram_total_gb = ram.total / (1024 ** 3)
    gpu = _query_nvidia_smi()
    gpu_info = {
        "available": bool(gpu.get("available")),
        "name": gpu.get("name") or "N/A",
        "vram_used_gb": float(gpu.get("vram_used_gb") or 0.0),
        "vram_total_gb": float(gpu.get("vram_total_gb") or 0.0),
        "memory_used_gb": float(gpu.get("vram_used_gb") or 0.0),
        "memory_total_gb": float(gpu.get("vram_total_gb") or 0.0),
        "vram_pct": float(gpu.get("vram_pct") or 0.0),
        "status_str": (
            f"{gpu.get('name')} | VRAM: {gpu.get('vram_used_gb'):.1f} / {gpu.get('vram_total_gb'):.1f} GB"
            if gpu.get("available")
            else "GPU: Not Detected (CPU Mode)"
        ),
    }
    return {
        "cpu_pct": round(cpu_pct, 1),
        "cpu_percent": round(cpu_pct, 1),
        "ram_used_gb": round(ram_used_gb, 1),
        "ram_total_gb": round(ram_total_gb, 1),
        "ram_pct": round(ram.percent, 1),
        "ram": {
            "used_gb": round(ram_used_gb, 1),
            "total_gb": round(ram_total_gb, 1),
        },
        "gpu": gpu_info,
    }
