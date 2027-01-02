import html
import os
import sys
import json
import time
import warnings
import subprocess
from datetime import datetime, date, time as dtime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType
from typing import List, Dict, Any, Optional

def local_datetime_to_utc_iso(dt: datetime) -> str:
    """Converts a local datetime to UTC ISO 8601 string (e.g. 2026-09-02T14:30:00Z) required by YouTube API."""
    if dt.tzinfo is None:
        local_dt = dt.astimezone()
    else:
        local_dt = dt
    utc_dt = local_dt.astimezone(timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def utc_iso_to_local_datetime(iso_str: str) -> datetime:
    """Parses a UTC ISO string (e.g. 2026-09-02T14:30:00Z) and converts it to local system datetime."""
    clean_iso = iso_str.strip()
    if clean_iso.endswith("Z"):
        clean_iso = clean_iso[:-1] + "+00:00"
    dt = datetime.fromisoformat(clean_iso)
    return dt.astimezone()

def generate_recurring_schedule(
    start_date: date,
    upload_time: dtime,
    selected_weekdays: list[int],
    video_count: int,
    interval_days: int = 1,
    mode: str = "weekdays"
) -> list[datetime]:
    """
    Computes a sequence of recurring release datetimes for batch YouTube video scheduling.
    Supports weekly weekday recurring patterns (e.g. Every Friday, Weekend) and fixed day intervals.
    """
    schedules = []
    if video_count <= 0:
        return schedules

    if mode == "interval":
        curr_dt = datetime.combine(start_date, upload_time)
        for _ in range(video_count):
            schedules.append(curr_dt)
            curr_dt += timedelta(days=max(1, interval_days))
        return schedules

    # Weekdays recurring mode
    weekdays_set = set(selected_weekdays if selected_weekdays else [4]) # 4 = Friday
    curr_date = start_date
    while curr_date.weekday() not in weekdays_set:
        curr_date += timedelta(days=1)

    while len(schedules) < video_count:
        if curr_date.weekday() in weekdays_set:
            schedules.append(datetime.combine(curr_date, upload_time))
        curr_date += timedelta(days=1)

    return schedules

# Suppress non-critical library deprecation warnings in desktop app
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)

from PyQt6.QtCore import Qt, QEvent, QThread, pyqtSignal, QTimer, QDateTime, QDate, QTime, QSize
from PyQt6.QtGui import QDragEnterEvent, QDropEvent, QPixmap, QFont, QColor
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QProgressBar,
    QTextEdit,
    QLineEdit,
    QComboBox,
    QCheckBox,
    QRadioButton,
    QButtonGroup,
    QSpinBox,
    QGroupBox,
    QSplitter,
    QFileDialog,
    QMessageBox,
    QTabWidget,
    QHeaderView,
    QFrame,
    QStyleFactory,
    QDateTimeEdit,
    QDateEdit,
    QTimeEdit,
    QScrollArea,
    QSizePolicy,
    QDialog,
    QStackedWidget,
)

# Add project root to sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import (
    DEFAULT_WHISPER_MODEL,
    DEFAULT_WHISPER_DEVICE,
    DEFAULT_WHISPER_COMPUTE_TYPE,
    AVAILABLE_WHISPER_MODELS,
    AVAILABLE_COMPUTE_TYPES,
    DEFAULT_BANGLA_ENGLISH_PROMPT,
    DEFAULT_GROQ_MODEL,
    PRIMARY_GROQ_KEY,
    FALLBACK_GROQ_KEY,
    CLIENT_SECRETS_FILE,
    DEFAULT_AUTO_ATTACH_INTRO,
    DEFAULT_INTRO_PATH,
    DEFAULT_INTRO_DIR,
    EXECUTION_MODE_LOCAL,
    EXECUTION_MODE_CLOUD,
    TUBEDESK_TRIAL_URL,
)
from core import (
    VideoTranscriber,
    SEOGenerator,
    scan_directory_for_videos,
    natural_sort_key,
    safe_rename_video,
    export_seo_metadata,
    organize_video_bundle,
    generate_ai_thumbnail,
    generate_pollinations_thumbnail,
    generate_branded_fallback_thumbnail,
    YouTubeUploader,
    scan_processed_bundle_folders,
    find_intro_split_point,
    merge_intro_with_video,
    get_video_metadata,
    adjust_transcript_timestamps_for_intro,
    is_nvenc_available,
)
from core.chatgpt_thumbnail import _find_character_image
from core.system_monitor import get_system_stats
from ui.theme import stylesheet_for, APP_NAME, APP_SUBTITLE
from ui.shell import (
    build_top_bar,
    build_nav_rail,
    build_status_bar,
    set_nav_active,
    update_ai_status_pill,
    update_channel_chip,
    update_cloud_status_label,
    WORKSPACES,
)
from core.provider_router import (
    transcribe_for_mode,
    generate_seo_for_mode,
    generate_thumbnail_for_mode,
)
from core.cloud_client import (
    CloudAPIError,
    estimate_queue_credits,
    format_account_badge,
    format_cloud_tooltip,
    format_cost_receipt,
    format_engine_banner,
    format_pricing_reference,
)
from core.user_settings import (
    load_user_settings,
    save_user_settings,
    mask_api_key,
    get_execution_mode,
)
from ui.views import (
    build_queue_workspace,
    build_seo_workspace,
    build_publish_workspace,
    build_insights_workspace,
    build_settings_workspace,
)

# ==============================================================================
# 🎨 ULTRA-PREMIUM MODERN RESPONSIVE STYLESHEETS (Light & Dark Modes)
# Stylesheets live in ui/theme.py (Spectrum-inspired design system)

# ==============================================================================
# BACKGROUND WORKER THREADS
# ==============================================================================

class ProcessingWorker(QThread):
    progress_signal = pyqtSignal(float, str)
    log_signal = pyqtSignal(str, str)
    video_done_signal = pyqtSignal(dict)
    queue_done_signal = pyqtSignal()
    error_signal = pyqtSignal(str, str)
    # Cloud billing/auth errors — consumed ONLY on the GUI thread (never open QWidgets here)
    cloud_error_signal = pyqtSignal(int, str)
    # Live credit balance updates emitted mid-queue after transcribe/SEO/thumbnail
    credits_updated_signal = pyqtSignal(int)
    # Granular per-video stage updates for Queue table Status column
    stage_signal = pyqtSignal(int, str)

    def _emit_credits(self, value: Any) -> None:
        if value is None:
            return
        try:
            rem = int(value)
        except (TypeError, ValueError):
            return
        self.credits_updated_signal.emit(rem)

    def __init__(
        self,
        video_queue: List[Dict[str, Any]],
        workflow_mode: str,
        whisper_model: str,
        whisper_device: str,
        whisper_compute_type: str,
        language_choice: str,
        groq_keys: List[str],
        groq_model: str,
        auto_bundle: bool,
        auto_rename: bool,
        auto_export: bool,
        auto_thumbnail: bool,
        thumbnail_engine: str = "ChatGPT",
        show_browser: bool = False,
        custom_instructions: str = "",
        character_image_path: Optional[str] = None,
        auto_attach_intro: bool = False,
        intro_video_path: Optional[str] = None,
        intro_trigger_phrases: Optional[List[str]] = None,
        execution_mode: str = EXECUTION_MODE_LOCAL,
        tubedesk_api_key: str = "",
        cloud_url: Optional[str] = None,
        auto_upload_captions: bool = False,
        skip_ai: bool = False,
        byo_provider: str = "groq",
        thumbnail_mode: str = "browser",
        thumbnail_api_provider: str = "cloud",
        thumbnail_local_backend: str = "auto",
        video_language_mode: str = "auto_dynamic",
        pin_seo_language_to_dna: bool = False,
        deep_audio_analysis: bool = True,
        speech_audio_cleanup: bool = True,
        force_fresh_run: bool = False,
        run_config_snapshot: Optional[Dict[str, Any]] = None,
        dna_language: Optional[str] = None,
    ):
        super().__init__()
        self.video_queue = video_queue
        self.workflow_mode = workflow_mode
        self.whisper_model = whisper_model
        self.whisper_device = whisper_device
        self.whisper_compute_type = whisper_compute_type
        self.language_choice = language_choice
        self.groq_keys = list(groq_keys)
        self.groq_model = groq_model
        self.auto_bundle = auto_bundle
        self.auto_rename = auto_rename
        self.auto_export = auto_export
        self.auto_thumbnail = auto_thumbnail
        self.thumbnail_engine = thumbnail_engine
        self.show_browser = show_browser
        self.custom_instructions = custom_instructions
        self.character_image_path = character_image_path
        self.auto_attach_intro = auto_attach_intro
        self.intro_video_path = intro_video_path
        self.intro_trigger_phrases = list(intro_trigger_phrases) if intro_trigger_phrases is not None else None
        self.execution_mode = execution_mode or EXECUTION_MODE_LOCAL
        self.tubedesk_api_key = tubedesk_api_key or ""
        self.cloud_url = cloud_url
        self.auto_upload_captions = bool(auto_upload_captions)
        self.skip_ai = bool(skip_ai)
        self.byo_provider = byo_provider or "groq"
        self.thumbnail_mode = thumbnail_mode or "browser"
        self.thumbnail_api_provider = thumbnail_api_provider or "cloud"
        self.thumbnail_local_backend = thumbnail_local_backend or "auto"
        self.video_language_mode = video_language_mode or "auto_dynamic"
        self.pin_seo_language_to_dna = bool(pin_seo_language_to_dna)
        self.deep_audio_analysis = bool(deep_audio_analysis)
        self.speech_audio_cleanup = bool(speech_audio_cleanup)
        self.force_fresh_run = bool(force_fresh_run)
        self.dna_language = dna_language
        snap = dict(run_config_snapshot or {})
        snap.setdefault("execution_mode", self.execution_mode)
        snap.setdefault("whisper_model", self.whisper_model)
        snap.setdefault("whisper_device", self.whisper_device)
        snap.setdefault("whisper_compute_type", self.whisper_compute_type)
        snap.setdefault("byo_provider", self.byo_provider)
        snap.setdefault("groq_model", self.groq_model)
        snap.setdefault("thumbnail_mode", self.thumbnail_mode)
        snap.setdefault("thumbnail_api_provider", self.thumbnail_api_provider)
        snap.setdefault("thumbnail_local_backend", self.thumbnail_local_backend)
        self.run_config_snapshot = MappingProxyType(snap)
        self._is_cancelled = False
        self._last_cloud_error: Optional[Exception] = None
        self._active_transcriber: Optional[Any] = None

    def _unload_active_transcriber(self) -> None:
        t = getattr(self, "_active_transcriber", None)
        self._active_transcriber = None
        if t is not None:
            try:
                t.unload()
            except Exception:
                pass

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        try:
            self._run_queue_body()
        finally:
            self._unload_active_transcriber()
            self.queue_done_signal.emit()

    def _run_queue_body(self):
        total_videos = len(self.video_queue)
        if total_videos == 0:
            self.log_signal.emit("Queue is empty. No videos to process.", "warning")
            return

        self.log_signal.emit(f"🚀 Starting queue processing for {total_videos} video(s)...", "info")

        transcriber = None
        seo_gen = None

        if "Auto-Pilot" in str(self.workflow_mode or ""):
            self.log_signal.emit(
                "ℹ️ Safety lock: Queue processing saves local bundles only — review and upload from the Publish tab.",
                "info",
            )

        for idx, video in enumerate(self.video_queue):
            if self._is_cancelled:
                self.log_signal.emit("⏹️ Queue processing stopped by user.", "warning")
                break

            video_path = video["path"]
            file_name = video["name"]
            orig_idx = video.get("queue_index", idx)
            raw_title = Path(video_path).stem.replace("_", " ").replace("-", " ")

            from core.language_support import (
                get_channel_dna_language,
                normalize_language_code,
                resolve_transcription_language,
                should_retry_bengali_disambiguation,
            )

            explicit_lang = resolve_transcription_language(
                self.language_choice,
                video_language_mode=self.video_language_mode,
            )
            dna_lang = self.dna_language if self.dna_language is not None else get_channel_dna_language()
            lang_arg = explicit_lang
            prompt_arg = None

            if explicit_lang == "bn":
                prompt_arg = f"{DEFAULT_BANGLA_ENGLISH_PROMPT} Topic: {raw_title}."
            elif explicit_lang == "en":
                prompt_arg = f"Clear spoken tutorial or commentary. Topic: {raw_title}."
            elif explicit_lang is not None:
                prompt_arg = f"Clear spoken video. Topic: {raw_title}."

            self.log_signal.emit(f"\n==================================================", "info")
            self.log_signal.emit(f"📹 Processing [{idx+1}/{total_videos}]: {file_name}", "info")
            self.log_signal.emit(
                f"🌐 Transcription language: {explicit_lang or 'Auto-Detect (Dynamic)'}",
                "info",
            )
            self.progress_signal.emit((idx / total_videos), f"Processing {file_name}...")

            try:
                if self._is_cancelled:
                    self.log_signal.emit("⏹️ Processing cancelled by user.", "warning")
                    break

                import gc
                from core.audio_analyzer import (
                    analyze_audio,
                    build_whisper_initial_prompt,
                    cleanup_temp_audio,
                    prepare_clean_speech_audio,
                    segment_audio_topics,
                )
                from core.channel_dna import load_channel_dna
                from core.job_checkpoint import JobCheckpoint
                from core.long_video_pipeline import run_audio_seo_pipeline
                from core.transcriber import sanitize_transcript_segments

                checkpoint = JobCheckpoint(video_path)
                if self.force_fresh_run:
                    checkpoint.reset()

                t0 = time.time()
                cloud_mode = self.execution_mode == EXECUTION_MODE_CLOUD
                audio_analysis: Dict[str, Any] = {}
                topic_analysis: Dict[str, Any] = {}
                try:
                    dna_loaded = load_channel_dna()
                    dna_data = dna_loaded.get("dna") if isinstance(dna_loaded, dict) else {}
                except Exception:
                    dna_data = {}

                # Build concise Channel DNA + filename glossary prompt for Whisper (<=220 chars)
                glossary_prompt = build_whisper_initial_prompt(
                    file_name,
                    language=explicit_lang,
                    channel_dna=dna_data,
                )
                if glossary_prompt:
                    prompt_arg = glossary_prompt

                # 0. Local 0-credit Audio-Only Intelligence Analysis (-vn, resumable)
                if self.deep_audio_analysis:
                    if checkpoint.is_stage_done("audio_analyze"):
                        audio_analysis = checkpoint.get_stage_data("audio_analyze") or {}
                        self.log_signal.emit("⏭️ [Checkpoint] Reusing completed audio analysis.", "info")
                    else:
                        self.stage_signal.emit(orig_idx, "Analyzing audio…")
                        self.log_signal.emit("🔊 Analyzing silences, loudness & audio health (-vn, 0 AI credits)…", "info")
                        try:
                            cp_dir = checkpoint.path.parent / f"{checkpoint.path.stem}_assets"
                            audio_analysis = analyze_audio(video_path, cp_dir)
                            checkpoint.mark_stage_done("audio_analyze", audio_analysis)
                        except Exception as ana_err:
                            self.log_signal.emit(f"⚠️ Audio analysis notice: {ana_err}. Continuing normally.", "warning")
                            audio_analysis = {}

                # 1. Speech Cleanup + Transcription (Silero VAD + Glossary Prompt + resumable checkpoint)
                if checkpoint.is_stage_done("transcribe"):
                    transcript_result = checkpoint.get_stage_data("transcribe") or {}
                    detected_lang = normalize_language_code(transcript_result.get("language")) or explicit_lang
                    self.log_signal.emit("⏭️ [Checkpoint] Reusing completed transcription.", "info")
                else:
                    self.stage_signal.emit(orig_idx, "Cleaning & Transcribing (VAD)…")
                    if cloud_mode:
                        self.log_signal.emit("☁️ Cleaning speech & transcribing via TubeDesk Cloud…", "info")
                    else:
                        self.log_signal.emit(
                            f"🎙️ Cleaning speech & transcribing ({self.whisper_device.upper()} / {self.whisper_compute_type})...",
                            "info",
                        )

                    def _step_progress(pct, msg):
                        overall_pct = (idx / total_videos) + (pct / total_videos) * 0.5
                        self.progress_signal.emit(overall_pct, msg)
                        tag = "[Cloud]" if cloud_mode else "[Whisper]"
                        self.log_signal.emit(f"{tag} {msg}", "info")

                    def _live_stream(seg_idx, start_t, end_t, text):
                        preview = (text[:45] + "...") if len(text) > 45 else text
                        self.log_signal.emit(f"└─ Transcribing [{start_t}]: {preview}", "info")

                    clean_wav_path: Optional[str] = None
                    try:
                        transcribe_input = video_path
                        if self.speech_audio_cleanup:
                            try:
                                clean_wav_path = prepare_clean_speech_audio(
                                    video_path,
                                    enable_cleanup=True,
                                )
                                transcribe_input = clean_wav_path
                            except Exception as clean_err:
                                self.log_signal.emit(
                                    f"⚠️ Speech cleanup skipped ({clean_err}); using original media.",
                                    "warning",
                                )
                                clean_wav_path = None
                                transcribe_input = video_path

                        transcript_result, transcriber = transcribe_for_mode(
                            mode=self.execution_mode,
                            video_path=transcribe_input,
                            whisper_model=self.whisper_model,
                            whisper_device=self.whisper_device,
                            whisper_compute_type=self.whisper_compute_type,
                            language=lang_arg,
                            initial_prompt=prompt_arg,
                            tubedesk_api_key=self.tubedesk_api_key,
                            cloud_url=self.cloud_url,
                            progress_callback=_step_progress,
                            check_cancel=lambda: self._is_cancelled,
                            stream_callback=_live_stream if not cloud_mode else None,
                            transcriber=transcriber,
                            job_title=file_name,
                        )
                        self._active_transcriber = transcriber

                        detected_lang = normalize_language_code(transcript_result.get("language")) or explicit_lang

                        # Smart Bengali/Hindi Devanagari disambiguation guard (auto-detect only)
                        if explicit_lang is None and not checkpoint.is_stage_done("transcribe") and should_retry_bengali_disambiguation(
                            detected_lang,
                            str(transcript_result.get("text") or ""),
                            dna_lang,
                        ):
                            self.log_signal.emit(
                                "ℹ️ Detected Devanagari text matching phonetic Bangla on a Bengali channel — retrying once with Bengali (bn)...",
                                "info",
                            )
                            if cloud_mode:
                                self._emit_credits(transcript_result.get("credits_remaining"))
                            retry_res, transcriber = transcribe_for_mode(
                                mode=self.execution_mode,
                                video_path=transcribe_input,
                                whisper_model=self.whisper_model,
                                whisper_device=self.whisper_device,
                                whisper_compute_type=self.whisper_compute_type,
                                language="bn",
                                initial_prompt=f"{DEFAULT_BANGLA_ENGLISH_PROMPT} Topic: {raw_title}.",
                                tubedesk_api_key=self.tubedesk_api_key,
                                cloud_url=self.cloud_url,
                                progress_callback=_step_progress,
                                check_cancel=lambda: self._is_cancelled,
                                stream_callback=_live_stream if not cloud_mode else None,
                                transcriber=transcriber,
                            )
                            self._active_transcriber = transcriber
                            if retry_res and str(retry_res.get("text") or "").strip():
                                transcript_result = retry_res
                                detected_lang = "bn"
                    finally:
                        cleanup_temp_audio(clean_wav_path)

                # Lightweight hallucination sanitizer on Cloud transcripts as well
                if isinstance(transcript_result.get("segments"), list) and transcript_result["segments"]:
                    cleaned_segs, dropped = sanitize_transcript_segments(
                        transcript_result["segments"],
                        detected_lang or "auto",
                    )
                    if cleaned_segs:
                        transcript_result["segments"] = cleaned_segs
                        if dropped > 0:
                            transcript_result["text"] = " ".join(s["text"] for s in cleaned_segs)
                            transcript_result["timestamped_text"] = "\n".join(
                                f"[{s.get('timestamp') or '00:00'}] {s['text']}" for s in cleaned_segs
                            )

                transcript_result["detected_language"] = detected_lang or "auto"
                transcript_result["language"] = detected_lang or transcript_result.get("language") or "auto"
                self.log_signal.emit(
                    f"🌐 Detected video language: {detected_lang or 'auto'}",
                    "info",
                )
                seo_lang = dna_lang if (self.pin_seo_language_to_dna and dna_lang) else detected_lang

                t_dur = time.time() - t0
                if not checkpoint.is_stage_done("transcribe"):
                    checkpoint.mark_stage_done("transcribe", transcript_result)
                    self.log_signal.emit(f"✅ Transcription completed in {t_dur:.1f}s!", "success")
                    if cloud_mode:
                        self._emit_credits(transcript_result.get("credits_remaining"))
                        self.log_signal.emit(
                            format_cost_receipt(
                                job_title=file_name,
                                action="transcribe",
                                credits_charged=transcript_result.get("credits_charged"),
                                credits_remaining=transcript_result.get("credits_remaining"),
                            ),
                            "info",
                        )

                if self._is_cancelled:
                    break

                # 1.2. Post-transcript Prosody & Pure-Python TF-IDF Topic Segmentation
                if self.deep_audio_analysis:
                    if checkpoint.is_stage_done("topic_segment"):
                        topic_analysis = checkpoint.get_stage_data("topic_segment") or {}
                    else:
                        try:
                            meta_dur = float(((audio_analysis or {}).get("metadata") or {}).get("duration_sec") or 0.0)
                            topic_analysis = segment_audio_topics(
                                transcript_result.get("segments") or [],
                                (audio_analysis or {}).get("silences") or [],
                                duration_sec=max(meta_dur, float(transcript_result.get("duration") or 0.0)),
                                energy_peaks=(audio_analysis or {}).get("energy_peaks") or [],
                            )
                            checkpoint.mark_stage_done("topic_segment", topic_analysis)
                        except Exception as ts_err:
                            self.log_signal.emit(f"⚠️ Topic segmentation notice: {ts_err}", "warning")
                            topic_analysis = {}

                if self._is_cancelled:
                    break

                # 1.5. Automated Intro Merger (NVIDIA GPU NVENC Acceleration)
                if self.auto_attach_intro and self.intro_video_path and os.path.exists(self.intro_video_path):
                    self.log_signal.emit("🎬 [Intro Merger] Scanning first 300s of transcript for trigger phrase...", "info")
                    segments = transcript_result.get("segments", [])
                    split_t, matched_phrase, matched_seg = find_intro_split_point(
                        segments, trigger_phrases=self.intro_trigger_phrases
                    )

                    if matched_phrase:
                        self.log_signal.emit(
                            f"🎯 Trigger phrase '{matched_phrase}' found at {matched_seg.get('timestamp', '00:00')}! "
                            f"Splitting video at {split_t:.2f}s to insert intro...",
                            "success"
                        )
                    else:
                        self.log_signal.emit(
                            "ℹ️ No trigger phrase found in first 300s. Prepending intro at 00:00 (beginning)...",
                            "info"
                        )

                    def _intro_progress(pct, msg):
                        overall_pct = (idx / total_videos) + (0.50 / total_videos) + (pct * 0.15 / total_videos)
                        self.progress_signal.emit(overall_pct, msg)
                        self.log_signal.emit(f"[Intro Merger] {msg}", "info")

                    v_p = Path(video_path)
                    merged_dest = str(v_p.parent / f"{v_p.stem}_with_intro{v_p.suffix}")

                    merge_ok, merge_out, merge_info = merge_intro_with_video(
                        main_video_path=video_path,
                        intro_video_path=self.intro_video_path,
                        split_timestamp=split_t,
                        output_path=merged_dest,
                        use_nvenc=True,
                        progress_callback=_intro_progress
                    )

                    if merge_ok and os.path.exists(merge_out):
                        self.log_signal.emit(
                            f"⚡ Intro merged successfully! (Mode: {merge_info.get('mode')}, Encoder: {merge_info.get('encoder')})",
                            "success"
                        )
                        video_path = merge_out
                        file_name = Path(merge_out).name

                        # Sync transcript + audio intelligence timestamps with intro duration so chapters & viral clips match
                        intro_dur = merge_info.get("intro_duration", 0.0)
                        if intro_dur > 0:
                            transcript_result = adjust_transcript_timestamps_for_intro(
                                transcript_result, split_t, intro_dur
                            )
                            from core.long_video_pipeline import shift_audio_intelligence_for_intro

                            audio_analysis, topic_analysis = shift_audio_intelligence_for_intro(
                                audio_analysis, topic_analysis, split_t, intro_dur
                            )
                    else:
                        self.log_signal.emit(f"⚠️ Intro merge notice: {merge_out}. Continuing with original video.", "warning")

                if self._is_cancelled:
                    break

                # 2. AI SEO Generation (Single-pass or Long-Video Map-Reduce, resumable)
                if self.skip_ai and not cloud_mode:
                    seo_result = {
                        "title": raw_title,
                        "summary": "",
                        "description": "",
                        "tags": "",
                        "thumbnail_prompt": "",
                        "ai_skipped": True,
                    }
                    seo_title = raw_title
                    self.log_signal.emit(
                        "ℹ️ Captions ready · Click ✨ Optimize Video to generate AI SEO",
                        "info",
                    )
                elif checkpoint.is_stage_done("seo_mapreduce"):
                    seo_result = checkpoint.get_stage_data("seo_mapreduce") or {}
                    seo_title = seo_result.get("title", raw_title)
                    self.log_signal.emit("⏭️ [Checkpoint] Reusing completed SEO metadata.", "info")
                else:
                    self.stage_signal.emit(orig_idx, "Topic & SEO Map-Reduce…")
                    if cloud_mode:
                        self.log_signal.emit("🧠 Generating SEO via TubeDesk Cloud…", "info")
                    else:
                        self.log_signal.emit(f"🧠 Generating SEO ({self.byo_provider})...", "info")
                    self.progress_signal.emit((idx / total_videos) + (0.68 / total_videos), f"SEO Generation: {file_name}...")

                    def _seo_progress(pct, msg):
                        self.log_signal.emit(f"[SEO] {msg}", "info")

                    seo_result, seo_gen = run_audio_seo_pipeline(
                        mode=self.execution_mode,
                        filename=file_name,
                        transcript_result=transcript_result,
                        audio_analysis=audio_analysis or None,
                        topic_analysis=topic_analysis or None,
                        extra_instructions=self.custom_instructions,
                        groq_keys=self.groq_keys,
                        groq_model=self.groq_model,
                        byo_provider=self.byo_provider,
                        language=seo_lang,
                        tubedesk_api_key=self.tubedesk_api_key,
                        cloud_url=self.cloud_url,
                        seo_gen=seo_gen,
                        progress_callback=_seo_progress,
                        seo_caller_fn=generate_seo_for_mode,
                    )

                    checkpoint.mark_stage_done("seo_mapreduce", seo_result)
                    seo_title = seo_result.get("title", raw_title)
                    self.log_signal.emit(f"✨ SEO Title: {seo_title}", "success")
                    if cloud_mode:
                        self._emit_credits(seo_result.get("credits_remaining"))
                        self.log_signal.emit(
                            format_cost_receipt(
                                job_title=file_name,
                                action="seo",
                                credits_charged=seo_result.get("credits_charged"),
                                credits_remaining=seo_result.get("credits_remaining"),
                            ),
                            "info",
                        )

                # 3. File Organization & Renaming
                final_video_path = video_path
                target_folder = str(Path(video_path).parent)

                if self.auto_bundle:
                    self.log_signal.emit("📦 Organizing video into dedicated bundle folder...", "info")
                    bundle_res = organize_video_bundle(
                        video_path=video_path,
                        seo_title=seo_title,
                        seo_data=seo_result,
                        transcript_data=transcript_result,
                        auto_rename=self.auto_rename,
                        auto_export=self.auto_export
                    )
                    final_video_path = bundle_res["video_path"]
                    target_folder = bundle_res["bundle_folder"]
                    self.log_signal.emit(f"📁 Video Bundle organized at: {Path(target_folder).name}", "success")
                elif self.auto_export:
                    self.log_signal.emit("📝 Exporting metadata files...", "info")
                    export_seo_metadata(output_dir=target_folder, base_filename=Path(video_path).stem, seo_data=seo_result)

                caption_info = {}
                try:
                    from core.subtitle_exporter import write_caption_files

                    caption_info = write_caption_files(target_folder, transcript_result)
                    self.log_signal.emit(
                        f"📝 Captions saved: captions.srt / captions.vtt ({caption_info.get('language') or 'en'})",
                        "success",
                    )
                except Exception as cap_err:
                    self.log_signal.emit(f"⚠️ Caption export notice: {cap_err}", "warning")

                # 4. AI Thumbnail Generation (skipped gracefully when no AI key is configured)
                thumbnail_image_path = ""
                if self.auto_thumbnail and not (self.skip_ai and not cloud_mode):
                    prompt = seo_result.get("thumbnail_prompt", "")
                    if prompt:
                        self.stage_signal.emit(orig_idx, "Thumbnail…")
                        t_mode_norm = str(self.thumbnail_mode or "browser").strip().lower()
                        t_api_norm = str(self.thumbnail_api_provider or "cloud").strip().lower()
                        using_cloud_thumb = (t_mode_norm == "api" and t_api_norm in ("", "cloud"))
                        if t_mode_norm == "browser":
                            thumb_engine_label = f"{self.thumbnail_engine} (Visible Browser)"
                        elif using_cloud_thumb:
                            thumb_engine_label = "TubeDesk Cloud"
                        elif t_mode_norm == "local":
                            thumb_engine_label = f"Local Image Engine ({self.thumbnail_local_backend})"
                        else:
                            thumb_engine_label = f"Fast Image API ({t_api_norm})"
                        self.log_signal.emit(f"🎨 Generating AI Thumbnail via {thumb_engine_label}...", "info")
                        
                        def _thumb_progress(pct, msg):
                            sub_pct = (idx / total_videos) + 0.8 / total_videos + (pct * 0.2 / total_videos)
                            self.progress_signal.emit(sub_pct, msg)
                            self.log_signal.emit(f"[Thumbnail] {msg}", "info")

                        thumb_dest = str(Path(target_folder) / f"{Path(final_video_path).stem}_thumbnail.jpg")

                        self._last_cloud_error = None
                        try:
                            thumb_ok, thumb_msg = generate_thumbnail_for_mode(
                                mode=self.execution_mode,
                                seo_title=seo_title,
                                thumbnail_prompt=prompt,
                                output_path=thumb_dest,
                                engine_choice=self.thumbnail_engine,
                                headless=not self.show_browser,
                                character_image_path=self.character_image_path,
                                tubedesk_api_key=self.tubedesk_api_key,
                                cloud_url=self.cloud_url,
                                thumbnail_mode=t_mode_norm,
                                thumbnail_api_provider=t_api_norm,
                                thumbnail_local_backend=self.thumbnail_local_backend,
                                progress_callback=_thumb_progress,
                            )
                        except CloudAPIError as cloud_thumb_err:
                            self._last_cloud_error = cloud_thumb_err
                            thumb_ok, thumb_msg = False, str(cloud_thumb_err)

                        if thumb_ok and os.path.exists(thumb_dest) and os.path.getsize(thumb_dest) > 1000:
                            thumbnail_image_path = thumb_dest
                            size_kb = os.path.getsize(thumb_dest) // 1024
                            self.log_signal.emit(f"🖼️ Thumbnail saved: {Path(thumb_dest).name} ({size_kb} KB)", "success")
                            if using_cloud_thumb:
                                receipt = getattr(generate_thumbnail_for_mode, "last_receipt", None) or {}
                                self._emit_credits(receipt.get("credits_remaining"))
                                self.log_signal.emit(
                                    format_cost_receipt(
                                        job_title=file_name,
                                        action="thumbnail",
                                        credits_charged=receipt.get("credits_charged"),
                                        credits_remaining=receipt.get("credits_remaining"),
                                    ),
                                    "info",
                                )
                        else:
                            # Cloud API & explicit Browser mode must NEVER silently swap in Pollinations.
                            if using_cloud_thumb:
                                if self._last_cloud_error and getattr(
                                    self._last_cloud_error, "status_code", 0
                                ) in (401, 402, 429):
                                    raise self._last_cloud_error
                                self.log_signal.emit(
                                    f"⚠️ TubeDesk Cloud thumbnail failed: {thumb_msg}. "
                                    "Skipped watermarked fallback — retry or switch thumbnail engine in Settings.",
                                    "warning",
                                )
                            elif t_mode_norm == "browser":
                                self.log_signal.emit(
                                    f"⚠️ Browser thumbnail failed: {thumb_msg}",
                                    "warning",
                                )
                            else:
                                self.log_signal.emit(
                                    f"⚠️ Primary thumbnail attempt ended ({thumb_msg}). Running fallback generator...",
                                    "warning",
                                )
                                fb_ok, fb_path = generate_pollinations_thumbnail(
                                    prompt=prompt,
                                    output_path=thumb_dest,
                                    timeout=45,
                                    progress_callback=_thumb_progress,
                                    fallback_title=seo_title or prompt,
                                    character_image_path=self.character_image_path,
                                )
                                if fb_ok and os.path.exists(thumb_dest) and os.path.getsize(thumb_dest) > 1000:
                                    thumbnail_image_path = thumb_dest
                                    size_kb = os.path.getsize(thumb_dest) // 1024
                                    self.log_signal.emit(
                                        f"🖼️ Fallback Thumbnail successfully saved: {Path(thumb_dest).name} ({size_kb} KB)",
                                        "success",
                                    )
                                else:
                                    self.log_signal.emit(
                                        "🎨 Generating high-definition branded thumbnail locally...",
                                        "info",
                                    )
                                    loc_ok, loc_path = generate_branded_fallback_thumbnail(
                                        title=seo_title or prompt,
                                        output_path=thumb_dest,
                                        character_image_path=self.character_image_path,
                                    )
                                    if loc_ok and os.path.exists(thumb_dest) and os.path.getsize(thumb_dest) > 1000:
                                        thumbnail_image_path = thumb_dest
                                        size_kb = os.path.getsize(thumb_dest) // 1024
                                        self.log_signal.emit(
                                            f"🖼️ Branded Fallback Thumbnail saved: {Path(thumb_dest).name} ({size_kb} KB)",
                                            "success",
                                        )
                                    else:
                                        self.log_signal.emit(
                                            f"⚠️ Thumbnail generation notice: {loc_path or fb_path or thumb_msg}",
                                            "warning",
                                        )

                # Safety lock: ProcessingWorker MUST NEVER upload to YouTube automatically.
                # Creators explicitly review and upload from the Publish tab with ConfirmUploadDialog.
                seo_notice = (
                    "Captions ready · Click ✨ Optimize Video to generate AI SEO"
                    if self.skip_ai and not cloud_mode
                    else ""
                )
                if target_folder and os.path.isdir(target_folder):
                    if audio_analysis:
                        try:
                            merged_audio = dict(audio_analysis)
                            if topic_analysis:
                                merged_audio["avg_wpm"] = topic_analysis.get("avg_wpm")
                                merged_audio["topic_boundaries"] = topic_analysis.get("topic_boundaries")
                                merged_audio["pacing_summary"] = topic_analysis.get("pacing_summary")
                                if topic_analysis.get("energy_peaks"):
                                    merged_audio["energy_peaks"] = topic_analysis.get("energy_peaks")
                            (Path(target_folder) / "audio_analysis.json").write_text(
                                json.dumps(merged_audio, indent=2, ensure_ascii=False),
                                encoding="utf-8",
                            )
                        except Exception:
                            pass
                    try:
                        checkpoint.mark_stage_done("done", {"bundle_folder": target_folder})
                        checkpoint.sync_to_bundle(target_folder)
                    except Exception:
                        pass

                result_payload = {
                    "video_index": orig_idx,
                    "original_path": video_path,
                    "final_video_path": final_video_path,
                    "bundle_folder": target_folder,
                    "filename": file_name,
                    "transcript": transcript_result,
                    "seo": seo_result,
                    "seo_notice": seo_notice,
                    "thumbnail_image": thumbnail_image_path,
                    "audio_analysis": audio_analysis,
                    "topic_analysis": topic_analysis,
                    "title_variants": seo_result.get("title_variants") or [],
                    "viral_clips": seo_result.get("viral_clips") or [],
                    "captions_srt": caption_info.get("srt") or "",
                    "captions_vtt": caption_info.get("vtt") or "",
                    "caption_language": caption_info.get("language") or "en",
                    "status": "Captions ready" if seo_notice else "Success",
                }

                self.stage_signal.emit(orig_idx, "Done")
                self.video_done_signal.emit(result_payload)
                gc.collect()

            except CloudAPIError as e:
                self._last_cloud_error = e
                err_msg = str(e)
                self.log_signal.emit(f"❌ Cloud error on '{file_name}': {err_msg}", "error")
                # Emit to GUI thread — dialogs must not be constructed inside this QThread
                self.cloud_error_signal.emit(int(e.status_code or 0), err_msg)
                self.error_signal.emit(file_name, f"CLOUD:{e.status_code}:{err_msg}")
                payload = {
                    "video_index": orig_idx,
                    "original_path": video_path,
                    "final_video_path": video_path,
                    "bundle_folder": str(Path(video_path).parent),
                    "filename": file_name,
                    "transcript": {},
                    "seo": {},
                    "status": f"Failed: {err_msg}",
                }
                self.video_done_signal.emit(payload)
            except Exception as e:
                err_msg = str(e)
                self.log_signal.emit(f"❌ Error processing '{file_name}': {err_msg}", "error")
                self.error_signal.emit(file_name, err_msg)
                payload = {
                    "video_index": orig_idx,
                    "original_path": video_path,
                    "final_video_path": video_path,
                    "bundle_folder": str(Path(video_path).parent),
                    "filename": file_name,
                    "transcript": {},
                    "seo": {},
                    "status": f"Failed: {err_msg}"
                }
                self.video_done_signal.emit(payload)

        self._unload_active_transcriber()
        self.progress_signal.emit(1.0, "Queue processing finished.")
        self.log_signal.emit("🎉 Processing cycle finished.", "info")


class YouTubeAuthWorker(QThread):
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, uploader: YouTubeUploader, secrets_path: Optional[str] = None):
        super().__init__()
        self.uploader = uploader
        self.secrets_path = secrets_path

    def run(self):
        ok, msg = self.uploader.authenticate(manual_secrets_path=self.secrets_path, silent_only=False)
        self.finished_signal.emit(ok, msg)


class PublishPackWorker(QThread):
    progress_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, items: List[Dict[str, Any]], auto_fix_chapters: bool = False):
        super().__init__()
        self.items = items
        self.auto_fix_chapters = auto_fix_chapters

    def run(self):
        from core.publish_pack import export_publish_pack

        folders = []
        try:
            for item in self.items:
                result = export_publish_pack(
                    item,
                    auto_fix_chapters=self.auto_fix_chapters,
                    progress=lambda msg: self.progress_signal.emit(msg),
                )
                folders.append(result.get("folder") or "")
            self.finished_signal.emit(True, "\n".join(folders) or "Publish Pack exported.")
        except Exception as exc:
            self.finished_signal.emit(False, str(exc))


class YouTubeUploadWorker(QThread):
    progress_signal = pyqtSignal(float, str)
    log_signal = pyqtSignal(str, str)
    item_done_signal = pyqtSignal(int, dict)
    queue_done_signal = pyqtSignal()
    error_signal = pyqtSignal(str, str)

    def __init__(
        self,
        upload_queue: List[Dict[str, Any]],
        *,
        user_confirmed: bool = False,
        trigger_source: str = "",
    ):
        super().__init__()
        self.upload_queue = upload_queue
        self.user_confirmed = bool(user_confirmed)
        self.trigger_source = str(trigger_source or "").strip()
        self._is_cancelled = False
        self.uploader = YouTubeUploader()

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        total = len(self.upload_queue)
        if total == 0:
            self.log_signal.emit("No items in YouTube upload queue.", "warning")
            return
        if not self.user_confirmed:
            self.log_signal.emit(
                "🚫 Upload blocked: explicit user confirmation is required before uploading to YouTube.",
                "error",
            )
            return

        src_label = self.trigger_source or "unknown_confirmed_source"
        self.log_signal.emit(
            f"🚀 Initiating confirmed YouTube batch upload for {total} video(s) (trigger: {src_label})...",
            "info",
        )

        for idx, item in enumerate(self.upload_queue):
            if self._is_cancelled:
                self.log_signal.emit("⏹️ YouTube upload stopped by user.", "warning")
                break

            video_path = item["video_path"]
            title = item["title"]
            desc = item.get("description", "")
            tags = item.get("tags", "")
            privacy = item.get("privacy", "private")
            publish_iso = item.get("publish_at_iso", None)
            thumb_path = item.get("thumbnail_path", "")

            self.log_signal.emit(f"\n▶️ Uploading [{idx+1}/{total}]: {title}", "info")
            
            def _chunk_cb(pct, msg):
                overall = (idx / total) + (pct / total)
                self.progress_signal.emit(overall, msg)

            try:
                res = self.uploader.upload_video(
                    video_path=video_path,
                    title=title,
                    description=desc,
                    tags=tags,
                    privacy_status=privacy,
                    publish_at_iso=publish_iso,
                    thumbnail_path=thumb_path,
                    playlist_id=item.get("playlist_id", None),
                    progress_callback=_chunk_cb,
                    check_cancel=lambda: self._is_cancelled,
                    made_for_kids=bool(item.get("made_for_kids")),
                    contains_synthetic_media=bool(item.get("contains_synthetic_media")),
                    captions_path=item.get("captions_srt") or "",
                    caption_language=item.get("caption_language") or "",
                    upload_captions=bool(item.get("upload_captions")),
                    user_confirmed=self.user_confirmed,
                )
                pl_id = item.get("playlist_id")
                pl_msg = ""
                if pl_id:
                    if res.get("playlist_added"):
                        pl_msg = " [📁 Added to Playlist]"
                    else:
                        pl_err = res.get("playlist_error", "Scope / Permissions error")
                        pl_msg = f" [⚠️ Playlist Failed: {pl_err[:60]}]"
                self.log_signal.emit(f"✅ Upload Complete{pl_msg}: {res['video_url']}", "success" if (res.get("playlist_added") or not pl_id) else "warning")
                self.item_done_signal.emit(idx, res)
            except InterruptedError:
                self.log_signal.emit(f"⏹️ Cancelled upload of '{title}'", "warning")
                break
            except Exception as e:
                err_str = str(e)
                self.log_signal.emit(f"❌ Upload Failed for '{title}': {err_str}", "error")
                self.error_signal.emit(title, err_str)
                self.item_done_signal.emit(idx, {"success": False, "error": err_str})

        self.progress_signal.emit(1.0, "YouTube Upload Cycle Finished.")
        self.queue_done_signal.emit()


# ==============================================================================
# SMART RECURRING AUTO-SCHEDULER DIALOG
# ==============================================================================

class SmartAutoSchedulerDialog(QDialog):
    """
    Ultra-modern, intelligent modal dialog for automating batch YouTube video release schedules.
    Calculates recurring weekly release slots (e.g. Every Friday, Weekend 2x, Mon-Wed-Fri, Custom),
    fixed day intervals, prime-time upload time alignment, and provides live sequence preview.
    """
    def __init__(self, parent=None, video_count: int = 0):
        super().__init__(parent)
        self.setWindowTitle("Smart Recurring YouTube Auto-Scheduler")
        self.resize(590, 680)
        self.video_count = video_count
        self.generated_schedules: List[datetime] = []
        from ui.theme import apply_windows_titlebar, style_dialog

        self._dialog_theme = style_dialog(self, parent)
        self._apply_titlebar = apply_windows_titlebar
        self._init_ui()
        self._update_preview()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_titlebar(self, self._dialog_theme != "light")

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        # 1. Header Card
        header = QLabel(f"Batch Auto-Scheduler ({self.video_count} Video{'s' if self.video_count != 1 else ''} in Queue)")
        header.setStyleSheet("font-size: 16px; font-weight: 700; color: #1473e6;")
        layout.addWidget(header)

        sub = QLabel("Automatically calculate and distribute recurring release dates and prime-time upload slots across your queue.")
        sub.setWordWrap(True)
        sub.setObjectName("statusLabel")
        layout.addWidget(sub)

        # 2. Preset Quick-Select Toolbar
        preset_group = QGroupBox("Quick Schedule Presets")
        preset_layout = QHBoxLayout(preset_group)
        preset_layout.setSpacing(6)

        btn_preset_fri = QPushButton("Every Friday")
        btn_preset_fri.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_preset_fri.clicked.connect(lambda: self._apply_preset("fri"))
        preset_layout.addWidget(btn_preset_fri)

        btn_preset_wknd = QPushButton("Fri && Sat (Weekend)")
        btn_preset_wknd.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_preset_wknd.clicked.connect(lambda: self._apply_preset("weekend"))
        preset_layout.addWidget(btn_preset_wknd)

        btn_preset_mwf = QPushButton("Mon-Wed-Fri (3x)")
        btn_preset_mwf.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_preset_mwf.clicked.connect(lambda: self._apply_preset("mwf"))
        preset_layout.addWidget(btn_preset_mwf)

        btn_preset_daily = QPushButton("Daily Uploads")
        btn_preset_daily.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_preset_daily.clicked.connect(lambda: self._apply_preset("daily"))
        preset_layout.addWidget(btn_preset_daily)

        layout.addWidget(preset_group)

        # 3. Mode Selection
        mode_group = QGroupBox("Schedule Pattern && Days")
        mode_layout = QVBoxLayout(mode_group)
        mode_layout.setSpacing(10)

        self.radio_weekdays = QRadioButton("Weekly Recurring Days (e.g. Every Friday, Saturday, etc.)")
        self.radio_weekdays.setChecked(True)
        self.radio_weekdays.toggled.connect(self._on_mode_toggled)
        mode_layout.addWidget(self.radio_weekdays)

        # Days of the week checkboxes container
        self.days_widget = QWidget()
        days_layout = QHBoxLayout(self.days_widget)
        days_layout.setContentsMargins(15, 0, 0, 0)
        days_layout.setSpacing(6)
        self.day_checkboxes = {}
        day_names = [("Mon", 0), ("Tue", 1), ("Wed", 2), ("Thu", 3), ("Fri", 4), ("Sat", 5), ("Sun", 6)]
        for label, day_idx in day_names:
            chk = QCheckBox(label)
            chk.setCursor(Qt.CursorShape.PointingHandCursor)
            if day_idx == 4:  # Friday default
                chk.setChecked(True)
            chk.stateChanged.connect(self._update_preview)
            self.day_checkboxes[day_idx] = chk
            days_layout.addWidget(chk)
        mode_layout.addWidget(self.days_widget)

        # Interval mode radio
        interval_row = QHBoxLayout()
        self.radio_interval = QRadioButton("Fixed Interval:")
        self.radio_interval.toggled.connect(self._on_mode_toggled)
        interval_row.addWidget(self.radio_interval)

        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(1, 90)
        self.spin_interval.setValue(2)
        self.spin_interval.setSuffix(" Day(s)")
        self.spin_interval.setEnabled(False)
        self.spin_interval.valueChanged.connect(self._update_preview)
        interval_row.addWidget(self.spin_interval)
        interval_row.addStretch()

        mode_layout.addLayout(interval_row)
        layout.addWidget(mode_group)

        # 4. Start Date & Upload Time Configuration
        timing_group = QGroupBox("Starting Date && Prime-Time Upload Slot")
        timing_layout = QGridLayout(timing_group)
        timing_layout.setHorizontalSpacing(14)
        timing_layout.setVerticalSpacing(10)

        timing_layout.addWidget(QLabel("Starting Date:"), 0, 0)
        self.dt_start_date = QDateEdit()
        self.dt_start_date.setCalendarPopup(True)
        self.dt_start_date.setDisplayFormat("yyyy-MM-dd (dddd)")
        now_dt = datetime.now()
        self.dt_start_date.setDate(QDate(now_dt.year, now_dt.month, now_dt.day))
        self.dt_start_date.dateChanged.connect(self._update_preview)
        timing_layout.addWidget(self.dt_start_date, 0, 1)

        timing_layout.addWidget(QLabel("Upload Time (12h AM/PM):"), 1, 0)
        self.time_picker = QTimeEdit()
        self.time_picker.setDisplayFormat("hh:mm AP")
        self.time_picker.setTime(QTime(20, 0))  # Default 08:00 PM
        self.time_picker.timeChanged.connect(self._update_preview)
        timing_layout.addWidget(self.time_picker, 1, 1)

        layout.addWidget(timing_group)

        # 5. Live Schedule Preview Card
        preview_group = QGroupBox("Live Schedule Preview")
        preview_layout = QVBoxLayout(preview_group)
        self.txt_preview = QTextEdit()
        self.txt_preview.setReadOnly(True)
        self.txt_preview.setFixedHeight(140)
        self.txt_preview.setStyleSheet("font-family: 'Consolas', monospace; font-size: 12px; background: #0f172a; color: #38bdf8;")
        preview_layout.addWidget(self.txt_preview)
        layout.addWidget(preview_group)

        # 6. Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancel)

        self.btn_apply = QPushButton(f"⚡ Apply Schedule to All {self.video_count} Video(s)")
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.setStyleSheet("background: #4f46e5; color: white; font-weight: 700; padding: 8px 16px;")
        self.btn_apply.clicked.connect(self.accept)
        btn_layout.addWidget(self.btn_apply)

        layout.addLayout(btn_layout)

    def _on_mode_toggled(self):
        is_weekdays = self.radio_weekdays.isChecked()
        self.days_widget.setEnabled(is_weekdays)
        self.spin_interval.setEnabled(not is_weekdays)
        self._update_preview()

    def _apply_preset(self, preset: str):
        self.radio_weekdays.setChecked(True)
        for chk in self.day_checkboxes.values():
            chk.blockSignals(True)
            chk.setChecked(False)

        if preset == "fri":
            self.day_checkboxes[4].setChecked(True) # Friday
        elif preset == "weekend":
            self.day_checkboxes[4].setChecked(True) # Friday
            self.day_checkboxes[5].setChecked(True) # Saturday
        elif preset == "mwf":
            self.day_checkboxes[0].setChecked(True) # Mon
            self.day_checkboxes[2].setChecked(True) # Wed
            self.day_checkboxes[4].setChecked(True) # Fri
        elif preset == "daily":
            for chk in self.day_checkboxes.values():
                chk.setChecked(True)

        for chk in self.day_checkboxes.values():
            chk.blockSignals(False)

        self._update_preview()

    def _update_preview(self):
        mode = "weekdays" if self.radio_weekdays.isChecked() else "interval"
        selected_days = [idx for idx, chk in self.day_checkboxes.items() if chk.isChecked()]
        q_date = self.dt_start_date.date()
        q_time = self.time_picker.time()
        start_d = datetime(q_date.year(), q_date.month(), q_date.day()).date()
        upload_t = datetime(2000, 1, 1, q_time.hour(), q_time.minute()).time()

        count = max(1, self.video_count)
        self.generated_schedules = generate_recurring_schedule(
            start_date=start_d,
            upload_time=upload_t,
            selected_weekdays=selected_days,
            video_count=count,
            interval_days=self.spin_interval.value(),
            mode=mode
        )

        lines = []
        for i, dt in enumerate(self.generated_schedules[:20]):
            lines.append(f"🎬 Video #{i+1:02d}: {dt.strftime('%A, %b %d, %Y at %I:%M %p')}")

        if len(self.generated_schedules) > 20:
            lines.append(f"... and {len(self.generated_schedules) - 20} more video(s)")

        if self.generated_schedules:
            span_days = (self.generated_schedules[-1].date() - self.generated_schedules[0].date()).days
            lines.append(f"\n📊 Total Span: {len(self.generated_schedules)} video(s) spanning {span_days} days (Ends {self.generated_schedules[-1].strftime('%a, %b %d, %Y')})")

        self.txt_preview.setPlainText("\n".join(lines))


# ==============================================================================
# MAIN DESKTOP APPLICATION WINDOW (RESPONSIVE & DYNAMIC FLUID LAYOUT)
# ==============================================================================


class DesktopMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TubeDesk — YouTube Automation")
        from PyQt6.QtGui import QIcon
        from config import APP_ICON_FILE

        if APP_ICON_FILE.exists():
            self.setWindowIcon(QIcon(str(APP_ICON_FILE)))
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        self.setAcceptDrops(True)

        self.video_queue: List[Dict[str, Any]] = []
        self.processed_results: Dict[int, Dict[str, Any]] = {}
        self.youtube_upload_items: List[Dict[str, Any]] = []
        self.channel_playlists: List[Dict[str, Any]] = []
        self.worker: Optional[ProcessingWorker] = None
        self.upload_worker: Optional[YouTubeUploadWorker] = None
        self.portal_process: Optional[Any] = None
        self.current_theme = "dark"
        self.active_workspace = "queue"

        from core.channel_dna import load_channel_dna
        from core.channel_workspace import ensure_channel_workspaces, find_workspace_character

        ensure_channel_workspaces()
        self.youtube_uploader = YouTubeUploader()
        self.character_image_path = find_workspace_character() or _find_character_image()
        _dna_info = load_channel_dna()
        if _dna_info.get("has_explicit_intro"):
            self.intro_video_path = str(_dna_info.get("intro_path") or "")
        else:
            workspace_intro = str(_dna_info.get("intro_path") or "")
            self.intro_video_path = workspace_intro or (
                DEFAULT_INTRO_PATH if (DEFAULT_INTRO_PATH and os.path.exists(DEFAULT_INTRO_PATH)) else ""
            )
        self.auto_attach_intro = bool(_dna_info.get("auto_attach_intro", DEFAULT_AUTO_ATTACH_INTRO))
        self._cloud_account_status = None
        self._cloud_offline = False
        self._processing_locked = False
        self._last_progress_ui_ts = 0.0
        self._last_progress_ui_pct = -1
        self.pack_worker: Optional[PublishPackWorker] = None

        self._init_ui()
        self._apply_theme("dark")
        self._switch_workspace("queue")

        self._stats_worker = None
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self._poll_system_stats)
        self.monitor_timer.start(5000)
        self._poll_system_stats()

        QTimer.singleShot(600, self._check_youtube_status)
        self._apply_saved_whisper_settings()
        self._wire_whisper_persist()

    def _apply_theme(self, theme_name: str):
        self.current_theme = theme_name
        try:
            save_user_settings(ui_theme="light" if theme_name == "light" else "dark")
        except Exception:
            pass
        self.setStyleSheet(stylesheet_for(theme_name))
        from ui.shell import refresh_shell_icons
        from ui.theme import apply_windows_titlebar

        apply_windows_titlebar(self, theme_name != "light")
        if hasattr(self, "btn_theme"):
            self.btn_theme.setText("Light" if theme_name == "dark" else "Dark")
        if hasattr(self, "nav_buttons") and hasattr(self, "_top_bar_refs"):
            refresh_shell_icons(
                self.nav_buttons,
                self._top_bar_refs,
                theme_name,
                getattr(self, "active_workspace", "queue"),
            )
        empty = getattr(self, "queue_empty_state", None)
        if empty is not None and hasattr(empty, "apply_theme"):
            empty.apply_theme(theme_name)
        ub = getattr(self, "update_banner", None)
        if ub is not None:
            ub.apply_theme(theme_name)

    def _toggle_theme(self):
        self._apply_theme("light" if self.current_theme == "dark" else "dark")

    def _switch_workspace(self, workspace_id: str):
        mapping = {
            "queue": 0,
            "seo": 1,
            "publish": 2,
            "models": 3,
            "insights": 4,
            "settings": 5,
        }
        if workspace_id not in mapping:
            return
        self.active_workspace = workspace_id
        self.workspace_stack.setCurrentIndex(mapping[workspace_id])
        if workspace_id == "queue":
            self._refresh_empty_state_checklist()
        elif workspace_id == "seo":
            self._refresh_cloud_skills_panel()
        elif workspace_id == "models" and hasattr(self, "models_hub"):
            self.models_hub.refresh_all()
        elif workspace_id == "settings":
            from core.channel_workspace import read_active_channel_id

            active_cid = read_active_channel_id()
            dna_w = getattr(self, "channel_dna_widget", None)
            if dna_w is not None and not dna_w.is_optimizing():
                dna_w.reload_from_workspace()
                if getattr(dna_w, "_active_channel_id", "") != active_cid or hasattr(self, "_refresh_channel_chip"):
                    self._refresh_channel_chip()
            t_card = getattr(self, "thumbnail_engine_card", None)
            if t_card is not None and hasattr(t_card, "refresh_session_badges"):
                t_card.refresh_session_badges()
            stabs = getattr(self, "settings_tabs", None)
            if stabs is not None and stabs.currentIndex() == 1 and hasattr(self, "account_plan_card"):
                self.account_plan_card.maybe_refresh_on_settings_open()
        set_nav_active(self.nav_buttons, workspace_id, theme_name=getattr(self, "current_theme", "dark"))
        self._sync_monitor_timer_interval()
        titles = {ws_id: label for ws_id, label, _ in WORKSPACES}
        if hasattr(self, "lbl_workspace_title"):
            self.lbl_workspace_title.setText(titles.get(workspace_id, workspace_id.title()))
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() != "offscreen":
            try:
                from core.telemetry import track_event

                track_event("tab_viewed", tab=workspace_id)
            except Exception:
                pass
        # Keep legacy tabs index in sync for any leftover references
        if hasattr(self, "tabs") and workspace_id in ("queue", "seo", "publish"):
            self.tabs.setCurrentIndex({"queue": 0, "seo": 1, "publish": 2}[workspace_id])

    def _init_ui(self):
        main_widget = QWidget()
        main_widget.setObjectName("centralWidget")
        self.setCentralWidget(main_widget)

        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        top_bar, top_refs = build_top_bar(
            on_theme=self._toggle_theme,
            on_connect=self._authenticate_youtube,
            on_portal=self._open_ai_portal,
            on_help=self._show_instructions,
            on_add_channel=self._add_youtube_channel,
            on_ai_status=self._open_ai_connect_dialog,
            on_channel_menu=self._show_channel_menu,
            on_feedback=self._open_feedback_dialog,
        )
        self._top_bar_refs = top_refs
        self.lbl_workspace_title = top_refs["workspace_title"]
        self.btn_ai_status = top_refs.get("btn_ai_status")
        self.btn_channel_switcher = top_refs.get("btn_channel_switcher")
        self.channel_chip = top_refs["channel_chip"]
        self.lbl_channel_chip = top_refs["channel_label"]
        self.btn_connect_top = top_refs["btn_connect"]
        self.btn_add_channel = top_refs.get("btn_add_channel")
        self.btn_theme = top_refs["btn_theme"]
        self.btn_portal = top_refs["btn_portal"]
        # Compatibility aliases used by auth handlers
        self.btn_auth_yt_top = self.btn_connect_top
        main_layout.addWidget(top_bar)

        from ui.update_dialog import UpdateBanner

        self.update_banner = UpdateBanner(self)
        self.update_banner.install_requested.connect(self._open_update_dialog)
        self.update_banner.skip_requested.connect(self._skip_update_version)
        main_layout.addWidget(self.update_banner)
        self._update_check_worker = None
        self._manual_update_check = False

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        nav_rail, self.nav_buttons = build_nav_rail(self._switch_workspace)
        body_layout.addWidget(nav_rail)

        self.workspace_stack = QStackedWidget()
        # Hidden tab widget kept for any legacy setCurrentIndex calls
        self.tabs = QTabWidget()
        self.tabs.setVisible(False)

        from ui.models_hub_view import ModelsHubView

        queue_page = build_queue_workspace(self)
        seo_page = build_seo_workspace(self)
        publish_page = build_publish_workspace(self)
        self.models_hub = ModelsHubView(self)
        insights_page = build_insights_workspace(self)
        settings_page = build_settings_workspace(self)

        self.workspace_stack.addWidget(queue_page)
        self.workspace_stack.addWidget(seo_page)
        self.workspace_stack.addWidget(publish_page)
        self.workspace_stack.addWidget(self.models_hub)
        self.workspace_stack.addWidget(insights_page)
        self.workspace_stack.addWidget(settings_page)

        # Legacy tab indices (unused visually)
        self.tabs.addTab(QWidget(), "Queue")
        self.tabs.addTab(QWidget(), "SEO")
        self.tabs.addTab(QWidget(), "Publish")

        body_layout.addWidget(self.workspace_stack, 1)
        main_layout.addWidget(body, 1)

        status_bar, status_refs = build_status_bar()
        self.lbl_status_job = status_refs["job"]
        self.lbl_status_queue = status_refs["queue"]
        self.lbl_status_cloud = status_refs.get("cloud")
        self.sys_status_lbl = status_refs["meter"]
        if self.lbl_status_cloud is not None:
            self.lbl_status_cloud.clicked.connect(self._on_status_ai_clicked)
        main_layout.addWidget(status_bar)

        self._log("TubeDesk ready. Add videos or drop a folder into Queue to begin.", "info")
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() != "offscreen":
            try:
                from core.telemetry import track_event

                track_event("app_started")
            except Exception:
                pass
        QTimer.singleShot(400, self._refresh_insights_ui)
        QTimer.singleShot(500, self._refresh_ai_status_ui)
        QTimer.singleShot(800, self._refresh_cloud_status_bar)
        QTimer.singleShot(4000, self._schedule_startup_update_check)
        stabs = getattr(self, "settings_tabs", None)
        if stabs is not None and hasattr(self, "account_plan_card"):
            stabs.currentChanged.connect(
                lambda tab_idx: self.account_plan_card.maybe_refresh_on_settings_open() if tab_idx == 1 else None
            )
        if hasattr(self, "account_plan_card"):
            self.account_plan_card.start_auto_refresh()

    def _schedule_startup_update_check(self):
        """Quietly check for updates 4s after launch (skipped in offscreen/CI/self-check)."""
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
            return
        if os.environ.get("TUBEDESK_SKIP_WIZARD", "").strip() == "1":
            return
        self._start_update_check(ignore_skipped=False, manual=False)

    def _check_for_updates_manual(self):
        btn = getattr(self, "btn_check_updates", None)
        lbl = getattr(self, "lbl_update_status", None)
        if btn is not None:
            btn.setEnabled(False)
        if lbl is not None:
            lbl.setText("Checking for updates…")
        self._start_update_check(ignore_skipped=True, manual=True)

    def _start_update_check(self, *, ignore_skipped: bool, manual: bool):
        existing = getattr(self, "_update_check_worker", None)
        if existing is not None and existing.isRunning():
            return
        from ui.update_dialog import UpdateCheckWorker

        self._manual_update_check = manual
        worker = UpdateCheckWorker(
            ignore_skipped=ignore_skipped,
            bust_cache=manual,
            parent=self,
        )
        worker.check_summary.connect(self._on_update_check_summary)
        worker.result_ready.connect(self._on_update_check_result)
        self._update_check_worker = worker
        worker.start()

    def _on_update_check_summary(self, summary: dict):
        curr = str((summary or {}).get("current") or "")
        latest = str((summary or {}).get("latest") or curr)
        source = str((summary or {}).get("source") or "none")
        status = str((summary or {}).get("status") or "unknown")
        if hasattr(self, "_log"):
            if status == "update_available":
                self._log(
                    f"Update available: TubeDesk v{latest} (current v{curr}, source={source})",
                    "info",
                )
            elif status == "offline":
                self._log(
                    f"Update check: offline/unreachable (current v{curr})",
                    "info",
                )
            else:
                self._log(
                    f"Update check: current v{curr}, latest v{latest} (source={source}, status={status})",
                    "info",
                )

    def _on_update_check_result(self, info):
        manual = bool(getattr(self, "_manual_update_check", False))
        self._manual_update_check = False
        btn = getattr(self, "btn_check_updates", None)
        lbl = getattr(self, "lbl_update_status", None)
        if btn is not None:
            btn.setEnabled(True)
        if info is not None:
            banner = getattr(self, "update_banner", None)
            if banner is not None:
                banner.show_update(info)
            if lbl is not None:
                lbl.setText(f"Update available: v{info.version}")
            try:
                from core.telemetry import track_event

                track_event("funnel_step", step="update_prompted")
            except Exception:
                pass
            if manual:
                self._open_update_dialog(info)
        else:
            if lbl is not None:
                from config import APP_VERSION as _CURR_VER

                lbl.setText(f"You're on the latest version (v{_CURR_VER}).")
            if manual:
                from config import APP_VERSION as _CURR_VER

                QMessageBox.information(
                    self,
                    "Up to Date",
                    f"You are already running the latest version of TubeDesk (v{_CURR_VER}).",
                )

    def _open_update_dialog(self, info):
        try:
            from core.telemetry import track_event

            track_event("funnel_step", step="update_started")
        except Exception:
            pass
        from ui.update_dialog import UpdateDialog

        dlg = UpdateDialog(info, parent=self)
        dlg.exec()

    def _open_feedback_dialog(self):
        from ui.feedback_dialog import FeedbackDialog

        dlg = FeedbackDialog(self, parent=self)
        dlg.exec()

    def _on_telemetry_toggled(self, checked: bool):
        save_user_settings(telemetry_enabled=bool(checked))
        if hasattr(self, "_log"):
            state = "enabled" if checked else "disabled"
            self._log(f"Anonymous usage statistics {state}.", "info")

    def _skip_update_version(self, version: str):
        try:
            from core.user_settings import save_user_settings

            save_user_settings(skipped_update_version=version)
        except Exception:
            pass
        lbl = getattr(self, "lbl_update_status", None)
        if lbl is not None:
            lbl.setText(f"Skipped v{version}. Click Check for Updates to install anytime.")

    def _show_instructions(self):
        from ui.help_guide import show_instructions_dialog
        show_instructions_dialog(self)

    def _refresh_insights_ui(self):
        """Paint Insights workspace from persisted channel memory."""
        try:
            from core.channel_memory import get_channel_memory_store
            summary = get_channel_memory_store().summary_for_ui()
        except Exception as e:
            if hasattr(self, "lbl_memory_status"):
                self.lbl_memory_status.setText(f"Memory unavailable: {e}")
            return

        if not hasattr(self, "lbl_memory_status"):
            return

        if summary.get("ready"):
            self.lbl_memory_status.setText(
                f"Memory ready · updated {summary.get('updated_at') or '—'} · source: {summary.get('source')}"
            )
        else:
            self.lbl_memory_status.setText(
                "Memory not built yet — connect YouTube, then click Refresh channel memory."
            )

        self.lbl_insight_brand.setText(
            f"Brand: {summary.get('brand') or '—'}  {summary.get('handle') or ''}".strip()
        )
        self.lbl_insight_persona.setText(f"Persona: {summary.get('persona') or '—'}")
        self.lbl_insight_audience.setText(f"Audience: {summary.get('audience') or '—'}")
        self.lbl_insight_language.setText(f"Language: {summary.get('language') or '—'}")
        self.lbl_insight_tone.setText(f"Flavour / tone: {summary.get('tone') or '—'}")
        pillars = summary.get("pillars") or []
        self.lbl_insight_pillars.setText(
            "Pillars: " + (", ".join(pillars) if pillars else "—")
        )
        topics = summary.get("frequent_topics") or []
        self.lbl_insight_topics.setText(
            "Frequent topics: " + (", ".join(topics[:16]) if topics else "—")
        )
        tags = summary.get("top_tags") or []
        self.lbl_insight_tags.setText(
            "Top tags: " + (", ".join(tags[:18]) if tags else "—")
        )
        index = summary.get("index_terms") or []
        self.lbl_insight_index.setText(
            "Index terms: " + (", ".join(index[:20]) if index else "—")
        )
        self.lbl_insight_videos.setText(
            f"Videos analyzed: {summary.get('analyzed_videos') or 0}"
        )
        self.txt_agent_brief.setPlainText(summary.get("agent_brief") or "")

    def _refresh_channel_memory(self):
        """Fetch live channel catalogue and rebuild personalized AI memory."""
        info = self.youtube_uploader.get_channel_info()
        if not info.get("connected"):
            QMessageBox.information(
                self,
                "Connect YouTube",
                "Connect your YouTube account first so memory can learn your real channel entity.",
            )
            return

        self.btn_refresh_memory.setEnabled(False)
        self.btn_refresh_memory.setText("Refreshing…")
        if hasattr(self, "lbl_status_job"):
            self.lbl_status_job.setText("Refreshing channel memory…")
        self._log("Refreshing personalized channel memory from YouTube catalogue…", "info")
        QApplication.processEvents()

        try:
            from portal.youtube_analytics import YouTubeAnalytics
            from core.channel_memory import refresh_channel_memory

            analytics = YouTubeAnalytics()
            # Prefer OAuth handle from connected uploader
            handle = (info.get("custom_url") or "").lstrip("@")
            if handle:
                analytics.channel_handle = handle

            channel = analytics.get_channel_info(force_refresh=True)
            # Merge authoritative OAuth identity fields
            channel["title"] = info.get("title") or channel.get("title")
            channel["id"] = info.get("id") or channel.get("id")
            channel["avatar"] = info.get("avatar") or channel.get("avatar")
            if info.get("subscriber_count") not in (None, ""):
                try:
                    channel["subscriber_count"] = int(
                        str(info.get("subscriber_count")).replace(",", "")
                    )
                except Exception:
                    pass

            videos = analytics.get_channel_videos(max_results=40, force_refresh=True)
            summary = analytics.get_analytics_summary(force_refresh=False)
            source = "oauth" if channel.get("auth_status") == "OAuth2 Connected" else "connected_channel"
            memory = refresh_channel_memory(channel, videos, summary, source=source)
            self._refresh_insights_ui()
            self._log(
                f"Channel memory updated ({memory.get('catalogue', {}).get('analyzed_videos', 0)} videos) "
                f"for {memory.get('entity', {}).get('brand_name') or channel.get('title')}.",
                "success",
            )
            QMessageBox.information(
                self,
                "Memory updated",
                "Personalized channel memory was rebuilt from your catalogue.\n"
                "SEO and AI agents will now follow this channel's entity, flavour, topics, and tags.",
            )
        except Exception as e:
            self._log(f"Channel memory refresh failed: {e}", "error")
            QMessageBox.warning(self, "Memory refresh failed", str(e))
        finally:
            self.btn_refresh_memory.setEnabled(True)
            self.btn_refresh_memory.setText("Refresh channel memory")
            if hasattr(self, "lbl_status_job"):
                self.lbl_status_job.setText("Ready")

    def _import_manual_transcript_dialog(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Transcript or Subtitle File",
            "",
            "Subtitles & Text (*.srt *.vtt *.txt *.md);;All Files (*)",
        )
        if not file_path:
            return
        try:
            content = Path(file_path).read_text(encoding="utf-8", errors="replace").strip()
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", f"Could not read file:\n{exc}")
            return
        if not content:
            QMessageBox.information(self, "Empty File", "The selected file has no text.")
            return
        if hasattr(self, "insp_transcript"):
            self.insp_transcript.setPlainText(content)
        idx = self.combo_inspect_video.currentIndex() if hasattr(self, "combo_inspect_video") else -1
        if idx in self.processed_results:
            tr = self.processed_results[idx].setdefault("transcript", {})
            tr["text"] = content
            tr["timestamped_text"] = content
        self._log(f"Imported manual transcript from '{Path(file_path).name}'.", "success")

    def _copy_to_clipboard(self, text: str, field_name: str):
        if not text:
            return
        clipboard = QApplication.clipboard()
        clipboard.setText(text)
        self._log(f"📋 Copied {field_name} to clipboard!", "info")

    def _save_inspector_edits(self):
        idx = self.combo_inspect_video.currentIndex()
        if idx not in self.processed_results:
            QMessageBox.information(self, "Notice", "No processed video selected to save edits.")
            return

        res = self.processed_results[idx]
        seo = res.setdefault("seo", {})
        seo["title"] = self.insp_title.text().strip()
        seo["description"] = self.insp_desc.toPlainText().strip()
        seo["tags"] = self.insp_tags.toPlainText().strip()
        seo["thumbnail_prompt"] = self.insp_thumb_prompt.toPlainText().strip()

        bundle_folder = res.get("bundle_folder", "")
        if bundle_folder and os.path.exists(bundle_folder):
            export_seo_metadata(
                seo_data=seo,
                transcript_data=res.get("transcript", {}),
                output_dir=bundle_folder,
                base_filename=Path(res.get("final_video_path", res.get("filename"))).stem
            )
            self._log(f"💾 Saved updated metadata to {Path(bundle_folder).name}", "success")
            QMessageBox.information(self, "Saved", "Deliverables updated and saved to bundle folder successfully!")

    # ----------------------------------------------------------------------
    # SYSTEM STATS & LOGGING
    # ----------------------------------------------------------------------
    def _sync_monitor_timer_interval(self) -> None:
        timer = getattr(self, "monitor_timer", None)
        if timer is None:
            return
        high_freq = (
            getattr(self, "active_workspace", "") == "models"
            or bool(getattr(self, "_processing_locked", False))
        )
        target_ms = 2000 if high_freq else 5000
        if timer.interval() != target_ms:
            timer.setInterval(target_ms)

    def _poll_system_stats(self):
        if self.isMinimized():
            return
        worker = getattr(self, "_stats_worker", None)
        if worker is not None and worker.isRunning():
            return
        from ui.hw_scan import SystemStatsWorker

        self._stats_worker = SystemStatsWorker(self)
        self._stats_worker.finished_ok.connect(self._apply_system_stats)
        self._stats_worker.start()

    def _apply_system_stats(self, stats: dict):
        if not stats:
            return
        gpu_info = stats.get("gpu", {}) or {}
        ram_used = stats.get("ram_used_gb", (stats.get("ram") or {}).get("used_gb", 0))
        ram_total = stats.get("ram_total_gb", (stats.get("ram") or {}).get("total_gb", 0))
        cpu = stats.get("cpu_percent", stats.get("cpu_pct", 0))
        ram_text = ""
        if ram_total:
            ram_text = f"RAM {float(ram_used):.1f}/{float(ram_total):.1f} GB"
        vram_used = gpu_info.get("vram_used_gb", gpu_info.get("memory_used_gb", 0))
        vram_total = gpu_info.get("vram_total_gb", gpu_info.get("memory_total_gb", 0))
        if gpu_info.get("available") and vram_total:
            gpu_name = gpu_info.get("name", "NVIDIA GPU")
            parts = [gpu_name, f"VRAM {float(vram_used):.1f}/{float(vram_total):.1f} GB"]
            if ram_text:
                parts.append(ram_text)
            status_text = "  ·  ".join(parts)
        else:
            parts = ["CPU mode"]
            if ram_text:
                parts.append(ram_text)
            if cpu:
                parts.append(f"CPU {cpu}%")
            status_text = "  ·  ".join(parts)
        self.sys_status_lbl.setText(status_text)
        if hasattr(self, "models_hub"):
            self.models_hub.update_system_stats(stats)

    def _update_system_stats(self):
        self._poll_system_stats()

    def _log(self, message: str, level: str = "info"):
        from core.log_redact import redact_secrets

        safe_msg = redact_secrets(str(message or ""))
        if "[Thumbnail]" in safe_msg and hasattr(self, "thumbnail_engine_card"):
            self.thumbnail_engine_card.set_live_step(safe_msg)
        timestamp = time.strftime("[%H:%M:%S]")
        color = "#94a3b8"
        if level == "success":
            color = "#10b981"
        elif level == "warning":
            color = "#f59e0b"
        elif level == "error":
            color = "#ef4444"

        html_msg = f'<span style="color: #64748b;">{timestamp}</span> <span style="color: {color};">{html.escape(safe_msg)}</span>'
        self.console_log.append(html_msg)

    # ----------------------------------------------------------------------
    # YOUTUBE AUTHENTICATION LOGIC
    # ----------------------------------------------------------------------
    def _check_youtube_status(self):
        from core.channel_workspace import load_meta, workspace_display_name

        info = self.youtube_uploader.get_channel_info()
        display = workspace_display_name(load_meta())
        if info.get("connected"):
            subs = info.get("subscriber_count", "0")
            title = info.get("title") or display
            pretty = title if str(title).endswith("(YouTube)") else f"{title} (YouTube)"
            self.lbl_channel_name.setText(f"Connected: {title} ({subs} subscribers)")
            self.btn_auth_yt.setText("Switch account")
            update_channel_chip(
                self.channel_chip,
                self.lbl_channel_chip,
                self.btn_connect_top,
                connected=True,
                title=pretty,
                detail=f"{subs} subscribers",
                switcher_btn=getattr(self, "btn_channel_switcher", None),
            )
            QTimer.singleShot(100, lambda: self._sync_channel_playlists(silent=True))
        else:
            self.lbl_channel_name.setText("Ready to export — connect YouTube only for direct upload")
            self.btn_auth_yt.setText("Connect YouTube")
            update_channel_chip(
                self.channel_chip,
                self.lbl_channel_chip,
                self.btn_connect_top,
                connected=False,
                title=display,
                switcher_btn=getattr(self, "btn_channel_switcher", None),
            )

    def _active_job_block_reason(self) -> str:
        if self.worker is not None and self.worker.isRunning():
            return "A video is still processing. Wait for it to finish or cancel the job before switching channels."
        if self.upload_worker is not None and self.upload_worker.isRunning():
            return "A YouTube upload is still running. Wait for it to finish or cancel the upload before switching channels."
        dialog = getattr(self, "_shorts_dialog", None)
        worker = getattr(dialog, "worker", None) if dialog is not None else None
        if worker is not None and worker.isRunning():
            return "Shorts Cutter is still rendering. Wait for it to finish or cancel before switching channels."
        dna_widget = getattr(self, "channel_dna_widget", None)
        if dna_widget is not None and hasattr(dna_widget, "is_optimizing") and dna_widget.is_optimizing():
            return "Channel DNA optimization is still running. Wait for it to finish before switching channels."
        opt_worker = getattr(self, "_video_optimize_worker", None)
        if opt_worker is not None and opt_worker.isRunning():
            return "Video optimization is still running. Wait for it to finish before switching channels."
        return ""

    def _guard_active_jobs(self) -> bool:
        reason = self._active_job_block_reason()
        if not reason:
            return True
        QMessageBox.information(self, "Job still running", reason)
        return False

    def _clear_channel_ui_state(self) -> None:
        self.processed_results = {}
        if hasattr(self, "combo_inspect_video"):
            self.combo_inspect_video.blockSignals(True)
            self.combo_inspect_video.clear()
            self.combo_inspect_video.blockSignals(False)
        for name in ("insp_title",):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setText("")
        for name in ("insp_desc", "insp_tags", "insp_thumb_prompt", "insp_transcript"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setPlainText("")
        panel = getattr(self, "cloud_skills_panel", None)
        if panel is not None and hasattr(panel, "lbl_hint"):
            panel.lbl_hint.setText("Select a processed video with a transcript before running a Creator Skill.")

    def _reload_active_workspace_ui(self):
        from core.channel_memory import reset_channel_memory_store
        from core.channel_workspace import find_workspace_character, find_workspace_intro, load_meta, read_active_channel_id

        self.youtube_uploader.reset_service()
        reset_channel_memory_store()
        self._clear_channel_ui_state()
        self.character_image_path = find_workspace_character() or _find_character_image()
        self._reload_intro_from_workspace()
        meta = load_meta(read_active_channel_id())
        self._log(f"Active workspace: {meta.get('title') or meta.get('channel_id')}", "info")
        if hasattr(self, "channel_dna_widget"):
            self.channel_dna_widget.reload_from_workspace()
        self._refresh_insights_ui()
        self._refresh_ai_status_ui()
        self._refresh_empty_state_checklist()
        self._check_youtube_status()

    def _show_channel_menu(self):
        from PyQt6.QtWidgets import QMenu
        from core.channel_workspace import list_workspaces, read_active_channel_id, set_active_channel, workspace_display_name

        btn = getattr(self, "btn_channel_switcher", None)
        if btn is None:
            return
        menu = QMenu(self)
        active = read_active_channel_id()
        for meta in list_workspaces():
            cid = str(meta.get("channel_id") or "")
            label = workspace_display_name(meta).replace("My Local Workspace (Offline)", "My Channel")
            act = menu.addAction(f"✓ {label}" if cid == active else label)
            act.triggered.connect(lambda _=False, target=cid: self._switch_channel_by_id(target))
        menu.addSeparator()
        act_dna = menu.addAction("Edit Channel DNA…")
        act_dna.triggered.connect(self._open_channel_dna_settings)
        act_add = menu.addAction("+ Connect YouTube Channel…")
        act_add.triggered.connect(self._add_youtube_channel)
        act_mgr = menu.addAction("Manage Channels…")
        act_mgr.triggered.connect(self._authenticate_youtube)
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _switch_channel_by_id(self, channel_id: str):
        from core.channel_workspace import read_active_channel_id, set_active_channel

        if not channel_id or channel_id == read_active_channel_id():
            return
        if not self._guard_active_jobs():
            return
        set_active_channel(channel_id)
        self._reload_active_workspace_ui()

    def _open_channel_dna_settings(self):
        self._switch_workspace("settings")
        if hasattr(self, "settings_tabs"):
            self.settings_tabs.setCurrentIndex(0)

    def _on_channel_dna_saved(self):
        if hasattr(self, "txt_intro_path") and hasattr(self, "chk_auto_intro"):
            from core.channel_dna import save_channel_intro_settings

            current_path = self.txt_intro_path.text().strip()
            auto_on = bool(self.chk_auto_intro.isChecked())
            self.intro_video_path = current_path
            self.auto_attach_intro = auto_on
            save_channel_intro_settings(current_path, auto_on)
            self._update_intro_ui()
        self._refresh_insights_ui()
        self._refresh_empty_state_checklist()
        self._check_youtube_status()

    def _open_ai_connect_dialog(self):
        from ui.ai_connect_dialog import ConnectAIDialog

        dlg = ConnectAIDialog(self, feature_name="AI SEO, Profile Optimization & Thumbnails")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            if dlg.cloud_status:
                self._cloud_account_status = dlg.cloud_status
            self._sync_ai_widgets_after_connect()

    def _sync_ai_widgets_after_connect(self):
        from core.ai_gate import get_active_byo_credentials

        settings = load_user_settings()
        byo = get_active_byo_credentials()
        if hasattr(self, "key_input") and byo.get("api_key"):
            self.key_input.setText(byo["api_key"])
        if hasattr(self, "vidstudio_key_input") and settings.get("tubedesk_api_key"):
            self.vidstudio_key_input.setText(settings["tubedesk_api_key"])
        self._reload_execution_mode_ui()
        self._refresh_ai_status_ui()
        self._refresh_empty_state_checklist()
        self._refresh_cloud_status_bar(force=True)
        if hasattr(self, "account_plan_card"):
            self.account_plan_card.refresh_account_async()

    def _on_status_ai_clicked(self):
        if get_execution_mode() == EXECUTION_MODE_CLOUD and load_user_settings().get("tubedesk_api_key"):
            self._switch_workspace("settings")
            if hasattr(self, "settings_tabs"):
                self.settings_tabs.setCurrentIndex(1)
            if hasattr(self, "account_plan_card"):
                self.account_plan_card.refresh_account_async()
        else:
            self._open_ai_connect_dialog()

    def _refresh_ai_status_ui(self):
        from core.ai_gate import get_ai_status

        st = get_ai_status(
            cloud_status=self._cloud_account_status,
            cloud_offline=bool(getattr(self, "_cloud_offline", False)),
        )
        update_ai_status_pill(
            getattr(self, "btn_ai_status", None),
            ready=bool(st["ready"]),
            text=st["pill_text"],
            tooltip=st["tooltip"],
        )
        if hasattr(self, "lbl_engine_billing_banner"):
            self.lbl_engine_billing_banner.setText(f"{st['pill_text']} — {st['tooltip']}")
        self._refresh_empty_state_checklist()

    def _refresh_empty_state_checklist(self):
        empty = getattr(self, "queue_empty_state", None)
        if empty is None:
            return
        from ui.queue_empty_state import build_quick_start_snapshot

        empty.refresh_status(build_quick_start_snapshot(cloud_status=self._cloud_account_status))

    def _open_quick_start_media(self):
        from core.model_manager import MODEL_CATALOG, model_is_installed

        if not any(model_is_installed(item["id"]) for item in MODEL_CATALOG):
            self._switch_workspace("models")
            return
        self._switch_workspace("settings")
        if hasattr(self, "settings_tabs"):
            self.settings_tabs.setCurrentIndex(1)
        scroll = getattr(self, "settings_ai_scroll", None)
        card = getattr(self, "thumbnail_engine_card", None)
        if scroll is not None and card is not None:
            scroll.ensureWidgetVisible(card)

    def _optimize_current_video(self):
        from ui.ai_connect_dialog import ensure_ai_ready
        from ui.channel_dna_widget import VideoOptimizeWorker

        if not ensure_ai_ready(self, feature_name="Optimize Video"):
            return
        idx = self.combo_inspect_video.currentIndex() if hasattr(self, "combo_inspect_video") else -1
        if idx not in self.processed_results:
            QMessageBox.information(
                self,
                "Process a video first",
                "Drop a video in Queue and run transcription first so Optimize Video can read its transcript.",
            )
            return
        res = self.processed_results[idx]
        tr = res.get("transcript") or {}
        editor_text = self.insp_transcript.toPlainText().strip() if hasattr(self, "insp_transcript") else ""
        transcript_text = editor_text or tr.get("timestamped_text") or tr.get("text") or ""
        if editor_text and editor_text != (tr.get("timestamped_text") or tr.get("text") or "").strip():
            tr["text"] = editor_text
            tr["timestamped_text"] = editor_text
            res["transcript"] = tr
        if not transcript_text.strip():
            QMessageBox.information(
                self,
                "No transcript yet",
                "Transcribe this video first, or paste/import a manual .srt / summary in the Transcript box.",
            )
            return
        if hasattr(self, "btn_optimize_video"):
            self.btn_optimize_video.setEnabled(False)
            self.btn_optimize_video.setText("Optimizing…")
        if hasattr(self, "btn_queue_optimize"):
            self.btn_queue_optimize.setEnabled(False)
        from core.language_support import get_channel_dna_language, normalize_language_code

        settings = load_user_settings()
        detected_lang = normalize_language_code(tr.get("detected_language") or tr.get("language"))
        pin_to_dna = bool(
            self.chk_pin_seo_language.isChecked()
            if hasattr(self, "chk_pin_seo_language")
            else settings.get("pin_seo_language_to_dna", False)
        )
        dna_lang = get_channel_dna_language() if pin_to_dna else None
        seo_lang = dna_lang if (pin_to_dna and dna_lang) else detected_lang

        self._video_optimize_worker = VideoOptimizeWorker(
            video_index=idx,
            filename=str(res.get("filename") or ""),
            transcript=transcript_text,
            duration_seconds=float(tr.get("duration") or 0.0),
            custom_instructions=self.txt_custom_instructions.text().strip() if hasattr(self, "txt_custom_instructions") else "",
            language=seo_lang,
            parent=self,
        )
        self._video_optimize_worker.finished_ok.connect(self._on_video_optimized)
        self._video_optimize_worker.failed.connect(self._on_video_optimize_failed)
        self._video_optimize_worker.start()

    def _on_video_optimized(self, idx: int, seo_data: dict):
        if hasattr(self, "btn_optimize_video"):
            self.btn_optimize_video.setEnabled(True)
            self.btn_optimize_video.setText("✨ Optimize Video")
        if hasattr(self, "btn_queue_optimize"):
            self.btn_queue_optimize.setEnabled(True)
        if idx in self.processed_results:
            self.processed_results[idx]["seo"] = seo_data
            self.processed_results[idx]["seo_notice"] = ""
            self.processed_results[idx]["status"] = "Success"
            bundle = self.processed_results[idx].get("bundle_folder") or ""
            fname = self.processed_results[idx].get("final_video_path") or self.processed_results[idx].get("filename") or "video"
            if bundle and os.path.isdir(bundle):
                try:
                    export_seo_metadata(output_dir=bundle, base_filename=Path(fname).stem, seo_data=seo_data)
                except Exception:
                    pass
            self._display_video_deliverables(self.processed_results[idx])
            if idx < self.table.rowCount():
                self.table.setItem(idx, 2, QTableWidgetItem("Done"))
            self._switch_workspace("seo")
        self._refresh_cloud_status_bar(force=True)
        self._refresh_ai_status_ui()

    def _on_video_optimize_failed(self, err: str):
        from ui.error_dialog import show_human_error

        if hasattr(self, "btn_optimize_video"):
            self.btn_optimize_video.setEnabled(True)
            self.btn_optimize_video.setText("✨ Optimize Video")
        if hasattr(self, "btn_queue_optimize"):
            self.btn_queue_optimize.setEnabled(True)
        if hasattr(self, "activity_log"):
            self.activity_log.mark_error()
        show_human_error(self, err, context="optimize_video")

    def _authenticate_youtube(self):
        self._open_channel_dialog(add_mode=False)

    def _add_youtube_channel(self):
        self._open_channel_dialog(add_mode=True)

    def _open_channel_dialog(self, add_mode: bool = False):
        from ui.youtube_connect_dialog import YouTubeConnectDialog

        if not self._guard_active_jobs():
            return
        dialog = YouTubeConnectDialog(self, add_mode=add_mode)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        payload = dialog.result_payload or {}
        if not accepted and not payload.get("removed"):
            self._check_youtube_status()
            return
        if payload.get("auth_mode") == "publish_pack":
            self._reload_active_workspace_ui()
            self._export_publish_pack()
            return
        self._reload_active_workspace_ui()
        if payload.get("ok") and not payload.get("removed"):
            if (
                not payload.get("switched")
                and payload.get("auth_mode") in ("byo_oauth", "cloud_oauth")
                and hasattr(self, "channel_dna_widget")
            ):
                ch_title = str((payload.get("channel") or {}).get("title") or "your channel")
                self.channel_dna_widget.handle_youtube_connected(ch_title)
            QMessageBox.information(self, "Channel ready", "This channel workspace is ready.")

    def _disconnect_youtube(self):
        from core.youtube_oauth import revoke_active_token

        if not self._guard_active_jobs():
            return
        revoke_active_token()
        self.youtube_uploader.reset_service()
        self._check_youtube_status()
        self._log("YouTube disconnected. Token revoked and removed from this workspace.", "warning")

    def _on_youtube_auth_finished(self, ok: bool, msg: str):
        self.btn_auth_yt.setEnabled(True)
        self.btn_connect_top.setEnabled(True)
        if ok:
            self._check_youtube_status()
            self._sync_channel_playlists(silent=False)
            QMessageBox.information(self, "Connected", "YouTube channel authenticated successfully.")
            self._log("YouTube OAuth authentication successful.", "success")
            if hasattr(self, "lbl_status_job"):
                self.lbl_status_job.setText("YouTube connected")
        else:
            self.lbl_channel_name.setText("Offline workspace — connect YouTube when you want direct upload")
            self.btn_auth_yt.setText("Connect YouTube")
            update_channel_chip(
                self.channel_chip,
                self.lbl_channel_chip,
                self.btn_connect_top,
                connected=False,
                title="My Channel",
                switcher_btn=getattr(self, "btn_channel_switcher", None),
            )
            if hasattr(self, "lbl_status_job"):
                self.lbl_status_job.setText("Ready")
            QMessageBox.warning(self, "Authentication", msg)

    def _select_secrets_file(self):
        f, _ = QFileDialog.getOpenFileName(self, "Select client_secrets.json", "", "JSON Files (*.json)")
        if f:
            self.youtube_uploader.client_secrets_file = f
            self._authenticate_youtube()

    # ----------------------------------------------------------------------
    # FILE & FOLDER PICKERS
    # ----------------------------------------------------------------------
    def _add_video_files_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Video Files",
            "",
            "Video Files (*.mp4 *.mkv *.mov *.avi *.webm)"
        )
        if files:
            files.sort(key=lambda p: natural_sort_key(Path(p).name))
            self._add_video_paths(files)

    def _add_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Video Directory")
        if folder:
            videos = scan_directory_for_videos(folder)
            paths = [v["path"] for v in videos]
            self._add_video_paths(paths)

    def _add_video_paths(self, paths: List[str]):
        # Default sort incoming files by natural order or by current sort selector
        sorted_paths = sorted(paths, key=lambda p: natural_sort_key(Path(p).name))
        added_count = 0
        for p in sorted_paths:
            file_path = Path(p)
            if file_path.exists() and file_path.suffix.lower() in {".mp4", ".mkv", ".mov", ".avi", ".webm"}:
                if not any(v["path"] == str(file_path.resolve()) for v in self.video_queue):
                    stat = file_path.stat()
                    size_mb = round(stat.st_size / (1024 * 1024), 2)
                    mtime = stat.st_mtime
                    ctime = getattr(stat, 'st_ctime', mtime)
                    date_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %I:%M %p")
                    v_info = {
                        "name": file_path.name,
                        "path": str(file_path.resolve()),
                        "size_mb": size_mb,
                        "mtime": mtime,
                        "ctime": ctime,
                        "date_str": date_str,
                    }
                    self.video_queue.append(v_info)
                    added_count += 1

        if added_count > 0:
            try:
                from core.telemetry import track_event

                track_event("funnel_step", step="video_added")
            except Exception:
                pass
        self._refresh_table()
        if added_count > 0:
            self._log(f"Added {added_count} video file(s) to queue.", "info")

    def _clear_queue(self):
        self.video_queue.clear()
        self.processed_results.clear()
        self.combo_inspect_video.clear()
        self._refresh_table()
        self.console_log.clear()
        self._log("Queue cleared.", "info")

    def _refresh_table(self):
        self.table.setRowCount(len(self.video_queue))
        for row, v in enumerate(self.video_queue):
            # 0. Serial Number (#)
            item_num = QTableWidgetItem(str(row + 1))
            item_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_num.setFlags(item_num.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, item_num)

            # 1. Select Checkbox
            chk = QCheckBox()
            chk.setChecked(v.get("selected", True))
            chk.setStyleSheet("margin-left: 14px;")
            chk.stateChanged.connect(lambda state, r=row: self._on_queue_item_toggled(r, state == Qt.CheckState.Checked.value or state == 2))
            self.table.setCellWidget(row, 1, chk)

            # 2. Status
            item_status = QTableWidgetItem(v.get("status_text", "⏳ Pending"))
            self.table.setItem(row, 2, item_status)

            # 3. Filename
            item_name = QTableWidgetItem(v["name"])
            date_info = v.get("date_str", "")
            tooltip_txt = f"File: {v['name']}\nPath: {v['path']}\nModified: {date_info}\nSize: {v['size_mb']} MB"
            item_name.setToolTip(tooltip_txt)
            self.table.setItem(row, 3, item_name)

            # 4. Size (MB)
            item_size = QTableWidgetItem(str(v["size_mb"]))
            item_size.setToolTip(f"Size: {v['size_mb']} MB\nDate: {date_info}")
            self.table.setItem(row, 4, item_size)

            # 5. Path
            item_path = QTableWidgetItem(v["path"])
            item_path.setToolTip(v["path"])
            self.table.setItem(row, 5, item_path)

            # 6. Reorder Buttons (⬆️ / ⬇️)
            order_widget = QWidget()
            order_layout = QHBoxLayout(order_widget)
            order_layout.setContentsMargins(2, 0, 2, 0)
            order_layout.setSpacing(2)

            btn_up = QPushButton("⬆️")
            btn_up.setToolTip("Move video up in queue order")
            btn_up.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_up.setFixedSize(26, 24)
            btn_up.setEnabled(row > 0)
            btn_up.clicked.connect(lambda checked=False, r=row: self._move_queue_item_up(r))
            order_layout.addWidget(btn_up)

            btn_dn = QPushButton("⬇️")
            btn_dn.setToolTip("Move video down in queue order")
            btn_dn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_dn.setFixedSize(26, 24)
            btn_dn.setEnabled(row < len(self.video_queue) - 1)
            btn_dn.clicked.connect(lambda checked=False, r=row: self._move_queue_item_down(r))
            order_layout.addWidget(btn_dn)

            self.table.setCellWidget(row, 6, order_widget)

            # 7. Remove Action Button
            btn_del = QPushButton("❌ Remove")
            btn_del.setObjectName("dangerBtn")
            btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del.setFixedHeight(26)
            btn_del.setStyleSheet("padding: 2px 8px; font-size: 11px;")
            btn_del.clicked.connect(lambda checked=False, r=row: self._remove_queue_item(r))
            self.table.setCellWidget(row, 7, btn_del)

        self.lbl_queue_count.setText(f"Queue: {len(self.video_queue)}")
        if hasattr(self, "lbl_status_queue"):
            self.lbl_status_queue.setText(f"Queue: {len(self.video_queue)}")
        has_videos = bool(self.video_queue)
        if hasattr(self, "queue_view_stack"):
            self.queue_view_stack.setCurrentIndex(1 if has_videos else 0)
        if hasattr(self, "queue_action_bar"):
            self.queue_action_bar.setVisible(has_videos)
        if hasattr(self, "progress_bar"):
            self.progress_bar.setVisible(has_videos)
        self._refresh_empty_state_checklist()
        self._refresh_queue_cost_estimate()

    def _on_sort_queue_changed(self, index: int):
        if not self.video_queue:
            return
        if index == 0:  # Folder / Disk Order (Original path natural sort)
            self.video_queue.sort(key=lambda x: natural_sort_key(x["path"]))
        elif index == 1:  # Date (Oldest First / Recording Order)
            self.video_queue.sort(key=lambda x: x.get("mtime", 0))
        elif index == 2:  # Date (Newest First)
            self.video_queue.sort(key=lambda x: x.get("mtime", 0), reverse=True)
        elif index == 3:  # Filename A-Z
            self.video_queue.sort(key=lambda x: natural_sort_key(x["name"]))
        elif index == 4:  # Filename Z-A
            self.video_queue.sort(key=lambda x: natural_sort_key(x["name"]), reverse=True)
        elif index == 5:  # Size (Smallest First)
            self.video_queue.sort(key=lambda x: x.get("size_mb", 0))
        elif index == 6:  # Size (Largest First)
            self.video_queue.sort(key=lambda x: x.get("size_mb", 0), reverse=True)

        self._refresh_table()
        # Re-apply filter if text exists
        if hasattr(self, "txt_filter_queue") and self.txt_filter_queue.text():
            self._filter_queue_table(self.txt_filter_queue.text())
        self._log(f"Queue sorted by: {self.combo_sort_queue.currentText()}", "info")

    def _filter_queue_table(self, query: str):
        query = query.strip().lower()
        visible_count = 0
        for row in range(self.table.rowCount()):
            if not query:
                self.table.setRowHidden(row, False)
                visible_count += 1
                continue

            v = self.video_queue[row] if row < len(self.video_queue) else {}
            name = str(v.get("name", "")).lower()
            path = str(v.get("path", "")).lower()
            status = str(v.get("status_text", "")).lower()
            date = str(v.get("date_str", "")).lower()

            matches = (query in name) or (query in path) or (query in status) or (query in date)
            self.table.setRowHidden(row, not matches)
            if matches:
                visible_count += 1

        if query:
            self.lbl_queue_count.setText(f"Queue: {visible_count}/{len(self.video_queue)} filtered")
            if hasattr(self, "lbl_status_queue"):
                self.lbl_status_queue.setText(f"Queue: {visible_count}/{len(self.video_queue)}")
        else:
            self.lbl_queue_count.setText(f"Queue: {len(self.video_queue)}")
            if hasattr(self, "lbl_status_queue"):
                self.lbl_status_queue.setText(f"Queue: {len(self.video_queue)}")

    def _move_queue_item_up(self, row: Optional[int] = None):
        if row is None:
            row = self.table.currentRow()
        if row is not None and 0 < row < len(self.video_queue):
            self.video_queue[row], self.video_queue[row - 1] = self.video_queue[row - 1], self.video_queue[row]
            # Swap results cache if present
            res_cur = self.processed_results.pop(row, None)
            res_prev = self.processed_results.pop(row - 1, None)
            if res_cur:
                res_cur["video_index"] = row - 1
                self.processed_results[row - 1] = res_cur
            if res_prev:
                res_prev["video_index"] = row
                self.processed_results[row] = res_prev
            self._refresh_table()
            self.table.selectRow(row - 1)

    def _move_queue_item_down(self, row: Optional[int] = None):
        if row is None:
            row = self.table.currentRow()
        if row is not None and 0 <= row < len(self.video_queue) - 1:
            self.video_queue[row], self.video_queue[row + 1] = self.video_queue[row + 1], self.video_queue[row]
            # Swap results cache if present
            res_cur = self.processed_results.pop(row, None)
            res_next = self.processed_results.pop(row + 1, None)
            if res_cur:
                res_cur["video_index"] = row + 1
                self.processed_results[row + 1] = res_cur
            if res_next:
                res_next["video_index"] = row
                self.processed_results[row] = res_next
            self._refresh_table()
            self.table.selectRow(row + 1)

    def _on_queue_item_toggled(self, row: int, is_checked: bool):
        if 0 <= row < len(self.video_queue):
            self.video_queue[row]["selected"] = is_checked
        self._refresh_queue_cost_estimate()

    def _select_all_queue(self, state: bool):
        for v in self.video_queue:
            v["selected"] = state
        self._refresh_table()

    def _remove_queue_item(self, index: int):
        if 0 <= index < len(self.video_queue):
            removed_name = self.video_queue[index]["name"]
            del self.video_queue[index]
            if index in self.processed_results:
                del self.processed_results[index]
            self._refresh_table()
            self._log(f"Removed '{removed_name}' from processing queue.", "info")

    # Drag & Drop Handler
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            empty = getattr(self, "queue_empty_state", None)
            if empty is not None and hasattr(empty, "set_drag_active"):
                empty.set_drag_active(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        empty = getattr(self, "queue_empty_state", None)
        if empty is not None and hasattr(empty, "set_drag_active"):
            empty.set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        empty = getattr(self, "queue_empty_state", None)
        if empty is not None and hasattr(empty, "set_drag_active"):
            empty.set_drag_active(False)
        urls = event.mimeData().urls()
        paths = [url.toLocalFile() for url in urls if url.isLocalFile()]
        # Sort dropped root paths in natural order
        paths.sort(key=lambda p: natural_sort_key(Path(p).name))
        
        extracted_paths = []
        for p in paths:
            pth = Path(p)
            if pth.is_dir():
                bundles = scan_processed_bundle_folders(str(pth))
                if bundles:
                    self._add_bundles_to_uploader(bundles)
                vids = scan_directory_for_videos(str(pth))
                extracted_paths.extend([v["path"] for v in vids])
            elif pth.is_file():
                extracted_paths.append(str(pth))

        if extracted_paths:
            self._add_video_paths(extracted_paths)

    # ----------------------------------------------------------------------
    # BATCH VIDEO INSPECTION & ROW CLICK HANDLERS
    # ----------------------------------------------------------------------
    def _on_table_row_clicked(self, row: int, col: int):
        if row in self.processed_results:
            self._display_video_deliverables(self.processed_results[row])
            self.combo_inspect_video.blockSignals(True)
            self.combo_inspect_video.setCurrentIndex(row)
            self.combo_inspect_video.blockSignals(False)

    def _on_table_row_double_clicked(self, row: int, col: int):
        if row in self.processed_results:
            self._display_video_deliverables(self.processed_results[row])
            self.combo_inspect_video.blockSignals(True)
            self.combo_inspect_video.setCurrentIndex(row)
            self.combo_inspect_video.blockSignals(False)
            self._switch_workspace("seo")

    def _on_inspect_combo_changed(self, index: int):
        if index in self.processed_results:
            self._display_video_deliverables(self.processed_results[index])

    def _display_video_deliverables(self, res: dict):
        seo = res.get("seo", {})
        self.insp_title.setText(seo.get("title", ""))
        self.insp_desc.setPlainText(seo.get("description", ""))
        self.insp_tags.setPlainText(seo.get("tags", ""))
        self.insp_thumb_prompt.setPlainText(seo.get("thumbnail_prompt", ""))
        self.insp_transcript.setPlainText(res.get("transcript", {}).get("text", ""))

        img_path = res.get("thumbnail_image", "")
        if img_path and os.path.exists(img_path):
            pixmap = QPixmap(img_path)
            if not pixmap.isNull():
                scaled = pixmap.scaledToWidth(440, Qt.TransformationMode.SmoothTransformation)
                self.thumb_img_label.setPixmap(scaled)
            else:
                self.thumb_img_label.setText(f"Thumbnail saved at:\n{img_path}")
        else:
            self.thumb_img_label.setText("No thumbnail generated yet.")

        if res.get("seo_notice"):
            self.lbl_inspect_status.setText(res["seo_notice"])
        else:
            self.lbl_inspect_status.setText(f"Viewing: {res.get('filename', '')}")
        if hasattr(self, "audio_intel_panel"):
            self.audio_intel_panel.update_from_result(res)
        self._refresh_cloud_skills_panel()

    def _open_current_video_folder(self):
        current_idx = self.combo_inspect_video.currentIndex()
        if current_idx in self.processed_results:
            bundle_dir = self.processed_results[current_idx].get("bundle_folder", "")
            if bundle_dir and os.path.exists(bundle_dir):
                from core.win_process import open_local_path

                open_local_path(bundle_dir)
            else:
                QMessageBox.information(self, "Folder", f"Folder path:\n{bundle_dir}")
        else:
            QMessageBox.information(self, "No Selection", "Please process a video first to open its output folder.")

    def _persist_caption_upload_pref(self, checked: bool = False) -> None:
        try:
            save_user_settings(auto_upload_captions=bool(checked))
        except Exception:
            pass

    def _current_preview_context(self) -> Dict[str, Any]:
        title = self.insp_title.text().strip() if hasattr(self, "insp_title") else ""
        thumb = ""
        video_path = ""
        bundle = ""
        idx = self.combo_inspect_video.currentIndex() if hasattr(self, "combo_inspect_video") else -1
        res = self.processed_results.get(idx) if idx in self.processed_results else None
        if res:
            title = title or str((res.get("seo") or {}).get("title") or res.get("filename") or "")
            thumb = str(res.get("thumbnail_image") or "")
            video_path = str(res.get("final_video_path") or res.get("original_path") or "")
            bundle = str(res.get("bundle_folder") or "")
        if not video_path:
            row = self.table.currentRow() if hasattr(self, "table") else -1
            if 0 <= row < len(self.video_queue):
                video_path = str(self.video_queue[row].get("path") or "")
                bundle = str(Path(video_path).parent) if video_path else ""
                title = title or Path(video_path).stem
        channel = "Your channel"
        try:
            info = self.youtube_uploader.get_channel_info()
            if info.get("connected") and info.get("title"):
                channel = str(info.get("title"))
        except Exception:
            pass
        return {
            "title": title,
            "thumbnail_path": thumb,
            "video_path": video_path,
            "bundle_folder": bundle,
            "channel_name": channel,
        }

    def _open_ctr_preview(self) -> None:
        from ui.ctr_preview_dialog import CtrPreviewDialog

        ctx = self._current_preview_context()
        dialog = CtrPreviewDialog(
            self,
            title=ctx.get("title") or "",
            thumbnail_path=ctx.get("thumbnail_path") or "",
            channel_name=ctx.get("channel_name") or "Your channel",
            theme=getattr(self, "current_theme", "dark"),
        )
        dialog.title_applied.connect(self._apply_ctr_title)
        dialog.exec()

    def _apply_ctr_title(self, title: str) -> None:
        title = (title or "").strip()
        if not title:
            return
        if hasattr(self, "insp_title"):
            self.insp_title.setText(title)
        idx = self.combo_inspect_video.currentIndex() if hasattr(self, "combo_inspect_video") else -1
        video_path = ""
        if idx in self.processed_results:
            seo = self.processed_results[idx].setdefault("seo", {})
            seo["title"] = title
            video_path = str(self.processed_results[idx].get("final_video_path") or "")
        changed = False
        for item in self.youtube_upload_items:
            if video_path and item.get("video_path") == video_path:
                item["title"] = title
                changed = True
            elif not video_path and item.get("title") and hasattr(self, "insp_title"):
                continue
        if changed:
            self._refresh_youtube_table()
        self._log(f"Applied CTR title: {title}", "success")

    def _open_shorts_cutter(self, clips: Optional[List[Dict[str, Any]]] = None) -> None:
        from ui.shorts_cutter_widget import ShortsCutterDialog

        ctx = self._current_preview_context()
        video_path = ctx.get("video_path") or ""
        if not video_path or not os.path.exists(video_path):
            QMessageBox.information(self, "Shorts Cutter", "Process or select a video first.")
            return
        dialog = ShortsCutterDialog(
            self,
            video_path=video_path,
            bundle_dir=ctx.get("bundle_folder") or str(Path(video_path).parent),
            clips=clips,
        )
        self._shorts_dialog = dialog
        dialog.exec()

    def _send_current_to_uploader(self):
        current_idx = self.combo_inspect_video.currentIndex()
        if current_idx not in self.processed_results:
            QMessageBox.information(self, "No Selection", "Please select a processed video first.")
            return

        res = self.processed_results[current_idx]
        vpath = res.get("final_video_path", res.get("original_path", ""))
        vstat = Path(vpath).stat() if (vpath and os.path.exists(vpath)) else None
        mtime = vstat.st_mtime if vstat else time.time()
        ctime = getattr(vstat, "st_ctime", mtime) if vstat else mtime
        date_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %I:%M %p")
        item = {
            "video_path": vpath,
            "video_name": Path(vpath).name if vpath else "",
            "size_mb": round(vstat.st_size / (1024 * 1024), 2) if vstat else 0,
            "mtime": mtime,
            "ctime": ctime,
            "date_str": date_str,
            "title": res.get("seo", {}).get("title", res.get("filename")),
            "description": res.get("seo", {}).get("description", ""),
            "tags": res.get("seo", {}).get("tags", ""),
            "thumbnail_path": res.get("thumbnail_image", ""),
            "privacy": "private",
            "publish_at_iso": None,
            "transcript": res.get("transcript") or {},
            "bundle_folder": res.get("bundle_folder") or "",
            "captions_srt": res.get("captions_srt") or "",
            "captions_vtt": res.get("captions_vtt") or "",
            "caption_language": res.get("caption_language") or "",
        }
        if not item.get("captions_srt") and vpath:
            from core.subtitle_exporter import find_caption_files, normalize_caption_language

            found = find_caption_files(vpath, extra_dirs=[res.get("bundle_folder") or ""])
            item["captions_srt"] = found.get("srt") or ""
            item["captions_vtt"] = found.get("vtt") or ""
            item["caption_language"] = normalize_caption_language(
                item.get("caption_language") or found.get("language") or (res.get("transcript") or {}).get("language")
            )

        if not any(i["video_path"] == item["video_path"] for i in self.youtube_upload_items):
            self.youtube_upload_items.append(item)
            self._refresh_youtube_table()
            self._switch_workspace("publish")
            self._log(
                f"Staged '{item['title']}' in Publish tab (not uploaded yet — click 'Upload to YouTube' to publish).",
                "success",
            )
        else:
            self._switch_workspace("publish")
            self._log("Item is already staged in the Publish tab.", "info")

    # ----------------------------------------------------------------------
    # YOUTUBE UPLOADER QUEUE HANDLERS
    # ----------------------------------------------------------------------
    def _load_bundle_folders_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Root Output Directory Containing Video Bundles")
        if folder:
            bundles = scan_processed_bundle_folders(folder)
            if bundles:
                self._add_bundles_to_uploader(bundles)
            else:
                QMessageBox.information(self, "No Bundles Found", "No processed video bundle folders (with .json metadata) found in this directory.")

    def _add_bundles_to_uploader(self, bundles: List[Dict[str, Any]]):
        added = 0
        for b in bundles:
            if not any(i["video_path"] == b["video_path"] for i in self.youtube_upload_items):
                if "mtime" not in b and os.path.exists(b.get("video_path", "")):
                    vstat = Path(b["video_path"]).stat()
                    b["mtime"] = vstat.st_mtime
                    b["ctime"] = getattr(vstat, "st_ctime", b["mtime"])
                    b["date_str"] = datetime.fromtimestamp(b["mtime"]).strftime("%Y-%m-%d %I:%M %p")
                    b["size_mb"] = round(vstat.st_size / (1024 * 1024), 2)
                    b["video_name"] = Path(b["video_path"]).name
                self.youtube_upload_items.append(b)
                added += 1

        self._refresh_youtube_table()
        if added > 0:
            self._log(f"Loaded {added} video bundle(s) into YouTube upload queue.", "info")

    def _clear_upload_queue(self):
        self.youtube_upload_items.clear()
        self._refresh_youtube_table()
        self._log("YouTube upload queue cleared.", "info")

    def _refresh_youtube_table(self):
        self.yt_table.setRowCount(len(self.youtube_upload_items))
        now = datetime.now()

        for row, item in enumerate(self.youtube_upload_items):
            # 0. Serial Number (#)
            item_num = QTableWidgetItem(str(row + 1))
            item_num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_num.setFlags(item_num.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.yt_table.setItem(row, 0, item_num)

            # 1. Status
            status_item = QTableWidgetItem(item.get("status", "⏳ Ready"))
            self.yt_table.setItem(row, 1, status_item)

            # 2. Title & Hover Tooltip with Timestamp
            title_item = QTableWidgetItem(item.get("title", "Untitled"))
            date_info = item.get("date_str", "")
            tooltip_txt = f"Title: {item.get('title', '')}\nFile: {item.get('video_name', Path(item.get('video_path', '')).name)}\nPath: {item.get('video_path', '')}\nModified: {date_info}\nSize: {item.get('size_mb', 0)} MB"
            title_item.setToolTip(tooltip_txt)
            self.yt_table.setItem(row, 2, title_item)

            # 3. Privacy Combo
            combo_priv = QComboBox()
            combo_priv.addItems(["private", "unlisted", "public", "scheduled"])
            current_priv = item.get("privacy", "private")
            combo_priv.setCurrentText(current_priv)
            combo_priv.currentTextChanged.connect(lambda val, r=row: self._on_privacy_changed(r, val))
            self.yt_table.setCellWidget(row, 3, combo_priv)

            # 4. Schedule Picker (Rich Interactive Calendar Popup + 12-Hour AM/PM Format)
            dt_edit = QDateTimeEdit()
            dt_edit.setCalendarPopup(True)
            dt_edit.setDisplayFormat("yyyy-MM-dd hh:mm AP")
            
            existing_iso = item.get("publish_at_iso")
            if existing_iso:
                try:
                    local_parsed = utc_iso_to_local_datetime(existing_iso)
                    dt_edit.setDateTime(QDateTime(local_parsed.year, local_parsed.month, local_parsed.day, local_parsed.hour, local_parsed.minute))
                except Exception:
                    default_schedule = now + timedelta(days=1, hours=row * 4)
                    dt_edit.setDateTime(QDateTime(default_schedule.year, default_schedule.month, default_schedule.day, default_schedule.hour, default_schedule.minute))
            else:
                default_schedule = now + timedelta(days=1, hours=row * 4)
                dt_edit.setDateTime(QDateTime(default_schedule.year, default_schedule.month, default_schedule.day, default_schedule.hour, default_schedule.minute))

            dt_edit.setEnabled(current_priv == "scheduled")
            dt_edit.dateTimeChanged.connect(lambda qdt, r=row: self._on_schedule_changed(r, qdt))
            self.yt_table.setCellWidget(row, 4, dt_edit)

            # 5. Target Playlist Combo (Loaded from YouTube Channel)
            combo_pl = QComboBox()
            combo_pl.addItem("— None (No Playlist) —", "")
            for pl in self.channel_playlists:
                cnt = pl.get("item_count", 0)
                combo_pl.addItem(f"📁 {pl.get('title', 'Playlist')} ({cnt})", pl.get("id", ""))

            cur_pl_id = item.get("playlist_id", "")
            pl_idx = combo_pl.findData(cur_pl_id)
            if pl_idx >= 0:
                combo_pl.setCurrentIndex(pl_idx)
            else:
                combo_pl.setCurrentIndex(0)

            combo_pl.currentIndexChanged.connect(lambda idx, r=row, cb=combo_pl: self._on_playlist_changed(r, cb.currentData()))
            self.yt_table.setCellWidget(row, 5, combo_pl)

            # 6. Thumbnail status
            t_path = item.get("thumbnail_path", "")
            t_status = "✅ Custom" if (t_path and os.path.exists(t_path)) else "⚠️ None"
            self.yt_table.setItem(row, 6, QTableWidgetItem(t_status))

            # 7. Video URL Link
            url_item = QTableWidgetItem(item.get("video_url", "—"))
            self.yt_table.setItem(row, 7, url_item)

            # 8. Reorder Buttons (⬆️ / ⬇️)
            order_widget = QWidget()
            order_layout = QHBoxLayout(order_widget)
            order_layout.setContentsMargins(2, 0, 2, 0)
            order_layout.setSpacing(2)

            btn_up = QPushButton("⬆️")
            btn_up.setToolTip("Move video up in upload queue order")
            btn_up.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_up.setFixedSize(26, 24)
            btn_up.setEnabled(row > 0)
            btn_up.clicked.connect(lambda checked=False, r=row: self._move_yt_item_up(r))
            order_layout.addWidget(btn_up)

            btn_dn = QPushButton("⬇️")
            btn_dn.setToolTip("Move video down in upload queue order")
            btn_dn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_dn.setFixedSize(26, 24)
            btn_dn.setEnabled(row < len(self.youtube_upload_items) - 1)
            btn_dn.clicked.connect(lambda checked=False, r=row: self._move_yt_item_down(r))
            order_layout.addWidget(btn_dn)

            self.yt_table.setCellWidget(row, 8, order_widget)

            # 9. Remove Action Button
            btn_del_yt = QPushButton("❌ Remove")
            btn_del_yt.setObjectName("dangerBtn")
            btn_del_yt.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del_yt.setFixedHeight(26)
            btn_del_yt.setStyleSheet("padding: 2px 8px; font-size: 11px;")
            btn_del_yt.clicked.connect(lambda checked=False, r=row: self._remove_yt_item(r))
            self.yt_table.setCellWidget(row, 9, btn_del_yt)

        self.lbl_yt_queue_count.setText(f"Upload Queue: {len(self.youtube_upload_items)} item(s)")

    def _harvest_yt_table_values(self):
        """Harvests privacy, schedule time, and playlist ID from table widgets into memory."""
        for r in range(min(self.yt_table.rowCount(), len(self.youtube_upload_items))):
            priv_widget = self.yt_table.cellWidget(r, 3)
            if isinstance(priv_widget, QComboBox):
                self.youtube_upload_items[r]["privacy"] = priv_widget.currentText()

            dt_widget = self.yt_table.cellWidget(r, 4)
            if isinstance(dt_widget, QDateTimeEdit) and dt_widget.isEnabled():
                qdt = dt_widget.dateTime()
                self.youtube_upload_items[r]["publish_at_iso"] = local_datetime_to_utc_iso(qdt.toPyDateTime())
            elif isinstance(priv_widget, QComboBox) and priv_widget.currentText() != "scheduled":
                self.youtube_upload_items[r]["publish_at_iso"] = None

            pl_widget = self.yt_table.cellWidget(r, 5)
            if isinstance(pl_widget, QComboBox):
                self.youtube_upload_items[r]["playlist_id"] = pl_widget.currentData() or None

    def _move_yt_item_up(self, row: Optional[int] = None):
        self._harvest_yt_table_values()
        if row is None:
            row = self.yt_table.currentRow()
        if row is not None and 0 < row < len(self.youtube_upload_items):
            self.youtube_upload_items[row], self.youtube_upload_items[row - 1] = (
                self.youtube_upload_items[row - 1],
                self.youtube_upload_items[row],
            )
            self._refresh_youtube_table()
            self.yt_table.selectRow(row - 1)

    def _move_yt_item_down(self, row: Optional[int] = None):
        self._harvest_yt_table_values()
        if row is None:
            row = self.yt_table.currentRow()
        if row is not None and 0 <= row < len(self.youtube_upload_items) - 1:
            self.youtube_upload_items[row], self.youtube_upload_items[row + 1] = (
                self.youtube_upload_items[row + 1],
                self.youtube_upload_items[row],
            )
            self._refresh_youtube_table()
            self.yt_table.selectRow(row + 1)

    def _remove_yt_item(self, index: int):
        if 0 <= index < len(self.youtube_upload_items):
            removed_title = self.youtube_upload_items[index].get("title", "Item")
            del self.youtube_upload_items[index]
            self._refresh_youtube_table()
            self._log(f"Removed '{removed_title}' from YouTube upload queue.", "info")

    def _on_sort_yt_changed(self, index: int):
        if not self.youtube_upload_items:
            return
        self._harvest_yt_table_values()

        if index == 0:  # Folder / Disk Order (Original Folder Sequence)
            self.youtube_upload_items.sort(key=lambda x: natural_sort_key(x.get("video_path", "")))
        elif index == 1:  # File Date (Oldest First / Recording Order)
            self.youtube_upload_items.sort(key=lambda x: x.get("mtime", 0))
        elif index == 2:  # File Date (Newest First)
            self.youtube_upload_items.sort(key=lambda x: x.get("mtime", 0), reverse=True)
        elif index == 3:  # Schedule Release Time (Earliest First)
            self.youtube_upload_items.sort(key=lambda x: x.get("publish_at_iso") or "9999-99-99")
        elif index == 4:  # Schedule Release Time (Latest First)
            self.youtube_upload_items.sort(key=lambda x: x.get("publish_at_iso") or "0000-00-00", reverse=True)
        elif index == 5:  # SEO Title (A-Z / 1-10)
            self.youtube_upload_items.sort(key=lambda x: natural_sort_key(x.get("title", "")))
        elif index == 6:  # Video Filename (A-Z / 1-10)
            self.youtube_upload_items.sort(key=lambda x: natural_sort_key(x.get("video_name", Path(x.get("video_path", "")).name)))
        elif index == 7:  # Group by Target Playlist
            self.youtube_upload_items.sort(key=lambda x: (x.get("playlist_id") or "", natural_sort_key(x.get("title", ""))))
        elif index == 8:  # Size (Smallest First)
            self.youtube_upload_items.sort(key=lambda x: x.get("size_mb", 0))
        elif index == 9:  # Size (Largest First)
            self.youtube_upload_items.sort(key=lambda x: x.get("size_mb", 0), reverse=True)

        self._refresh_youtube_table()
        if hasattr(self, "txt_filter_yt") and self.txt_filter_yt.text():
            self._filter_yt_table(self.txt_filter_yt.text())
        self._log(f"Upload queue sorted by: {self.combo_sort_yt.currentText()}", "info")

    def _filter_yt_table(self, query: str):
        query = query.strip().lower()
        visible_count = 0
        for row in range(self.yt_table.rowCount()):
            if not query:
                self.yt_table.setRowHidden(row, False)
                visible_count += 1
                continue

            item = self.youtube_upload_items[row] if row < len(self.youtube_upload_items) else {}
            title = str(item.get("title", "")).lower()
            vname = str(item.get("video_name", Path(item.get("video_path", "")).name)).lower()
            status = str(item.get("status", "")).lower()
            privacy = str(item.get("privacy", "")).lower()
            date = str(item.get("date_str", "")).lower()
            schedule = str(item.get("publish_at_iso", "")).lower()
            pl_id = item.get("playlist_id", "")
            pl_name = ""
            for pl in self.channel_playlists:
                if pl.get("id") == pl_id:
                    pl_name = pl.get("title", "").lower()
                    break

            matches = (query in title) or (query in vname) or (query in status) or (query in privacy) or (query in date) or (query in schedule) or (query in pl_name)
            self.yt_table.setRowHidden(row, not matches)
            if matches:
                visible_count += 1

        if query:
            self.lbl_yt_queue_count.setText(f"Uploads: {visible_count}/{len(self.youtube_upload_items)} (Filtered)")
        else:
            self.lbl_yt_queue_count.setText(f"Upload Queue: {len(self.youtube_upload_items)} item(s)")

    # Alias for test suite compatibility
    def _refresh_yt_table(self):
        self._refresh_youtube_table()

    def _on_privacy_changed(self, row: int, val: str):
        if row < len(self.youtube_upload_items):
            self.youtube_upload_items[row]["privacy"] = val
            dt_widget = self.yt_table.cellWidget(row, 4)
            if dt_widget:
                dt_widget.setEnabled(val == "scheduled")
                if val == "scheduled":
                    qdt = dt_widget.dateTime()
                    iso_str = local_datetime_to_utc_iso(qdt.toPyDateTime())
                    self.youtube_upload_items[row]["publish_at_iso"] = iso_str
                else:
                    self.youtube_upload_items[row]["publish_at_iso"] = None

    def _on_schedule_changed(self, row: int, qdt: QDateTime):
        if row < len(self.youtube_upload_items):
            iso_str = local_datetime_to_utc_iso(qdt.toPyDateTime())
            self.youtube_upload_items[row]["publish_at_iso"] = iso_str

    def _on_playlist_changed(self, row: int, pl_id: str):
        if row < len(self.youtube_upload_items):
            self.youtube_upload_items[row]["playlist_id"] = pl_id or None

    def _sync_channel_playlists(self, silent: bool = False):
        try:
            playlists = self.youtube_uploader.get_user_playlists()
            if playlists:
                self.channel_playlists = playlists
                self._refresh_youtube_table()
                if not silent:
                    self._log(f"✅ Synced {len(playlists)} channel playlist(s) from YouTube.", "success")
            else:
                if not silent:
                    self._log("ℹ️ No playlists found on this YouTube channel.", "info")
        except Exception as e:
            if not silent:
                self._log(f"⚠️ Failed to sync playlists: {e}", "warning")

    def _show_create_playlist_dialog(self):
        info = self.youtube_uploader.get_channel_info()
        if not info.get("connected"):
            QMessageBox.warning(self, "Authentication Required", "Please connect your YouTube account first.")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("➕ Create New YouTube Playlist")
        dialog.setFixedWidth(420)
        d_layout = QVBoxLayout(dialog)
        d_layout.setSpacing(10)

        d_layout.addWidget(QLabel("Playlist Title:"))
        txt_title = QLineEdit()
        txt_title.setPlaceholderText("e.g. Microeconomics Crash Course")
        d_layout.addWidget(txt_title)

        d_layout.addWidget(QLabel("Playlist Description (Optional):"))
        txt_desc = QTextEdit()
        txt_desc.setPlaceholderText("Description for your viewers...")
        txt_desc.setFixedHeight(75)
        d_layout.addWidget(txt_desc)

        d_layout.addWidget(QLabel("Privacy Status:"))
        combo_priv = QComboBox()
        combo_priv.addItems(["Private", "Unlisted", "Public"])
        d_layout.addWidget(combo_priv)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Cancel")
        btn_create = QPushButton("✨ Create on YouTube")
        btn_create.setObjectName("primaryBtn")
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_create)
        d_layout.addLayout(btn_row)

        btn_cancel.clicked.connect(dialog.reject)

        def _exec_create():
            title = txt_title.text().strip()
            if not title:
                QMessageBox.warning(dialog, "Missing Title", "Please enter a title for the playlist.")
                return

            btn_create.setEnabled(False)
            btn_create.setText("Creating...")
            new_pl = self.youtube_uploader.create_playlist(
                title=title,
                description=txt_desc.toPlainText().strip(),
                privacy_status=combo_priv.currentText().lower()
            )
            if new_pl:
                self._log(f"🎉 Created YouTube Playlist: '{new_pl['title']}'", "success")
                QMessageBox.information(dialog, "Playlist Created", f"Successfully created playlist:\n'{new_pl['title']}'")
                self._sync_channel_playlists(silent=True)
                dialog.accept()
            else:
                QMessageBox.critical(dialog, "Failed", "Could not create playlist on YouTube. Check permissions or quota.")
                btn_create.setEnabled(True)
                btn_create.setText("✨ Create on YouTube")

        btn_create.clicked.connect(_exec_create)
        dialog.exec()

    def _show_smart_scheduler_dialog(self):
        if not self.youtube_upload_items:
            QMessageBox.information(
                self,
                "Queue Empty",
                "Please add videos or load processed bundles into the YouTube upload queue first."
            )
            return

        self._harvest_yt_table_values()
        dialog = SmartAutoSchedulerDialog(self, video_count=len(self.youtube_upload_items))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            schedules = dialog.generated_schedules
            for i, item in enumerate(self.youtube_upload_items):
                if i < len(schedules):
                    dt = schedules[i]
                    item["privacy"] = "scheduled"
                    item["publish_at_iso"] = local_datetime_to_utc_iso(dt)

            self._refresh_youtube_table()
            first_str = schedules[0].strftime("%a, %b %d, %Y @ %I:%M %p")
            last_str = schedules[-1].strftime("%a, %b %d, %Y @ %I:%M %p")
            self._log(
                f"⚡ Auto-scheduled {len(self.youtube_upload_items)} video(s) from {first_str} to {last_str}!",
                "success"
            )
            QMessageBox.information(
                self,
                "Auto-Schedule Applied",
                f"Successfully scheduled {len(self.youtube_upload_items)} video(s)!\n\n"
                f"First Video: {first_str}\n"
                f"Last Video:  {last_str}\n\n"
                f"All videos are now set to 'scheduled' and synced with your release timeline."
            )

    def _start_youtube_upload(self):
        if not self.youtube_upload_items:
            QMessageBox.information(self, "Empty Queue", "No items to upload.")
            return

        info = self.youtube_uploader.get_channel_info()
        if not info.get("connected"):
            ok, msg = self.youtube_uploader.authenticate(silent_only=True)
            if not ok:
                QMessageBox.warning(self, "OAuth Authentication Required", "Please click 'Connect YouTube Account' to log in before uploading.")
                return

        # Explicitly harvest/sync current form widget values before starting upload
        for r in range(min(self.yt_table.rowCount(), len(self.youtube_upload_items))):
            item = self.youtube_upload_items[r]
            combo_priv = self.yt_table.cellWidget(r, 3)
            if combo_priv:
                item["privacy"] = combo_priv.currentText().lower()

            dt_widget = self.yt_table.cellWidget(r, 4)
            if dt_widget:
                if item.get("privacy") == "scheduled":
                    item["publish_at_iso"] = local_datetime_to_utc_iso(dt_widget.dateTime().toPyDateTime())
                else:
                    item["publish_at_iso"] = None

            combo_pl = self.yt_table.cellWidget(r, 5)
            if combo_pl:
                pl_id = combo_pl.currentData()
                item["playlist_id"] = pl_id if pl_id else None
            item["made_for_kids"] = bool(getattr(self, "chk_made_for_kids", None) and self.chk_made_for_kids.isChecked())
            item["contains_synthetic_media"] = bool(
                getattr(self, "chk_ai_disclosure", None) and self.chk_ai_disclosure.isChecked()
            )
            item["upload_captions"] = bool(
                getattr(self, "chk_auto_captions", None) and self.chk_auto_captions.isChecked()
            )
            if item.get("upload_captions") and not item.get("captions_srt"):
                from core.subtitle_exporter import find_caption_files, normalize_caption_language

                found = find_caption_files(
                    item.get("video_path") or "",
                    extra_dirs=[item.get("bundle_folder") or item.get("folder_path") or ""],
                )
                item["captions_srt"] = found.get("srt") or ""
                item["caption_language"] = normalize_caption_language(
                    item.get("caption_language") or found.get("language")
                )

        from ui.confirm_upload_dialog import ConfirmUploadDialog

        channel_display = ""
        if hasattr(self, "lbl_channel_name"):
            channel_display = self.lbl_channel_name.text().strip()
        if not channel_display:
            channel_display = "Connected YouTube Channel"

        confirm_dlg = ConfirmUploadDialog(
            self.youtube_upload_items,
            channel_display=channel_display,
            parent=self,
        )
        if confirm_dlg.exec() != QDialog.DialogCode.Accepted:
            self._log("Upload cancelled by user at confirmation dialog.", "info")
            return

        self._log(
            f"[YouTube Upload Confirmed] Trigger: Publish Tab -> Confirm Upload dialog | "
            f"Channel: {channel_display} | Videos: {len(self.youtube_upload_items)}",
            "info",
        )

        self.btn_start_upload.setEnabled(False)
        self.btn_stop_upload.setEnabled(True)
        self.yt_progress_bar.setValue(0)

        self.upload_worker = YouTubeUploadWorker(
            self.youtube_upload_items,
            user_confirmed=True,
            trigger_source="publish_tab_confirm_dialog",
        )
        self.upload_worker.progress_signal.connect(self._on_yt_progress)
        self.upload_worker.log_signal.connect(self._log)
        self.upload_worker.item_done_signal.connect(self._on_yt_item_done)
        self.upload_worker.queue_done_signal.connect(self._on_yt_queue_done)
        self.upload_worker.start()

    def _cancel_youtube_upload(self):
        if self.upload_worker:
            self.upload_worker.cancel()
            self.btn_stop_upload.setEnabled(False)
            self._log("Stopping YouTube upload...", "warning")

    def _on_yt_progress(self, pct: float, msg: str):
        self.yt_progress_bar.setValue(int(pct * 100))

    def _on_yt_item_done(self, row: int, res: dict):
        if res.get("success"):
            status_text = "✅ Published"
            if res.get("playlist_added"):
                status_text += " + 📁 PL"
            self.yt_table.setItem(row, 1, QTableWidgetItem(status_text))
            self.yt_table.setItem(row, 7, QTableWidgetItem(res.get("video_url", "")))
        else:
            self.yt_table.setItem(row, 1, QTableWidgetItem("❌ Failed"))

    def _on_yt_queue_done(self):
        self.btn_start_upload.setEnabled(True)
        self.btn_stop_upload.setEnabled(False)
        self.yt_progress_bar.setValue(100)

    def _export_publish_pack(self):
        items = list(self.youtube_upload_items or [])
        if not items and self.processed_results:
            for res in self.processed_results.values():
                seo = res.get("seo") or {}
                items.append(
                    {
                        "video_path": res.get("final_video_path") or res.get("video_path") or res.get("final_video") or "",
                        "title": seo.get("title") or res.get("filename") or "",
                        "description": seo.get("description") or "",
                        "tags": seo.get("tags") or "",
                        "thumbnail_path": res.get("thumbnail_image") or "",
                        "transcript": res.get("transcript") or res.get("transcript_text") or "",
                        "bundle_folder": res.get("bundle_folder") or "",
                        "captions_srt": res.get("captions_srt") or "",
                        "captions_vtt": res.get("captions_vtt") or "",
                        "privacy": "private",
                    }
                )
        if not items:
            QMessageBox.information(self, "Publish Pack", "Add videos to the Publish queue first.")
            return
        self._harvest_yt_table_values()
        kids = bool(getattr(self, "chk_made_for_kids", None) and self.chk_made_for_kids.isChecked())
        ai = bool(getattr(self, "chk_ai_disclosure", None) and self.chk_ai_disclosure.isChecked())
        for item in items:
            item["made_for_kids"] = kids
            item["contains_synthetic_media"] = ai
            if not item.get("transcript"):
                vpath = str(item.get("video_path") or "")
                for res in self.processed_results.values():
                    if res.get("final_video_path") == vpath or res.get("original_path") == vpath:
                        item["transcript"] = res.get("transcript") or ""
                        item["bundle_folder"] = item.get("bundle_folder") or res.get("bundle_folder") or ""
                        item["captions_srt"] = item.get("captions_srt") or res.get("captions_srt") or ""
                        item["captions_vtt"] = item.get("captions_vtt") or res.get("captions_vtt") or ""
                        break
        if hasattr(self, "btn_export_pack"):
            self.btn_export_pack.setEnabled(False)
        self.pack_worker = PublishPackWorker(items)
        self.pack_worker.progress_signal.connect(lambda msg: self._log(msg, "info"))
        self.pack_worker.finished_signal.connect(self._on_publish_pack_done)
        self.pack_worker.start()

    def _on_publish_pack_done(self, ok: bool, message: str):
        if hasattr(self, "btn_export_pack"):
            self.btn_export_pack.setEnabled(True)
        if ok:
            QMessageBox.information(self, "Publish Pack ready", message)
            self._log("Publish Pack export finished.", "success")
        else:
            QMessageBox.warning(self, "Publish Pack failed", message)

    # ----------------------------------------------------------------------
    # PROCESSING WORKER LOGIC
    # ----------------------------------------------------------------------
    def _start_processing(self):
        if not self.video_queue:
            QMessageBox.information(self, "Queue Empty", "Please add at least one video to the queue.")
            return

        from core.ai_gate import get_active_byo_credentials, save_byo_key
        from ui.ai_connect_dialog import ensure_ai_ready

        # Persist current engine settings before run
        self._persist_execution_settings()
        settings = load_user_settings()
        execution_mode = settings.get("execution_mode") or EXECUTION_MODE_LOCAL
        tubedesk_key = settings.get("tubedesk_api_key") or ""

        primary_k = self.key_input.text().strip()
        fallback_k = self.fallback_key_input.text().strip()
        byo_creds = get_active_byo_credentials()
        byo_provider = byo_creds.get("provider") or "groq"
        if primary_k and byo_provider == "groq" and primary_k != byo_creds.get("api_key"):
            save_byo_key("groq", primary_k, fallback_key=fallback_k)
        groq_keys = [k for k in [primary_k or byo_creds.get("api_key", ""), fallback_k or byo_creds.get("fallback_key", "")] if k]

        skip_ai = False
        if execution_mode == EXECUTION_MODE_CLOUD:
            if not tubedesk_key:
                if not ensure_ai_ready(self, feature_name="TubeDesk Cloud processing"):
                    return
                settings = load_user_settings()
                execution_mode = settings.get("execution_mode") or EXECUTION_MODE_LOCAL
                tubedesk_key = settings.get("tubedesk_api_key") or ""
                if execution_mode == EXECUTION_MODE_CLOUD and not tubedesk_key:
                    return
            if execution_mode == EXECUTION_MODE_CLOUD and bool(getattr(self, "_cloud_offline", False)):
                QMessageBox.warning(
                    self,
                    "TubeDesk Cloud is Offline",
                    "Internet connection is required to run TubeDesk Cloud jobs.\n\n"
                    "Your saved key and credits are safe and will auto-sync as soon as you reconnect.\n"
                    "Meanwhile, Local Whisper captions, 9:16 Shorts Cutter, and Local Ollama still work offline.",
                )
                return
        elif byo_provider == "ollama":
            from core.ollama_client import is_running as ollama_is_running

            running, _ = ollama_is_running(timeout=0.5)
            skip_ai = not running
        elif not groq_keys:
            # Graceful No-AI-Key queue run: local Whisper captions + Intro + bundle still work free!
            skip_ai = True

        # Filter selected queue items BEFORE disabling buttons or locking Settings
        selected_queue = []
        for i, v in enumerate(self.video_queue):
            if v.get("selected", True):
                v_copy = dict(v)
                v_copy["queue_index"] = i
                selected_queue.append(v_copy)

        if not selected_queue:
            QMessageBox.information(self, "No Videos Selected", "Please select/check at least one video in the queue to process.")
            return

        # Parse selected thumbnail engine & 3-mode settings
        selected_thumb_engine = "Gemini"
        raw_engine_str = self.thumb_engine_combo.currentText()
        if "ChatGPT" in raw_engine_str:
            selected_thumb_engine = "ChatGPT"
        elif "Gemini" in raw_engine_str:
            selected_thumb_engine = "Gemini"
        elif "Pollinations" in raw_engine_str:
            selected_thumb_engine = "Pollinations"
        t_card = getattr(self, "thumbnail_engine_card", None)
        t_mode = t_card.current_mode() if t_card is not None else settings.get("thumbnail_mode", "browser")
        t_api_prov = t_card.current_api_provider() if t_card is not None else settings.get("thumbnail_api_provider", "cloud")
        t_local_backend = t_card.current_local_backend() if t_card is not None else settings.get("thumbnail_local_backend", "auto")
        _selected_groq_model = str(
            self.groq_model_combo.currentData() or self.groq_model_combo.currentText()
        ).strip()
        effective_model = (
            byo_creds.get("model") or _selected_groq_model
            if byo_provider == "ollama"
            else _selected_groq_model
        )

        from core.language_support import get_channel_dna_language
        from core.model_manager import get_models_dir

        run_config_snapshot = {
            "execution_mode": execution_mode,
            "whisper_model": self.model_combo.currentText(),
            "whisper_device": str(self.device_combo.currentData() or self.device_combo.currentText()),
            "whisper_compute_type": str(self.compute_combo.currentData() or self.compute_combo.currentText()),
            "byo_provider": byo_provider,
            "groq_model": effective_model,
            "thumbnail_mode": t_mode,
            "thumbnail_api_provider": t_api_prov,
            "thumbnail_local_backend": t_local_backend,
            "models_dir": str(get_models_dir()),
        }
        dna_language = get_channel_dna_language()

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress_bar.setValue(0)
        self._last_progress_ui_pct = -1
        self._last_progress_ui_ts = 0.0
        if hasattr(self, "lbl_status_job"):
            self.lbl_status_job.setText("Processing queue…")
        self.set_processing_lock(True)

        try:
            self.worker = ProcessingWorker(
                video_queue=selected_queue,
                workflow_mode=self.mode_combo.currentText(),
                whisper_model=run_config_snapshot["whisper_model"],
                whisper_device=run_config_snapshot["whisper_device"],
                whisper_compute_type=run_config_snapshot["whisper_compute_type"],
                language_choice=self.lang_combo.currentText(),
                groq_keys=groq_keys,
                groq_model=effective_model,
                auto_bundle=self.chk_auto_bundle.isChecked(),
                auto_rename=self.chk_auto_rename.isChecked(),
                auto_export=self.chk_auto_export.isChecked(),
                auto_thumbnail=self.chk_auto_thumbnail.isChecked(),
                thumbnail_engine=selected_thumb_engine,
                show_browser=self.chk_show_browser.isChecked(),
                custom_instructions=self.txt_custom_instructions.text().strip(),
                character_image_path=self.character_image_path,
                auto_attach_intro=self.chk_auto_intro.isChecked(),
                intro_video_path=self.txt_intro_path.text().strip(),
                intro_trigger_phrases=[
                    t.strip() for t in self.txt_custom_triggers.text().split(",") if t.strip()
                ] if hasattr(self, "txt_custom_triggers") else None,
                execution_mode=execution_mode,
                tubedesk_api_key=tubedesk_key,
                auto_upload_captions=bool(
                    getattr(self, "chk_auto_captions", None) and self.chk_auto_captions.isChecked()
                ),
                cloud_url=settings.get("tubedesk_cloud_url"),
                skip_ai=skip_ai,
                byo_provider=byo_provider,
                thumbnail_mode=t_mode,
                thumbnail_api_provider=t_api_prov,
                thumbnail_local_backend=t_local_backend,
                video_language_mode=str(
                    self.lang_combo.currentData() or settings.get("video_language_mode") or "auto_dynamic"
                ) if hasattr(self, "lang_combo") else str(settings.get("video_language_mode") or "auto_dynamic"),
                pin_seo_language_to_dna=bool(
                    self.chk_pin_seo_language.isChecked()
                    if hasattr(self, "chk_pin_seo_language")
                    else settings.get("pin_seo_language_to_dna", False)
                ),
                deep_audio_analysis=bool(
                    self.deep_audio_analysis_cb.isChecked()
                    if hasattr(self, "deep_audio_analysis_cb")
                    else settings.get("deep_audio_analysis", True)
                ),
                speech_audio_cleanup=bool(
                    self.speech_audio_cleanup_cb.isChecked()
                    if hasattr(self, "speech_audio_cleanup_cb")
                    else settings.get("speech_audio_cleanup", True)
                ),
                force_fresh_run=bool(
                    self.chk_force_fresh_run.isChecked()
                    if hasattr(self, "chk_force_fresh_run")
                    else False
                ),
                run_config_snapshot=run_config_snapshot,
                dna_language=dna_language,
            )

            self.worker.progress_signal.connect(self._on_progress_update)
            self.worker.log_signal.connect(self._log)
            self.worker.stage_signal.connect(self._on_worker_stage)
            self.worker.video_done_signal.connect(self._on_video_done)
            self.worker.queue_done_signal.connect(self._on_queue_finished)
            self.worker.finished.connect(self._ensure_processing_unlocked)
            self.worker.error_signal.connect(self._on_error)
            self.worker.cloud_error_signal.connect(self._on_cloud_error)
            self.worker.credits_updated_signal.connect(self._on_cloud_credits_updated)
            self.worker.start()
        except Exception as exc:
            from ui.error_dialog import show_human_error

            self._ensure_processing_unlocked()
            show_human_error(self, exc, context="queue_processing")

    @staticmethod
    def _format_file_size(num_bytes: int) -> str:
        if num_bytes >= 1024 * 1024:
            return f"{num_bytes / (1024 * 1024):.1f} MB"
        return f"{max(1, round(num_bytes / 1024))} KB"

    def _sync_intro_checkboxes(self, checked: bool):
        state = bool(checked)
        self.auto_attach_intro = state
        for name in ("chk_auto_intro", "chk_intro_enable_dna"):
            cb = getattr(self, name, None)
            if cb is not None and cb.isChecked() != state:
                cb.blockSignals(True)
                cb.setChecked(state)
                cb.blockSignals(False)

    def _reload_intro_from_workspace(self):
        from core.channel_dna import load_channel_dna

        info = load_channel_dna()
        if info.get("has_explicit_intro"):
            path = str(info.get("intro_path") or "")
        else:
            path = str(info.get("intro_path") or "") or (
                DEFAULT_INTRO_PATH if (DEFAULT_INTRO_PATH and os.path.exists(DEFAULT_INTRO_PATH)) else ""
            )
        self.intro_video_path = path
        if hasattr(self, "txt_intro_path"):
            self.txt_intro_path.blockSignals(True)
            self.txt_intro_path.setText(path)
            self.txt_intro_path.blockSignals(False)
        self._sync_intro_checkboxes(bool(info.get("auto_attach_intro", DEFAULT_AUTO_ATTACH_INTRO)))
        if hasattr(self, "intro_card"):
            self.intro_card.setEnabled(True)
        self._update_intro_ui()

    def _toggle_intro_options(self, checked: bool):
        from core.channel_dna import save_channel_intro_settings

        # Keep intro card always enabled so creators can browse/manage clips anytime.
        if hasattr(self, "intro_card"):
            self.intro_card.setEnabled(True)
        self._sync_intro_checkboxes(checked)
        save_channel_intro_settings(self.intro_video_path, bool(checked))
        self._update_intro_ui()

    def _on_intro_path_changed(self, text: str):
        from core.channel_dna import save_channel_intro_settings
        from core.channel_workspace import SUPPORTED_INTRO_EXTENSIONS

        cleaned = text.strip()
        self.intro_video_path = cleaned
        if not cleaned or (
            os.path.isfile(cleaned) and Path(cleaned).suffix.lower() in SUPPORTED_INTRO_EXTENSIONS
        ):
            save_channel_intro_settings(cleaned, bool(getattr(self, "auto_attach_intro", False)))
        self._update_intro_ui()

    def _browse_intro_dialog(self):
        from core.app_paths import user_data_root
        from core.channel_dna import save_channel_intro_settings
        from core.channel_workspace import intro_dir

        current = self.txt_intro_path.text().strip() if hasattr(self, "txt_intro_path") else self.intro_video_path
        ws_intro_dir = intro_dir()
        if current and os.path.isfile(current):
            default_dir = str(Path(current).parent)
        elif ws_intro_dir.is_dir() and any(ws_intro_dir.iterdir()):
            default_dir = str(ws_intro_dir)
        elif DEFAULT_INTRO_DIR.exists():
            default_dir = str(DEFAULT_INTRO_DIR)
        else:
            default_dir = str(user_data_root())

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Channel Intro Video",
            default_dir,
            "Video Files (*.mp4 *.mov *.mkv *.webm);;All Files (*)"
        )
        if file_path:
            self.intro_video_path = file_path
            self._sync_intro_checkboxes(True)
            self.txt_intro_path.blockSignals(True)
            self.txt_intro_path.setText(file_path)
            self.txt_intro_path.blockSignals(False)
            save_channel_intro_settings(file_path, True)
            self._update_intro_ui()
            self._log(f"🎬 Selected Intro Video: '{Path(file_path).name}'", "success")

    def _reset_intro_dialog(self):
        from core.channel_dna import save_channel_intro_settings

        self.intro_video_path = ""
        self._sync_intro_checkboxes(False)
        if hasattr(self, "txt_intro_path"):
            self.txt_intro_path.blockSignals(True)
            self.txt_intro_path.setText("")
            self.txt_intro_path.blockSignals(False)
        save_channel_intro_settings("", False)
        self._update_intro_ui()
        self._log("🎬 Cleared channel intro clip.", "info")

    def _update_intro_ui(self):
        if not hasattr(self, "lbl_intro_status"):
            return
        from core.channel_workspace import SUPPORTED_INTRO_EXTENSIONS

        p = self.txt_intro_path.text().strip() if hasattr(self, "txt_intro_path") else self.intro_video_path
        if not p:
            self.lbl_intro_status.setText(
                "<span style='color: #9ca3af; font-size: 10.5px;'>"
                "Optional — click Browse to select an intro clip (.mp4, .mov, .mkv, .webm)</span>"
            )
            return

        ext = Path(p).suffix.lower()
        if os.path.isfile(p) and ext in SUPPORTED_INTRO_EXTENSIONS:
            try:
                size_label = self._format_file_size(os.path.getsize(p))
            except OSError:
                size_label = ""
            dur = 0.0
            w = h = 0
            fps = 0.0
            try:
                meta = get_video_metadata(p)
                dur = float(meta.get("duration", 0.0) or 0.0)
                w = int(meta.get("width", 0) or 0)
                h = int(meta.get("height", 0) or 0)
                fps = float(meta.get("fps", 0.0) or 0.0)
            except Exception:
                pass
            parts = []
            if size_label:
                parts.append(size_label)
            if dur > 0 and w > 0 and h > 0:
                parts.append(f"{dur:.1f}s | {w}x{h} @ {fps:.0f}fps")
            elif dur > 0:
                parts.append(f"{dur:.1f}s")
            parts.append("🚀 RTX NVENC Ready" if is_nvenc_available() else "💻 CPU Ready")
            attach_state = "Auto-attach ON" if getattr(self, "auto_attach_intro", False) else "Auto-attach OFF"
            parts.append(attach_state)
            self.lbl_intro_status.setText(
                f"<b>{Path(p).name}</b><br>"
                f"<span style='color: #059669; font-size: 10px;'>✅ {' | '.join(parts)}</span>"
            )
        else:
            self.lbl_intro_status.setText(
                "<span style='color: #f59e0b; font-size: 10.5px;'>"
                "⚠️ File not found or unsupported format (use .mp4, .mov, .mkv, or .webm)</span>"
            )

    def _update_character_ui(self):
        if not hasattr(self, "lbl_char_name"):
            return
        if self.character_image_path and os.path.exists(self.character_image_path):
            name = Path(self.character_image_path).name
            size_kb = os.path.getsize(self.character_image_path) / 1024
            t_card = getattr(self, "thumbnail_engine_card", None)
            if t_card is not None:
                t_mode = str(t_card.current_mode() or "browser").lower()
                api_prov = str(t_card.current_api_provider() or "cloud").lower()
            else:
                st = load_user_settings()
                t_mode = str(st.get("thumbnail_mode") or "browser").lower()
                api_prov = str(st.get("thumbnail_api_provider") or "cloud").lower()

            if t_mode == "browser":
                status_html = (
                    f"<span style='color: #2d9d78; font-size: 10.5px;'>"
                    f"✅ Used automatically in Gemini / ChatGPT Browser Automation ({size_kb:.0f} KB)</span>"
                )
            elif t_mode == "api" and api_prov in ("", "cloud"):
                status_html = (
                    "<span style='color: #e68619; font-size: 10.5px;'>"
                    "ℹ️ Cloud FLUX is text-to-image only (does not inject faces). "
                    "Switch to Browser Automation in AI &amp; Connections to include your avatar.</span>"
                )
            else:
                status_html = (
                    f"<span style='color: #8e8e8e; font-size: 10.5px;'>"
                    f"ℹ️ Saved ({size_kb:.0f} KB) — used automatically when Browser Automation is selected.</span>"
                )
            self.lbl_char_name.setText(f"<b>{name}</b><br>{status_html}")
            try:
                pix = QPixmap(self.character_image_path)
                if not pix.isNull():
                    scaled = pix.scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    self.lbl_char_preview.setPixmap(scaled)
                else:
                    self.lbl_char_preview.setText("🖼️")
            except Exception:
                self.lbl_char_preview.setText("🖼️")
        else:
            self.lbl_char_name.setText("<span style='color: #ef4444; font-size: 10.5px;'>⚠️ No avatar image found</span>")
            self.lbl_char_preview.setText("❌")

    def _select_character_image_dialog(self):
        from core.app_paths import user_data_root
        default_dir = str(user_data_root() / "character")
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Character / Avatar Reference Image",
            default_dir,
            "Image Files (*.jpeg *.jpg *.png *.webp);;All Files (*)"
        )
        if file_path:
            self.character_image_path = file_path
            self._update_character_ui()
            self._log(f"🧑‍🎨 Selected Character Reference Image: '{Path(file_path).name}'", "success")

    def _reset_character_image(self):
        self.character_image_path = _find_character_image()
        self._update_character_ui()
        self._log("🧑‍🎨 Reset Character Reference Image to default.", "info")

    def _cancel_processing(self):
        if self.worker:
            self.worker.cancel()
            self.btn_stop.setEnabled(False)
            self._log("Stopping worker thread...", "warning")

    def set_processing_lock(self, locked: bool) -> None:
        """Disable all Settings & Models mutators while queue processing is active."""
        is_locked = bool(locked)
        self._processing_locked = is_locked
        banner = getattr(self, "lbl_settings_lock_banner", None)
        if banner is not None:
            banner.setVisible(is_locked)

        mutator_attrs = (
            # Channel DNA
            "channel_dna_widget",
            "chk_intro_enable_dna",
            "txt_intro_path",
            "btn_browse_intro",
            "btn_reset_intro",
            "btn_select_character",
            "btn_reset_character",
            # AI & Connections
            "btn_connect_ai_quick",
            "btn_mode_cloud",
            "btn_mode_hybrid",
            "btn_mode_offline",
            "execution_mode_combo",
            "account_plan_card",
            "local_byok_panel",
            "offline_local_panel",
            "mode_combo",
            "chk_auto_bundle",
            "chk_auto_rename",
            "chk_auto_export",
            "chk_auto_thumbnail",
            "chk_auto_intro",
            "txt_custom_instructions",
            "thumbnail_engine_card",
            "btn_open_yt_settings",
            # Advanced
            "device_combo",
            "model_combo",
            "compute_combo",
            "lang_combo",
            "chk_pin_seo_language",
            "deep_audio_analysis_cb",
            "speech_audio_cleanup_cb",
            "btn_auto_whisper",
            "btn_rerun_wizard",
            "btn_fresh_profile",
            "txt_custom_triggers",
            "btn_guided_google",
        )
        for attr in mutator_attrs:
            widget = getattr(self, attr, None)
            if widget is not None and hasattr(widget, "setEnabled"):
                widget.setEnabled(not is_locked)

        if not is_locked:
            self._apply_engine_mode_visibility(self._current_engine_mode_key())

        if hasattr(self, "models_hub") and hasattr(self.models_hub, "set_processing_lock"):
            self.models_hub.set_processing_lock(is_locked)
        self._sync_monitor_timer_interval()

    def _ensure_processing_unlocked(self) -> None:
        self.set_processing_lock(False)
        if hasattr(self, "btn_start"):
            self.btn_start.setEnabled(True)
        if hasattr(self, "btn_stop"):
            self.btn_stop.setEnabled(False)

    def _on_progress_update(self, pct: float, msg: str):
        pct_int = max(0, min(100, int(pct * 100)))
        now = time.monotonic()
        is_edge = pct_int in (0, 100) or not str(msg or "").startswith("Transcribing")
        if (
            not is_edge
            and pct_int == getattr(self, "_last_progress_ui_pct", -1)
            and (now - getattr(self, "_last_progress_ui_ts", 0.0)) < 0.15
        ):
            return
        self._last_progress_ui_pct = pct_int
        self._last_progress_ui_ts = now
        self.progress_bar.setValue(pct_int)
        if hasattr(self, "lbl_status_job"):
            self.lbl_status_job.setText(msg or f"Processing {pct_int}%")

    def _on_worker_stage(self, idx: int, label: str):
        if hasattr(self, "table") and 0 <= idx < self.table.rowCount():
            self.table.setItem(idx, 2, QTableWidgetItem(str(label or "")))

    def _on_video_done(self, result: dict):
        idx = result["video_index"]
        self.processed_results[idx] = result

        raw_status = result.get("status") or ""
        if result.get("seo_notice"):
            status_text = result["seo_notice"]
        else:
            status_text = "Done" if raw_status in ("Success", "Captions ready") else "Error"
        try:
            from core.telemetry import track_event

            if raw_status in ("Success", "Captions ready"):
                track_event("funnel_step", step="process_completed")
                seo_obj = result.get("seo") if isinstance(result.get("seo"), dict) else {}
                if not seo_obj.get("ai_skipped") and (seo_obj.get("title") or result.get("title")):
                    track_event("funnel_step", step="seo_generated")
                if result.get("thumbnail_image") or result.get("thumbnail_path"):
                    track_event("funnel_step", step="thumbnail_generated")
            else:
                track_event("funnel_step", step="process_failed")
        except Exception:
            pass
        self.table.setItem(idx, 2, QTableWidgetItem(status_text))
        
        final_p = result.get("final_video_path", "")
        if final_p:
            if 0 <= idx < len(self.video_queue):
                self.video_queue[idx]["path"] = final_p
                self.video_queue[idx]["name"] = Path(final_p).name
            self.table.setItem(idx, 3, QTableWidgetItem(Path(final_p).name))
            self.table.setItem(idx, 5, QTableWidgetItem(final_p))

        self.combo_inspect_video.blockSignals(True)
        self.combo_inspect_video.clear()
        for i, v in enumerate(self.video_queue):
            label = f"[{i+1}] {v['name']}"
            if i in self.processed_results:
                label += " (Processed)"
            self.combo_inspect_video.addItem(label)
        self.combo_inspect_video.setCurrentIndex(idx)
        self.combo_inspect_video.blockSignals(False)

        self._display_video_deliverables(result)

    def _on_queue_finished(self):
        self._ensure_processing_unlocked()
        self.progress_bar.setValue(100)
        if hasattr(self, "lbl_status_job"):
            self.lbl_status_job.setText("Ready")
        # Invalidate cache so credits/trial badge re-fetch after Cloud pipeline
        self._cloud_account_status = None
        QTimer.singleShot(200, lambda: self._refresh_cloud_status_bar(force=True))

        success_count = sum(1 for r in self.processed_results.values() if r.get("status") in ("Success", "Captions ready"))
        captions_only = sum(1 for r in self.processed_results.values() if r.get("seo_notice"))
        total = len(self.video_queue)
        if captions_only and captions_only == success_count:
            msg = (
                f"Captions ready for {success_count}/{total} video(s).\n\n"
                "Click ✨ Optimize Video in the SEO tab whenever you want to generate AI SEO."
            )
        else:
            msg = f"Batch finished.\n\nProcessed successfully: {success_count}/{total} video(s)."
        QMessageBox.information(self, "Processing complete", msg)
        if success_count:
            self._switch_workspace("seo")

    def _on_cloud_credits_updated(self, remaining: int):
        """Immediately sync live credit balance across top-bar pill, status bar, and queue estimate."""
        self._cloud_offline = False
        rem = int(remaining)
        if isinstance(self._cloud_account_status, dict):
            self._cloud_account_status["credits_remaining"] = rem
        else:
            self._cloud_account_status = {"credits_remaining": rem}
        if hasattr(self, "lbl_status_cloud") and self.lbl_status_cloud is not None:
            update_cloud_status_label(
                self.lbl_status_cloud,
                active=True,
                text=format_account_badge(self._cloud_account_status),
                tooltip=format_cloud_tooltip(self._cloud_account_status),
                clickable=True,
            )
        self._refresh_ai_status_ui()
        self._refresh_engine_billing_ui()
        self._refresh_queue_cost_estimate()

    def _on_cloud_error(self, status_code: int, message: str):
        """GUI-thread slot for ProcessingWorker.cloud_error_signal (401/402/429/…)."""
        from ui.cloud_dialogs import show_cloud_api_error
        self._cloud_account_status = None
        QTimer.singleShot(0, lambda: self._refresh_cloud_status_bar(force=True))
        show_cloud_api_error(self, CloudAPIError(message, status_code=int(status_code or 0)))

    def _on_error(self, filename: str, err: str):
        from ui.error_dialog import show_human_error

        self._log(f"Error on {filename}: {err}", "error")
        if hasattr(self, "activity_log"):
            self.activity_log.mark_error()
        if hasattr(self, "lbl_status_job"):
            self.lbl_status_job.setText(f"Error: {filename}")
        # Cloud dialogs are owned by _on_cloud_error (main thread via cloud_error_signal)
        if isinstance(err, str) and err.startswith("CLOUD:"):
            return
        show_human_error(self, err, context="queue_processing", item_label=filename)

    # ----------------------------------------------------------------------
    # EXECUTION MODE / TUBEDESK CLOUD
    # ----------------------------------------------------------------------
    def _persist_execution_settings(self):
        if not hasattr(self, "execution_mode_combo"):
            return
        mode = self.execution_mode_combo.currentData() or EXECUTION_MODE_LOCAL
        key = ""
        if hasattr(self, "vidstudio_key_input"):
            key = self.vidstudio_key_input.text().strip()
        save_user_settings(execution_mode=mode, tubedesk_api_key=key)

    def _persist_whisper_settings(self, *_args):
        if not hasattr(self, "model_combo"):
            return
        lang_text = self.lang_combo.currentText() if hasattr(self, "lang_combo") else "Auto-Detect"
        lang_mode = (
            str(self.lang_combo.currentData() or "auto_dynamic")
            if hasattr(self, "lang_combo")
            else "auto_dynamic"
        )
        if lang_text.lower().startswith("auto-detect"):
            lang_text = "Auto-Detect"
            lang_mode = "auto_dynamic"
        save_user_settings(
            whisper_model=self.model_combo.currentText(),
            whisper_device=str(self.device_combo.currentData() or self.device_combo.currentText()),
            whisper_compute_type=str(self.compute_combo.currentData() or self.compute_combo.currentText()),
            whisper_language=lang_text,
            video_language_mode=lang_mode,
            pin_seo_language_to_dna=bool(
                self.chk_pin_seo_language.isChecked()
                if hasattr(self, "chk_pin_seo_language")
                else False
            ),
            deep_audio_analysis=bool(
                self.deep_audio_analysis_cb.isChecked()
                if hasattr(self, "deep_audio_analysis_cb")
                else True
            ),
            speech_audio_cleanup=bool(
                self.speech_audio_cleanup_cb.isChecked()
                if hasattr(self, "speech_audio_cleanup_cb")
                else True
            ),
        )
        self._refresh_pipeline_strips()

    def _apply_saved_whisper_settings(self):
        if not hasattr(self, "model_combo"):
            return
        settings = load_user_settings()
        model = settings.get("whisper_model") or DEFAULT_WHISPER_MODEL
        device = settings.get("whisper_device") or DEFAULT_WHISPER_DEVICE
        compute = settings.get("whisper_compute_type") or DEFAULT_WHISPER_COMPUTE_TYPE
        if self.model_combo.findText(model) >= 0:
            self.model_combo.setCurrentText(model)
        dev_idx = self.device_combo.findData(device)
        if dev_idx < 0:
            dev_idx = self.device_combo.findText(device)
        if dev_idx >= 0:
            self.device_combo.setCurrentIndex(dev_idx)
        cmp_idx = self.compute_combo.findData(compute)
        if cmp_idx < 0:
            cmp_idx = self.compute_combo.findText(compute)
        if cmp_idx >= 0:
            self.compute_combo.setCurrentIndex(cmp_idx)
        language = settings.get("whisper_language") or "Auto-Detect"
        if hasattr(self, "lang_combo"):
            if language.lower().startswith("auto-detect"):
                self.lang_combo.setCurrentIndex(0)
            elif self.lang_combo.findText(language) >= 0:
                self.lang_combo.setCurrentText(language)
        if hasattr(self, "chk_pin_seo_language"):
            self.chk_pin_seo_language.blockSignals(True)
            self.chk_pin_seo_language.setChecked(bool(settings.get("pin_seo_language_to_dna", False)))
            self.chk_pin_seo_language.blockSignals(False)

    def _wire_whisper_persist(self):
        if not hasattr(self, "model_combo"):
            return
        self.model_combo.currentTextChanged.connect(self._persist_whisper_settings)
        self.device_combo.currentIndexChanged.connect(self._persist_whisper_settings)
        self.compute_combo.currentIndexChanged.connect(self._persist_whisper_settings)
        if hasattr(self, "lang_combo"):
            self.lang_combo.currentTextChanged.connect(self._persist_whisper_settings)

    def _reload_execution_mode_ui(self):
        if not hasattr(self, "execution_mode_combo"):
            return
        settings = load_user_settings()
        idx = self.execution_mode_combo.findData(settings.get("execution_mode") or EXECUTION_MODE_LOCAL)
        self.execution_mode_combo.blockSignals(True)
        self.execution_mode_combo.setCurrentIndex(max(0, idx))
        self.execution_mode_combo.blockSignals(False)
        self._on_execution_mode_changed()

    def _open_setup_wizard(self):
        from ui.setup_wizard import open_setup_wizard
        open_setup_wizard(self)
        if hasattr(self, "model_manager"):
            self.model_manager.refresh_table()

    def _auto_configure_whisper(self):
        from ui.hw_scan import HardwareScanWorker
        from core.model_manager import apply_recommended_settings

        def _apply(specs):
            rec = apply_recommended_settings(specs)
            self._apply_saved_whisper_settings()
            chip = rec.get("chip") or "Recommended Whisper profile applied."
            if hasattr(self, "lbl_hw_chip"):
                self.lbl_hw_chip.setText(chip)
            if hasattr(self, "model_manager"):
                self.model_manager.lbl_hw_chip.setText(chip)
            self._log(chip, "success")

        worker = HardwareScanWorker(force=True, parent=self)
        worker.finished_ok.connect(_apply)
        def _on_hw_fail(err: str):
            from ui.error_dialog import show_human_error

            show_human_error(self, err, context="hardware_scan")

        worker.failed.connect(_on_hw_fail)
        self._hw_apply_worker = worker
        worker.start()

    def _open_log_folder(self):
        from core.app_logging import open_log_folder
        open_log_folder()

    def _open_data_folder(self):
        from core.app_paths import open_user_data_folder
        open_user_data_folder()

    def _fresh_user_test_help(self):
        from core.app_paths import user_data_root

        QMessageBox.information(
            self,
            "Fresh user test",
            "To open TubeDesk as a brand-new user without touching this setup, close the app and run:\n\n"
            "TubeDesk.exe --fresh-profile %TEMP%\\TubeDeskFresh\n\n"
            f"Current data folder:\n{user_data_root()}",
        )

    def _update_groq_hint(self, *_args):
        if not hasattr(self, "lbl_groq_hint"):
            return
        primary = self.key_input.text().strip() if hasattr(self, "key_input") else ""
        if primary:
            self.lbl_groq_hint.setText("AI key detected — ready for titles, SEO & descriptions.")
            self.lbl_groq_hint.setStyleSheet("color: #2d9d78;")
        else:
            self.lbl_groq_hint.setText(
                "No AI key yet — Captions & 9:16 Shorts still work free! "
                "Add a free key or click Connect / Change AI Key above to unlock AI features."
            )
            self.lbl_groq_hint.setStyleSheet("color: #e68619;")
        self._refresh_ai_status_ui()

    def _select_engine_mode(self, mode_key: str):
        """Switch mutually exclusively between 'cloud', 'hybrid_byo', and 'offline_local'."""
        key = str(mode_key or "hybrid_byo").strip().lower()
        if key not in ("cloud", "hybrid_byo", "offline_local"):
            key = "hybrid_byo"
        if key == "cloud":
            save_user_settings(execution_mode=EXECUTION_MODE_CLOUD)
            if hasattr(self, "execution_mode_combo"):
                self.execution_mode_combo.blockSignals(True)
                self.execution_mode_combo.setCurrentIndex(
                    max(0, self.execution_mode_combo.findData(EXECUTION_MODE_CLOUD))
                )
                self.execution_mode_combo.blockSignals(False)
        elif key == "offline_local":
            save_user_settings(execution_mode=EXECUTION_MODE_LOCAL, ai_provider="ollama")
            if hasattr(self, "execution_mode_combo"):
                self.execution_mode_combo.blockSignals(True)
                self.execution_mode_combo.setCurrentIndex(
                    max(0, self.execution_mode_combo.findData(EXECUTION_MODE_LOCAL))
                )
                self.execution_mode_combo.blockSignals(False)
        else:
            prov = "groq"
            if hasattr(self, "byo_provider_combo"):
                prov = str(self.byo_provider_combo.currentData() or "groq").strip().lower()
            if prov not in ("groq", "gemini", "openai"):
                prov = "groq"
            save_user_settings(execution_mode=EXECUTION_MODE_LOCAL, ai_provider=prov)
            if hasattr(self, "execution_mode_combo"):
                self.execution_mode_combo.blockSignals(True)
                self.execution_mode_combo.setCurrentIndex(
                    max(0, self.execution_mode_combo.findData(EXECUTION_MODE_LOCAL))
                )
                self.execution_mode_combo.blockSignals(False)
        self._apply_engine_mode_visibility(key)
        self._refresh_cloud_status_bar()
        self._refresh_engine_billing_ui()
        self._refresh_pipeline_strips()
        self._refresh_queue_cost_estimate()
        self._refresh_cloud_skills_panel()

    def _current_engine_mode_key(self) -> str:
        st = load_user_settings()
        if str(st.get("execution_mode") or "").strip().lower() == EXECUTION_MODE_CLOUD:
            return "cloud"
        if str(st.get("ai_provider") or "").strip().lower() == "ollama":
            return "offline_local"
        return "hybrid_byo"

    def _apply_engine_mode_visibility(self, mode_key: str) -> None:
        is_cloud = mode_key == "cloud"
        is_hybrid = mode_key == "hybrid_byo"
        is_offline = mode_key == "offline_local"
        for attr, flag in (
            ("btn_mode_cloud", is_cloud),
            ("btn_mode_hybrid", is_hybrid),
            ("btn_mode_offline", is_offline),
        ):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(flag)
                btn.blockSignals(False)
        if hasattr(self, "lbl_cloud_managed_note"):
            self.lbl_cloud_managed_note.setVisible(is_cloud)
        if hasattr(self, "account_plan_card") and hasattr(self.account_plan_card, "set_paused_mode"):
            self.account_plan_card.set_paused_mode(not is_cloud)
        if hasattr(self, "local_byok_panel"):
            self.local_byok_panel.setVisible(is_hybrid)
            self.local_byok_panel.setEnabled(is_hybrid)
        if hasattr(self, "offline_local_panel"):
            self.offline_local_panel.setVisible(is_offline)
            self.offline_local_panel.setEnabled(is_offline)
        if hasattr(self, "whisper_panel"):
            self.whisper_panel.setEnabled(not is_cloud)

    def _refresh_pipeline_strips(self, *_args) -> None:
        from core.ai_gate import get_routing_summary
        from core.model_manager import model_is_installed

        st = load_user_settings()
        summary = get_routing_summary(
            settings=st,
            cloud_status=getattr(self, "_cloud_account_status", None),
            cloud_offline=bool(getattr(self, "_cloud_offline", False)),
        )
        strip_text = summary["pipeline_strip_text"]
        for attr in ("lbl_queue_pipeline_strip", "lbl_ai_pipeline_strip"):
            lbl = getattr(self, attr, None)
            if lbl is not None:
                lbl.setText(strip_text)
        w_model = str(st.get("whisper_model") or "medium").strip()
        w_dev = str(st.get("whisper_device") or "cpu").strip().upper()
        w_ready = model_is_installed(w_model)
        cuda_dll_missing = False
        if w_dev == "CUDA" and sys.platform == "win32":
            try:
                from core.transcriber import ensure_cuda12_dlls_available

                cuda_dll_missing = not ensure_cuda12_dlls_available()[0]
            except Exception:
                cuda_dll_missing = False
        if cuda_dll_missing:
            ready_suffix = "✓ Ready" if w_ready else "Not downloaded yet"
            w_msg = (
                f"Video Transcription: Local Whisper ({w_model} / "
                f"GPU detected, CUDA 12 DLLs not installed — using CPU) — {ready_suffix}"
            )
            w_color = "#e68619"
        else:
            w_msg = (
                f"Video Transcription: Local Whisper ({w_model} / {w_dev}) — ✓ Ready"
                if w_ready
                else f"Video Transcription: Local Whisper ({w_model} / {w_dev}) — Not downloaded yet"
            )
            w_color = "#2d9d78" if w_ready else "#e68619"
        for attr in ("lbl_hybrid_whisper_status", "lbl_offline_whisper_status"):
            lbl = getattr(self, attr, None)
            if lbl is not None:
                lbl.setText(w_msg)
                lbl.setStyleSheet(f"color: {w_color}; font-weight: 600;")

    def _on_byo_provider_changed(self, *_args) -> None:
        if not hasattr(self, "byo_provider_combo"):
            return
        prov = str(self.byo_provider_combo.currentData() or "groq").strip().lower()
        model_presets = {
            "groq": [
                ("Groq Fast SEO (GPT-OSS 20B)", DEFAULT_GROQ_MODEL or "openai/gpt-oss-20b"),
                ("Groq Fast SEO (Llama 3.3 70B)", "llama-3.3-70b-versatile"),
            ],
            "gemini": [
                ("Google Gemini 2.0 Flash (BYO)", "gemini-2.0-flash"),
                ("Google Gemini 2.5 Flash (BYO)", "gemini-2.5-flash"),
            ],
            "openai": [
                ("OpenAI GPT-4o Mini (BYO)", "gpt-4o-mini"),
                ("OpenAI GPT-4.1 Mini (BYO)", "gpt-4.1-mini"),
            ],
        }
        if hasattr(self, "groq_model_combo"):
            self.groq_model_combo.blockSignals(True)
            self.groq_model_combo.clear()
            for lbl, mid in model_presets.get(prov, model_presets["groq"]):
                self.groq_model_combo.addItem(lbl, mid)
            self.groq_model_combo.blockSignals(False)
        if self._current_engine_mode_key() == "hybrid_byo":
            first_model = model_presets.get(prov, model_presets["groq"])[0][1]
            save_user_settings(execution_mode=EXECUTION_MODE_LOCAL, ai_provider=prov, ai_model=first_model)
        self._refresh_pipeline_strips()

    def _test_byo_key_async(self, *, is_fallback: bool = False) -> None:
        from core.ai_gate import test_byo_key_with_timing

        key_edit = getattr(self, "fallback_key_input" if is_fallback else "key_input", None)
        btn = getattr(self, "btn_test_fallback_key" if is_fallback else "btn_test_primary_key", None)
        lbl = getattr(self, "lbl_fallback_key_test" if is_fallback else "lbl_primary_key_test", None)
        prov = str(self.byo_provider_combo.currentData() or "groq") if hasattr(self, "byo_provider_combo") else "groq"
        raw_key = key_edit.text().strip() if key_edit is not None else ""
        if not raw_key:
            if lbl is not None:
                lbl.setText("Paste an API key first.")
                lbl.setStyleSheet("color: #e68619;")
            return
        if btn is not None:
            btn.setEnabled(False)
        if lbl is not None:
            lbl.setText("Testing connection…")
            lbl.setStyleSheet("color: #94a3b8;")

        class _KeyTestWorker(QThread):
            done = pyqtSignal(bool, str)

            def run(self_w):
                ok, msg, _ms = test_byo_key_with_timing(prov, raw_key, timeout=10.0)
                self_w.done.emit(ok, msg)

        def _finish(ok: bool, msg: str):
            if btn is not None:
                btn.setEnabled(not getattr(self, "_processing_locked", False))
            if lbl is not None:
                if ok:
                    lbl.setText(msg)
                else:
                    from core.error_humanizer import humanize_error

                    lbl.setText(humanize_error(msg, context=f"api_key:{prov}").format_inline())
                lbl.setStyleSheet(f"color: {'#2d9d78' if ok else '#e34850'}; font-weight: 600;")

        worker = _KeyTestWorker(self)
        worker.done.connect(_finish)
        if not hasattr(self, "_conn_test_workers"):
            self._conn_test_workers = []
        self._conn_test_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._conn_test_workers.remove(w) if w in self._conn_test_workers else None)
        worker.start()

    def _check_ollama_async(self) -> None:
        from core.ollama_client import is_running as ollama_is_running, list_installed_models

        btn = getattr(self, "btn_check_ollama", None)
        lbl = getattr(self, "lbl_ollama_check_status", None)
        if btn is not None:
            btn.setEnabled(False)
        if lbl is not None:
            lbl.setText("Checking local Ollama (127.0.0.1:11434)…")
            lbl.setStyleSheet("color: #94a3b8;")

        class _OllamaWorker(QThread):
            done = pyqtSignal(bool, str)

            def run(self_w):
                running, ver = ollama_is_running(timeout=1.0)
                if not running:
                    self_w.done.emit(False, "Ollama is stopped. Open the Models tab to start it.")
                    return
                models = list_installed_models(timeout=1.5)
                names = [str(m.get("name") or "") for m in models if isinstance(m, dict) and m.get("name")]
                summary = f"✓ Ollama v{ver} running · {len(names)} model(s)"
                if names:
                    summary += f": {', '.join(names[:3])}"
                self_w.done.emit(True, summary)

        def _finish(ok: bool, msg: str):
            if btn is not None:
                btn.setEnabled(not getattr(self, "_processing_locked", False))
            if lbl is not None:
                if ok:
                    lbl.setText(msg)
                else:
                    from core.error_humanizer import humanize_error

                    lbl.setText(humanize_error(msg, context="ollama").format_inline())
                lbl.setStyleSheet(f"color: {'#2d9d78' if ok else '#e68619'}; font-weight: 600;")
            self._refresh_pipeline_strips()

        worker = _OllamaWorker(self)
        worker.done.connect(_finish)
        if not hasattr(self, "_conn_test_workers"):
            self._conn_test_workers = []
        self._conn_test_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._conn_test_workers.remove(w) if w in self._conn_test_workers else None)
        worker.start()

    def _on_execution_mode_changed(self, *_args):
        if not hasattr(self, "execution_mode_combo"):
            return
        mode = self.execution_mode_combo.currentData() or EXECUTION_MODE_LOCAL
        self._persist_execution_settings()
        if mode == EXECUTION_MODE_CLOUD:
            self._apply_engine_mode_visibility("cloud")
        else:
            st = load_user_settings()
            mk = "offline_local" if str(st.get("ai_provider") or "").lower() == "ollama" else "hybrid_byo"
            self._apply_engine_mode_visibility(mk)
        self._refresh_cloud_status_bar()
        self._refresh_engine_billing_ui()
        self._refresh_pipeline_strips()
        self._refresh_queue_cost_estimate()
        self._refresh_cloud_skills_panel()

    def _toggle_vidstudio_key_visibility(self):
        if not hasattr(self, "vidstudio_key_input"):
            return
        if self.vidstudio_key_input.echoMode() == QLineEdit.EchoMode.Password:
            self.vidstudio_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_toggle_vidstudio_key.setText("Hide")
        else:
            self.vidstudio_key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_toggle_vidstudio_key.setText("Show")

    def _open_vidstudio_trial(self):
        from core.net_guard import safe_open_url

        safe_open_url(TUBEDESK_TRIAL_URL or "https://tubedesk-cloud.vercel.app/auth")

    def _verify_vidstudio_key(self):
        self._persist_execution_settings()
        key = self.vidstudio_key_input.text().strip() if hasattr(self, "vidstudio_key_input") else ""
        if not key:
            QMessageBox.warning(self, "Missing Key", "Paste a TubeDesk API key (td_live_…) first.")
            return
        if hasattr(self, "lbl_vidstudio_status"):
            self.lbl_vidstudio_status.setText("Verifying…")
        try:
            from core.cloud_client import TubeDeskCloudClient
            settings = load_user_settings()
            client = TubeDeskCloudClient(
                api_key=key,
                base_url=settings.get("tubedesk_cloud_url"),
            )
            status = client.get_account_status()
            self._cloud_account_status = status
            badge = format_account_badge(status)
            if hasattr(self, "lbl_vidstudio_status"):
                self.lbl_vidstudio_status.setText(f"Verified · {badge}")
            if hasattr(self, "lbl_vidstudio_key_masked"):
                self.lbl_vidstudio_key_masked.setText(f"Saved: {mask_api_key(key)}")
            self._refresh_cloud_status_bar()
            self._refresh_engine_billing_ui()
            self._refresh_queue_cost_estimate()
            self._refresh_cloud_skills_panel(force_refresh=True)
            QMessageBox.information(self, "Key Verified", f"TubeDesk Cloud connected.\n\n{badge}")
        except Exception as e:
            from ui.cloud_dialogs import show_cloud_api_error
            if hasattr(self, "lbl_vidstudio_status"):
                self.lbl_vidstudio_status.setText(f"Verify failed: {e}")
            show_cloud_api_error(self, e if isinstance(e, CloudAPIError) else CloudAPIError(str(e), status_code=401))

    def _refresh_cloud_skills_panel(self, force_refresh: bool = False):
        panel = getattr(self, "cloud_skills_panel", None)
        if panel is not None:
            panel.refresh_from_host(force_refresh=force_refresh)

    def _refresh_engine_billing_ui(self):
        cloud = get_execution_mode() == EXECUTION_MODE_CLOUD
        status = self._cloud_account_status
        verified = bool(status)
        if hasattr(self, "lbl_engine_billing_banner"):
            self.lbl_engine_billing_banner.setText(
                format_engine_banner(cloud=cloud, status=status, verified=verified)
            )
        if hasattr(self, "lbl_cloud_pricing"):
            self.lbl_cloud_pricing.setText(
                "Credit pricing: " + format_pricing_reference(status if verified else None)
            )
        if verified and isinstance(status, dict) and hasattr(self, "lbl_vidstudio_status"):
            rem = status.get("credits_remaining")
            if rem is not None:
                self.lbl_vidstudio_status.setText(f"Cloud status: Verified ({rem} cr remaining)")
                self.lbl_vidstudio_status.setStyleSheet("color: #2d9d78; font-weight: 600;")

    def _open_cloud_usage_dialog(self, *_args):
        if get_execution_mode() != EXECUTION_MODE_CLOUD:
            return
        from ui.cloud_dialogs import show_cloud_usage_dialog

        settings = load_user_settings()
        key = ""
        if hasattr(self, "vidstudio_key_input"):
            key = self.vidstudio_key_input.text().strip()
        key = key or (settings.get("tubedesk_api_key") or "")
        if not key:
            QMessageBox.warning(self, "Missing Key", "Paste a TubeDesk API key (td_live_…) first.")
            return
        show_cloud_usage_dialog(
            self,
            api_key=key,
            base_url=settings.get("tubedesk_cloud_url"),
            status=self._cloud_account_status,
        )

    def _ensure_queue_durations(self):
        """Cache duration on queued items for a non-blocking-enough cost estimate."""
        try:
            from core.video_editor import get_video_metadata
        except Exception:
            return
        for video in self.video_queue:
            if video.get("duration"):
                continue
            path = video.get("path") or ""
            if not path:
                continue
            try:
                meta = get_video_metadata(path)
                dur = float(meta.get("duration") or 0.0)
                if dur > 0:
                    video["duration"] = dur
            except Exception:
                continue

    def _refresh_queue_cost_estimate(self):
        if not hasattr(self, "lbl_queue_cost_estimate"):
            return
        if get_execution_mode() != EXECUTION_MODE_CLOUD or not self.video_queue:
            self.lbl_queue_cost_estimate.setText("")
            self.lbl_queue_cost_estimate.setVisible(False)
            return
        selected = [v for v in self.video_queue if v.get("selected", True)]
        if not selected:
            self.lbl_queue_cost_estimate.setText("")
            self.lbl_queue_cost_estimate.setVisible(False)
            return
        self.lbl_queue_cost_estimate.setVisible(True)
        self._ensure_queue_durations()
        do_thumb = True
        if hasattr(self, "chk_auto_thumbnail"):
            do_thumb = self.chk_auto_thumbnail.isChecked()
        t_card = getattr(self, "thumbnail_engine_card", None)
        if t_card is not None:
            t_mode = str(t_card.current_mode() or "browser").lower()
            t_api_prov = str(t_card.current_api_provider() or "cloud").lower()
        else:
            st = load_user_settings()
            t_mode = str(st.get("thumbnail_mode") or "browser").lower()
            t_api_prov = str(st.get("thumbnail_api_provider") or "cloud").lower()
        uses_cloud_thumb = do_thumb and t_mode == "api" and t_api_prov in ("", "cloud")
        est = estimate_queue_credits(
            selected,
            do_transcribe=True,
            do_seo=True,
            do_thumbnail=uses_cloud_thumb,
            status=self._cloud_account_status,
        )
        remaining = None
        if isinstance(self._cloud_account_status, dict):
            remaining = self._cloud_account_status.get("credits_remaining")
        line = (
            f"Cloud estimate · {est['videos']} video(s): "
            f"Transcribe ~{est['transcribe']} cr · SEO ~{est['seo']} cr · "
            f"Thumbnail ~{est['thumbnail']} cr · Total ~{est['total']} cr"
        )
        if remaining is not None:
            line += f"  (you have {remaining} cr)"
        self.lbl_queue_cost_estimate.setText(line)

    def _refresh_cloud_status_bar(self, force: bool = False):
        if not hasattr(self, "lbl_status_cloud") or self.lbl_status_cloud is None:
            return
        from core.ai_gate import get_ai_status

        mode = get_execution_mode()
        if mode != EXECUTION_MODE_CLOUD:
            st = get_ai_status()
            update_cloud_status_label(
                self.lbl_status_cloud,
                active=True,
                text=st["pill_text"],
                tooltip=st["tooltip"],
                clickable=True,
            )
            self._refresh_ai_status_ui()
            return
        if force:
            self._cloud_account_status = None
        status = self._cloud_account_status
        key = load_user_settings().get("tubedesk_api_key") or ""
        if status is None and key and (force or not bool(getattr(self, "_cloud_offline", False))):
            try:
                from core.cloud_client import TubeDeskCloudClient
                settings = load_user_settings()
                status = TubeDeskCloudClient(
                    api_key=key,
                    base_url=settings.get("tubedesk_cloud_url"),
                    timeout=12.0,
                ).get_account_status()
                self._cloud_account_status = status
                self._cloud_offline = False
            except Exception as exc:
                from ui.account_plan_card import is_offline_error
                if is_offline_error(exc):
                    self._cloud_offline = True
                    update_cloud_status_label(
                        self.lbl_status_cloud,
                        active=True,
                        text="Cloud: Offline",
                        tooltip="Offline — waiting for internet (auto-syncs when reconnected)",
                        clickable=True,
                    )
                else:
                    update_cloud_status_label(
                        self.lbl_status_cloud,
                        active=True,
                        text="Cloud · key set · not verified",
                        tooltip="Verify your TubeDesk Cloud key in Settings",
                        clickable=True,
                    )
                self._refresh_engine_billing_ui()
                self._refresh_ai_status_ui()
                self._refresh_queue_cost_estimate()
                return
        if bool(getattr(self, "_cloud_offline", False)):
            bal = status.get("credits_remaining") if isinstance(status, dict) else None
            tip = (
                f"Offline — waiting for internet (auto-syncs when reconnected). Last known balance: {bal} cr."
                if bal is not None
                else "Offline — waiting for internet (auto-syncs when reconnected)."
            )
            update_cloud_status_label(
                self.lbl_status_cloud,
                active=True,
                text="Cloud: Offline",
                tooltip=tip,
                clickable=True,
            )
            self._refresh_engine_billing_ui()
            self._refresh_ai_status_ui()
            self._refresh_queue_cost_estimate()
            return
        update_cloud_status_label(
            self.lbl_status_cloud,
            active=True,
            text=format_account_badge(status) if status else "Cloud · —",
            tooltip=format_cloud_tooltip(status),
            clickable=True,
        )
        self._refresh_engine_billing_ui()
        self._refresh_ai_status_ui()
        self._refresh_queue_cost_estimate()

    # ----------------------------------------------------------------------
    # BROWSER LOGIN LAUNCHERS (Native Chrome/Edge — no automation flags)
    # ----------------------------------------------------------------------
    def _launch_browser_provider_login(self, provider: str):
        from core.browser_session import launch_native_login_browser

        label = "Google Gemini" if provider == "gemini" else "ChatGPT"
        self._log(f"Opening native browser for {label} sign-in...", "info")
        ok, msg = launch_native_login_browser(provider)
        if not ok:
            self._log(f"Failed to launch {label} browser: {msg}", "error")
            QMessageBox.warning(self, f"{label} Browser Unavailable", msg)
            return
        self._log(msg, "success")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(f"{label} Sign-In")
        box.setText(
            f"A clean browser window has opened for {label}.\n\n"
            f"1. Sign in to your {label} account normally.\n"
            f"2. Click 'Verify Session Now' below — TubeDesk will automatically close the sign-in window, "
            f"save your cookies, and verify your session."
        )
        btn_verify = box.addButton("Verify Session Now", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == btn_verify and hasattr(self, "thumbnail_engine_card"):
            self.thumbnail_engine_card.verify_provider_session(provider)

    def _launch_chatgpt_login(self):
        self._launch_browser_provider_login("chatgpt")

    def _launch_gemini_login(self):
        self._launch_browser_provider_login("gemini")

    @staticmethod
    def _is_tubedesk_portal_running(host: str, port: int) -> bool:
        import urllib.request

        try:
            with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=0.8) as resp:
                if resp.status != 200:
                    return False
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                return isinstance(data, dict) and data.get("service") == "TubeDesk Insights Portal"
        except Exception:
            return False

    def _pick_portal_port(self, host: str = "127.0.0.1", preferred: int = 8000) -> tuple[int, bool]:
        import socket

        candidates = []
        last_port = getattr(self, "_portal_port", None)
        if isinstance(last_port, int) and 1024 <= last_port <= 65535:
            candidates.append(last_port)
        if preferred not in candidates:
            candidates.append(preferred)

        for p in candidates:
            if self._is_tubedesk_portal_running(host, p):
                return p, True

        for p in [preferred, *range(8001, 8016)]:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.25)
                try:
                    sock.bind((host, p))
                    return p, False
                except OSError:
                    if self._is_tubedesk_portal_running(host, p):
                        return p, True
        return preferred, False

    def _open_ai_portal(self):
        """Launches the FastAPI YouTube Growth Studio Portal and opens it in default browser."""
        import webbrowser
        from core.app_paths import bundle_root, is_frozen, user_data_root

        try:
            from core.telemetry import track_event

            track_event("funnel_step", step="insights_opened")
        except Exception:
            pass

        host = "127.0.0.1"
        port, is_running = self._pick_portal_port(host=host, preferred=8000)
        url = f"http://{host}:{port}"
        self._portal_port = port

        if not is_running:
            try:
                from core.win_process import console_python, windows_no_window_kwargs
                if is_frozen():
                    cmd = [sys.executable, "--portal-server"]
                    cwd = str(user_data_root())
                else:
                    cmd = [console_python(), "-m", "uvicorn", "portal.server:app", "--host", host, "--port", str(port)]
                    cwd = str(bundle_root())
                env = os.environ.copy()
                env["TUBEDESK_PORTAL_PORT"] = str(port)
                self.portal_process = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=env,
                    **windows_no_window_kwargs(),
                )
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    if self._is_tubedesk_portal_running(host, port):
                        break
                    if self.portal_process.poll() is not None:
                        break
                    time.sleep(0.15)
            except Exception as e:
                if hasattr(self, "_log"):
                    self._log(f"Error launching AI Portal server: {e}", "error")

        from core.net_guard import safe_open_url

        safe_open_url(url)

    def changeEvent(self, event):
        """Reload Channel DNA & channel chip if modified externally (e.g. via Insights Portal)."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowActivate:
            dna_w = getattr(self, "channel_dna_widget", None)
            if dna_w is not None and hasattr(dna_w, "reload_if_modified_externally"):
                if dna_w.reload_if_modified_externally():
                    if hasattr(self, "_refresh_channel_chip"):
                        self._refresh_channel_chip()
                    self._refresh_empty_state_checklist()
            if hasattr(self, "account_plan_card"):
                self.account_plan_card.maybe_refresh_on_focus()

    def prepare_for_update_exit(self) -> None:
        """Stop portal server, timers, and background workers cleanly before installer runs."""
        if getattr(self, "_shutdown_prepared", False):
            return
        self._shutdown_prepared = True
        if hasattr(self, "portal_process") and self.portal_process:
            proc = self.portal_process
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            self.portal_process = None
        if hasattr(self, "monitor_timer") and self.monitor_timer.isActive():
            self.monitor_timer.stop()
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(1500)
        if self.upload_worker and self.upload_worker.isRunning():
            self.upload_worker.cancel()
            self.upload_worker.wait(1500)
        for attr in ("auth_worker", "pack_worker", "_cloud_bar_worker", "_stats_worker", "_video_optimize_worker"):
            w = getattr(self, attr, None)
            if w is not None and w.isRunning():
                if hasattr(w, "cancel"):
                    try:
                        w.cancel()
                    except Exception:
                        pass
                w.wait(2000)
        for conn_w in list(getattr(self, "_conn_test_workers", []) or []):
            if conn_w is not None and conn_w.isRunning():
                conn_w.wait(2000)
        if hasattr(self, "account_plan_card"):
            self.account_plan_card.shutdown_workers()
        if hasattr(self, "thumbnail_engine_card"):
            self.thumbnail_engine_card.shutdown_workers()
        if hasattr(self, "models_hub"):
            self.models_hub.shutdown_workers()
        upd_worker = getattr(self, "_update_check_worker", None)
        if upd_worker is not None and upd_worker.isRunning():
            upd_worker.wait(1500)
        mm = getattr(self, "model_manager", None)
        if mm is not None and getattr(mm, "_worker", None) is not None and mm._worker.isRunning():
            mm._worker.cancel()
            mm._worker.wait(1500)
        if mm is not None and getattr(mm, "_scan", None) is not None and mm._scan.isRunning():
            mm._scan.wait(2500)
        hw = getattr(self, "_hw_apply_worker", None)
        if hw is not None and hw.isRunning():
            hw.wait(2500)
        panel = getattr(self, "cloud_skills_panel", None)
        if panel is not None:
            for worker_name in ("_list_worker", "_run_worker"):
                worker = getattr(panel, worker_name, None)
                if worker is not None and worker.isRunning():
                    worker.wait(2500)
        try:
            from core.telemetry import flush_telemetry

            flush_telemetry(sync=False)
        except Exception:
            pass

    def closeEvent(self, event):
        """Clean up background timers and workers when window closes."""
        self.prepare_for_update_exit()
        event.accept()


def launch_pyqt(app=None, splash=None):
    created_app = app is None
    if app is None:
        app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle(QStyleFactory.create("Fusion"))

    font = QFont("Segoe UI", 10)
    font.setFamilies(["Segoe UI", "Nirmala UI", "Noto Sans Bengali"])
    app.setFont(font)

    try:
        from config import APP_ICON_FILE
        from PyQt6.QtGui import QIcon
        if APP_ICON_FILE.exists():
            app.setWindowIcon(QIcon(str(APP_ICON_FILE)))
    except Exception:
        pass

    window = DesktopMainWindow()
    window.show()
    if splash is not None:
        splash.finish()

    skip_wizard = (
        os.getenv("TUBEDESK_SKIP_WIZARD") or os.getenv("VIDSTUDIO_SKIP_WIZARD") or ""
    ).strip() in ("1", "true", "yes")
    if not skip_wizard:
        try:
            from core.user_settings import is_onboarding_completed
            if not is_onboarding_completed():
                QTimer.singleShot(0, window._open_setup_wizard)
        except Exception:
            pass

    sys.exit(app.exec())
    return created_app


main = launch_pyqt

if __name__ == "__main__":
    launch_pyqt()
