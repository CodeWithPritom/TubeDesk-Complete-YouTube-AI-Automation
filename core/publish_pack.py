"""Zero-login Publish Pack export."""

from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.channel_workspace import workspace_dir, read_active_channel_id
from core.chapter_validator import autofix_chapters, validate_chapters
from core.subtitle_exporter import find_caption_files, transcript_plain_text
from core.path_guard import resolve_inside

ProgressCb = Optional[Callable[[str], None]]


def _free_bytes(path: Path) -> int:
    usage = shutil.disk_usage(str(path if path.exists() else path.parent))
    return int(usage.free)


def _copy_or_link(src: Path, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dest)
        return "hardlink"
    except OSError:
        shutil.copy2(src, dest)
        return "copy"


def export_publish_pack(
    item: Dict[str, Any],
    *,
    dest_root: Optional[Path] = None,
    auto_fix_chapters: bool = False,
    progress: ProgressCb = None,
) -> Dict[str, Any]:
    video = Path(str(item.get("video_path") or ""))
    if not video.is_file():
        raise FileNotFoundError("Publish Pack needs a source video file.")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_title = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in str(item.get("title") or video.stem))[:60].strip() or "video"
    root = Path(dest_root) if dest_root else (workspace_dir(read_active_channel_id()) / "publish_packs")
    root.mkdir(parents=True, exist_ok=True)
    out = resolve_inside(root / f"{stamp}_{safe_title}", root)
    out.mkdir(parents=True, exist_ok=True)

    needed = video.stat().st_size + 20 * 1024 * 1024
    thumb = Path(str(item.get("thumbnail_path") or ""))
    if thumb.is_file():
        needed += thumb.stat().st_size
    free = _free_bytes(out)
    if free < needed:
        raise OSError(
            f"Not enough free disk space for Publish Pack "
            f"({needed / (1024 * 1024):.0f} MB needed, {free / (1024 * 1024):.0f} MB free)."
        )

    if progress:
        progress("Copying video…")
    video_dest = out / f"final_video{video.suffix or '.mp4'}"
    method = _copy_or_link(video, video_dest)

    if thumb.is_file():
        if progress:
            progress("Copying thumbnail…")
        shutil.copy2(thumb, out / f"thumbnail{thumb.suffix or '.png'}")

    description = str(item.get("description") or "")
    report = validate_chapters(description)
    if report.get("has_timestamps") and not report.get("ok") and auto_fix_chapters:
        description = autofix_chapters(description)
        report = validate_chapters(description)

    meta_lines = [
        f"Title: {item.get('title') or ''}",
        "",
        "Description:",
        description,
        "",
        f"Tags: {item.get('tags') or ''}",
        "",
        f"Pinned Comment: {item.get('pinned_comment') or ''}",
        "",
        f"Privacy suggestion: {item.get('privacy') or 'private'}",
        f"Made for Kids: {bool(item.get('made_for_kids'))}",
        f"AI disclosure: {bool(item.get('contains_synthetic_media'))}",
    ]
    (out / "metadata_copy_paste.txt").write_text("\n".join(meta_lines), encoding="utf-8")

    transcript = transcript_plain_text(
        item.get("transcript") if item.get("transcript") not in (None, "") else item.get("transcript_text")
    )
    (out / "transcript.txt").write_text(transcript, encoding="utf-8")

    caption_dirs = []
    if item.get("bundle_folder"):
        caption_dirs.append(item.get("bundle_folder"))
    captions = find_caption_files(video, extra_dirs=caption_dirs)
    srt_src = Path(str(item.get("captions_srt") or captions.get("srt") or ""))
    vtt_src = Path(str(item.get("captions_vtt") or captions.get("vtt") or ""))
    if srt_src.is_file():
        shutil.copy2(srt_src, out / "captions.srt")
    if vtt_src.is_file():
        shutil.copy2(vtt_src, out / "captions.vtt")

    skills = item.get("skill_outputs") or {}
    if isinstance(skills, dict):
        for slug, body in skills.items():
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(slug))
            (out / f"{safe}.md").write_text(str(body or ""), encoding="utf-8")

    if progress:
        progress(f"Publish Pack ready: {out}")
    return {
        "ok": True,
        "folder": str(out),
        "video_copy": method,
        "chapter_report": report,
    }


def export_queue_packs(items: List[Dict[str, Any]], **kwargs: Any) -> List[Dict[str, Any]]:
    return [export_publish_pack(item, **kwargs) for item in items]
