"""
Local faster-whisper model catalog, disk-safe downloads, and auto-config.

Downloads stream Hugging Face files in 256 KB chunks into ``data/models/<name>/``
without ``snapshot_download`` (cancel-friendly, no Windows symlink requirement).
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QThread, pyqtSignal

from config import MODELS_DIR
from core.hardware_profiler import disk_free_bytes, profile_hardware, recommend_local_profile
from core.user_settings import load_user_settings, save_user_settings
from core.path_guard import safe_child

_DEFAULT_MODELS_DIR = Path(MODELS_DIR)

CHUNK_SIZE = 256 * 1024
DISK_MARGIN = 1.25
REQUIRED_NAMES = {
    "config.json",
    "model.bin",
    "tokenizer.json",
    "preprocessor_config.json",
}
HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub"

MODEL_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "tiny",
        "repo_id": "Systran/faster-whisper-tiny",
        "size_mb": 75,
        "min_ram_gb": 2,
        "min_vram_gb": 1,
        "speed": "Fastest",
        "accuracy": "Basic (English-leaning)",
        "bangla": "Basic",
    },
    {
        "id": "base",
        "repo_id": "Systran/faster-whisper-base",
        "size_mb": 145,
        "min_ram_gb": 4,
        "min_vram_gb": 1,
        "speed": "Fast",
        "accuracy": "Fair (best for EN)",
        "bangla": "Fair",
    },
    {
        "id": "small",
        "repo_id": "Systran/faster-whisper-small",
        "size_mb": 484,
        "min_ram_gb": 6,
        "min_vram_gb": 2,
        "speed": "Balanced",
        "accuracy": "Good (EN/ES/FR/DE/PT)",
        "bangla": "Good",
    },
    {
        "id": "medium",
        "repo_id": "Systran/faster-whisper-medium",
        "size_mb": 1530,
        "min_ram_gb": 8,
        "min_vram_gb": 5,
        "speed": "Moderate",
        "accuracy": "Very good (multilingual)",
        "bangla": "Very good",
    },
    {
        "id": "large-v3-turbo",
        "repo_id": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "size_mb": 1620,
        "min_ram_gb": 8,
        "min_vram_gb": 6,
        "speed": "Fast for size",
        "accuracy": "Excellent (99+ langs)",
        "bangla": "Excellent",
    },
]


def catalog_by_id(model_id: str) -> Optional[Dict[str, Any]]:
    for item in MODEL_CATALOG:
        if item["id"] == model_id:
            return item
    return None


def get_models_dir() -> Path:
    """Return active Whisper models storage root (custom user folder if configured)."""
    if Path(MODELS_DIR) != _DEFAULT_MODELS_DIR:
        return Path(MODELS_DIR)
    try:
        custom = str(load_user_settings().get("models_dir") or "").strip()
    except Exception:
        custom = ""
    if custom:
        return Path(custom).expanduser().resolve()
    return Path(MODELS_DIR)


def set_custom_models_dir(folder: str | Path) -> Path:
    """Persist and ensure a custom Whisper models storage directory."""
    target = Path(str(folder or "")).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    save_user_settings(models_dir=str(target))
    return target


def reset_models_dir() -> Path:
    """Clear custom models_dir and revert to the default app models directory."""
    save_user_settings(models_dir="")
    return Path(MODELS_DIR)


def _is_complete_model_dir(folder: Path) -> bool:
    return folder.is_dir() and (folder / "model.bin").is_file() and (folder / "config.json").is_file()


def _find_existing_local_model_dir(model_id: str) -> Optional[Path]:
    """Scan active models_dir for direct, prefixed, or HF-snapshot Whisper model layouts."""
    item = catalog_by_id(model_id)
    if not item:
        return None
    root = get_models_dir()
    if not root.is_dir():
        return None
    direct_candidates = [
        safe_child(root, model_id),
        safe_child(root, f"faster-whisper-{model_id}"),
    ]
    for cand in direct_candidates:
        if _is_complete_model_dir(cand):
            return cand
    # Also detect Hugging Face hub snapshot layout inside a custom folder
    slug = "models--" + item["repo_id"].replace("/", "--")
    hf_root = root / slug
    if hf_root.is_dir():
        for model_bin in hf_root.rglob("model.bin"):
            if _is_complete_model_dir(model_bin.parent):
                return model_bin.parent
    return None


def local_model_dir(model_id: str) -> Path:
    if not catalog_by_id(model_id):
        raise ValueError(f"Unknown model id: {model_id}")
    return safe_child(get_models_dir(), model_id)


def local_model_ready(model_id: str) -> bool:
    return _find_existing_local_model_dir(model_id) is not None


def _hf_cache_ready(repo_id: str) -> bool:
    slug = "models--" + repo_id.replace("/", "--")
    root = HF_CACHE / slug
    if not root.exists():
        return False
    return any(root.rglob("model.bin"))


def model_is_installed(model_id: str) -> bool:
    item = catalog_by_id(model_id)
    if local_model_ready(model_id):
        return True
    if item and _hf_cache_ready(item["repo_id"]):
        return True
    return False


def installed_size_mb(model_id: str) -> float:
    folder = _find_existing_local_model_dir(model_id) or local_model_dir(model_id)
    if not folder.exists():
        return 0.0
    total = 0
    for path in folder.rglob("*"):
        if path.is_file() and not path.name.endswith(".part"):
            total += path.stat().st_size
    return round(total / (1024 * 1024), 1)


def resolve_whisper_model_path(model_id: str) -> str:
    """Prefer a complete local directory so WhisperModel skips HF download/symlinks."""
    found = _find_existing_local_model_dir(model_id)
    if found is not None:
        return str(found)
    return model_id


def required_download_bytes(model_id: str) -> int:
    item = catalog_by_id(model_id) or {"size_mb": 500}
    return int(float(item["size_mb"]) * 1024 * 1024 * DISK_MARGIN)


def ensure_disk_space(model_id: str, extra_bytes: int = 0) -> None:
    needed = max(required_download_bytes(model_id), int(extra_bytes * DISK_MARGIN) if extra_bytes else 0)
    models_root = get_models_dir()
    models_root.mkdir(parents=True, exist_ok=True)
    free = disk_free_bytes(models_root)
    if free < needed:
        need_mb = needed / (1024 * 1024)
        free_mb = free / (1024 * 1024)
        raise RuntimeError(
            f"Not enough disk space for '{model_id}'. "
            f"Need about {need_mb:.0f} MB free (size × 1.25), have {free_mb:.0f} MB."
        )


def _wanted_repo_file(name: str) -> bool:
    base = Path(name).name
    if base in REQUIRED_NAMES:
        return True
    if base.startswith("vocabulary."):
        return True
    return False


def _sibling_size(sibling: Any) -> int:
    size = getattr(sibling, "size", None)
    if size:
        return int(size)
    lfs = getattr(sibling, "lfs", None)
    if isinstance(lfs, dict):
        return int(lfs.get("size") or 0)
    if lfs is not None:
        return int(getattr(lfs, "size", 0) or 0)
    return 0


def list_required_repo_files(repo_id: str) -> List[Dict[str, Any]]:
    from huggingface_hub import HfApi

    info = HfApi().model_info(repo_id, files_metadata=True)
    files = []
    for sibling in info.siblings or []:
        name = getattr(sibling, "rfilename", "") or ""
        if not _wanted_repo_file(name):
            continue
        files.append({"name": Path(name).name, "rfilename": name, "size": _sibling_size(sibling)})
    if not any(f["name"] == "model.bin" for f in files):
        raise RuntimeError(f"Repository {repo_id} is missing model.bin")
    return files


def hf_file_url(repo_id: str, filename: str) -> str:
    from huggingface_hub import hf_hub_url

    return hf_hub_url(repo_id=repo_id, filename=filename)


def hf_download_headers() -> Dict[str, str]:
    headers = {"User-Agent": "TubeDesk-Desktop/0.4"}
    token = (os.getenv("HF_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def delete_local_model(model_id: str) -> None:
    folder = _find_existing_local_model_dir(model_id) or local_model_dir(model_id)
    if not folder.exists():
        return
    for path in sorted(folder.rglob("*"), reverse=True):
        try:
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError:
        pass


def apply_recommended_settings(specs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    snapshot = specs or profile_hardware()
    rec = snapshot.get("recommendation") or recommend_local_profile(snapshot)
    save_user_settings(
        whisper_model=rec["whisper_model"],
        whisper_device=rec["device"],
        whisper_compute_type=rec["compute_type"],
    )
    return rec


class ModelDownloadWorker(QThread):
    """Byte-level Hugging Face download with cancel + disk-space preflight."""

    progress = pyqtSignal(float, float, float, float, float, str)
    # percent, downloaded_mb, total_mb, speed_mb_s, eta_sec, current_file
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(self, model_id: str, parent=None):
        super().__init__(parent)
        self.model_id = model_id
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        item = catalog_by_id(self.model_id)
        if not item:
            self.failed.emit(f"Unknown model '{self.model_id}'.")
            return
        try:
            ensure_disk_space(self.model_id)
        except Exception as e:
            self.failed.emit(str(e))
            return

        dest = local_model_dir(self.model_id)
        dest.mkdir(parents=True, exist_ok=True)
        part_files: List[Path] = []

        try:
            files = list_required_repo_files(item["repo_id"])
            listed = sum(max(0, int(f["size"])) for f in files)
            if listed:
                ensure_disk_space(self.model_id, extra_bytes=listed)
            total_bytes = listed or int(item["size_mb"] * 1024 * 1024)
            downloaded = 0
            t0 = time.time()

            for meta in files:
                if self._cancel.is_set():
                    raise _Cancelled()
                filename = meta["name"]
                final_path = dest / filename
                part_path = dest / f"{filename}.part"
                part_files.append(part_path)
                if final_path.is_file() and (meta["size"] <= 0 or final_path.stat().st_size == meta["size"]):
                    downloaded += final_path.stat().st_size
                    continue

                url = hf_file_url(item["repo_id"], meta["rfilename"])
                self._stream_to_part(url, part_path, downloaded, total_bytes, t0, filename)
                downloaded = self._bytes_on_disk(dest, files)
                os.replace(part_path, final_path)

            if not local_model_ready(self.model_id):
                raise RuntimeError("Download finished but model.bin/config.json are missing.")
            self.progress.emit(
                100.0,
                downloaded / (1024 * 1024),
                total_bytes / (1024 * 1024),
                0.0,
                0.0,
                "",
            )
            self.finished_ok.emit(self.model_id)
        except _Cancelled:
            self._cleanup_parts(part_files)
            self.cancelled.emit()
        except Exception as e:
            self._cleanup_parts(part_files)
            self.failed.emit(str(e))

    def _stream_to_part(
        self,
        url: str,
        part_path: Path,
        already: int,
        total_bytes: int,
        t0: float,
        filename: str,
    ) -> None:
        import requests

        written = 0
        with requests.get(
            url,
            stream=True,
            timeout=(30, 60),
            headers=hf_download_headers(),
            allow_redirects=True,
        ) as resp:
            resp.raise_for_status()
            with open(part_path, "wb") as out:
                for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                    if self._cancel.is_set():
                        raise _Cancelled()
                    if not chunk:
                        continue
                    out.write(chunk)
                    written += len(chunk)
                    downloaded = already + written
                    elapsed = max(0.001, time.time() - t0)
                    speed = (downloaded / (1024 * 1024)) / elapsed
                    remain = max(0, total_bytes - downloaded)
                    eta = (remain / (1024 * 1024)) / speed if speed > 0 else 0.0
                    pct = min(99.9, (downloaded / max(total_bytes, 1)) * 100.0)
                    self.progress.emit(
                        pct,
                        downloaded / (1024 * 1024),
                        total_bytes / (1024 * 1024),
                        speed,
                        eta,
                        filename,
                    )
        if self._cancel.is_set():
            raise _Cancelled()

    @staticmethod
    def _bytes_on_disk(dest: Path, files: List[Dict[str, Any]]) -> int:
        total = 0
        for meta in files:
            final_path = dest / meta["name"]
            part_path = dest / f"{meta['name']}.part"
            if final_path.is_file():
                total += final_path.stat().st_size
            elif part_path.is_file():
                total += part_path.stat().st_size
        return total

    @staticmethod
    def _cleanup_parts(paths: List[Path]) -> None:
        for path in paths:
            try:
                if path.exists() and path.name.endswith(".part"):
                    path.unlink()
            except OSError:
                pass


class _Cancelled(Exception):
    pass
