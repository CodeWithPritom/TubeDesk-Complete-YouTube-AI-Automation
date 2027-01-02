"""Zero-jargon human-readable error translator for TubeDesk Desktop.

Maps raw exceptions and backend error strings into calm, actionable plain English
while preserving a redacted technical detail string for expandable Details / logs.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from typing import Any

from core.log_redact import redact_secrets


@dataclass(frozen=True)
class HumanError:
    """User-friendly error representation with zero raw stack traces in main copy."""

    title: str
    summary: str
    action: str
    technical_detail: str
    category: str

    def format_dialog_body(self) -> str:
        return f"{self.summary}\n\nWhat to do next:\n{self.action}"

    def format_inline(self) -> str:
        return f"{self.summary} {self.action}"


_PROVIDER_NAMES = {
    "groq": "Groq",
    "gemini": "Google Gemini",
    "openai": "OpenAI",
    "cloud": "TubeDesk Cloud",
    "tubedesk_cloud": "TubeDesk Cloud",
    "ollama": "Ollama",
}


def _detect_provider(low: str, context_low: str) -> str:
    for key, label in _PROVIDER_NAMES.items():
        if key in context_low:
            return label
    if "groq" in low or "gsk_" in low:
        return "Groq"
    if "gemini" in low or "generativelanguage" in low or "google ai" in low:
        return "Google Gemini"
    if "openai" in low or "sk-" in low:
        return "OpenAI"
    if "tubedesk" in low or "td_live_" in low:
        return "TubeDesk Cloud"
    if "ollama" in low or "11434" in low:
        return "Ollama"
    return "your AI provider"


def _ffmpeg_os_fix() -> str:
    if sys.platform == "darwin":
        return "Install FFmpeg with Homebrew: run 'brew install ffmpeg' in Terminal, then restart TubeDesk."
    if sys.platform.startswith("linux"):
        return "Install FFmpeg using your package manager (for example: 'sudo apt install ffmpeg'), then restart TubeDesk."
    return "Reinstall TubeDesk or ensure FFmpeg is available, then try again."


def _sanitize_technical_detail(raw: str) -> str:
    clean = redact_secrets(raw or "").strip()
    if len(clean) > 2000:
        clean = clean[:2000] + "\n… (truncated)"
    return clean


def _has_http_code(low: str, code: str) -> bool:
    return bool(re.search(rf"(?<!\d){re.escape(code)}(?!\d)", low))


def humanize_error(exc_or_msg: Any, context: str = "") -> HumanError:
    """Translate any exception or error message into a plain-English ``HumanError``.

    Never exposes raw Python tracebacks, exception class names, or API secrets
    in ``title``, ``summary``, or ``action``.
    """
    raw = str(exc_or_msg or "").strip()
    if isinstance(exc_or_msg, BaseException) and not raw:
        raw = exc_or_msg.__class__.__name__
    safe_detail = _sanitize_technical_detail(raw)
    low = safe_detail.lower()
    ctx = str(context or "").strip().lower()
    provider = _detect_provider(low, ctx)

    # 1. CUDA / GPU Out-of-Memory (check before generic CUDA missing)
    if any(
        tok in low
        for tok in (
            "out of memory",
            "cudaerrormemoryallocation",
            "cublas_status_alloc_failed",
            "cudnn_status_alloc_failed",
            "vram",
        )
    ) or (re.search(r"\boom\b", low) and ("cuda" in low or "gpu" in low or "whisper" in low or "memory" in low)):
        return HumanError(
            title="GPU Memory Full",
            summary="Your graphics card ran out of free memory while processing this video.",
            action=(
                "TubeDesk can switch to CPU mode automatically, or you can close heavy GPU apps "
                "(like games or video editors) and pick a smaller Whisper model (such as small or base) in Models."
            ),
            technical_detail=safe_detail,
            category="cuda_oom",
        )

    # 2. CUDA / GPU DLLs / driver unavailable
    if any(
        tok in low
        for tok in (
            "cublas64_12",
            "cublas",
            "cudnn",
            "cudart",
            "nvcuda",
            "no kernel image",
            "insufficient driver",
            "cuda driver",
            "cuda runtime",
            "cuda is not available",
            "cuda initialization",
            "cuda error",
            "device-side assert",
        )
    ):
        return HumanError(
            title="GPU Acceleration Unavailable",
            summary="GPU acceleration could not start on this computer, so TubeDesk uses reliable CPU mode instead.",
            action=(
                "No action is needed to keep working in CPU mode. If you have an NVIDIA GPU and want faster speed, "
                "install the NVIDIA CUDA 12 Toolkit and restart TubeDesk."
            ),
            technical_detail=safe_detail,
            category="cuda_missing",
        )

    # 3. YouTube OAuth expired / revoked / quota
    if any(
        tok in low
        for tok in (
            "invalid_grant",
            "token has been expired",
            "token has been revoked",
            "refresherror",
            "insufficient permissions",
        )
    ) or ("youtube" in low and ("quotaexceeded" in low or "oauth" in low or "revoked" in low or "expired" in low)):
        if "quotaexceeded" in low or ("quota" in low and "youtube" in low):
            return HumanError(
                title="YouTube Daily Quota Reached",
                summary="YouTube temporarily limited API requests for your connected Google project today.",
                action="Please wait until YouTube resets your daily quota (usually midnight Pacific Time) and try again.",
                technical_detail=safe_detail,
                category="youtube_oauth",
            )
        return HumanError(
            title="YouTube Connection Expired",
            summary="Your YouTube sign-in has expired or was disconnected.",
            action="Open Settings → AI & Connections → Connect / Manage YouTube to sign in again, then retry.",
            technical_detail=safe_detail,
            category="youtube_oauth",
        )

    # 4. Ollama not running / local model missing
    if "ollama" in low or "ollama" in ctx or "11434" in low:
        if any(tok in low for tok in ("not found", "pull", "does not exist", "no such model")):
            return HumanError(
                title="Local AI Model Not Downloaded",
                summary="The selected local Ollama model is not installed on this computer yet.",
                action="Open the Models tab to download it (or run 'ollama pull <model>'), or switch to Groq or TubeDesk Cloud in Settings.",
                technical_detail=safe_detail,
                category="ollama_unavailable",
            )
        return HumanError(
            title="Local Ollama Is Not Running",
            summary="TubeDesk could not reach your local Ollama assistant on this computer.",
            action="Open the Models tab and click Start Ollama, or switch to Own API Key or TubeDesk Cloud in Settings.",
            technical_detail=safe_detail,
            category="ollama_unavailable",
        )

    # 5. API Key / Auth errors (401, 403, invalid/missing key)
    if (
        _has_http_code(low, "401")
        or _has_http_code(low, "403")
        or any(
            tok in low
            for tok in (
                "invalid api key",
                "invalid_api_key",
                "incorrect api key",
                "api key not valid",
                "api_key_invalid",
                "missing api key",
                "authentication",
                "unauthorized",
                "forbidden",
                "not authorized",
            )
        )
    ):
        return HumanError(
            title="API Key Rejected",
            summary=f"{provider} did not accept the saved API key.",
            action="Open Settings → AI & Connections, check that your key is pasted correctly without extra spaces, and click Test API Key.",
            technical_detail=safe_detail,
            category="auth_key",
        )

    # 6. Rate limit / Quota / Credits exhausted (429, 402)
    if (
        _has_http_code(low, "429")
        or _has_http_code(low, "402")
        or any(
            tok in low
            for tok in (
                "rate limit",
                "rate_limit",
                "too many requests",
                "insufficient_credits",
                "insufficient credits",
                "out of credits",
                "credits exhausted",
                "quota exceeded",
                "quotaexceeded",
                "billing",
                "payment required",
                "resource_exhausted",
            )
        )
    ):
        return HumanError(
            title="Usage Limit Reached",
            summary=f"{provider} temporarily paused requests because a rate limit or credit limit was reached.",
            action=(
                "Wait a minute and try again, check your account credits/plan, switch to another AI provider, "
                "or choose 100% Offline PC mode in Settings."
            ),
            technical_detail=safe_detail,
            category="rate_limit",
        )

    # 7. Disk full / Permission denied / File locked
    if any(
        tok in low
        for tok in (
            "enospc",
            "no space left",
            "disk full",
            "not enough disk space",
            "insufficient disk",
            "winerror 112",
        )
    ):
        return HumanError(
            title="Not Enough Disk Space",
            summary="Your drive ran out of free space while saving files or downloading a model.",
            action="Free up disk space, or choose a drive with more room under Models → Change Folder...",
            technical_detail=safe_detail,
            category="disk_or_file",
        )

    if any(
        tok in low
        for tok in (
            "winerror 32",
            "being used by another process",
            "resource busy",
            "device or resource busy",
            "file is locked",
        )
    ):
        return HumanError(
            title="File Is Currently In Use",
            summary="Another app is holding the video or output file open right now.",
            action="Close any video player, editor, or file window using that file, then try again.",
            technical_detail=safe_detail,
            category="disk_or_file",
        )

    if any(
        tok in low
        for tok in (
            "permission denied",
            "access is denied",
            "eacces",
            "eperm",
            "winerror 5",
            "read-only file system",
        )
    ):
        return HumanError(
            title="Folder Access Blocked",
            summary="TubeDesk does not have permission to save or read files in that folder.",
            action="Pick a standard writable folder (like your Videos or Documents folder) or change the folder in Models → Change Folder...",
            technical_detail=safe_detail,
            category="disk_or_file",
        )

    # 8. FFmpeg missing / corrupt media / audio decode error
    if any(
        tok in low
        for tok in (
            "ffmpeg not found",
            "ffmpeg is not installed",
            "ffmpeg missing",
            "ffprobe not found",
            "imageio_ffmpeg",
        )
    ):
        return HumanError(
            title="Media Engine (FFmpeg) Missing",
            summary="TubeDesk needs FFmpeg to read audio and prepare videos, and it could not be found.",
            action=_ffmpeg_os_fix(),
            technical_detail=safe_detail,
            category="ffmpeg_media",
        )

    if any(
        tok in low
        for tok in (
            "ffmpeg",
            "ffprobe",
            "moov atom",
            "invalid data found",
            "metadata_errors",
            "audio decode failed",
            "could not find codec",
            "corrupt",
            "unsupported format",
            "failed to prepare clean speech audio",
        )
    ):
        return HumanError(
            title="Could Not Read Media File",
            summary="The video or audio file appears damaged, incomplete, or uses an unsupported format.",
            action="Make sure the file plays normally in a media player, or re-export it as a standard MP4 (H.264/AAC) and try again.",
            technical_detail=safe_detail,
            category="ffmpeg_media",
        )

    # 9. Network / Offline / Timeout / DNS
    if any(
        tok in low
        for tok in (
            "timed out",
            "timeout",
            "getaddrinfo",
            "name or service not known",
            "temporary failure in name resolution",
            "connection refused",
            "connection reset",
            "connection aborted",
            "connecterror",
            "remoteprotocolerror",
            "network is unreachable",
            "network error",
            "errno 11001",
            "ssl:",
            "certificate verify failed",
            "offline",
        )
    ):
        return HumanError(
            title="Connection Problem",
            summary="TubeDesk could not reach the required service over the network.",
            action="Check your internet connection, VPN, or firewall and try again — or switch to 100% Offline PC mode to keep working locally.",
            technical_detail=safe_detail,
            category="network",
        )

    # 10. Calm fallback — never leak raw tracebacks or exception class names in main copy
    fallback_summary = (
        "Something interrupted this step before it could finish."
        if not ctx
        else f"Something interrupted {ctx.replace('_', ' ')} before it could finish."
    )
    return HumanError(
        title="Action Could Not Finish",
        summary=fallback_summary,
        action="Please try again. You can also expand Show Details below or open the Log Folder (Settings → Advanced → Open log folder).",
        technical_detail=safe_detail,
        category="unknown",
    )
