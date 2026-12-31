"""
Frozen-safe path roots for TubeDesk.

Dev mode keeps both roots at the repo so existing relative paths stay unchanged.
Frozen PyInstaller builds read code/assets from the bundle and write user files
under ``%LOCALAPPDATA%\\TubeDesk``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Iterable

_REPO_ROOT = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Read-only app code, templates, and static assets."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return _REPO_ROOT


def user_data_root() -> Path:
    """Writable runtime files (settings, models, logs, OAuth, intro, character)."""
    override = (os.environ.get("TUBEDESK_USER_DATA_ROOT") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if is_frozen():
        if sys.platform == "win32":
            local = (os.environ.get("LOCALAPPDATA") or "").strip()
            if not local:
                local = str(Path.home() / "AppData" / "Local")
            return Path(local) / "TubeDesk"
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "TubeDesk"
        xdg = (os.environ.get("XDG_DATA_HOME") or "").strip()
        base = Path(xdg).expanduser() if xdg else (Path.home() / ".local" / "share")
        return base / "tubedesk"
    return _REPO_ROOT


def is_fresh_profile() -> bool:
    return (os.environ.get("TUBEDESK_FRESH_PROFILE") or "").strip().lower() in {"1", "true", "yes"}


def bundle_path(*parts: str) -> Path:
    return bundle_root().joinpath(*parts)


def user_data_path(*parts: str) -> Path:
    return user_data_root().joinpath(*parts)


def ensure_user_data_dirs(extra: Iterable[str] = ()) -> Path:
    root = user_data_root()
    for rel in ("data", "data/models", "logs", "character", "intro", "channels", *extra):
        (root / rel).mkdir(parents=True, exist_ok=True)
    if is_frozen():
        env_path = root / ".env"
        example = bundle_root() / ".env.example"
        if not env_path.exists() and example.is_file():
            try:
                env_path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
            except OSError:
                pass
    return root


def open_user_data_folder() -> None:
    from core.win_process import open_local_path

    root = ensure_user_data_dirs()
    open_local_path(root)


# Import-time aliases used across the app. Call bundle_root()/user_data_root()
# in tests after patching sys.frozen / LOCALAPPDATA.
BUNDLE_ROOT = bundle_root()
USER_DATA_ROOT = user_data_root()
