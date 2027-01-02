"""Zero-bloat Audio-First Video Intelligence engine for TubeDesk v0.8.0.

Works identically on video files (.mp4, .mkv, .mov, .webm) and audio-only
podcasts (.mp3, .wav, .m4a, .flac, .ogg) using ONLY bundled FFmpeg (-vn),
NumPy, and Python stdlib — adding ~0 MB to the installer and 0 AI credits.

Capabilities:
  1. ``extract_audio_metadata`` — fast header-only probe (no full decode)
  2. ``prepare_clean_speech_audio`` — temporary 16 kHz mono WAV with adaptive
     FFmpeg speech cleanup (``highpass + afftdn + dynaudnorm`` + safe fallback)
  3. ``build_whisper_initial_prompt`` — Channel DNA + filename glossary (<=220 chars)
  4. ``analyze_audio`` — single-pass ``silencedetect + ebur128`` extraction,
     loudness/energy peaks, dead-air %, and deterministic Audio Health Score
  5. ``segment_audio_topics`` — prosody (WPM / pause density) + pure-Python
     NumPy sliding-window TF-IDF Cosine Similarity (TextTiling-style) topic
     boundaries snapped to nearest FFmpeg silence pauses (Unicode/Bengali safe)
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from core.chapter_validator import _fmt
from core.win_process import windows_no_window_kwargs

ProgressCb = Optional[Callable[[float, str], None]]

CLEAN_SPEECH_FILTER_FULL = "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11"
CLEAN_SPEECH_FILTER_DENOISE_GENTLE = "highpass=f=80,afftdn=nr=4:nf=-45,loudnorm=I=-16:TP=-1.5:LRA=11"
CLEAN_SPEECH_FILTER_LITE = "highpass=f=80,dynaudnorm=f=150:g=15:m=5"

_UNICODE_PUNCT_TRANS = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
        "\u2026": " ",
    }
)

_FILENAME_NOISE_RE = re.compile(
    r"\b(1080p|720p|480p|2160p|4k|8k|hd|uhd|final|draft|export|edited|render|raw|copy|v\d+|mp4|mkv|mov|webm|mp3|wav|m4a|\d{4}[-_]\d{2}[-_]\d{2})\b",
    re.IGNORECASE,
)

# Compact multilingual stopword set (English + common Bengali function words)
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "that", "this", "with", "you", "your", "are", "from",
        "have", "has", "had", "was", "were", "will", "would", "could", "should",
        "can", "not", "but", "what", "when", "where", "which", "who", "how", "why",
        "all", "any", "one", "two", "out", "about", "into", "over", "then", "than",
        "them", "they", "their", "there", "here", "just", "also", "very", "more",
        "some", "like", "know", "going", "want", "need", "make", "take", "get",
        "let", "our", "its", "been", "being", "does", "did", "done", "yes", "now",
        "so", "if", "or", "an", "as", "at", "by", "in", "is", "it", "of", "on", "to",
        "we", "he", "she", "my", "me", "do", "up", "no", "ok", "okay", "right",
        # Bengali stopwords & spoken fillers
        "এবং", "কিন্তু", "তবে", "যে", "জে", "এই", "সেই", "ওই", "এর", "একটি", "একটা",
        "করে", "করা", "করো", "করি", "করব", "করবেন", "করতে", "করছেন", "দেখি", "দেখুন",
        "দেখতে", "দেখবো", "হবে", "হয়", "হয়ে", "হয়েছে", "হচ্ছে", "হছে", "হলো", "আছে",
        "নেই", "ছিল", "থেকে", "জন্য", "দিয়ে", "নিয়ে", "সাথে", "আমি", "আমরা", "আমাদের",
        "আপনি", "আপনে", "আপনারা", "আপনার", "তুমি", "তোমার", "তোমরা", "এটা", "ওটা",
        "সেটা", "কি", "কী", "কেন", "কিভাবে", "কখন", "কোথায়", "আর", "না", "হ্যাঁ",
        "খুব", "এখন", "তাহলে", "কারণ", "যদি", "বা", "ও", "তো", "আছা", "আচ্ছা", "এখানে",
        "ওখানে", "সেখানে", "মানে", "তাই", "একটু", "অনেক", "ধরুন", "বলছি", "বলে", "বলতে",
        "আসলে", "এবার", "তারপর", "যখন", "তখন", "ভালো", "এভাবে", "ওকে", "ঠিক", "হ্যালো",
        "আজকে", "ভিডিও", "ভিডিওতে", "গেলো", "গেছে", "হয়ে", "কোনো", "কোন", "সব", "কিছু",
        "কেমন", "বেশি", "কম", "নিজে", "মতো", "পাবে", "পাবেন", "পারেন", "পারো", "পারি",
        "চলো", "চলুন", "শুরু", "শেষ",
        # Hindi stopwords & spoken fillers
        "और", "लेकिन", "तो", "यह", "वह", "इस", "उस", "एक", "है", "हैं", "था", "थे",
        "थी", "कर", "करो", "करते", "करना", "देखी", "देखो", "देखते", "आप", "मैं", "हम",
        "तुम", "क्या", "क्यों", "कैसे", "कब", "कहाँ", "नहीं", "हाँ", "अब", "फिर", "यहाँ",
        "वहाँ", "मतलब", "इसलिए", "अच्छा", "ठीक", "हैलो", "वीडियो", "बहुत", "थोड़ा", "के",
        "की", "का", "को", "में", "से", "पर", "ने", "भी", "ही", "हो", "रहा", "रही", "रहे",
    }
)


def _get_ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _run_ffmpeg(cmd: List[str], timeout: float = 120.0) -> subprocess.CompletedProcess:
    from core.win_process import low_priority_subprocess_kwargs

    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        **low_priority_subprocess_kwargs(),
    )


def _atomic_write_json(dest: Path, data: Dict[str, Any]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, dest)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def extract_audio_metadata(media_path: str) -> Dict[str, Any]:
    """Fast header-only FFmpeg probe (works on video & audio-only files)."""
    meta: Dict[str, Any] = {
        "duration_sec": 0.0,
        "audio_codec": "",
        "sample_rate_hz": 0,
        "channels": 0,
        "audio_bitrate_kbps": 0,
        "has_video": False,
        "file_size_mb": 0.0,
    }
    p = Path(str(media_path or ""))
    if not p.is_file():
        return meta
    try:
        meta["file_size_mb"] = round(p.stat().st_size / (1024 * 1024), 2)
    except OSError:
        pass

    try:
        ffmpeg = _get_ffmpeg_exe()
        proc = _run_ffmpeg([ffmpeg, "-hide_banner", "-i", str(p)], timeout=15.0)
        stderr = proc.stderr or ""
    except Exception:
        return meta

    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if m_dur:
        meta["duration_sec"] = round(
            int(m_dur.group(1)) * 3600
            + int(m_dur.group(2)) * 60
            + float(m_dur.group(3)),
            2,
        )

    if re.search(r"Stream #\d+:\d+.*:\s*Video:", stderr):
        meta["has_video"] = True

    m_aud = re.search(r"Stream #\d+:\d+.*:\s*Audio:\s*([^,\n]+)(?:,\s*(\d+)\s*Hz)?(?:,\s*(mono|stereo|\d+(?:\.\d+)?\s*channels?))?", stderr)
    if m_aud:
        meta["audio_codec"] = m_aud.group(1).strip().split(" ")[0]
        if m_aud.group(2):
            meta["sample_rate_hz"] = int(m_aud.group(2))
        ch_raw = (m_aud.group(3) or "").lower()
        if "mono" in ch_raw:
            meta["channels"] = 1
        elif "stereo" in ch_raw:
            meta["channels"] = 2
        else:
            m_ch = re.search(r"(\d+)", ch_raw)
            if m_ch:
                meta["channels"] = int(m_ch.group(1))

    m_br = re.search(r"Audio:.*?(\d+)\s*kb/s", stderr)
    if m_br:
        meta["audio_bitrate_kbps"] = int(m_br.group(1))

    return meta


def prepare_clean_speech_audio(
    media_path: str,
    *,
    enable_cleanup: bool = True,
    gentle_denoise: bool = False,
    temp_dir: Optional[str] = None,
    timeout: float = 240.0,
) -> str:
    """Extract a temporary ASCII-named 16 kHz mono WAV optimized for Whisper speech recognition.

    When ``enable_cleanup=True``, applies speech-preserving broadcast normalization:
      ``highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11``
    (or optional ``gentle_denoise=True`` adding light ``afftdn=nr=4:nf=-45``)
    so quiet creator microphones (-28 to -22 LUFS) and soft Bengali consonants
    are preserved cleanly before Whisper runs.

    Caller MUST remove the returned file via ``cleanup_temp_audio(path)`` in a ``finally`` block.
    """
    src = Path(str(media_path or ""))
    if not src.is_file():
        raise FileNotFoundError(f"Media file not found: {media_path}")

    out_dir = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir())
    out_dir.mkdir(parents=True, exist_ok=True)
    out_wav = out_dir / f"tubedesk_clean_{uuid.uuid4().hex[:10]}.wav"

    ffmpeg = _get_ffmpeg_exe()
    if enable_cleanup:
        primary = CLEAN_SPEECH_FILTER_DENOISE_GENTLE if gentle_denoise else CLEAN_SPEECH_FILTER_FULL
        filter_chain_candidates: List[Optional[str]] = [primary, CLEAN_SPEECH_FILTER_LITE, None]
    else:
        filter_chain_candidates = [None]

    last_err = ""
    for flt in filter_chain_candidates:
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
        ]
        if flt:
            cmd.extend(["-af", flt])
        cmd.extend(["-c:a", "pcm_s16le", str(out_wav)])
        try:
            proc = _run_ffmpeg(cmd, timeout=timeout)
            if proc.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 44:
                return str(out_wav)
            last_err = (proc.stderr or "").strip()[:240]
        except Exception as exc:
            last_err = str(exc)[:240]
        cleanup_temp_audio(str(out_wav))

    raise RuntimeError(f"Failed to prepare clean speech audio: {last_err or 'FFmpeg exited with error'}")


def cleanup_temp_audio(path: Optional[str]) -> None:
    """Safely delete a temporary WAV/audio file (no-op if missing)."""
    if not path:
        return
    try:
        p = Path(path)
        if p.is_file():
            p.unlink()
    except OSError:
        pass


_NON_LATIN_LANG_CODES = frozenset(
    {"bn", "hi", "ar", "ja", "ko", "zh", "ur", "ru", "th", "ta", "ne", "fa", "te", "ml"}
)


def _is_non_latin_language(code: Optional[str]) -> bool:
    raw = str(code or "").strip().lower()
    if not raw or raw in ("auto", "auto-detect"):
        return False
    m = re.search(r"\(([a-z]{2})\)", raw)
    if m:
        raw = m.group(1)
    if raw in _NON_LATIN_LANG_CODES:
        return True
    return any(tok in raw for tok in ("bengali", "bangla", "hindi", "arabic", "urdu", "japanese", "korean", "chinese", "nepali", "tamil"))


def build_whisper_initial_prompt(
    filename: str,
    *,
    language: Optional[str] = None,
    channel_dna: Optional[Dict[str, Any]] = None,
    max_chars: int = 220,
) -> str:
    """Build a script-aware Channel DNA + filename glossary prompt for Whisper.

    For non-Latin targets (e.g. Bengali, Hindi, Arabic), keeps the prompt strictly
    ``<= 120`` chars containing only short domain terms/proper nouns (no English
    prose sentences) so Whisper is never pulled toward phonetic transliteration.
    """
    dna = channel_dna if isinstance(channel_dna, dict) else {}
    if isinstance(dna.get("dna"), dict):
        dna = dna["dna"]

    non_latin = _is_non_latin_language(language) or (
        not language and _is_non_latin_language(dna.get("primary_language"))
    )
    cap = max(40, min(int(max_chars or 220), 120 if non_latin else 220))

    candidates: List[str] = []

    # 1. Channel identity & keyword pillars (high value for spelling accuracy)
    ch_name = str(dna.get("channel_name") or "").strip()
    if ch_name and (not non_latin or len(ch_name.split()) <= 3):
        candidates.append(ch_name)

    raw_pillars = dna.get("seo_keyword_pillars") or dna.get("keyword_pillars") or ""
    if isinstance(raw_pillars, list):
        pillars = [str(x).strip() for x in raw_pillars if str(x).strip()]
    elif isinstance(raw_pillars, str) and raw_pillars.strip():
        pillars = [p.strip() for p in re.split(r"[,;|\n]+", raw_pillars) if p.strip()]
    else:
        pillars = []

    for p in pillars:
        if non_latin and len(p.split()) > 3:
            continue
        candidates.append(p)

    # 2. Cleaned filename stem terms
    stem = Path(str(filename or "")).stem
    if stem:
        stem = stem.translate(_UNICODE_PUNCT_TRANS)
        stem = re.sub(r"[_]+", " ", stem)
        stem = _FILENAME_NOISE_RE.sub(" ", stem)
        stem = re.sub(r"\s{2,}", " ", stem).strip(" -.,")
        if len(stem) >= 3 and (not non_latin or len(stem.split()) <= 4):
            candidates.append(stem)

    # 3. Short positioning phrase ONLY for Latin-script targets (never pull Bengali toward English prose)
    if not non_latin:
        positioning = str(dna.get("positioning") or "").strip()
        if positioning:
            pos_first = re.split(r"[.!?\n—–]+", positioning)[0].strip()
            if 3 <= len(pos_first) <= 72:
                candidates.append(pos_first)

    # Deduplicate case-insensitively and strip control chars / prompt tags
    seen = set()
    kept: List[str] = []
    cur_len = 0
    max_tokens = 5 if non_latin else 16

    for raw in candidates:
        if len(kept) >= max_tokens:
            break
        clean = unicodedata.normalize("NFC", str(raw).translate(_UNICODE_PUNCT_TRANS))
        clean = re.sub(r"[\x00-\x1f\x7f<>]+", " ", clean)
        clean = re.sub(r"\s{2,}", " ", clean).strip(" ,;:-")
        if not clean or len(clean) < 2:
            continue
        key = clean.lower()
        if key in seen:
            continue
        sep_len = 2 if kept else 0
        if cur_len + sep_len + len(clean) <= cap:
            kept.append(clean)
            seen.add(key)
            cur_len += sep_len + len(clean)
        elif not kept:
            trimmed = clean[:cap].rsplit(" ", 1)[0].strip(" ,;:-") or clean[:cap]
            kept.append(trimmed)
            seen.add(key)
            break
        else:
            break

    return ", ".join(kept)[:cap].strip(" ,")


def _parse_silences_and_ebur128(
    stderr: str,
    duration_sec: float,
) -> Dict[str, Any]:
    silences: List[Dict[str, float]] = []
    open_start: Optional[float] = None
    momentary_samples: List[Tuple[float, float]] = []
    integrated_lufs: Optional[float] = None
    lra: Optional[float] = None
    true_peak_dbtp: Optional[float] = None

    in_summary = False
    for line in (stderr or "").splitlines():
        m_s = re.search(r"silence_start:\s*(-?\d+(?:\.\d+)?)", line)
        if m_s:
            open_start = max(0.0, float(m_s.group(1)))
            continue
        m_e = re.search(
            r"silence_end:\s*(-?\d+(?:\.\d+)?)\s*\|\s*silence_duration:\s*(-?\d+(?:\.\d+)?)",
            line,
        )
        if m_e:
            end_t = max(0.0, float(m_e.group(1)))
            dur_t = max(0.0, float(m_e.group(2)))
            start_t = open_start if open_start is not None else max(0.0, end_t - dur_t)
            silences.append(
                {
                    "start": round(start_t, 2),
                    "end": round(end_t, 2),
                    "duration": round(dur_t, 2),
                    "mid": round((start_t + end_t) / 2.0, 2),
                }
            )
            open_start = None
            continue

        if "Summary:" in line:
            in_summary = True
            continue

        if in_summary:
            m_i = re.search(r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS", line)
            if m_i:
                integrated_lufs = float(m_i.group(1))
                continue
            m_lra = re.search(r"\bLRA:\s*(-?\d+(?:\.\d+)?)\s*LU", line)
            if m_lra:
                lra = float(m_lra.group(1))
                continue
            m_pk = re.search(r"\bPeak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", line)
            if m_pk:
                true_peak_dbtp = float(m_pk.group(1))
                continue
        else:
            m_m = re.search(r"\bt:\s*(\d+(?:\.\d+)?).*?\bM:\s*(-?\d+(?:\.\d+)?)", line)
            if m_m:
                t_val = float(m_m.group(1))
                l_val = float(m_m.group(2))
                if l_val > -70.0:
                    momentary_samples.append((t_val, l_val))

    if open_start is not None and duration_sec > open_start + 0.4:
        end_t = round(duration_sec, 2)
        dur_t = round(end_t - open_start, 2)
        silences.append(
            {
                "start": round(open_start, 2),
                "end": end_t,
                "duration": dur_t,
                "mid": round((open_start + end_t) / 2.0, 2),
            }
        )

    total_silence = sum(s["duration"] for s in silences)
    eff_dur = max(duration_sec, 0.1)
    dead_air_pct = round(min(100.0, (total_silence / eff_dur) * 100.0), 1)

    vals = np.array([v for _, v in momentary_samples], dtype=np.float64) if momentary_samples else np.array([], dtype=np.float64)
    active_vals = vals[vals > -60.0] if vals.size else np.array([], dtype=np.float64)

    if integrated_lufs is None:
        integrated_lufs = float(np.mean(active_vals)) if active_vals.size else -24.0
    if lra is None:
        lra = float(np.percentile(active_vals, 90) - np.percentile(active_vals, 10)) if active_vals.size >= 4 else 0.0
    if true_peak_dbtp is None:
        true_peak_dbtp = float(np.max(active_vals)) + 1.5 if active_vals.size else -12.0

    # Coarse energy profile (~20-40 points max for compact JSON)
    energy_profile: List[Dict[str, float]] = []
    if momentary_samples:
        step = max(1, len(momentary_samples) // 32)
        for idx in range(0, len(momentary_samples), step):
            chunk = momentary_samples[idx : idx + step]
            t_avg = sum(t for t, _ in chunk) / len(chunk)
            l_avg = sum(v for _, v in chunk) / len(chunk)
            energy_profile.append(
                {
                    "time": round(t_avg, 1),
                    "loudness_lufs": round(l_avg, 1),
                }
            )

    # Identify spaced vocal excitement / emphasis peaks above median baseline
    energy_peaks: List[Dict[str, Any]] = []
    if momentary_samples:
        median_l = float(np.median(active_vals)) if active_vals.size else -24.0
        min_spacing = max(3.0, min(25.0, duration_sec / 12.0))
        ranked = sorted(momentary_samples, key=lambda x: x[1], reverse=True)
        min_val = float(np.min(active_vals)) if active_vals.size else -40.0
        max_val = float(np.max(active_vals)) if active_vals.size else -10.0
        span = max(1.0, max_val - min_val)

        for t_val, l_val in ranked:
            if len(energy_peaks) >= 10:
                break
            if l_val < median_l - 2.0 and energy_peaks:
                continue
            if any(abs(t_val - p["seconds"]) < min_spacing for p in energy_peaks):
                continue
            score = max(0.0, min(100.0, ((l_val - min_val) / span) * 100.0))
            energy_peaks.append(
                {
                    "time": round(t_val, 2),
                    "seconds": round(t_val, 2),
                    "timestamp": _fmt(int(round(t_val))),
                    "loudness_lufs": round(l_val, 1),
                    "delta_db": round(l_val - median_l, 1),
                    "score": round(score, 1),
                }
            )
        energy_peaks.sort(key=lambda p: p["seconds"])

    return {
        "silences": silences[:200],
        "total_silence_sec": round(total_silence, 2),
        "dead_air_pct": dead_air_pct,
        "integrated_lufs": round(integrated_lufs, 1),
        "lra": round(max(0.0, lra), 1),
        "true_peak_dbtp": round(true_peak_dbtp, 1),
        "energy_profile": energy_profile[:40],
        "energy_peaks": energy_peaks,
    }


def compute_audio_health_score(
    *,
    integrated_lufs: float,
    true_peak_dbtp: float,
    dead_air_pct: float,
    lra: float = 0.0,
) -> Dict[str, Any]:
    """Deterministic 0–100 Audio Health Score vs YouTube's -14 LUFS loudness target."""
    score = 100.0
    tips: List[str] = []

    lufs_diff = integrated_lufs - (-14.0)
    abs_diff = abs(lufs_diff)
    if abs_diff > 2.0:
        penalty = min(35.0, (abs_diff - 2.0) * 3.0)
        score -= penalty
        if lufs_diff < -2.0:
            tips.append(
                f"Audio is quiet ({integrated_lufs:.1f} LUFS vs YouTube -14 LUFS). Enable Speech Cleanup or add slight gain."
            )
        else:
            tips.append(
                f"Audio is loud ({integrated_lufs:.1f} LUFS vs YouTube -14 LUFS). YouTube may turn playback down."
            )

    if true_peak_dbtp > -0.5:
        score -= 18.0
        tips.append(
            f"Clipping risk detected (True Peak {true_peak_dbtp:.1f} dBTP > -1.0 dBTP). Apply a limiter at -1.0 dBTP."
        )
    elif true_peak_dbtp > -1.0:
        score -= 8.0
        tips.append(
            f"Peaks are tight ({true_peak_dbtp:.1f} dBTP). Aim for <= -1.0 dBTP to prevent AAC distortion."
        )

    if dead_air_pct > 25.0:
        score -= min(28.0, (dead_air_pct - 25.0) * 0.9)
        tips.append(
            f"High dead air ({dead_air_pct:.1f}% silence). Trim long pauses to boost viewer retention."
        )
    elif dead_air_pct > 15.0:
        score -= (dead_air_pct - 15.0) * 0.7
        tips.append(
            f"Moderate pauses ({dead_air_pct:.1f}% silence). Tightening gaps can improve pacing."
        )

    if lra > 14.0:
        score -= min(12.0, (lra - 14.0) * 1.5)
        tips.append(
            f"Wide loudness swing (LRA {lra:.1f} LU). Speech Cleanup smoothing will help balance quiet/loud parts."
        )

    if not tips:
        tips.append("Broadcast-clean audio levels near YouTube's -14 LUFS target with safe headroom.")

    final_score = int(round(max(0.0, min(100.0, score))))
    if final_score >= 85:
        grade = "A"
    elif final_score >= 70:
        grade = "B"
    elif final_score >= 55:
        grade = "C"
    else:
        grade = "D"

    return {
        "score": final_score,
        "grade": grade,
        "target_lufs": -14.0,
        "integrated_lufs": round(float(integrated_lufs), 1),
        "true_peak_dbtp": round(float(true_peak_dbtp), 1),
        "dead_air_pct": round(float(dead_air_pct), 1),
        "lra": round(float(lra), 1),
        "tips": tips[:3],
    }


def analyze_audio(
    media_path: str,
    output_dir: Optional[str | Path] = None,
    *,
    progress_callback: ProgressCb = None,
    timeout: float = 180.0,
) -> Dict[str, Any]:
    """Single-pass, 0-credit, audio-only (-vn) acoustic analysis saved to audio_analysis.json."""
    src = Path(str(media_path or ""))
    if not src.is_file():
        raise FileNotFoundError(f"Media file not found: {media_path}")

    if progress_callback:
        progress_callback(0.1, "Probing audio metadata…")

    meta = extract_audio_metadata(str(src))
    duration_sec = float(meta.get("duration_sec") or 0.0)

    if progress_callback:
        progress_callback(0.35, "Scanning silences & loudness peaks (-vn)…")

    ffmpeg = _get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-i",
        str(src),
        "-vn",
        "-af",
        "silencedetect=n=-35dB:d=0.5,ebur128=peak=true",
        "-f",
        "null",
        "-",
    ]
    proc = _run_ffmpeg(cmd, timeout=timeout)
    stderr = proc.stderr or ""

    parsed = _parse_silences_and_ebur128(stderr, duration_sec)
    if duration_sec <= 0.0 and parsed.get("energy_profile"):
        duration_sec = float(parsed["energy_profile"][-1]["time"])
        meta["duration_sec"] = round(duration_sec, 2)

    health = compute_audio_health_score(
        integrated_lufs=parsed["integrated_lufs"],
        true_peak_dbtp=parsed["true_peak_dbtp"],
        dead_air_pct=parsed["dead_air_pct"],
        lra=parsed["lra"],
    )

    result: Dict[str, Any] = {
        "version": 2,
        "engine": "audio_first",
        "metadata": meta,
        "silences": parsed["silences"],
        "total_silence_sec": parsed["total_silence_sec"],
        "dead_air_pct": parsed["dead_air_pct"],
        "integrated_lufs": parsed["integrated_lufs"],
        "lra": parsed["lra"],
        "true_peak_dbtp": parsed["true_peak_dbtp"],
        "energy_profile": parsed["energy_profile"],
        "energy_peaks": parsed["energy_peaks"],
        "audio_health": health,
    }

    if output_dir is not None:
        out_path = Path(output_dir) / "audio_analysis.json"
        _atomic_write_json(out_path, result)
        result["analysis_path"] = str(out_path)

    if progress_callback:
        progress_callback(1.0, "Audio analysis complete")
    return result


def _tokenize_multilingual(text: str) -> List[str]:
    """Unicode-safe multilingual word tokenizer (English, Bengali, Hindi, Arabic, etc.)."""
    raw = str(text or "").lower().translate(_UNICODE_PUNCT_TRANS)
    # Use regex supporting combining marks (\u0980-\u09FF Bengali, \u0900-\u097F Devanagari, etc.)
    tokens = re.findall(r"[\u0980-\u09FF]+|[\u0900-\u097F]+|[\u0600-\u06FF]+|[a-z0-9]{2,}|[^\W_\d]{2,}", raw, re.UNICODE)
    out: List[str] = []
    for tok in tokens:
        if len(tok) < 2 or tok in _STOPWORDS:
            continue
        out.append(tok)
    return out


def _nearest_silence_mid(
    ts: float,
    silences: Sequence[Dict[str, Any]],
    tolerance: float = 3.0,
) -> Tuple[float, bool]:
    best = ts
    best_dist = tolerance + 0.001
    snapped = False
    for s in silences or []:
        if not isinstance(s, dict):
            continue
        mid = s.get("mid")
        if mid is None:
            mid = (float(s.get("start") or 0.0) + float(s.get("end") or 0.0)) / 2.0
        dist = abs(float(mid) - ts)
        if dist < best_dist:
            best_dist = dist
            best = float(mid)
            snapped = True
    return best, snapped


def _compute_tfidf_matrix(window_docs: List[List[str]]) -> Tuple[np.ndarray, List[str]]:
    """Pure-Python + NumPy L2-normalized TF-IDF matrix."""
    vocab_map: Dict[str, int] = {}
    for doc in window_docs:
        for tok in doc:
            if tok not in vocab_map:
                vocab_map[tok] = len(vocab_map)
    vocab = sorted(vocab_map.keys(), key=lambda t: vocab_map[t])
    n_docs = len(window_docs)
    n_terms = len(vocab)
    if n_docs == 0 or n_terms == 0:
        return np.zeros((n_docs, 0), dtype=np.float64), vocab

    tf = np.zeros((n_docs, n_terms), dtype=np.float64)
    for i, doc in enumerate(window_docs):
        for tok in doc:
            tf[i, vocab_map[tok]] += 1.0

    # Sublinear TF weighting + smoothed IDF
    nonzero = tf > 0
    tf[nonzero] = 1.0 + np.log(tf[nonzero])
    df = np.sum(nonzero, axis=0)
    idf = np.log((1.0 + n_docs) / (1.0 + df)) + 1.0
    mat = tf * idf

    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0.0] = 1.0
    return mat / norms, vocab


def segment_audio_topics(
    segments: Sequence[Dict[str, Any]],
    silences: Optional[Sequence[Dict[str, Any]]] = None,
    *,
    duration_sec: float = 0.0,
    energy_peaks: Optional[Sequence[Dict[str, Any]]] = None,
    max_boundaries: int = 24,
) -> Dict[str, Any]:
    """Compute per-window WPM prosody and TF-IDF TextTiling topic shift boundaries."""
    segs = [
        s for s in (segments or [])
        if isinstance(s, dict) and str(s.get("text") or "").strip()
    ]
    silence_list = list(silences or [])
    total_dur = float(duration_sec or 0.0)
    if segs:
        last_end = max(float(s.get("end") or s.get("start") or 0.0) for s in segs)
        total_dur = max(total_dur, last_end)

    if not segs or total_dur <= 0.0:
        return {
            "avg_wpm": 0.0,
            "window_prosody": [],
            "topic_boundaries": [],
            "energy_peaks": list(energy_peaks or [])[:10],
            "pacing_summary": "Insufficient transcript segments for topic segmentation.",
        }

    # Total words & active speaking duration for overall WPM
    total_words = 0
    speech_dur = 0.0
    for s in segs:
        w = len(str(s["text"]).split())
        total_words += w
        st = float(s.get("start") or 0.0)
        en = max(st, float(s.get("end") or st))
        speech_dur += max(0.1, en - st)

    effective_speech_min = max(speech_dur, min(total_dur, max(1.0, speech_dur))) / 60.0
    avg_wpm = round(min(400.0, total_words / max(effective_speech_min, 1e-3)), 1)

    # Adaptive window duration so 1-hour videos use 60-90s windows & short clips still segment cleanly
    if total_dur >= 600.0:
        win_sec = 60.0
    elif total_dur >= 180.0:
        win_sec = 45.0
    elif total_dur >= 60.0:
        win_sec = 25.0
    else:
        win_sec = max(5.0, total_dur / 6.0)

    n_windows = max(1, int(np.ceil(total_dur / win_sec)))
    if n_windows > 96:
        win_sec = total_dur / 96.0
        n_windows = 96

    # Bucket segments into windows
    win_texts: List[List[str]] = [[] for _ in range(n_windows)]
    win_words: List[int] = [0 for _ in range(n_windows)]
    for s in segs:
        st = float(s.get("start") or 0.0)
        en = float(s.get("end") or st)
        mid = 0.5 * (st + en)
        idx = min(n_windows - 1, max(0, int(mid / win_sec)))
        txt = str(s["text"]).strip()
        win_texts[idx].append(txt)
        win_words[idx] += len(txt.split())

    # Build non-empty windows for prosody + TF-IDF
    active_windows: List[Dict[str, Any]] = []
    window_docs: List[List[str]] = []
    for i in range(n_windows):
        ws = round(i * win_sec, 2)
        we = round(min(total_dur, (i + 1) * win_sec), 2)
        joined = " ".join(win_texts[i]).strip()
        if not joined:
            continue
        dur_w = max(0.5, we - ws)
        pause_sec = sum(
            max(0.0, min(we, float(si.get("end") or 0.0)) - max(ws, float(si.get("start") or 0.0)))
            for si in silence_list
            if isinstance(si, dict)
        )
        wpm = round(min(400.0, (win_words[i] / dur_w) * 60.0), 1)
        active_windows.append(
            {
                "start": ws,
                "end": we,
                "timestamp": _fmt(int(round(ws))),
                "wpm": wpm,
                "pause_density": round(min(1.0, pause_sec / dur_w), 2),
                "word_count": win_words[i],
            }
        )
        window_docs.append(_tokenize_multilingual(joined))

    # Pure-Python + NumPy sliding-window TF-IDF Cosine Similarity (TextTiling-style)
    topic_boundaries: List[Dict[str, Any]] = []
    if len(active_windows) >= 3:
        tfidf_mat, vocab = _compute_tfidf_matrix(window_docs)
        if tfidf_mat.shape[1] > 0:
            # Cosine similarity across boundary between window i and window i+1
            sims: List[float] = []
            for i in range(len(active_windows) - 1):
                sims.append(float(np.dot(tfidf_mat[i], tfidf_mat[i + 1])))

            # TextTiling depth score per gap
            depths: List[Tuple[int, float, float]] = []
            for i, sim in enumerate(sims):
                left_peak = max(sims[: i + 1]) if i > 0 else sim
                right_peak = max(sims[i:]) if i < len(sims) - 1 else sim
                depth = 0.5 * ((left_peak - sim) + (right_peak - sim))
                drop = max(0.0, min(1.0, 1.0 - sim))
                depths.append((i, depth, drop))

            drop_vals = np.array([d[2] for d in depths], dtype=np.float64)
            depth_vals = np.array([d[1] for d in depths], dtype=np.float64)
            min_drop_thresh = max(0.35, float(np.mean(drop_vals) + 0.1 * np.std(drop_vals)))
            min_spacing = max(win_sec * 0.8, min(90.0, total_dur / 10.0))

            # Prefer strongest similarity drops / depth valleys
            candidates = sorted(depths, key=lambda item: (item[1] * 0.6 + item[2] * 0.4), reverse=True)
            chosen: List[Dict[str, Any]] = []
            for gap_idx, depth, drop in candidates:
                if len(chosen) >= max_boundaries:
                    break
                if drop < min_drop_thresh and depth < 0.08:
                    continue
                raw_ts = float(active_windows[gap_idx + 1]["start"])
                snap_tol = max(3.0, min(15.0, win_sec * 0.55))
                snapped_ts, snapped = _nearest_silence_mid(raw_ts, silence_list, tolerance=3.0)
                if not snapped:
                    snapped_ts, snapped = _nearest_silence_mid(raw_ts, silence_list, tolerance=snap_tol)
                if snapped_ts < 1.0 or snapped_ts >= total_dur - 1.0:
                    continue
                if any(abs(snapped_ts - c["seconds"]) < min_spacing for c in chosen):
                    continue

                # Top terms characterizing the incoming topic window
                row = tfidf_mat[gap_idx + 1]
                top_indices = np.argsort(row)[::-1][:3]
                top_terms = [vocab[k] for k in top_indices if row[k] > 0.0]
                title = " / ".join(t.title() if t.isascii() else t for t in top_terms)[:80] or "Topic Shift"

                chosen.append(
                    {
                        "timestamp": _fmt(int(round(snapped_ts))),
                        "seconds": round(snapped_ts, 2),
                        "similarity_drop": round(drop, 3),
                        "snapped_to_silence": bool(snapped),
                        "top_terms": top_terms,
                        "title": title,
                    }
                )
            chosen.sort(key=lambda b: b["seconds"])
            topic_boundaries = chosen

    # Enrich energy peaks with nearest active window WPM
    enriched_peaks: List[Dict[str, Any]] = []
    for p in list(energy_peaks or [])[:10]:
        if not isinstance(p, dict):
            continue
        item = dict(p)
        p_sec = float(item.get("seconds") if item.get("seconds") is not None else item.get("time") or 0.0)
        item["seconds"] = round(p_sec, 2)
        item.setdefault("time", round(p_sec, 2))
        item.setdefault("timestamp", _fmt(int(round(p_sec))))
        local_wpm = avg_wpm
        for w in active_windows:
            if w["start"] <= p_sec <= w["end"]:
                local_wpm = w["wpm"]
                break
        item["wpm"] = round(float(local_wpm), 1)
        enriched_peaks.append(item)

    fast_windows = sum(1 for w in active_windows if w["wpm"] > max(160.0, avg_wpm * 1.15))
    pace_label = "fast & energetic" if avg_wpm >= 155 else ("steady conversational" if avg_wpm >= 115 else "calm & deliberate")
    pacing_summary = (
        f"Avg {avg_wpm:.0f} WPM ({pace_label}); "
        f"{len(topic_boundaries)} topic shifts detected; "
        f"{fast_windows} high-pace section(s)."
    )[:320]

    return {
        "avg_wpm": avg_wpm,
        "window_prosody": active_windows[:64],
        "topic_boundaries": topic_boundaries,
        "energy_peaks": enriched_peaks,
        "pacing_summary": pacing_summary,
    }
