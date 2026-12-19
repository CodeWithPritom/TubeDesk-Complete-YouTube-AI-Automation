import os
import re
import json
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional

SUPPORTED_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}


def natural_sort_key(s: str) -> list:
    """
    Splits string into numeric and non-numeric chunks for natural human sorting.
    e.g. 'Lecture 2' comes before 'Lecture 10'.
    """
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s))]


def scan_processed_bundle_folders(target_directory: str) -> List[Dict[str, Any]]:
    """
    Scans a directory to discover processed video bundles (folders containing video,
    metadata JSON/TXT, and thumbnail JPG), strictly sorted in natural human alphanumeric order.
    """
    root_path = Path(target_directory)
    if not root_path.exists() or not root_path.is_dir():
        return []

    bundles = []

    # 1. Check Subdirectories (Standard Dedicated Folder per Video)
    subfolders = [f for f in root_path.iterdir() if f.is_dir()]
    subfolders.sort(key=lambda f: natural_sort_key(f.name))

    for subfolder in subfolders:
        bundle = _extract_bundle_from_folder(subfolder)
        if bundle:
            bundles.append(bundle)

    # 2. Also check the target_directory itself if it is a single video bundle
    if not bundles:
        single_bundle = _extract_bundle_from_folder(root_path)
        if single_bundle:
            bundles.append(single_bundle)

    return bundles


def _extract_bundle_from_folder(folder: Path) -> Optional[Dict[str, Any]]:
    """Extracts video, metadata, timestamps, and thumbnail paths from a single bundle folder."""
    video_file = None
    json_file = None
    txt_file = None
    thumb_file = None

    for item in folder.iterdir():
        if item.is_file():
            suffix = item.suffix.lower()
            if suffix in SUPPORTED_VIDEO_EXTS and video_file is None:
                video_file = item
            elif suffix == ".json" and ("metadata" in item.name.lower() or "seo" in item.name.lower()):
                json_file = item
            elif suffix == ".txt" and "seo" in item.name.lower():
                txt_file = item
            elif suffix in {".jpg", ".jpeg", ".png"} and "thumbnail" in item.name.lower():
                thumb_file = item

    if not video_file:
        return None

    title = video_file.stem
    description = ""
    tags = ""
    category = "Education"
    thumbnail_prompt = ""

    # Parse JSON metadata if present
    if json_file and json_file.exists():
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                seo = data.get("seo", {})
                title = seo.get("title", title)
                description = seo.get("description", "")
                tags = seo.get("tags", "")
                category = seo.get("category_suggestion", "Education")
                thumbnail_prompt = seo.get("thumbnail_prompt", "")
        except Exception:
            pass

    # Fallback to parsing TXT card if JSON wasn't loaded or was empty
    elif txt_file and txt_file.exists():
        try:
            with open(txt_file, "r", encoding="utf-8") as f:
                content = f.read()
                # Parse [TITLE]
                if "[📌 TITLE]" in content or "[TITLE]" in content:
                    parts = content.split("TITLE]")
                    if len(parts) > 1:
                        title_line = parts[1].split("---")[0].strip()
                        if title_line:
                            title = title_line
                description = content
        except Exception:
            pass

    vstat = video_file.stat()
    fstat = folder.stat()
    mtime = vstat.st_mtime
    ctime = getattr(vstat, "st_ctime", mtime)
    date_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %I:%M %p")

    return {
        "folder_path": str(folder.resolve()),
        "folder_name": folder.name,
        "video_path": str(video_file.resolve()),
        "video_name": video_file.name,
        "size_mb": round(vstat.st_size / (1024 * 1024), 2),
        "mtime": mtime,
        "ctime": ctime,
        "folder_mtime": fstat.st_mtime,
        "date_str": date_str,
        "title": title,
        "description": description,
        "tags": tags,
        "category": category,
        "thumbnail_prompt": thumbnail_prompt,
        "thumbnail_path": str(thumb_file.resolve()) if thumb_file and thumb_file.exists() else "",
        "json_path": str(json_file.resolve()) if json_file and json_file.exists() else "",
        "txt_path": str(txt_file.resolve()) if txt_file and txt_file.exists() else "",
        "captions_srt": str((folder / "captions.srt").resolve()) if (folder / "captions.srt").is_file() else "",
        "captions_vtt": str((folder / "captions.vtt").resolve()) if (folder / "captions.vtt").is_file() else "",
        "caption_language": (folder / "captions.lang").read_text(encoding="utf-8").strip()
        if (folder / "captions.lang").is_file()
        else "",
        "bundle_folder": str(folder.resolve()),
    }
