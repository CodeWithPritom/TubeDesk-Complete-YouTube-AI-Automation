"""
Secure zero-cost In-App Auto-Updater for TubeDesk Desktop.

Checks TubeDesk Cloud's lightweight public manifest (`/api/version`) first,
with direct GitHub Releases API fallback/enrichment. Downloads ONLY from the
official TubeDesk GitHub release path (with manual per-hop redirect host
allowlisting), enforces a 450 MB size cap, verifies SHA-256 when available
(deleting the temp file on mismatch), and launches Inno Setup silently with
auto-relaunch.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx

from config import APP_VERSION, TUBEDESK_CLOUD_URL
from core.user_settings import load_user_settings

DEFAULT_CLOUD_VERSION_URL = "https://tubedesk-cloud.vercel.app/api/version"
GITHUB_RELEASES_LATEST_URL = (
    "https://api.github.com/repos/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/latest"
)
GITHUB_RELEASES_WEB_BASE = (
    "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases"
)
ALLOWED_DOWNLOAD_HOST = "github.com"


def is_windows_installer_supported() -> bool:
    """Automatic signed/SHA-256 .exe installer updates run on Windows only."""
    return sys.platform == "win32"


def get_manual_update_url(update: Optional["UpdateInfo"] = None) -> str:
    """Return the official GitHub release page URL for manual macOS/Linux updates."""
    if update is not None:
        ver = normalize_version(update.version)
        if ver and parse_semver(ver):
            return f"{GITHUB_RELEASES_WEB_BASE}/tag/v{ver}"
    return f"{GITHUB_RELEASES_WEB_BASE}/latest"


def get_platform_update_instructions(update: Optional["UpdateInfo"] = None) -> str:
    """Human-readable update guidance for macOS and Linux users."""
    ver = normalize_version(update.version) if update is not None else ""
    label = f"v{ver}" if ver else "the latest release"
    return (
        f"TubeDesk {label} is available.\n\n"
        "Automatic .exe installers are Windows-only. To update on macOS/Linux:\n"
        "• From source: run `git pull && ./install.sh`\n"
        f"• Or download the source archive from GitHub Releases ({get_manual_update_url(update)})."
    )
ALLOWED_RELEASE_DOWNLOAD_PREFIX = "/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation/releases/download/"
ALLOWED_REDIRECT_HOSTS = frozenset(
    {
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
MAX_INSTALLER_BYTES = 450 * 1024 * 1024  # 450 MB safety cap
MAX_REDIRECT_HOPS = 6
CHECK_TIMEOUT_SECONDS = 6.0
DOWNLOAD_TIMEOUT_SECONDS = 30.0

ProgressCb = Optional[Callable[[int, int], None]]

_SEMVER_RE = re.compile(r"^\s*[vV]?(\d+(?:\.\d+){0,3})")
_SHA256_LABELED_RE = re.compile(
    r"(?:sha[-_\s]?256|checksum)\s*[:=\-]?\s*`?([0-9a-fA-F]{64})`?",
    re.IGNORECASE,
)
_SHA256_STANDALONE_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")
_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_SAFE_VER_RE = re.compile(r"[^0-9A-Za-z._-]+")


class UpdateSecurityError(Exception):
    """Raised when an update URL, redirect, payload, or SHA-256 fails verification."""


class UpdateCancelledError(Exception):
    """Raised when the user cancels an in-progress update download."""


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    download_url: str
    sha256: str = ""
    release_notes: str = ""
    source: str = "cloud"
    size_bytes: int = 0
    release_url: str = ""


def normalize_version(raw: str) -> str:
    """Return a clean version label without leading whitespace or 'v'."""
    return str(raw or "").strip().lstrip("vV")


def parse_semver(raw: str) -> Tuple[int, ...]:
    """Parse numeric semver segments (e.g. 'v0.7.2-beta.1' -> (0, 7, 2))."""
    match = _SEMVER_RE.match(str(raw or ""))
    if not match:
        return ()
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer_version(candidate: str, current: str) -> bool:
    """Return True strictly when candidate semver > current semver."""
    cand = parse_semver(candidate)
    curr = parse_semver(current)
    if not cand or not curr:
        return False
    width = max(len(cand), len(curr))
    cand_p = cand + (0,) * (width - len(cand))
    curr_p = curr + (0,) * (width - len(curr))
    return cand_p > curr_p


def extract_sha256_from_text(text: str) -> str:
    """Extract a 64-char hex SHA-256 digest from release notes or asset digest text."""
    raw = str(text or "")
    if not raw:
        return ""
    labeled = _SHA256_LABELED_RE.search(raw)
    if labeled:
        return labeled.group(1).upper()
    if raw.lower().startswith("sha256:"):
        cand = raw.split(":", 1)[1].strip()
        if _HEX64_RE.match(cand):
            return cand.upper()
    # Fallback: match a standalone 64-hex token only if unambiguous
    tokens = {m.group(1).upper() for m in _SHA256_STANDALONE_RE.finditer(raw)}
    if len(tokens) == 1:
        return next(iter(tokens))
    return ""


def _valid_sha256(raw: str) -> str:
    val = str(raw or "").strip().upper()
    return val if _HEX64_RE.match(val) else ""


def is_allowed_update_url(url: str) -> bool:
    """Strictly allow only official TubeDesk GitHub release .exe download URLs."""
    text = str(url or "").strip()
    if not text:
        return False
    try:
        parsed = urlparse(text)
    except Exception:
        return False
    if parsed.scheme.lower() != "https":
        return False
    if parsed.username or parsed.password:
        return False
    if (parsed.hostname or "").lower() != ALLOWED_DOWNLOAD_HOST:
        return False
    path = parsed.path or ""
    if ".." in path or "\\" in path:
        return False
    if not path.startswith(ALLOWED_RELEASE_DOWNLOAD_PREFIX):
        return False
    if not path.lower().endswith(".exe"):
        return False
    return True


def is_allowed_redirect_host(url: str) -> bool:
    """Strictly validate every redirect hop during installer download."""
    text = str(url or "").strip()
    if not text:
        return False
    try:
        parsed = urlparse(text)
    except Exception:
        return False
    if parsed.scheme.lower() != "https":
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_REDIRECT_HOSTS:
        return False
    if ".." in (parsed.path or ""):
        return False
    return True


def get_updates_temp_dir() -> Path:
    """Return the dedicated temp directory for downloaded TubeDesk installers."""
    return Path(tempfile.gettempdir()) / "TubeDesk_Updates"


def safe_installer_filename(version: str) -> str:
    cleaned = _SAFE_VER_RE.sub("_", normalize_version(version)).strip("._") or "latest"
    return f"TubeDesk-Setup-{cleaned[:32]}.exe"


def _extract_exe_asset(release_json: Dict[str, Any]) -> Tuple[str, str, int]:
    """Return (download_url, sha256, size_bytes) for the primary .exe release asset."""
    assets = release_json.get("assets")
    if not isinstance(assets, list):
        return "", "", 0
    preferred: Optional[Dict[str, Any]] = None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").lower()
        dl = str(asset.get("browser_download_url") or "").strip()
        if not name.endswith(".exe") or not is_allowed_update_url(dl):
            continue
        if "tubedesk-setup" in name or preferred is None:
            preferred = asset
            if "tubedesk-setup" in name:
                break
    if preferred is None:
        return "", "", 0
    dl = str(preferred.get("browser_download_url") or "").strip()
    sha = extract_sha256_from_text(str(preferred.get("digest") or ""))
    try:
        size = max(0, int(preferred.get("size") or 0))
    except (TypeError, ValueError):
        size = 0
    return dl, sha, size


def _http_headers() -> Dict[str, str]:
    return {
        "User-Agent": f"TubeDesk/{normalize_version(APP_VERSION) or '0.7.1'}",
        "Accept": "application/json",
    }


def _fetch_cloud_manifest(
    manifest_url: str,
    *,
    timeout: float,
    bust_cache: bool = False,
    client: Optional[httpx.Client] = None,
) -> Optional[Dict[str, Any]]:
    try:
        parsed = urlparse(manifest_url)
        if parsed.scheme.lower() not in ("https", "http"):
            return None
        if parsed.scheme.lower() == "http" and (parsed.hostname or "").lower() not in (
            "127.0.0.1",
            "localhost",
        ):
            return None
        url = manifest_url
        headers = _http_headers()
        if bust_cache:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}ts={int(time.time())}"
            headers["Cache-Control"] = "no-cache"
            headers["Pragma"] = "no-cache"
        if client is not None:
            resp = client.get(url, headers=headers, timeout=timeout)
        else:
            with httpx.Client(follow_redirects=False) as c:
                resp = c.get(url, headers=headers, timeout=timeout)
        if resp.status_code != 200:
            return None
        data = resp.json()
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def fetch_github_latest_release(
    *,
    timeout: float = CHECK_TIMEOUT_SECONDS,
    client: Optional[httpx.Client] = None,
) -> Optional[Dict[str, Any]]:
    """Fetch latest public GitHub release metadata (non-throwing)."""
    headers = {
        "User-Agent": f"TubeDesk/{normalize_version(APP_VERSION) or '0.7.1'}",
        "Accept": "application/vnd.github+json",
    }
    try:
        if client is not None:
            resp = client.get(GITHUB_RELEASES_LATEST_URL, headers=headers, timeout=timeout)
        else:
            with httpx.Client(follow_redirects=False) as c:
                resp = c.get(GITHUB_RELEASES_LATEST_URL, headers=headers, timeout=timeout)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
            return None
        return data
    except Exception:
        return None


def _build_cloud_version_url(cloud_base: Optional[str]) -> str:
    base = str(cloud_base or "").strip().rstrip("/")
    if not base:
        return DEFAULT_CLOUD_VERSION_URL
    if base.endswith("/api/version"):
        return base
    return f"{base}/api/version"


def check_for_update_detailed(
    current_version: str = APP_VERSION,
    *,
    cloud_url: Optional[str] = None,
    skipped_version: Optional[str] = None,
    ignore_skipped: bool = False,
    bust_cache: bool = False,
    timeout: float = CHECK_TIMEOUT_SECONDS,
    client: Optional[httpx.Client] = None,
) -> Tuple[Optional[UpdateInfo], Dict[str, str]]:
    """
    Check for a newer TubeDesk release and return `(info_or_none, summary)`.

    `summary` contains safe diagnostic keys: `current`, `latest`, `source`, `status`.
    """
    curr_norm = normalize_version(current_version)
    if cloud_url is None or skipped_version is None:
        try:
            settings = load_user_settings()
        except Exception:
            settings = {}
        if cloud_url is None:
            cloud_url = str(settings.get("tubedesk_cloud_url") or TUBEDESK_CLOUD_URL or "")
        if skipped_version is None:
            skipped_version = str(settings.get("skipped_update_version") or "")

    manifest_url = _build_cloud_version_url(cloud_url)
    cloud = _fetch_cloud_manifest(
        manifest_url,
        timeout=timeout,
        bust_cache=bust_cache,
        client=client,
    )

    candidate: Optional[UpdateInfo] = None
    needs_github = cloud is None
    latest_seen = ""
    source_seen = "none"

    if cloud is not None:
        c_ver = normalize_version(str(cloud.get("version") or ""))
        c_url = str(cloud.get("download_url") or "").strip()
        c_sha = _valid_sha256(str(cloud.get("sha256") or ""))
        c_notes = str(cloud.get("release_notes") or "").strip()[:2000]
        if c_ver:
            latest_seen = c_ver
            source_seen = "cloud"
        if is_allowed_update_url(c_url) and is_newer_version(c_ver, current_version):
            candidate = UpdateInfo(
                version=c_ver,
                download_url=c_url,
                sha256=c_sha,
                release_notes=c_notes,
                source="cloud",
            )
            if not c_sha or not c_notes:
                needs_github = True
        else:
            needs_github = True

    if needs_github:
        gh = fetch_github_latest_release(timeout=timeout, client=client)
        if gh is not None:
            gh_ver = normalize_version(str(gh.get("tag_name") or gh.get("name") or ""))
            gh_url, gh_sha, gh_size = _extract_exe_asset(gh)
            gh_body = str(gh.get("body") or "").strip()[:2000]
            if not gh_sha:
                gh_sha = extract_sha256_from_text(gh_body)
            gh_html = str(gh.get("html_url") or "").strip()
            if gh_ver and (not latest_seen or is_newer_version(gh_ver, latest_seen)):
                latest_seen = gh_ver
                source_seen = "github" if source_seen == "none" else "cloud+github"

            if candidate is not None and parse_semver(gh_ver) == parse_semver(candidate.version):
                candidate = UpdateInfo(
                    version=candidate.version,
                    download_url=candidate.download_url,
                    sha256=candidate.sha256 or gh_sha,
                    release_notes=candidate.release_notes or gh_body,
                    source="cloud+github",
                    size_bytes=gh_size or candidate.size_bytes,
                    release_url=gh_html,
                )
            elif gh_url and is_newer_version(gh_ver, current_version):
                if candidate is None or is_newer_version(gh_ver, candidate.version):
                    candidate = UpdateInfo(
                        version=gh_ver,
                        download_url=gh_url,
                        sha256=gh_sha,
                        release_notes=gh_body,
                        source="github",
                        size_bytes=gh_size,
                        release_url=gh_html,
                    )

    if candidate is None:
        status = "offline" if not latest_seen else "up_to_date"
        return None, {
            "current": curr_norm,
            "latest": latest_seen or curr_norm,
            "source": source_seen,
            "status": status,
        }
    if not is_allowed_update_url(candidate.download_url):
        return None, {
            "current": curr_norm,
            "latest": latest_seen or curr_norm,
            "source": source_seen,
            "status": "blocked_url",
        }
    if not is_newer_version(candidate.version, current_version):
        return None, {
            "current": curr_norm,
            "latest": candidate.version,
            "source": candidate.source,
            "status": "up_to_date",
        }

    norm_skip = normalize_version(skipped_version or "")
    if not ignore_skipped and norm_skip and parse_semver(norm_skip) == parse_semver(candidate.version):
        return None, {
            "current": curr_norm,
            "latest": candidate.version,
            "source": candidate.source,
            "status": "skipped",
        }

    return candidate, {
        "current": curr_norm,
        "latest": candidate.version,
        "source": candidate.source,
        "status": "update_available",
    }


def check_for_update(
    current_version: str = APP_VERSION,
    *,
    cloud_url: Optional[str] = None,
    skipped_version: Optional[str] = None,
    ignore_skipped: bool = False,
    bust_cache: bool = False,
    timeout: float = CHECK_TIMEOUT_SECONDS,
    client: Optional[httpx.Client] = None,
) -> Optional[UpdateInfo]:
    """
    Check for a newer TubeDesk release.

    1. Primary: `<cloud_url>/api/version` (public, zero auth headers).
    2. Enrich / fallback: GitHub Releases API `/releases/latest`.
    3. Silently returns `None` when offline, up-to-date, skipped, or invalid.
    """
    info, _summary = check_for_update_detailed(
        current_version=current_version,
        cloud_url=cloud_url,
        skipped_version=skipped_version,
        ignore_skipped=ignore_skipped,
        bust_cache=bust_cache,
        timeout=timeout,
        client=client,
    )
    return info


def _safe_unlink(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def download_and_verify_installer(
    update: UpdateInfo,
    *,
    dest_dir: Optional[Path] = None,
    progress_cb: ProgressCb = None,
    cancel_event: Optional[threading.Event] = None,
    max_bytes: int = MAX_INSTALLER_BYTES,
    timeout: float = DOWNLOAD_TIMEOUT_SECONDS,
    require_sha256: bool = True,
    client: Optional[httpx.Client] = None,
) -> Path:
    """
    Download installer from allowlisted GitHub URL, verify size, PE header,
    and mandatory SHA-256 digest. Always deletes temp artifacts on failure.
    """
    if not is_windows_installer_supported():
        raise UpdateSecurityError(
            "Automatic .exe installer downloads are only supported on Windows. "
            "Update on macOS/Linux via `git pull && ./install.sh` or GitHub Releases."
        )

    if not is_allowed_update_url(update.download_url):
        raise UpdateSecurityError(
            "Update download blocked: URL is not from the official TubeDesk GitHub release."
        )

    expected_sha = _valid_sha256(update.sha256)
    if require_sha256 and not expected_sha:
        raise UpdateSecurityError(
            "Update is missing a verified SHA-256 checksum. Download refused for your safety."
        )

    target_dir = Path(dest_dir) if dest_dir is not None else get_updates_temp_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    final_path = target_dir / safe_installer_filename(update.version)
    part_path = target_dir / f"{final_path.name}.part"
    _safe_unlink(part_path)

    own_client = client is None
    http = client if client is not None else httpx.Client(follow_redirects=False)

    try:
        current_url = update.download_url
        for hop in range(MAX_REDIRECT_HOPS + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise UpdateCancelledError("Update download cancelled.")
            if hop == 0:
                if not is_allowed_update_url(current_url):
                    raise UpdateSecurityError("Blocked non-official update URL.")
            elif not is_allowed_redirect_host(current_url):
                raise UpdateSecurityError(
                    "Update download blocked: redirect pointed to an untrusted host."
                )

            with http.stream(
                "GET",
                current_url,
                headers={"User-Agent": f"TubeDesk/{normalize_version(APP_VERSION) or '0.7.1'}"},
                timeout=timeout,
                follow_redirects=False,
            ) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = str(resp.headers.get("location") or "").strip()
                    if not location:
                        raise UpdateSecurityError("Redirect response missing Location header.")
                    next_url = urljoin(current_url, location)
                    if not is_allowed_redirect_host(next_url):
                        raise UpdateSecurityError(
                            "Update download blocked: redirect pointed to an untrusted host."
                        )
                    current_url = next_url
                    continue

                if resp.status_code != 200:
                    raise RuntimeError(f"Download failed with HTTP {resp.status_code}.")

                ctype = str(resp.headers.get("content-type") or "").lower()
                if "text/html" in ctype or "application/xhtml+xml" in ctype:
                    raise UpdateSecurityError(
                        "Update download returned an HTML page instead of a Windows installer."
                    )

                total_bytes = int(update.size_bytes or 0)
                raw_cl = resp.headers.get("content-length")
                if raw_cl:
                    try:
                        parsed_cl = int(raw_cl)
                        if parsed_cl > 0:
                            total_bytes = parsed_cl
                    except ValueError:
                        pass
                if total_bytes > max_bytes:
                    raise UpdateSecurityError(
                        f"Installer exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB)."
                    )

                hasher = hashlib.sha256()
                downloaded = 0
                first_bytes = b""

                with part_path.open("wb") as handle:
                    for chunk in resp.iter_bytes(chunk_size=65536):
                        if cancel_event is not None and cancel_event.is_set():
                            raise UpdateCancelledError("Update download cancelled.")
                        if not chunk:
                            continue
                        if len(first_bytes) < 2:
                            first_bytes += chunk[: 2 - len(first_bytes)]
                        downloaded += len(chunk)
                        if downloaded > max_bytes:
                            raise UpdateSecurityError(
                                f"Installer exceeded maximum allowed size ({max_bytes // (1024 * 1024)} MB)."
                            )
                        hasher.update(chunk)
                        handle.write(chunk)
                        if progress_cb is not None:
                            progress_cb(downloaded, total_bytes)

                if downloaded < 2 or first_bytes != b"MZ":
                    raise UpdateSecurityError(
                        "Downloaded file is not a valid Windows executable (.exe)."
                    )

                actual_sha = hasher.hexdigest().upper()
                if expected_sha and not hmac.compare_digest(actual_sha, expected_sha):
                    raise UpdateSecurityError(
                        "Installer checksum verification failed (SHA-256 mismatch). "
                        "The downloaded file was deleted for your safety."
                    )

                os.replace(part_path, final_path)
                return final_path

        raise UpdateSecurityError("Too many redirects while downloading update.")
    except Exception:
        _safe_unlink(part_path)
        raise
    finally:
        if own_client:
            http.close()


def launch_installer(installer_path: Path) -> subprocess.Popen:
    """Launch the verified Inno Setup installer silently and detached with auto-relaunch."""
    if not is_windows_installer_supported():
        raise UpdateSecurityError(
            "Automatic .exe installer launch is only supported on Windows."
        )
    raw_path = Path(installer_path)
    if raw_path.is_symlink():
        raise UpdateSecurityError("Refusing to launch symlink installer.")
    path = raw_path.resolve()
    if not path.is_file() or path.suffix.lower() != ".exe":
        raise UpdateSecurityError("Installer executable not found or invalid.")
    try:
        with path.open("rb") as fh:
            magic = fh.read(2)
    except OSError as exc:
        raise UpdateSecurityError("Installer executable could not be read.") from exc
    if magic != b"MZ":
        raise UpdateSecurityError("Installer executable failed PE header validation.")

    args = [
        str(path),
        "/SILENT",
        "/CLOSEAPPLICATIONS",
        "/FORCECLOSEAPPLICATIONS",
        "/RESTARTAPPLICATIONS",
        "/NORESTART",
    ]
    kwargs: Dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        kwargs["creationflags"] = detached | new_group

    return subprocess.Popen(args, **kwargs)
