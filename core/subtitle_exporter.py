"""Standards-compliant SRT/VTT export from Whisper/Cloud segments or plain text."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

WRAP_WIDTH = 42
MAX_LINES = 2
_LANG_ALIASES = {
    "bengali": "bn",
    "bangla": "bn",
    "banglish": "bn",
    "english": "en",
    "hindi": "hi",
    "auto": "en",
    "auto-detect": "en",
    "unknown": "en",
    "und": "en",
}
_BCP47_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")


def normalize_caption_language(value: Any) -> str:
    raw = str(value or "").strip().replace("_", "-")
    lowered = raw.lower()
    if not lowered or lowered in {"auto", "auto-detect", "unknown", "none", "null"}:
        return "en"
    if lowered in _LANG_ALIASES:
        return _LANG_ALIASES[lowered]
    parts = [p for p in raw.split("-") if p]
    if not parts:
        return "en"
    lang = parts[0].lower()
    if not (2 <= len(lang) <= 3 and lang.isalpha()):
        if len(lowered) >= 2 and lowered[:2].isalpha():
            return lowered[:2]
        return "en"
    out = [lang]
    for part in parts[1:]:
        if len(part) == 2 and part.isalpha():
            out.append(part.upper())
        elif len(part) == 4 and part.isalpha():
            out.append(part.title())
        elif part.isalnum() and 2 <= len(part) <= 8:
            out.append(part)
        else:
            return lang
    tag = "-".join(out)
    return tag if _BCP47_RE.match(tag.lower()) else lang


def transcript_plain_text(transcript: Any) -> str:
    if transcript is None:
        return ""
    if isinstance(transcript, str):
        return transcript
    if isinstance(transcript, dict):
        text = transcript.get("text") or transcript.get("transcript") or ""
        if str(text).strip():
            return str(text)
        segs = transcript.get("segments") or []
        parts = [str(s.get("text") or "").strip() for s in segs if isinstance(s, dict)]
        return " ".join(p for p in parts if p)
    return str(transcript)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _split_plain_text(text: str) -> List[str]:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    chunks = re.split(r"(?<=[\.!?।])\s+", cleaned)
    out: List[str] = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        if len(chunk) <= WRAP_WIDTH * MAX_LINES:
            out.append(chunk)
            continue
        words = chunk.split(" ")
        buf = ""
        for word in words:
            trial = f"{buf} {word}".strip()
            if len(trial) <= WRAP_WIDTH * MAX_LINES:
                buf = trial
            else:
                if buf:
                    out.append(buf)
                buf = word
        if buf:
            out.append(buf)
    return out


def estimate_segments_from_text(text: str, duration: float) -> List[Dict[str, Any]]:
    chunks = _split_plain_text(text)
    if not chunks:
        return []
    total_chars = sum(max(1, len(c)) for c in chunks)
    span = max(float(duration or 0.0), float(len(chunks)))
    cursor = 0.0
    segments: List[Dict[str, Any]] = []
    for chunk in chunks:
        weight = max(1, len(chunk)) / total_chars
        length = max(0.8, span * weight)
        start = cursor
        end = min(span, cursor + length)
        if end <= start:
            end = start + 0.8
        segments.append({"start": start, "end": end, "text": chunk})
        cursor = end
    if segments:
        segments[-1]["end"] = max(segments[-1]["end"], span)
    return segments


def normalize_segments(
    transcript: Any = None,
    *,
    segments: Optional[Sequence[Dict[str, Any]]] = None,
    text: str = "",
    duration: float = 0.0,
) -> List[Dict[str, Any]]:
    raw: List[Dict[str, Any]] = []
    if segments:
        raw = [s for s in segments if isinstance(s, dict)]
    elif isinstance(transcript, dict):
        raw = [s for s in (transcript.get("segments") or []) if isinstance(s, dict)]
        text = text or transcript_plain_text(transcript)
        duration = duration or _as_float(transcript.get("duration"))
    elif isinstance(transcript, str):
        text = transcript
    if raw:
        cleaned: List[Dict[str, Any]] = []
        for seg in raw:
            body = str(seg.get("text") or "").strip()
            if not body:
                continue
            start = _as_float(seg.get("start"))
            end = _as_float(seg.get("end"), start + 1.0)
            if end <= start:
                end = start + 0.8
            cleaned.append({"start": start, "end": end, "text": body})
        if cleaned:
            return cleaned
    return estimate_segments_from_text(text or transcript_plain_text(transcript), duration)


def wrap_caption_text(text: str, width: int = WRAP_WIDTH, max_lines: int = MAX_LINES) -> str:
    words = re.sub(r"\s+", " ", (text or "").strip()).split(" ")
    if not words or words == [""]:
        return ""
    lines: List[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if len(trial) <= width:
            current = trial
            continue
        if current:
            lines.append(current)
        current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
    # If leftover words remain, append them to the last line rather than dropping speech.
    used = " ".join(lines)
    leftover = " ".join(words)[len(used) :].strip()
    if leftover and lines:
        lines[-1] = f"{lines[-1]} {leftover}".strip()
        if len(lines[-1]) > width * 2:
            lines[-1] = lines[-1][: width * 2].rstrip()
    return "\n".join(lines)


def format_srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(float(seconds) * 1000.0)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def format_vtt_timestamp(seconds: float) -> str:
    return format_srt_timestamp(seconds).replace(",", ".")


def segments_to_srt(segments: Sequence[Dict[str, Any]]) -> str:
    blocks: List[str] = []
    index = 1
    for seg in segments:
        body = wrap_caption_text(str(seg.get("text") or ""))
        if not body:
            continue
        start = format_srt_timestamp(_as_float(seg.get("start")))
        end = format_srt_timestamp(_as_float(seg.get("end")))
        blocks.append(f"{index}\n{start} --> {end}\n{body}")
        index += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def segments_to_vtt(segments: Sequence[Dict[str, Any]]) -> str:
    blocks = ["WEBVTT", ""]
    for seg in segments:
        body = wrap_caption_text(str(seg.get("text") or ""))
        if not body:
            continue
        start = format_vtt_timestamp(_as_float(seg.get("start")))
        end = format_vtt_timestamp(_as_float(seg.get("end")))
        blocks.append(f"{start} --> {end}\n{body}")
        blocks.append("")
    return "\n".join(blocks).rstrip() + "\n"


def write_caption_files(
    dest_dir: Union[str, Path],
    transcript: Any,
    *,
    basename: str = "captions",
) -> Dict[str, str]:
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    language = "en"
    duration = 0.0
    if isinstance(transcript, dict):
        language = normalize_caption_language(transcript.get("language"))
        duration = _as_float(transcript.get("duration"))
    segments = normalize_segments(transcript, duration=duration)
    srt_path = folder / f"{basename}.srt"
    vtt_path = folder / f"{basename}.vtt"
    srt_path.write_text(segments_to_srt(segments), encoding="utf-8")
    vtt_path.write_text(segments_to_vtt(segments), encoding="utf-8")
    lang_path = folder / f"{basename}.lang"
    lang_path.write_text(language, encoding="utf-8")
    return {
        "srt": str(srt_path.resolve()),
        "vtt": str(vtt_path.resolve()),
        "language": language,
    }


def find_caption_files(video_path: Union[str, Path], extra_dirs: Optional[Iterable[Union[str, Path]]] = None) -> Dict[str, str]:
    video = Path(video_path)
    dirs = [video.parent]
    for extra in extra_dirs or []:
        if extra:
            dirs.append(Path(extra))
    found: Dict[str, str] = {}
    for folder in dirs:
        srt = folder / "captions.srt"
        vtt = folder / "captions.vtt"
        lang = folder / "captions.lang"
        if srt.is_file() and "srt" not in found:
            found["srt"] = str(srt)
        if vtt.is_file() and "vtt" not in found:
            found["vtt"] = str(vtt)
        if lang.is_file() and "language" not in found:
            found["language"] = lang.read_text(encoding="utf-8").strip()
    return found


_SRT_TS = re.compile(
    r"(?P<h>\d{2}):(?P<m>\d{2}):(?P<s>\d{2})[,.](?P<ms>\d{3})"
)


def parse_srt_timestamp(stamp: str) -> float:
    match = _SRT_TS.search(stamp or "")
    if not match:
        return 0.0
    return (
        int(match.group("h")) * 3600
        + int(match.group("m")) * 60
        + int(match.group("s"))
        + int(match.group("ms")) / 1000.0
    )


def parse_srt(content: str) -> List[Dict[str, Any]]:
    blocks = re.split(r"\n\s*\n", (content or "").replace("\r\n", "\n").strip())
    cues: List[Dict[str, Any]] = []
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip() != ""]
        if not lines:
            continue
        if lines[0].strip().isdigit():
            lines = lines[1:]
        if not lines or "-->" not in lines[0]:
            continue
        left, right = [p.strip() for p in lines[0].split("-->", 1)]
        cues.append(
            {
                "start": parse_srt_timestamp(left),
                "end": parse_srt_timestamp(right.split(" ")[0]),
                "text": "\n".join(lines[1:]).strip(),
            }
        )
    return cues


def shift_srt_for_clip(content: str, clip_start: float, clip_end: float) -> str:
    shifted: List[Dict[str, Any]] = []
    for cue in parse_srt(content):
        if cue["end"] <= clip_start or cue["start"] >= clip_end:
            continue
        start = max(0.0, cue["start"] - clip_start)
        end = max(start + 0.04, min(clip_end, cue["end"]) - clip_start)
        shifted.append({"start": start, "end": end, "text": cue["text"]})
    return segments_to_srt(shifted)
