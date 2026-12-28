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
from portal.growth_engine import script_to_markdown

NO_TEXT_IMAGE_RULE = (
    "CRITICAL IMAGE RULE: Write visual image prompts strictly WITHOUT any text, "
    "letters, numbers, equations, captions, logos, or watermarks inside the generated image. "
    "Keep overlay text strictly in the separate thumbnail_text_overlay field."
)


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


def _split_tags(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(t).strip().lstrip("#") for t in raw if str(t).strip()]
    text = str(raw or "").strip()
    if not text:
        return []
    return [t.strip().lstrip("#") for t in re.split(r"[,;\n]+", text) if t.strip()]


class AIStrategist:
    """Stateless per-request router matching Desktop's active AI configuration."""

    def __init__(self, api_keys: Optional[List[str]] = None, model: str = ""):
        # Kept only for backwards-compatible signature; live settings always win.
        self._explicit_api_keys = [k for k in (api_keys or []) if k]
        self._explicit_model = str(model or "").strip()
        self._last_cloud_receipt: Dict[str, Any] = {}

    @property
    def last_cloud_receipt(self) -> Dict[str, Any]:
        return dict(self._last_cloud_receipt)

    def _call_active_llm_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        cloud_skill_slug: str,
        cloud_topic: str,
        cloud_language: Optional[str] = None,
        cloud_extra_context: str = "",
        cloud_transcript: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2800,
    ) -> Dict[str, Any]:
        self._last_cloud_receipt = {}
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
                skill_slug=cloud_skill_slug,
                transcript=cloud_transcript or None,
                topic=cloud_topic or cloud_skill_slug,
                language=lang,
                channel_memory=memory,
                extra_context=cloud_extra_context or user_prompt[:2000],
                job_title=cloud_topic or cloud_skill_slug,
            )
            if isinstance(resp, dict):
                self._last_cloud_receipt = {
                    "credits_charged": resp.get("credits_charged"),
                    "credits_remaining": resp.get("credits_remaining"),
                }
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
        ideas = [i for i in _as_list(parsed.get("viral_ideas")) if isinstance(i, dict)]
        series = [s for s in _as_list(parsed.get("recommended_video_series")) if isinstance(s, dict)]
        existing_titles = {str(v.get("title", "")).strip() for v in ideas}

        if not ideas and parsed.get("title"):
            main_title = str(parsed.get("title"))[:65].strip()
            summary = str(parsed.get("summary") or f"Opening hook tailored for {brand} viewers.")
            thumb_c = str(parsed.get("thumbnail_prompt") or "")
            cat = str(parsed.get("category_suggestion") or niche_hint)
            ideas.append({
                "title": main_title,
                "category": cat,
                "hype_score": 95,
                "hook": summary,
                "why_it_will_perform": "High-CTR flagship packaging anchored to your Channel DNA.",
                "thumbnail_concept": thumb_c,
            })
            existing_titles.add(main_title)

            # Expand Cloud single-SEO-pack response into a rich multi-idea board using tags & pillars
            cloud_tags = _split_tags(parsed.get("tags"))
            dna_pillars = [str(p).strip() for p in (dna.get("keyword_pillars") or []) if str(p).strip()]
            seeds = []
            for t in (cloud_tags + dna_pillars):
                tl = t.lower()
                if tl and all(tl != s.lower() for s in seeds):
                    seeds.append(t)

            angle_templates = [
                ("{seed}: Complete Beginner Guide", "Deep-Dive Tutorial", 92, "Walk viewers from zero to a concrete result fast."),
                ("5 Mistakes Killing Your {seed} Results", "Contrarian / Fix", 91, "Pattern-interrupt hook calling out the #1 costly mistake."),
                ("How to Master {seed} Step by Step", "Actionable Blueprint", 90, "Show the finished outcome in the first 8 seconds."),
                ("{seed} Explained Simply (Real Examples)", "Case Study", 89, "Contrast the hard way vs the smart shortcut."),
                ("Why Most Advice About {seed} Fails", "Opinion / Breakdown", 88, "Challenge conventional wisdom with proof from your channel."),
            ]
            for idx, (tpl, angle_cat, score, why) in enumerate(angle_templates):
                if len(ideas) >= 6:
                    break
                seed = seeds[idx % len(seeds)] if seeds else (custom_override or niche_hint)
                t_cand = tpl.format(seed=seed)[:65]
                if t_cand not in existing_titles:
                    ideas.append({
                        "title": t_cand,
                        "category": angle_cat,
                        "hype_score": score,
                        "hook": f"Open immediately with the payoff for '{seed}' so {brand} viewers stay past 30s.",
                        "why_it_will_perform": why,
                        "thumbnail_concept": f"Bold clean visual representing {seed} with clear contrast and negative space (no text in image).",
                    })
                    existing_titles.add(t_cand)

            if not series and len(ideas) >= 3:
                series.append({
                    "series_title": f"{custom_override or niche_hint} Starter Series",
                    "target_goal": f"Turn first-time viewers into binge-watching {brand} subscribers.",
                    "episodes": [item["title"] for item in ideas[:4]],
                    "why_binge_worthy": "Each episode solves the natural next question from the previous upload.",
                })

        for s in series:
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
                        "thumbnail_concept": f"High-contrast focal visual for '{ep_title}' with clean negative space.",
                    })
                    existing_titles.add(ep_title)

        pillars = list(_as_list(parsed.get("core_content_pillars") or dna.get("keyword_pillars") or _split_tags(parsed.get("tags"))[:4]))
        landscape = parsed.get("competitor_landscape") if isinstance(parsed.get("competitor_landscape"), dict) else {
            "top_competitor_types": f"Creators covering {niche_hint}",
            "competitor_weaknesses": [
                "Slow intros that bury the payoff past 30 seconds",
                "Generic titles without a clear curiosity gap or concrete outcome",
                "Weak thumbnail contrast and cluttered visuals",
            ],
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
        """Run a 30-day channel growth audit grounded in live analytics and Channel DNA."""
        dna = _dna_context()
        memory = _memory_block()
        brand = dna.get("channel_name") or channel_info.get("title") or "Your Channel"
        niche_hint = dna.get("niche") or "your core niche"
        lang_hint = _channel_language_fallback()

        health = analytics_summary.get("channel_health") or {}
        opt_len = analytics_summary.get("optimal_length") or {}
        best_bucket = opt_len.get("best_bucket") or {}
        best_days = analytics_summary.get("best_days") or []
        best_day_label = best_days[0]["day"] if best_days else ""
        outliers = analytics_summary.get("outliers") or []

        system_prompt = (
            "You are an elite YouTube growth consultant. "
            "Ground every recommendation in the creator's Channel DNA, language, and real metrics provided.\n"
            f"CHANNEL DNA & CONTEXT:\n{memory}\n\n"
            "Return strictly a JSON object with keys:\n"
            "- channel_health_score: integer 0-100\n"
            "- key_strengths: list of 3-4 strings\n"
            "- growth_bottlenecks: list of 3-4 strings\n"
            "- top_performing_patterns: string\n"
            "- optimal_upload_schedule: string\n"
            "- content_pillars: list of 3-4 concrete content pillar strings\n"
            "- high_impact_30_day_plan: list of 4 weekly action items ('Week 1: ...' through 'Week 4: ...')\n"
            "- executive_summary: 2-3 encouraging paragraphs written directly to the creator."
        )

        top_vids_text = "\n".join(
            f"- {v.get('title')} (Views: {v.get('view_count')}, Outlier: {v.get('outlier_multiplier', 0)}x, Eng: {v.get('engagement_rate')}%, Audit: {(v.get('audit') or {}).get('score', '—')}/100)"
            for v in (analytics_summary.get("top_performing") or [])
        )
        outlier_text = "\n".join(
            f"- {v.get('title')} ({v.get('outlier_multiplier', 0)}x channel median)"
            for v in outliers[:4]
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
Channel Health Score: {health.get('score', '—')}/100 ({health.get('grade', '—')})
Median Views: {analytics_summary.get('median_views') or 0}
Recent Average Views: {analytics_summary.get('avg_views') or 0}
Average Engagement Rate: {analytics_summary.get('avg_engagement') or 0}%
Average Packaging/SEO Audit Score: {analytics_summary.get('avg_audit_score') or 0}/100
Best Performing Video Length: {best_bucket.get('label') or 'Unknown'}
Best Publish Day: {best_day_label or 'Unknown'}

Outlier Videos (>=2x median):
{outlier_text or '- No outliers detected yet'}

Top Performing Videos:
{top_vids_text or '- (offline workspace — audit based on Channel DNA)'}

Most Frequent Tags:
{top_tags_text or ', '.join(dna.get('keyword_pillars') or []) or 'None yet'}

Produce a concrete 30-day upload cadence & content-pillar blueprint in JSON format.
"""

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="retention-hook-doctor",
            cloud_topic=f"30-day growth strategy audit for {brand} ({niche_hint})",
            cloud_language=lang_hint,
            cloud_extra_context=user_prompt,
            temperature=0.6,
            max_tokens=2600,
        )

        default_schedule = (
            f"Target 1–2 uploads/week on {best_day_label}"
            + (f" at ~{best_bucket.get('label')}" if best_bucket.get("label") else "")
            if best_day_label
            else "Publish 1–2 consistent long-form uploads per week plus 2 Shorts derived from top hooks."
        )
        default_pillars = [str(p) for p in (dna.get("keyword_pillars") or []) if str(p).strip()] or [
            f"Core {niche_hint} Tutorials",
            "Problem / Mistake Breakdowns",
            "Outlier Sequels & Case Studies",
        ]
        real_health = health.get("score") if isinstance(health.get("score"), int) and health.get("score") > 0 else 75

        # Normalize Cloud skill fields if returned from retention-hook-doctor
        if "diagnosis" in parsed and "executive_summary" not in parsed:
            interrupts = [str(x) for x in _as_list(parsed.get("pattern_interrupts")) if str(x).strip()]
            return {
                "channel_health_score": real_health,
                "key_strengths": [
                    f"Real Channel Health Score: {real_health}/100 ({health.get('grade', 'B')})" if health.get("grade") else "Clear Channel DNA positioning",
                    *(interrupts[:2] if interrupts else ["Strong opportunity to sharpen first-10s hooks"]),
                ],
                "growth_bottlenecks": [
                    str(parsed.get("diagnosis") or "Opening retention and packaging consistency can be tightened."),
                    *(
                        [f"Average video packaging score is {analytics_summary.get('avg_audit_score')}/100 — aim for 80+."]
                        if analytics_summary.get("avg_audit_score")
                        else []
                    ),
                ],
                "top_performing_patterns": (
                    f"Replicate the format behind your {outliers[0].get('outlier_multiplier')}x outlier '{outliers[0].get('title')}'. "
                    if outliers else ""
                ) + str(parsed.get("rewritten_hook") or ""),
                "optimal_upload_schedule": default_schedule,
                "content_pillars": default_pillars,
                "high_impact_30_day_plan": [
                    "Week 1: Audit and upgrade titles, descriptions & chapters on your 3 lowest-scoring uploads.",
                    f"Week 2: Publish 1 pillar video targeting your best length ({best_bucket.get('label') or '5–12m'}) with a tighter 10s hook.",
                    "Week 3: Spy 2 niche competitors for ≥2x outliers and publish 1 original adaptation.",
                    "Week 4: Review 48h CTR & engagement, then double down on your strongest pillar with a 2-part series.",
                ],
                "executive_summary": str(parsed.get("diagnosis") or ""),
            }

        # Ensure deterministic fallbacks fill any blank keys cleanly
        parsed.setdefault("channel_health_score", real_health)
        parsed.setdefault("optimal_upload_schedule", default_schedule)
        parsed.setdefault("content_pillars", default_pillars)
        return parsed

    def generate_full_script(
        self,
        topic: str,
        language: Optional[str] = None,
        target_minutes: int = 8,
    ) -> Dict[str, Any]:
        """Generate a structured retention-engineered script with copy/export Markdown."""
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
            "- hook_section: {timestamp: '00:00–00:10', content, visual_cue}\n"
            "- pattern_interrupts: list of 3-4 timed retention beats (strings)\n"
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

Write the complete production script with exact spoken dialogue, 0–10s hook, pattern interrupts, and visual cues in JSON format.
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
            full_script = str(parsed.get("script") or "").strip()
            outline = [str(x) for x in _as_list(parsed.get("outline")) if str(x).strip()]
            broll = [b for b in _as_list(parsed.get("broll")) if isinstance(b, dict)]
            parsed = {
                "video_title": topic,
                "estimated_duration": f"{target_minutes} mins",
                "target_language": target_lang,
                "hook_section": {
                    "timestamp": "00:00–00:10",
                    "content": full_script[:320] if full_script else f"Open directly on the promise of: {topic}",
                    "visual_cue": str(broll[0].get("shot")) if broll and broll[0].get("shot") else "High-energy opening frame",
                },
                "pattern_interrupts": [
                    f"{b.get('beat')}: {b.get('shot')}" for b in broll[:4] if b.get("beat")
                ],
                "intro_section": {
                    "timestamp": "00:10–00:40",
                    "content": "Outline:\n- " + "\n- ".join(outline) if outline else full_script[:400],
                    "visual_cue": "Show key takeaways on screen",
                },
                "body_sections": [
                    {
                        "section_title": str(b.get("beat") or f"Section {idx + 1}"),
                        "timestamp": "",
                        "spoken_script": str(b.get("purpose") or ""),
                        "screen_action": str(b.get("shot") or ""),
                    }
                    for idx, b in enumerate(broll)
                ],
                "call_to_action": {
                    "timestamp": "Ending",
                    "spoken_script": str(parsed.get("cta") or ""),
                    "visual_cue": "End screen card pointing to next related video",
                },
                "outro_section": {
                    "timestamp": "Final 15s",
                    "spoken_script": "Bridge viewers directly into your next relevant upload without saying goodbye early.",
                    "visual_cue": "Show next-video thumbnail card",
                },
                "pinned_comment": f"What's your biggest question about {topic}? Reply below and I'll cover it next!",
                "full_script": full_script,
            }
        else:
            parsed.setdefault("video_title", topic)
            parsed.setdefault("estimated_duration", f"{target_minutes} mins")
            parsed.setdefault("target_language", target_lang)

        parsed["markdown"] = script_to_markdown(parsed)
        return parsed

    def generate_prompts(self, topic_or_title: str) -> Dict[str, Any]:
        """Generate clean no-text 16:9 thumbnail prompts and B-roll cues."""
        dna = _dna_context()
        style_hint = str(dna.get("thumbnail_style") or "").strip()
        system_prompt = (
            "You are a creative art director specializing in high-CTR YouTube thumbnails and cinematic B-roll. "
            f"{NO_TEXT_IMAGE_RULE}\n"
            "Return strictly a JSON object with keys:\n"
            "- thumbnail_flux_prompt: Detailed 16:9 visual prompt with bold lighting, contrast, clean focal subject, and negative space (NO text/letters/numbers/watermarks)\n"
            "- thumbnail_sdxl_prompt: Optimized positive & negative prompt for SDXL / local engines (NO text/letters/watermarks)\n"
            "- thumbnail_text_overlay: Punchy 2-4 word overlay text to add manually in Canva/Photoshop\n"
            "- b_roll_prompts: list of 4-5 visual B-roll shot prompts\n"
            "- color_palette: hex codes and color mood summary."
        )
        style_line = f"\nChannel thumbnail style preference: {style_hint}" if style_hint else ""
        user_prompt = (
            f"Video Topic/Title: {topic_or_title}{style_line}\n\n"
            "Create high-conversion thumbnail prompts (strictly NO text in the generated image) and B-roll cues in JSON format."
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

    def score_and_rewrite_title(
        self,
        draft_title: str,
        topic_notes: str = "",
    ) -> Dict[str, Any]:
        """Score a draft title and return 5 distinct psychological packaging variants + 10s hook."""
        clean_title = str(draft_title or "").strip()
        dna = _dna_context()
        memory = _memory_block()
        lang_hint = _channel_language_fallback()

        system_prompt = (
            "You are a YouTube packaging & CTR specialist (1of10 / vidIQ style). "
            f"Write strictly in {lang_hint} matching the creator's Channel DNA.\n"
            f"CHANNEL DNA:\n{memory}\n\n"
            "Return strictly a JSON object with keys:\n"
            "- original_title: string\n"
            "- draft_score: integer 0-100 rating the draft's CTR clarity & curiosity\n"
            "- draft_diagnosis: 1-2 sentences explaining what helps or hurts the draft\n"
            "- variants: array of EXACTLY 5 objects, one for each angle:\n"
            "    1. 'Curiosity Gap', 2. 'Specific Outcome', 3. 'Contrarian', 4. 'List / Framework', 5. 'Story Hook'\n"
            "    Each object has: {angle, title (<=65 chars), predicted_ctr_strength, weakness_watchout, estimated_ctr_tier ('High'|'Very High'|'Solid')}\n"
            "- opening_hook_10s: word-for-word 10-second spoken opening hook matching the best variant\n"
            "- visual_hook_tip: 1 sentence describing the matching thumbnail focal moment (no text inside AI image)."
        )
        user_prompt = (
            f"Draft Title: {clean_title}\n"
            f"Extra Context / Video Notes: {topic_notes or 'None'}\n"
            f"Channel Niche: {dna.get('niche') or 'General'}\n"
            f"Language: {lang_hint}\n\n"
            "Score the draft title and return 5 psychological packaging variants + 10s opening hook in JSON."
        )

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="retention-hook-doctor",
            cloud_topic=f"Title packaging lab: {clean_title}",
            cloud_language=lang_hint,
            cloud_extra_context=user_prompt,
            temperature=0.75,
            max_tokens=2200,
        )

        # Normalize Cloud retention-hook-doctor fallback into all 5 labeled angles
        raw_variants = [v for v in _as_list(parsed.get("variants")) if isinstance(v, dict)]
        if len(raw_variants) < 3:
            overlays = [str(x).strip() for x in _as_list(parsed.get("on_screen_text")) if str(x).strip()]
            base = clean_title[:48].rstrip(" .:-")
            diag = str(parsed.get("diagnosis") or "Sharpen curiosity and front-load the concrete viewer payoff.")
            hook_10s = str(parsed.get("rewritten_hook") or f"Most people miss this about {base} — here's the exact shortcut.")
            raw_variants = [
                {
                    "angle": "Curiosity Gap",
                    "title": f"What Nobody Tells You About {base}"[:65],
                    "predicted_ctr_strength": "Opens a strong information gap without spoiling the answer.",
                    "weakness_watchout": "Deliver the promised secret inside the first 45 seconds.",
                    "estimated_ctr_tier": "Very High",
                },
                {
                    "angle": "Specific Outcome",
                    "title": f"How to Master {base} (Fast Results)"[:65],
                    "predicted_ctr_strength": "Clear promise appeals to high-intent search & browse viewers.",
                    "weakness_watchout": "Pair with a visual before/after thumbnail cue.",
                    "estimated_ctr_tier": "High",
                },
                {
                    "angle": "Contrarian",
                    "title": f"Stop Doing {base} the Old Way"[:65],
                    "predicted_ctr_strength": "Creates tension that stops passive scrolling immediately.",
                    "weakness_watchout": "Back up your claim quickly with real proof.",
                    "estimated_ctr_tier": "Very High",
                },
                {
                    "angle": "List / Framework",
                    "title": f"5 Simple Rules for {base}"[:65],
                    "predicted_ctr_strength": "Scannable numbered format sets clear viewer expectations.",
                    "weakness_watchout": "Ensure point #1 starts strong to protect retention.",
                    "estimated_ctr_tier": "High",
                },
                {
                    "angle": "Story Hook",
                    "title": f"I Tried {base} — Here's What Happened"[:65],
                    "predicted_ctr_strength": "First-person experience feels authentic and relatable.",
                    "weakness_watchout": "Keep the outcome teaser honest and high-stakes.",
                    "estimated_ctr_tier": "Solid",
                },
            ]
            if overlays:
                raw_variants[0]["weakness_watchout"] = f"Pair with short overlay text: '{overlays[0]}'."
            draft_score = 62 if 30 <= len(clean_title) <= 68 else 48
            return {
                "original_title": clean_title,
                "draft_score": draft_score,
                "draft_diagnosis": diag,
                "variants": raw_variants,
                "opening_hook_10s": hook_10s,
                "visual_hook_tip": "Use one expressive focal subject with clear high-contrast background and empty negative space.",
            }

        return {
            "original_title": str(parsed.get("original_title") or clean_title),
            "draft_score": max(0, min(100, int(parsed.get("draft_score") or 65))),
            "draft_diagnosis": str(parsed.get("draft_diagnosis") or ""),
            "variants": raw_variants[:5],
            "opening_hook_10s": str(parsed.get("opening_hook_10s") or ""),
            "visual_hook_tip": str(parsed.get("visual_hook_tip") or ""),
        }

    def fix_video_seo(
        self,
        video: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Generate 1-click upgraded Title, Description, Tags & Thumbnail Hook for an audited video."""
        dna = _dna_context()
        lang_hint = _channel_language_fallback()
        current_title = str(video.get("title") or "").strip()
        current_desc = str(video.get("description") or "").strip()[:1200]
        current_tags = video.get("tags") or []
        fixes = (audit or {}).get("top_fixes") or []

        system_prompt = (
            "You are a senior YouTube SEO & packaging optimizer. "
            f"Write ALL viewer-facing metadata strictly in {lang_hint} matching the creator's Channel DNA. "
            f"{NO_TEXT_IMAGE_RULE}\n"
            "Return strictly a JSON object with keys:\n"
            "- title: upgraded high-CTR title (35-65 chars)\n"
            "- summary: 1-2 sentences\n"
            "- description: rich 300+ char description with keyword hook, timestamp chapter template starting at 00:00, and CTA\n"
            "- tags: array of 10-15 targeted tags\n"
            "- thumbnail_concept: clean 16:9 visual concept (NO text/letters/watermarks)\n"
            "- improvements: list of 3-4 short bullet strings describing what you fixed."
        )
        user_prompt = (
            f"Current Title: {current_title}\n"
            f"Current Description: {current_desc or '(empty)'}\n"
            f"Current Tags: {', '.join(str(t) for t in current_tags) or '(none)'}\n"
            f"Audit Score: {(audit or {}).get('score', '—')}/100\n"
            f"Issues to Fix:\n- " + "\n- ".join(str(f) for f in (fixes or ["Sharpen title CTR, description depth, chapters, and tags"])) + "\n"
            f"Channel Niche: {dna.get('niche') or 'General'}\n"
            f"Language: {lang_hint}\n"
        )

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="viral-seo-pack",
            cloud_topic=f"Optimize video SEO: {current_title}",
            cloud_language=lang_hint,
            cloud_extra_context=user_prompt,
            cloud_transcript=f"Existing video title: {current_title}\nExisting description: {current_desc}",
            temperature=0.6,
            max_tokens=2400,
        )

        tags_list = _split_tags(parsed.get("tags"))
        return {
            "title": str(parsed.get("title") or current_title)[:80],
            "summary": str(parsed.get("summary") or ""),
            "description": str(parsed.get("description") or current_desc),
            "tags": tags_list[:15],
            "thumbnail_concept": str(parsed.get("thumbnail_concept") or parsed.get("thumbnail_prompt") or ""),
            "improvements": [
                str(x) for x in _as_list(parsed.get("improvements")) if str(x).strip()
            ] or list(fixes[:3]),
        }

    def adapt_competitor_outlier(
        self,
        outlier: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Adapt a winning competitor outlier's *format* into an original concept for this creator."""
        dna = _dna_context()
        lang_hint = _channel_language_fallback()
        brand = dna.get("channel_name") or "my channel"
        comp_title = str(outlier.get("title") or "").strip()
        comp_channel = str(outlier.get("channel_title") or "competitor").strip()
        mult = outlier.get("outlier_multiplier") or 0
        views = outlier.get("view_count") or 0

        system_prompt = (
            "You are a 1of10-style YouTube format strategist. "
            "Your job is to extract the *psychological format* behind a competitor's breakout outlier video "
            "and invent a 100% ORIGINAL video concept tailored to this creator's own niche, audience, and voice. "
            "NEVER copy or plagiarize the competitor's exact title or script. "
            f"Write viewer-facing titles and hooks in {lang_hint}. {NO_TEXT_IMAGE_RULE}\n"
            "Return strictly a JSON object with keys:\n"
            "- original_angle: 1-2 sentences describing the fresh adapted angle for this creator\n"
            "- why_format_works: 1-2 sentences explaining the viewer psychology behind the outlier\n"
            "- title_options: array of 3 original high-CTR titles (<=65 chars each)\n"
            "- opening_hook_10s: word-for-word 10-second opening hook\n"
            "- thumbnail_hook: concise visual thumbnail concept (no text inside AI image)\n"
            "- key_differentiator: 1 sentence explaining how this beats the competitor's version."
        )
        user_prompt = (
            f"Competitor Channel: {comp_channel}\n"
            f"Competitor Outlier Title: {comp_title}\n"
            f"Performance: {views} views ({mult}x channel median)\n\n"
            f"My Channel: {brand}\n"
            f"My Niche: {dna.get('niche') or 'Creator channel'}\n"
            f"My Audience: {dna.get('target_audience') or 'Core niche viewers'}\n"
            f"My Language: {lang_hint}\n"
            f"My Positioning: {dna.get('positioning') or ''}\n"
        )

        parsed = self._call_active_llm_json(
            system_prompt,
            user_prompt,
            cloud_skill_slug="viral-seo-pack",
            cloud_topic=f"Original adaptation inspired by {comp_title} for {brand}",
            cloud_language=lang_hint,
            cloud_extra_context=user_prompt,
            temperature=0.75,
            max_tokens=2200,
        )

        title_opts = [str(t).strip()[:65] for t in _as_list(parsed.get("title_options")) if str(t).strip()]
        if not title_opts and parsed.get("title"):
            primary = str(parsed["title"]).strip()[:65]
            tags = _split_tags(parsed.get("tags"))
            focus = tags[0] if tags else (dna.get("niche") or "Your Topic")
            title_opts = [
                primary,
                f"The Smarter Way to Approach {focus}"[:65],
                f"{focus}: What Really Works for {brand} Viewers"[:65],
            ]

        return {
            "original_angle": str(
                parsed.get("original_angle")
                or parsed.get("summary")
                or f"Re-imagine the high-retention format of '{comp_title}' with original proof tailored to {brand}."
            ),
            "why_format_works": str(
                parsed.get("why_format_works")
                or f"Performed {mult}x above {comp_channel}'s median views by combining clear stakes with instant curiosity."
            ),
            "title_options": title_opts[:3],
            "opening_hook_10s": str(
                parsed.get("opening_hook_10s")
                or (str(parsed.get("description") or "")[:240] if parsed.get("description") else f"Here's the exact breakdown most {dna.get('niche') or 'creators'} never show you.")
            ),
            "thumbnail_hook": str(
                parsed.get("thumbnail_hook")
                or parsed.get("thumbnail_prompt")
                or "High-contrast single focal subject expressing surprise/clarity with clean negative space (no text)."
            ),
            "key_differentiator": str(
                parsed.get("key_differentiator")
                or f"Grounded directly in {brand}'s unique voice, practical walkthroughs, and audience language."
            ),
        }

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
            tags = _split_tags(parsed.get("tags"))
            hot_topics = [
                {
                    "topic": str(parsed.get("title")),
                    "trend_velocity": "Rising",
                    "search_intent": str(parsed.get("summary") or "High viewer interest"),
                    "recommended_angle": str(parsed.get("thumbnail_prompt") or "Lead with a clear promise"),
                }
            ]
            for tag in tags[:4]:
                hot_topics.append({
                    "topic": f"{tag} — Quick Breakdown & Real Examples",
                    "trend_velocity": "Momentum",
                    "search_intent": f"Viewers searching for practical {tag} answers",
                    "recommended_angle": f"Lead with the fastest win for {tag}",
                })
            parsed = {
                "trending_niche": target_niche,
                "hot_topics": hot_topics,
                "audience_pain_points": [],
                "competitor_blind_spots": [],
                "high_converting_keywords": tags,
            }
        return parsed
