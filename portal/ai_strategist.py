import os
import json
import time
import re
from typing import Dict, Any, List, Optional

try:
    from groq import Groq
except ImportError:
    Groq = None

from config import (
    DEFAULT_GROQ_MODEL,
    FALLBACK_GROQ_MODELS,
    GROQ_API_KEYS,
)

try:
    from core.channel_memory import get_channel_memory_store
except ImportError:
    get_channel_memory_store = None


def _memory_block() -> str:
    if not get_channel_memory_store:
        return ""
    try:
        return get_channel_memory_store().as_prompt_block()
    except Exception:
        return ""


def extract_json_safely(text: str) -> Optional[Any]:
    """Tries parsing raw text as JSON, or extracts json code block / bracketed substring."""
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass

    # Try ```json ... ```
    match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', text)
    if match:
        try:
            return json.loads(match.group(1))
        except Exception:
            pass

    # Try { ... }
    match_obj = re.search(r'(\{[\s\S]*\})', text)
    if match_obj:
        try:
            return json.loads(match_obj.group(1))
        except Exception:
            pass

    # Try [ ... ]
    match_arr = re.search(r'(\[[\s\S]*\])', text)
    if match_arr:
        try:
            return json.loads(match_arr.group(1))
        except Exception:
            pass

    return None


class AIStrategist:
    def __init__(
        self,
        api_keys: Optional[List[str]] = None,
        model: str = DEFAULT_GROQ_MODEL,
    ):
        self.model = model
        self.api_keys = []
        if api_keys:
            self.api_keys.extend([k for k in api_keys if k])
        for k in GROQ_API_KEYS:
            if k not in self.api_keys:
                self.api_keys.append(k)

    def _call_groq(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 2500,
        response_json: bool = False
    ) -> str:
        """Executes LLM call with automatic key rotation, model fallback, and json retry."""
        if not Groq:
            raise RuntimeError("groq package is not installed.")

        last_err = None
        models_to_try = [self.model, "openai/gpt-oss-120b"]
        for m in FALLBACK_GROQ_MODELS:
            if m not in models_to_try:
                models_to_try.append(m)

        from core.context_guard import guard_local_call

        system_prompt, user_prompt = guard_local_call(system_prompt, user_prompt, channel_profile=_memory_block())

        for key in self.api_keys:
            try:
                client = Groq(api_key=key)
                for mdl in models_to_try:
                    json_modes = [True, False] if response_json else [False]
                    for try_json in json_modes:
                        try:
                            sys_text = system_prompt
                            usr_text = user_prompt
                            if try_json:
                                sys_text += " Respond strictly in valid JSON format."
                                usr_text += "\nProvide your response as a valid JSON object."

                            kwargs: Dict[str, Any] = {
                                "model": mdl,
                                "messages": [
                                    {"role": "system", "content": sys_text},
                                    {"role": "user", "content": usr_text}
                                ],
                                "temperature": temperature,
                                "max_tokens": max_tokens,
                            }
                            if try_json:
                                kwargs["response_format"] = {"type": "json_object"}

                            response = client.chat.completions.create(**kwargs)
                            content = response.choices[0].message.content.strip()
                            if content:
                                return content
                        except Exception as model_err:
                            last_err = model_err
                            continue
            except Exception as key_err:
                last_err = key_err
                continue

        raise RuntimeError(f"All Groq keys and models exhausted. Error: {last_err}")

    def auto_research_channel_ideas(
        self,
        channel_info: Dict[str, Any],
        recent_videos: List[Dict[str, Any]],
        top_performing: List[Dict[str, Any]],
        custom_override: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        1-Click Autonomous Channel Niche, Competitor Gap Research & Video Strategy Engine.
        Automatically detects channel niche from real video catalogue, audits competitors,
        and generates multi-episode series and viral video ideas.
        """
        memory = _memory_block()
        system_prompt = (
            "You are an elite YouTube growth strategist and competitive intelligence analyst. "
            "Analyze the creator's real channel data and real published videos. "
            "Stay strictly inside this channel's entity, flavour, language, topics, and indexing terms. "
            "Do not invent a different brand or niche.\n"
            f"PERSONALIZED CHANNEL MEMORY:\n{memory}\n\n"
            "Automatically deduce the creator's niche, analyze what competitor channels in this space are doing, "
            "identify market gaps, and design high-retention video series and viral standalone ideas.\n"
            "Return strictly a JSON object with keys:\n"
            "- detected_niche: string describing the exact channel niche and target audience\n"
            "- core_content_pillars: list of 3-4 content categories this channel naturally commands\n"
            "- competitor_landscape: object with:\n"
            "    - top_competitor_types: string describing typical channels in this niche\n"
            "    - competitor_weaknesses: list of 3-4 points on where competitors fail (e.g., too boring, too long, lacking visual code traces, poor Bangla explanations)\n"
            "    - your_winning_advantage: string on how this creator can outrank them and win student loyalty\n"
            "- recommended_video_series: list of 2-3 structured playlist blueprints, each with:\n"
            "    - series_title: Catchy series/playlist name\n"
            "    - target_goal: What the viewer achieves\n"
            "    - episodes: list of 3-5 specific episode titles in sequence\n"
            "    - why_binge_worthy: psychological retention trigger explaining why viewers will watch the next video\n"
            "- viral_ideas: list of 8-10 high-CTR standalone video concepts, each with:\n"
            "    - title: Clickable, high-CTR YouTube title (65 chars max, curiosity-inducing)\n"
            "    - category: Sub-niche category\n"
            "    - hype_score: integer from 88 to 99\n"
            "    - hook: 1-2 sentence scroll-stopping opening hook (first 10 seconds)\n"
            "    - why_it_will_perform: Search volume, exam urgency, or trending demand factor\n"
            "    - thumbnail_concept: Visual concept with high-contrast colors and emotion."
        )

        recent_titles_str = "\n".join([
            f"- {v.get('title')} ({v.get('view_count', 0)} views)"
            for v in recent_videos[:15]
        ])

        top_titles_str = "\n".join([
            f"- {v.get('title')} ({v.get('view_count', 0)} views)"
            for v in top_performing[:5]
        ])

        user_prompt = f"""
Channel Name: {channel_info.get('title') or 'Unknown Channel'}
Channel Handle: {channel_info.get('custom_url') or ''}
Current Subscribers: {channel_info.get('subscriber_count') or 0}
Total Lifetime Views: {channel_info.get('view_count') or 0}
Total Videos: {channel_info.get('video_count') or 0}
Channel Description: {(channel_info.get('description') or '')[:500]}

Real Top Performing Videos:
{top_titles_str or '- (none loaded yet)'}

Real Recent Uploads:
{recent_titles_str or '- (none loaded yet)'}

Optional Creator Note/Override: {custom_override or 'None (Fully Automatic Research)'}

Ideas MUST mirror this channel's real topics, tags, language, and title patterns from the memory block.
MANDATORY JSON KEYS:
You must output a JSON object containing ALL of the following keys:
1. "detected_niche": string description of channel niche
2. "core_content_pillars": list of 3-4 strings
3. "competitor_landscape": object with top_competitor_types, competitor_weaknesses (list of strings), and your_winning_advantage (string)
4. "recommended_video_series": list of 2-3 series each with series_title, target_goal, episodes (list of strings), and why_binge_worthy
5. "viral_ideas": list of 6 to 8 standalone viral video ideas each with title, category, hype_score, hook, why_it_will_perform, thumbnail_concept
DO NOT omit "viral_ideas". Both the series blueprints and standalone viral ideas are strictly required.
"""

        raw_output = self._call_groq(system_prompt, user_prompt, temperature=0.7, max_tokens=3200, response_json=True)
        parsed = extract_json_safely(raw_output)
        if isinstance(parsed, dict):
            # Guarantee viral_ideas is never sparse (ensure at least 6 ideas)
            ideas = parsed.get("viral_ideas") or []
            existing_titles = {v.get("title", "") for v in ideas if isinstance(v, dict)}
            brand = channel_info.get("title") or "this channel"
            for s in parsed.get("recommended_video_series", []):
                stitle = s.get("series_title", "Series")
                for ep in s.get("episodes", []):
                    if len(ideas) >= 8:
                        break
                    synth_title = str(ep)[:65]
                    if synth_title not in existing_titles:
                        ideas.append({
                            "title": synth_title,
                            "category": stitle,
                            "hype_score": 90,
                            "hook": f"Quick practical breakdown of {ep} — made for {brand} viewers.",
                            "why_it_will_perform": "Aligned with existing catalogue demand and search intent.",
                            "thumbnail_concept": f"High-contrast topic visual for '{ep}' with clear text overlay."
                        })
                        existing_titles.add(synth_title)
            parsed["viral_ideas"] = ideas
            return parsed
        return {"raw_analysis": raw_output}

    def analyze_channel_strategy(
        self,
        channel_info: Dict[str, Any],
        analytics_summary: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Performs vidIQ-style deep AI audit and growth strategy for the channel."""
        memory = _memory_block()
        system_prompt = (
            "You are an elite YouTube growth consultant and channel analyst akin to vidIQ and TubeBuddy's top experts. "
            "Ground every recommendation in the personalized channel memory (entity, flavour, topics, tags).\n"
            f"PERSONALIZED CHANNEL MEMORY:\n{memory}\n\n"
            "Analyze the provided channel data and return your strategic audit strictly as a JSON object with the following keys:\n"
            "- channel_health_score: integer 0-100\n"
            "- key_strengths: list of 3-4 bullet points highlighting what's working well\n"
            "- growth_bottlenecks: list of 3-4 bullet points identifying weaknesses, missed opportunities or SEO gaps\n"
            "- top_performing_patterns: brief analysis of why top videos succeeded\n"
            "- optimal_upload_schedule: recommended days and hours based on data\n"
            "- high_impact_30_day_plan: list of 4 concrete weekly action items for fast subscriber & view growth\n"
            "- executive_summary: 2-3 inspiring paragraphs written directly to the creator."
        )

        top_vids_text = "\n".join([
            f"- {v.get('title')} (Views: {v.get('view_count')}, Likes: {v.get('like_count')}, Engagement: {v.get('engagement_rate')}%)"
            for v in analytics_summary.get("top_performing", [])
        ])

        top_tags_text = ", ".join([t.get("tag", "") for t in analytics_summary.get("top_tags", [])[:10]])

        user_prompt = f"""
Channel Title: {channel_info.get('title')}
Total Subscribers: {channel_info.get('subscriber_count')}
Total Lifetime Views: {channel_info.get('view_count')}
Total Videos: {channel_info.get('video_count')}
Recent Average Views: {analytics_summary.get('avg_views')}
Average Engagement Rate: {analytics_summary.get('avg_engagement')}%

Top Performing Videos:
{top_vids_text}

Most Frequent Tags Used:
{top_tags_text}

Perform a comprehensive, professional vidIQ-grade YouTube Channel Audit in JSON format.
"""

        raw_output = self._call_groq(system_prompt, user_prompt, temperature=0.6, response_json=True)
        parsed = extract_json_safely(raw_output)
        return parsed if isinstance(parsed, dict) else {"raw_analysis": raw_output}

    def generate_full_script(
        self,
        topic: str,
        language: str = "the video's spoken language",
        target_minutes: int = 8
    ) -> Dict[str, Any]:
        """Generates a complete, structured YouTube video script with timestamps and production notes."""
        memory = _memory_block()
        system_prompt = (
            f"You are a legendary YouTube content producer and educator. "
            f"Write an exhaustive, word-for-word, highly engaging YouTube video script in {language}. "
            "Match the creator's real channel flavour and persona from memory — conversational, practical, no fluff.\n"
            f"PERSONALIZED CHANNEL MEMORY:\n{memory}\n\n"
            "Return strictly a JSON object with keys:\n"
            "- video_title: High CTR title\n"
            "- estimated_duration: string e.g. '8-10 mins'\n"
            "- target_language: language used\n"
            "- hook_section: object with timestamp, content, visual_cue\n"
            "- intro_section: object with timestamp, content, visual_cue\n"
            "- body_sections: array of 3-4 section objects each with section_title, timestamp, spoken_script, screen_action\n"
            "- call_to_action: object with timestamp, spoken_script, visual_cue\n"
            "- outro_section: object with timestamp, spoken_script, visual_cue\n"
            "- pinned_comment: suggested engagement comment to pin on YouTube."
        )

        user_prompt = f"""
Topic: {topic}
Target Duration: ~{target_minutes} minutes
Language Style: {language}

Write the complete production script with exact spoken dialogue and visual cues in JSON format.
"""

        raw_output = self._call_groq(system_prompt, user_prompt, temperature=0.7, max_tokens=2500, response_json=True)
        parsed = extract_json_safely(raw_output)
        if isinstance(parsed, dict):
            return parsed
        return {"video_title": topic, "raw_script": raw_output}

    def generate_prompts(self, topic_or_title: str) -> Dict[str, Any]:
        """Generates photorealistic AI image prompts for Midjourney/Flux/SDXL and B-roll video cues."""
        system_prompt = (
            "You are an AI prompt engineer and creative art director specializing in YouTube thumbnails and cinematic b-roll. "
            "Return strictly a JSON object with keys:\n"
            "- thumbnail_flux_prompt: Detailed, photorealistic 16:9 prompt for Flux.1 / Midjourney v6 (lighting, composition, 8k, vibrant colors, cinematic)\n"
            "- thumbnail_sdxl_prompt: Optimized negative & positive prompt for SDXL\n"
            "- thumbnail_text_overlay: Punchy 2-4 word text overlay for maximum mobile CTR\n"
            "- b_roll_prompts: list of 4-5 video b-roll visual prompts (e.g. for Runway Gen-3 / Pika / Sora)\n"
            "- color_palette: hex codes and color mood suggestions"
        )

        user_prompt = f"""
Video Topic/Title: {topic_or_title}

Create high-conversion thumbnail prompts and b-roll generation cues for this YouTube video in JSON format.
"""

        raw_output = self._call_groq(system_prompt, user_prompt, temperature=0.7, response_json=True)
        parsed = extract_json_safely(raw_output)
        if isinstance(parsed, dict):
            return parsed
        return {"raw_prompts": raw_output}

    def get_trending_insights(self, niche: str = "Python & Tech") -> Dict[str, Any]:
        """Provides real-time hype & trending insights for the tech/programming niche."""
        system_prompt = (
            "You are a tech trend hunter and YouTube algorithm specialist. "
            "Analyze current high-velocity trending themes, audience pain points, and viral opportunities for tech creators. "
            "Return strictly a JSON object with keys:\n"
            "- trending_niche: current niche analyzed\n"
            "- hot_topics: list of 5 objects with { 'topic': '...', 'trend_velocity': 'Explosive / Rising / Steady', 'search_intent': '...', 'recommended_angle': '...' }\n"
            "- audience_pain_points: list of 4 core frustrations viewers are looking to solve\n"
            "- competitor_blind_spots: 3 areas most creators are failing to explain well\n"
            "- high_converting_keywords: list of 10 high-value tags/keywords"
        )

        user_prompt = f"""
Niche: {niche}
Date: 2026 Tech Ecosystem

Identify current viral trends, high-demand topics, and algorithmic opportunities for YouTube creators in this space in JSON format.
"""

        raw_output = self._call_groq(system_prompt, user_prompt, temperature=0.7, response_json=True)
        parsed = extract_json_safely(raw_output)
        if isinstance(parsed, dict):
            return parsed
        return {"raw_insights": raw_output}
