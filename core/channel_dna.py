"""
Set-once Channel DNA store & 1-Click AI Profile Optimizer.

Stores creator identity cleanly inside the active channel workspace's
``channel_memory.json`` under the top-level ``dna`` key (v2) while keeping
legacy fields (``entity``, ``flavour``, ``topics``, ``agent_brief``,
``seo_directives``) synchronized so SEO, Cloud Skills, and the Insights Portal
all inherit the creator's exact voice automatically.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.channel_memory import (
    ChannelMemoryStore,
    empty_dna,
    reset_channel_memory_store,
)
from core.channel_workspace import (
    find_workspace_character,
    find_workspace_intro,
    footer_path,
    load_meta,
    memory_path,
    read_active_channel_id,
    save_meta,
)
from core.context_guard import build_guarded_user_prompt
from core.language_support import GLOBAL_LANGUAGES

DEFAULT_VOICE_TONES: List[str] = [
    "Educational",
    "Energetic",
    "Storytelling",
    "Casual",
    "Authoritative",
    "Conversational",
]

DEFAULT_LANGUAGES: List[str] = list(GLOBAL_LANGUAGES)

OPTIMIZE_PROFILE_SYSTEM_PROMPT = """You are a senior YouTube channel strategist.
Turn the creator's rough channel notes (and optional real YouTube channel snapshot) into a crisp, reusable Channel DNA profile.
Return ONLY a valid JSON object with these exact keys:
{
  "niche": "Concise primary niche (e.g. Tech Reviews, Cooking, Tutorials)",
  "primary_language": "Primary language matching the channel data (e.g. English (en), Bengali (bn), Bangla + English (Banglish), Hindi (hi), Spanish (es))",
  "voice_tone": "One of: Educational, Energetic, Storytelling, Casual, Authoritative, Conversational",
  "thumbnail_style": "Short practical description of the channel's visual thumbnail direction",
  "positioning": "1-2 sentence sharp channel promise (what viewers get and why subscribe)",
  "target_audience": "Specific ideal viewer description (1 sentence)",
  "keyword_pillars": ["3 to 6 searchable content/SEO keyword pillars"],
  "hook_style": "1 sentence describing how video intros should hook viewers in the first 10 seconds",
  "description_template": "Short plain-text footer template (no markdown **) with a clean CTA and placeholder social links only if helpful"
}
Match the creator's chosen language and tone. Never invent fake brand names or personal URLs.
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_pillars(value: Any) -> List[str]:
    if isinstance(value, list):
        items = [str(x).strip() for x in value]
    elif isinstance(value, str):
        items = [part.strip() for part in value.replace("\n", ",").split(",")]
    else:
        items = []
    out: List[str] = []
    for item in items:
        if item and item.lower() not in {x.lower() for x in out}:
            out.append(item[:64])
    return out[:10]


def load_channel_dna(
    channel_id: Optional[str] = None,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Read active (or explicit) channel workspace DNA + footer + media refs."""
    cid = channel_id or read_active_channel_id(root)
    store = ChannelMemoryStore(memory_path(cid, root))
    mem = store.load()
    dna = empty_dna()
    raw_dna = mem.get("dna") if isinstance(mem.get("dna"), dict) else {}
    dna.update(raw_dna)
    dna["keyword_pillars"] = _normalize_pillars(dna.get("keyword_pillars"))
    has_explicit_intro = "intro_video_path" in raw_dna
    saved_intro = str(raw_dna.get("intro_video_path") or "").strip() if has_explicit_intro else ""
    auto_attach = raw_dna.get("auto_attach_intro") is True or str(
        raw_dna.get("auto_attach_intro") or ""
    ).strip().lower() in ("1", "true", "yes")
    dna["intro_video_path"] = saved_intro
    dna["auto_attach_intro"] = bool(auto_attach)

    # Read workspace footer cleanly (never bleed from another channel)
    fp = footer_path(cid, root)
    footer_text = ""
    if fp.is_file():
        try:
            footer_text = fp.read_text(encoding="utf-8")
        except OSError:
            footer_text = ""

    meta = load_meta(cid, root)
    if not dna.get("channel_name") and meta.get("title") and cid != "local_workspace":
        dna["channel_name"] = str(meta.get("title") or "")

    resolved_intro = (
        saved_intro
        if has_explicit_intro
        else (find_workspace_intro(root) if channel_id is None else "")
    )
    return {
        "channel_id": cid,
        "dna": dna,
        "description_footer": footer_text,
        "intro_path": resolved_intro,
        "auto_attach_intro": bool(auto_attach),
        "has_explicit_intro": has_explicit_intro,
        "character_path": find_workspace_character(root) if channel_id is None else "",
    }


def save_channel_dna(
    dna_input: Dict[str, Any],
    *,
    description_footer: Optional[str] = None,
    channel_id: Optional[str] = None,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Save Channel DNA to the active workspace and sync agent_brief/seo_directives."""
    cid = channel_id or read_active_channel_id(root)
    store = ChannelMemoryStore(memory_path(cid, root))
    mem = store.load()

    raw_existing_dna = mem.get("dna") if isinstance(mem.get("dna"), dict) else {}
    current = empty_dna()
    if raw_existing_dna:
        current.update(raw_existing_dna)

    for key in (
        "channel_name",
        "niche",
        "primary_language",
        "target_audience",
        "voice_tone",
        "thumbnail_style",
        "rough_notes",
        "positioning",
        "hook_style",
        "description_template",
        "ai_optimized_at",
    ):
        if key in dna_input:
            current[key] = dna_input[key] if key == "ai_optimized_at" else str(dna_input.get(key) or "").strip()

    if "intro_video_path" in dna_input:
        current["intro_video_path"] = str(dna_input.get("intro_video_path") or "").strip()
    elif "intro_video_path" not in raw_existing_dna:
        current.pop("intro_video_path", None)

    if "auto_attach_intro" in dna_input:
        val = dna_input.get("auto_attach_intro")
        current["auto_attach_intro"] = val is True or str(val or "").strip().lower() in ("1", "true", "yes")
    elif "auto_attach_intro" not in raw_existing_dna:
        current.pop("auto_attach_intro", None)

    if "keyword_pillars" in dna_input:
        current["keyword_pillars"] = _normalize_pillars(dna_input.get("keyword_pillars"))

    mem["version"] = 2
    mem["dna"] = current
    if mem.get("source") in (None, "", "none"):
        mem["source"] = "channel_dna"

    # Mirror into legacy memory sections so all consumers inherit Channel DNA immediately
    ch = dict(mem.get("channel") or {})
    if current.get("channel_name"):
        ch["title"] = current["channel_name"]
    mem["channel"] = ch

    ent = dict(mem.get("entity") or {})
    ent["brand_name"] = current.get("channel_name") or ent.get("brand_name") or ""
    ent["creator_persona"] = current.get("positioning") or ent.get("creator_persona") or ""
    ent["audience"] = current.get("target_audience") or ent.get("audience") or ""
    ent["primary_language"] = current.get("primary_language") or ent.get("primary_language") or "Auto-Detect"
    ent["category"] = current.get("niche") or ent.get("category") or ""
    mem["entity"] = ent

    fl = dict(mem.get("flavour") or {})
    fl["tone"] = current.get("voice_tone") or fl.get("tone") or ""
    style_notes = [s for s in (fl.get("style_notes") or []) if isinstance(s, str)]
    if current.get("hook_style"):
        style_notes = [s for s in style_notes if not s.startswith("Hook style:")]
        style_notes.append(f"Hook style: {current['hook_style']}")
    if current.get("thumbnail_style"):
        style_notes = [s for s in style_notes if not s.startswith("Thumbnail style:")]
        style_notes.append(f"Thumbnail style: {current['thumbnail_style']}")
    fl["style_notes"] = style_notes
    mem["flavour"] = fl

    if current.get("keyword_pillars"):
        topics = dict(mem.get("topics") or {})
        topics["pillars"] = list(current["keyword_pillars"])
        mem["topics"] = topics
        tags = dict(mem.get("tags") or {})
        existing_terms = list(tags.get("index_terms") or [])
        merged_terms = list(current["keyword_pillars"])
        for t in existing_terms:
            if t not in merged_terms:
                merged_terms.append(t)
        tags["index_terms"] = merged_terms[:30]
        mem["tags"] = tags

    mem["agent_brief"] = store._build_agent_brief(mem)
    mem["seo_directives"] = store._build_seo_directives(mem)
    store.save(mem)

    if description_footer is not None:
        fp = footer_path(cid, root)
        fp.parent.mkdir(parents=True, exist_ok=True)
        tmp_fp = fp.with_suffix(".txt.tmp")
        with open(tmp_fp, "w", encoding="utf-8") as f:
            f.write(str(description_footer))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_fp, fp)

    # Reflect custom offline workspace label cleanly without touching OAuth metadata
    if cid == "local_workspace" and current.get("channel_name"):
        meta = load_meta(cid, root)
        meta["title"] = current["channel_name"]
        save_meta(meta, root)

    reset_channel_memory_store()
    return mem


def save_channel_intro_settings(
    intro_video_path: str,
    auto_attach_intro: bool,
    *,
    channel_id: Optional[str] = None,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persist the active workspace's intro clip path and auto-attach toggle."""
    return save_channel_dna(
        {
            "intro_video_path": str(intro_video_path or "").strip(),
            "auto_attach_intro": bool(auto_attach_intro),
        },
        channel_id=channel_id,
        root=root,
    )


def channel_dna_is_configured(channel_id: Optional[str] = None, root: Optional[Path] = None) -> bool:
    info = load_channel_dna(channel_id=channel_id, root=root)
    dna = info.get("dna") or {}
    return bool(str(dna.get("channel_name") or "").strip() or str(dna.get("niche") or "").strip())


def optimize_channel_dna_with_ai(
    dna_input: Dict[str, Any],
    *,
    youtube_snapshot: Optional[Dict[str, Any]] = None,
    cloud_client: Any = None,
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run 1-Click AI Channel DNA optimization using the active AI provider."""
    from config import EXECUTION_MODE_CLOUD
    from core.ai_gate import chat_json_byo, get_active_byo_credentials
    from core.user_settings import load_user_settings

    settings = load_user_settings() if root is None else {}
    mode = str(settings.get("execution_mode") or "local_byok").strip().lower()

    payload: Dict[str, Any] = {
        "channel_name": str(dna_input.get("channel_name") or "").strip()[:120],
        "niche": str(dna_input.get("niche") or "").strip()[:200],
        "primary_language": str(dna_input.get("primary_language") or "Auto-Detect").strip()[:64],
        "target_audience": str(dna_input.get("target_audience") or "").strip()[:300],
        "voice_tone": str(dna_input.get("voice_tone") or "Educational").strip()[:64],
        "thumbnail_style": str(dna_input.get("thumbnail_style") or "").strip()[:300],
        "rough_notes": str(dna_input.get("rough_notes") or "").strip()[:1500],
    }
    if isinstance(youtube_snapshot, dict) and youtube_snapshot:
        payload["youtube_snapshot"] = youtube_snapshot

    optimize_channel_dna_with_ai.last_receipt = {}
    if mode == EXECUTION_MODE_CLOUD or cloud_client is not None:
        from core.cloud_client import TubeDeskCloudClient

        client = cloud_client or TubeDeskCloudClient()
        res = client.optimize_channel_profile(payload, job_title=payload["channel_name"] or "Channel DNA")
        if isinstance(res, dict):
            optimize_channel_dna_with_ai.last_receipt = {
                "credits_charged": res.get("credits_charged"),
                "credits_remaining": res.get("credits_remaining"),
            }
        profile = res.get("profile") if isinstance(res.get("profile"), dict) else res
    else:
        creds = get_active_byo_credentials(root=root)
        snapshot_text = ""
        if isinstance(youtube_snapshot, dict) and youtube_snapshot:
            snapshot_text = json.dumps(youtube_snapshot, ensure_ascii=False)[:3500]
        if creds.get("provider") == "ollama":
            from core.ollama_client import chat_json_ollama

            suffix, guarded_user = build_guarded_user_prompt(
                channel_profile=json.dumps(
                    {k: v for k, v in payload.items() if k != "youtube_snapshot"},
                    ensure_ascii=False,
                ),
                transcript=snapshot_text,
                extra_context="Create the optimized Channel DNA JSON profile.",
            )
            profile = chat_json_ollama(
                creds.get("model") or "llama3.1:8b",
                OPTIMIZE_PROFILE_SYSTEM_PROMPT + "\n\n" + suffix,
                guarded_user,
            )
        else:
            if not creds.get("api_key"):
                raise ValueError("No AI key configured. Connect a free AI key, local Ollama, or TubeDesk Cloud first.")
            suffix, guarded_user = build_guarded_user_prompt(
                channel_profile=json.dumps(
                    {k: v for k, v in payload.items() if k != "youtube_snapshot"},
                    ensure_ascii=False,
                ),
                transcript=snapshot_text,
                extra_context="Create the optimized Channel DNA JSON profile.",
            )
            profile = chat_json_byo(
                creds["provider"],
                creds["api_key"],
                OPTIMIZE_PROFILE_SYSTEM_PROMPT + "\n\n" + suffix,
                guarded_user,
                model=creds.get("model") or "",
            )

    out: Dict[str, Any] = {
        "positioning": str(profile.get("positioning") or "").strip(),
        "target_audience": str(profile.get("target_audience") or payload["target_audience"]).strip(),
        "keyword_pillars": _normalize_pillars(profile.get("keyword_pillars")),
        "hook_style": str(profile.get("hook_style") or "").strip(),
        "description_template": str(profile.get("description_template") or "").strip(),
        "ai_optimized_at": _now_iso(),
    }
    for opt_key in ("niche", "voice_tone", "thumbnail_style", "primary_language"):
        val = str(profile.get(opt_key) or "").strip()
        if val:
            out[opt_key] = val
    return out
