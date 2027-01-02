"""
TubeDesk Cloud API client + lightweight audio extraction for hybrid mode.

Local/BYOK pipelines remain untouched; this module is used only when
execution mode is ``tubedesk_cloud``.

The desktop talks only over HTTPS to ``TUBEDESK_CLOUD_URL`` using the user's
``td_live_…`` key. No Appwrite SDK, project IDs, or server secrets belong here.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import httpx

from config import TUBEDESK_CLOUD_URL
from core.user_settings import load_user_settings
from core.video_editor import get_ffmpeg_path

ProgressCb = Optional[Callable[[float, str], None]]
CLOUD_TRANSCRIPT_CAP = 12000
CLOUD_EXTRA_CAP = 2000


def _plain_cap(value: Optional[str], limit: int) -> str:
    text = str(value or "")
    # Cloud owns XML wrapping. Desktop sends clean pre-capped text only.
    return text[:limit]

# Server enforces 4.2 MB; desktop chunks earlier so Vercel ~4.5 MB body limits stay safe.
MAX_AUDIO_BYTES = int(4.2 * 1024 * 1024)
CHUNK_TARGET_BYTES = int(3.8 * 1024 * 1024)

DEFAULT_PRICING: Dict[str, float] = {
    "transcribe_per_min": 1,
    "seo_per_video": 2,
    "thumbnail_per_image": 5,
}


class CloudAPIError(Exception):
    """Raised for non-success Cloud API responses."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 0,
        code: str = "",
        payload: Optional[Dict[str, Any]] = None,
        upgrade_url: str = "",
        credits_remaining: Optional[int] = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload if isinstance(payload, dict) else {}
        self.code = code or str(self.payload.get("code") or "") or _code_for_status(status_code)
        self.upgrade_url = (
            upgrade_url
            or str(self.payload.get("upgrade_url") or "")
        )
        rem = credits_remaining
        if rem is None and "credits_remaining" in self.payload:
            try:
                rem = int(self.payload["credits_remaining"])
            except (TypeError, ValueError):
                rem = None
        self.credits_remaining = rem


def _code_for_status(status: int) -> str:
    return {
        401: "unauthorized",
        402: "payment_required",
        413: "payload_too_large",
        429: "quota_exceeded",
        408: "timeout",
    }.get(status, "error")


def sanitize_job_title(name: Optional[str]) -> str:
    raw = (name or "").strip()
    if not raw:
        return ""
    base = Path(raw).name
    cleaned = "".join(ch for ch in base if ch.isprintable() and ch not in "\r\n\t")
    return cleaned.strip()[:200]


_DIFFUSION_NO_TEXT_SUFFIX = (
    "cinematic 16:9 YouTube thumbnail visual, high contrast, clean empty negative space "
    "for title placement, no text, no letters, no words, no numbers, no equations, no watermark"
)

_DIFFUSION_TEXT_PHRASES_RE = re.compile(
    r"""(?ix)
    \b(?:
        (?:bold|large|minimal|clean|big|huge)\s+text\s+overlay
        | minimal\s+overlay\s+text
        | text\s+overlay
        | overlay\s+text
        | math(?:ematics)?\s+equations?\s+on\s+(?:a\s+)?whiteboard
        | equations?\s+on\s+(?:a\s+)?whiteboard
        | whiteboard\s+(?:with\s+)?equations?
        | written\s+text
        | caption\s+text
        | title\s+text
        | headline\s+text
        | bold\s+minimal\s+text
        | with\s+(?:bold\s+|large\s+)?text
        | readable\s+text
        | bold\s+typography
        | typography
        | text\s+(?:saying|reading)\s+["'][^"']*["']
    )\b
    """
)


def sanitize_diffusion_prompt(raw_prompt: Optional[str]) -> str:
    """Strip Midjourney flags and conflicting text/whiteboard overlay phrases for diffusion models."""
    clean = str(raw_prompt or "")
    clean = re.sub(r"--\w+\s+\S+", "", clean)
    clean = re.sub(r"--\w+", "", clean)
    clean = _DIFFUSION_TEXT_PHRASES_RE.sub("", clean)
    clean = re.sub(r"\s*,\s*(?:,\s*)+", ", ", clean)
    clean = re.sub(r"\s{2,}", " ", clean)
    clean = clean.strip(" ,;:-.")
    if not clean:
        return f"Bold high-contrast YouTube thumbnail background, {_DIFFUSION_NO_TEXT_SUFFIX}"
    lower = clean.lower()
    if "no text" not in lower and "without text" not in lower:
        budget = max(80, 480 - len(_DIFFUSION_NO_TEXT_SUFFIX) - 2)
        if len(clean) > budget:
            clean = clean[:budget].rsplit(" ", 1)[0].strip(" ,;:-.")
        return f"{clean}, {_DIFFUSION_NO_TEXT_SUFFIX}"
    if "no equations" not in lower and len(clean) + 14 <= 480:
        clean = f"{clean}, no equations"
    return clean[:480].strip()


_UNICODE_PUNCT_TRANS = str.maketrans(
    {
        "\u2010": "-",  # hyphen
        "\u2011": "-",  # non-breaking hyphen (Gauss‑Jordan)
        "\u2012": "-",  # figure dash
        "\u2013": "-",  # en dash
        "\u2014": "-",  # em dash
        "\u2015": "-",  # horizontal bar
        "\u2212": "-",  # minus sign
        "\u2018": "'",  # left single quote
        "\u2019": "'",  # right single quote
        "\u201c": '"',  # left double quote
        "\u201d": '"',  # right double quote
        "\u00a0": " ",  # non-breaking space
        "\u2026": "...",  # ellipsis
    }
)


def sanitize_header_ascii(
    value: Optional[str],
    *,
    max_len: int = 200,
    fallback_prefix: str = "",
) -> str:
    """Return a strictly ASCII HTTP header value with no CR/LF control characters."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    normalized = unicodedata.normalize("NFKD", raw.translate(_UNICODE_PUNCT_TRANS))
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[\r\n\t]+", " ", ascii_only)
    cleaned = "".join(ch for ch in cleaned if 32 <= ord(ch) <= 126)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if cleaned and (not fallback_prefix or any(ch.isalnum() for ch in cleaned)):
        return cleaned[:max_len]
    if fallback_prefix:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
        return f"{fallback_prefix}-{digest}"[:max_len]
    return ""


def _ascii_filename(filename: Optional[str], default: str = "upload.bin") -> str:
    """Return an ASCII-safe multipart upload filename preserving extension."""
    raw = Path(str(filename or default)).name
    stem = Path(raw).stem
    suffix = sanitize_header_ascii(Path(raw).suffix, max_len=16)
    suffix = re.sub(r"[^A-Za-z0-9._-]", "", suffix)
    safe_stem = sanitize_header_ascii(stem, max_len=80, fallback_prefix="file")
    safe_stem = re.sub(r"[^A-Za-z0-9._ -]", "_", safe_stem).strip(" ._") or "file"
    return f"{safe_stem}{suffix}" if suffix else safe_stem


def _sanitize_headers(headers: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Ensure every HTTP header key and value is strictly pure ASCII."""
    if not headers:
        return {}
    clean: Dict[str, str] = {}
    for k, v in headers.items():
        key = sanitize_header_ascii(str(k), max_len=128)
        if not key:
            continue
        low = key.lower()
        if low == "idempotency-key":
            raw_v = str(v or "").strip()
            try:
                raw_v.encode("ascii")
                val = sanitize_header_ascii(raw_v, max_len=200)
            except UnicodeEncodeError:
                val = f"idem-{hashlib.sha256(raw_v.encode('utf-8')).hexdigest()[:32]}"
        elif low == "x-tubedesk-job":
            val = sanitize_header_ascii(str(v or ""), max_len=200, fallback_prefix="job")
        else:
            val = sanitize_header_ascii(str(v or ""), max_len=2048)
        if val:
            clean[key] = val
    return clean


def _unlink(path: Optional[str]) -> None:
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _run_ffmpeg(cmd: List[str], timeout: int = 600) -> subprocess.CompletedProcess:
    from core.win_process import low_priority_subprocess_kwargs

    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        **low_priority_subprocess_kwargs(),
    )


def probe_media_duration(path: str) -> float:
    """Return duration in seconds using ffmpeg -i stderr (ffprobe not required)."""
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg or not Path(path).exists():
        return 0.0
    result = _run_ffmpeg([ffmpeg, "-i", str(path)], timeout=30)
    blob = (result.stderr or "") + "\n" + (result.stdout or "")
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", blob)
    if not match:
        return 0.0
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


CHUNK_OVERLAP_SECONDS = 2.0


def extract_audio_for_cloud(
    video_path: str,
    *,
    preferred_format: str = "opus",
    sample_rate: int = 16000,
    bitrate_kbps: int = 24,
    progress_callback: ProgressCb = None,
) -> str:
    """
    Extract lightweight 16 kHz mono audio (~24 kbps Opus / 28 kbps MP3) for cloud upload.
    Prefer Opus; fall back to MP3. Caller must delete the file.
    """
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        raise CloudAPIError(
            "FFmpeg not found. Install imageio-ffmpeg or system ffmpeg.",
            status_code=0,
            code="ffmpeg_missing",
        )

    video = Path(video_path)
    if not video.exists():
        raise CloudAPIError(f"Video not found: {video_path}", code="video_missing")

    if progress_callback:
        progress_callback(0.05, "Extracting compressed audio for cloud upload…")

    bitrate_kbps = max(16, min(32, int(bitrate_kbps)))
    use_opus = preferred_format != "mp3"
    suffix = ".opus" if use_opus else ".mp3"
    fd, out_path = tempfile.mkstemp(prefix="tubedesk_audio_", suffix=suffix)
    os.close(fd)

    try:
        if use_opus:
            cmd = [
                ffmpeg, "-y", "-i", str(video),
                "-vn", "-ac", "1", "-ar", str(sample_rate),
                "-c:a", "libopus", "-b:a", f"{bitrate_kbps}k",
                out_path,
            ]
        else:
            cmd = [
                ffmpeg, "-y", "-i", str(video),
                "-vn", "-ac", "1", "-ar", str(sample_rate),
                "-c:a", "libmp3lame", "-b:a", "28k",
                out_path,
            ]

        result = _run_ffmpeg(cmd)
        if result.returncode != 0 or not Path(out_path).exists() or Path(out_path).stat().st_size < 200:
            if use_opus:
                _unlink(out_path)
                return extract_audio_for_cloud(
                    video_path,
                    preferred_format="mp3",
                    sample_rate=sample_rate,
                    bitrate_kbps=bitrate_kbps,
                    progress_callback=progress_callback,
                )
            err = (result.stderr or result.stdout or "ffmpeg failed")[-400:]
            raise CloudAPIError(f"Audio extraction failed: {err}", code="ffmpeg_failed")

        if progress_callback:
            size_kb = Path(out_path).stat().st_size // 1024
            progress_callback(0.15, f"Audio ready ({size_kb} KB) — preparing upload…")
        return out_path
    except CloudAPIError:
        _unlink(out_path)
        raise
    except Exception as e:
        _unlink(out_path)
        raise CloudAPIError(str(e), code="ffmpeg_failed") from e


def _encode_chunk(
    ffmpeg: str,
    source_path: str,
    *,
    start: float,
    duration: float,
    sample_rate: int = 16000,
) -> str:
    fd, out_path = tempfile.mkstemp(prefix="tubedesk_chunk_", suffix=".opus")
    os.close(fd)
    cmd = [
        ffmpeg, "-y",
        "-ss", f"{max(0.0, start):.3f}",
        "-t", f"{max(0.1, duration):.3f}",
        "-i", source_path,
        "-vn", "-ac", "1", "-ar", str(sample_rate),
        "-c:a", "libopus", "-b:a", "24k",
        out_path,
    ]
    result = _run_ffmpeg(cmd)
    if result.returncode != 0 or not Path(out_path).exists() or Path(out_path).stat().st_size < 200:
        # MP3 fallback for this slice
        _unlink(out_path)
        fd, out_path = tempfile.mkstemp(prefix="tubedesk_chunk_", suffix=".mp3")
        os.close(fd)
        cmd = [
            ffmpeg, "-y",
            "-ss", f"{max(0.0, start):.3f}",
            "-t", f"{max(0.1, duration):.3f}",
            "-i", source_path,
            "-vn", "-ac", "1", "-ar", str(sample_rate),
            "-c:a", "libmp3lame", "-b:a", "28k",
            out_path,
        ]
        result = _run_ffmpeg(cmd)
        if result.returncode != 0 or not Path(out_path).exists() or Path(out_path).stat().st_size < 200:
            _unlink(out_path)
            err = (result.stderr or result.stdout or "ffmpeg chunk failed")[-400:]
            raise CloudAPIError(f"Audio chunking failed: {err}", code="ffmpeg_failed")
    return out_path


def split_audio_for_cloud(
    audio_path: str,
    *,
    target_bytes: int = CHUNK_TARGET_BYTES,
    progress_callback: ProgressCb = None,
) -> List[Dict[str, Any]]:
    """
    Split extracted audio into sequential chunks under ``target_bytes``.

    Returns dicts: path, offset_seconds, duration_seconds, index, owned
    (owned=True means this function created the file and the caller must delete it).
    """
    src = Path(audio_path)
    if not src.exists():
        raise CloudAPIError(f"Audio not found: {audio_path}", code="ffmpeg_failed")

    size = src.stat().st_size
    duration = probe_media_duration(str(src))
    if size <= target_bytes:
        return [
            {
                "path": str(src),
                "offset_seconds": 0.0,
                "duration_seconds": duration,
                "index": 0,
                "owned": False,
            }
        ]

    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        raise CloudAPIError(
            "FFmpeg not found. Install imageio-ffmpeg or system ffmpeg.",
            code="ffmpeg_missing",
        )

    if duration <= 0:
        # Conservative fallback: assume ~18 kbps
        duration = max(1.0, (size * 8) / 18000.0)

    bytes_per_sec = size / max(duration, 0.1)
    chunk_seconds = max(20.0, (target_bytes * 0.90) / max(bytes_per_sec, 1.0))

    if progress_callback:
        progress_callback(0.18, f"Audio is {size / 1024 / 1024:.2f} MB — splitting into Vercel-safe chunks…")

    chunks: List[Dict[str, Any]] = []
    start = 0.0
    index = 0
    try:
        while start < duration - 0.05:
            remaining = duration - start
            length = min(chunk_seconds, remaining)
            # Shrink until the encoded slice is under the target.
            for _ in range(6):
                path = _encode_chunk(ffmpeg, str(src), start=start, duration=length)
                chunk_size = Path(path).stat().st_size
                if chunk_size <= target_bytes or length <= 8.0:
                    break
                _unlink(path)
                length = max(8.0, length * 0.7)
            else:
                path = _encode_chunk(ffmpeg, str(src), start=start, duration=length)
                chunk_size = Path(path).stat().st_size

            if chunk_size > MAX_AUDIO_BYTES:
                _unlink(path)
                raise CloudAPIError(
                    f"Audio chunk still exceeds Vercel-safe limit ({chunk_size / 1024 / 1024:.2f} MB).",
                    status_code=413,
                    code="payload_too_large",
                )

            actual_dur = probe_media_duration(path) or length
            has_more = (start + length) < (duration - 0.05)
            overlap_sec = CHUNK_OVERLAP_SECONDS if (has_more and length > CHUNK_OVERLAP_SECONDS + 2.0) else 0.0
            chunks.append(
                {
                    "path": path,
                    "offset_seconds": start,
                    "duration_seconds": actual_dur,
                    "overlap_seconds": overlap_sec,
                    "index": index,
                    "owned": True,
                }
            )
            start += max(4.0, length - overlap_sec) if has_more else length
            index += 1
            if progress_callback:
                progress_callback(
                    min(0.22, 0.18 + 0.04 * (start / max(duration, 1.0))),
                    f"Prepared chunk {index}…",
                )
        if not chunks:
            raise CloudAPIError("Audio chunking produced no output.", code="ffmpeg_failed")
        return chunks
    except Exception:
        for chunk in chunks:
            if chunk.get("owned"):
                _unlink(chunk.get("path"))
        raise


def _format_ts(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def merge_chunk_transcripts(parts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge sequential chunk transcripts, offsetting timestamps and deduplicating overlap zones."""
    texts: List[str] = []
    segments: List[Dict[str, Any]] = []
    duration = 0.0
    language = ""
    credits_charged = 0
    credits_remaining = None
    charged_any = False
    prev_max_end = 0.0

    def _norm_txt(val: str) -> str:
        return re.sub(r"\s+", " ", str(val or "").strip().lower()).strip(" .,!?;:")

    for p_idx, part in enumerate(parts):
        offset = float(part.get("offset_seconds") or 0.0)
        payload = part.get("result") or {}
        language = payload.get("language") or language
        chunk_dur = float(payload.get("duration") or part.get("duration_seconds") or 0.0)
        duration = max(duration, offset + chunk_dur)
        if payload.get("credits_charged") is not None:
            try:
                credits_charged += int(payload["credits_charged"])
                charged_any = True
            except (TypeError, ValueError):
                pass
        if payload.get("credits_remaining") is not None:
            credits_remaining = payload.get("credits_remaining")

        raw_segs = payload.get("segments") or []
        part_added_text: List[str] = []
        chunk_end_high = prev_max_end
        for seg in raw_segs:
            if not isinstance(seg, dict):
                continue
            start = float(seg.get("start") or 0.0) + offset
            end = float(seg.get("end") or start) + offset
            seg_text = str(seg.get("text") or "").strip()
            mid = 0.5 * (start + end)

            # Deduplicate 2s overlap zone cleanly without dropping real quiet speech
            if p_idx > 0 and prev_max_end > 0.0:
                if mid <= prev_max_end - 0.35:
                    continue
                if segments and start <= prev_max_end + 1.0:
                    if _norm_txt(seg_text) and _norm_txt(seg_text) == _norm_txt(segments[-1].get("text") or ""):
                        continue

            item = dict(seg)
            item["start"] = start
            item["end"] = end
            item["timestamp"] = _format_ts(start)
            segments.append(item)
            if seg_text:
                part_added_text.append(seg_text)
            chunk_end_high = max(chunk_end_high, end)

        prev_max_end = chunk_end_high
        if part_added_text:
            texts.append(" ".join(part_added_text))
        elif not raw_segs:
            text = (payload.get("text") or "").strip()
            if text:
                texts.append(text)

    timestamped = "\n".join(
        f"{seg.get('timestamp') or _format_ts(float(seg.get('start') or 0))} - {seg.get('text') or ''}".rstrip()
        for seg in segments
    )
    merged_text = " ".join(texts).strip()
    return {
        "text": merged_text,
        "timestamped_text": timestamped or merged_text,
        "segments": segments,
        "duration": duration,
        "language": language,
        "source": "tubedesk_cloud",
        "credits_charged": credits_charged if charged_any else None,
        "credits_remaining": credits_remaining,
        "chunk_count": len(parts),
    }


def _clean_non_json_body(text: str, status_code: int) -> str:
    raw = str(text or "").strip()
    if not raw:
        return f"TubeDesk Cloud returned an empty response (HTTP {status_code}). Please retry in a moment."
    lowered = raw.lower()
    if "<html" in lowered or "<!doctype" in lowered or "<head" in lowered or "<body" in lowered:
        return (
            f"TubeDesk Cloud returned an unexpected non-JSON response (HTTP {status_code}). "
            "Please retry in a moment."
        )
    plain = re.sub(r"<[^>]+>", " ", raw)
    plain = re.sub(r"\s{2,}", " ", plain).strip()
    if not plain:
        return (
            f"TubeDesk Cloud returned an unexpected non-JSON response (HTTP {status_code}). "
            "Please retry in a moment."
        )
    return plain[:260]


class TubeDeskCloudClient:
    """HTTP client for TubeDesk Cloud API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 120.0,
    ):
        settings = load_user_settings()
        self.api_key = (api_key if api_key is not None else settings.get("tubedesk_api_key") or "").strip()
        raw_base = (
            base_url
            or settings.get("tubedesk_cloud_url")
            or TUBEDESK_CLOUD_URL
            or "https://tubedesk-cloud.vercel.app"
        ).rstrip("/")
        from core.net_guard import is_safe_browser_url

        if not is_safe_browser_url(raw_base):
            raise ValueError("TubeDesk Cloud URL must use https:// (or http://127.0.0.1 / localhost in dev).")
        self.base_url = raw_base
        self.timeout = timeout
        self._last_status: Optional[Dict[str, Any]] = None
        self._last_credits_charged: Optional[int] = None
        self._last_credits_remaining: Optional[int] = None
        self._skills_cache: Optional[Dict[str, Any]] = None

    def _headers(self, job_title: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {sanitize_header_ascii(self.api_key, max_len=512)}",
            "Accept": "application/json",
            "User-Agent": "TubeDesk-Desktop/1.0",
        }
        title = sanitize_header_ascii(sanitize_job_title(job_title), max_len=200, fallback_prefix="job")
        if title:
            headers["X-TubeDesk-Job"] = title
        return headers

    def _candidate_urls(self, suffix: str) -> Tuple[str, str]:
        suffix = suffix if suffix.startswith("/") else f"/{suffix}"
        return (
            f"{self.base_url}/api/v1{suffix}",
            f"{self.base_url}/v1{suffix}",
        )

    def _prepare_request_kwargs(self, kwargs: Dict[str, Any]) -> Dict[str, Any]:
        req_kwargs = dict(kwargs)
        headers = _sanitize_headers(req_kwargs.get("headers"))
        if "json" in req_kwargs and req_kwargs["json"] is not None:
            payload = req_kwargs.pop("json")
            req_kwargs["content"] = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            # Ensure UTF-8 JSON content type (replace any existing case-variant)
            headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}
            headers["Content-Type"] = "application/json; charset=utf-8"
        if "files" in req_kwargs and isinstance(req_kwargs["files"], dict):
            safe_files: Dict[str, Any] = {}
            for field, spec in req_kwargs["files"].items():
                if isinstance(spec, tuple) and len(spec) >= 2:
                    fname = _ascii_filename(spec[0])
                    safe_files[field] = (fname,) + tuple(spec[1:])
                else:
                    safe_files[field] = spec
            req_kwargs["files"] = safe_files
        if headers:
            req_kwargs["headers"] = headers
        return req_kwargs

    def _request(
        self,
        method: str,
        suffix: str,
        *,
        timeout: Optional[float] = None,
        **kwargs: Any,
    ) -> httpx.Response:
        urls = self._candidate_urls(suffix)
        req_kwargs = self._prepare_request_kwargs(kwargs)
        last_resp: Optional[httpx.Response] = None
        with httpx.Client(timeout=timeout or self.timeout, follow_redirects=False) as client:
            for i, url in enumerate(urls):
                resp = client.request(method, url, **req_kwargs)
                last_resp = resp
                if resp.status_code != 404 or i == len(urls) - 1:
                    return resp
        assert last_resp is not None
        return last_resp

    def _raise_for_response(self, resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        payload: Dict[str, Any] = {}
        parsed_ok = False
        try:
            data = resp.json()
            if isinstance(data, dict):
                payload = data
                parsed_ok = True
            else:
                payload = {"message": _clean_non_json_body(str(data), resp.status_code)}
        except Exception:
            payload = {"message": _clean_non_json_body(resp.text, resp.status_code)}
        message = (
            payload.get("message")
            or payload.get("detail")
            or payload.get("error")
            or (resp.reason_phrase if parsed_ok else "")
            or f"HTTP {resp.status_code}"
        )
        raise CloudAPIError(
            str(message),
            status_code=resp.status_code,
            code=str(payload.get("code") or ""),
            payload=payload,
            upgrade_url=str(payload.get("upgrade_url") or ""),
        )

    def _parse_json_response(self, resp: httpx.Response, *, context: str = "Cloud request") -> Dict[str, Any]:
        try:
            data = resp.json()
        except ValueError as e:
            raise CloudAPIError(
                _clean_non_json_body(resp.text, resp.status_code),
                status_code=resp.status_code or 502,
                code="bad_response",
            ) from e
        if not isinstance(data, dict):
            raise CloudAPIError(
                f"{context} returned an unexpected response format.",
                status_code=resp.status_code or 502,
                code="bad_response",
            )
        return data

    def get_account_status(self) -> Dict[str, Any]:
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        try:
            resp = self._request("GET", "/account/status", timeout=min(30.0, self.timeout), headers=self._headers())
            self._raise_for_response(resp)
            data = self._parse_json_response(resp, context="Account status")
            self._last_status = data
            return self._last_status
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("Cloud request timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def get_usage(self, *, limit: int = 25) -> Dict[str, Any]:
        """GET /api/v1/usage — recent events + per-key spend breakdown."""
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        limit = max(1, min(100, int(limit)))
        try:
            resp = self._request(
                "GET",
                "/usage",
                timeout=min(30.0, self.timeout),
                headers=self._headers(),
                params={"limit": limit},
            )
            self._raise_for_response(resp)
            data = self._parse_json_response(resp, context="Usage history")
            return data
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("Cloud request timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def get_usage_history(self, limit: int = 25) -> Dict[str, Any]:
        """Alias used by the Usage & Cost Breakdown dialog."""
        return self.get_usage(limit=limit)

    def list_skills(self, force_refresh: bool = False) -> Dict[str, Any]:
        """GET /api/v1/skills — active Creator Skills unlocked for this key."""
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        if self._skills_cache is not None and not force_refresh:
            return self._skills_cache
        try:
            resp = self._request(
                "GET",
                "/skills",
                timeout=min(30.0, self.timeout),
                headers=self._headers(),
            )
            self._raise_for_response(resp)
            payload = self._parse_json_response(resp, context="Skills list")
            skills = payload.get("skills") if isinstance(payload.get("skills"), list) else []
            result = {
                "skills": [s for s in skills if isinstance(s, dict)],
                "key": payload.get("key") if isinstance(payload.get("key"), dict) else {},
                "owner": payload.get("owner") if isinstance(payload.get("owner"), dict) else {},
            }
            self._skills_cache = result
            return result
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("Cloud request timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def run_skill(
        self,
        skill_slug: str,
        transcript: Optional[str] = None,
        topic: Optional[str] = None,
        language: Optional[str] = None,
        channel_memory: Optional[Dict[str, Any]] = None,
        extra_context: Optional[str] = None,
        job_title: Optional[str] = None,
    ) -> Dict[str, Any]:
        """POST /api/v1/skills/run — execute one Creator Skill billed to this key."""
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        slug = (skill_slug or "").strip()
        if not slug:
            raise CloudAPIError("skill_slug is required.", status_code=400, code="error")
        title = sanitize_job_title(job_title)
        body = {
            "skill_slug": slug,
            "transcript": _plain_cap(transcript, CLOUD_TRANSCRIPT_CAP),
            "topic": topic or "",
            "language": language or "",
            "channel_memory": _compact_memory(channel_memory) if channel_memory else {},
            "extra_context": _plain_cap(extra_context, CLOUD_EXTRA_CAP),
            "job_title": title,
        }
        try:
            resp = self._request(
                "POST",
                "/skills/run",
                headers={**self._headers(job_title=title), "Content-Type": "application/json"},
                json=body,
            )
            self._raise_for_response(resp)
            payload = self._parse_json_response(resp, context="Skill run")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("Skill request timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

        data = payload if isinstance(payload, dict) else {}
        result = data.get("result")
        if not isinstance(result, dict):
            result = {"output": result} if result is not None else {}
        if data.get("credits_charged") is not None:
            try:
                self._last_credits_charged = int(data["credits_charged"])
            except (TypeError, ValueError):
                pass
        if data.get("credits_remaining") is not None:
            try:
                self._last_credits_remaining = int(data["credits_remaining"])
            except (TypeError, ValueError):
                pass
        return {
            "ok": bool(data.get("ok", True)),
            "skill_slug": data.get("skill_slug") or slug,
            "result": result,
            "credits_charged": data.get("credits_charged"),
            "credits_remaining": data.get("credits_remaining"),
            "key": data.get("key") if isinstance(data.get("key"), dict) else {},
            "owner": data.get("owner") if isinstance(data.get("owner"), dict) else {},
        }

    def _post_transcribe_chunk(
        self,
        audio_path: str,
        *,
        language: Optional[str],
        job_title: str,
        chunk_index: int,
        chunk_count: int,
        offset_seconds: float,
        prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        from core.language_support import normalize_language_code

        mime = "audio/mpeg" if audio_path.endswith(".mp3") else "audio/opus"
        filename = Path(audio_path).name
        audio_bytes = Path(audio_path).read_bytes()
        iso_lang = normalize_language_code(language)
        data = {
            "language": iso_lang or "",
            "job_title": job_title,
            "chunk_index": str(chunk_index),
            "chunk_count": str(chunk_count),
            "offset_seconds": f"{offset_seconds:.3f}",
        }
        if prompt:
            clean_prompt = re.sub(r"[\x00-\x1f\x7f<>]+", " ", str(prompt)).strip()[:220]
            if clean_prompt:
                data["prompt"] = clean_prompt
        try:
            files = {"audio": (_ascii_filename(filename, default="audio.opus"), audio_bytes, mime)}
            resp = self._request(
                "POST",
                "/transcribe",
                headers=self._headers(job_title=job_title),
                data=data,
                files=files,
            )
            self._raise_for_response(resp)
            return self._parse_json_response(resp, context="Transcription")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("Transcription timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def transcribe(
        self,
        video_path: str,
        *,
        language: Optional[str] = None,
        prompt: Optional[str] = None,
        job_title: Optional[str] = None,
        progress_callback: ProgressCb = None,
    ) -> Dict[str, Any]:
        temps: List[str] = []
        title = sanitize_job_title(job_title or Path(video_path).name)
        try:
            audio_path = extract_audio_for_cloud(
                video_path,
                preferred_format="opus",
                progress_callback=progress_callback,
            )
            temps.append(audio_path)
            chunks = split_audio_for_cloud(audio_path, progress_callback=progress_callback)
            for chunk in chunks:
                if chunk.get("owned") and chunk.get("path"):
                    temps.append(chunk["path"])

            parts: List[Dict[str, Any]] = []
            total = len(chunks)
            for chunk in chunks:
                idx = int(chunk.get("index") or 0)
                if progress_callback:
                    progress_callback(
                        0.25 + 0.65 * (idx / max(total, 1)),
                        f"Uploading audio chunk {idx + 1}/{total} to TubeDesk Cloud…",
                    )
                payload = self._post_transcribe_chunk(
                    chunk["path"],
                    language=language,
                    job_title=title,
                    chunk_index=idx,
                    chunk_count=total,
                    offset_seconds=float(chunk.get("offset_seconds") or 0.0),
                    prompt=prompt,
                )
                parts.append(
                    {
                        "offset_seconds": chunk.get("offset_seconds") or 0.0,
                        "duration_seconds": chunk.get("duration_seconds") or 0.0,
                        "result": _normalize_transcript(payload),
                    }
                )

            if progress_callback:
                progress_callback(0.95, "Cloud transcription complete")
            if total == 1:
                return parts[0]["result"]
            return merge_chunk_transcripts(parts)
        finally:
            for path in temps:
                _unlink(path)

    def generate_seo(
        self,
        *,
        filename: str,
        transcript: str,
        channel_memory: Optional[Dict[str, Any]] = None,
        language: Optional[str] = None,
        extra_instructions: Optional[str] = None,
        video_duration_seconds: float = 0,
        job_title: Optional[str] = None,
        audio_intelligence: Optional[Dict[str, Any]] = None,
        progress_callback: ProgressCb = None,
    ) -> Dict[str, Any]:
        if progress_callback:
            progress_callback(0.4, "Generating SEO via TubeDesk Cloud…")
        title = sanitize_job_title(job_title or filename)
        body: Dict[str, Any] = {
            "filename": filename,
            "transcript": _plain_cap(transcript, CLOUD_TRANSCRIPT_CAP),
            "channel_memory": _compact_memory(channel_memory),
            "language": language or "",
            "extra_instructions": _plain_cap(extra_instructions, CLOUD_EXTRA_CAP),
            "duration_seconds": video_duration_seconds,
            "job_title": title,
        }
        if isinstance(audio_intelligence, dict) and audio_intelligence:
            body["audio_intelligence"] = audio_intelligence
        try:
            resp = self._request(
                "POST",
                "/seo/generate",
                headers={**self._headers(job_title=title), "Content-Type": "application/json"},
                json=body,
            )
            self._raise_for_response(resp)
            payload = self._parse_json_response(resp, context="SEO generation")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("SEO request timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

        if progress_callback:
            progress_callback(0.9, "Cloud SEO ready")
        return _normalize_seo(payload)

    def generate_thumbnail(
        self,
        *,
        prompt: str,
        output_path: str,
        character_image_path: Optional[str] = None,
        job_title: Optional[str] = None,
        progress_callback: ProgressCb = None,
    ) -> Tuple[bool, str]:
        if progress_callback:
            progress_callback(0.2, "Generating thumbnail via TubeDesk Cloud…")

        title = sanitize_job_title(job_title or Path(output_path).stem)
        safe_prompt = sanitize_diffusion_prompt(prompt)
        files: Dict[str, Any] = {}
        data = {"prompt": safe_prompt, "job_title": title}
        try:
            if character_image_path and os.path.exists(character_image_path):
                files["character"] = (
                    _ascii_filename(Path(character_image_path).name, default="character.png"),
                    Path(character_image_path).read_bytes(),
                    "application/octet-stream",
                )
            resp = self._request(
                "POST",
                "/thumbnail/generate",
                headers=self._headers(job_title=title),
                data=data,
                files=files or None,
            )
            self._raise_for_response(resp)
            content_type = resp.headers.get("content-type", "")
            charged_hdr = resp.headers.get("X-Credits-Charged") or resp.headers.get("x-credits-charged")
            remaining_hdr = resp.headers.get("X-Credits-Remaining") or resp.headers.get("x-credits-remaining")
            if charged_hdr is not None:
                try:
                    self._last_credits_charged = int(charged_hdr)
                except (TypeError, ValueError):
                    self._last_credits_charged = None
            if "application/json" in content_type:
                payload = resp.json()
                import base64
                b64 = payload.get("image_base64") or payload.get("data")
                if not b64:
                    raise CloudAPIError("Cloud thumbnail response missing image data.", code="bad_response")
                raw = base64.b64decode(b64)
                if remaining_hdr is None and payload.get("credits_remaining") is not None:
                    remaining_hdr = str(payload.get("credits_remaining"))
            else:
                raw = resp.content
            if remaining_hdr is not None:
                try:
                    self._last_credits_remaining = int(remaining_hdr)
                except (TypeError, ValueError):
                    self._last_credits_remaining = None
            if not raw or len(raw) < 500:
                raise CloudAPIError("Cloud thumbnail was empty.", code="bad_response")
            out_file = Path(output_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(raw)
            # Center-crop near-square outputs (e.g. Cloudflare FLUX 1024x1024) to crisp 16:9 1280x720.
            try:
                from PIL import Image

                with Image.open(out_file) as img:
                    w, h = img.size
                    target_ratio = 16.0 / 9.0
                    if w >= 512 and h > 0 and abs((w / h) - target_ratio) > 0.12:
                        cur_ratio = w / h
                        rgb = img.convert("RGB")
                        if cur_ratio < target_ratio:
                            crop_h = max(1, int(round(w / target_ratio)))
                            top = max(0, (h - crop_h) // 2)
                            rgb = rgb.crop((0, top, w, top + crop_h))
                        else:
                            crop_w = max(1, int(round(h * target_ratio)))
                            left = max(0, (w - crop_w) // 2)
                            rgb = rgb.crop((left, 0, left + crop_w, h))
                        rgb = rgb.resize((1280, 720), Image.Resampling.LANCZOS)
                        rgb.save(str(out_file), format="JPEG", quality=95)
            except Exception:
                pass
            if progress_callback:
                progress_callback(1.0, "Cloud thumbnail saved")
            return True, output_path
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("Thumbnail request timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def init_youtube_oauth(self, *, callback_port: int, state: str) -> Dict[str, Any]:
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        try:
            resp = self._request(
                "POST",
                "/youtube/oauth/init",
                timeout=min(30.0, self.timeout),
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"callback_port": int(callback_port), "state": str(state)},
            )
            self._raise_for_response(resp)
            return self._parse_json_response(resp, context="YouTube OAuth init")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("YouTube OAuth init timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def redeem_youtube_oauth(self, handoff: str) -> Dict[str, Any]:
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        try:
            resp = self._request(
                "POST",
                "/youtube/oauth/redeem",
                timeout=min(30.0, self.timeout),
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"handoff": str(handoff)},
            )
            self._raise_for_response(resp)
            return self._parse_json_response(resp, context="YouTube OAuth redeem")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("YouTube OAuth redeem timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def refresh_youtube_oauth(self, refresh_token: str, token_binding: str = "") -> Dict[str, Any]:
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        try:
            resp = self._request(
                "POST",
                "/youtube/oauth/refresh",
                timeout=min(30.0, self.timeout),
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"refresh_token": str(refresh_token), "token_binding": str(token_binding or "")},
            )
            self._raise_for_response(resp)
            return self._parse_json_response(resp, context="YouTube OAuth refresh")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("YouTube OAuth refresh timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def revoke_youtube_oauth(self, token: str, token_binding: str = "") -> Dict[str, Any]:
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        try:
            resp = self._request(
                "POST",
                "/youtube/oauth/revoke",
                timeout=min(30.0, self.timeout),
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"token": str(token), "refresh_token": str(token), "token_binding": str(token_binding or "")},
            )
            self._raise_for_response(resp)
            return self._parse_json_response(resp, context="YouTube OAuth revoke")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("YouTube OAuth revoke timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e

    def optimize_channel_profile(
        self,
        payload: Dict[str, Any],
        *,
        job_title: str = "Channel DNA",
    ) -> Dict[str, Any]:
        """POST /api/v1/channel/optimize-profile — plain pre-capped JSON; Cloud wraps XML."""
        if not self.api_key:
            raise CloudAPIError(
                "TubeDesk API key is missing.",
                status_code=401,
                code="unauthorized",
            )
        clean_body = {
            "channel_name": _plain_cap(payload.get("channel_name"), 120),
            "niche": _plain_cap(payload.get("niche"), 200),
            "primary_language": _plain_cap(payload.get("primary_language") or "Auto-Detect", 64),
            "target_audience": _plain_cap(payload.get("target_audience"), 300),
            "voice_tone": _plain_cap(payload.get("voice_tone") or "Educational", 64),
            "thumbnail_style": _plain_cap(payload.get("thumbnail_style"), 300),
            "rough_notes": _plain_cap(payload.get("rough_notes"), 1500),
            "job_title": sanitize_job_title(job_title) or "Channel DNA",
        }
        raw_snapshot = payload.get("youtube_snapshot")
        if isinstance(raw_snapshot, dict) and raw_snapshot:
            def _safe_nonneg_int(val: Any) -> int:
                try:
                    num = int(val)
                    return num if num >= 0 else 0
                except (TypeError, ValueError):
                    return 0

            recent_items: List[Dict[str, Any]] = []
            raw_videos = raw_snapshot.get("recent_videos")
            if isinstance(raw_videos, list):
                for vid in raw_videos[:15]:
                    if not isinstance(vid, dict):
                        continue
                    v_title = _plain_cap(vid.get("title"), 140).strip()
                    if not v_title:
                        continue
                    v_tags = [
                        _plain_cap(t, 40).strip()
                        for t in (vid.get("tags") if isinstance(vid.get("tags"), list) else [])
                        if _plain_cap(t, 40).strip()
                    ][:8]
                    recent_items.append(
                        {
                            "title": v_title,
                            "tags": v_tags,
                            "views": _safe_nonneg_int(vid.get("views")),
                        }
                    )

            raw_kw = raw_snapshot.get("keywords")
            clean_body["youtube_snapshot"] = {
                "channel_title": _plain_cap(raw_snapshot.get("channel_title"), 120).strip(),
                "description": _plain_cap(raw_snapshot.get("description"), 800).strip(),
                "country": _plain_cap(raw_snapshot.get("country"), 16).strip(),
                "language": _plain_cap(raw_snapshot.get("language"), 64).strip(),
                "subscriber_count": _safe_nonneg_int(raw_snapshot.get("subscriber_count")),
                "video_count": _safe_nonneg_int(raw_snapshot.get("video_count")),
                "keywords": [
                    _plain_cap(k, 48).strip()
                    for k in (raw_kw if isinstance(raw_kw, list) else [])
                    if _plain_cap(k, 48).strip()
                ][:12],
                "recent_videos": recent_items,
            }
        try:
            resp = self._request(
                "POST",
                "/channel/optimize-profile",
                timeout=min(60.0, self.timeout),
                headers={**self._headers(clean_body["job_title"]), "Content-Type": "application/json"},
                json=clean_body,
            )
            if resp.status_code == 404:
                raise CloudAPIError(
                    "Cloud Channel DNA Optimizer isn't enabled on this server yet. "
                    "You can save your profile manually right now, or connect a free Groq/Gemini key.",
                    status_code=404,
                    code="endpoint_not_deployed",
                )
            self._raise_for_response(resp)
            data = self._parse_json_response(resp, context="Channel DNA optimizer")
        except CloudAPIError:
            raise
        except httpx.TimeoutException as e:
            raise CloudAPIError("Channel DNA optimizer timed out.", status_code=408, code="timeout") from e
        except httpx.HTTPError as e:
            raise CloudAPIError(f"Network error: {e}", code="network") from e
        self._last_credits_charged = data.get("credits_charged")
        if data.get("credits_remaining") is not None:
            try:
                self._last_credits_remaining = int(data["credits_remaining"])
            except (TypeError, ValueError):
                pass
        return data

    @property
    def last_status(self) -> Optional[Dict[str, Any]]:
        return self._last_status

    @property
    def last_credits_charged(self) -> Optional[int]:
        return self._last_credits_charged

    @property
    def last_credits_remaining(self) -> Optional[int]:
        return self._last_credits_remaining


def _compact_memory(memory: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not memory or not isinstance(memory, dict):
        return {}
    return {
        "entity": memory.get("entity") or {},
        "flavour": memory.get("flavour") or {},
        "topics": {
            "pillars": (memory.get("topics") or {}).get("pillars") or [],
            "frequent_topics": (memory.get("topics") or {}).get("frequent_topics") or [],
        },
        "tags": {
            "top_tags": (memory.get("tags") or {}).get("top_tags") or [],
            "index_terms": (memory.get("tags") or {}).get("index_terms") or [],
        },
        "agent_brief": (memory.get("agent_brief") or "")[:2500],
        "seo_directives": (memory.get("seo_directives") or "")[:1500],
    }


def _normalize_transcript(payload: Dict[str, Any]) -> Dict[str, Any]:
    text = payload.get("text") or payload.get("transcript") or ""
    timestamped = payload.get("timestamped_text") or text
    segments = payload.get("segments") or []
    duration = float(payload.get("duration") or payload.get("duration_seconds") or 0)
    language = payload.get("language") or ""
    return {
        "text": text,
        "timestamped_text": timestamped,
        "segments": segments,
        "duration": duration,
        "language": language,
        "source": "tubedesk_cloud",
        "credits_charged": payload.get("credits_charged"),
        "credits_remaining": payload.get("credits_remaining"),
    }


def _normalize_seo(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "title": payload.get("title") or "Untitled Video",
        "summary": payload.get("summary") or "",
        "description": payload.get("description") or "",
        "tags": payload.get("tags") or "",
        "thumbnail_prompt": payload.get("thumbnail_prompt") or "",
        "category_suggestion": payload.get("category_suggestion") or "Education",
        "title_variants": payload.get("title_variants") if isinstance(payload.get("title_variants"), list) else [],
        "viral_clips": payload.get("viral_clips") if isinstance(payload.get("viral_clips"), list) else [],
        "source": "tubedesk_cloud",
        "credits_charged": payload.get("credits_charged"),
        "credits_remaining": payload.get("credits_remaining"),
    }


def pricing_from_status(status: Optional[Dict[str, Any]]) -> Dict[str, float]:
    out = dict(DEFAULT_PRICING)
    pricing = (status or {}).get("pricing") if isinstance(status, dict) else None
    if isinstance(pricing, dict):
        for key in DEFAULT_PRICING:
            if key in pricing:
                try:
                    out[key] = float(pricing[key])
                except (TypeError, ValueError):
                    pass
    return out


def format_pricing_reference(status: Optional[Dict[str, Any]] = None) -> str:
    p = pricing_from_status(status)
    t = int(p["transcribe_per_min"]) if p["transcribe_per_min"] == int(p["transcribe_per_min"]) else p["transcribe_per_min"]
    s = int(p["seo_per_video"]) if p["seo_per_video"] == int(p["seo_per_video"]) else p["seo_per_video"]
    th = int(p["thumbnail_per_image"]) if p["thumbnail_per_image"] == int(p["thumbnail_per_image"]) else p["thumbnail_per_image"]
    return f"Transcribe: {t} cr/min · SEO: {s} cr · Thumbnail: {th} cr"


def estimate_transcribe_credits(duration_seconds: float, pricing: Optional[Dict[str, float]] = None) -> int:
    p = pricing or DEFAULT_PRICING
    minutes = max(1, math.ceil(max(0.0, float(duration_seconds or 0.0)) / 60.0))
    return max(1, int(math.ceil(minutes * float(p.get("transcribe_per_min") or 1))))


def estimate_queue_credits(
    videos: Sequence[Dict[str, Any]],
    *,
    do_transcribe: bool = True,
    do_seo: bool = True,
    do_thumbnail: bool = True,
    status: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    pricing = pricing_from_status(status)
    transcribe = 0
    seo = 0
    thumbnail = 0
    selected = 0
    for video in videos:
        if video.get("selected") is False:
            continue
        selected += 1
        duration = float(video.get("duration") or 0.0)
        if duration <= 0:
            size_mb = float(video.get("size_mb") or 0.0)
            duration = max(60.0, size_mb * 8.0)  # rough fallback when probe is skipped
        if do_transcribe:
            transcribe += estimate_transcribe_credits(duration, pricing)
        if do_seo:
            seo += int(pricing["seo_per_video"])
        if do_thumbnail:
            thumbnail += int(pricing["thumbnail_per_image"])
    total = transcribe + seo + thumbnail
    return {
        "videos": selected,
        "transcribe": transcribe,
        "seo": seo,
        "thumbnail": thumbnail,
        "total": total,
        "pricing": pricing,
    }


def format_engine_banner(*, cloud: bool, status: Optional[Dict[str, Any]] = None, verified: bool = False) -> str:
    if not cloud:
        return "Active: Local / BYOK — Uses your PC + your own Groq key (0 TubeDesk Cloud credits)"
    if not verified or not status:
        return "Active: TubeDesk Cloud — Key not verified yet. Click Verify Key to load owner, label, and credits."
    key = status.get("key") if isinstance(status.get("key"), dict) else {}
    owner = status.get("owner") if isinstance(status.get("owner"), dict) else {}
    label = (key.get("label") or "unnamed key").strip()
    preview = (key.get("preview") or "td_live_…").strip()
    email = (owner.get("email") or "unknown account").strip()
    credits = status.get("credits_remaining")
    credits_txt = f"{credits} credits left" if credits is not None else "credits unknown"
    return (
        f"Active: TubeDesk Cloud — Key: '{label}' ({preview}) • Account: {email} • {credits_txt}"
    )


def format_account_badge(status: Optional[Dict[str, Any]]) -> str:
    if not status:
        return "Cloud · —"
    key = status.get("key") if isinstance(status.get("key"), dict) else {}
    label = (key.get("label") or "").strip() or (status.get("plan") or "cloud")
    credits = status.get("credits_remaining")
    if credits is not None:
        return f"Cloud: {label} · {credits} cr"
    return f"Cloud: {label}"


def format_cloud_tooltip(status: Optional[Dict[str, Any]]) -> str:
    if not status:
        return "TubeDesk Cloud — verify your key in Settings"
    key = status.get("key") if isinstance(status.get("key"), dict) else {}
    owner = status.get("owner") if isinstance(status.get("owner"), dict) else {}
    lines = []
    if owner.get("email"):
        lines.append(f"Account: {owner.get('email')}")
    if key.get("preview"):
        lines.append(f"Key: {key.get('preview')}")
    if key.get("label"):
        lines.append(f"Label: {key.get('label')}")
    if status.get("trial_active"):
        ends = status.get("trial_ends_at") or ""
        lines.append(f"Trial ends: {ends[:19] if isinstance(ends, str) else 'active'}")
    elif status.get("plan"):
        lines.append(f"Plan: {status.get('plan')}")
    if key.get("credits_spent_by_this_key") is not None:
        lines.append(f"This key spent: {key.get('credits_spent_by_this_key')} cr")
    lines.append("Click for Usage & Cost Breakdown")
    return "\n".join(lines)


def format_cost_receipt(
    *,
    job_title: str,
    action: str,
    credits_charged: Optional[Any],
    credits_remaining: Optional[Any] = None,
    key_label: str = "",
) -> str:
    charged = credits_charged if credits_charged is not None else "?"
    parts = [f"Receipt · {sanitize_job_title(job_title) or job_title}", action, f"{charged} cr"]
    if key_label:
        parts.append(f"key '{key_label}'")
    if credits_remaining is not None:
        parts.append(f"{credits_remaining} left")
    return " · ".join(str(p) for p in parts)
