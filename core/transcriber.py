import os
import re
import subprocess
import sys
import gc
import wave
import unicodedata
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable, Tuple


def load_audio_float32_16k(audio_path: str, sample_rate: int = 16000):
    """Decode audio into a mono float32 NumPy array at 16 kHz without PyAV ``metadata_errors``.

    1. For 16-bit PCM ``.wav`` files at ``sample_rate`` (e.g. TubeDesk's cleaned speech WAV),
       reads directly via Python stdlib ``wave`` + ``numpy`` (zero subprocess, zero PyAV).
    2. For other formats or sample rates, decodes via bundled FFmpeg piping raw ``s16le`` PCM.
    """
    import numpy as np

    path = Path(audio_path)
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                n_channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                rate = wf.getframerate()
                if sampwidth == 2 and rate == sample_rate and n_channels in (1, 2):
                    raw = wf.readframes(wf.getnframes())
                    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    if n_channels == 2 and pcm.size >= 2:
                        pcm = pcm[: (pcm.size // 2) * 2].reshape(-1, 2).mean(axis=1)
                    return np.ascontiguousarray(pcm, dtype=np.float32)
        except Exception:
            pass

    from core.video_editor import get_ffmpeg_path
    from core.win_process import windows_no_window_kwargs

    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        raise FileNotFoundError(
            "FFmpeg not found — cannot decode non-16kHz/non-WAV audio without PyAV."
        )
    cmd = [
        ffmpeg,
        "-nostdin",
        "-threads",
        "0",
        "-i",
        str(path),
        "-f",
        "s16le",
        "-ac",
        "1",
        "-acodec",
        "pcm_s16le",
        "-ar",
        str(int(sample_rate)),
        "-",
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        check=False,
        timeout=600,
        **windows_no_window_kwargs(),
    )
    if proc.returncode != 0 or not proc.stdout:
        err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()[-240:]
        raise RuntimeError(f"FFmpeg audio decode failed: {err or f'exit {proc.returncode}'}")
    pcm = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    return np.ascontiguousarray(pcm, dtype=np.float32)


def setup_cuda_dlls():
    """
    Auto-detect and register NVIDIA CUDA/cuDNN DLL paths on Windows.
    This resolves the common 'cublas64_12.dll not found' error in ctranslate2/faster-whisper.
    """
    if sys.platform == "win32":
        try:
            import site
            site_packages = site.getsitepackages()
            if hasattr(site, "getusersitepackages"):
                site_packages.append(site.getusersitepackages())
            
            # Common paths where pip installs nvidia wheels
            dll_subdirs = [
                os.path.join("nvidia", "cublas", "bin"),
                os.path.join("nvidia", "cudnn", "bin"),
                os.path.join("nvidia", "cuda_runtime", "bin"),
                os.path.join("torch", "lib"),
            ]
            
            for sp in site_packages:
                for subdir in dll_subdirs:
                    target_dir = os.path.join(sp, subdir)
                    if os.path.isdir(target_dir):
                        try:
                            os.add_dll_directory(target_dir)
                            # Also prepend to PATH for subprocesses
                            os.environ["PATH"] = target_dir + os.pathsep + os.environ.get("PATH", "")
                        except Exception:
                            pass
        except Exception:
            pass


# Initialize DLL directories before importing ctranslate2/faster-whisper
setup_cuda_dlls()

try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None


# ==============================================================================
# UNICODE SCRIPT RANGES — only Bengali + Latin (English) + Common are allowed
# ==============================================================================
# These regex patterns match characters from scripts that Whisper hallucinates
# when transcribing Bengali (Banglish) audio with code-switching.
_GARBAGE_SCRIPT_PATTERN = re.compile(
    r'['
    r'\u0C00-\u0C7F'   # Telugu
    r'\u0C80-\u0CFF'   # Kannada
    r'\u0B80-\u0BFF'   # Tamil
    r'\u0D00-\u0D7F'   # Malayalam
    r'\u0B00-\u0B7F'   # Odia
    r'\u0A80-\u0AFF'   # Gujarati
    r'\u0A00-\u0A7F'   # Gurmukhi (Punjabi)
    r'\u0900-\u097F'   # Devanagari (Hindi/Sanskrit) — ONLY stripped when language is "bn"
    r'\u1780-\u17FF'   # Khmer
    r'\u0E00-\u0E7F'   # Thai
    r'\u0E80-\u0EFF'   # Lao
    r'\u1000-\u109F'   # Myanmar
    r'\u0F00-\u0FFF'   # Tibetan
    r'\u1200-\u137F'   # Ethiopic
    r'\u0600-\u06FF'   # Arabic (unlikely but possible)
    r'\u3040-\u309F'   # Hiragana
    r'\u30A0-\u30FF'   # Katakana
    r'\u4E00-\u9FFF'   # CJK
    r']+'
)

# Bengali script range for validation
_BENGALI_RANGE = re.compile(r'[\u0980-\u09FF]')
_LATIN_RANGE = re.compile(r'[A-Za-z]')


def clean_transcript_script(text: str, target_language: str = "auto") -> str:
    """
    Removes hallucinated non-target script characters and repeating loops from Whisper output.

    - When target is Bengali ("bn"), only Bengali script (U+0980-U+09FF), Latin, digits,
      and common punctuation are preserved so Indic/CJK hallucinations are stripped.
    - When target is English ("en"), non-ASCII script artifacts are stripped.
    - For ALL other languages (Hindi, Arabic, Japanese, Korean, Chinese, Russian, Urdu,
      Spanish, French, German, Auto-Detect, etc.), native Unicode scripts are preserved
      intact while collapsing obvious repeating hallucination loops.
    """
    if not text or not isinstance(text, str):
        return ""

    lang = str(target_language or "auto").strip().lower()

    if lang == "en":
        cleaned = re.sub(r'[^\x00-\x7F\s]', '', text)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned

    if lang == "bn":
        # For Bengali: strip hallucinated non-Bengali Indic/Asian scripts, keep Bengali + Latin
        cleaned = _GARBAGE_SCRIPT_PATTERN.sub('', text)
        cleaned = re.sub(r'(.{1,4}?)\1{3,}', r'\1', cleaned)
        cleaned = re.sub(r'(\S+)(?:\s+\1){1,}', r'\1', cleaned)
        cleaned = re.sub(r'(\S+\s+\S+)(?:\s+\1){1,}', r'\1', cleaned)
        cleaned = re.sub(r'[\u09BC\u09CD\u09C1\u09C2\u09C3\u09C7\u09C8\u09CB\u09CC]{2,}', '', cleaned)
        cleaned = re.sub(r'(?:\s|^)[^\w\s]{1,2}(?:\s|$)', ' ', cleaned)
        cleaned = re.sub(r'(?:\s|^)[ক-হ](?:\s|$)', ' ', cleaned)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        cleaned = re.sub(r'^[,.\-;:!?\s]+', '', cleaned)
        cleaned = re.sub(r'[,.\-;:!?\s]+$', '', cleaned)
        return cleaned.strip()

    # Global languages & Auto-Detect: preserve ALL native scripts (Devanagari, Arabic, CJK,
    # Hangul, Cyrillic, Latin with accents, etc.) and only collapse repeating loops.
    cleaned = re.sub(r'(\S+)(?:\s+\1){2,}', r'\1', text)
    cleaned = re.sub(r'(\S+\s+\S+)(?:\s+\1){2,}', r'\1', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    cleaned = re.sub(r'^[,.\-;:!?\s]+', '', cleaned)
    cleaned = re.sub(r'[,.\-;:!?\s]+$', '', cleaned)
    return cleaned.strip()


def is_garbage_segment(text: str, target_language: str = "auto") -> bool:
    """
    Heuristic check: returns True if a segment is mostly garbage/hallucination/pause noise.
    """
    if not text or len(text.strip()) < 2:
        return True

    lang = str(target_language or "auto").strip().lower()
    cleaned = clean_transcript_script(text, lang)
    if len(cleaned) < 2:
        return True

    # Count real letters across all Unicode scripts
    if lang == "bn":
        if len(cleaned) < 3:
            return True
        meaningful_letters = len(re.findall(r'[\u0985-\u09B9\u09CE\u09DC-\u09DFA-Za-z0-9]', cleaned))
        if meaningful_letters < 3:
            return True
        unique_chars = set(cleaned.replace(" ", ""))
        if len(unique_chars) < 3 and len(cleaned) > 8:
            return True
        has_bengali = bool(_BENGALI_RANGE.search(cleaned))
        has_latin = bool(_LATIN_RANGE.search(cleaned))
        if not has_bengali and not has_latin:
            return True
        return False

    meaningful_letters = sum(1 for ch in cleaned if ch.isalnum())
    min_letters = 2 if lang in ("zh", "ja", "ko") else 3
    if meaningful_letters < min_letters:
        return True

    unique_chars = set(cleaned.replace(" ", ""))
    if len(unique_chars) < 3 and len(cleaned) > 8:
        return True

    return False


_PHANTOM_TAIL_PHRASES = (
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "subtitles by",
    "transcribed by",
    "amara.org",
)


def _collapse_ngram_loops(text: str) -> str:
    """Collapse repeating 2-5 word n-gram hallucination loops while preserving natural phrasing."""
    words = text.split()
    if len(words) < 6:
        return text
    for n in (5, 4, 3, 2):
        changed = True
        while changed:
            changed = False
            i = 0
            out: List[str] = []
            while i < len(words):
                if i + 3 * n <= len(words):
                    phrase = [w.lower() for w in words[i : i + n]]
                    repeats = 1
                    while (
                        i + (repeats + 1) * n <= len(words)
                        and [w.lower() for w in words[i + repeats * n : i + (repeats + 1) * n]] == phrase
                    ):
                        repeats += 1
                    if repeats >= 3:
                        out.extend(words[i : i + n])
                        i += repeats * n
                        changed = True
                        continue
                out.append(words[i])
                i += 1
            words = out
    return " ".join(words)


def sanitize_transcript_segments(
    segments: List[Dict[str, Any]],
    target_language: str = "auto",
) -> Tuple[List[Dict[str, Any]], int]:
    """Drop zero-duration phantom segments, collapse repeating n-gram loops, and strip silence-tail hallucinations.

    Preserves exact start/end/timestamp values for all legitimate segments.
    """
    if not segments:
        return [], 0
    cleaned_list: List[Dict[str, Any]] = []
    removed = 0
    total = len(segments)
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            removed += 1
            continue
        start = float(seg.get("start") or 0.0)
        end = float(seg.get("end") or start)
        duration = end - start
        raw_text = str(seg.get("text") or "").strip()
        if not raw_text or duration <= 0.02:
            removed += 1
            continue

        de_looped = _collapse_ngram_loops(clean_transcript_script(raw_text, target_language))
        if not de_looped or is_garbage_segment(de_looped, target_language):
            removed += 1
            continue

        # Drop abnormal repetition bursts (>8.5 words/sec with low lexical diversity)
        words = de_looped.split()
        if duration > 0.2 and len(words) >= 6:
            wps = len(words) / duration
            uniq_ratio = len({w.lower() for w in words}) / max(1, len(words))
            if wps > 8.5 and uniq_ratio < 0.45:
                removed += 1
                continue

        # Drop classic Whisper phantom tail lines on short isolated end/start segments
        low = de_looped.lower().strip(" .!,?")
        if (idx == 0 or idx >= total - 2) and duration <= 3.5 and any(
            low == ph or low.startswith(ph) for ph in _PHANTOM_TAIL_PHRASES
        ) and len(words) <= 6:
            removed += 1
            continue

        item = dict(seg)
        item["text"] = de_looped
        if not item.get("timestamp"):
            item["timestamp"] = format_timestamp(start)
        cleaned_list.append(item)

    return cleaned_list, removed


def format_timestamp(seconds: float) -> str:
    """Format seconds into HH:MM:SS or MM:SS for YouTube timestamps."""
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class VideoTranscriber:
    def __init__(
        self,
        model_size: str = "large-v3",
        device: str = "cuda",
        compute_type: str = "float16",
        download_root: Optional[str] = None
    ):
        if WhisperModel is None:
            raise ImportError(
                "faster-whisper is not installed. Please run: pip install faster-whisper"
            )

        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.download_root = download_root
        self.model: Optional[WhisperModel] = None

    def load_model(self, progress_callback: Optional[Callable[[float, str], None]] = None) -> None:
        """Loads the Whisper model into GPU/CPU memory."""
        if self.model is not None:
            return

        if progress_callback:
            progress_callback(0.02, f"Loading Whisper model '{self.model_size}' on {self.device.upper()} ({self.compute_type})... (Downloading weights from HuggingFace if first time)")

        try:
            model_ref, download_root = self._resolve_model_load()
            self.model = WhisperModel(
                model_size_or_path=model_ref,
                device=self.device,
                compute_type=self.compute_type,
                download_root=download_root,
            )
            if progress_callback:
                progress_callback(0.05, f"Whisper model '{self.model_size}' loaded successfully on {self.device.upper()}.")
            try:
                from core.runtime_models import register_transcriber

                register_transcriber(self)
            except Exception:
                pass
        except Exception as e:
            # Fallback to CPU if CUDA fails
            if self.device == "cuda":
                msg = f"CUDA initialization failed ({e}). Falling back to CPU with int8."
                print(f"[Warning] {msg}")
                if progress_callback:
                    progress_callback(0.03, f"⚠️ {msg}")
                self.device = "cpu"
                self.compute_type = "int8"
                model_ref, download_root = self._resolve_model_load()
                self.model = WhisperModel(
                    model_size_or_path=model_ref,
                    device="cpu",
                    compute_type="int8",
                    download_root=download_root,
                )
            else:
                raise e

    def _resolve_model_load(self):
        """Use data/models/<name>/ when model.bin exists; otherwise HF cache / id."""
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")
        try:
            from core.model_manager import resolve_whisper_model_path

            model_ref = resolve_whisper_model_path(self.model_size)
        except Exception:
            model_ref = self.model_size
        download_root = self.download_root
        return model_ref, download_root

    def transcribe(
        self,
        video_path: str,
        beam_size: int = 5,
        language: Optional[str] = None,
        initial_prompt: Optional[str] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None,
        check_cancel: Optional[Callable[[], bool]] = None,
        stream_callback: Optional[Callable[[int, str, str, str], None]] = None,
    ) -> Dict[str, Any]:
        """
        Transcribes audio with anti-hallucination, script locking, and code-switching preservation.
        """
        if not os.path.exists(video_path):
            raise FileNotFoundError(f"Video file not found: {video_path}")

        self.load_model(progress_callback=progress_callback)

        if progress_callback:
            progress_callback(0.05, f"Starting transcription for {Path(video_path).name}...")

        # If language is 'auto' or 'Auto-Detect', pass None for auto detection
        lang_param = None if (language in (None, "auto", "Auto-Detect")) else language

        vad_params = dict(
            threshold=0.38,
            min_speech_duration_ms=200,
            min_silence_duration_ms=700,
            speech_pad_ms=450,
        )
        base_kwargs = dict(
            beam_size=beam_size,
            language=lang_param,
            initial_prompt=initial_prompt,
            condition_on_previous_text=False,          # Prevents loop cascading
            temperature=[0.0, 0.2, 0.4, 0.6, 0.8],     # Official fallback breaks out of repetition traps
            compression_ratio_threshold=2.4,           # Drops repetitive noise
            repetition_penalty=1.1,                    # Penalizes repeating tokens
            no_repeat_ngram_size=3,                    # Prevents 3-gram loops
            log_prob_threshold=-1.0,
            no_speech_threshold=0.6,                   # Standard silence threshold
        )
        # Decode audio to float32 NumPy 16 kHz mono so faster-whisper NEVER invokes
        # PyAV's av.open(..., metadata_errors="ignore") which crashes on incompatible av builds.
        audio_input: Any = video_path
        try:
            audio_input = load_audio_float32_16k(video_path)
        except FileNotFoundError:
            # Only fall back to raw path if FFmpeg is missing on a non-WAV file.
            audio_input = video_path
        except Exception as decode_err:
            if progress_callback:
                progress_callback(0.055, f"ℹ️ Audio array pre-decode notice ({str(decode_err)[:80]}), using direct path…")
            audio_input = video_path

        try:
            segments_generator, info = self.model.transcribe(
                audio_input,
                vad_filter=True,
                vad_parameters=vad_params,
                **base_kwargs,
            )
            vad_used = True
        except Exception as vad_err:
            if progress_callback:
                progress_callback(0.06, f"ℹ️ Silero VAD unavailable ({str(vad_err)[:60]}), continuing without VAD…")
            segments_generator, info = self.model.transcribe(
                audio_input,
                vad_filter=False,
                **base_kwargs,
            )
            vad_used = False

        total_duration = info.duration if info.duration > 0 else 1.0
        detected_language = info.language
        effective_lang = lang_param or detected_language or "auto"

        segments_list = []
        full_text_parts = []
        timestamped_parts = []
        garbage_count = 0

        for segment in segments_generator:
            if check_cancel and check_cancel():
                raise InterruptedError("Transcription cancelled by user.")

            raw_text = segment.text.strip()
            
            # Skip empty segments
            if not raw_text:
                continue

            # POST-PROCESSING: Clean script hallucinations
            clean_seg_text = clean_transcript_script(raw_text, effective_lang)
            
            # Skip garbage/hallucinated segments
            if is_garbage_segment(clean_seg_text, effective_lang):
                garbage_count += 1
                continue

            formatted_time = format_timestamp(segment.start)
            formatted_end = format_timestamp(segment.end)

            seg_data = {
                "start": segment.start,
                "end": segment.end,
                "timestamp": formatted_time,
                "text": clean_seg_text
            }
            segments_list.append(seg_data)
            full_text_parts.append(clean_seg_text)
            timestamped_parts.append(f"[{formatted_time}] {clean_seg_text}")

            if stream_callback:
                try:
                    stream_callback(len(segments_list), formatted_time, formatted_end, clean_seg_text)
                except Exception:
                    pass

            if progress_callback and total_duration > 0:
                current_pct = min(0.95, 0.05 + 0.90 * (segment.end / total_duration))
                progress_callback(current_pct, f"Transcribing [{formatted_time}]: {clean_seg_text[:40]}...")

        segments_list, extra_removed = sanitize_transcript_segments(segments_list, effective_lang)
        garbage_count += extra_removed

        if garbage_count > 0 and progress_callback:
            progress_callback(0.96, f"🧹 Filtered {garbage_count} hallucinated/garbage segment(s)")

        if progress_callback:
            progress_callback(1.0, "Transcription completed successfully!")

        full_text = " ".join(s["text"] for s in segments_list)
        timestamped_text = "\n".join(f"[{s['timestamp']}] {s['text']}" for s in segments_list)

        return {
            "text": full_text,
            "segments": segments_list,
            "timestamped_text": timestamped_text,
            "duration": total_duration,
            "language": detected_language or language or "auto",
            "device_used": self.device,
            "vad_used": vad_used,
            "garbage_segments_filtered": garbage_count,
        }

    def unload(self):
        """Unload model from VRAM/RAM to free up resources."""
        try:
            from core.runtime_models import unregister_transcriber

            unregister_transcriber(self)
        except Exception:
            pass
        if self.model is not None:
            del self.model
            self.model = None
            gc.collect()
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except ImportError:
                pass
