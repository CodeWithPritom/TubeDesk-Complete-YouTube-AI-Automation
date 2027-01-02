"""Per-video resumable pipeline checkpoint manager for TubeDesk v0.8.0.

Stores atomic stage completion records inside ``pipeline_state.json`` keyed by
the source video's fingerprint (``size + mtime_ns + name``) so cancelled or
interrupted long videos / heavy batch queues resume from the exact failed step
without re-running Whisper or burning duplicate Cloud credits.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

PIPELINE_STAGES = (
    "audio_analyze",
    "transcribe",
    "topic_segment",
    "seo_mapreduce",
    "thumbnail",
    "intro_merge",
    "done",
)


def compute_video_fingerprint(video_path: str) -> Dict[str, Any]:
    p = Path(video_path)
    try:
        st = p.stat()
        return {
            "name": p.name,
            "size": int(st.st_size),
            "mtime_ns": int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))),
        }
    except OSError:
        return {"name": p.name, "size": 0, "mtime_ns": 0}


def _safe_stem(name: str) -> str:
    from core.path_guard import is_windows_reserved_name

    digest = hashlib.sha256(str(name or "").encode("utf-8")).hexdigest()[:8]
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).stem).strip("._")
    clean = clean or "video"
    if is_windows_reserved_name(clean):
        clean = f"video_{clean}"
    return f"{clean[:71]}_{digest}"


def checkpoint_path_for_video(video_path: str) -> Path:
    vp = Path(video_path)
    return vp.parent / ".tubedesk_checkpoints" / f"{_safe_stem(vp.name)}.pipeline_state.json"


class JobCheckpoint:
    """Atomic JSON checkpoint store for a single video job."""

    def __init__(self, video_path: str, *, state_path: Optional[Path] = None):
        self.video_path = str(video_path)
        self.fingerprint = compute_video_fingerprint(video_path)
        self.path = Path(state_path) if state_path is not None else checkpoint_path_for_video(video_path)
        self.state: Dict[str, Any] = self._empty_state()
        self.load()

    def _empty_state(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "fingerprint": self.fingerprint,
            "stages": {},
            "updated_at": "",
        }

    def load(self) -> Dict[str, Any]:
        if not self.path.is_file():
            self.state = self._empty_state()
            return self.state
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self.state = self._empty_state()
            return self.state
        if not isinstance(loaded, dict):
            self.state = self._empty_state()
            return self.state
        saved_fp = loaded.get("fingerprint") or {}
        if (
            saved_fp.get("size") != self.fingerprint.get("size")
            or saved_fp.get("mtime_ns") != self.fingerprint.get("mtime_ns")
            or saved_fp.get("name") != self.fingerprint.get("name")
        ):
            # Source video changed on disk — invalidate old checkpoint safely
            self.state = self._empty_state()
            return self.state
        self.state = loaded
        self.state.setdefault("stages", {})
        return self.state

    def _save_atomic(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.state["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        tmp = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp.write_text(json.dumps(self.state, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    def is_stage_done(self, stage: str) -> bool:
        entry = (self.state.get("stages") or {}).get(stage)
        return isinstance(entry, dict) and entry.get("status") == "done"

    def get_stage_data(self, stage: str, default: Any = None) -> Any:
        entry = (self.state.get("stages") or {}).get(stage)
        if isinstance(entry, dict) and entry.get("status") == "done":
            return entry.get("data", default)
        return default

    def mark_stage_done(self, stage: str, data: Any = None) -> None:
        self.state.setdefault("stages", {})[stage] = {
            "status": "done",
            "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data": data if data is not None else {},
        }
        self._save_atomic()

    def reset(self) -> None:
        self.state = self._empty_state()
        try:
            if self.path.is_file():
                self.path.unlink()
        except OSError:
            pass

    def sync_to_bundle(self, bundle_dir: Path | str) -> Path:
        """Write a copy of ``pipeline_state.json`` inside the final organized video bundle."""
        dest = Path(bundle_dir) / "pipeline_state.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp.write_text(json.dumps(self.state, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, dest)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        return dest
