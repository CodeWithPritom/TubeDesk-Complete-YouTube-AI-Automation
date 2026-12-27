"""
Per-channel workspace isolation under USER_DATA_ROOT/channels/<channel_id>/.

Active channel is stored in data/active_channel.json and re-read on every call
so Desktop switches immediately affect SEO, upload, and the Insights portal.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.app_paths import user_data_root
from core.secret_store import migrate_plaintext_token, read_secret_json, write_secret_file
from core.path_guard import resolve_inside

LOCAL_WORKSPACE_ID = "local_workspace"
ACTIVE_FILE_NAME = "active_channel.json"
SUPPORTED_INTRO_EXTENSIONS = (".mp4", ".mov", ".mkv", ".webm")


def sanitize_channel_id(channel_id: str) -> str:
    raw = (channel_id or "").strip() or LOCAL_WORKSPACE_ID
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", raw)
    return cleaned or LOCAL_WORKSPACE_ID


def channels_root(root: Optional[Path] = None) -> Path:
    base = Path(root) if root else user_data_root()
    path = base / "channels"
    path.mkdir(parents=True, exist_ok=True)
    return path


def workspace_dir(channel_id: str, root: Optional[Path] = None) -> Path:
    root_dir = channels_root(root)
    path = resolve_inside(root_dir / sanitize_channel_id(channel_id), root_dir)
    path.mkdir(parents=True, exist_ok=True)
    (path / "intro").mkdir(parents=True, exist_ok=True)
    (path / "character").mkdir(parents=True, exist_ok=True)
    return path


def active_file(root: Optional[Path] = None) -> Path:
    base = Path(root) if root else user_data_root()
    data = base / "data"
    data.mkdir(parents=True, exist_ok=True)
    return data / ACTIVE_FILE_NAME


def read_active_channel_id(root: Optional[Path] = None) -> str:
    path = active_file(root)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cid = sanitize_channel_id(str(data.get("channel_id") or LOCAL_WORKSPACE_ID))
            return cid
        except Exception:
            pass
    return LOCAL_WORKSPACE_ID


def set_active_channel(channel_id: str, root: Optional[Path] = None) -> str:
    cid = sanitize_channel_id(channel_id)
    workspace_dir(cid, root)
    active_file(root).write_text(
        json.dumps({"channel_id": cid, "updated_at": _now()}, indent=2),
        encoding="utf-8",
    )
    return cid


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def meta_path(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return workspace_dir(channel_id or read_active_channel_id(root), root) / "channel_meta.json"


def token_path(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return workspace_dir(channel_id or read_active_channel_id(root), root) / "token.dpapi"


def secrets_path(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return workspace_dir(channel_id or read_active_channel_id(root), root) / "client_secrets.json"


def memory_path(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return workspace_dir(channel_id or read_active_channel_id(root), root) / "channel_memory.json"


def footer_path(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return workspace_dir(channel_id or read_active_channel_id(root), root) / "description_footer.txt"


def intro_dir(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return workspace_dir(channel_id or read_active_channel_id(root), root) / "intro"


def character_dir(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return workspace_dir(channel_id or read_active_channel_id(root), root) / "character"


def load_meta(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Dict[str, Any]:
    path = meta_path(channel_id, root)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    cid = sanitize_channel_id(channel_id or read_active_channel_id(root))
    return {
        "channel_id": cid,
        "title": "Local workspace" if cid == LOCAL_WORKSPACE_ID else "",
        "handle": "",
        "thumbnail_url": "",
        "auth_mode": "publish_pack" if cid == LOCAL_WORKSPACE_ID else "",
        "connected_at": "",
    }


def save_meta(meta: Dict[str, Any], root: Optional[Path] = None) -> Dict[str, Any]:
    cid = sanitize_channel_id(str(meta.get("channel_id") or LOCAL_WORKSPACE_ID))
    payload = {
        "channel_id": cid,
        "title": str(meta.get("title") or ""),
        "handle": str(meta.get("handle") or ""),
        "thumbnail_url": str(meta.get("thumbnail_url") or ""),
        "auth_mode": str(meta.get("auth_mode") or "publish_pack"),
        "connected_at": str(meta.get("connected_at") or _now()),
    }
    meta_path(cid, root).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def save_token_payload(payload: Dict[str, Any], channel_id: Optional[str] = None, root: Optional[Path] = None) -> Path:
    return write_secret_file(token_path(channel_id, root), payload)


def load_token_payload(channel_id: Optional[str] = None, root: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    path = token_path(channel_id, root)
    if not path.is_file():
        return None
    return read_secret_json(path)


def delete_token(channel_id: Optional[str] = None, root: Optional[Path] = None) -> None:
    path = token_path(channel_id, root)
    if path.is_file():
        path.unlink()


def workspace_display_name(meta: Optional[Dict[str, Any]] = None) -> str:
    data = meta or {}
    cid = sanitize_channel_id(str(data.get("channel_id") or LOCAL_WORKSPACE_ID))
    title = str(data.get("title") or "").strip()
    mode = str(data.get("auth_mode") or "")
    if cid == LOCAL_WORKSPACE_ID or mode == "publish_pack":
        return "My Local Workspace (Offline)"
    label = title or "YouTube channel"
    return f"{label} (YouTube)"


def remove_workspace(channel_id: str, root: Optional[Path] = None) -> str:
    cid = sanitize_channel_id(channel_id)
    if cid == LOCAL_WORKSPACE_ID:
        delete_token(cid, root)
        return LOCAL_WORKSPACE_ID
    folder = channels_root(root) / cid
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
    if read_active_channel_id(root) == cid:
        set_active_channel(LOCAL_WORKSPACE_ID, root)
    return read_active_channel_id(root)


def list_workspaces(root: Optional[Path] = None) -> List[Dict[str, Any]]:
    ensure_channel_workspaces(root)
    rows: List[Dict[str, Any]] = []
    for child in sorted(channels_root(root).iterdir()):
        if not child.is_dir():
            continue
        rows.append(load_meta(child.name, root))
    return rows


def _copy_file(src: Path, dest: Path) -> None:
    if not src.is_file() or dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _copy_tree_files(src_dir: Path, dest_dir: Path) -> None:
    if not src_dir.is_dir():
        return
    dest_dir.mkdir(parents=True, exist_ok=True)
    for item in src_dir.iterdir():
        if item.is_file() and not (dest_dir / item.name).exists():
            shutil.copy2(item, dest_dir / item.name)


def ensure_local_workspace(root: Optional[Path] = None) -> Path:
    path = workspace_dir(LOCAL_WORKSPACE_ID, root)
    meta = load_meta(LOCAL_WORKSPACE_ID, root)
    if not meta.get("title"):
        save_meta(
            {
                "channel_id": LOCAL_WORKSPACE_ID,
                "title": "Local workspace",
                "handle": "",
                "thumbnail_url": "",
                "auth_mode": "publish_pack",
                "connected_at": _now(),
            },
            root,
        )
    return path


def migrate_legacy_root(root: Optional[Path] = None) -> Optional[str]:
    """Move single-channel root files into a workspace without deleting until verified."""
    base = Path(root) if root else user_data_root()
    legacy_token = base / "youtube_token.json"
    legacy_memory = base / "data" / "channel_memory.json"
    legacy_footer = base / "data" / "description_footer.txt"
    legacy_intro = base / "intro"
    legacy_character = base / "character"

    channel_id = LOCAL_WORKSPACE_ID
    title = "Local workspace"
    handle = ""
    if legacy_memory.is_file():
        try:
            mem = json.loads(legacy_memory.read_text(encoding="utf-8"))
            channel_id = sanitize_channel_id(str((mem.get("channel") or {}).get("id") or "")) or LOCAL_WORKSPACE_ID
            title = str((mem.get("channel") or {}).get("title") or title)
            handle = str((mem.get("channel") or {}).get("handle") or "")
        except Exception:
            pass
    if channel_id == LOCAL_WORKSPACE_ID and legacy_token.is_file():
        channel_id = "migrated_legacy"

    dest_id = sanitize_channel_id(channel_id)
    workspace_dir(dest_id, root)

    if legacy_token.is_file():
        migrate_plaintext_token(legacy_token, token_path(dest_id, root))
        # Stamp auth_mode for BYO legacy tokens.
        payload = load_token_payload(dest_id, root) or {}
        if payload and not payload.get("auth_mode"):
            payload["auth_mode"] = "byo_oauth"
            save_token_payload(payload, dest_id, root)

    _copy_file(legacy_memory, memory_path(dest_id, root))
    _copy_file(legacy_footer, footer_path(dest_id, root))
    _copy_tree_files(legacy_intro, intro_dir(dest_id, root))
    _copy_tree_files(legacy_character, character_dir(dest_id, root))

    auth_mode = "byo_oauth" if token_path(dest_id, root).is_file() else "publish_pack"
    if dest_id == LOCAL_WORKSPACE_ID:
        auth_mode = "publish_pack"
    save_meta(
        {
            "channel_id": dest_id,
            "title": title if dest_id != LOCAL_WORKSPACE_ID else "Local workspace",
            "handle": handle,
            "thumbnail_url": "",
            "auth_mode": auth_mode,
            "connected_at": _now(),
        },
        root,
    )
    return dest_id


def ensure_channel_workspaces(root: Optional[Path] = None) -> str:
    ensure_local_workspace(root)
    base = Path(root) if root else user_data_root()
    active_path = active_file(root)
    intro_legacy = base / "intro"
    character_legacy = base / "character"
    needs_migrate = any(
        [
            (base / "youtube_token.json").is_file(),
            (base / "data" / "channel_memory.json").is_file(),
            (base / "data" / "description_footer.txt").is_file(),
            intro_legacy.is_dir() and any(intro_legacy.glob("*.mp4")),
            character_legacy.is_dir()
            and any(
                p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
                for p in character_legacy.iterdir()
            ),
        ]
    )
    migrated_id = None
    marker = channels_root(root) / ".migrated_legacy"
    if needs_migrate and not marker.exists():
        migrated_id = migrate_legacy_root(root)
        marker.write_text(migrated_id or LOCAL_WORKSPACE_ID, encoding="utf-8")
    if not active_path.is_file():
        set_active_channel(migrated_id or LOCAL_WORKSPACE_ID, root)
    return read_active_channel_id(root)


def get_description_footer(root: Optional[Path] = None) -> str:
    import os

    env_footer = os.getenv("YOUTUBE_DESCRIPTION_FOOTER")
    if env_footer is not None:
        return env_footer.replace("\\n", "\n")
    path = footer_path(None, root)
    if path.is_file():
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return ""
    # Legacy single-channel footer (kept after migration copies it into the workspace).
    base = Path(root) if root else user_data_root()
    legacy = base / "data" / "description_footer.txt"
    if legacy.is_file():
        try:
            return legacy.read_text(encoding="utf-8")
        except OSError:
            return ""
    return ""


def find_workspace_intro(root: Optional[Path] = None) -> str:
    folder = intro_dir(None, root)
    direct = folder / "intro.mp4"
    if direct.is_file():
        return str(direct)
    if folder.is_dir():
        for ext in SUPPORTED_INTRO_EXTENSIONS:
            for p in sorted(folder.glob(f"*{ext}")):
                if p.is_file():
                    return str(p)
    return ""


def find_workspace_character(root: Optional[Path] = None) -> Optional[str]:
    folder = character_dir(None, root)
    if not folder.is_dir():
        return None
    for exact in (
        "character.jpg",
        "character.jpeg",
        "character.png",
        "character.webp",
        "characeter.jpg",
        "characeter.jpeg",
        "cartoonize image.jpeg",
        "cartoonize image.jpg",
        "cartoonize image.png",
    ):
        candidate = folder / exact
        if candidate.is_file():
            return str(candidate.resolve())
    for ext in ("*.jpeg", "*.jpg", "*.png", "*.webp"):
        for f in folder.glob(ext):
            if f.is_file():
                return str(f.resolve())
    return None
