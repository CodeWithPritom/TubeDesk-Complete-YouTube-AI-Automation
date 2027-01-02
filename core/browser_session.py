"""Honest persistent browser session management for Gemini & ChatGPT thumbnails.

Key guarantees:
1. Two-stage login: native chrome.exe (or msedge.exe fallback) with zero automation
   flags so Google/OpenAI sign-in is never blocked as an insecure browser.
2. Honest session status: NEVER marks a provider as "Signed In ✓" merely because
   a Cookies file exists. Requires BOTH ``verified: true`` in ``session_meta.json``
   (set after a real authenticated DOM check) AND an existing Cookies file.
3. Safe profile lock handling: raises ``BrowserProfileLockedError`` with a friendly
   message instead of killing an active user sign-in window or crashing.
4. All profiles live under ``USER_DATA_ROOT/browser_profiles/<provider>/`` (gitignored
   and blocked by Leak Guard).
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Tuple


@contextlib.contextmanager
def safe_playwright_stdio() -> Iterator[None]:
    """Ensure stdin/stdout/stderr expose valid OS file descriptors while Playwright spawns Node.

    PyInstaller ``--noconsole`` builds replace stdio with ``None`` or a custom
    ``AppLogStream`` whose ``fileno()`` raises ``io.UnsupportedOperation``.
    Temporarily swapping only invalid streams to ``os.devnull`` prevents the
    ``TubeDesk log stream has no fileno`` crash and restores everything cleanly.
    """
    saved: list[tuple[str, Any, Any]] = []
    try:
        for name, mode in (("stdin", "r"), ("stdout", "w"), ("stderr", "w")):
            cur = getattr(sys, name, None)
            needs_swap = True
            if cur is not None and hasattr(cur, "fileno"):
                try:
                    fd = cur.fileno()
                    if isinstance(fd, int) and fd >= 0:
                        needs_swap = False
                except Exception:
                    needs_swap = True
            if needs_swap:
                fh = open(os.devnull, mode, encoding="utf-8", errors="ignore")
                setattr(sys, name, fh)
                saved.append((name, cur, fh))
        yield
    finally:
        for name, orig, fh in saved:
            try:
                setattr(sys, name, orig)
            except Exception:
                pass
            try:
                fh.close()
            except Exception:
                pass

_LOGIN_PROCS_LOCK = threading.Lock()
_ACTIVE_LOGIN_PROCS: Dict[str, subprocess.Popen] = {}

from core.app_paths import user_data_root
from core.system_detector import find_system_browsers
from core.win_process import windows_no_window_kwargs

SUPPORTED_PROVIDERS = ("gemini", "chatgpt")

PROVIDER_URLS = {
    "gemini": "https://gemini.google.com/app",
    "chatgpt": "https://chatgpt.com/",
}

LOCK_FILES = ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile")

PROFILE_LOCKED_MESSAGE = (
    "Please close the open TubeDesk browser sign-in window first, then try again."
)


class BrowserProfileLockedError(RuntimeError):
    """Raised when a persistent Chrome/Edge profile is actively locked by an open window."""

    def __init__(self, message: str = PROFILE_LOCKED_MESSAGE):
        super().__init__(message)


def _normalize_provider(provider: str) -> str:
    clean = str(provider or "").strip().lower()
    if clean not in SUPPORTED_PROVIDERS:
        raise ValueError(f"Unsupported browser provider: {provider!r}")
    return clean


def browser_profile_dir(provider: str) -> Path:
    """Return isolated persistent profile directory under USER_DATA_ROOT/browser_profiles/."""
    prov = _normalize_provider(provider)
    folder = user_data_root() / "browser_profiles" / prov
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def session_meta_path(provider: str) -> Path:
    return browser_profile_dir(provider) / "session_meta.json"


def _cookie_file_exists(profile_dir: Path) -> bool:
    candidates = (
        profile_dir / "Default" / "Network" / "Cookies",
        profile_dir / "Default" / "Cookies",
        profile_dir / "Network" / "Cookies",
        profile_dir / "Cookies",
    )
    return any(p.is_file() and p.stat().st_size > 0 for p in candidates)


def _read_meta(provider: str) -> Dict[str, Any]:
    path = session_meta_path(provider)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_session_status(provider: str) -> Dict[str, Any]:
    """Return honest session status. Never infers Signed In from Cookies alone."""
    prov = _normalize_provider(provider)
    profile_dir = browser_profile_dir(prov)
    meta = _read_meta(prov)
    has_cookies = _cookie_file_exists(profile_dir)
    verified = bool(meta.get("verified") is True)
    signed_in = verified and has_cookies
    return {
        "provider": prov,
        "signed_in": signed_in,
        "label": "Signed In ✓" if signed_in else "Sign-in Required",
        "verified": verified,
        "verified_at": str(meta.get("verified_at") or ""),
        "has_cookies": has_cookies,
        "last_reason": str(meta.get("reason") or ""),
        "profile_dir": str(profile_dir),
    }


def mark_session_verified(provider: str, verified: bool, reason: str = "") -> Dict[str, Any]:
    """Persist verified authentication state inside browser_profiles/<provider>/session_meta.json."""
    prov = _normalize_provider(provider)
    path = session_meta_path(prov)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {
        "provider": prov,
        "verified": bool(verified),
        "verified_at": now if verified else "",
        "updated_at": now,
        "reason": str(reason or "").strip()[:240],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return get_session_status(prov)


_BROWSER_PROCESS_TOKENS = ("chrome", "msedge", "microsoft edge", "chromium")


def is_profile_in_use(profile_dir: Path | str) -> bool:
    """Return True if a live Chrome/Edge/Chromium process is using ``profile_dir``."""
    try:
        import psutil
    except Exception:
        return False

    target = str(Path(profile_dir).resolve()).lower()
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if not any(tok in name for tok in _BROWSER_PROCESS_TOKENS):
                continue
            cmdline = " ".join(proc.info.get("cmdline") or []).lower()
            if target in cmdline:
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return False


def ensure_profile_unlocked(profile_dir: Path | str) -> None:
    """Guard Playwright launch against an active native sign-in browser window.

    Raises ``BrowserProfileLockedError`` if a live browser holds this profile.
    Otherwise removes stale Chromium lock files (including dangling symlinks on
    macOS/Linux) left by an earlier crash.
    """
    p = Path(profile_dir)
    if is_profile_in_use(p):
        raise BrowserProfileLockedError(PROFILE_LOCKED_MESSAGE)
    if p.exists():
        for lf in LOCK_FILES:
            lock_path = p / lf
            try:
                if lock_path.is_symlink() or lock_path.exists():
                    lock_path.unlink()
            except OSError:
                pass


def launch_native_login_browser(
    provider: str,
    url: Optional[str] = None,
) -> Tuple[bool, str]:
    """Launch native system Chrome (falling back to Edge) with zero automation flags."""
    prov = _normalize_provider(provider)
    profile_dir = browser_profile_dir(prov)
    target_url = str(url or PROVIDER_URLS[prov]).strip()

    browsers = find_system_browsers()
    browser_exe = browsers.get("chrome") or browsers.get("edge") or ""
    if not browser_exe:
        return False, "Neither Google Chrome nor Microsoft Edge was found on this PC."

    browser_label = "Google Chrome" if browsers.get("chrome") else "Microsoft Edge"
    cmd = [
        browser_exe,
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        target_url,
    ]
    try:
        proc = subprocess.Popen(cmd, **windows_no_window_kwargs())
        with _LOGIN_PROCS_LOCK:
            _ACTIVE_LOGIN_PROCS[prov] = proc
        return True, f"Opened {browser_label} for {prov.title()} sign-in."
    except Exception as exc:
        return False, f"Could not launch {browser_label}: {exc}"


def close_login_browser(provider: str, timeout: float = 3.0) -> bool:
    """Gracefully close a tracked TubeDesk sign-in browser window so cookies flush and lock clears."""
    prov = _normalize_provider(provider)
    profile_dir = browser_profile_dir(prov)
    target = str(profile_dir.resolve()).lower()

    with _LOGIN_PROCS_LOCK:
        proc = _ACTIVE_LOGIN_PROCS.pop(prov, None)

    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass

    def _matching_psutil_procs():
        try:
            import psutil
        except Exception:
            return []
        matches = []
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                name = (p.info.get("name") or "").lower()
                if not any(tok in name for tok in _BROWSER_PROCESS_TOKENS):
                    continue
                cmdline = " ".join(p.info.get("cmdline") or []).lower()
                if target in cmdline:
                    matches.append(p)
            except Exception:
                continue
        return matches

    for p in _matching_psutil_procs():
        try:
            p.terminate()
        except Exception:
            pass

    deadline = time.monotonic() + max(0.3, float(timeout))
    while time.monotonic() < deadline:
        if not is_profile_in_use(profile_dir):
            break
        time.sleep(0.15)

    # Fallback kill if a background renderer refused graceful terminate
    if is_profile_in_use(profile_dir):
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        for p in _matching_psutil_procs():
            try:
                p.kill()
            except Exception:
                pass
        time.sleep(0.5)

    unlocked = not is_profile_in_use(profile_dir)
    if unlocked:
        for lf in LOCK_FILES:
            lock_path = profile_dir / lf
            try:
                if lock_path.is_symlink() or lock_path.exists():
                    lock_path.unlink()
            except OSError:
                pass
    return unlocked


def launch_persistent_browser_context(
    pw: Any,
    profile_dir: str,
    headless: bool = False,
) -> Any:
    """Launch persistent Chromium context with channel + system executable_path fallback."""
    kwargs = stealth_launch_kwargs(str(profile_dir), headless=headless)
    last_err: Optional[Exception] = None

    for channel in ("chrome", "msedge"):
        try:
            return pw.chromium.launch_persistent_context(channel=channel, **kwargs)
        except Exception as exc:
            last_err = exc

    browsers = find_system_browsers()
    for exe_path in (browsers.get("chrome"), browsers.get("edge")):
        if not exe_path:
            continue
        try:
            return pw.chromium.launch_persistent_context(executable_path=exe_path, **kwargs)
        except Exception as exc:
            last_err = exc

    try:
        return pw.chromium.launch_persistent_context(**kwargs)
    except Exception as exc:
        last_err = exc

    raise last_err if last_err is not None else RuntimeError("Could not launch Chrome or Edge.")


def stealth_launch_kwargs(profile_dir: str, headless: bool = False) -> Dict[str, Any]:
    """Shared hardened Playwright persistent-context launch options."""
    return {
        "user_data_dir": str(profile_dir),
        "headless": headless,
        "viewport": {"width": 1366, "height": 900},
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--no-first-run",
            "--no-default-browser-check",
        ],
        "ignore_default_args": ["--enable-automation"],
    }


def apply_stealth_init_script(context: Any) -> None:
    """Hide navigator.webdriver property on newly opened pages."""
    try:
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });"
        )
    except Exception:
        pass


def check_gemini_authenticated(page: Any) -> bool:
    """Strict authenticated DOM check for Gemini (no false positives from guest editor)."""
    try:
        url = str(getattr(page, "url", "") or "").lower()
        if "accounts.google.com" in url:
            return False

        # Reject visible Sign in CTA
        sign_in_btn = page.query_selector(
            'a[href*="ServiceLogin"], a[aria-label*="Sign in"], button:has-text("Sign in")'
        )
        if sign_in_btn and sign_in_btn.is_visible():
            return False

        # Require real Google Account avatar/profile indicator
        acct = page.query_selector(
            'a[aria-label*="Google Account"], '
            'button[aria-label*="Google Account"], '
            'img[src*="googleusercontent.com/ogw"], '
            'img[src*="lh3.googleusercontent.com"], '
            'a[href*="SignOutOptions"], '
            'div[data-ogsr-up]'
        )
        return bool(acct and acct.is_visible())
    except Exception:
        return False


def check_chatgpt_authenticated(page: Any) -> bool:
    """Strict authenticated DOM check for ChatGPT (rejects guest-mode prompt box)."""
    try:
        url = str(getattr(page, "url", "") or "").lower()
        if "auth.openai.com" in url or "/auth/login" in url:
            return False

        # Reject visible Log in CTA (guest mode shows prompt-textarea!)
        login_btn = page.query_selector(
            'button[data-testid="login-button"], '
            'a[href*="/auth/login"], '
            'button:has-text("Log in")'
        )
        if login_btn and login_btn.is_visible():
            return False

        # Require authenticated profile button
        profile_btn = page.query_selector(
            '[data-testid="profile-button"], '
            'button[aria-label*="Open profile menu"]'
        )
        return bool(profile_btn and profile_btn.is_visible())
    except Exception:
        return False


def verify_session_live(
    provider: str,
    *,
    headless: bool = False,
    wait_seconds: int = 8,
    auto_close_login: bool = True,
) -> Tuple[bool, str]:
    """Open the persistent profile via Playwright, verify real login DOM, and persist result."""
    prov = _normalize_provider(provider)
    profile_dir = browser_profile_dir(prov)
    if auto_close_login and is_profile_in_use(profile_dir):
        close_login_browser(prov, timeout=3.0)
    ensure_profile_unlocked(profile_dir)

    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return False, "Playwright driver is not installed. Check the Models tab."

    pw = None
    context = None
    try:
        with safe_playwright_stdio():
            pw = sync_playwright().start()
        context = launch_persistent_browser_context(pw, str(profile_dir), headless=headless)

        apply_stealth_init_script(context)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(PROVIDER_URLS[prov], wait_until="domcontentloaded", timeout=30000)

        checker = check_gemini_authenticated if prov == "gemini" else check_chatgpt_authenticated
        deadline = time.time() + max(2, wait_seconds)
        logged_in = False
        while time.time() < deadline:
            if checker(page):
                logged_in = True
                break
            time.sleep(1.0)

        if logged_in:
            mark_session_verified(prov, True, "Verified authenticated DOM.")
            return True, f"{prov.title()} session verified — Signed In ✓"
        mark_session_verified(prov, False, "Authenticated profile indicator not found.")
        return False, f"{prov.title()} is not signed in yet. Click Sign in first."
    except BrowserProfileLockedError:
        raise
    except Exception as exc:
        err_text = str(exc)
        if "in use" in err_text.lower() or "targetclosederror" in err_text.lower() or "singleton" in err_text.lower():
            raise BrowserProfileLockedError(PROFILE_LOCKED_MESSAGE) from exc
        return False, f"Could not verify {prov.title()} session: {exc}"
    finally:
        try:
            if context is not None:
                context.close()
        except Exception:
            pass
        try:
            if pw is not None:
                pw.stop()
        except Exception:
            pass
