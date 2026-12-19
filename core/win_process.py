"""Windows subprocess helpers so background tools never flash a console."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any, Dict


def windows_no_window_kwargs() -> Dict[str, Any]:
    """Kwargs for subprocess.run / Popen that hide console windows on Windows."""
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return {"creationflags": flags}
    return {}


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
