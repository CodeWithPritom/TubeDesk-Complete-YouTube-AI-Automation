"""YouTube Channel Deep Snapshot & Auto-Fill Channel DNA Analyzer.

Works in two tiers:
1. Deterministic No-AI Extractor (ALWAYS runs first, 0 cost, offline-safe):
   Extracts channel title, Unicode script / metadata language, keyword pillars
   from channel keywords + recurring tags across the latest 15 videos, common
   description footer across recent uploads, and optional avatar image.
2. AI Deep Insight Synthesis (runs automatically when Cloud, Ollama, or BYO AI
   is ready; gracefully skipped with zero error popups when no AI is configured).
"""

from __future__ import annotations

import logging
import math
import os
import re
import shlex
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from core.channel_dna import load_channel_dna, optimize_channel_dna_with_ai
from core.channel_workspace import (
    character_dir,
    find_workspace_character,
    read_active_channel_id,
)
from core.language_support import GLOBAL_LANGUAGES
from core.log_redact import redact_secrets

logger = logging.getLogger("tubedesk.channel_analyzer")

_ALLOWED_AVATAR_HOSTS = (
    "yt3.ggpht.com",
    "yt3.googleusercontent.com",
    "lh3.googleusercontent.com",
)

_LANG_PREFIX_MAP: Dict[str, str] = {
    "en": "English (en)",
    "es": "Spanish (es)",
    "fr": "French (fr)",
    "de": "German (de)",
    "pt": "Portuguese (pt)",
    "hi": "Hindi (hi)",
    "bn": "Bengali (bn)",
    "ar": "Arabic (ar)",
    "ja": "Japanese (ja)",
    "ko": "Korean (ko)",
    "zh": "Chinese (zh)",
    "id": "Indonesian (id)",
    "ru": "Russian (ru)",
    "tr": "Turkish (tr)",
    "ur": "Urdu (ur)",
}

_STOP_FOOTER_LINES = {"", "-", "---", "___", "==="}


def _parse_channel_keywords(raw: str) -> List[str]:
    text = str(raw or "").strip()
    if not text:
        return []
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = [part.strip(' "\'') for part in text.split() if part.strip()]
    out: List[str] = []
    seen = set()
    for tok in tokens:
        clean = tok.strip(" ,;").strip()
        if not clean or len(clean) < 2:
            continue
        low = clean.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(clean[:48])
        if len(out) >= 16:
            break
    return out


def fetch_youtube_channel_snapshot(service: Any = None, *, max_videos: int = 15) -> Dict[str, Any]:
    """Fetch channel profile + up to `max_videos` recent uploads using youtube.readonly."""
    if service is None:
        from core.youtube_uploader import YouTubeUploader

        uploader = YouTubeUploader()
        ok, auth_msg = uploader.authenticate(silent_only=True)
        service = uploader.service
        if not ok or service is None:
            msg = str(auth_msg or "").strip()
            if not msg or "no valid cached token" in msg.lower():
                raise RuntimeError(
                    "Connect a YouTube channel first (My Channel → Connect YouTube) to sync Channel DNA."
                )
            raise RuntimeError(msg)
    if not hasattr(service, "channels"):
        raise RuntimeError(
            "YouTube service is not initialized. Reconnect your YouTube channel and try again."
        )

    ch_resp = (
        service.channels()
        .list(part="snippet,brandingSettings,contentDetails,statistics", mine=True)
        .execute()
    )
    items = ch_resp.get("items") or []
    if not items:
        raise RuntimeError("No YouTube channel was found on the connected account.")

    ch = items[0]
    snippet = ch.get("snippet") or {}
    branding = (ch.get("brandingSettings") or {}).get("channel") or {}
    stats = ch.get("statistics") or {}
    content_details = ch.get("contentDetails") or {}
    thumbs = snippet.get("thumbnails") or {}
    avatar_url = (
        (thumbs.get("high") or {}).get("url")
        or (thumbs.get("medium") or {}).get("url")
        or (thumbs.get("default") or {}).get("url")
        or ""
    )

    uploads_playlist = (
        ((content_details.get("relatedPlaylists") or {}).get("uploads")) or ""
    )
    recent_videos: List[Dict[str, Any]] = []
    if uploads_playlist:
        pl_resp = (
            service.playlistItems()
            .list(
                part="contentDetails",
                playlistId=uploads_playlist,
                maxResults=max(1, min(15, int(max_videos))),
            )
            .execute()
        )
        video_ids = [
            str((it.get("contentDetails") or {}).get("videoId") or "").strip()
            for it in (pl_resp.get("items") or [])
        ]
        video_ids = [vid for vid in video_ids if vid][:15]
        if video_ids:
            v_resp = (
                service.videos()
                .list(part="snippet,statistics", id=",".join(video_ids))
                .execute()
            )
            for v in v_resp.get("items") or []:
                vs = v.get("snippet") or {}
                vst = v.get("statistics") or {}
                recent_videos.append(
                    {
                        "title": str(vs.get("title") or "").strip(),
                        "description": str(vs.get("description") or "").strip(),
                        "tags": [str(t).strip() for t in (vs.get("tags") or []) if str(t).strip()][:15],
                        "default_audio_language": str(vs.get("defaultAudioLanguage") or "").strip(),
                        "default_language": str(vs.get("defaultLanguage") or "").strip(),
                        "view_count": int(vst.get("viewCount") or 0)
                        if str(vst.get("viewCount") or "").isdigit()
                        else 0,
                    }
                )

    return {
        "channel_id": str(ch.get("id") or "").strip(),
        "title": str(snippet.get("title") or branding.get("title") or "").strip(),
        "custom_url": str(snippet.get("customUrl") or "").strip(),
        "description": str(snippet.get("description") or branding.get("description") or "").strip(),
        "country": str(snippet.get("country") or branding.get("country") or "").strip(),
        "default_language": str(
            snippet.get("defaultLanguage") or branding.get("defaultLanguage") or ""
        ).strip(),
        "keywords": _parse_channel_keywords(str(branding.get("keywords") or "")),
        "subscriber_count": int(stats.get("subscriberCount") or 0)
        if str(stats.get("subscriberCount") or "").isdigit()
        else 0,
        "video_count": int(stats.get("videoCount") or 0)
        if str(stats.get("videoCount") or "").isdigit()
        else 0,
        "avatar_url": str(avatar_url).strip(),
        "recent_videos": recent_videos,
    }


def _match_global_lang(raw_code: str) -> Optional[str]:
    clean = str(raw_code or "").strip().lower()
    if not clean:
        return None
    iso = clean.split("-", 1)[0].split("_", 1)[0]
    if iso in _LANG_PREFIX_MAP:
        return _LANG_PREFIX_MAP[iso]
    for label in GLOBAL_LANGUAGES:
        if clean == label.lower():
            return label
    return None


def detect_channel_language(snapshot: Dict[str, Any]) -> str:
    """Detect primary language from YouTube metadata + Unicode script ratios."""
    videos = snapshot.get("recent_videos") or []
    sample_text = " ".join(
        [str(snapshot.get("description") or "")[:400]]
        + [str(v.get("title") or "") for v in videos[:15]]
    )

    bengali = len(re.findall(r"[\u0980-\u09FF]", sample_text))
    devanagari = len(re.findall(r"[\u0900-\u097F]", sample_text))
    arabic = len(re.findall(r"[\u0600-\u06FF]", sample_text))
    kana = len(re.findall(r"[\u3040-\u30FF]", sample_text))
    hangul = len(re.findall(r"[\uAC00-\uD7AF]", sample_text))
    hanzi = len(re.findall(r"[\u4E00-\u9FFF]", sample_text))
    cyrillic = len(re.findall(r"[\u0400-\u04FF]", sample_text))
    latin = len(re.findall(r"[A-Za-z]", sample_text))

    # Prefer metadata codes when script is shared (e.g. Arabic vs Urdu, or English/Spanish/French)
    meta_codes: List[str] = []
    if snapshot.get("default_language"):
        meta_codes.append(str(snapshot["default_language"]))
    for v in videos[:15]:
        for key in ("default_audio_language", "default_language"):
            if v.get(key):
                meta_codes.append(str(v[key]))
    meta_counter = Counter(
        code.strip().lower().split("-", 1)[0] for code in meta_codes if code.strip()
    )
    top_meta = meta_counter.most_common(1)[0][0] if meta_counter else ""

    if bengali >= 5:
        if latin >= 8 and latin >= bengali * 0.35:
            return "Bangla + English (Banglish)"
        return "Bengali (bn)"
    if devanagari >= 5:
        return "Hindi (hi)"
    if arabic >= 5:
        if top_meta == "ur":
            return "Urdu (ur)"
        return "Arabic (ar)"
    if kana >= 4:
        return "Japanese (ja)"
    if hangul >= 4:
        return "Korean (ko)"
    if hanzi >= 4:
        return "Chinese (zh)"
    if cyrillic >= 6:
        return "Russian (ru)"

    matched = _match_global_lang(top_meta)
    if matched:
        return matched
    if latin >= 8:
        return "English (en)"
    return "Auto-Detect"


def extract_common_description_footer(descriptions: List[str]) -> str:
    """Detect recurring bottom CTA / social-link lines shared across recent videos."""
    blocks: List[List[str]] = []
    for raw in descriptions:
        text = str(raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            continue
        lines = [ln.strip() for ln in text.split("\n")]
        # Keep tail up to 20 lines (drop leading unique summaries)
        tail = [ln for ln in lines[-20:]]
        while tail and not tail[-1]:
            tail.pop()
        if tail:
            blocks.append(tail)

    if len(blocks) < 3:
        return ""

    min_support = max(3, int(math.ceil(len(blocks) * 0.5)))

    # Map normalized line -> (count, canonical original text)
    line_sets: List[Dict[str, str]] = []
    for block in blocks:
        seen: Dict[str, str] = {}
        for ln in block:
            norm = re.sub(r"\s+", " ", ln.strip()).lower()
            if norm in _STOP_FOOTER_LINES or len(norm) < 4:
                continue
            seen.setdefault(norm, ln.strip())
        line_sets.append(seen)

    counts: Counter[str] = Counter()
    for s in line_sets:
        for norm in s:
            counts[norm] += 1

    # Walk upward from the end of the richest representative block (blocks[0])
    # to preserve exact original footer ordering.
    best_block = max(blocks, key=lambda b: sum(1 for ln in b if counts[re.sub(r"\s+", " ", ln.strip()).lower()] >= min_support))
    matched_lines: List[str] = []
    started = False
    for ln in reversed(best_block):
        norm = re.sub(r"\s+", " ", ln.strip()).lower()
        if norm in _STOP_FOOTER_LINES:
            if started:
                matched_lines.append("")
            continue
        if counts[norm] >= min_support:
            matched_lines.append(ln.strip())
            started = True
        elif started:
            break

    while matched_lines and not matched_lines[-1]:
        matched_lines.pop()
    matched_lines.reverse()
    if len([ln for ln in matched_lines if ln.strip()]) < 1:
        return ""
    return "\n".join(matched_lines).strip()


def extract_channel_dna_deterministic(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic No-AI extractor — always works offline at zero cost."""
    title = str(snapshot.get("title") or "").strip()
    description = str(snapshot.get("description") or "").strip()
    videos = snapshot.get("recent_videos") or []
    language = detect_channel_language(snapshot)

    # Rank channel keywords + recurring video tags into SEO pillars
    tag_counter: Counter[str] = Counter()
    canonical_map: Dict[str, str] = {}
    for kw in snapshot.get("keywords") or []:
        low = str(kw).strip().lower()
        if low:
            tag_counter[low] += 3  # Channel-level keywords carry higher weight
            canonical_map.setdefault(low, str(kw).strip())
    for v in videos[:15]:
        seen_in_video = set()
        for t in v.get("tags") or []:
            clean = str(t).strip()
            low = clean.lower()
            if not clean or len(clean) < 2 or low in seen_in_video:
                continue
            seen_in_video.add(low)
            tag_counter[low] += 1
            canonical_map.setdefault(low, clean)

    keyword_pillars = [canonical_map[k] for k, _ in tag_counter.most_common(8)]

    descriptions = [str(v.get("description") or "") for v in videos[:15]]
    common_footer = extract_common_description_footer(descriptions)

    notes_parts: List[str] = []
    if description:
        notes_parts.append(description[:450])
    sub_count = int(snapshot.get("subscriber_count") or 0)
    vid_count = int(snapshot.get("video_count") or 0)
    if sub_count or vid_count:
        notes_parts.append(f"Channel scale: {sub_count:,} subscribers · {vid_count:,} videos.")
    sample_titles = [str(v.get("title") or "").strip() for v in videos[:6] if str(v.get("title") or "").strip()]
    if sample_titles:
        notes_parts.append("Recent videos: " + " | ".join(sample_titles))

    return {
        "dna": {
            "channel_name": title,
            "primary_language": language,
            "rough_notes": "\n".join(notes_parts)[:1400],
            "keyword_pillars": keyword_pillars,
        },
        "description_footer": common_footer,
    }


def compact_snapshot_for_ai(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Bounded payload matching Cloud `youtubeSnapshotSchema` (free-tier safe)."""
    videos = snapshot.get("recent_videos") or []
    recent = []
    for v in videos[:15]:
        title = str(v.get("title") or "").strip()[:140]
        if not title:
            continue
        tags = [str(t).strip()[:40] for t in (v.get("tags") or []) if str(t).strip()][:8]
        recent.append(
            {
                "title": title,
                "tags": tags,
                "views": int(v.get("view_count") or 0),
            }
        )
    return {
        "channel_title": str(snapshot.get("title") or "").strip()[:120],
        "description": str(snapshot.get("description") or "").strip()[:800],
        "country": str(snapshot.get("country") or "").strip()[:16],
        "language": detect_channel_language(snapshot)[:64],
        "subscriber_count": int(snapshot.get("subscriber_count") or 0),
        "video_count": int(snapshot.get("video_count") or 0),
        "keywords": [str(k).strip()[:48] for k in (snapshot.get("keywords") or []) if str(k).strip()][:12],
        "recent_videos": recent,
    }


def maybe_download_channel_avatar(
    avatar_url: str,
    *,
    channel_id: Optional[str] = None,
    root: Optional[Path] = None,
) -> str:
    """Download channel avatar locally only if the workspace has no avatar yet."""
    url = str(avatar_url or "").strip()
    if not url:
        return ""
    existing = find_workspace_character(root) if channel_id is None else ""
    if existing:
        return ""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in _ALLOWED_AVATAR_HOSTS:
        return ""

    cid = channel_id or read_active_channel_id(root)
    dest_dir = character_dir(cid, root)
    dest = dest_dir / "channel_avatar.jpg"
    if dest.is_file():
        return str(dest)

    try:
        import httpx

        with httpx.Client(timeout=8.0, follow_redirects=False) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return ""
            raw = resp.content
            if not raw or len(raw) > 5 * 1024 * 1024:
                return ""
        dest_dir.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".jpg.tmp")
        with open(tmp, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
        return str(dest)
    except Exception:
        return ""


def has_active_ai_backend(*, root: Optional[Path] = None) -> Tuple[bool, str]:
    """Check whether Cloud, running Ollama, or a BYO API key is ready without raising."""
    try:
        from config import EXECUTION_MODE_CLOUD
        from core.ai_gate import get_active_byo_credentials
        from core.user_settings import load_user_settings

        settings = load_user_settings() if root is None else {}
        mode = str(settings.get("execution_mode") or "local_byok").strip().lower()
        if mode == EXECUTION_MODE_CLOUD and str(settings.get("tubedesk_api_key") or "").strip():
            return (True, "cloud")

        creds = get_active_byo_credentials(root=root)
        provider = str(creds.get("provider") or "").strip().lower()
        if provider == "ollama":
            try:
                from core.ollama_client import is_running

                return (True, "ollama") if is_running() else (False, "none")
            except Exception:
                return (False, "none")
        if str(creds.get("api_key") or "").strip():
            return (True, provider or "byo")
    except Exception:
        pass
    return (False, "none")


def is_channel_dna_blank(
    channel_id: Optional[str] = None,
    root: Optional[Path] = None,
) -> bool:
    """True when no custom DNA content has been saved yet (ignores OAuth title alone)."""
    info = load_channel_dna(channel_id=channel_id, root=root)
    dna = info.get("dna") or {}
    return not any(
        [
            str(dna.get("niche") or "").strip(),
            str(dna.get("rough_notes") or "").strip(),
            str(dna.get("positioning") or "").strip(),
            str(dna.get("hook_style") or "").strip(),
            bool(dna.get("keyword_pillars")),
        ]
    )


def analyze_channel_dna_from_snapshot(
    snapshot: Dict[str, Any],
    *,
    channel_id: Optional[str] = None,
    root: Optional[Path] = None,
    cloud_client: Any = None,
    ai_optimizer: Optional[Callable[..., Dict[str, Any]]] = None,
    download_avatar: bool = False,
) -> Dict[str, Any]:
    """Run deterministic YouTube extraction, then optional AI synthesis (graceful fallback)."""
    det = extract_channel_dna_deterministic(snapshot)
    merged_dna = dict(det["dna"])
    footer = str(det.get("description_footer") or "")
    avatar_saved = ""
    if download_avatar and snapshot.get("avatar_url"):
        avatar_saved = maybe_download_channel_avatar(
            str(snapshot.get("avatar_url") or ""),
            channel_id=channel_id,
            root=root,
        )

    ai_ready, ai_backend = (
        (True, "injected") if ai_optimizer is not None else has_active_ai_backend(root=root)
    )
    mode = "youtube_only"
    notice = (
        "Filled directly from your YouTube channel. Connect TubeDesk Cloud or Local Ollama "
        "anytime, then click 'Sync & Analyze from YouTube' to generate AI Positioning & Hook Style."
    )

    if ai_ready:
        try:
            compact = compact_snapshot_for_ai(snapshot)
            optimizer = ai_optimizer or optimize_channel_dna_with_ai
            ai_out = optimizer(
                merged_dna,
                youtube_snapshot=compact,
                cloud_client=cloud_client,
                root=root,
            )
            if isinstance(ai_out, dict):
                for key in (
                    "niche",
                    "primary_language",
                    "voice_tone",
                    "target_audience",
                    "thumbnail_style",
                    "positioning",
                    "hook_style",
                    "description_template",
                    "ai_optimized_at",
                ):
                    val = str(ai_out.get(key) or "").strip()
                    if val:
                        merged_dna[key] = val
                if ai_out.get("keyword_pillars"):
                    merged_dna["keyword_pillars"] = list(ai_out["keyword_pillars"])
                if not footer and ai_out.get("description_template"):
                    footer = str(ai_out["description_template"]).strip()
                mode = "ai"
                notice = (
                    f"Auto-filled from {merged_dna.get('channel_name') or 'your channel'} "
                    f"(via AI — {ai_backend}) — tweak anything you want and click Save Channel Profile."
                )
        except Exception as exc:
            # Graceful fallback: never lose deterministic YouTube extraction or pop an error dialog.
            logger.warning(
                "Channel DNA AI synthesis fell back to YouTube-only mode: %s",
                redact_secrets(str(exc)),
            )
            mode = "youtube_only"
            notice = (
                f"Auto-filled from {merged_dna.get('channel_name') or 'your channel'} "
                "(YouTube data only — AI was unavailable). Tweak anything and click Save Channel Profile."
            )

    return {
        "mode": mode,
        "dna": merged_dna,
        "description_footer": footer,
        "avatar_path": avatar_saved,
        "channel_title": str(snapshot.get("title") or "").strip(),
        "videos_analyzed": len(snapshot.get("recent_videos") or []),
        "notice": notice,
    }
