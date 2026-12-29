"""
Rotating file logger + pythonw.exe null-stream safety.

Under pythonw.exe, sys.stdout and sys.stderr are None. tqdm / faster-whisper
crash on .write() or .isatty() unless those streams are replaced early.
"""

from __future__ import annotations

import io
import logging
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional, TextIO

from config import LOGS_DIR
from core.app_paths import user_data_root
from core.log_redact import RedactingFilter, redact_secrets

LOG_DIR = LOGS_DIR if LOGS_DIR else (user_data_root() / "logs")
LOG_FILE = LOG_DIR / "tubedesk.log"

_SETUP_DONE = False
_STREAM_LOCK = threading.Lock()


class AppLogStream:
    """File-like stream that forwards writes to the TubeDesk logger."""

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, logger: logging.Logger, level: int, fallback: Optional[TextIO] = None):
        self._logger = logger
        self._level = level
        self._fallback = fallback
        self._buf = ""
        self.encoding = "utf-8"
        self.errors = "replace"

    def write(self, data) -> int:
        if data is None:
            return 0
        if isinstance(data, bytes):
            text = data.decode(self.encoding, errors=self.errors)
        else:
            text = str(data)
        if not text:
            return 0
        with _STREAM_LOCK:
            self._buf += text
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                if line.strip():
                    self._logger.log(self._level, redact_secrets(line))
            if self._fallback is not None:
                try:
                    self._fallback.write(text)
                except Exception:
                    pass
        return len(text)

    def flush(self) -> None:
        with _STREAM_LOCK:
            if self._buf.strip():
                self._logger.log(self._level, redact_secrets(self._buf.rstrip()))
            self._buf = ""
            if self._fallback is not None:
                try:
                    self._fallback.flush()
                except Exception:
                    pass

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        if self._fallback is not None:
            try:
                fd = self._fallback.fileno()
                if isinstance(fd, int) and fd >= 0:
                    return fd
            except Exception:
                pass
        raise io.UnsupportedOperation("TubeDesk log stream has no fileno")

    def readable(self) -> bool:
        return False

    def writable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    @property
    def closed(self) -> bool:
        return False


def setup_app_logging() -> Path:
    """Create logs/, attach a rotating handler, and replace missing stdio."""
    global _SETUP_DONE
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("tubedesk")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
        handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        )
        handler.addFilter(RedactingFilter())
        logger.addHandler(handler)

    orig_out = sys.stdout if sys.stdout is not None else None
    orig_err = sys.stderr if sys.stderr is not None else None
    pythonw = Path(sys.executable).name.lower() == "pythonw.exe"
    frozen = bool(getattr(sys, "frozen", False))

    def _unusable(stream) -> bool:
        return stream is None or not hasattr(stream, "write") or not hasattr(stream, "isatty")

    # pythonw: stdout/stderr are None — tqdm / faster-whisper crash without a wrapper.
    if _unusable(sys.stdout):
        sys.stdout = AppLogStream(logger, logging.INFO)  # type: ignore[assignment]
    elif pythonw or frozen:
        sys.stdout = AppLogStream(logger, logging.INFO, fallback=orig_out)  # type: ignore[assignment]

    if _unusable(sys.stderr):
        sys.stderr = AppLogStream(logger, logging.ERROR)  # type: ignore[assignment]
    elif pythonw or frozen:
        sys.stderr = AppLogStream(logger, logging.ERROR, fallback=orig_err)  # type: ignore[assignment]

    def _excepthook(exc_type, exc, tb):
        logger.error("Unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        try:
            sys.__excepthook__(exc_type, exc, tb)
        except Exception:
            pass

    sys.excepthook = _excepthook
    _SETUP_DONE = True
    logger.info("TubeDesk logging started (%s)", sys.executable)
    return LOG_FILE


def get_logger() -> logging.Logger:
    if not _SETUP_DONE:
        setup_app_logging()
    return logging.getLogger("tubedesk")


def open_log_folder() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        import os

        os.startfile(str(LOG_DIR))  # type: ignore[attr-defined]
    else:
        import subprocess
        from core.win_process import windows_no_window_kwargs

        subprocess.Popen(["xdg-open", str(LOG_DIR)], **windows_no_window_kwargs())
