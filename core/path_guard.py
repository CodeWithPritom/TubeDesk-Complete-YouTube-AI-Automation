"""Keep user-controlled paths inside an expected root."""

from __future__ import annotations

from pathlib import Path
from typing import Union

PathLike = Union[str, Path]


def resolve_inside(path: PathLike, root: PathLike) -> Path:
    resolved = Path(path).expanduser().resolve()
    root_resolved = Path(root).expanduser().resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ValueError(f"Path escapes allowed directory: {resolved}")
    return resolved


def safe_child(root: PathLike, *parts: str) -> Path:
    dest = Path(root)
    for part in parts:
        cleaned = str(part or "").replace("\\", "/").split("/")[-1]
        if cleaned in {"", ".", ".."}:
            raise ValueError("Unsafe path segment.")
        dest = dest / cleaned
    return resolve_inside(dest, root)
