"""Thread-safe runtime registry for loaded local Whisper transcriber instances."""

from __future__ import annotations

import gc
import threading
from typing import Any, Dict, List, Optional

_LOCK = threading.Lock()
_LOADED_TRANSCRIBERS: Dict[int, Any] = {}


def register_transcriber(transcriber: Any) -> None:
    if transcriber is None:
        return
    with _LOCK:
        _LOADED_TRANSCRIBERS[id(transcriber)] = transcriber


def unregister_transcriber(transcriber: Any) -> None:
    if transcriber is None:
        return
    with _LOCK:
        _LOADED_TRANSCRIBERS.pop(id(transcriber), None)


def list_loaded_whisper_models() -> List[Dict[str, Any]]:
    """Return metadata for currently loaded in-memory Whisper models."""
    with _LOCK:
        items = list(_LOADED_TRANSCRIBERS.values())
    out: List[Dict[str, Any]] = []
    for t in items:
        if getattr(t, "model", None) is None:
            continue
        out.append(
            {
                "name": str(getattr(t, "model_size", "whisper")),
                "engine": "Whisper",
                "device": str(getattr(t, "device", "cpu")).upper(),
                "compute_type": str(getattr(t, "compute_type", "")),
            }
        )
    return out


def unload_whisper_model(model_size: Optional[str] = None) -> int:
    """Unload one (or all) loaded Whisper transcribers and reclaim VRAM/RAM."""
    with _LOCK:
        targets = [
            (key, t)
            for key, t in list(_LOADED_TRANSCRIBERS.items())
            if model_size is None or str(getattr(t, "model_size", "")) == str(model_size)
        ]
        for key, _ in targets:
            _LOADED_TRANSCRIBERS.pop(key, None)

    count = 0
    for _, t in targets:
        try:
            if hasattr(t, "unload"):
                t.unload()
            count += 1
        except Exception:
            pass
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass
    return count
