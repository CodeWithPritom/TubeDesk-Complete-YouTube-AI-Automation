"""Global multi-language compatibility matrix for Whisper and LLMs.

Backed by official published language coverage:
- OpenAI Whisper / faster-whisper (tiny, base, small, medium, large-v3-turbo)
- Meta Llama 3.1 8B (8 official languages: en, es, fr, de, pt, it, hi, th)
- Alibaba Qwen 2.5 7B / 14B (29+ official languages)
- Google Gemma 3 12B (140+ official languages)
- Cloud / BYO providers (Groq, Gemini, OpenAI, TubeDesk Cloud)
"""

from __future__ import annotations

from typing import Dict, List, Optional

GLOBAL_LANGUAGES: List[str] = [
    "Auto-Detect",
    "English (en)",
    "Spanish (es)",
    "French (fr)",
    "German (de)",
    "Portuguese (pt)",
    "Hindi (hi)",
    "Bengali (bn)",
    "Bangla + English (Banglish)",
    "Arabic (ar)",
    "Japanese (ja)",
    "Korean (ko)",
    "Chinese (zh)",
    "Indonesian (id)",
    "Russian (ru)",
    "Turkish (tr)",
    "Urdu (ur)",
]

LANGUAGE_ISO_MAP: Dict[str, Optional[str]] = {
    "auto": None,
    "auto-detect": None,
    "en": "en",
    "english": "en",
    "es": "es",
    "spanish": "es",
    "fr": "fr",
    "french": "fr",
    "de": "de",
    "german": "de",
    "pt": "pt",
    "portuguese": "pt",
    "it": "it",
    "italian": "it",
    "hi": "hi",
    "hindi": "hi",
    "bn": "bn",
    "bangla": "bn",
    "bengali": "bn",
    "banglish": "bn",
    "ar": "ar",
    "arabic": "ar",
    "ja": "ja",
    "japanese": "ja",
    "ko": "ko",
    "korean": "ko",
    "zh": "zh",
    "chinese": "zh",
    "mandarin": "zh",
    "id": "id",
    "indonesian": "id",
    "ru": "ru",
    "russian": "ru",
    "tr": "tr",
    "turkish": "tr",
    "ur": "ur",
    "urdu": "ur",
    "th": "th",
    "thai": "th",
    "vi": "vi",
    "vietnamese": "vi",
}

LANGUAGE_DISPLAY_NAMES: Dict[str, str] = {
    "auto": "Auto-Detect",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "it": "Italian",
    "hi": "Hindi",
    "bn": "Bengali",
    "ar": "Arabic",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "id": "Indonesian",
    "ru": "Russian",
    "tr": "Turkish",
    "ur": "Urdu",
    "th": "Thai",
    "vi": "Vietnamese",
}

_LATIN_CORE_LANGS = {"en", "es", "fr", "de", "pt", "it"}
_NON_LATIN_HIGH_COMPLEXITY = {"hi", "bn", "ar", "ja", "ko", "zh", "ru", "ur", "th", "vi"}

_LLAMA_31_OFFICIAL = {"en", "es", "fr", "de", "pt", "it", "hi", "th"}
_QWEN_25_OFFICIAL = {
    "en", "zh", "es", "fr", "de", "pt", "it", "ru",
    "ja", "ko", "ar", "vi", "th", "id", "tr",
}
_QWEN_25_GOOD = {"hi", "bn", "ur"}


def normalize_language_code(label_or_code: Optional[str]) -> Optional[str]:
    """Convert a UI language label or ISO code into a Whisper ISO code (or None for auto-detect)."""
    raw = str(label_or_code or "").strip().lower()
    if not raw or raw in ("auto", "auto-detect", "other"):
        return None
    if raw in LANGUAGE_ISO_MAP:
        return LANGUAGE_ISO_MAP[raw]
    # Match parenthesized ISO code like "Bengali (bn)" or "Japanese (ja)"
    if "(" in raw and ")" in raw:
        inside = raw.split("(", 1)[1].split(")", 1)[0].strip()
        if inside in LANGUAGE_ISO_MAP:
            return LANGUAGE_ISO_MAP[inside]
        if len(inside) == 2 and inside.isalpha():
            return inside
    if "banglish" in raw or "bangla" in raw or "bengali" in raw:
        return "bn"
    for key, code in LANGUAGE_ISO_MAP.items():
        if key and len(key) >= 4 and key in raw:
            return code
    if len(raw) == 2 and raw.isalpha():
        return raw
    return None


def get_channel_dna_language(root=None) -> Optional[str]:
    """Read normalized ISO-639-1 language from the active Channel DNA workspace."""
    try:
        from core.channel_dna import load_channel_dna

        dna = (load_channel_dna(root=root) or {}).get("dna") or {}
        return normalize_language_code(str(dna.get("primary_language") or ""))
    except Exception:
        return None


def resolve_transcription_language(
    explicit_choice: Optional[str] = None,
    *,
    video_language_mode: str = "auto_dynamic",
    channel_dna_language: Optional[str] = None,
    root=None,
) -> Optional[str]:
    """Resolve Whisper ISO-639-1 code for a video.

    - Default (``auto_dynamic``): returns ``None`` for ``Auto-Detect`` so Whisper
      dynamically detects each video's actual spoken language (instead of forcing
      Channel DNA's primary language onto English/Spanish/Arabic videos).
    - When the creator selects an explicit override (e.g. ``"Hindi (hi)"`` or
      ``"Bengali (bn)"``), returns that ISO code so Whisper locks to it.
    - ``channel_dna_language`` is reserved for the Bengali/Hindi script
      disambiguation guard, not forced transcription.
    """
    _ = channel_dna_language
    _ = root
    raw = str(explicit_choice or "").strip().lower()
    if not raw or raw.startswith("auto-detect") or raw == "auto":
        return None
    if str(video_language_mode or "auto_dynamic").strip().lower() == "auto_dynamic":
        return normalize_language_code(explicit_choice)
    return normalize_language_code(explicit_choice)


_BANGLA_IN_DEVANAGARI_MARKERS = (
    "आमि",
    "तुमि",
    "आपना",
    "आपने",
    "आपनादेर",
    "कोरे",
    "कोरेछि",
    "होच्चे",
    "होये",
    "एखाने",
    "तोमादेर",
    "आजके",
    "किछु",
    "बोले",
    "थाके",
    "जोन्यो",
    "देखन",
    "देख्ते",
    "पारेन",
    "गुलो",
    "एटा",
    "ओटा",
    "सेटा",
    "केमन",
    "काजे",
    "भलो",
    "भालो",
)

_HINDI_GRAMMAR_MARKERS = (
    "है",
    "हैं",
    "नहीं",
    "क्योंकि",
    "इसलिए",
    "लेकिन",
    "तुम्हारा",
    "हमारा",
    "कैसे",
    "क्या",
    "दोस्तों",
    "करेंगे",
    "सकते",
)


def should_retry_bengali_disambiguation(
    detected_lang: Optional[str],
    transcript_text: str,
    channel_dna_lang: Optional[str],
) -> bool:
    """Return True ONLY when Auto-Detect mis-transcribed Bangla audio as Hindi Devanagari.

    Keeps genuine Hindi videos (even on a Bengali channel) as Hindi, and never
    touches English, Spanish, Arabic, Japanese, or other languages.
    """
    if normalize_language_code(detected_lang) != "hi":
        return False
    if normalize_language_code(channel_dna_lang) != "bn":
        return False
    text = str(transcript_text or "")
    if not text.strip():
        return False

    devanagari_chars = sum(1 for ch in text if "\u0900" <= ch <= "\u097F")
    if devanagari_chars == 0:
        return False

    # Phonetic Bangla-in-Devanagari words strongly indicate a mis-detection.
    has_bangla_marker = any(marker in text for marker in _BANGLA_IN_DEVANAGARI_MARKERS)
    if has_bangla_marker:
        return True

    # Otherwise check Devanagari ratio + absence of unmistakable Hindi grammar.
    alpha_chars = sum(1 for ch in text if ch.isalpha())
    dev_ratio = devanagari_chars / max(1, alpha_chars)
    has_hindi_grammar = any(marker in text for marker in _HINDI_GRAMMAR_MARKERS)
    return dev_ratio >= 0.25 and not has_hindi_grammar


SUPPORTED_LANGUAGES_GUIDE_DATA: Dict[str, object] = {
    "whisper_summary": "99+ languages supported via faster-whisper / Cloud Whisper.",
    "tier1": (
        "English, Spanish, French, German, Portuguese, Italian, Dutch, Polish, "
        "Russian, Turkish, Indonesian, Japanese, Korean, Chinese, Hindi, Arabic"
    ),
    "tier2": (
        "Bengali, Urdu, Tamil, Telugu, Marathi, Gujarati, Punjabi, Nepali, "
        "Sinhala, Thai, Vietnamese, Swahili, and 70+ regional languages"
    ),
    "seo_summary": (
        "50+ languages plus mixed creator styles (Banglish, Hinglish, Spanglish) "
        "across AI SEO, Packaging Audits, and Growth Studio."
    ),
    "fallback_steps": [
        "Upgrade local Whisper model to large-v3-turbo (or switch to TubeDesk Cloud Whisper).",
        "Set a manual Video Language override in Settings → Advanced for heavy accents or script confusion.",
        "For rare or unsupported languages, paste or import your own .srt / manual transcript (or a 2–3 line video summary) directly in the SEO tab — AI SEO, Thumbnails, Growth Studio, and Batch Upload still work 100%.",
    ],
}


def _display_name(code: Optional[str]) -> str:
    if not code:
        return "Auto-Detect"
    return LANGUAGE_DISPLAY_NAMES.get(code, code.upper())


def evaluate_whisper_compatibility(language: Optional[str], model_id: str) -> Dict[str, str]:
    """Return tier ('excellent'|'good'|'limited'), short label, and actionable tip."""
    code = normalize_language_code(language)
    mid = str(model_id or "").strip().lower()
    lang_name = _display_name(code)

    if code is None:
        if "large" in mid:
            return {
                "tier": "excellent",
                "label": "Excellent (99+ langs)",
                "message": "large-v3-turbo handles auto-detect across 99+ languages with top accuracy.",
            }
        if "medium" in mid:
            return {
                "tier": "good",
                "label": "Strong multilingual",
                "message": "medium works well for most languages; pick large-v3-turbo for highest accuracy.",
            }
        return {
            "tier": "limited",
            "label": "Best for English",
            "message": f"{mid or 'This model'} is best for English. For non-Latin scripts, choose medium or large-v3-turbo.",
        }

    if "large" in mid:
        return {
            "tier": "excellent",
            "label": "Excellent",
            "message": f"large-v3-turbo delivers top accuracy for {lang_name} (99+ language model).",
        }

    if "medium" in mid:
        if code in _LATIN_CORE_LANGS or code in ("tr", "id"):
            return {
                "tier": "excellent",
                "label": "Excellent",
                "message": f"medium is very accurate for {lang_name}.",
            }
        return {
            "tier": "good",
            "label": "Good",
            "message": f"medium works well for {lang_name}; large-v3-turbo improves accuracy further.",
        }

    if "small" in mid:
        if code in _LATIN_CORE_LANGS:
            return {
                "tier": "good",
                "label": "Good",
                "message": f"small is fast and solid for {lang_name} (typically 6–10% WER).",
            }
        return {
            "tier": "limited",
            "label": "Limited",
            "message": f"small can miss phrasing in {lang_name}. Consider medium or large-v3-turbo.",
        }

    # tiny / base
    if code == "en":
        return {
            "tier": "good",
            "label": "Fast (English)",
            "message": f"{mid or 'base'} is usable for clear English audio; small+ is more reliable.",
        }
    return {
        "tier": "limited",
        "label": "Not ideal",
        "message": f"{mid or 'This model'} struggles with {lang_name}. Switch to medium or large-v3-turbo.",
    }


def evaluate_llm_compatibility(language: Optional[str], model_or_provider: str) -> Dict[str, str]:
    """Return tier ('excellent'|'good'|'limited'), short label, and actionable tip for an LLM."""
    code = normalize_language_code(language)
    raw = str(model_or_provider or "").strip().lower()
    lang_name = _display_name(code)

    if any(tok in raw for tok in ("cloud", "gemini", "gemma3", "gemma-3", "gpt-4", "gpt-4o", "openai")):
        if "gemma" in raw:
            return {
                "tier": "excellent",
                "label": "140+ languages",
                "message": f"Gemma 3 officially supports 140+ languages — strong choice for {lang_name}.",
            }
        return {
            "tier": "excellent",
            "label": "Global multilingual",
            "message": f"{model_or_provider or 'Cloud AI'} offers strong global quality for {lang_name}.",
        }

    if "groq" in raw:
        return {
            "tier": "good",
            "label": "Broad multilingual",
            "message": f"Groq cloud models handle {lang_name} quickly; review non-Latin output phrasing.",
        }

    if "qwen2.5" in raw or "qwen" in raw:
        if code is None or code in _QWEN_25_OFFICIAL:
            return {
                "tier": "excellent",
                "label": "29+ languages",
                "message": f"Qwen 2.5 officially supports 29+ languages — great for {lang_name} JSON SEO.",
            }
        if code in _QWEN_25_GOOD:
            size_note = "14B is especially strong" if "14b" in raw else "consider qwen2.5:14b or gemma3:12b for richer fluency"
            return {
                "tier": "good",
                "label": "Good",
                "message": f"Qwen 2.5 handles {lang_name} well ({size_note}).",
            }
        return {
            "tier": "good",
            "label": "Multilingual",
            "message": f"Qwen 2.5 supports 29+ languages; test output quality for {lang_name}.",
        }

    if "llama3.1" in raw or "llama" in raw:
        if code is None:
            return {
                "tier": "good",
                "label": "8 core languages",
                "message": "Llama 3.1 8B excels in EN/ES/FR/DE/PT/IT/HI/TH. Use Qwen 2.5 or Gemma 3 for broader languages.",
            }
        if code in _LLAMA_31_OFFICIAL:
            return {
                "tier": "excellent",
                "label": "Officially supported",
                "message": f"Llama 3.1 officially supports {lang_name}.",
            }
        return {
            "tier": "limited",
            "label": "Limited",
            "message": f"Llama 3.1 officially covers 8 languages (EN/ES/FR/DE/PT/IT/HI/TH). For {lang_name}, try qwen2.5:7b/14b or gemma3:12b.",
        }

    return {
        "tier": "good",
        "label": "Check output",
        "message": f"Verify SEO phrasing quality when generating in {lang_name}.",
    }


def format_compatibility_hint(
    language: Optional[str],
    whisper_model: Optional[str] = None,
    llm_model: Optional[str] = None,
) -> str:
    """Build a concise creator-friendly compatibility summary line."""
    lang_label = _display_name(normalize_language_code(language))
    parts: List[str] = []
    if whisper_model:
        w = evaluate_whisper_compatibility(language, whisper_model)
        parts.append(f"Whisper ({whisper_model}): {w['label']} — {w['message']}")
    if llm_model:
        l = evaluate_llm_compatibility(language, llm_model)
        parts.append(f"AI ({llm_model}): {l['label']} — {l['message']}")
    if not parts:
        return f"Language set to {lang_label}."
    return "  |  ".join(parts)
