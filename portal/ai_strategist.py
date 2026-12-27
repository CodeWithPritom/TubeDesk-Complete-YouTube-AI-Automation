"""Live per-request AI Strategist synced 100% with TubeDesk Desktop settings.

Never caches API keys or provider choices at startup. On every request, reloads
``core.user_settings``, ``core.ai_gate``, and active workspace Channel DNA so
switching engines in Desktop (Ollama, Groq/Gemini/OpenAI DPAPI key, or TubeDesk
Cloud) takes effect immediately without restarting the Portal.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from config import EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY
from core.ai_gate import (
    PROVIDERS,
    chat_json_byo,
    get_active_byo_credentials,
    get_ai_status,
)
from core.channel_dna import load_channel_dna
from core.channel_memory import get_channel_memory_store
from core.cloud_client import CloudAPIError, TubeDeskCloudClient
from core.context_guard import guard_local_call
from core.user_settings import load_user_settings


class AINotConfiguredError(RuntimeError):
    """Raised when the user invokes an AI feature with no active/running AI engine."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ai_not_configured",
        ai_status: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.code = code
        self.ai_status = ai_status or {}


def _memory_block() -> str:
    try:
        return get_channel_memory_store().as_prompt_block()
    except Exception:
        return ""


def _dna_context() -> Dict[str, Any]:
    try:
        return load_channel_dna().get("dna") or {}
    except Exception:
        return {}


def _channel_language_fallback() -> str:
    dna = _dna_context()
    lang = str(dna.get("primary_language") or "").strip()
    if lang and lang.lower() not in ("auto-detect", "auto"):
        return lang
    try:
        mem = get_channel_memory_store().load()
        mem_lang = str((mem.get("entity") or {}).get("primary_language") or "").strip()
        if mem_lang:
            return mem_lang
    except Exception:
        pass
    return "English (match the creator's channel language)"


def extract_json_safely(text: str) -> Optional[Any]:
    """Tries parsing raw text as JSON, or extracts json code block / bracketed substring."""
    if not text:
        return None
    if isinstance(text, (dict, list)):
        return text
    raw = str(text).strip()
    try:
        return json.loads(raw)
    except Exception:
        pass

    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", raw, flags=re.IGNORECASE)
    if match:
        try:
            return json.loads(match.group(1))
        except Exception:
            pass

    match_obj = re.search(r"(\{[\s\S]*\})", raw)
    if match_obj:
        try:
            return json.loads(match_obj.group(1))
        except Exception:
            pass

    match_arr = re.search(r"(\[[\s\S]*\])", raw)
    if match_arr:
        try:
            return json.loads(match_arr.group(1))
        except Exception:
            pass

    return None


def _as_list(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if val is None or val == "":
        return []
    return [val]


class AIStrategist:
    """Stateless per-request router matching Desktop's active AI configuration."""

    def __init__(self, api_keys: Optional[List[str]] = None, model: str = ""):
        # Kept only for backwards-compatible signature; live settings always win.
        self._explicit_api_keys = [k for k in (api_keys or []) if k]
        self._explicit_model = str(model or "").strip()

    def _call_active_llm_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        cloud_skill_slug: str,
        cloud_topic: str,
        cloud_language: Optional[str] = None,
        cloud_extra_context: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2800,
    ) -> Dict[str, Any]:
        settings = load_user_settings()
        raw_mode = str(settings.get("execution_mode") or "local_byok").strip().lower()
        cloud_mode = raw_mode in (EXECUTION_MODE_CLOUD, EXECUTION_MODE_CLOUD_LEGACY)
        lang = cloud_language or _channel_language_fallback()

        # 1. TubeDesk Cloud mode
        if cloud_mode:
            cloud_key = str(settings.get("tubedesk_api_key") or "").strip()
            if not cloud_key:
                raise AINotConfiguredError(
                    "TubeDesk Cloud is selected, but no Cloud Key is connected yet. "
                    "Sign in via TubeDesk Desktop → Settings → AI & Connections.",
                    code="ai_not_configured",
                    ai_status=get_ai_status(),
                )
            client = TubeDeskCloudClient(
                api_key=cloud_key,
                base_url=settings.get("tubedesk_cloud_url") or None,
            )
            memory = None
            try:
                memory = get_channel_memory_store().load()
            except Exception:
                memory = None
            # CloudAPIError (401/402/429) propagates to portal/server.py for structured mapping.
            resp = client.run_skill(
                slug=cloud_skill_slug,
                topic=cloud_topic or cloud_skill_slug,
                language=lang,
                channel_memory=memory,
                extra_context=cloud_extra_context or user_prompt[:4000],
                job_title=cloud_topic or cloud_skill_slug,
            )
            result = resp.get("result") if isinstance(resp, dict) else resp
            if isinstance(result, dict):
                return result
            parsed = extract_json_safely(str(result or ""))
            return parsed if isinstance(parsed, dict) else {"raw_analysis": str(result or "")}

        # 2. Local Ollama mode
        creds = get_active_byo_credentials()
        provider = str(creds.get("provider") or "groq").strip().lower()
        if provider == "ollama":
            from core.ollama_client import chat_json_ollama, is_running as ollama_is_running

            running, _ = ollama_is_running(timeout=0.6)
            if not running:
                raise AINotConfiguredError(
                    "Local Ollama is selected but not running. "
                    "Open TubeDesk Desktop → Models tab and click Start Ollama.",
                    code="ollama_stopped",
                    ai_status=get_ai_status(),
                )
            model_name = creds.get("model") or self._explicit_model or PROVIDERS["ollama"]["default_model"]
            guarded_sys, guarded_usr = guard_local_call(
                system_prompt,
                user_prompt,
                channel_profile=_memory_block(),
            )
            parsed = chat_json_ollama(
                model_name,
                guarded_sys,
                guarded_usr,
                temperature=temperature,
            )
            return parsed if isinstance(parsed, dict) else {"result": parsed}

        # 3. BYO API Key mode (Groq / Gemini / OpenAI via DPAPI vault)
        keys = [k for k in (creds.get("api_key"), creds.get("fallback_key")) if k]
        if not keys:
            raise AINotConfiguredError(
                "No AI engine configured yet. Open TubeDesk Desktop → Settings → AI & Connections "
                "to connect a free AI key, Local Ollama, or TubeDesk Cloud.",
                code="ai_not_configured",
                ai_status=get_ai_status(),
            )

        model_name = creds.get("model") or self._explicit_model or PROVIDERS.get(provider, {}).get("default_model", "")
        guarded_sys, guarded_usr = guard_local_call(
            system_prompt,
            user_prompt,
            channel_profile=_memory_block(),
        )
        last_err: Optional[Exception] = None
        for key in keys:
            try:
                parsed = chat_json_byo(
                    provider,
                    key,
                    guarded_sys,
                    guarded_usr,
                    model=model_name,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                return parsed if isinstance(parsed, dict) else {"result": parsed}
            except Exception as exc:
                last_err = exc
                continue
        raise RuntimeError(f"AI provider '{provider}' request failed: {last_err}")

    def auto_research_channel_ideas(
        self,
        channel_info: Dict[str, Any],
        recent_videos: List[Dict[str, Any]],
        top_performing: List[Dict[str, Any]],
        custom_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate niche positioning, competitor gaps, series blueprints, and standalone video ideas."""
        dna = _dna_context()
        memory = _memory_block()
        brand = (
            dna.get("channel_name")
            or channel_info.get("title")
            or "this channel"
        )
        niche_hint = dna.get("niche") or "the creator's core niche"
        lang_hint = _channel_language_fallback()

        system_prompt = (
            "You are an elite YouTube growth strategist and competitive intelligence analyst. "
            "Analyze the creator's Channel DNA, audience, and any real published videos provided. "
            "Stay strictly inside this creator's voice, language, niche, and topics. "
            "Never invent a different brand.\n"
            f"CHANNEL DNA & CONTEXT:\n{memory}\n\n"
            "Return strictly a JSON object with keys:\n"
            "- detected_niche: string describing the exact channel niche and target audience\n"
            "- core_content_pillars: list of 3-4 content categories\n"
            "- competitor_landscape: object with:\n"
            "    - top_competitor_types: string\n"
            "    - competitor_weaknesses: list of 3-4 points on where competitors fall short\n"
            "    - your_winning_advantage: string on how this creator can stand out and earn loyal viewers\n"
            "- recommended_video_series: list of 2-3 playlist blueprints, each with:\n"
            "    - series_title, target_goal, episodes (list of 3-5 titles), why_binge_worthy\n"
            "- viral_ideas: list of 6-8 standalone video concepts, each with:\n"
            "    - title (under 65 chars), category, hype_score (88-99), hook, why_it_will_perform, thumbnail_concept."
        )

        recent_titles_str = "\n".join(
            f"- {v.get('title')} ({v.get('view_count', 0)} views)"
            for v in (recent_videos or [])[:15]
        )
        top_titles_str = "\n".join(
            f"- {v.get('title')} ({v.get('view_count', 0)} views)"
            for v in (top_performing or [])[:5]
        )

        user_prompt = f"""
Channel Name: {brand}
Niche: {niche_hint}
Primary Language: {lang_hint}
Audience: {dna.get('target_audience') or 'Core viewers interested in this topic'}
Subscribers: {channel_info.get('subscriber_count') or 0}
Total Lifetime Views: {channel_info.get('view_count') or 0}
Total Videos: {channel_info.get('video_count') or 0}
Description: {(channel_info.get('description') or '')[:500]}

Top Performing Videos:
{top_titles_str or '- (offline workspace — rely on Channel DNA)'}

Recent Uploads:
{recent_titles_str or '- (offline workspace — rely on Channel DNA)'}

Optional Focus Override: {custom_override or 'None (automatic from Channel DNA & catalogue)'}

Return strictly valid JSON containing detected_niche, core_content_pillars, competitor_landscape, recommended_video_series, and viral_ideas.
"""

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="viral-seo-pack",
            cloud_topic=custom_override or f"Video ideas and series for {brand} ({niche_hint})",
            cloud_language=lang_hint,
            cloud_extra_context=user_prompt,
            temperature=0.7,
            max_tokens=3000,
        )

        # Normalize Cloud skill payload if it returned single SEO pack fields
        ideas = list(_as_list(parsed.get("viral_ideas")))
        series = list(_as_list(parsed.get("recommended_video_series")))
        existing_titles = {v.get("title", "") for v in ideas if isinstance(v, dict)}

        if not ideas and parsed.get("title"):
            ideas.append({
                "title": str(parsed.get("title"))[:65],
                "category": str(parsed.get("category_suggestion") or niche_hint),
                "hype_score": 92,
                "hook": str(parsed.get("summary") or f"Opening hook tailored for {brand} viewers."),
                "why_it_will_perform": "High-CTR framing matched to your Channel DNA.",
                "thumbnail_concept": str(parsed.get("thumbnail_prompt") or ""),
            })
            existing_titles.add(str(parsed.get("title"))[:65])

        for s in series:
            if not isinstance(s, dict):
                continue
            stitle = str(s.get("series_title") or "Series")
            for ep in _as_list(s.get("episodes")):
                if len(ideas) >= 8:
                    break
                ep_title = str(ep)[:65]
                if ep_title and ep_title not in existing_titles:
                    ideas.append({
                        "title": ep_title,
                        "category": stitle,
                        "hype_score": 90,
                        "hook": f"Practical opening hook for {ep_title} — built for {brand} viewers.",
                        "why_it_will_perform": "Aligned with audience demand and searchable topics.",
                        "thumbnail_concept": f"High-contrast focal visual for '{ep_title}' with bold minimal text.",
                    })
                    existing_titles.add(ep_title)

        pillars = list(_as_list(parsed.get("core_content_pillars") or dna.get("keyword_pillars")))
        landscape = parsed.get("competitor_landscape") if isinstance(parsed.get("competitor_landscape"), dict) else {
            "top_competitor_types": f"Creators covering {niche_hint}",
            "competitor_weaknesses": ["Generic hooks that bury the payoff", "Weak visual pacing and thumbnail clarity"],
            "your_winning_advantage": str(dna.get("positioning") or f"Consistent voice and practical value for {brand} viewers."),
        }

        return {
            "detected_niche": str(parsed.get("detected_niche") or niche_hint),
            "core_content_pillars": pillars,
            "competitor_landscape": landscape,
            "recommended_video_series": series,
            "viral_ideas": ideas,
            "raw_analysis": parsed.get("raw_analysis"),
        }

    def analyze_channel_strategy(
        self,
        channel_info: Dict[str, Any],
        analytics_summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Run a channel growth audit grounded in live analytics and/or Channel DNA."""
        dna = _dna_context()
        memory = _memory_block()
        brand = dna.get("channel_name") or channel_info.get("title") or "Your Channel"
        niche_hint = dna.get("niche") or "your core niche"
        lang_hint = _channel_language_fallback()

        system_prompt = (
            "You are an elite YouTube growth consultant. "
            "Ground every recommendation in the creator's Channel DNA, language, and metrics provided.\n"
            f"CHANNEL DNA & CONTEXT:\n{memory}\n\n"
            "Return strictly a JSON object with keys:\n"
            "- channel_health_score: integer 0-100\n"
            "- key_strengths: list of 3-4 strings\n"
            "- growth_bottlenecks: list of 3-4 strings\n"
            "- top_performing_patterns: string\n"
            "- optimal_upload_schedule: string\n"
            "- high_impact_30_day_plan: list of 4 weekly action items\n"
            "- executive_summary: 2-3 encouraging paragraphs written directly to the creator."
        )

        top_vids_text = "\n".join(
            f"- {v.get('title')} (Views: {v.get('view_count')}, Likes: {v.get('like_count')}, Engagement: {v.get('engagement_rate')}%)"
            for v in (analytics_summary.get("top_performing") or [])
        )
        top_tags_text = ", ".join(
            t.get("tag", "") for t in (analytics_summary.get("top_tags") or [])[:10]
        )

        user_prompt = f"""
Channel: {brand}
Niche: {niche_hint}
Language: {lang_hint}
Subscribers: {channel_info.get('subscriber_count') or 0}
Total Lifetime Views: {channel_info.get('view_count') or 0}
Total Videos: {channel_info.get('video_count') or 0}
Recent Average Views: {analytics_summary.get('avg_views') or 0}
Average Engagement Rate: {analytics_summary.get('avg_engagement') or 0}%

Top Performing Videos:
{top_vids_text or '- (offline workspace — audit based on Channel DNA)'}

Most Frequent Tags:
{top_tags_text or ', '.join(dna.get('keyword_pillars') or []) or 'None yet'}

Perform a focused YouTube Channel Growth Audit in JSON format.
"""

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="retention-hook-doctor",
            cloud_topic=f"Growth strategy audit for {brand} ({niche_hint})",
            cloud_language=lang_hint,
            cloud_extra_context=user_prompt,
            temperature=0.6,
            max_tokens=2600,
        )

        # Normalize Cloud skill fields if returned from retention-hook-doctor
        if "diagnosis" in parsed and "executive_summary" not in parsed:
            return {
                "channel_health_score": 78,
                "key_strengths": _as_list(parsed.get("pattern_interrupts")) or ["Clear Channel DNA positioning"],
                "growth_bottlenecks": [str(parsed.get("diagnosis") or "")],
                "top_performing_patterns": str(parsed.get("rewritten_hook") or ""),
                "optimal_upload_schedule": "Publish consistently on your audience's peak watch days.",
                "high_impact_30_day_plan": _as_list(parsed.get("on_screen_text")) or ["Refine cold-open hooks across next 4 uploads"],
                "executive_summary": str(parsed.get("diagnosis") or ""),
            }
        return parsed

    def generate_full_script(
        self,
        topic: str,
        language: Optional[str] = None,
        target_minutes: int = 8,
    ) -> Dict[str, Any]:
        """Generate a structured video script matching the creator's Channel DNA & language."""
        target_lang = language or _channel_language_fallback()
        memory = _memory_block()
        system_prompt = (
            "You are a senior YouTube content producer. "
            f"Write a crisp, high-retention, word-for-word YouTube script in {target_lang}. "
            "Match the creator's real Channel DNA tone and audience — practical, engaging, zero fluff.\n"
            f"CHANNEL DNA & CONTEXT:\n{memory}\n\n"
            "Return strictly a JSON object with keys:\n"
            "- video_title: High-CTR title\n"
            "- estimated_duration: string e.g. '8-10 mins'\n"
            "- target_language: language used\n"
            "- hook_section: {timestamp, content, visual_cue}\n"
            "- intro_section: {timestamp, content, visual_cue}\n"
            "- body_sections: array of 3-4 objects {section_title, timestamp, spoken_script, screen_action}\n"
            "- call_to_action: {timestamp, spoken_script, visual_cue}\n"
            "- outro_section: {timestamp, spoken_script, visual_cue}\n"
            "- pinned_comment: suggested comment to pin."
        )

        user_prompt = f"""
Topic: {topic}
Target Duration: ~{target_minutes} minutes
Language: {target_lang}

Write the complete production script with exact spoken dialogue and visual cues in JSON format.
"""

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="script-broll-architect",
            cloud_topic=topic,
            cloud_language=target_lang,
            cloud_extra_context=f"Target duration: {target_minutes} minutes. Language: {target_lang}.",
            temperature=0.7,
            max_tokens=2800,
        )

        # Normalize script-broll-architect Cloud skill output cleanly
        if "script" in parsed and "hook_section" not in parsed:
            return {
                "video_title": topic,
                "estimated_duration": f"{target_minutes} mins",
                "target_language": target_lang,
                "hook_section": {"timestamp": "00:00", "content": str(parsed.get("script") or "")[:400], "visual_cue": "High-energy opening frame"},
                "intro_section": {"timestamp": "00:30", "content": "Outline:\n- " + "\n- ".join(str(x) for x in _as_list(parsed.get("outline"))), "visual_cue": "Show key takeaways"},
                "body_sections": [
                    {
                        "section_title": str(b.get("beat") or f"Section {idx + 1}"),
                        "timestamp": "",
                        "spoken_script": str(b.get("purpose") or ""),
                        "screen_action": str(b.get("shot") or ""),
                    }
                    for idx, b in enumerate(_as_list(parsed.get("broll")))
                    if isinstance(b, dict)
                ],
                "call_to_action": {"timestamp": "End", "spoken_script": str(parsed.get("cta") or ""), "visual_cue": "End screen card"},
                "full_script": str(parsed.get("script") or ""),
            }
        return parsed

    def generate_prompts(self, topic_or_title: str) -> Dict[str, Any]:
        """Generate high-contrast 16:9 thumbnail prompts and B-roll cues."""
        dna = _dna_context()
        style_hint = str(dna.get("thumbnail_style") or "").strip()
        system_prompt = (
            "You are a creative art director specializing in high-CTR YouTube thumbnails and cinematic B-roll. "
            "Return strictly a JSON object with keys:\n"
            "- thumbnail_flux_prompt: Detailed 16:9 prompt for Flux / Gemini / modern image models\n"
            "- thumbnail_sdxl_prompt: Optimized positive & negative prompt for SDXL / local engines\n"
            "- thumbnail_text_overlay: Punchy 2-4 word overlay text for mobile CTR\n"
            "- b_roll_prompts: list of 4-5 visual B-roll shot prompts\n"
            "- color_palette: hex codes and color mood summary."
        )
        style_line = f"\nChannel thumbnail style preference: {style_hint}" if style_hint else ""
        user_prompt = (
            f"Video Topic/Title: {topic_or_title}{style_line}\n\n"
            "Create high-conversion thumbnail prompts and B-roll visual cues in JSON format."
        )

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="thumbnail-art-director",
            cloud_topic=topic_or_title,
            cloud_language=_channel_language_fallback(),
            cloud_extra_context=user_prompt,
            temperature=0.7,
            max_tokens=1800,
        )

        # Normalize thumbnail-art-director Cloud skill output
        if "thumbnail_prompt" in parsed and "thumbnail_flux_prompt" not in parsed:
            return {
                "thumbnail_flux_prompt": str(parsed.get("thumbnail_prompt") or ""),
                "thumbnail_sdxl_prompt": str(parsed.get("concept") or parsed.get("thumbnail_prompt") or ""),
                "thumbnail_text_overlay": str(parsed.get("overlay_text") or ""),
                "color_palette": str(parsed.get("color_contrast") or ""),
                "b_roll_prompts": [
                    f"Composition: {parsed.get('composition', '')}".strip(),
                    f"Emotion / Subject: {parsed.get('facial_emotion', '')}".strip(),
                ],
            }
        return parsed

    def get_trending_insights(self, niche: Optional[str] = None) -> Dict[str, Any]:
        """Generate trending topic opportunities tailored to the active Channel DNA niche."""
        dna = _dna_context()
        target_niche = str(niche or "").strip() or str(dna.get("niche") or "").strip()
        if not target_niche:
            pillars = dna.get("keyword_pillars") or []
            target_niche = str(pillars[0]) if pillars else "YouTube Content Creation"
        lang_hint = _channel_language_fallback()

        system_prompt = (
            "You are a YouTube algorithm and trend strategist. "
            "Analyze high-velocity trending themes, audience pain points, and content gaps for this creator's niche. "
            "Return strictly a JSON object with keys:\n"
            "- trending_niche: string\n"
            "- hot_topics: list of 5 objects with {topic, trend_velocity, search_intent, recommended_angle}\n"
            "- audience_pain_points: list of 4 strings\n"
            "- competitor_blind_spots: list of 3 strings\n"
            "- high_converting_keywords: list of 8-10 strings."
        )
        user_prompt = (
            f"Niche: {target_niche}\n"
            f"Language: {lang_hint}\n\n"
            "Identify high-demand YouTube trends and algorithmic opportunities in JSON format."
        )

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="viral-seo-pack",
            cloud_topic=f"Trending YouTube topics in {target_niche}",
            cloud_language=lang_hint,
            cloud_extra_context=user_prompt,
            temperature=0.7,
            max_tokens=2000,
        )

        # Normalize Cloud skill output if hot_topics missing
        if not parsed.get("hot_topics") and parsed.get("title"):
            tags = [t.strip() for t in str(parsed.get("tags") or "").split(",") if t.strip()]
            parsed = {
                "trending_niche": target_niche,
                "hot_topics": [
                    {
                        "topic": str(parsed.get("title")),
                        "trend_velocity": "Rising",
                        "search_intent": str(parsed.get("summary") or "High viewer interest"),
                        "recommended_angle": str(parsed.get("thumbnail_prompt") or "Lead with a clear promise"),
                    }
                ],
                "audience_pain_points": [],
                "competitor_blind_spots": [],
                "high_converting_keywords": tags,
            }
        return parsed
