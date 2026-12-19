"""TubeDesk core package.

Exports stay lazy so ``config.py`` can import ``core.app_paths`` without a
cycle through SEO / transcriber modules that themselves import ``config``.
"""

from __future__ import annotations

import importlib
from typing import Any, Dict, Tuple

__all__ = [
    "VideoTranscriber",
    "clean_transcript_script",
    "is_garbage_segment",
    "SEOGenerator",
    "SEOResult",
    "scan_directory_for_videos",
    "natural_sort_key",
    "sanitize_filename",
    "safe_rename_video",
    "export_seo_metadata",
    "organize_video_bundle",
    "generate_ai_thumbnail",
    "generate_pollinations_thumbnail",
    "generate_branded_fallback_thumbnail",
    "ChatGPTThumbnailGenerator",
    "generate_chatgpt_thumbnail",
    "GeminiThumbnailGenerator",
    "generate_gemini_thumbnail",
    "YouTubeUploader",
    "ChannelMemoryStore",
    "get_channel_memory_store",
    "refresh_channel_memory",
    "scan_processed_bundle_folders",
    "find_intro_split_point",
    "merge_intro_with_video",
    "merge_intro_moviepy",
    "get_video_metadata",
    "adjust_transcript_timestamps_for_intro",
    "is_nvenc_available",
    "get_ffmpeg_path",
    "DEFAULT_INTRO_TRIGGER_PHRASES",
    "BENGALI_TRIGGER_PHRASES",
    "BANGLISH_TRIGGER_PHRASES",
    "ENGLISH_TRIGGER_PHRASES",
    "INTRO_REGEX_PATTERNS",
]

_EXPORTS: Dict[str, Tuple[str, str]] = {
    "VideoTranscriber": (".transcriber", "VideoTranscriber"),
    "clean_transcript_script": (".transcriber", "clean_transcript_script"),
    "is_garbage_segment": (".transcriber", "is_garbage_segment"),
    "SEOGenerator": (".seo_generator", "SEOGenerator"),
    "SEOResult": (".seo_generator", "SEOResult"),
    "scan_directory_for_videos": (".file_manager", "scan_directory_for_videos"),
    "natural_sort_key": (".file_manager", "natural_sort_key"),
    "sanitize_filename": (".file_manager", "sanitize_filename"),
    "safe_rename_video": (".file_manager", "safe_rename_video"),
    "export_seo_metadata": (".file_manager", "export_seo_metadata"),
    "organize_video_bundle": (".file_manager", "organize_video_bundle"),
    "generate_ai_thumbnail": (".image_generator", "generate_ai_thumbnail"),
    "generate_pollinations_thumbnail": (".image_generator", "generate_pollinations_thumbnail"),
    "generate_branded_fallback_thumbnail": (".image_generator", "generate_branded_fallback_thumbnail"),
    "YouTubeUploader": (".youtube_uploader", "YouTubeUploader"),
    "ChannelMemoryStore": (".channel_memory", "ChannelMemoryStore"),
    "get_channel_memory_store": (".channel_memory", "get_channel_memory_store"),
    "refresh_channel_memory": (".channel_memory", "refresh_channel_memory"),
    "scan_processed_bundle_folders": (".bundle_loader", "scan_processed_bundle_folders"),
    "find_intro_split_point": (".video_editor", "find_intro_split_point"),
    "merge_intro_with_video": (".video_editor", "merge_intro_with_video"),
    "merge_intro_moviepy": (".video_editor", "merge_intro_moviepy"),
    "get_video_metadata": (".video_editor", "get_video_metadata"),
    "adjust_transcript_timestamps_for_intro": (".video_editor", "adjust_transcript_timestamps_for_intro"),
    "is_nvenc_available": (".video_editor", "is_nvenc_available"),
    "get_ffmpeg_path": (".video_editor", "get_ffmpeg_path"),
    "DEFAULT_INTRO_TRIGGER_PHRASES": (".video_editor", "DEFAULT_INTRO_TRIGGER_PHRASES"),
    "BENGALI_TRIGGER_PHRASES": (".video_editor", "BENGALI_TRIGGER_PHRASES"),
    "BANGLISH_TRIGGER_PHRASES": (".video_editor", "BANGLISH_TRIGGER_PHRASES"),
    "ENGLISH_TRIGGER_PHRASES": (".video_editor", "ENGLISH_TRIGGER_PHRASES"),
    "INTRO_REGEX_PATTERNS": (".video_editor", "INTRO_REGEX_PATTERNS"),
    "ChatGPTThumbnailGenerator": (".chatgpt_thumbnail", "ChatGPTThumbnailGenerator"),
    "generate_chatgpt_thumbnail": (".chatgpt_thumbnail", "generate_chatgpt_thumbnail"),
    "GeminiThumbnailGenerator": (".gemini_thumbnail", "GeminiThumbnailGenerator"),
    "generate_gemini_thumbnail": (".gemini_thumbnail", "generate_gemini_thumbnail"),
}


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    try:
        module = importlib.import_module(module_name, __name__)
        value = getattr(module, attr)
    except ImportError:
        if name in {
            "ChatGPTThumbnailGenerator",
            "generate_chatgpt_thumbnail",
            "GeminiThumbnailGenerator",
            "generate_gemini_thumbnail",
        }:
            value = None
        else:
            raise
    globals()[name] = value
    return value
