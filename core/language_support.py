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


def resolve_transcription_language(
    explicit_choice: Optional[str] = None,
    *,
    channel_dna_language: Optional[str] = None,
    root=None,
) -> Optional[str]:
    """Resolve Whisper ISO-639-1 code: explicit UI choice > Channel DNA primary_language > None."""
    explicit_code = normalize_language_code(explicit_choice)
    if explicit_code is not None:
        return explicit_code

    dna_lang = channel_dna_language
    if dna_lang is None:
        try:
            from core.channel_dna import load_channel_dna

            dna = (load_channel_dna(root=root) or {}).get("dna") or {}
            dna_lang = str(dna.get("primary_language") or "")
        except Exception:
            dna_lang = ""
    return normalize_language_code(dna_lang)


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
