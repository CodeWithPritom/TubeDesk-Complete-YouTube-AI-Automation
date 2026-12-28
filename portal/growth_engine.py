"""Pure-Python deterministic YouTube Growth Engine (0 AI credits, 100% real data).

Computes Outlier/Velocity multipliers, 100-Point Packaging & SEO Audits,
Optimal Video Length buckets, and Channel Health Scores directly from YouTube
Data API v3 metadata without ever inventing fake search volume numbers.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from statistics import median
from typing import Any, Dict, List, Optional, Tuple


_TS_PATTERN = re.compile(r"(?<!\d)(?:\d{1,2}:)?\d{1,2}:\d{2}(?!\d)")
_URL_OR_CTA_RE = re.compile(
    r"(https?://|www\.|subscribe|সাবস্ক্রাইব|comment|কমেন্ট|link in|watch next|playlist|ডাউনলোড|follow)",
    re.IGNORECASE,
)
_RAW_FILENAME_RE = re.compile(
    r"^(img|dsc|vid|mov|mvi|clip|screen\s*record|untitled|video)[_\-\s]*\d+",
    re.IGNORECASE,
)
_HOOK_SIGNAL_RE = re.compile(
    r"(\?|!|\b(how|why|best|top|guide|tips|vs|secret|mistake|stop|never|always|new|full|tutorial|review|explained|free|fast|easy|step|beginner|pro|20\d\d)\b|\d+|[\[\(\|—:])",
    re.IGNORECASE,
)


def parse_duration_seconds(duration_str: str) -> int:
    """Convert 'mm:ss', 'hh:mm:ss', or ISO-8601 'PT12M34S' into integer seconds."""
    raw = str(duration_str or "").strip()
    if not raw:
        return 0
    if raw.upper().startswith("PT") or raw.upper().startswith("P"):
        m = re.match(r"P(?:(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", raw.upper())
        if not m:
            return 0
        days = int(m.group(1) or 0)
        hours = int(m.group(2) or 0)
        mins = int(m.group(3) or 0)
        secs = int(m.group(4) or 0)
        return days * 86400 + hours * 3600 + mins * 60 + secs
    parts = raw.split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return 0
    if len(nums) == 3:
        return max(0, nums[0] * 3600 + nums[1] * 60 + nums[2])
    if len(nums) == 2:
        return max(0, nums[0] * 60 + nums[1])
    if len(nums) == 1:
        return max(0, nums[0])
    return 0


def parse_published_dt(published_at: str) -> Optional[datetime]:
    raw = str(published_at or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def format_age_label(
    published_at: str,
    now_utc: Optional[datetime] = None,
) -> Tuple[Optional[float], str]:
    """Return (age_days, compact_label) from an ISO timestamp or raw relative string."""
    dt = parse_published_dt(published_at)
    if dt is None:
        return None, str(published_at or "").strip() or "—"
    now = now_utc or datetime.now(timezone.utc)
    delta_secs = max(0.0, (now - dt).total_seconds())
    age_days = delta_secs / 86400.0
    if delta_secs < 3600:
        return age_days, f"{max(1, int(delta_secs // 60))}m ago"
    if delta_secs < 86400:
        return age_days, f"{int(delta_secs // 3600)}h ago"
    if age_days < 30:
        return age_days, f"{int(round(age_days))}d ago"
    if age_days < 365:
        months = max(1, int(age_days // 30))
        return age_days, f"{months}mo ago"
    years = max(1, int(age_days // 365))
    return age_days, f"{years}y ago"


def compute_channel_median_views(videos: List[Dict[str, Any]]) -> float:
    vals = [int(v.get("view_count") or 0) for v in (videos or []) if int(v.get("view_count") or 0) > 0]
    if not vals:
        return 0.0
    return float(median(vals))


def _grade_for_score(score: int) -> str:
    if score >= 90:
        return "A+"
    if score >= 80:
        return "A"
    if score >= 70:
        return "B"
    if score >= 55:
        return "C"
    if score >= 40:
        return "D"
    return "F"


def _outlier_tier(mult: float) -> str:
    if mult >= 5.0:
        return "viral"
    if mult >= 2.0:
        return "outlier"
    if mult >= 1.25:
        return "strong"
    if mult >= 0.7:
        return "normal"
    return "under"


def _is_mostly_all_caps(title: str) -> bool:
    letters = [ch for ch in title if ch.isalpha() and ch.isascii()]
    if len(letters) < 10:
        return False
    upper_count = sum(1 for ch in letters if ch.isupper())
    return (upper_count / len(letters)) > 0.85


def audit_video_packaging(
    video: Dict[str, Any],
    *,
    median_views: float = 0.0,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Deterministic 0–100 Packaging & SEO Audit with 6 transparent rubric checks."""
    title = str(video.get("title") or "").strip()
    description = str(video.get("description") or "").strip()
    tags_raw = video.get("tags") or []
    tags = [str(t).strip() for t in tags_raw if str(t).strip()] if isinstance(tags_raw, list) else []
    views = max(0, int(video.get("view_count") or 0))
    likes = max(0, int(video.get("like_count") or 0))
    comments = max(0, int(video.get("comment_count") or 0))
    duration_secs = parse_duration_seconds(str(video.get("duration") or ""))
    is_short = 0 < duration_secs <= 60

    age_days, age_label = format_age_label(str(video.get("published_at") or ""), now_utc=now_utc)
    vph = 0.0
    if age_days is not None:
        hours = max(1.0, age_days * 24.0)
        vph = round(views / hours, 1)

    outlier_mult = round(views / median_views, 2) if median_views > 0 else 0.0
    comment_rate = round((comments / views) * 100.0, 2) if views > 0 else 0.0
    eng_rate = round(((likes + comments) / views) * 100.0, 2) if views > 0 else float(video.get("engagement_rate") or 0.0)

    checks: List[Dict[str, Any]] = []
    fixes: List[str] = []

    # 1. Title length (20 pts)
    t_len = len(title)
    if 35 <= t_len <= 65:
        pts, status, note = 20, "pass", f"Ideal length ({t_len} chars — avoids truncation)."
    elif 25 <= t_len <= 75:
        pts, status, note = 14, "warn", f"Slightly off sweet spot ({t_len} chars; aim for 35–65)."
        fixes.append("Tighten title into the 35–65 character sweet spot for mobile CTR.")
    else:
        pts, status, note = 6, "fail", f"Title is {t_len} chars (aim for 35–65 chars)."
        fixes.append(
            "Expand your title with a clear outcome (35–65 chars)."
            if t_len < 25
            else "Shorten your title under 65 characters so YouTube doesn't cut off the payoff."
        )
    checks.append({"id": "title_length", "label": "Title length", "points": pts, "max_points": 20, "status": status, "note": note})

    # 2. Title hook & clarity (20 pts)
    is_raw = bool(_RAW_FILENAME_RE.match(title))
    all_caps = _is_mostly_all_caps(title)
    has_hook = bool(_HOOK_SIGNAL_RE.search(title))
    if is_raw or t_len < 6:
        pts, status, note = 4, "fail", "Looks like an unedited filename or placeholder title."
        fixes.append("Replace raw filename with a curiosity-driven, outcome-focused title.")
    elif all_caps:
        pts, status, note = 10, "warn", "Heavy ALL-CAPS hurts readability and trust."
        fixes.append("Switch from ALL-CAPS to crisp Title Case with at most 1–2 power words.")
    elif has_hook and len(title.split()) >= 4:
        pts, status, note = 20, "pass", "Strong clarity & hook signal (number, contrast, question, or structure)."
    else:
        pts, status, note = 12, "warn", "Title lacks a clear curiosity hook, number, or payoff phrase."
        fixes.append("Add a concrete outcome, number, timeframe, or curiosity hook to the title.")
    checks.append({"id": "title_hook", "label": "Title hook & clarity", "points": pts, "max_points": 20, "status": status, "note": note})

    # 3. Description depth (20 pts)
    d_len = len(description)
    if d_len >= 300:
        pts, status, note = 20, "pass", f"Rich description ({d_len} chars) gives search strong context."
    elif d_len >= 120:
        pts, status, note = 12, "warn", f"Short description ({d_len} chars; aim for 300+ chars)."
        fixes.append("Expand description above 300 characters with a 2-line keyword hook and summary.")
    else:
        pts, status, note = 4, "fail", f"Thin description ({d_len} chars) limits search discovery."
        fixes.append("Write a keyword-rich description (300+ chars) summarizing what viewers will learn.")
    checks.append({"id": "description_depth", "label": "Description depth", "points": pts, "max_points": 20, "status": status, "note": note})

    # 4. Chapters / Timestamps (15 pts; auto-exempt Shorts <= 60s)
    timestamps = _TS_PATTERN.findall(description)
    has_zero = bool(re.search(r"(?<!\d)0?0:00(?!\d)", description))
    if is_short:
        pts, status, note = 15, "pass", "Short video (≤ 60s) — chapters automatically exempted."
    elif has_zero and len(timestamps) >= 3:
        pts, status, note = 15, "pass", f"{len(timestamps)} timestamp chapters starting at 0:00."
    elif len(timestamps) >= 2:
        pts, status, note = 8, "warn", "Add a 0:00 intro marker and at least 3 chapters to unlock Google Key Moments."
        fixes.append("Start chapters at 0:00 and include 3+ descriptive timestamp lines.")
    else:
        pts, status, note = 0, "fail", "No video chapters detected in description."
        fixes.append("Add timestamp chapters starting with 0:00 to boost retention and search snippets.")
    checks.append({"id": "chapters", "label": "Chapters & timestamps", "points": pts, "max_points": 15, "status": status, "note": note})

    # 5. CTA & Links (10 pts)
    if _URL_OR_CTA_RE.search(description):
        pts, status, note = 10, "pass", "Includes link or viewer CTA (subscribe/comment/playlist)."
    else:
        pts, status, note = 2, "warn", "Missing clear viewer CTA or next-video/playlist link."
        fixes.append("Add a subscribe/comment prompt and link to a related video or playlist.")
    checks.append({"id": "cta_links", "label": "CTA & next-step links", "points": pts, "max_points": 10, "status": status, "note": note})

    # 6. Tag coverage (15 pts)
    tag_count = len(tags)
    if tag_count >= 8:
        pts, status, note = 15, "pass", f"{tag_count} tags cover core keywords and variations."
    elif tag_count >= 4:
        pts, status, note = 10, "warn", f"Only {tag_count} tags (aim for 8–15 focused variations)."
        fixes.append("Add 4–8 more specific topic tags and common phrasing variations.")
    elif tag_count >= 1:
        pts, status, note = 5, "warn", f"Minimal tag coverage ({tag_count} tags)."
        fixes.append("Add 8–12 descriptive keyword tags covering the exact problem & synonyms.")
    else:
        pts, status, note = 0, "fail", "No tags found on this video."
        fixes.append("Add 8–15 relevant tags so YouTube understands niche context and misspellings.")
    checks.append({"id": "tag_coverage", "label": "Tag coverage", "points": pts, "max_points": 15, "status": status, "note": note})

    score = max(0, min(100, sum(c["points"] for c in checks)))
    return {
        "score": score,
        "grade": _grade_for_score(score),
        "checks": checks,
        "top_fixes": fixes[:4],
        "outlier_multiplier": outlier_mult,
        "is_outlier": outlier_mult >= 2.0,
        "outlier_tier": _outlier_tier(outlier_mult),
        "comment_rate": comment_rate,
        "engagement_rate": eng_rate,
        "views_per_hour": vph,
        "age_days": round(age_days, 1) if age_days is not None else None,
        "age_label": age_label,
        "duration_seconds": duration_secs,
        "is_short": is_short,
    }


def compute_optimal_video_length(videos: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Bucket uploads by duration and find which runtime drives the highest average views."""
    defs = [
        ("Shorts (<1m)", 0, 60),
        ("Short (1–5m)", 61, 300),
        ("Medium (5–12m)", 301, 720),
        ("Long (12–25m)", 721, 1500),
        ("Deep Dive (25m+)", 1501, 10**9),
    ]
    buckets: List[Dict[str, Any]] = []
    for label, lo, hi in defs:
        matched = []
        for v in videos or []:
            secs = parse_duration_seconds(str(v.get("duration") or ""))
            if secs <= 0:
                continue
            if lo <= secs <= hi:
                matched.append(int(v.get("view_count") or 0))
        if not matched:
            continue
        buckets.append({
            "label": label,
            "count": len(matched),
            "avg_views": round(sum(matched) / len(matched)),
            "median_views": round(float(median(matched))),
        })

    if not buckets:
        return {"buckets": [], "best_bucket": None}
    best = max(buckets, key=lambda b: (b["median_views"], b["avg_views"]))
    return {"buckets": buckets, "best_bucket": best}


def enrich_videos_with_intel(
    videos: List[Dict[str, Any]],
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Attach outlier multiplier, VPH, comment rate, and 0–100 audit to every video."""
    if not videos:
        return {
            "videos": [],
            "median_views": 0.0,
            "avg_views": 0,
            "outliers": [],
            "worst_audit_video": None,
            "avg_audit_score": 0,
            "optimal_length": {"buckets": [], "best_bucket": None},
        }

    med = compute_channel_median_views(videos)
    enriched: List[Dict[str, Any]] = []
    for raw in videos:
        item = dict(raw)
        audit = audit_video_packaging(item, median_views=med, now_utc=now_utc)
        item["outlier_multiplier"] = audit["outlier_multiplier"]
        item["is_outlier"] = audit["is_outlier"]
        item["outlier_tier"] = audit["outlier_tier"]
        item["comment_rate"] = audit["comment_rate"]
        item["views_per_hour"] = audit["views_per_hour"]
        item["age_days"] = audit["age_days"]
        item["age_label"] = audit["age_label"]
        item["duration_seconds"] = audit["duration_seconds"]
        item["is_short"] = audit["is_short"]
        item["audit"] = audit
        enriched.append(item)

    outliers = sorted(
        [v for v in enriched if v["outlier_multiplier"] >= 2.0],
        key=lambda x: (x["outlier_multiplier"], int(x.get("view_count") or 0)),
        reverse=True,
    )
    avg_views = round(sum(int(v.get("view_count") or 0) for v in enriched) / len(enriched))
    avg_score = round(sum(int(v["audit"]["score"]) for v in enriched) / len(enriched))
    worst_video = min(enriched, key=lambda x: (int(x["audit"]["score"]), int(x.get("view_count") or 0)))

    return {
        "videos": enriched,
        "median_views": round(med, 1),
        "avg_views": avg_views,
        "outliers": outliers,
        "worst_audit_video": worst_video,
        "avg_audit_score": avg_score,
        "optimal_length": compute_optimal_video_length(enriched),
    }


def compute_channel_health_score(
    channel: Dict[str, Any],
    enriched_videos: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Deterministic 0–100 Channel Health Score from packaging, engagement, cadence & outliers."""
    if not enriched_videos:
        return {
            "score": 0,
            "grade": "—",
            "packaging_avg": 0,
            "engagement_score": 0,
            "consistency_score": 0,
            "outlier_momentum": 0,
            "summary": "Connect YouTube or sync uploads to compute your live Channel Health Score.",
        }

    packaging_avg = sum(int(v["audit"]["score"]) for v in enriched_videos) / len(enriched_videos)
    avg_eng = sum(float(v.get("engagement_rate") or 0.0) for v in enriched_videos) / len(enriched_videos)
    # 5% engagement is strong for general YouTube long-form -> 100 pts
    engagement_score = min(100.0, (avg_eng / 5.0) * 100.0)

    # Cadence consistency from recent upload timestamps (uploads/30 days)
    dated = [parse_published_dt(str(v.get("published_at") or "")) for v in enriched_videos]
    dated = sorted([d for d in dated if d is not None])
    if len(dated) >= 2:
        span_days = max(7.0, (dated[-1] - dated[0]).total_seconds() / 86400.0)
        uploads_per_month = len(dated) / (span_days / 30.0)
        consistency_score = min(100.0, (uploads_per_month / 4.0) * 100.0)
    else:
        consistency_score = 50.0 if channel.get("connected") else 30.0

    outlier_ratio = sum(1 for v in enriched_videos if float(v.get("outlier_multiplier") or 0) >= 2.0) / len(enriched_videos)
    outlier_momentum = min(100.0, (outlier_ratio / 0.25) * 100.0)

    total = round(
        packaging_avg * 0.40
        + engagement_score * 0.25
        + consistency_score * 0.20
        + outlier_momentum * 0.15
    )
    total = max(0, min(100, total))
    grade = _grade_for_score(total)

    if total >= 80:
        summary = "Strong foundation — double down on your winning outlier formats."
    elif total >= 60:
        summary = "Healthy channel — fixing packaging gaps on recent uploads can lift CTR fast."
    else:
        summary = "High upside — start by optimizing titles, descriptions, chapters, and tags."

    return {
        "score": total,
        "grade": grade,
        "packaging_avg": round(packaging_avg),
        "engagement_score": round(engagement_score),
        "consistency_score": round(consistency_score),
        "outlier_momentum": round(outlier_momentum),
        "summary": summary,
    }


def script_to_markdown(script: Dict[str, Any]) -> str:
    """Format a structured Script Studio object into clean downloadable Markdown."""
    lines: List[str] = []
    title = str(script.get("video_title") or "Untitled Script").strip()
    lines.append(f"# {title}")
    meta = []
    if script.get("estimated_duration"):
        meta.append(f"**Duration:** {script['estimated_duration']}")
    if script.get("target_language"):
        meta.append(f"**Language:** {script['target_language']}")
    if meta:
        lines.append(" · ".join(meta))
    lines.append("")

    hook = script.get("hook_section")
    if isinstance(hook, dict) and (hook.get("content") or hook.get("spoken_script")):
        lines.append(f"## 0–10s Hook ({hook.get('timestamp') or '00:00'})")
        lines.append(str(hook.get("content") or hook.get("spoken_script") or "").strip())
        if hook.get("visual_cue"):
            lines.append(f"\n> **Visual:** {hook['visual_cue']}")
        lines.append("")

    interrupts = script.get("pattern_interrupts") or []
    if isinstance(interrupts, list) and interrupts:
        lines.append("## Pattern Interrupts")
        for item in interrupts:
            lines.append(f"- {item}")
        lines.append("")

    intro = script.get("intro_section")
    if isinstance(intro, dict) and (intro.get("content") or intro.get("spoken_script")):
        lines.append(f"## Intro ({intro.get('timestamp') or '00:10'})")
        lines.append(str(intro.get("content") or intro.get("spoken_script") or "").strip())
        if intro.get("visual_cue"):
            lines.append(f"\n> **Visual:** {intro['visual_cue']}")
        lines.append("")

    body = script.get("body_sections") or []
    if isinstance(body, list) and body:
        lines.append("## Core Value Sections")
        for sec in body:
            if not isinstance(sec, dict):
                continue
            stitle = str(sec.get("section_title") or "Section").strip()
            ts = str(sec.get("timestamp") or "").strip()
            lines.append(f"### {stitle}{f' ({ts})' if ts else ''}")
            if sec.get("spoken_script"):
                lines.append(str(sec["spoken_script"]).strip())
            if sec.get("screen_action"):
                lines.append(f"\n> **On screen:** {sec['screen_action']}")
            lines.append("")

    cta = script.get("call_to_action")
    if isinstance(cta, dict) and (cta.get("spoken_script") or cta.get("content")):
        lines.append(f"## Call to Action ({cta.get('timestamp') or 'Ending'})")
        lines.append(str(cta.get("spoken_script") or cta.get("content") or "").strip())
        lines.append("")

    outro = script.get("outro_section")
    if isinstance(outro, dict) and (outro.get("spoken_script") or outro.get("content")):
        lines.append("## Outro")
        lines.append(str(outro.get("spoken_script") or outro.get("content") or "").strip())
        lines.append("")

    if script.get("pinned_comment"):
        lines.append("## Pinned Comment")
        lines.append(str(script["pinned_comment"]).strip())
        lines.append("")

    if not body and script.get("full_script"):
        lines.append("## Full Spoken Script")
        lines.append(str(script["full_script"]).strip())
        lines.append("")

    return "\n".join(lines).strip() + "\n"
