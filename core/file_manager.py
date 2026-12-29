import os
import re
import json
import shutil
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

# Supported video formats
SUPPORTED_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}


def natural_sort_key(s: str) -> list:
    """
    Splits string into numeric and non-numeric chunks for natural human sorting.
    e.g. 'Lecture 2.mp4' comes before 'Lecture 10.mp4'.
    """
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s))]


def scan_directory_for_videos(directory_path: str) -> List[Dict[str, Any]]:
    """
    Scans a folder and returns a list of video files with file size and metadata,
    strictly sorted in natural human alphanumeric order matching Windows Explorer.
    """
    path = Path(directory_path)
    if not path.is_dir():
        return []

    videos = []
    for item in path.iterdir():
        if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS:
            stat = item.stat()
            size_mb = stat.st_size / (1024 * 1024)
            videos.append({
                "name": item.name,
                "path": str(item.resolve()),
                "size_mb": round(size_mb, 2),
                "mtime": stat.st_mtime,
                "ctime": stat.st_ctime,
                "extension": item.suffix.lower()
            })
    
    # Sort in exact natural human alphanumeric order (e.g. 1, 2, ... 10)
    videos.sort(key=lambda x: natural_sort_key(x["name"]))
    return videos


_UNICODE_DASH_TRANS = str.maketrans(
    {
        "\u2010": "-",  # hyphen
        "\u2011": "-",  # non-breaking hyphen (e.g. Gauss‑Jordan)
        "\u2012": "-",  # figure dash
        "\u2013": "-",  # en dash
        "\u2014": "-",  # em dash
        "\u2015": "-",  # horizontal bar
        "\u2212": "-",  # minus sign
        "\u2018": "'",  # left single quote
        "\u2019": "'",  # right single quote
        "\u201c": "",   # left double quote
        "\u201d": "",   # right double quote
        "\u00a0": " ",  # non-breaking space
    }
)


def sanitize_filename(title: str, max_length: int = 120) -> str:
    r"""
    Sanitizes a string to make it safe for Windows / NTFS / POSIX file systems.
    Normalizes tricky Unicode dashes/quotes to clean ASCII and removes: < > : " / \ | ? *
    """
    from core.path_guard import is_windows_reserved_name

    clean = str(title or "").translate(_UNICODE_DASH_TRANS)
    clean = re.sub(r'[\x00-\x1f<>:"/\\|?*]', '', clean)
    clean = re.sub(r'\s+', ' ', clean).strip()
    clean = clean.strip('. ')
    
    if not clean:
        clean = "Untitled_Video"

    if is_windows_reserved_name(clean):
        clean = f"Video_{clean}"

    if len(clean) > max_length:
        clean = clean[:max_length].rsplit(' ', 1)[0].strip()

    return clean


def organize_video_bundle(
    video_path: str,
    seo_title: str,
    seo_data: Optional[Dict[str, Any]] = None,
    transcript_data: Optional[Dict[str, Any]] = None,
    auto_rename: bool = True,
    auto_export: bool = True
) -> Dict[str, str]:
    """
    Creates a dedicated folder per video named after the SEO title, and packages
    all video deliverables together in that single folder:
    - [Folder Name]/[Title].mp4 (Video file)
    - [Folder Name]/[Title]_SEO.txt (YouTube description & tags ready for copy-paste)
    - [Folder Name]/[Title]_metadata.json (Structured metadata)

    Returns:
        Dict with keys: 'bundle_dir', 'bundle_folder', 'video_path', 'txt_path', 'json_path'
    """
    orig_file = Path(video_path)
    if not orig_file.exists():
        raise FileNotFoundError(f"Original video file not found: {video_path}")

    sanitized_title = sanitize_filename(seo_title)
    parent_dir = orig_file.parent
    extension = orig_file.suffix

    from core.path_guard import safe_child

    # Create dedicated subfolder for this video (guaranteed inside parent_dir)
    bundle_dir = safe_child(parent_dir, sanitized_title)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    # Destination video path inside bundle folder
    new_video_filename = f"{sanitized_title}{extension}" if auto_rename else orig_file.name
    new_video_path = bundle_dir / new_video_filename

    # Handle collision if file already exists in bundle
    counter = 1
    while new_video_path.exists() and new_video_path.resolve() != orig_file.resolve():
        new_video_filename = f"{sanitized_title} ({counter}){extension}"
        new_video_path = bundle_dir / new_video_filename
        counter += 1

    # Move/Rename video into its bundle folder
    if orig_file.resolve() != new_video_path.resolve():
        shutil.move(str(orig_file), str(new_video_path))

    txt_path_str, json_path_str = "", ""
    if auto_export and seo_data:
        txt_path = bundle_dir / f"{new_video_path.stem}_SEO.txt"
        json_path = bundle_dir / f"{new_video_path.stem}_metadata.json"
        desc_path = bundle_dir / "description.txt"

        txt_content = f"""===================================================================
🎬 YOUTUBE SEO METADATA CARD
Video File: {new_video_path.name}
===================================================================

[📌 TITLE]
{seo_data.get('title', '')}

-------------------------------------------------------------------
[📄 DESCRIPTION & TIMESTAMPS]
{seo_data.get('description', '')}

-------------------------------------------------------------------
[🏷️ TAGS (COMMA SEPARATED)]
{seo_data.get('tags', '')}

-------------------------------------------------------------------
[🎨 THUMBNAIL PROMPT (MIDJOURNEY / DALL-E 3)]
{seo_data.get('thumbnail_prompt', '')}

-------------------------------------------------------------------
[📚 RECOMMENDED CATEGORY]
{seo_data.get('category_suggestion', 'Education')}

===================================================================
[📜 FULL TRANSCRIPTION]
===================================================================
{transcript_data.get('text', '') if transcript_data else ''}
"""
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(txt_content)

        with open(desc_path, "w", encoding="utf-8") as f:
            f.write(seo_data.get('description', ''))

        full_payload = {
            "source_video": new_video_path.name,
            "bundle_folder": str(bundle_dir.resolve()),
            "seo": seo_data,
            "transcription": transcript_data
        }
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(full_payload, f, indent=2, ensure_ascii=False)

        txt_path_str = str(txt_path.resolve())
        json_path_str = str(json_path.resolve())

    if transcript_data:
        try:
            from core.subtitle_exporter import write_caption_files

            write_caption_files(bundle_dir, transcript_data)
        except Exception:
            pass

    return {
        "bundle_dir": str(bundle_dir.resolve()),
        "bundle_folder": str(bundle_dir.resolve()),
        "video_path": str(new_video_path.resolve()),
        "txt_path": txt_path_str,
        "json_path": json_path_str
    }


def safe_rename_video(video_path: str, new_title: str) -> Tuple[bool, str, str]:
    """
    Legacy helper: renames video in place if bundle folder is not used.
    """
    old_file = Path(video_path)
    if not old_file.exists():
        return False, video_path, f"Original file '{video_path}' does not exist."

    sanitized_name = sanitize_filename(new_title)
    extension = old_file.suffix
    target_dir = old_file.parent
    
    new_filename = f"{sanitized_name}{extension}"
    new_path = target_dir / new_filename

    if new_path.resolve() == old_file.resolve():
        return True, str(new_path), "File name is already identical."

    counter = 1
    while new_path.exists():
        new_filename = f"{sanitized_name} ({counter}){extension}"
        new_path = target_dir / new_filename
        counter += 1

    try:
        old_file.rename(new_path)
        return True, str(new_path), f"Successfully renamed to '{new_filename}'"
    except Exception as e:
        return False, video_path, f"Rename failed: {str(e)}"


def export_seo_metadata(
    seo_data: Dict[str, Any],
    transcript_data: Optional[Dict[str, Any]] = None,
    video_path: Optional[str] = None,
    output_dir: Optional[str] = None,
    base_filename: Optional[str] = None,
) -> Dict[str, str]:
    """
    Exports .txt, .json, and description.txt metadata files.
    Supports all calling conventions (video_path or output_dir + base_filename).
    """
    if output_dir:
        parent_dir = Path(output_dir)
        base_name = base_filename or (Path(video_path).stem if video_path else "video")
        source_name = f"{base_name}.mp4"
    elif video_path:
        file_path = Path(video_path)
        base_name = file_path.stem
        parent_dir = file_path.parent
        source_name = file_path.name
    else:
        parent_dir = Path(".")
        base_name = base_filename or "video"
        source_name = f"{base_name}.mp4"

    parent_dir.mkdir(parents=True, exist_ok=True)
    base_name = sanitize_filename(str(base_name or "video"))
    txt_path = parent_dir / f"{base_name}_SEO.txt"
    json_path = parent_dir / f"{base_name}_metadata.json"
    desc_path = parent_dir / "description.txt"

    txt_content = f"""===================================================================
🎬 YOUTUBE SEO METADATA CARD
Video File: {source_name}
===================================================================

[📌 TITLE]
{seo_data.get('title', '')}

-------------------------------------------------------------------
[📄 DESCRIPTION & TIMESTAMPS]
{seo_data.get('description', '')}

-------------------------------------------------------------------
[🏷️ TAGS (COMMA SEPARATED)]
{seo_data.get('tags', '')}

-------------------------------------------------------------------
[🎨 THUMBNAIL PROMPT]
{seo_data.get('thumbnail_prompt', '')}

-------------------------------------------------------------------
[📚 CATEGORY]
{seo_data.get('category_suggestion', 'Education')}

===================================================================
[📜 FULL TRANSCRIPTION]
===================================================================
{transcript_data.get('text', '') if transcript_data else ''}
"""
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(txt_content)

    with open(desc_path, "w", encoding="utf-8") as f:
        f.write(seo_data.get('description', ''))

    full_payload = {
        "source_video": source_name,
        "bundle_folder": str(parent_dir.resolve()),
        "seo": seo_data,
        "transcription": transcript_data
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(full_payload, f, indent=2, ensure_ascii=False)

    if transcript_data:
        try:
            from core.subtitle_exporter import write_caption_files

            write_caption_files(parent_dir, transcript_data)
        except Exception:
            pass

    return {
        "json_metadata_file": str(json_path.resolve()),
        "txt_metadata_file": str(txt_path.resolve()),
        "description_txt_file": str(desc_path.resolve()),
        "txt_path": str(txt_path.resolve()),
        "json_path": str(json_path.resolve()),
    }
