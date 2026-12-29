import os
import json
import re
import time
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

try:
    from groq import Groq
except ImportError:
    Groq = None

from config import (
    DEFAULT_GROQ_MODEL,
    FALLBACK_GROQ_MODELS,
    GROQ_API_KEYS,
    SEO_SYSTEM_PROMPT,
    MAX_TRANSCRIPT_CHARS,
    get_custom_description_footer,
)

try:
    from .channel_memory import get_channel_memory_store
except ImportError:
    get_channel_memory_store = None


class SEOResult(BaseModel):
    title: str = Field(description="High CTR, SEO-optimized title")
    summary: str = Field(description="2-3 sentence engaging hook and synopsis")
    description: str = Field(description="Full structured YouTube description with timestamps and hashtags")
    tags: str = Field(description="Comma-separated high search volume tags")
    thumbnail_prompt: str = Field(description="Cinematic DALL-E 3 / Midjourney prompt with visual concept")
    category_suggestion: Optional[str] = Field(default="Education", description="Suggested YouTube category")


def clean_youtube_text(text: str) -> str:
    """
    Strips markdown formatting (**bold**, *italic*, # headers) since YouTube descriptions
    do not support markdown and show raw ugly asterisks.
    """
    if not text:
        return ""
    # Strip markdown bold **text** -> text
    cleaned = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    # Strip markdown bold __text__ -> text
    cleaned = re.sub(r'__(.*?)__', r'\1', cleaned)
    # Strip markdown headers # Header -> Header
    cleaned = re.sub(r'^\s*#{1,6}\s*', '', cleaned, flags=re.MULTILINE)
    # Replace markdown heading words like 'Summary' or 'Key Takeaways' with clean emoji headers if needed
    cleaned = re.sub(r'^Summary\s*$', '📌 SUMMARY', cleaned, flags=re.IGNORECASE | re.MULTILINE)
    cleaned = re.sub(r'^Key Takeaways\s*$', '📚 KEY TAKEAWAYS', cleaned, flags=re.IGNORECASE | re.MULTILINE)
    cleaned = re.sub(r'^Timestamps\s*$', '⏱️ TIMESTAMPS', cleaned, flags=re.IGNORECASE | re.MULTILINE)
    cleaned = re.sub(r'^Hashtags\s*$', '🏷️ HASHTAGS', cleaned, flags=re.IGNORECASE | re.MULTILINE)
    return cleaned.strip()


def smart_truncate_transcript(timestamped_text: str, max_chars: int = MAX_TRANSCRIPT_CHARS) -> str:
    """
    Smartly samples timestamps across intro, body, and conclusion if the transcript is long.
    Ensures Groq token limit is never exceeded.
    """
    if len(timestamped_text) <= max_chars:
        return timestamped_text

    lines = [line.strip() for line in timestamped_text.splitlines() if line.strip()]
    if len(lines) <= 40:
        return timestamped_text[:max_chars]

    # Sample: first 15 lines (intro), evenly sampled middle lines, last 10 lines (conclusion)
    intro = lines[:15]
    conclusion = lines[-10:]
    middle_pool = lines[15:-10]

    # Sample ~25 middle lines evenly
    step = max(1, len(middle_pool) // 25)
    middle_sampled = middle_pool[::step][:25]

    sampled_lines = intro + ["\n... [Transcript sampled for token optimization] ...\n"] + middle_sampled + conclusion
    result = "\n".join(sampled_lines)

    if len(result) > max_chars:
        return result[:max_chars]
    return result


class SEOGenerator:
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_GROQ_MODEL,
        api_keys: Optional[List[str]] = None,
        default_model: Optional[str] = None,
        provider: Optional[str] = None,
    ):
        self.provider = (provider or "groq").strip().lower()
        self.model = default_model or model
        self.api_keys = []
        if api_keys:
            self.api_keys.extend([k for k in api_keys if k])
        if api_key and api_key not in self.api_keys:
            self.api_keys.append(api_key)
        if self.provider == "groq":
            for k in GROQ_API_KEYS:
                if k not in self.api_keys:
                    self.api_keys.append(k)

    def _get_client(self, key: str) -> Optional[Groq]:
        if Groq is None:
            raise ImportError("groq package is not installed. Run: pip install groq")
        if not key:
            return None
        return Groq(api_key=key)

    def generate_seo(
        self,
        filename: str,
        timestamped_transcript: str,
        video_duration_seconds: float = 0,
        extra_instructions: Optional[str] = None,
        language: Optional[str] = None,
        audio_intelligence: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Calls Groq API to generate complete YouTube SEO metadata.
        Includes smart truncation and multi-key / multi-model redundancy.
        """
        if not self.api_keys and self.provider != "ollama":
            raise ValueError("AI API Key is missing. Please connect a free AI key, local Ollama, or TubeDesk Cloud.")

        mins = int(video_duration_seconds // 60)
        secs = int(video_duration_seconds % 60)
        duration_str = f"{mins}m {secs}s" if video_duration_seconds > 0 else "Unknown"

        channel_memory_block = ""
        channel_seo_extra = ""
        if get_channel_memory_store:
            try:
                store = get_channel_memory_store()
                channel_memory_block = store.as_prompt_block()
                channel_seo_extra = store.as_seo_extra()
            except Exception:
                pass

        video_lang_rule = ""
        try:
            from core.language_support import _display_name, normalize_language_code

            norm_v_lang = normalize_language_code(language)
            if norm_v_lang:
                lang_disp = _display_name(norm_v_lang)
                video_lang_rule = (
                    f"VIDEO SPOKEN LANGUAGE: {lang_disp} ({norm_v_lang}). Write title, summary, description, "
                    f"and tags naturally in {lang_disp} matching THIS video's spoken language (unless creator "
                    f"extra instructions explicitly request another language). Do NOT override this video's "
                    f"language with Channel DNA's primary language. Always keep thumbnail_prompt in English "
                    f"with NO text, NO letters, and NO equations."
                )
        except Exception:
            video_lang_rule = ""

        intel_block = ""
        if isinstance(audio_intelligence, dict) and audio_intelligence:
            try:
                bits = []
                if audio_intelligence.get("pacing_summary"):
                    bits.append(f"Pacing: {audio_intelligence['pacing_summary']}")
                if audio_intelligence.get("avg_wpm"):
                    bits.append(f"Avg speaking pace: {audio_intelligence['avg_wpm']} WPM")
                if audio_intelligence.get("audio_health_score") is not None:
                    bits.append(f"Audio health score: {audio_intelligence['audio_health_score']}/100")
                if audio_intelligence.get("topic_boundaries"):
                    tb_str = ", ".join(
                        f"{tb.get('timestamp')} ({tb.get('title') or 'Topic Shift'})"
                        for tb in audio_intelligence["topic_boundaries"][:12]
                        if isinstance(tb, dict)
                    )
                    if tb_str:
                        bits.append(f"Detected topic shifts (silence-snapped): {tb_str}")
                if audio_intelligence.get("energy_peaks"):
                    p_str = ", ".join(
                        f"{p.get('timestamp')} ({p.get('loudness_lufs', '')} LUFS, {p.get('wpm', '')} WPM)"
                        for p in audio_intelligence["energy_peaks"][:6]
                        if isinstance(p, dict)
                    )
                    if p_str:
                        bits.append(f"Vocal energy peaks: {p_str}")
                if bits:
                    intel_block = "\nAUDIO INTELLIGENCE SIGNALS:\n" + "\n".join(bits) + "\n"
            except Exception:
                intel_block = ""

        def _build_extra_context() -> str:
            creator_bits = []
            if video_lang_rule:
                creator_bits.append(video_lang_rule)
            if channel_seo_extra:
                creator_bits.append(channel_seo_extra)
            if extra_instructions:
                creator_bits.append(extra_instructions)
            if not creator_bits:
                creator_bits.append(
                    "Generate a clean high-CTR title, structured description "
                    "with chapters (WITHOUT markdown ** asterisks), relevant tags, and a thumbnail "
                    "prompt matching the video's subject and Channel DNA style with '--ar 16:9 --v 6.0'."
                )
            return f"""Please analyze this video and generate top-ranking YouTube metadata personalized to THIS channel:

VIDEO FILENAME (PRIMARY TOPIC ANCHOR): {filename}
VIDEO DURATION: {duration_str}
{intel_block}
ADDITIONAL CREATOR INSTRUCTIONS:
{' '.join(creator_bits)}

Match the channel entity, flavour, and index terms in <channel_profile> while respecting this video's detected spoken language for title, tags, and description.
DURATION HONESTY RULE: Exact video duration is {duration_str}. NEVER invent a shorter time promise (e.g. 'in 5 Minutes') when the actual video is longer.
If VIDEO DURATION is known, never generate chapter timestamps beyond it.
Also return "title_variants": an array of 3-5 genuinely distinct high-CTR title angles (Curiosity, Benefit/Result, Contrarian/Mistake, Direct Search).
GENERATE THE JSON RESPONSE STRICTLY FOLLOWING THE SPECIFIED PROFESSIONAL FORMULAS.
"""

        target_model = self.model or DEFAULT_GROQ_MODEL or "openai/gpt-oss-20b"

        # Start with model-aware priority context budgeting (no duplicate memory/transcript embedding).
        current_max_chars = MAX_TRANSCRIPT_CHARS
        safe_transcript = smart_truncate_transcript(timestamped_transcript, max_chars=current_max_chars)
        extra_context = _build_extra_context()

        from core.context_guard import build_guarded_user_prompt

        suffix, guarded_user = build_guarded_user_prompt(
            channel_profile=channel_memory_block,
            transcript=safe_transcript,
            extra_context=extra_context,
            model_name=target_model,
            provider=self.provider,
        )
        user_content = guarded_user
        system_prompt = SEO_SYSTEM_PROMPT + "\n\n" + suffix
        if channel_memory_block:
            system_prompt = (
                system_prompt
                + "\n\nPERSONALIZATION OVERRIDE: Prefer the channel memory entity, flavour, "
                "topics, and indexing terms over generic niche assumptions."
            )
        if video_lang_rule:
            system_prompt = system_prompt + "\n\n" + video_lang_rule

        last_exception = None
        raw_response = None

        if self.provider in ("gemini", "openai", "ollama"):
            if self.provider == "ollama":
                from core.ollama_client import chat_json_ollama

                parsed_data = chat_json_ollama(
                    self.model or "llama3.1:8b",
                    system_prompt,
                    user_content,
                    temperature=0.7,
                )
            else:
                from core.ai_gate import chat_json_byo

                parsed_data = chat_json_byo(
                    self.provider,
                    self.api_keys[0],
                    system_prompt,
                    user_content,
                    model=self.model or "",
                    temperature=0.7,
                    max_tokens=3500,
                )
            parsed_data.setdefault("title", "Untitled Video")
            parsed_data.setdefault("summary", "")
            parsed_data.setdefault("description", "")
            parsed_data.setdefault("tags", "")
            parsed_data.setdefault("thumbnail_prompt", "")
            parsed_data.setdefault("category_suggestion", "People & Blogs")
            if isinstance(parsed_data.get("tags"), list):
                parsed_data["tags"] = ", ".join(str(t) for t in parsed_data["tags"])
            parsed_data["title"] = clean_youtube_text(parsed_data.get("title", ""))
            parsed_data["summary"] = clean_youtube_text(parsed_data.get("summary", ""))
            generated_desc = clean_youtube_text(parsed_data.get("description", ""))
            footer = (get_custom_description_footer() or "").strip()
            if footer and footer not in generated_desc:
                parsed_data["description"] = f"{generated_desc}\n\n{footer}"
            else:
                parsed_data["description"] = generated_desc
            return parsed_data

        # Try all provided Groq API keys on openai/gpt-oss-20b (Key #1 Primary -> Key #2 Fallback)
        for attempt in range(2):
            for key_idx, current_key in enumerate(self.api_keys):
                try:
                    client = self._get_client(current_key)
                    if not client:
                        continue
                    chat_completion = client.chat.completions.create(
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_content},
                        ],
                        model=target_model,
                        temperature=0.7,
                        max_tokens=3500,
                        response_format={"type": "json_object"},
                    )
                    raw_response = chat_completion.choices[0].message.content
                    if raw_response:
                        break
                except Exception as e:
                    err_str = str(e)
                    print(f"[Notice] Groq Key #{key_idx+1} on model '{target_model}' error ({err_str}). Failing over to next key...")
                    last_exception = e

                    # If request is too large (413) or rate-limited (429), adaptively shrink transcript
                    if "413" in err_str or "request_too_large" in err_str or "too large" in err_str.lower():
                        current_max_chars = max(1200, current_max_chars // 2)
                        safe_transcript = smart_truncate_transcript(timestamped_transcript, max_chars=current_max_chars)
                        suffix, guarded_user = build_guarded_user_prompt(
                            channel_profile=channel_memory_block,
                            transcript=safe_transcript,
                            extra_context=extra_context,
                            model_name=target_model,
                            provider=self.provider,
                        )
                        user_content = guarded_user
                        system_prompt = SEO_SYSTEM_PROMPT + "\n\n" + suffix

                    if "429" in err_str or "rate" in err_str.lower() or "limit" in err_str.lower():
                        time.sleep(1.5)
                    else:
                        time.sleep(0.3)

            if raw_response:
                break

        if not raw_response:
            raise last_exception or RuntimeError(f"All Groq API keys failed for model '{target_model}'.")

        parsed_data = self._parse_json_response(raw_response)

        # Sanitize markdown formatting from description and title
        parsed_data["title"] = clean_youtube_text(parsed_data.get("title", ""))
        parsed_data["summary"] = clean_youtube_text(parsed_data.get("summary", ""))
        generated_desc = clean_youtube_text(parsed_data.get("description", ""))

        # Append the active workspace description footer
        footer = (get_custom_description_footer() or "").strip()
        if footer and footer not in generated_desc:
            parsed_data["description"] = f"{generated_desc}\n\n{footer}"
        else:
            parsed_data["description"] = generated_desc

        return parsed_data

    def _parse_json_response(self, raw_response: str) -> Dict[str, Any]:
        """Safely parse JSON response from LLM, stripping markdown fences if present."""
        clean_text = raw_response.strip()

        # Remove markdown ```json ... ``` wrapper if present
        if clean_text.startswith("```"):
            clean_text = re.sub(r"^```(?:json)?\s*", "", clean_text, flags=re.IGNORECASE)
            clean_text = re.sub(r"\s*```$", "", clean_text)
            clean_text = clean_text.strip()

        try:
            data = json.loads(clean_text)
        except json.JSONDecodeError:
            # Fallback regex extraction if json is slightly malformed
            match = re.search(r"\{[\s\S]*\}", clean_text)
            if match:
                data = json.loads(match.group(0))
            else:
                raise ValueError(f"Failed to parse JSON from Groq output:\n{raw_response}")

        # Ensure all required keys exist
        result = {
            "title": data.get("title", "Untitled Video"),
            "summary": data.get("summary", ""),
            "description": data.get("description", ""),
            "tags": data.get("tags", ""),
            "thumbnail_prompt": data.get("thumbnail_prompt", ""),
            "category_suggestion": data.get("category_suggestion", "People & Blogs"),
        }

        # Normalize tags to comma separated string if returned as a list
        if isinstance(result["tags"], list):
            result["tags"] = ", ".join(result["tags"])

        return result
