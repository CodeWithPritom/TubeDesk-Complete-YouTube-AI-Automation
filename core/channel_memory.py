"""
Personalized channel memory for TubeDesk.

Builds and persists a living profile of the connected YouTube channel —
entity, flavour, topics, tags, indexing terms, tone — so SEO and AI agents
stay aligned with the creator's real catalogue instead of generic defaults.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.app_paths import user_data_root
from core.channel_workspace import memory_path, read_active_channel_id

MEMORY_DIR = user_data_root() / "data"
MEMORY_FILE = MEMORY_DIR / "channel_memory.json"

STOPWORDS = {
    "the", "and", "for", "with", "from", "this", "that", "your", "you", "are",
    "how", "what", "when", "why", "who", "into", "about", "over", "under",
    "video", "videos", "tutorial", "tutorials", "full", "complete", "part",
    "episode", "bangla", "bengali", "english", "hindi", "explained", "guide",
    "class", "lecture", "সেশন", "ক্লাস", "টিউটোরিয়াল", "ভিডিও",
}


def _tokenize(text: str) -> List[str]:
    if not text:
        return []
    raw = re.findall(r"[A-Za-z0-9\u0980-\u09FF]{3,}", text.lower())
    return [t for t in raw if t not in STOPWORDS and not t.isdigit()]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def empty_dna() -> Dict[str, Any]:
    return {
        "channel_name": "",
        "niche": "",
        "primary_language": "Auto-Detect",
        "target_audience": "",
        "voice_tone": "Educational",
        "thumbnail_style": "",
        "rough_notes": "",
        "positioning": "",
        "hook_style": "",
        "keyword_pillars": [],
        "description_template": "",
        "ai_optimized_at": None,
        "intro_video_path": "",
        "auto_attach_intro": False,
    }


def empty_memory() -> Dict[str, Any]:
    return {
        "version": 2,
        "updated_at": None,
        "source": "none",
        "dna": empty_dna(),
        "channel": {
            "id": "",
            "title": "",
            "handle": "",
            "description": "",
            "subscriber_count": 0,
            "view_count": 0,
            "video_count": 0,
            "country": "",
            "keywords": "",
            "avatar": "",
        },
        "entity": {
            "brand_name": "",
            "creator_persona": "",
            "audience": "",
            "primary_language": "",
            "secondary_language": "",
            "category": "",
        },
        "flavour": {
            "tone": "",
            "style_notes": [],
            "signature_phrases": [],
            "content_format": "",
        },
        "topics": {
            "pillars": [],
            "frequent_topics": [],
            "rising_topics": [],
        },
        "tags": {
            "top_tags": [],
            "index_terms": [],
            "hashtag_candidates": [],
        },
        "catalogue": {
            "analyzed_videos": 0,
            "sample_titles": [],
            "top_performing_titles": [],
            "avg_title_length": 0,
        },
        "behavior": {
            "upload_cadence_hint": "",
            "typical_title_patterns": [],
            "engagement_notes": [],
        },
        "agent_brief": "",
        "seo_directives": "",
        "history": [],
    }


class ChannelMemoryStore:
    """Load / save / rebuild personalized channel memory."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else memory_path()
        self._cache: Optional[Dict[str, Any]] = None

    def load(self) -> Dict[str, Any]:
        if self._cache is not None:
            return self._cache
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    base = empty_memory()
                    raw_dna = data.get("dna") if isinstance(data.get("dna"), dict) else {}
                    base.update(data)
                    merged_dna = empty_dna()
                    merged_dna.update(raw_dna)
                    base["dna"] = merged_dna
                    self._cache = base
                    return self._cache
            except Exception:
                pass
        self._cache = empty_memory()
        return self._cache

    def save(self, memory: Dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        memory["updated_at"] = _now_iso()
        tmp_path = self.path.with_suffix(".json.tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(memory, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.path)
        self._cache = memory
        return self.path

    def clear_cache(self) -> None:
        self._cache = None

    def is_ready(self) -> bool:
        mem = self.load()
        dna = mem.get("dna") if isinstance(mem.get("dna"), dict) else {}
        return bool(
            (mem.get("channel", {}).get("title") and mem.get("agent_brief"))
            or dna.get("channel_name")
            or dna.get("niche")
        )

    def rebuild_from_catalogue(
        self,
        channel_info: Dict[str, Any],
        videos: List[Dict[str, Any]],
        analytics_summary: Optional[Dict[str, Any]] = None,
        source: str = "youtube_api",
    ) -> Dict[str, Any]:
        """Derive entity / flavour / topics / tags from real channel + video data."""
        prev = self.load()
        mem = empty_memory()
        analytics_summary = analytics_summary or {}

        title = (channel_info.get("title") or "").strip()
        handle = (channel_info.get("custom_url") or channel_info.get("handle") or "").strip()
        description = (channel_info.get("description") or "").strip()
        keywords_raw = channel_info.get("keywords") or ""

        mem["source"] = source
        mem["channel"] = {
            "id": channel_info.get("id", ""),
            "title": title,
            "handle": handle,
            "description": description[:1200],
            "subscriber_count": int(channel_info.get("subscriber_count") or 0),
            "view_count": int(channel_info.get("view_count") or 0),
            "video_count": int(channel_info.get("video_count") or 0),
            "country": channel_info.get("country") or "",
            "keywords": keywords_raw if isinstance(keywords_raw, str) else " ".join(keywords_raw),
            "avatar": channel_info.get("avatar") or "",
        }

        # ---- Token / tag indexing from titles, descriptions, tags, keywords ----
        title_counter: Counter = Counter()
        tag_counter: Counter = Counter()
        all_titles: List[str] = []

        for v in videos:
            vt = (v.get("title") or "").strip()
            if vt:
                all_titles.append(vt)
                title_counter.update(_tokenize(vt))
            tag_counter.update(_tokenize(v.get("description") or ""))
            for t in v.get("tags") or []:
                if isinstance(t, str) and t.strip():
                    tag_counter[t.strip().lower()] += 2
                    tag_counter.update(_tokenize(t))

        keyword_tokens = _tokenize(str(keywords_raw).replace("'", " "))
        tag_counter.update(keyword_tokens)
        title_counter.update(_tokenize(description))

        frequent_topics = [w for w, _ in title_counter.most_common(18)]
        top_tags = [w for w, _ in tag_counter.most_common(25)]
        # Prefer channel keywords + frequent title tokens as index terms
        index_terms = []
        for t in keyword_tokens + frequent_topics + top_tags:
            if t not in index_terms:
                index_terms.append(t)
            if len(index_terms) >= 30:
                break

        tag_clean_re = re.compile(r"[^\w]", re.UNICODE)
        hashtags = []
        for t in index_terms[:12]:
            cleaned = tag_clean_re.sub("", t)
            if len(cleaned) > 2:
                hashtags.append("#" + cleaned)

        # ---- Global language / script detection ----
        script_patterns = [
            ("Bengali", r"[\u0980-\u09FF]"),
            ("Hindi", r"[\u0900-\u097F]"),
            ("Arabic", r"[\u0600-\u06FF]"),
            ("Japanese", r"[\u3040-\u30FF]"),
            ("Korean", r"[\uAC00-\uD7AF]"),
            ("Chinese", r"[\u4E00-\u9FFF]"),
            ("Cyrillic", r"[\u0400-\u04FF]"),
        ]
        detected_script = ""
        threshold = max(1, len(all_titles) // 4)
        for label, pat in script_patterns:
            hits = sum(1 for t in all_titles if re.search(pat, t))
            if hits >= threshold:
                detected_script = label
                break
        if detected_script:
            primary_lang = f"{detected_script} + English"
            secondary = "English"
        else:
            primary_lang = "English"
            secondary = ""

        pillars = self._infer_pillars(frequent_topics, description, keywords_raw)
        tone = self._infer_tone(description, all_titles)
        persona = self._infer_persona(title, description)
        audience = self._infer_audience(description, frequent_topics)

        top_performing = analytics_summary.get("top_performing") or sorted(
            videos, key=lambda x: int(x.get("view_count") or 0), reverse=True
        )[:5]
        top_titles = [v.get("title", "") for v in top_performing if v.get("title")][:5]

        avg_len = round(sum(len(t) for t in all_titles) / len(all_titles)) if all_titles else 0
        patterns = self._infer_title_patterns(all_titles)

        mem["entity"] = {
            "brand_name": title or prev.get("entity", {}).get("brand_name", ""),
            "creator_persona": persona,
            "audience": audience,
            "primary_language": primary_lang,
            "secondary_language": secondary,
            "category": pillars[0] if pillars else "Education / Technology",
        }
        mem["flavour"] = {
            "tone": tone,
            "style_notes": [
                f"Speak in {primary_lang}",
                "Practical, student-friendly explanations" if "student" in (description + audience).lower() else "Clear educational delivery",
                "Match existing title rhythm and topic vocabulary from the catalogue",
            ],
            "signature_phrases": self._signature_phrases(description, title),
            "content_format": "Tutorial / explainers with step-by-step structure",
        }
        mem["topics"] = {
            "pillars": pillars,
            "frequent_topics": frequent_topics[:15],
            "rising_topics": frequent_topics[:8],
        }
        mem["tags"] = {
            "top_tags": top_tags[:20],
            "index_terms": index_terms,
            "hashtag_candidates": hashtags,
        }
        mem["catalogue"] = {
            "analyzed_videos": len(videos),
            "sample_titles": all_titles[:12],
            "top_performing_titles": top_titles,
            "avg_title_length": avg_len,
        }
        mem["behavior"] = {
            "upload_cadence_hint": self._cadence_hint(channel_info, videos),
            "typical_title_patterns": patterns,
            "engagement_notes": [
                f"Avg views (sample): {analytics_summary.get('avg_views', '—')}",
                f"Avg engagement (sample): {analytics_summary.get('avg_engagement', '—')}%",
            ],
        }

        mem["dna"] = dict(prev.get("dna") or empty_dna())
        if not mem["dna"].get("channel_name") and title:
            mem["dna"]["channel_name"] = title
        if not mem["dna"].get("target_audience") and audience:
            mem["dna"]["target_audience"] = audience
        if not mem["dna"].get("keyword_pillars") and pillars:
            mem["dna"]["keyword_pillars"] = list(pillars)

        mem["agent_brief"] = self._build_agent_brief(mem)
        mem["seo_directives"] = self._build_seo_directives(mem)

        history = list(prev.get("history") or [])
        history.append({
            "at": _now_iso(),
            "source": source,
            "videos_analyzed": len(videos),
            "brand": title,
            "pillars": pillars[:4],
        })
        mem["history"] = history[-20:]

        self.save(mem)
        return mem

    def _infer_pillars(self, topics: List[str], description: str, keywords: str) -> List[str]:
        blob = f"{description} {keywords} {' '.join(topics)}".lower()
        candidates = [
            ("Gaming & Esports", ["game", "gaming", "gameplay", "minecraft", "valorant", "steam", "esports", "walkthrough"]),
            ("Tech & Reviews", ["tech", "phone", "laptop", "review", "unboxing", "ai", "app", "gadget", "software", "windows"]),
            ("Programming & Coding", ["python", "java", "javascript", "coding", "programming", "oop", "c++", "react", "web", "django", "node"]),
            ("Finance & Business", ["finance", "money", "invest", "stock", "crypto", "business", "startup", "marketing", "seo", "career"]),
            ("Vlogs & Lifestyle", ["vlog", "travel", "daily", "lifestyle", "routine", "day", "trip", "life", "behind"]),
            ("Food & Cooking", ["recipe", "cook", "cooking", "food", "kitchen", "baking", "meal", "chef"]),
            ("Fitness & Health", ["fitness", "workout", "gym", "health", "diet", "training", "yoga"]),
            ("Education & Tutorials", ["tutorial", "learn", "explained", "guide", "course", "lesson", "science", "math", "physics"]),
        ]
        scored = []
        for name, keys in candidates:
            score = sum(1 for k in keys if k in blob)
            if score:
                scored.append((score, name))
        scored.sort(reverse=True)
        pillars = [n for _, n in scored[:4]]
        if not pillars and topics:
            pillars = [t.title() for t in topics[:4]]
        if not pillars:
            pillars = ["General Creator Content"]
        return pillars

    def _infer_tone(self, description: str, titles: List[str]) -> str:
        blob = (description + " " + " ".join(titles[:20])).lower()
        if any(w in blob for w in ["chill", "fam", "vibe", "hangout", "casual"]):
            return "Casual & conversational"
        if any(w in blob for w in ["story", "documentary", "journey", "experiment"]):
            return "Storytelling & engaging"
        if any(w in blob for w in ["review", "test", "vs", "honest", "challenge"]):
            return "Energetic & practical"
        return "Clear, friendly creator"

    def _infer_persona(self, title: str, description: str) -> str:
        if title:
            return f"Creator behind {title}"
        if description:
            return description.split(".")[0][:120]
        return "Independent YouTube creator"

    def _infer_audience(self, description: str, topics: List[str]) -> str:
        blob = (description + " " + " ".join(topics)).lower()
        if any(w in blob for w in ["beginner", "starter", "how to", "learn", "guide"]):
            return "Beginners and curious viewers looking for clear answers"
        if any(w in blob for w in ["developer", "engineer", "coding", "python"]):
            return "Builders and developers seeking practical walkthroughs"
        if any(w in blob for w in ["gamer", "gaming", "gameplay", "minecraft", "valorant"]):
            return "Gamers looking for entertaining, high-retention videos"
        return "Viewers interested in this channel's core niche"

    def _infer_title_patterns(self, titles: List[str]) -> List[str]:
        patterns = []
        if any(re.search(r"explained|ব্যাখ্যা", t, re.I) for t in titles):
            patterns.append("Topic Explained / concept breakdown")
        if any(re.search(r"[^\x00-\x7F]", t) for t in titles):
            patterns.append("Multilingual script in title")
        if any(re.search(r"\d+\s*(min|minute|minutes)", t, re.I) for t in titles):
            patterns.append("Duration promise in title")
        if any("|" in t or ":" in t for t in titles):
            patterns.append("Title + hook separator (: or |)")
        if not patterns:
            patterns.append("Direct topic-first educational titles")
        return patterns[:5]

    def _signature_phrases(self, description: str, title: str) -> List[str]:
        phrases = []
        if title:
            phrases.append(title)
        for line in description.splitlines():
            line = line.strip()
            if 12 <= len(line) <= 80 and not line.startswith("http"):
                phrases.append(line)
            if len(phrases) >= 4:
                break
        return phrases

    def _cadence_hint(self, channel_info: Dict[str, Any], videos: List[Dict[str, Any]]) -> str:
        count = int(channel_info.get("video_count") or len(videos) or 0)
        if count > 150:
            return "High-volume catalogue — consistency and series structure matter"
        if count > 40:
            return "Growing catalogue — batch upload + recurring schedule recommended"
        return "Early-stage channel — prioritize niche clarity and searchable titles"

    def _build_agent_brief(self, mem: Dict[str, Any]) -> str:
        ch = mem["channel"]
        ent = mem["entity"]
        fl = mem["flavour"]
        top = mem["topics"]
        tags = mem["tags"]
        cat = mem["catalogue"]
        dna = mem.get("dna") if isinstance(mem.get("dna"), dict) else {}
        lines = [
            f"CHANNEL ENTITY: {dna.get('channel_name') or ent.get('brand_name') or ch.get('title')} ({ch.get('handle')})",
            f"NICHE / CATEGORY: {dna.get('niche') or ent.get('category')}",
            f"POSITIONING: {dna.get('positioning') or ent.get('creator_persona')}",
            f"AUDIENCE: {dna.get('target_audience') or ent.get('audience')}",
            f"LANGUAGE: {dna.get('primary_language') or ent.get('primary_language')}"
            f"{(' / ' + ent['secondary_language']) if ent.get('secondary_language') else ''}",
            f"VOICE / TONE: {dna.get('voice_tone') or fl.get('tone')}",
        ]
        if dna.get("hook_style"):
            lines.append(f"HOOK STYLE: {dna.get('hook_style')}")
        if dna.get("thumbnail_style"):
            lines.append(f"THUMBNAIL STYLE: {dna.get('thumbnail_style')}")
        pillars = dna.get("keyword_pillars") or top.get("pillars") or []
        lines += [
            f"STYLE: {'; '.join(fl.get('style_notes') or [])}",
            f"CONTENT / KEYWORD PILLARS: {', '.join(pillars)}",
            f"FREQUENT TOPICS: {', '.join(top.get('frequent_topics') or [])}",
            f"INDEX / SEO TERMS: {', '.join((tags.get('index_terms') or [])[:18])}",
            f"TOP TAGS: {', '.join((tags.get('top_tags') or [])[:15])}",
            f"CATALOGUE SAMPLE: {'; '.join((cat.get('sample_titles') or [])[:6])}",
            f"TOP PERFORMERS: {'; '.join((cat.get('top_performing_titles') or [])[:5])}",
            f"TITLE PATTERNS: {'; '.join(mem.get('behavior', {}).get('typical_title_patterns') or [])}",
            "INSTRUCTION: Every title, description, tag set, script, and thumbnail concept MUST "
            "match this channel's DNA, voice, language, and thumbnail style. Do not invent a "
            "different niche or brand voice.",
        ]
        return "\n".join(lines)

    def _build_seo_directives(self, mem: Dict[str, Any]) -> str:
        ent = mem["entity"]
        fl = mem["flavour"]
        tags = mem["tags"]
        brand = ent.get("brand_name") or mem["channel"].get("title") or ""
        index = ", ".join((tags.get("index_terms") or [])[:12])
        return (
            f"Personalize for channel '{brand}'. "
            f"Voice: {fl.get('tone')}. Language: {ent.get('primary_language')}. "
            f"Audience: {ent.get('audience')}. "
            f"Weave channel-aligned index terms when relevant: {index}. "
            f"Include brand/search tags where natural (e.g. {brand.lower().replace(' ', '')}). "
            f"Follow catalogue title patterns: {', '.join(mem.get('behavior', {}).get('typical_title_patterns') or [])}."
        )

    def as_prompt_block(self) -> str:
        mem = self.load()
        if not mem.get("agent_brief"):
            return (
                "No personalized channel memory yet. Connect YouTube and refresh Channel Insights "
                "so the agent can learn entity, flavour, topics, and tags."
            )
        return mem["agent_brief"]

    def as_seo_extra(self) -> str:
        mem = self.load()
        return (mem.get("seo_directives") or "").strip()

    def summary_for_ui(self) -> Dict[str, Any]:
        mem = self.load()
        return {
            "ready": self.is_ready(),
            "updated_at": mem.get("updated_at"),
            "source": mem.get("source"),
            "brand": mem.get("entity", {}).get("brand_name") or mem.get("channel", {}).get("title"),
            "handle": mem.get("channel", {}).get("handle"),
            "persona": mem.get("entity", {}).get("creator_persona"),
            "audience": mem.get("entity", {}).get("audience"),
            "language": mem.get("entity", {}).get("primary_language"),
            "tone": mem.get("flavour", {}).get("tone"),
            "pillars": mem.get("topics", {}).get("pillars") or [],
            "frequent_topics": mem.get("topics", {}).get("frequent_topics") or [],
            "index_terms": mem.get("tags", {}).get("index_terms") or [],
            "top_tags": mem.get("tags", {}).get("top_tags") or [],
            "analyzed_videos": mem.get("catalogue", {}).get("analyzed_videos") or 0,
            "sample_titles": mem.get("catalogue", {}).get("sample_titles") or [],
            "agent_brief": mem.get("agent_brief") or "",
            "history_count": len(mem.get("history") or []),
        }


_STORE: Optional[ChannelMemoryStore] = None
_STORE_CID: Optional[str] = None


def reset_channel_memory_store() -> None:
    global _STORE, _STORE_CID
    _STORE = None
    _STORE_CID = None


def get_channel_memory_store() -> ChannelMemoryStore:
    global _STORE, _STORE_CID
    cid = read_active_channel_id()
    if _STORE is None or _STORE_CID != cid:
        _STORE = ChannelMemoryStore(memory_path(cid))
        _STORE_CID = cid
    return _STORE


def refresh_channel_memory(
    channel_info: Dict[str, Any],
    videos: List[Dict[str, Any]],
    analytics_summary: Optional[Dict[str, Any]] = None,
    source: str = "youtube_api",
) -> Dict[str, Any]:
    return get_channel_memory_store().rebuild_from_catalogue(
        channel_info, videos, analytics_summary, source=source
    )
