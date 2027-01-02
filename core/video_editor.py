import os
import re
import sys
import shutil
import subprocess
import time
import tempfile
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, Callable

import unicodedata

# Trigger phrases in Bengali for YouTube Intro insertion
BENGALI_TRIGGER_PHRASES = [
    # চলুন / চলেন / চলো
    "চলুন শুরু করা যাক", "চলুন শুরু করি", "চলুন তবে শুরু করি", "চলুন তবে শুরু করা যাক",
    "চলুন আমরা শুরু করি", "চলুন তাহলে শুরু করি", "চলুন ভিডিও শুরু করা যাক", "চলুন ভিডিও শুরু করি",
    "চলেন শুরু করা যাক", "চলেন শুরু করি", "চলেন তবে শুরু করি", "চলেন তবে শুরু করা যাক",
    "চলো শুরু করি", "চলো শুরু করা যাক", "চলো তবে শুরু করি", "চলো শুরু করে দিই", "চলো শুরু করে দেই",
    # ভিডিও শুরু...
    "ভিডিও শুরু করা যাক", "ভিডিও শুরু করি", "ভিডিওটা শুরু করা যাক", "ভিডিওটা শুরু করি",
    "ভিডিওটি শুরু করা যাক", "ভিডিওটি শুরু করি",
    "আজকের ভিডিও শুরু করা যাক", "আজকের ভিডিও শুরু করি", "আজকের ভিডিও শুরু করতে যাচ্ছি",
    "মূল ভিডিও শুরু করি", "মূল ভিডিও শুরু করা যাক", "মূল আলোচনায় যাওয়া যাক", "মূল আলোচনায় যাওয়া যাক",
    "মূল টপিকে চলে যাই", "মূল টপিক শুরু করি", "মূল বিষয়ে চলে যাই", "মূল বিষয়ে চলে যাই",
    # টপিক / বিষয়...
    "আজকের টপিক", "আজকের টপিক হলো", "আজকের টপিক হল", "আজকের টপিক হচ্ছে", "আজকের টপিকটা হলো",
    "আজকের বিষয়", "আজকের বিষয়", "আজকের বিষয় হলো", "আজকের বিষয় হলো", "আজকের ক্লাসের বিষয়",
    "আমাদের আজকের টপিক", "আমাদের আজকের বিষয়",
    # শুরু করি / শুরু করা যাক...
    "শুরু করি", "শুরু করা যাক", "শুরু করছি", "শুরু করে দেই", "শুরু করে দিই",
    "শুরু করতে যাচ্ছি", "শুরু করতে পারি", "শুরু হয়ে যাক", "শুরু করলাম",
    # দেরি না করে / কথা না বাড়িয়ে...
    "দেরি না করে শুরু করি", "দেরি না করে চলুন শুরু করি", "দেরি না করে শুরু করা যাক",
    "কথা না বাড়িয়ে শুরু করি", "কথা না বাড়িয়ে শুরু করি", "কথা না বাড়িয়ে চলুন শুরু করি",
    # স্টার্ট...
    "স্টার্ট করি", "স্টার্ট করা যাক", "চলুন স্টার্ট করি", "চলেন স্টার্ট করি", "চলো স্টার্ট করি",
    "ভিডিও স্টার্ট করা যাক", "ভিডিও স্টার্ট করি", "লেটস স্টার্ট",
]

# Trigger phrases in Banglish (Romanized Bengali) for YouTube Intro insertion
BANGLISH_TRIGGER_PHRASES = [
    # cholun / cholen / cholo + shuru / suru
    "cholun shuru kora jak", "cholun shuru kori", "cholun shuru kora jaak", "cholun shuru korchi",
    "cholun shuru kore dei", "cholun shuru kore dii", "cholun shuru korte jachi", "cholun shuru korte jacchi",
    "cholun tobe shuru kori", "cholun tobe shuru kora jak", "cholun amra shuru kori",
    "cholen shuru kora jak", "cholen shuru kori", "cholen shuru kora jaak", "cholen tobe shuru kori",
    "cholo shuru kori", "cholo shuru kora jak", "cholo shuru kora jaak", "cholo shuru kore dei", "cholo shuru kore dii",
    "cholun suru kora jak", "cholun suru kori", "cholun suru kora jaak", "cholun suru korchi",
    "cholen suru kora jak", "cholen suru kori", "cholen suru kora jaak",
    "cholo suru kori", "cholo suru kora jak", "cholo suru kora jaak",
    # video shuru...
    "video shuru kora jak", "video shuru kori", "video shuru kora jaak", "video suru kora jak", "video suru kori",
    "videota shuru kora jak", "videota shuru kori", "videota suru kora jak", "videota suru kori",
    "video ta shuru kora jak", "video ta shuru kori", "video ta suru kora jak", "video ta suru kori",
    "ajker video shuru kora jak", "ajker video shuru kori", "ajker video suru kora jak", "ajker video suru kori",
    "main video shuru kori", "main video shuru kora jak", "main video te jaoa jak", "main videote jaoa jak",
    # ajker topic / topik / bisoy
    "ajker topic", "ajker topic holo", "ajker topic ta holo", "ajker topic hocche",
    "ajker topik", "ajker topik holo", "ajker topik hocche",
    "ajker bisoy", "ajker bisoy holo", "ajker bishoy", "ajker bishoy holo",
    "ajke amra dekhbo", "ajke amra janbo", "ajke amra sikhbo", "ajke amra shikhbo",
    "amader ajker topic", "amader ajker topik", "amader ajker subject",
    # shuru / suru solo
    "shuru kori", "shuru kora jak", "shuru kora jaak", "shuru korchi", "shuru kore dei", "shuru kore dii",
    "suru kori", "suru kora jak", "suru kora jaak", "suru korchi", "suru kore dei", "suru kore dii",
    "shuru korte jacchi", "suru korte jacchi", "shuru korte jachi", "suru korte jachi",
    # start
    "cholun start kori", "cholen start kori", "cholo start kori", "cholun start kora jak", "cholen start kora jak",
    "start kori", "start kora jak", "start kora jaak", "start korlam", "start kore dei", "start kore dii",
    "video start kora jak", "video start kori", "videota start kori",
    # deri na kore / kotha na bariye
    "deri na kore shuru kori", "deri na kore suru kori", "deri na kore start kori",
    "kotha na bariye shuru kori", "kotha na bariye suru kori", "kotha na bariye start kori",
    "kotha na bariye shuru kore dei", "kotha na bariye shuru kora jak",
]

# Trigger phrases in English for YouTube Intro insertion
ENGLISH_TRIGGER_PHRASES = [
    # let's get started / let's start / let's begin
    "let's get started", "lets get started", "let us get started",
    "let's start", "lets start", "let us start",
    "let's begin", "lets begin", "let us begin",
    "let's dive in", "lets dive in", "let's dive right in", "lets dive right in",
    "let's jump in", "lets jump in", "let's jump right in", "lets jump right in",
    "let's get into it", "lets get into it", "let's get right into it", "lets get right into it",
    # today's topic
    "today's topic", "todays topic", "today topic", "today's topic is", "todays topic is",
    "our topic for today", "our topic today", "the topic for today", "topic of today",
    # welcome / video start
    "welcome to today's video", "welcome to the video", "welcome back to the channel",
    "welcome back guys", "welcome back everyone",
    "start the video", "let's start the video", "lets start the video",
    "without further ado", "without any further ado", "without further delay", "without any further delay",
    "in today's video", "in this video we will",
]

# Master trigger phrases list
DEFAULT_INTRO_TRIGGER_PHRASES = (
    BENGALI_TRIGGER_PHRASES + BANGLISH_TRIGGER_PHRASES + ENGLISH_TRIGGER_PHRASES
)

# Robust Regex Patterns for Fuzzy / Partial / Filler Speech Variations
INTRO_REGEX_PATTERNS = [
    # Bengali Regex (handles optional fillers like 'দেরি না করে', 'তবে', 'কথা না বাড়িয়ে', etc.)
    re.compile(
        r"(?:চলুন|চলেন|চলো|আমরা|আমি)?\s*(?:তবে|দেরি\s*না\s*করে|কথা\s*না\s*বাড়িয়ে|কথা\s*না\s*বাড়িয়ে)?\s*(?:ভিডিও|ভিডিওটা|ভিডিওটি|আজকের\s*ভিডিও)?\s*(?:শুরু|স্টার্ট)\s*(?:করি|করছি|করা\s*যাক|করা\s*যাওক|করে\s*দেই|করে\s*দিই|করতে\s*যাচ্ছি|করতে\s*পারি)",
        re.IGNORECASE | re.UNICODE,
    ),
    re.compile(
        r"(?:আজকের|আমাদের\s*আজকের|আজকে\s*আমরা)\s*(?:টপিক|বিষয়|বিষয়|আলোচনা|ভিডিও)\s*(?:হলো|হচ্ছে|হল)?",
        re.IGNORECASE | re.UNICODE,
    ),
    # Banglish Regex (handles Romanized spelling variations: shuru/suru, kori/korchi/kora jak, cholo/cholun/cholen)
    re.compile(
        r"\b(?:cholun|cholen|cholo|amra|ami)?\s*(?:tobe|deri\s*na\s*kore|kotha\s*na\s*bariye)?\s*(?:video|videota|video\s*ta|ajker\s*video)?\s*(?:shuru|suru|start)\s*(?:kori|korchi|kora\s*jak|kora\s*jaak|kore\s*dei|kore\s*dii|korte\s*jacchi|korte\s*pari)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:ajker|amader\s*ajker|ajke\s*amra)\s*(?:topic|topik|bisoy|bishoy|subject|video)\s*(?:holo|hocche)?\b",
        re.IGNORECASE,
    ),
    # English Regex (handles apostrophes, fillers, let's get started/dive in)
    re.compile(
        r"\b(?:let\'?s|lets|let\s*us)\s*(?:get\s*)?(?:started|start|begin|dive\s*in|jump\s*in|get\s*into\s*it|dive\s*right\s*in|jump\s*right\s*in)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:today\'?s|todays|today)\s*(?:topic|subject|lesson|video)\s*(?:is)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwithout\s*(?:further\s*ado|any\s*further\s*delay)\b",
        re.IGNORECASE,
    ),
]

MAX_INTRO_SCAN_SECONDS = 300.0  # Analyze the first 300 seconds

_CACHED_FFMPEG_PATH: Optional[str] = None
_CACHED_NVENC_AVAILABLE: Optional[bool] = None


def ffmpeg_install_hint() -> str:
    """Return a clear one-line FFmpeg install instruction for the current OS."""
    if sys.platform == "darwin":
        return "Install FFmpeg via Homebrew: brew install ffmpeg"
    if sys.platform.startswith("linux"):
        return "Install FFmpeg via your package manager: sudo apt install ffmpeg"
    return "Install FFmpeg or reinstall imageio-ffmpeg"


def get_ffmpeg_path() -> Optional[str]:
    """
    Finds and caches the FFmpeg executable path across Windows, macOS, and Linux.
    Prioritizes imageio-ffmpeg bundled binary, system PATH, common Homebrew/Unix
    locations, then local bundled binaries.
    """
    global _CACHED_FFMPEG_PATH
    if _CACHED_FFMPEG_PATH and os.path.exists(_CACHED_FFMPEG_PATH):
        return _CACHED_FFMPEG_PATH

    # 1. Try imageio_ffmpeg
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            _CACHED_FFMPEG_PATH = str(Path(exe).resolve())
            return _CACHED_FFMPEG_PATH
    except Exception:
        pass

    # 2. Try system PATH
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg and os.path.exists(sys_ffmpeg):
        _CACHED_FFMPEG_PATH = str(Path(sys_ffmpeg).resolve())
        return _CACHED_FFMPEG_PATH

    # 3. Common Homebrew / Unix locations
    if sys.platform != "win32":
        for unix_cand in (
            "/opt/homebrew/bin/ffmpeg",
            "/usr/local/bin/ffmpeg",
            "/usr/bin/ffmpeg",
        ):
            p = Path(unix_cand)
            if p.is_file() and os.access(str(p), os.X_OK):
                _CACHED_FFMPEG_PATH = str(p.resolve())
                return _CACHED_FFMPEG_PATH

    # 4. Check bundled / local ffmpeg without walking an entire install tree
    try:
        from core.app_paths import bundle_root

        root = bundle_root()
    except Exception:
        root = Path(__file__).resolve().parent.parent
    search_roots = [
        root,
        root / "imageio_ffmpeg" / "binaries",
        root / "_internal" / "imageio_ffmpeg" / "binaries",
    ]
    pattern = "ffmpeg*.exe" if sys.platform == "win32" else "ffmpeg*"
    for folder in search_roots:
        if not folder.exists():
            continue
        for candidate in folder.glob(pattern):
            if candidate.is_file() and (sys.platform == "win32" or os.access(str(candidate), os.X_OK)):
                _CACHED_FFMPEG_PATH = str(candidate.resolve())
                return _CACHED_FFMPEG_PATH

    return None


def get_ffprobe_path() -> Optional[str]:
    """Locate ffprobe across Windows, macOS, and Linux (optional — ffmpeg probe fallback exists)."""
    found = shutil.which("ffprobe")
    if found and os.path.exists(found):
        return str(Path(found).resolve())

    ffmpeg_exe = get_ffmpeg_path()
    if ffmpeg_exe:
        sibling_name = "ffprobe.exe" if sys.platform == "win32" else "ffprobe"
        sibling = Path(ffmpeg_exe).with_name(sibling_name)
        if sibling.is_file() and (sys.platform == "win32" or os.access(str(sibling), os.X_OK)):
            return str(sibling.resolve())

    if sys.platform != "win32":
        for unix_cand in (
            "/opt/homebrew/bin/ffprobe",
            "/usr/local/bin/ffprobe",
            "/usr/bin/ffprobe",
        ):
            p = Path(unix_cand)
            if p.is_file() and os.access(str(p), os.X_OK):
                return str(p.resolve())
    return None


def is_nvenc_available(ffmpeg_path: Optional[str] = None) -> bool:
    """
    Checks if NVIDIA NVENC hardware encoder (h264_nvenc) is available and functional
    on the current system's GPU.
    """
    global _CACHED_NVENC_AVAILABLE
    if _CACHED_NVENC_AVAILABLE is not None:
        return _CACHED_NVENC_AVAILABLE

    exe = ffmpeg_path or get_ffmpeg_path()
    if not exe:
        _CACHED_NVENC_AVAILABLE = False
        return False

    try:
        # Run a 1-frame dummy encode with h264_nvenc to test physical GPU encoder hardware
        cmd = [
            exe, "-y",
            "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.04",
            "-c:v", "h264_nvenc",
            "-f", "null", "-"
        ]
        from core.win_process import low_priority_subprocess_kwargs

        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            **low_priority_subprocess_kwargs(),
        )
        _CACHED_NVENC_AVAILABLE = (res.returncode == 0)
    except Exception:
        _CACHED_NVENC_AVAILABLE = False

    return _CACHED_NVENC_AVAILABLE


def get_video_metadata(video_path: str) -> Dict[str, Any]:
    """
    Retrieves video and audio stream properties (duration, resolution, fps, audio presence).
    Uses PyAV (av) if available, with FFmpeg fallback.
    """
    meta = {
        "width": 1920,
        "height": 1080,
        "fps": 30.0,
        "duration": 0.0,
        "has_video": True,
        "has_audio": False,
        "audio_sample_rate": 48000,
        "audio_channels": 2,
    }

    if not os.path.exists(video_path):
        return meta

    # Method 1: PyAV
    try:
        import av
        with av.open(video_path) as container:
            if container.streams.video:
                v = container.streams.video[0]
                meta["has_video"] = True
                meta["width"] = v.width or 1920
                meta["height"] = v.height or 1080
                meta["fps"] = float(v.average_rate) if v.average_rate else 30.0
            else:
                meta["has_video"] = False

            if container.streams.audio:
                a = container.streams.audio[0]
                meta["has_audio"] = True
                meta["audio_sample_rate"] = a.rate or 48000
                meta["audio_channels"] = a.channels or 2
            else:
                meta["has_audio"] = False

            if container.duration:
                meta["duration"] = float(container.duration) / 1000000.0
            return meta
    except Exception:
        pass

    # Method 2: FFmpeg stderr probe
    exe = get_ffmpeg_path()
    if exe:
        try:
            from core.win_process import low_priority_subprocess_kwargs

            res = subprocess.run(
                [exe, "-i", video_path],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                **low_priority_subprocess_kwargs(),
            )
            text = res.stderr
            # Duration: 00:01:23.45
            dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", text)
            if dur_m:
                h, m, s = float(dur_m.group(1)), float(dur_m.group(2)), float(dur_m.group(3))
                meta["duration"] = h * 3600 + m * 60 + s

            # Resolution & FPS: Video: ..., 1920x1080, ..., 30 fps
            res_m = re.search(r"(\d{3,4})x(\d{3,4})", text)
            if res_m:
                meta["width"] = int(res_m.group(1))
                meta["height"] = int(res_m.group(2))

            fps_m = re.search(r"(\d+(?:\.\d+)?)\s*fps", text)
            if fps_m:
                meta["fps"] = float(fps_m.group(1))

            meta["has_audio"] = "Audio:" in text
        except Exception:
            pass

    return meta


def _clean_text_for_matching(text: str) -> str:
    """Removes punctuation and normalizes Bengali/Banglish/English text for robust matching."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = t.lower()
    # Replace standard Bengali and English punctuation symbols with space
    t = re.sub(r"[।,\.!?:;\"\'`\(\)\[\]\{\}\-_\\/|~#*+]", " ", t)
    # Remove zero-width non-joiners/joiners
    t = t.replace("\u200c", "").replace("\u200d", "")
    return re.sub(r"\s+", " ", t).strip()


def find_intro_split_point(
    segments: List[Dict[str, Any]],
    trigger_phrases: Optional[List[str]] = None,
    max_scan_seconds: float = MAX_INTRO_SCAN_SECONDS,
) -> Tuple[float, Optional[str], Optional[Dict[str, Any]]]:
    """
    Analyzes segments within the first max_scan_seconds (default 300s).
    Supports Bengali, Banglish (Romanized Bengali), and English triggers,
    with regex patterns and sliding-window multi-segment lookahead for worst-case speech variations.

    Returns:
        (end_timestamp, matched_phrase, matched_segment) if found,
        (0.0, None, None) if NOT found (meaning prepend intro at 00:00).
    """
    if not segments:
        return 0.0, None, None

    # Merge user-supplied triggers with default triggers
    combined_triggers = list(DEFAULT_INTRO_TRIGGER_PHRASES)
    if trigger_phrases:
        for tp in trigger_phrases:
            if tp and tp.strip() and tp.strip() not in combined_triggers:
                combined_triggers.insert(0, tp.strip())

    clean_triggers = [(_clean_text_for_matching(tp), tp) for tp in combined_triggers if tp.strip()]

    num_segs = len(segments)
    for i, seg in enumerate(segments):
        start_t = float(seg.get("start", 0.0))
        # Stop analyzing if we have passed the scan window (first 300 seconds)
        if start_t > max_scan_seconds:
            break

        seg_text = seg.get("text", "")
        clean_seg = _clean_text_for_matching(seg_text)

        # 1. Check exact phrase matches on current segment
        for clean_tp, orig_tp in clean_triggers:
            if clean_tp and clean_tp in clean_seg:
                end_t = float(seg.get("end", start_t))
                return max(0.0, end_t), orig_tp, seg

        # 2. Check regex patterns on current segment
        for pat in INTRO_REGEX_PATTERNS:
            m = pat.search(clean_seg)
            if m:
                end_t = float(seg.get("end", start_t))
                return max(0.0, end_t), m.group(0), seg

        # 3. Sliding Window: check concatenated current + next segment
        # In case Whisper split a phrase across two adjacent segments (e.g. 'চলুন' + 'শুরু করা যাক')
        if i + 1 < num_segs:
            next_seg = segments[i + 1]
            next_start_t = float(next_seg.get("start", 0.0))
            if next_start_t <= max_scan_seconds:
                combined_text = clean_seg + " " + _clean_text_for_matching(next_seg.get("text", ""))
                # Check phrases on combined window
                for clean_tp, orig_tp in clean_triggers:
                    if clean_tp and clean_tp in combined_text:
                        end_t = float(next_seg.get("end", next_start_t))
                        return max(0.0, end_t), orig_tp, next_seg
                # Check regex on combined window
                for pat in INTRO_REGEX_PATTERNS:
                    m = pat.search(combined_text)
                    if m:
                        end_t = float(next_seg.get("end", next_start_t))
                        return max(0.0, end_t), m.group(0), next_seg

    # Trigger phrase not found in the first 300 seconds -> Prepend at beginning
    return 0.0, None, None


def adjust_transcript_timestamps_for_intro(
    transcript_result: Dict[str, Any],
    split_point: float,
    intro_duration: float,
) -> Dict[str, Any]:
    """
    Adjusts segment timestamps in the transcript result to match the newly merged video.
    Segments occurring after split_point are shifted by intro_duration.
    Also inserts an '[Intro]' chapter marker segment.
    """
    if intro_duration <= 0.0:
        return transcript_result

    def _fmt(sec: float) -> str:
        s = max(0, int(sec))
        m = s // 60
        rem_s = s % 60
        h = m // 60
        rem_m = m % 60
        if h > 0:
            return f"{h:02d}:{rem_m:02d}:{rem_s:02d}"
        return f"{rem_m:02d}:{rem_s:02d}"

    orig_segments = transcript_result.get("segments", [])
    new_segments = []
    inserted_intro = False

    for seg in orig_segments:
        start_t = float(seg.get("start", 0.0))
        end_t = float(seg.get("end", 0.0))

        # Insert intro marker right at split_point
        if not inserted_intro and start_t >= split_point:
            new_segments.append({
                "start": split_point,
                "end": split_point + intro_duration,
                "timestamp": _fmt(split_point),
                "text": "[চ্যানেল ইন্ট্রো / Channel Intro]",
            })
            inserted_intro = True

        if start_t < split_point:
            new_segments.append(seg)
        else:
            shifted_start = start_t + intro_duration
            shifted_end = end_t + intro_duration
            new_segments.append({
                "start": shifted_start,
                "end": shifted_end,
                "timestamp": _fmt(shifted_start),
                "text": seg.get("text", ""),
            })

    if not inserted_intro:
        new_segments.append({
            "start": split_point,
            "end": split_point + intro_duration,
            "timestamp": _fmt(split_point),
            "text": "[চ্যানেল ইন্ট্রো / Channel Intro]",
        })

    # Sort segments chronologically
    new_segments.sort(key=lambda s: float(s.get("start", 0.0)))

    # Reconstruct timestamped text
    timestamped_lines = [f"[{s['timestamp']}] {s['text']}" for s in new_segments]
    updated_result = dict(transcript_result)
    updated_result["segments"] = new_segments
    updated_result["timestamped_text"] = "\n".join(timestamped_lines)
    updated_result["duration"] = float(transcript_result.get("duration", 0.0)) + intro_duration
    return updated_result


def merge_intro_with_video(
    main_video_path: str,
    intro_video_path: str,
    split_timestamp: float = 0.0,
    output_path: Optional[str] = None,
    use_nvenc: bool = True,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Merges intro.mp4 into the main video.
    
    If split_timestamp > 0.0:
        Splits main video at split_timestamp and inserts intro.mp4:
        [Main Part 1: 0 .. split_timestamp] -> [Intro] -> [Main Part 2: split_timestamp .. end]
    If split_timestamp <= 0.0:
        Prepends intro.mp4 at the very beginning (00:00):
        [Intro] -> [Main Video]

    Uses NVIDIA NVENC (h264_nvenc) hardware acceleration when available.
    Standardizes resolutions, framerate, and audio sample rates to eliminate desync/stutter.
    """
    ffmpeg_exe = get_ffmpeg_path()
    if not ffmpeg_exe:
        return False, "FFmpeg executable not found. Please install imageio-ffmpeg or ffmpeg.", {}

    if not os.path.exists(main_video_path):
        return False, f"Main video file not found: {main_video_path}", {}

    if not os.path.exists(intro_video_path):
        return False, f"Intro video file not found: {intro_video_path}", {}

    main_meta = get_video_metadata(main_video_path)
    intro_meta = get_video_metadata(intro_video_path)

    main_duration = main_meta.get("duration", 0.0)
    intro_duration = intro_meta.get("duration", 0.0)
    target_width = main_meta.get("width", 1920)
    target_height = main_meta.get("height", 1080)
    target_fps = int(round(main_meta.get("fps", 30.0)))
    if target_fps < 15 or target_fps > 120:
        target_fps = 30

    # Ensure output destination
    if not output_path:
        p = Path(main_video_path)
        output_path = str(p.parent / f"{p.stem}_with_intro{p.suffix}")

    # Temporary file for atomic write
    temp_dir = tempfile.gettempdir()
    temp_output = str(Path(temp_dir) / f"intro_merge_{int(time.time()*1000)}.mp4")

    # Determine whether NVENC can be used
    nvenc_active = use_nvenc and is_nvenc_available(ffmpeg_exe)
    v_codec = "h264_nvenc" if nvenc_active else "libx264"
    preset = "p4" if nvenc_active else "fast"
    extra_v_args = ["-cq", "21", "-b:v", "0"] if nvenc_active else ["-crf", "22"]

    mode_desc = "NVIDIA NVENC (GPU Accelerated)" if nvenc_active else "CPU libx264"
    if progress_callback:
        progress_callback(0.05, f"🎬 Preparing Intro Merger via {mode_desc}...")

    # Calculate whether this is a split-insert or prepend
    is_split = (split_timestamp > 0.05) and (main_duration <= 0.0 or split_timestamp < (main_duration - 0.5))
    total_expected_duration = main_duration + intro_duration

    intro_has_audio = intro_meta.get("has_audio", False)
    main_has_audio = main_meta.get("has_audio", False)

    # Construct FFmpeg command
    cmd = [ffmpeg_exe, "-y"]

    if is_split:
        # 3 Segments: Main Part 1, Intro, Main Part 2
        # Input 0: Main (0 .. split_timestamp)
        # Input 1: Intro
        # Input 2: Silent audio for Intro (if needed)
        # Input 3: Main (split_timestamp .. end)
        cmd.extend(["-ss", "0", "-to", str(round(split_timestamp, 3)), "-i", main_video_path])
        cmd.extend(["-i", intro_video_path])
        if not intro_has_audio:
            cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        cmd.extend(["-ss", str(round(split_timestamp, 3)), "-i", main_video_path])

        filter_parts = []
        # Main Part 1
        filter_parts.append(
            f"[0:v]scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,"
            f"pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={target_fps}[v0];"
        )
        if main_has_audio:
            filter_parts.append("[0:a]aformat=sample_rates=48000:channel_layouts=stereo[a0];")
        else:
            filter_parts.append(
                f"anullsrc=r=48000:cl=stereo,atrim=duration={round(max(0.05, split_timestamp), 3)},"
                "aformat=sample_rates=48000:channel_layouts=stereo[a0];"
            )

        # Intro
        filter_parts.append(
            f"[1:v]scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,"
            f"pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={target_fps}[v1];"
        )
        if intro_has_audio:
            filter_parts.append("[1:a]aformat=sample_rates=48000:channel_layouts=stereo[a1];")
        else:
            filter_parts.append(f"[2:a]atrim=duration={round(intro_duration or 5.0, 3)},aformat=sample_rates=48000:channel_layouts=stereo[a1];")

        # Main Part 2
        idx_main2 = 3 if not intro_has_audio else 2
        filter_parts.append(
            f"[{idx_main2}:v]scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,"
            f"pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={target_fps}[v2];"
        )
        if main_has_audio:
            filter_parts.append(f"[{idx_main2}:a]aformat=sample_rates=48000:channel_layouts=stereo[a2];")
        else:
            part2_dur = round(
                max(0.05, (main_duration - split_timestamp) if main_duration > split_timestamp else 1.0),
                3,
            )
            filter_parts.append(
                f"anullsrc=r=48000:cl=stereo,atrim=duration={part2_dur},"
                "aformat=sample_rates=48000:channel_layouts=stereo[a2];"
            )

        # Concat 3 parts
        filter_parts.append("[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[outv][outa]")

    else:
        # 2 Segments: Intro, Main Video (Prepend at beginning)
        cmd.extend(["-i", intro_video_path])
        if not intro_has_audio:
            cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        cmd.extend(["-i", main_video_path])

        filter_parts = []
        # Intro
        filter_parts.append(
            f"[0:v]scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,"
            f"pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={target_fps}[v0];"
        )
        if intro_has_audio:
            filter_parts.append("[0:a]aformat=sample_rates=48000:channel_layouts=stereo[a0];")
        else:
            filter_parts.append(f"[1:a]atrim=duration={round(intro_duration or 5.0, 3)},aformat=sample_rates=48000:channel_layouts=stereo[a0];")

        # Main Video
        idx_main = 2 if not intro_has_audio else 1
        filter_parts.append(
            f"[{idx_main}:v]scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,"
            f"pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={target_fps}[v1];"
        )
        if main_has_audio:
            filter_parts.append(f"[{idx_main}:a]aformat=sample_rates=48000:channel_layouts=stereo[a1];")
        else:
            main_dur = round(max(0.05, main_duration or 1.0), 3)
            filter_parts.append(
                f"anullsrc=r=48000:cl=stereo,atrim=duration={main_dur},"
                "aformat=sample_rates=48000:channel_layouts=stereo[a1];"
            )

        # Concat 2 parts
        filter_parts.append("[v0][a0][v1][a1]concat=n=2:v=1:a=1[outv][outa]")

    filter_complex_str = "".join(filter_parts)
    cmd.extend([
        "-filter_complex", filter_complex_str,
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", v_codec, "-preset", preset,
        *extra_v_args,
        "-c:a", "aac", "-b:a", "192k",
        "-progress", "pipe:1",
        temp_output
    ])

    try:
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as err_file:
            from core.win_process import low_priority_subprocess_kwargs

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=err_file,
                text=True,
                bufsize=1,
                **low_priority_subprocess_kwargs(),
            )

            last_progress_t = time.time()
            current_fps = target_fps

            if proc.stdout:
                for line in proc.stdout:
                    line = line.strip()
                    if "fps=" in line:
                        fps_val = line.split("=")[-1].strip()
                        try:
                            current_fps = float(fps_val)
                        except ValueError:
                            pass
                    elif "out_time_ms=" in line:
                        time_val = line.split("=")[-1].strip()
                        try:
                            out_ms = float(time_val)
                            curr_sec = out_ms / 1000000.0
                            if total_expected_duration > 0:
                                pct = min(0.95, max(0.05, 0.05 + 0.90 * (curr_sec / total_expected_duration)))
                                now = time.time()
                                if now - last_progress_t >= 0.5:
                                    last_progress_t = now
                                    if progress_callback:
                                        progress_callback(
                                            pct,
                                            f"⚡ Merging intro: {int(pct*100)}% ({curr_sec:.1f}s / {total_expected_duration:.1f}s @ {current_fps:.0f} FPS)..."
                                        )
                        except ValueError:
                            pass

            if proc.stdout:
                proc.stdout.close()
            proc.wait()
            err_file.seek(0)
            stderr = err_file.read()
        if proc.returncode != 0:
            # Fallback to software encoding if NVENC failed
            if nvenc_active:
                if progress_callback:
                    progress_callback(0.10, "⚠️ NVENC busy, falling back to CPU encoder...")
                return merge_intro_with_video(
                    main_video_path=main_video_path,
                    intro_video_path=intro_video_path,
                    split_timestamp=split_timestamp,
                    output_path=output_path,
                    use_nvenc=False,
                    progress_callback=progress_callback
                )
            return False, f"FFmpeg failed with exit code {proc.returncode}:\n{stderr[-600:]}", {}

        if not os.path.exists(temp_output) or os.path.getsize(temp_output) == 0:
            return False, "Rendered output file was not created or is empty.", {}

        # Move rendered file to destination atomically
        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except Exception:
                pass
        shutil.move(temp_output, output_path)

        if progress_callback:
            progress_callback(1.0, f"✅ Intro successfully merged ({Path(output_path).name})!")

        result_info = {
            "output_path": output_path,
            "split_timestamp": split_timestamp if is_split else 0.0,
            "mode": "split_insert" if is_split else "prepend",
            "intro_duration": intro_duration,
            "total_duration": total_expected_duration,
            "encoder": v_codec,
            "nvenc_used": nvenc_active,
        }
        return True, output_path, result_info

    except Exception as e:
        if os.path.exists(temp_output):
            try:
                os.remove(temp_output)
            except Exception:
                pass
        return False, f"Error during intro merging: {str(e)}", {}


def merge_intro_moviepy(
    main_video_path: str,
    intro_video_path: str,
    split_timestamp: float = 0.0,
    output_path: Optional[str] = None,
    use_nvenc: bool = True,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Alternative MoviePy-based implementation for merging intro into main video.
    """
    try:
        from moviepy import VideoFileClip, concatenate_videoclips
    except ImportError:
        return False, "MoviePy is not installed.", {}

    if not output_path:
        p = Path(main_video_path)
        output_path = str(p.parent / f"{p.stem}_with_intro{p.suffix}")

    try:
        if progress_callback:
            progress_callback(0.10, "🎬 Loading video clips with MoviePy...")

        main_clip = VideoFileClip(main_video_path)
        intro_clip = VideoFileClip(intro_video_path)

        main_dur = main_clip.duration
        intro_dur = intro_clip.duration
        is_split = (split_timestamp > 0.05) and (split_timestamp < (main_dur - 0.5))

        if is_split:
            part1 = main_clip.subclipped(0, split_timestamp)
            part2 = main_clip.subclipped(split_timestamp)
            clips_to_concat = [part1, intro_clip, part2]
        else:
            clips_to_concat = [intro_clip, main_clip]

        if progress_callback:
            progress_callback(0.30, "🎞️ Concatenating video and intro clips...")

        final_clip = concatenate_videoclips(clips_to_concat, method="compose")

        nvenc = use_nvenc and is_nvenc_available()
        v_codec = "h264_nvenc" if nvenc else "libx264"

        if progress_callback:
            progress_callback(0.50, f"⚡ Rendering with MoviePy ({v_codec})...")

        final_clip.write_videofile(
            output_path,
            codec=v_codec,
            audio_codec="aac",
            temp_audiofile_path=str(Path(tempfile.gettempdir()) / f"moviepy_audio_{int(time.time())}.m4a"),
            remove_temp=True,
            logger=None
        )

        main_clip.close()
        intro_clip.close()
        final_clip.close()

        if progress_callback:
            progress_callback(1.0, f"✅ MoviePy intro merge complete: {Path(output_path).name}")

        return True, output_path, {
            "output_path": output_path,
            "split_timestamp": split_timestamp if is_split else 0.0,
            "mode": "split_insert" if is_split else "prepend",
            "intro_duration": intro_dur,
            "encoder": v_codec,
        }
    except Exception as e:
        return False, f"MoviePy merge failed: {str(e)}", {}
