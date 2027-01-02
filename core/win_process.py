"""Cross-platform subprocess and local-path launcher helpers."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Union


def windows_no_window_kwargs() -> Dict[str, Any]:
    """Kwargs for subprocess.run / Popen that hide console windows on Windows."""
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return {"creationflags": flags}
    return {}


def _posix_lower_priority() -> None:
    """Lower child process scheduling priority safely on macOS/Linux."""
    try:
        os.nice(5)
    except Exception:
        pass


def low_priority_subprocess_kwargs() -> Dict[str, Any]:
    """Kwargs for heavy FFmpeg/media subprocesses so UI & OS stay lag-free."""
    if sys.platform == "win32":
        no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        below_normal = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
        return {"creationflags": no_win | below_normal}
    return {"preexec_fn": _posix_lower_priority}


def open_local_path(target_path: Union[str, Path]) -> bool:
    """Open an existing local file or folder in the OS file manager (zero shell=True)."""
    raw = str(target_path or "").strip()
    if not raw or any(ord(ch) < 32 for ch in raw):
        return False
    resolved = Path(raw).expanduser().resolve()
    if not resolved.exists():
        return False
    if sys.platform == "win32":
        os.startfile(str(resolved))  # type: ignore[attr-defined]
        return True
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, str(resolved)], **windows_no_window_kwargs())
    return True


def console_python() -> str:
    """
    Interpreter for child processes that need a real console subsystem.

    ``pythonw.exe`` has no stdio; uvicorn and similar tools should use sibling
    ``python.exe`` when the desktop app was launched windowless.
    """
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        sibling = exe.with_name("python.exe")
        if sibling.exists():
            return str(sibling)
    return str(exe)
