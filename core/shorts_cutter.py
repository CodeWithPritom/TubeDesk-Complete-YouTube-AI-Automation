"""Local 9:16 Shorts cutter using bundled FFmpeg."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.file_manager import sanitize_filename
from core.subtitle_exporter import shift_srt_for_clip
from core.video_editor import get_ffmpeg_path
from core.win_process import low_priority_subprocess_kwargs, windows_no_window_kwargs

ProgressCb = Optional[Callable[[float, str], None]]
CancelCb = Optional[Callable[[], bool]]

FRAME_BLUR = "blur_pad"
FRAME_CROP = "center_crop"
SUBTITLE_STYLE = (
    "FontSize=16,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
    "BorderStyle=1,Outline=2,Alignment=2,MarginV=55"
)

_FILTERS_CACHE: Optional[str] = None


class ShortsCancelled(Exception):
    """Raised when the user cancels a Shorts render."""


def parse_timecode(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    text = str(value).strip().replace(",", ".")
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return max(0.0, float(text))
    parts = text.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return 0.0
    if len(nums) == 3:
        return max(0.0, nums[0] * 3600 + nums[1] * 60 + nums[2])
    if len(nums) == 2:
        return max(0.0, nums[0] * 60 + nums[1])
    return 0.0


def format_mmss(seconds: float) -> str:
    total = max(0, int(round(float(seconds))))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def duration_flag(seconds: float) -> str:
    if seconds > 180:
        return "over_shorts_max"
    if seconds > 60:
        return "over_60"
    return "ok"


def _clip_from_mapping(item: Dict[str, Any], index: int) -> Optional[Dict[str, Any]]:
    start = item.get("start", item.get("start_time", item.get("start_seconds", item.get("from"))))
    end = item.get("end", item.get("end_time", item.get("end_seconds", item.get("to"))))
    title = item.get("title") or item.get("hook") or item.get("name") or f"Clip {index}"
    start_s = parse_timecode(start)
    end_s = parse_timecode(end)
    if end_s <= start_s:
        dur = parse_timecode(item.get("duration") or item.get("length"))
        if dur > 0:
            end_s = start_s + dur
    if end_s <= start_s:
        return None
    return {
        "title": str(title).strip() or f"Clip {index}",
        "start": start_s,
        "end": end_s,
        "framing": item.get("framing") or FRAME_BLUR,
    }


def parse_skill_clips(result: Any) -> List[Dict[str, Any]]:
    clips: List[Dict[str, Any]] = []
    payload = result
    if isinstance(result, dict):
        for key in ("clips", "moments", "shorts", "items", "candidates"):
            if isinstance(result.get(key), list):
                payload = result.get(key)
                break
        else:
            nested = result.get("result")
            if nested is not None and nested is not result:
                return parse_skill_clips(nested)
    if isinstance(payload, list):
        for i, item in enumerate(payload, start=1):
            if isinstance(item, dict):
                clip = _clip_from_mapping(item, i)
                if clip:
                    clips.append(clip)
            elif isinstance(item, str):
                clips.extend(parse_skill_clips(item))
        if clips:
            return clips
    text = payload if isinstance(payload, str) else ""
    if isinstance(result, dict) and not text:
        text = str(result.get("markdown") or result.get("text") or "")
    pattern = re.compile(
        r"(?P<start>\d{1,2}:\d{2}(?::\d{2})?)\s*[-–to]+\s*(?P<end>\d{1,2}:\d{2}(?::\d{2})?)\s*[:\-]?\s*(?P<title>[^\n]+)?",
        re.I,
    )
    for i, match in enumerate(pattern.finditer(text or ""), start=1):
        start_s = parse_timecode(match.group("start"))
        end_s = parse_timecode(match.group("end"))
        if end_s <= start_s:
            continue
        title = (match.group("title") or f"Clip {i}").strip(" -:\t")
        clips.append({"title": title or f"Clip {i}", "start": start_s, "end": end_s, "framing": FRAME_BLUR})
    return clips


def build_filtergraph(framing: str, *, burn_subtitles: bool = False) -> str:
    style = FRAME_CROP if framing == FRAME_CROP else FRAME_BLUR
    if style == FRAME_CROP:
        graph = (
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,setsar=1,format=yuv420p[v]"
        )
    else:
        graph = (
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=20:10[bg];"
            "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]"
        )
    if burn_subtitles:
        graph = graph.replace(
            "format=yuv420p[v]",
            f"format=yuv420p,subtitles=clip_sub.srt:force_style='{SUBTITLE_STYLE}'[v]",
        )
    return graph


def build_ffmpeg_command(
    *,
    ffmpeg: str,
    input_path: str,
    output_path: str,
    start: float,
    duration: float,
    framing: str,
    burn_subtitles: bool = False,
) -> List[str]:
    graph = build_filtergraph(framing, burn_subtitles=burn_subtitles)
    return [
        ffmpeg,
        "-y",
        "-nostdin",
        "-ss",
        f"{max(0.0, float(start)):.3f}",
        "-i",
        str(input_path),
        "-t",
        f"{max(0.04, float(duration)):.3f}",
        "-filter_complex",
        graph,
        "-map",
        "[v]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "22",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def ffmpeg_supports_subtitles(ffmpeg: Optional[str] = None) -> Tuple[bool, str]:
    global _FILTERS_CACHE
    exe = ffmpeg or get_ffmpeg_path()
    if not exe:
        return False, "FFmpeg binary was not found."
    try:
        if _FILTERS_CACHE is None:
            proc = subprocess.run(
                [exe, "-hide_banner", "-filters"],
                capture_output=True,
                text=True,
                timeout=20,
                **low_priority_subprocess_kwargs(),
            )
            _FILTERS_CACHE = (proc.stdout or "") + (proc.stderr or "")
        text = _FILTERS_CACHE.lower()
        if "subtitles" in text or " libass" in text:
            return True, ""
        return False, "This FFmpeg build does not include the subtitles/libass filter."
    except Exception as exc:
        return False, f"Could not probe FFmpeg subtitle support: {exc}"


def _safe_unlink(path: Path) -> None:
    for _ in range(6):
        try:
            if path.exists():
                path.unlink()
            return
        except OSError:
            time.sleep(0.15)


def terminate_ffmpeg(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=2)
        except Exception:
            pass
    for stream_name in ("stdout", "stderr", "stdin"):
        stream = getattr(proc, stream_name, None)
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass


def render_short_clip(
    *,
    video_path: str,
    output_path: str,
    start: float,
    end: float,
    framing: str = FRAME_BLUR,
    burn_subtitles: bool = False,
    srt_path: Optional[str] = None,
    progress: ProgressCb = None,
    check_cancel: CancelCb = None,
    active_proc: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("Bundled FFmpeg was not found.")
    src = Path(video_path).resolve()
    dest = Path(output_path).resolve()
    if ".." in Path(output_path).parts:
        raise ValueError("Shorts output path is not allowed.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    duration = max(0.04, float(end) - float(start))
    warning = ""
    use_burn = bool(burn_subtitles)
    if use_burn:
        ok, reason = ffmpeg_supports_subtitles(ffmpeg)
        if not ok:
            use_burn = False
            warning = reason or "Subtitle burn-in is unavailable; rendering without burn-in."
        elif not srt_path or not Path(srt_path).is_file():
            use_burn = False
            warning = "No captions.srt found; rendering without burn-in."

    tmp_dir = Path(tempfile.mkdtemp(prefix="td_short_"))
    proc: Optional[subprocess.Popen] = None
    try:
        if use_burn:
            shifted = shift_srt_for_clip(Path(srt_path).read_text(encoding="utf-8"), start, end)
            (tmp_dir / "clip_sub.srt").write_text(shifted, encoding="utf-8")
        cmd = build_ffmpeg_command(
            ffmpeg=ffmpeg,
            input_path=str(src),
            output_path=str(dest),
            start=start,
            duration=duration,
            framing=framing,
            burn_subtitles=use_burn,
        )
        if progress:
            progress(0.05, f"Cutting {dest.name}…")
        log_path = tmp_dir / "ffmpeg.log"
        log_handle = open(log_path, "wb")
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(tmp_dir) if use_burn else None,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=log_handle,
                **low_priority_subprocess_kwargs(),
            )
            if active_proc is not None:
                active_proc["proc"] = proc
                active_proc["output"] = str(dest)
            while True:
                if check_cancel and check_cancel():
                    terminate_ffmpeg(proc)
                    log_handle.close()
                    _safe_unlink(dest)
                    raise ShortsCancelled("Shorts render cancelled.")
                ret = proc.poll()
                if ret is not None:
                    break
                time.sleep(0.12)
            try:
                proc.wait(timeout=5)
            except Exception:
                terminate_ffmpeg(proc)
        finally:
            try:
                log_handle.close()
            except Exception:
                pass
        err = ""
        try:
            err = log_path.read_text(encoding="utf-8", errors="replace")[-800:]
        except Exception:
            err = ""
        if proc.returncode != 0 or not dest.is_file() or dest.stat().st_size < 1000:
            _safe_unlink(dest)
            if use_burn and ("subtitles" in err.lower() or "libass" in err.lower() or "fontconfig" in err.lower()):
                warning = "Subtitle burn-in failed; retrying without burn-in."
                return render_short_clip(
                    video_path=video_path,
                    output_path=output_path,
                    start=start,
                    end=end,
                    framing=framing,
                    burn_subtitles=False,
                    srt_path=None,
                    progress=progress,
                    check_cancel=check_cancel,
                    active_proc=active_proc,
                ) | {"warning": warning}
            raise RuntimeError(f"FFmpeg Shorts render failed: {err or proc.returncode}")
        if progress:
            progress(1.0, f"Wrote {dest.name}")
        return {"ok": True, "output": str(dest), "warning": warning, "burned_in": use_burn}
    finally:
        if active_proc is not None:
            active_proc["proc"] = None
        shutil.rmtree(tmp_dir, ignore_errors=True)


def output_name(index: int, title: str) -> str:
    slug = sanitize_filename(title or f"clip_{index}", max_length=40)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", slug).strip("_") or f"clip_{index}"
    return f"short_{index:02d}_{slug}.mp4"


def render_selected_clips(
    *,
    video_path: str,
    bundle_dir: str,
    clips: Sequence[Dict[str, Any]],
    burn_subtitles: bool = False,
    srt_path: Optional[str] = None,
    progress: ProgressCb = None,
    check_cancel: CancelCb = None,
    active_proc: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    from core.path_guard import resolve_inside

    bundle_root = Path(bundle_dir).resolve()
    shorts_dir = resolve_inside(bundle_root / "shorts", bundle_root)
    shorts_dir.mkdir(parents=True, exist_ok=True)
    results: List[Dict[str, Any]] = []
    total = max(1, len(clips))
    for i, clip in enumerate(clips, start=1):
        if check_cancel and check_cancel():
            raise ShortsCancelled("Shorts render cancelled.")
        dest = shorts_dir / output_name(i, str(clip.get("title") or f"clip_{i}"))

        def _inner(pct: float, msg: str, idx: int = i) -> None:
            if progress:
                progress(((idx - 1) + pct) / total, msg)

        result = render_short_clip(
            video_path=video_path,
            output_path=str(dest),
            start=float(clip.get("start") or 0.0),
            end=float(clip.get("end") or 0.0),
            framing=str(clip.get("framing") or FRAME_BLUR),
            burn_subtitles=burn_subtitles,
            srt_path=srt_path,
            progress=_inner,
            check_cancel=check_cancel,
            active_proc=active_proc,
        )
        results.append(result)
    return results
