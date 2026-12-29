"""Keep user-controlled paths inside an expected root."""

from __future__ import annotations

from pathlib import Path
from typing import Union

PathLike = Union[str, Path]

_WINDOWS_RESERVED_NAMES = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})


def is_windows_reserved_name(name: str) -> bool:
    """Return True if a filename or stem matches a Windows reserved device name."""
    raw = str(name or "").strip()
    if not raw:
        return False
    stem = raw.split(".", 1)[0].rstrip(" .").upper()
    return stem in _WINDOWS_RESERVED_NAMES


def resolve_inside(path: PathLike, root: PathLike) -> Path:
    resolved = Path(path).expanduser().resolve()
    root_resolved = Path(root).expanduser().resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ValueError(f"Path escapes allowed directory: {resolved}")
    return resolved


def safe_child(root: PathLike, *parts: str) -> Path:
    root_path = Path(root).expanduser().resolve()
    dest = root_path
    for part in parts:
        raw = str(part or "")
        if "\x00" in raw or any(ord(ch) < 32 for ch in raw):
            raise ValueError("Unsafe control character in path segment.")
        cleaned = raw.strip()
        if (
            cleaned in {"", ".", ".."}
            or "/" in cleaned
            or "\\" in cleaned
            or ":" in cleaned
            or cleaned.endswith((".", " "))
            or is_windows_reserved_name(cleaned)
        ):
            raise ValueError("Unsafe path segment.")
        dest = dest / cleaned
        if dest.is_symlink():
            raise ValueError("Symlink path segment is not allowed.")
    return resolve_inside(dest, root_path)
