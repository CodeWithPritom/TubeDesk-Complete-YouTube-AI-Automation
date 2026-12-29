"""Long-video Audio-First hierarchical Map-Reduce SEO pipeline (TubeDesk v0.8.0).

Zero Vision LLMs, zero storyboard grids, zero frame scanning:
- Short videos (< 12 min and < 2,200 words): single-pass SEO enriched with
  compact ``audio_intelligence`` (TF-IDF topic shifts, energy/WPM peaks,
  avg WPM, audio health score, pacing summary).
- Long videos (>= 12 min or >= 2,200 words, e.g. 30–120 min tutorials/podcasts):
  1. Splits transcript strictly along fused **TF-IDF Topic Shift + FFmpeg Silence**
     boundaries (6–10 min chunks — zero mid-thought splits).
  2. Maps each chunk compactly into ``{start_ts, end_ts, topic, key_takeaway, best_quote, hook_score}``
     with deterministic extractive fallback so low-RAM PCs never stall.
  3. Reduces into:
       * 3–5 High-CTR Title Variants
       * Exact silence/topic-snapped YouTube Chapters (strictly 00:00 -> <= duration_sec)
       * High-retention Description, targeted Tags, & spoken-hook Thumbnail Concept
       * Top 3 silence-snapped Viral Shorts Clip windows with ``energy_wpm_score``
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.chapter_validator import _TS_RE, _fmt, _to_seconds

ProgressCb = Optional[Callable[[float, str], None]]

LONG_VIDEO_DURATION_THRESHOLD_SEC = 720.0
LONG_VIDEO_WORD_THRESHOLD = 2200


def is_long_video(duration_sec: float, transcript_text: str) -> bool:
    if float(duration_sec or 0.0) >= LONG_VIDEO_DURATION_THRESHOLD_SEC:
        return True
    words = len(str(transcript_text or "").split())
    return words >= LONG_VIDEO_WORD_THRESHOLD


def _nearest_boundary(
    ts: float,
    boundaries: Sequence[float],
    tolerance: float = 3.0,
) -> float:
    best = ts
    best_dist = tolerance + 0.001
    for b in boundaries:
        dist = abs(float(b) - ts)
        if dist < best_dist:
            best_dist = dist
            best = float(b)
    return best


def _collect_audio_boundaries(
    silences: Optional[Sequence[Dict[str, Any]]] = None,
    topic_boundaries: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[float]:
    pts: List[float] = []
    for s in silences or []:
        if isinstance(s, dict):
            mid = s.get("mid")
            if mid is None:
                mid = (float(s.get("start") or 0.0) + float(s.get("end") or 0.0)) / 2.0
            pts.append(float(mid))
    for tb in topic_boundaries or []:
        if isinstance(tb, dict):
            sec = tb.get("seconds")
            if sec is not None:
                try:
                    pts.append(float(sec))
                except (TypeError, ValueError):
                    pass
    pts.sort()
    return pts


def split_transcript_into_chunks(
    segments: Sequence[Dict[str, Any]],
    *,
    duration_sec: float,
    silences: Optional[Sequence[Dict[str, Any]]] = None,
    topic_boundaries: Optional[Sequence[Dict[str, Any]]] = None,
    transcript_text: str = "",
    min_chunk_sec: float = 360.0,
    target_chunk_sec: float = 480.0,
    max_chunk_sec: float = 600.0,
) -> List[Dict[str, Any]]:
    """Split a long transcript into clean 6–10 minute chunks snapped to TF-IDF topic + silence boundaries."""
    segs = [s for s in (segments or []) if isinstance(s, dict) and str(s.get("text") or "").strip()]
    if not segs:
        text = str(transcript_text or "").strip()
        if not text:
            return []
        dur = max(float(duration_sec or 0.0), 60.0)
        chunk_count = max(1, int(round(dur / target_chunk_sec)))
        words = text.split()
        step = max(1, len(words) // chunk_count)
        chunks = []
        for idx in range(chunk_count):
            start_t = round((idx * dur) / chunk_count, 2)
            end_t = round(((idx + 1) * dur) / chunk_count, 2)
            slice_words = words[idx * step : (idx + 1) * step if idx < chunk_count - 1 else len(words)]
            if slice_words:
                chunks.append(
                    {
                        "index": idx,
                        "start": start_t,
                        "end": end_t,
                        "start_ts": _fmt(int(start_t)),
                        "end_ts": _fmt(int(end_t)),
                        "text": " ".join(slice_words),
                        "timestamped_text": f"[{_fmt(int(start_t))}] {' '.join(slice_words)}",
                    }
                )
        return chunks

    topic_pts = [
        float(tb["seconds"])
        for tb in (topic_boundaries or [])
        if isinstance(tb, dict) and tb.get("seconds") is not None
    ]
    silence_mids = [
        float(s.get("mid") if s.get("mid") is not None else (float(s.get("start") or 0) + float(s.get("end") or 0)) / 2.0)
        for s in (silences or [])
        if isinstance(s, dict)
    ]

    total_dur = max(
        float(duration_sec or 0.0),
        float(segs[-1].get("end") or segs[-1].get("start") or 0.0),
    )
    if total_dur <= max_chunk_sec:
        txt = " ".join(str(s["text"]).strip() for s in segs)
        ts_txt = "\n".join(
            f"[{s.get('timestamp') or _fmt(int(float(s.get('start') or 0)))}] {s['text']}" for s in segs
        )
        return [
            {
                "index": 0,
                "start": 0.0,
                "end": round(total_dur, 2),
                "start_ts": "00:00",
                "end_ts": _fmt(int(total_dur)),
                "text": txt,
                "timestamped_text": ts_txt,
            }
        ]

    chunks: List[Dict[str, Any]] = []
    cur_segs: List[Dict[str, Any]] = []
    cur_start = float(segs[0].get("start") or 0.0)

    def _flush(items: List[Dict[str, Any]], start_t: float, end_t: float) -> None:
        if not items:
            return
        txt = " ".join(str(x["text"]).strip() for x in items)
        ts_txt = "\n".join(
            f"[{x.get('timestamp') or _fmt(int(float(x.get('start') or 0)))}] {x['text']}" for x in items
        )
        chunks.append(
            {
                "index": len(chunks),
                "start": round(start_t, 2),
                "end": round(end_t, 2),
                "start_ts": _fmt(int(start_t)),
                "end_ts": _fmt(int(end_t)),
                "text": txt,
                "timestamped_text": ts_txt,
            }
        )

    for seg in segs:
        s_start = float(seg.get("start") or 0.0)
        s_end = float(seg.get("end") or s_start)
        elapsed = s_end - cur_start

        if cur_segs and elapsed >= min_chunk_sec:
            # Strongly prefer fused TF-IDF topic shifts, then natural silence pauses
            near_topic = any(abs(s_start - b) <= 8.0 for b in topic_pts)
            near_silence = any(abs(s_start - b) <= 6.0 for b in silence_mids)
            if (
                elapsed >= max_chunk_sec
                or near_topic
                or (elapsed >= target_chunk_sec and near_silence)
            ):
                prev_end = float(cur_segs[-1].get("end") or s_start)
                _flush(cur_segs, cur_start, prev_end)
                cur_segs = []
                cur_start = s_start

        cur_segs.append(seg)

    if cur_segs:
        last_end = max(float(cur_segs[-1].get("end") or cur_start), cur_start + 1.0)
        if total_dur > 0:
            last_end = min(total_dur, last_end)
        _flush(cur_segs, cur_start, last_end)

    return chunks


# Keep backward-compatible alias if any caller imports old name
chunk_transcript_by_boundaries = split_transcript_into_chunks


def build_audio_intelligence_compact(
    audio_analysis: Optional[Dict[str, Any]],
    topic_analysis: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Produce a compact, Zod-safe ``audio_intelligence`` payload (zero vision fields)."""
    aa = audio_analysis if isinstance(audio_analysis, dict) else {}
    ta = topic_analysis if isinstance(topic_analysis, dict) else {}
    if not aa and not ta:
        return {}

    meta = aa.get("metadata") if isinstance(aa.get("metadata"), dict) else {}
    duration_sec = round(max(0.0, min(86400.0, float(meta.get("duration_sec") or 0.0))), 2)

    raw_topics = ta.get("topic_boundaries") or aa.get("topic_boundaries") or []
    topic_boundaries: List[Dict[str, Any]] = []
    for tb in list(raw_topics)[:24]:
        if not isinstance(tb, dict):
            continue
        sec = max(0.0, min(86400.0, float(tb.get("seconds") or 0.0)))
        entry: Dict[str, Any] = {
            "timestamp": str(tb.get("timestamp") or _fmt(int(round(sec))))[:16],
            "seconds": round(sec, 2),
        }
        if tb.get("title"):
            entry["title"] = str(tb["title"])[:80]
        if tb.get("similarity_drop") is not None:
            entry["similarity_drop"] = round(max(0.0, min(1.0, float(tb["similarity_drop"]))), 3)
        topic_boundaries.append(entry)

    raw_peaks = ta.get("energy_peaks") or aa.get("energy_peaks") or []
    energy_peaks: List[Dict[str, Any]] = []
    for p in list(raw_peaks)[:10]:
        if not isinstance(p, dict):
            continue
        sec = max(
            0.0,
            min(
                86400.0,
                float(p.get("seconds") if p.get("seconds") is not None else p.get("time") or 0.0),
            ),
        )
        peak_entry: Dict[str, Any] = {
            "timestamp": str(p.get("timestamp") or _fmt(int(round(sec))))[:16],
            "seconds": round(sec, 2),
        }
        if p.get("loudness_lufs") is not None:
            peak_entry["loudness_lufs"] = round(max(-90.0, min(10.0, float(p["loudness_lufs"]))), 1)
        if p.get("wpm") is not None:
            peak_entry["wpm"] = round(max(0.0, min(400.0, float(p["wpm"]))), 1)
        energy_peaks.append(peak_entry)

    health = aa.get("audio_health") if isinstance(aa.get("audio_health"), dict) else {}
    health_score = health.get("score")
    avg_wpm = ta.get("avg_wpm") if ta.get("avg_wpm") is not None else aa.get("avg_wpm")
    pacing_summary = str(ta.get("pacing_summary") or aa.get("pacing_summary") or "").strip()[:320]

    payload: Dict[str, Any] = {"duration_sec": duration_sec}
    if topic_boundaries:
        payload["topic_boundaries"] = topic_boundaries
    if energy_peaks:
        payload["energy_peaks"] = energy_peaks
    if avg_wpm is not None:
        payload["avg_wpm"] = round(max(0.0, min(400.0, float(avg_wpm))), 1)
    if health_score is not None:
        payload["audio_health_score"] = round(max(0.0, min(100.0, float(health_score))), 1)
    if pacing_summary:
        payload["pacing_summary"] = pacing_summary
    return payload


def clamp_and_snap_chapters(
    description: str,
    *,
    duration_sec: float,
    silences: Optional[Sequence[Dict[str, Any]]] = None,
    topic_boundaries: Optional[Sequence[Dict[str, Any]]] = None,
) -> str:
    """Strictly remove chapter timestamps past duration_sec, snap ±3s to silences/topics, enforce YouTube rules."""
    raw = str(description or "")
    if not raw.strip():
        return raw
    max_sec = int(max(0.0, float(duration_sec or 0.0)))
    boundaries = _collect_audio_boundaries(silences, topic_boundaries)

    out_lines: List[str] = []
    kept_seconds: List[int] = []
    chapter_seen = False

    for line in raw.splitlines():
        match = _TS_RE.search(line)
        is_chapter_line = False
        if match:
            prefix = line[: match.start()].strip(" \t-•*|")
            if (not prefix or prefix.endswith(":")) and match.start() <= 4:
                is_chapter_line = True
        if not is_chapter_line:
            out_lines.append(line)
            continue

        sec = _to_seconds(match)
        if max_sec > 0 and sec > max_sec:
            continue

        if not chapter_seen:
            snapped = 0
            chapter_seen = True
        else:
            snapped_f = _nearest_boundary(float(sec), boundaries, tolerance=3.0) if boundaries else float(sec)
            snapped = int(round(snapped_f))
            if max_sec > 0:
                snapped = min(max_sec, snapped)
            if kept_seconds and snapped < kept_seconds[-1] + 10:
                if max_sec > 0 and kept_seconds[-1] + 10 > max_sec:
                    continue
                snapped = kept_seconds[-1] + 10

        kept_seconds.append(snapped)
        out_lines.append(_TS_RE.sub(_fmt(snapped), line, count=1))

    return "\n".join(out_lines)


def _format_chapters_block(chapters: Sequence[Dict[str, Any]], duration_sec: float) -> str:
    lines: List[str] = []
    max_sec = int(max(0.0, float(duration_sec or 0.0)))
    prev = -10
    for idx, ch in enumerate(chapters):
        if not isinstance(ch, dict):
            continue
        sec = 0 if idx == 0 else int(round(float(ch.get("start") or 0.0)))
        if max_sec > 0 and sec > max_sec:
            continue
        if idx > 0 and sec < prev + 10:
            sec = prev + 10
            if max_sec > 0 and sec > max_sec:
                continue
        topic = str(ch.get("topic") or f"Section {idx + 1}").strip()[:80]
        lines.append(f"{_fmt(sec)} {topic}")
        prev = sec
    return "\n".join(lines)


_INTRO_MARKERS = (
    "[intro]",
    "[চ্যানেল ইন্ট্রো",
    "channel intro",
    "চ্যানেল ইন্ট্রো",
)


def _is_intro_text(text: str) -> bool:
    low = str(text or "").strip().lower()
    return any(m in low for m in _INTRO_MARKERS)


def shift_audio_intelligence_for_intro(
    audio_analysis: Optional[Dict[str, Any]],
    topic_analysis: Optional[Dict[str, Any]],
    split_point: float,
    intro_duration: float,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Shift silences, energy peaks, and topic boundaries by +intro_duration after intro merge.

    Also records ``intro_window = {start, end}`` so Viral Clips strictly exclude the intro.
    """
    aa = dict(audio_analysis) if isinstance(audio_analysis, dict) else {}
    ta = dict(topic_analysis) if isinstance(topic_analysis, dict) else {}
    sp = max(0.0, float(split_point or 0.0))
    dur_add = max(0.0, float(intro_duration or 0.0))
    if dur_add <= 0.0:
        return aa, ta

    intro_window = {"start": round(sp, 2), "end": round(sp + dur_add, 2)}
    aa["intro_window"] = intro_window

    meta = dict(aa.get("metadata") or {}) if isinstance(aa.get("metadata"), dict) else {}
    if meta.get("duration_sec"):
        meta["duration_sec"] = round(float(meta["duration_sec"]) + dur_add, 2)
    aa["metadata"] = meta

    def _shift_ts(val: float) -> float:
        return round(val + dur_add, 2) if val >= sp else round(val, 2)

    if isinstance(aa.get("silences"), list):
        shifted_sil = []
        for s in aa["silences"]:
            if not isinstance(s, dict):
                continue
            item = dict(s)
            item["start"] = _shift_ts(float(item.get("start") or 0.0))
            item["end"] = _shift_ts(float(item.get("end") or 0.0))
            if item.get("mid") is not None:
                item["mid"] = _shift_ts(float(item["mid"]))
            shifted_sil.append(item)
        aa["silences"] = shifted_sil

    def _shift_peaks(peaks: Any) -> List[Dict[str, Any]]:
        out = []
        for p in peaks or []:
            if not isinstance(p, dict):
                continue
            item = dict(p)
            old_t = float(item.get("seconds") if item.get("seconds") is not None else item.get("time") or 0.0)
            new_t = _shift_ts(old_t)
            item["seconds"] = new_t
            item["time"] = new_t
            item["timestamp"] = _fmt(int(round(new_t)))
            out.append(item)
        return out

    if isinstance(aa.get("energy_peaks"), list):
        aa["energy_peaks"] = _shift_peaks(aa["energy_peaks"])
    if isinstance(ta.get("energy_peaks"), list):
        ta["energy_peaks"] = _shift_peaks(ta["energy_peaks"])

    if isinstance(ta.get("topic_boundaries"), list):
        shifted_tb = []
        for tb in ta["topic_boundaries"]:
            if not isinstance(tb, dict):
                continue
            item = dict(tb)
            new_t = _shift_ts(float(item.get("seconds") or 0.0))
            item["seconds"] = new_t
            item["timestamp"] = _fmt(int(round(new_t)))
            shifted_tb.append(item)
        ta["topic_boundaries"] = shifted_tb

    return aa, ta


def shift_viral_clips_for_intro(
    viral_clips: Optional[Sequence[Dict[str, Any]]],
    split_point: float,
    intro_duration: float,
    *,
    max_duration: float = 0.0,
) -> List[Dict[str, Any]]:
    """Shift viral clip start/end windows by +intro_duration when intro merge is applied."""
    sp = max(0.0, float(split_point or 0.0))
    dur_add = max(0.0, float(intro_duration or 0.0))
    out: List[Dict[str, Any]] = []
    for c in viral_clips or []:
        if not isinstance(c, dict):
            continue
        item = dict(c)
        st = float(item.get("start") or 0.0)
        en = float(item.get("end") or st + 30.0)
        if dur_add > 0.0 and st >= sp:
            st += dur_add
            en += dur_add
        if max_duration > 0.0:
            en = min(max_duration, en)
        if en <= st + 1.0:
            continue
        item["start"] = round(st, 2)
        item["end"] = round(en, 2)
        item["start_ts"] = _fmt(int(round(st)))
        item["end_ts"] = _fmt(int(round(en)))
        out.append(item)
    return out


def extract_deterministic_viral_clips(
    audio_analysis: Optional[Dict[str, Any]],
    segments: Optional[Sequence[Dict[str, Any]]] = None,
    *,
    topic_analysis: Optional[Dict[str, Any]] = None,
    intro_window: Optional[Dict[str, float]] = None,
    max_clips: int = 3,
    min_clip_sec: float = 25.0,
    max_clip_sec: float = 55.0,
) -> List[Dict[str, Any]]:
    """0-credit audio-energy + WPM Shorts clip finder snapped cleanly to FFmpeg silences.

    Strictly excludes the channel intro window and any ``[Intro]`` / ``চ্যানেল ইন্ট্রো`` marker.
    """
    aa = audio_analysis if isinstance(audio_analysis, dict) else {}
    ta = topic_analysis if isinstance(topic_analysis, dict) else {}
    meta = aa.get("metadata") if isinstance(aa.get("metadata"), dict) else {}
    dur = float((meta or {}).get("duration_sec") or 0.0)
    if dur <= 0 and segments:
        dur = float(segments[-1].get("end") or segments[-1].get("start") or 0.0)
    if dur <= 0:
        return []

    iw = intro_window if isinstance(intro_window, dict) else (
        aa.get("intro_window") if isinstance(aa.get("intro_window"), dict) else None
    )
    intro_start = float(iw.get("start") or 0.0) if iw else 0.0
    intro_end = float(iw.get("end") or 0.0) if iw else 0.0
    has_intro = bool(iw and intro_end > intro_start)
    excl_end = intro_end + 5.0 if has_intro else 0.0

    # Also detect inline [Intro] marker segments inside the transcript
    if not has_intro:
        for seg in segments or []:
            if isinstance(seg, dict) and _is_intro_text(str(seg.get("text") or "")):
                intro_start = float(seg.get("start") or 0.0)
                intro_end = float(seg.get("end") or intro_start + 5.0)
                has_intro = True
                excl_end = intro_end + 5.0
                break

    def _overlaps_intro(st_t: float, en_t: float) -> bool:
        if not has_intro:
            return False
        return st_t < excl_end and en_t > intro_start

    peaks = list(ta.get("energy_peaks") or aa.get("energy_peaks") or [])
    silences = list(aa.get("silences") or [])
    topic_bounds = list(ta.get("topic_boundaries") or aa.get("topic_boundaries") or [])
    avg_wpm = float(ta.get("avg_wpm") or aa.get("avg_wpm") or 130.0)
    bounds = _collect_audio_boundaries(silences, topic_bounds)

    candidates: List[Dict[str, Any]] = []
    if peaks:
        for p in peaks:
            if not isinstance(p, dict):
                continue
            t_mid = float(p.get("seconds") if p.get("seconds") is not None else p.get("time") or 0.0)
            if has_intro and intro_start <= t_mid < excl_end:
                continue
            loud_score = float(p.get("score") or 60.0)
            local_wpm = float(p.get("wpm") or avg_wpm)
            wpm_boost = min(20.0, max(-10.0, ((local_wpm - avg_wpm) / max(avg_wpm, 60.0)) * 30.0))
            combined = max(0.0, min(100.0, loud_score * 0.8 + 15.0 + wpm_boost))
            candidates.append(
                {
                    "center": t_mid,
                    "score": combined,
                    "reason": f"Vocal energy peak ({local_wpm:.0f} WPM, score {combined:.0f}/100)",
                }
            )
        candidates.sort(key=lambda x: x["score"], reverse=True)
    if not candidates and topic_bounds:
        for tb in topic_bounds[:6]:
            if isinstance(tb, dict) and tb.get("seconds") is not None:
                tb_sec = float(tb["seconds"])
                if has_intro and intro_start <= tb_sec < excl_end:
                    continue
                candidates.append(
                    {
                        "center": tb_sec + 15.0,
                        "score": 68.0,
                        "reason": f"Topic transition hook: {tb.get('title') or 'New section'}",
                    }
                )
    if not candidates:
        safe_start = excl_end + 10.0 if has_intro else 0.0
        span = max(10.0, dur - safe_start)
        for frac in (0.15, 0.45, 0.75):
            candidates.append({"center": safe_start + span * frac, "score": 55.0, "reason": "Key pacing highlight"})

    def _snippet_at(start_t: float, end_t: float) -> str:
        for seg in segments or []:
            if not isinstance(seg, dict):
                continue
            s_t = float(seg.get("start") or 0.0)
            if start_t <= s_t <= end_t:
                txt = str(seg.get("text") or "").strip()
                if not txt or _is_intro_text(txt):
                    continue
                clean = re.sub(r"\[[^\]]*\]", "", txt).strip(" -,:;।")
                if len(clean) >= 8:
                    return clean[:72]
        return ""

    clips: List[Dict[str, Any]] = []
    for cand in candidates:
        if len(clips) >= max_clips:
            break
        target_len = min(max_clip_sec, max(min_clip_sec, min(42.0, dur * 0.6)))
        min_allowed_start = excl_end if has_intro else 0.0
        raw_start = max(min_allowed_start, cand["center"] - target_len * 0.35)
        raw_end = min(dur, raw_start + target_len)
        if raw_end - raw_start < min(15.0, dur * 0.5):
            raw_start = max(min_allowed_start, dur - target_len)
            raw_end = dur
        if _overlaps_intro(raw_start, raw_end) or raw_end <= raw_start + 5.0:
            continue

        snapped_start = _nearest_boundary(raw_start, bounds, tolerance=3.5) if bounds else raw_start
        snapped_end = _nearest_boundary(raw_end, bounds, tolerance=3.5) if bounds else raw_end
        if snapped_start < min_allowed_start:
            snapped_start = raw_start
        if snapped_end - snapped_start < min(15.0, dur * 0.5) or snapped_end > dur:
            snapped_start, snapped_end = raw_start, raw_end
        if _overlaps_intro(snapped_start, snapped_end):
            continue

        if any(not (snapped_end <= c["start"] + 4.0 or snapped_start >= c["end"] - 4.0) for c in clips):
            continue

        snip = _snippet_at(snapped_start, snapped_end)
        if snip and len(snip) > 48:
            title = (snip[:48].rsplit(" ", 1)[0].strip(" ,;:-") or snip[:48]) + "…"
        else:
            title = snip or f"Key Highlight #{len(clips) + 1}"
        score_val = round(cand["score"], 1)
        clips.append(
            {
                "title": title,
                "start": round(snapped_start, 2),
                "end": round(snapped_end, 2),
                "start_ts": _fmt(int(round(snapped_start))),
                "end_ts": _fmt(int(round(snapped_end))),
                "hook_reason": cand["reason"],
                "energy_wpm_score": score_val,
            }
        )

    clips.sort(key=lambda c: c["start"])
    return clips


def _extractive_chunk_summary(chunk: Dict[str, Any]) -> Dict[str, Any]:
    text = str(chunk.get("text") or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]
    first = sentences[0] if sentences else text[:120]
    topic_words = first.split()[:7]
    topic = " ".join(topic_words).strip(" ,.;:-") or f"Part {chunk['index'] + 1}"
    key_takeaway = first[:160]
    best_quote = max(sentences, key=lambda s: len(s) if len(s) <= 140 else 0, default=first)[:140]
    exclam_bonus = 12.0 if ("!" in best_quote or "?" in best_quote) else 0.0
    hook_score = round(min(100.0, 55.0 + exclam_bonus + min(25.0, len(best_quote) / 6.0)), 1)
    return {
        "index": chunk["index"],
        "start": chunk["start"],
        "end": chunk["end"],
        "start_ts": chunk["start_ts"],
        "end_ts": chunk["end_ts"],
        "topic": topic[:80],
        "key_takeaway": key_takeaway,
        "best_quote": best_quote,
        "hook_score": hook_score,
    }


def _build_title_variants(base_title: str, raw_variants: Any = None) -> List[str]:
    out: List[str] = []
    if isinstance(raw_variants, list):
        for v in raw_variants:
            s = str(v or "").strip()
            if s and s not in out:
                out.append(s[:100])
    clean_base = str(base_title or "").strip()
    if clean_base and clean_base not in out:
        out.insert(0, clean_base[:100])
    if len(out) < 3 and clean_base:
        # Clean, grammatical fallback angles (never emit broken "How to Fast...")
        base_core = re.sub(r"\s*[—–|:]\s*.*$", "", clean_base).strip() or clean_base
        extras = [
            f"{base_core} — Complete Guide",
            f"{base_core} (Step-by-Step Breakdown)",
            f"{base_core}: Common Mistakes to Avoid",
        ]
        for ex in extras:
            if len(out) >= 5:
                break
            trimmed = ex[:100]
            if trimmed not in out:
                out.append(trimmed)
    return out[:5]


def run_audio_seo_pipeline(
    *,
    mode: Optional[str],
    filename: str,
    transcript_result: Dict[str, Any],
    audio_analysis: Optional[Dict[str, Any]] = None,
    topic_analysis: Optional[Dict[str, Any]] = None,
    extra_instructions: Optional[str] = None,
    groq_keys: Optional[List[str]] = None,
    groq_model: str = "",
    byo_provider: Optional[str] = None,
    language: Optional[str] = None,
    tubedesk_api_key: str = "",
    cloud_url: Optional[str] = None,
    seo_gen: Optional[Any] = None,
    progress_callback: ProgressCb = None,
    map_summarize_fn: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    seo_caller_fn: Optional[Callable[..., Tuple[Dict[str, Any], Optional[Any]]]] = None,
) -> Tuple[Dict[str, Any], Optional[Any]]:
    """Run short single-pass OR long-video Audio-First hierarchical Map-Reduce SEO."""
    if seo_caller_fn is None:
        from core.provider_router import generate_seo_for_mode as _gen_seo

        seo_caller_fn = _gen_seo

    compact_intel = build_audio_intelligence_compact(audio_analysis, topic_analysis)
    duration_sec = float(
        compact_intel.get("duration_sec")
        or transcript_result.get("duration")
        or 0.0
    )
    segments = list(transcript_result.get("segments") or [])
    full_text = str(transcript_result.get("text") or "")
    timestamped_text = str(transcript_result.get("timestamped_text") or full_text)
    silences = (audio_analysis or {}).get("silences") if isinstance(audio_analysis, dict) else None
    topic_bounds = (topic_analysis or {}).get("topic_boundaries") if isinstance(topic_analysis, dict) else None

    long_mode = is_long_video(duration_sec, full_text)
    chunk_summaries: List[Dict[str, Any]] = []

    duration_rule = ""
    if duration_sec > 0:
        d_mins = int(duration_sec // 60)
        d_secs = int(round(duration_sec % 60))
        duration_label = f"{d_mins} min {d_secs} sec" if d_mins > 0 else f"{d_secs} sec"
        duration_rule = (
            f"EXACT VIDEO DURATION: {duration_label} ({duration_sec:.0f}s). "
            "DURATION HONESTY RULE: NEVER invent a shorter time promise (e.g. 'in 5 Minutes') "
            f"when the actual video is {duration_label}. "
            "Return 3-5 distinct high-CTR title_variants (Curiosity, Benefit/Result, Contrarian/Mistake, Direct Search)."
        )

    if long_mode:
        if progress_callback:
            progress_callback(0.15, "Splitting long audio along topic & silence boundaries…")
        chunks = split_transcript_into_chunks(
            segments,
            duration_sec=duration_sec,
            silences=silences,
            topic_boundaries=topic_bounds,
            transcript_text=full_text,
        )
        total_chunks = max(1, len(chunks))
        for idx, ch in enumerate(chunks):
            if progress_callback:
                progress_callback(
                    0.20 + 0.45 * (idx / total_chunks),
                    f"Map-Reduce SEO: summarizing chunk {idx + 1}/{total_chunks} ({ch['start_ts']}–{ch['end_ts']})…",
                )
            if map_summarize_fn is not None:
                try:
                    mapped = map_summarize_fn(ch)
                    if isinstance(mapped, dict):
                        mapped.setdefault("start", ch["start"])
                        mapped.setdefault("end", ch["end"])
                        mapped.setdefault("start_ts", ch["start_ts"])
                        mapped.setdefault("end_ts", ch["end_ts"])
                        chunk_summaries.append(mapped)
                        continue
                except Exception:
                    pass
            chunk_summaries.append(_extractive_chunk_summary(ch))

        digest_lines = []
        for cs in chunk_summaries:
            takeaway = str(cs.get("key_takeaway") or "")
            quote = str(cs.get("best_quote") or "")
            score = cs.get("hook_score")
            digest_lines.append(
                f"[{cs['start_ts']}–{cs['end_ts']}] {cs.get('topic', '')} | {takeaway}"
                + (f" | Quote: {quote}" if quote else "")
                + (f" | HookScore: {score}" if score is not None else "")
            )
        reduce_transcript = "\n".join(digest_lines)[:11000]
        extra_bits = [str(extra_instructions or "").strip(), duration_rule]
        extra_bits.append(
            f"LONG VIDEO AUDIO MAP-REDUCE ({len(chunk_summaries)} sections, total duration {_fmt(int(duration_sec))}). "
            "Use the exact section timestamps above for YouTube chapters (strictly ascending, starting at 00:00, "
            f"and NEVER exceeding {_fmt(int(duration_sec))}). "
            "Write thumbnail_prompt derived purely from the strongest spoken hook/contrast (no text, no equations)."
        )
        effective_extra = " ".join(b for b in extra_bits if b).strip()
        effective_transcript = reduce_transcript
    else:
        extra_bits = [str(extra_instructions or "").strip(), duration_rule]
        effective_extra = " ".join(b for b in extra_bits if b).strip()
        effective_transcript = timestamped_text

    if progress_callback:
        progress_callback(0.75, "Synthesizing high-CTR SEO & silence-snapped chapters…")

    seo_result, seo_gen = seo_caller_fn(
        mode=mode,
        filename=filename,
        timestamped_transcript=effective_transcript,
        video_duration_seconds=duration_sec,
        extra_instructions=effective_extra,
        groq_keys=groq_keys,
        groq_model=groq_model,
        byo_provider=byo_provider,
        language=language,
        tubedesk_api_key=tubedesk_api_key,
        cloud_url=cloud_url,
        seo_gen=seo_gen,
        audio_intelligence=compact_intel or None,
        progress_callback=progress_callback,
    )

    desc = str(seo_result.get("description") or "")
    if duration_sec > 0:
        desc = clamp_and_snap_chapters(
            desc,
            duration_sec=duration_sec,
            silences=silences,
            topic_boundaries=topic_bounds,
        )
        if long_mode and chunk_summaries and not _TS_RE.search(desc):
            chap_block = _format_chapters_block(chunk_summaries, duration_sec)
            if chap_block:
                desc = f"{desc.strip()}\n\nTIMESTAMPS\n{chap_block}".strip()
    seo_result["description"] = desc

    seo_result["title_variants"] = _build_title_variants(
        seo_result.get("title", ""),
        seo_result.get("title_variants"),
    )

    intro_win = (audio_analysis or {}).get("intro_window") if isinstance(audio_analysis, dict) else None
    intro_start = float(intro_win.get("start") or 0.0) if isinstance(intro_win, dict) else 0.0
    intro_excl_end = (float(intro_win.get("end") or 0.0) + 5.0) if isinstance(intro_win, dict) else 0.0

    raw_clips = seo_result.get("viral_clips")
    if isinstance(raw_clips, list) and raw_clips:
        clean_clips = []
        for c in raw_clips[:3]:
            if not isinstance(c, dict):
                continue
            st = max(0.0, float(c.get("start") or 0.0))
            en = float(c.get("end") or (st + 30.0))
            if duration_sec > 0:
                en = min(duration_sec, en)
            if intro_excl_end > intro_start and st < intro_excl_end and en > intro_start:
                continue
            if _is_intro_text(str(c.get("title") or "")):
                continue
            if en > st + 5.0:
                sc = round(float(c.get("energy_wpm_score") or c.get("energy_score") or 75.0), 1)
                clean_clips.append(
                    {
                        "title": str(c.get("title") or "Viral Clip")[:80],
                        "start": round(st, 2),
                        "end": round(en, 2),
                        "start_ts": str(c.get("start_ts") or _fmt(int(round(st)))),
                        "end_ts": str(c.get("end_ts") or _fmt(int(round(en)))),
                        "hook_reason": str(c.get("hook_reason") or "Strong spoken hook")[:140],
                        "energy_wpm_score": sc,
                    }
                )
        seo_result["viral_clips"] = clean_clips or extract_deterministic_viral_clips(
            audio_analysis, segments, topic_analysis=topic_analysis, intro_window=intro_win
        )
    else:
        seo_result["viral_clips"] = extract_deterministic_viral_clips(
            audio_analysis, segments, topic_analysis=topic_analysis, intro_window=intro_win
        )

    seo_result["mapreduce_used"] = bool(long_mode)
    seo_result["chunk_count"] = len(chunk_summaries) if long_mode else 1
    if chunk_summaries:
        seo_result["chunk_map"] = chunk_summaries

    return seo_result, seo_gen
