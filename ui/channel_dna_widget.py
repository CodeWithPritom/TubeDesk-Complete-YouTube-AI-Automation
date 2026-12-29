"""
Set-Once Channel DNA profile editor + 1-Click AI Optimize + YouTube Auto-Analyze.

Keeps creator personalization isolated per channel workspace and keeps
ui/desktop_app.py thin.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.ai_gate import get_active_byo_credentials
from core.channel_analyzer import (
    analyze_channel_dna_from_snapshot,
    fetch_youtube_channel_snapshot,
    is_channel_dna_blank,
)
from core.channel_dna import (
    DEFAULT_LANGUAGES,
    DEFAULT_VOICE_TONES,
    load_channel_dna,
    optimize_channel_dna_with_ai,
    save_channel_dna,
)
from core.provider_router import generate_seo_for_mode
from core.user_settings import load_user_settings
from ui.ai_connect_dialog import ensure_ai_ready


class _ProfileOptimizeWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, dna_input: Dict[str, Any], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.dna_input = dict(dna_input)

    def run(self) -> None:
        try:
            optimized = optimize_channel_dna_with_ai(self.dna_input)
            self.finished_ok.emit(optimized)
        except Exception as exc:
            self.failed.emit(str(exc))


class _YouTubeAnalyzeWorker(QThread):
    """Fetch channel + last 15 videos from YouTube Data API v3 and run No-AI/AI extraction."""

    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)

    def run(self) -> None:
        try:
            snapshot = fetch_youtube_channel_snapshot(max_videos=15)
            result = analyze_channel_dna_from_snapshot(snapshot, download_avatar=True)
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class VideoOptimizeWorker(QThread):
    """Run 1-Click AI SEO optimization on an already-transcribed video."""

    finished_ok = pyqtSignal(int, dict)
    failed = pyqtSignal(str)

    def __init__(
        self,
        *,
        video_index: int,
        filename: str,
        transcript: str,
        duration_seconds: float = 0.0,
        custom_instructions: str = "",
        language: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.video_index = video_index
        self.filename = filename
        self.transcript = transcript
        self.duration_seconds = duration_seconds
        self.custom_instructions = custom_instructions
        self.language = language

    def run(self) -> None:
        try:
            settings = load_user_settings()
            mode = settings.get("execution_mode") or "local_byok"
            creds = get_active_byo_credentials()
            keys = [k for k in (creds.get("api_key"), creds.get("fallback_key")) if k]
            seo_result, _ = generate_seo_for_mode(
                mode=mode,
                filename=self.filename,
                timestamped_transcript=self.transcript,
                video_duration_seconds=self.duration_seconds,
                extra_instructions=self.custom_instructions,
                groq_keys=keys,
                groq_model=creds.get("model") or "",
                byo_provider=creds.get("provider") or "groq",
                language=self.language,
                tubedesk_api_key=settings.get("tubedesk_api_key") or "",
                cloud_url=settings.get("tubedesk_cloud_url"),
            )
            self.finished_ok.emit(self.video_index, seo_result)
        except Exception as exc:
            self.failed.emit(str(exc))


class ChannelDNAWidget(QWidget):
    """Set-once creator Channel DNA card inside Settings → Channel DNA."""

    profile_saved = pyqtSignal()

    def __init__(self, host: Any):
        super().__init__(host)
        self.host = host
        self._opt_worker: Optional[_ProfileOptimizeWorker] = None
        self._yt_worker: Optional[_YouTubeAnalyzeWorker] = None
        self._revert_snapshot: Optional[Dict[str, Any]] = None
        self._active_channel_id = ""
        self._last_mtime_ns = (0, 0)
        self._build_ui()
        self.reload_from_workspace()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        intro_card = QFrame()
        intro_card.setObjectName("panelCard")
        intro_layout = QHBoxLayout(intro_card)
        intro_layout.setContentsMargins(14, 12, 14, 12)
        intro_layout.setSpacing(10)
        text_col = QVBoxLayout()
        title = QLabel("Channel DNA — Set Once, Use Forever")
        title.setStyleSheet("font-size: 15px; font-weight: 700;")
        desc = QLabel(
            "Tell TubeDesk who you create for once. Every title, description, tag set, "
            "and Creator Skill automatically matches this channel's voice."
        )
        desc.setWordWrap(True)
        desc.setObjectName("statusLabel")
        text_col.addWidget(title)
        text_col.addWidget(desc)
        intro_layout.addLayout(text_col, 1)

        btn_col = QHBoxLayout()
        btn_col.setSpacing(8)
        self.btn_sync_youtube = QPushButton("Sync && Analyze from YouTube")
        self.btn_sync_youtube.setObjectName("actionBtn")
        self.btn_sync_youtube.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sync_youtube.setFixedHeight(36)
        self.btn_sync_youtube.clicked.connect(self._on_sync_youtube_clicked)
        btn_col.addWidget(self.btn_sync_youtube)

        self.btn_optimize_profile = QPushButton("✨ Optimize Profile with AI")
        self.btn_optimize_profile.setObjectName("primaryBtn")
        self.btn_optimize_profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_optimize_profile.setFixedHeight(36)
        self.btn_optimize_profile.clicked.connect(self._on_optimize_clicked)
        btn_col.addWidget(self.btn_optimize_profile)
        intro_layout.addLayout(btn_col)
        root.addWidget(intro_card)

        # Inline non-destructive sync / auto-fill banner
        self.sync_banner = QFrame()
        self.sync_banner.setObjectName("infoCallout")
        s_lay = QHBoxLayout(self.sync_banner)
        s_lay.setContentsMargins(12, 9, 12, 9)
        s_lay.setSpacing(10)
        self.lbl_sync_banner = QLabel("")
        self.lbl_sync_banner.setWordWrap(True)
        s_lay.addWidget(self.lbl_sync_banner, 1)

        self.btn_banner_sync = QPushButton("Sync && Analyze from YouTube")
        self.btn_banner_sync.setObjectName("actionBtn")
        self.btn_banner_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_sync.setVisible(False)
        self.btn_banner_sync.clicked.connect(self._on_sync_youtube_clicked)
        s_lay.addWidget(self.btn_banner_sync)

        self.btn_banner_revert = QPushButton("Revert")
        self.btn_banner_revert.setObjectName("ghostBtn")
        self.btn_banner_revert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_revert.setVisible(False)
        self.btn_banner_revert.clicked.connect(self._on_revert_clicked)
        s_lay.addWidget(self.btn_banner_revert)

        self.sync_banner.setVisible(False)
        root.addWidget(self.sync_banner)

        form_card = QFrame()
        form_card.setObjectName("panelCard")
        grid = QGridLayout(form_card)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        grid.addWidget(QLabel("Channel Name"), 0, 0)
        self.txt_channel_name = QLineEdit()
        self.txt_channel_name.setPlaceholderText("e.g. PixelCraft Studio")
        grid.addWidget(self.txt_channel_name, 0, 1)

        grid.addWidget(QLabel("Niche / Topic"), 0, 2)
        self.txt_niche = QLineEdit()
        self.txt_niche.setPlaceholderText("e.g. Tech Reviews, Gaming, Cooking, Tutorials")
        grid.addWidget(self.txt_niche, 0, 3)

        grid.addWidget(QLabel("Primary Language"), 1, 0)
        self.combo_language = QComboBox()
        self.combo_language.setEditable(True)
        self.combo_language.addItems(DEFAULT_LANGUAGES)
        self.combo_language.currentTextChanged.connect(self._update_language_hint)
        grid.addWidget(self.combo_language, 1, 1)

        grid.addWidget(QLabel("Voice / Tone"), 1, 2)
        self.combo_tone = QComboBox()
        self.combo_tone.addItems(DEFAULT_VOICE_TONES)
        grid.addWidget(self.combo_tone, 1, 3)

        grid.addWidget(QLabel("Target Audience"), 2, 0)
        self.txt_audience = QLineEdit()
        self.txt_audience.setPlaceholderText("e.g. Beginners buying their first camera")
        grid.addWidget(self.txt_audience, 2, 1)

        grid.addWidget(QLabel("Thumbnail Style"), 2, 2)
        self.txt_thumbnail_style = QLineEdit()
        self.txt_thumbnail_style.setPlaceholderText("e.g. Clean minimal shot, expressive face, bold 2-word text")
        grid.addWidget(self.txt_thumbnail_style, 2, 3)

        grid.addWidget(QLabel("Rough Notes / Sample Idea"), 3, 0, Qt.AlignmentFlag.AlignTop)
        self.txt_rough_notes = QTextEdit()
        self.txt_rough_notes.setMaximumHeight(74)
        _ml_font = self.txt_rough_notes.font()
        _ml_font.setFamilies(["Segoe UI", "Nirmala UI", "Noto Sans Bengali"])
        self.txt_rough_notes.setFont(_ml_font)
        self.txt_rough_notes.setPlaceholderText(
            "Jot rough notes about your channel, style, or a sample video — then click ✨ Optimize Profile with AI."
        )
        grid.addWidget(self.txt_rough_notes, 3, 1, 1, 3)

        lang_hint_row = QHBoxLayout()
        self.lbl_lang_compat = QLabel("")
        self.lbl_lang_compat.setObjectName("statusLabel")
        self.lbl_lang_compat.setWordWrap(True)
        lang_hint_row.addWidget(self.lbl_lang_compat, 1)
        self.btn_lang_guide = QPushButton("Supported languages && help")
        self.btn_lang_guide.setObjectName("ghostBtn")
        self.btn_lang_guide.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lang_guide.clicked.connect(self._open_language_guide)
        lang_hint_row.addWidget(self.btn_lang_guide)
        grid.addLayout(lang_hint_row, 4, 0, 1, 4)
        self._update_language_hint()

        root.addWidget(form_card)

        result_card = QFrame()
        result_card.setObjectName("panelCard")
        rgrid = QGridLayout(result_card)
        rgrid.setContentsMargins(14, 12, 14, 12)
        rgrid.setHorizontalSpacing(14)
        rgrid.setVerticalSpacing(8)

        header = QLabel("AI-Refined Channel Blueprint (Editable)")
        header.setStyleSheet("font-weight: 700;")
        rgrid.addWidget(header, 0, 0, 1, 2)

        rgrid.addWidget(QLabel("Positioning"), 1, 0)
        self.txt_positioning = QLineEdit()
        self.txt_positioning.setPlaceholderText("Your sharp 1-sentence channel promise")
        rgrid.addWidget(self.txt_positioning, 1, 1)

        rgrid.addWidget(QLabel("Hook Style"), 2, 0)
        self.txt_hook_style = QLineEdit()
        self.txt_hook_style.setPlaceholderText("How your intros grab attention in the first 10 seconds")
        rgrid.addWidget(self.txt_hook_style, 2, 1)

        rgrid.addWidget(QLabel("SEO Keyword Pillars"), 3, 0)
        self.txt_pillars = QLineEdit()
        self.txt_pillars.setPlaceholderText("Comma-separated topics, e.g. tech reviews, budget laptops, camera tips")
        rgrid.addWidget(self.txt_pillars, 3, 1)

        rgrid.addWidget(QLabel("Default Description Footer"), 4, 0, Qt.AlignmentFlag.AlignTop)
        self.txt_footer = QTextEdit()
        self.txt_footer.setMaximumHeight(82)
        _ml_footer_font = self.txt_footer.font()
        _ml_footer_font.setFamilies(["Segoe UI", "Nirmala UI", "Noto Sans Bengali"])
        self.txt_footer.setFont(_ml_footer_font)
        self.txt_footer.setPlaceholderText("Optional social links, sponsor blurb, or subscribe CTA appended to descriptions.")
        rgrid.addWidget(self.txt_footer, 4, 1)

        root.addWidget(result_card)

        action_row = QHBoxLayout()
        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setObjectName("statusLabel")
        action_row.addWidget(self.lbl_status, 1)

        self.btn_save_dna = QPushButton("Save Channel Profile")
        self.btn_save_dna.setObjectName("actionBtn")
        self.btn_save_dna.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_dna.clicked.connect(self._on_save_clicked)
        action_row.addWidget(self.btn_save_dna)
        root.addLayout(action_row)

    def is_optimizing(self) -> bool:
        opt_running = self._opt_worker is not None and self._opt_worker.isRunning()
        yt_running = self._yt_worker is not None and self._yt_worker.isRunning()
        return opt_running or yt_running

    def _collect_dna(self) -> Dict[str, Any]:
        return {
            "channel_name": self.txt_channel_name.text().strip(),
            "niche": self.txt_niche.text().strip(),
            "primary_language": self.combo_language.currentText(),
            "voice_tone": self.combo_tone.currentText(),
            "target_audience": self.txt_audience.text().strip(),
            "thumbnail_style": self.txt_thumbnail_style.text().strip(),
            "rough_notes": self.txt_rough_notes.toPlainText().strip(),
            "positioning": self.txt_positioning.text().strip(),
            "hook_style": self.txt_hook_style.text().strip(),
            "keyword_pillars": self.txt_pillars.text().strip(),
        }

    def _apply_form_snapshot(self, dna: Dict[str, Any], footer: str = "") -> None:
        self.txt_channel_name.setText(str(dna.get("channel_name") or ""))
        self.txt_niche.setText(str(dna.get("niche") or ""))
        lang = str(dna.get("primary_language") or "Auto-Detect")
        self.combo_language.setCurrentText(lang)
        self._update_language_hint()
        tone = str(dna.get("voice_tone") or "Educational")
        tone_idx = self.combo_tone.findText(tone, Qt.MatchFlag.MatchFixedString)
        if tone_idx >= 0:
            self.combo_tone.setCurrentIndex(tone_idx)
        self.txt_audience.setText(str(dna.get("target_audience") or ""))
        self.txt_thumbnail_style.setText(str(dna.get("thumbnail_style") or ""))
        self.txt_rough_notes.setPlainText(str(dna.get("rough_notes") or ""))
        self.txt_positioning.setText(str(dna.get("positioning") or ""))
        self.txt_hook_style.setText(str(dna.get("hook_style") or ""))
        pillars = dna.get("keyword_pillars") or []
        if isinstance(pillars, str):
            self.txt_pillars.setText(pillars)
        else:
            self.txt_pillars.setText(", ".join(str(p) for p in pillars))
        self.txt_footer.setPlainText(str(footer or ""))

    def _show_banner(self, text: str, *, show_sync: bool = False, show_revert: bool = False) -> None:
        self.lbl_sync_banner.setText(text)
        self.btn_banner_sync.setVisible(show_sync)
        self.btn_banner_revert.setVisible(show_revert)
        self.sync_banner.setVisible(True)

    def _open_language_guide(self) -> None:
        from ui.help_guide import show_language_guide_dialog

        show_language_guide_dialog(self)

    def _update_language_hint(self, *_args) -> None:
        if not hasattr(self, "lbl_lang_compat"):
            return
        from config import EXECUTION_MODE_CLOUD
        from core.language_support import evaluate_whisper_compatibility, evaluate_llm_compatibility

        lang = self.combo_language.currentText().strip() or "Auto-Detect"
        settings = load_user_settings()
        w_model = str(settings.get("whisper_model") or "medium")
        creds = get_active_byo_credentials()
        if str(settings.get("execution_mode") or "").strip().lower() == EXECUTION_MODE_CLOUD:
            llm_model = "TubeDesk Cloud"
        else:
            llm_model = str(creds.get("model") or creds.get("provider") or "groq")
        w = evaluate_whisper_compatibility(lang, w_model)
        l = evaluate_llm_compatibility(lang, llm_model)
        self.lbl_lang_compat.setText(
            f"Language match — Whisper ({w_model}): {w['label']} · AI ({llm_model}): {l['label']}. {w['message']}"
        )

    @staticmethod
    def _workspace_mtime_ns(channel_id: str) -> tuple[int, int]:
        from core.channel_workspace import footer_path, memory_path

        def _stat_ns(p) -> int:
            try:
                return int(p.stat().st_mtime_ns)
            except OSError:
                return 0

        return (_stat_ns(memory_path(channel_id)), _stat_ns(footer_path(channel_id)))

    def reload_if_modified_externally(self) -> bool:
        """Reload Channel DNA from disk if workspace or file mtime changed externally."""
        if self.is_optimizing():
            return False
        from core.channel_workspace import read_active_channel_id

        cid = read_active_channel_id()
        mtimes = self._workspace_mtime_ns(cid)
        if cid != self._active_channel_id or mtimes != self._last_mtime_ns:
            self.reload_from_workspace()
            return True
        return False

    def reload_from_workspace(self) -> None:
        info = load_channel_dna()
        self._active_channel_id = info.get("channel_id") or ""
        self._last_mtime_ns = self._workspace_mtime_ns(self._active_channel_id)
        dna = info.get("dna") or {}
        self._apply_form_snapshot(dna, str(info.get("description_footer") or ""))
        self.sync_banner.setVisible(False)
        self._revert_snapshot = None

        if dna.get("ai_optimized_at"):
            self.lbl_status.setText(f"AI-optimized profile saved ({str(dna['ai_optimized_at'])[:10]}).")
        elif dna.get("channel_name") or dna.get("niche"):
            self.lbl_status.setText("Channel profile loaded for this workspace.")
        else:
            self.lbl_status.setText(
                "Blank slate — connect YouTube to auto-fill, or enter details and click ✨ Optimize Profile with AI."
            )

    def handle_youtube_connected(self, channel_title: str = "", *, start_worker: bool = True) -> str:
        """Non-destructive post-OAuth handler: auto-fill if blank, prompt refresh if populated."""
        label = str(channel_title or "").strip() or "your YouTube channel"
        if is_channel_dna_blank():
            self._show_banner(f"Analyzing {label} from YouTube…", show_sync=False, show_revert=False)
            if start_worker:
                self._start_youtube_analyze()
            return "auto_analyze"
        self._show_banner(
            f"Connected to {label}. Want to refresh Channel DNA from your latest videos?",
            show_sync=True,
            show_revert=False,
        )
        return "prompt_refresh"

    def _on_sync_youtube_clicked(self) -> None:
        if self.is_optimizing():
            return
        self._start_youtube_analyze()

    def _start_youtube_analyze(self) -> None:
        self._revert_snapshot = {
            "dna": self._collect_dna(),
            "footer": self.txt_footer.toPlainText(),
        }
        self.btn_sync_youtube.setEnabled(False)
        self.btn_banner_sync.setEnabled(False)
        self.btn_optimize_profile.setEnabled(False)
        self.btn_sync_youtube.setText("Analyzing…")
        ch_label = self.txt_channel_name.text().strip() or "your channel"
        self._show_banner(f"Analyzing {ch_label} from YouTube…", show_sync=False, show_revert=False)
        self._yt_worker = _YouTubeAnalyzeWorker(parent=self)
        self._yt_worker.finished_ok.connect(self._on_youtube_analyze_ok)
        self._yt_worker.failed.connect(self._on_youtube_analyze_failed)
        self._yt_worker.start()

    def _on_youtube_analyze_ok(self, result: Dict[str, Any]) -> None:
        self.btn_sync_youtube.setEnabled(True)
        self.btn_banner_sync.setEnabled(True)
        self.btn_optimize_profile.setEnabled(True)
        self.btn_sync_youtube.setText("Sync && Analyze from YouTube")

        dna = result.get("dna") or {}
        footer = result.get("description_footer")
        if footer is None:
            footer = self.txt_footer.toPlainText()
        # Populate as an editable draft (user clicks Save Channel Profile or Revert)
        merged = dict(self._collect_dna())
        for k, v in dna.items():
            if v:
                merged[k] = v
        self._apply_form_snapshot(merged, str(footer or self.txt_footer.toPlainText()))
        notice = str(result.get("notice") or "Auto-filled from YouTube — review and click Save Channel Profile.")
        self._show_banner(notice, show_sync=False, show_revert=self._revert_snapshot is not None)
        self.lbl_status.setText("Draft ready — review your auto-filled profile and click Save Channel Profile.")
        self.lbl_status.setStyleSheet("color: #2d9d78;")
        if result.get("mode") == "ai" and self.host is not None and hasattr(self.host, "_refresh_cloud_status_bar"):
            self.host._refresh_cloud_status_bar(force=True)

    def _on_youtube_analyze_failed(self, err: str) -> None:
        self.btn_sync_youtube.setEnabled(True)
        self.btn_banner_sync.setEnabled(True)
        self.btn_optimize_profile.setEnabled(True)
        self.btn_sync_youtube.setText("Sync && Analyze from YouTube")
        self._show_banner(
            f"Could not sync Channel DNA from YouTube right now: {err}",
            show_sync=True,
            show_revert=False,
        )

    def _on_revert_clicked(self) -> None:
        if not self._revert_snapshot:
            self.sync_banner.setVisible(False)
            return
        self._apply_form_snapshot(
            self._revert_snapshot.get("dna") or {},
            str(self._revert_snapshot.get("footer") or ""),
        )
        self._revert_snapshot = None
        self.sync_banner.setVisible(False)
        self.lbl_status.setText("Reverted to your previous Channel DNA.")
        self.lbl_status.setStyleSheet("")

    def _on_save_clicked(self) -> None:
        dna = self._collect_dna()
        footer = self.txt_footer.toPlainText()
        save_channel_dna(dna, description_footer=footer)
        self._last_mtime_ns = self._workspace_mtime_ns(self._active_channel_id)
        self._revert_snapshot = None
        self.sync_banner.setVisible(False)
        self.lbl_status.setText("Saved! Every future video on this channel inherits this profile.")
        self.lbl_status.setStyleSheet("color: #2d9d78;")
        self.profile_saved.emit()

    def _on_optimize_clicked(self) -> None:
        if self.is_optimizing():
            return
        if not ensure_ai_ready(self.host, feature_name="Optimize Profile with AI"):
            return
        dna_input = self._collect_dna()
        if not (dna_input["niche"] or dna_input["rough_notes"] or dna_input["channel_name"]):
            QMessageBox.information(
                self,
                "Add a quick note",
                "Enter your Channel Name, Niche, or a line in Rough Notes first so AI can tailor your profile.",
            )
            return
        self.btn_optimize_profile.setEnabled(False)
        self.btn_optimize_profile.setText("Optimizing…")
        self.lbl_status.setText("Crafting your Channel DNA profile…")
        self.lbl_status.setStyleSheet("")
        self._opt_worker = _ProfileOptimizeWorker(dna_input, parent=self)
        self._opt_worker.finished_ok.connect(self._on_optimize_ok)
        self._opt_worker.failed.connect(self._on_optimize_failed)
        self._opt_worker.start()

    def _on_optimize_ok(self, result: Dict[str, Any]) -> None:
        self.btn_optimize_profile.setEnabled(True)
        self.btn_optimize_profile.setText("✨ Optimize Profile with AI")
        if result.get("niche") and not self.txt_niche.text().strip():
            self.txt_niche.setText(result["niche"])
        if result.get("voice_tone"):
            tone_idx = self.combo_tone.findText(str(result["voice_tone"]), Qt.MatchFlag.MatchFixedString)
            if tone_idx >= 0:
                self.combo_tone.setCurrentIndex(tone_idx)
        if result.get("thumbnail_style") and not self.txt_thumbnail_style.text().strip():
            self.txt_thumbnail_style.setText(result["thumbnail_style"])
        if result.get("positioning"):
            self.txt_positioning.setText(result["positioning"])
        if result.get("target_audience"):
            self.txt_audience.setText(result["target_audience"])
        if result.get("hook_style"):
            self.txt_hook_style.setText(result["hook_style"])
        if result.get("keyword_pillars"):
            self.txt_pillars.setText(", ".join(result["keyword_pillars"]))
        if result.get("description_template") and not self.txt_footer.toPlainText().strip():
            self.txt_footer.setPlainText(result["description_template"])

        dna = self._collect_dna()
        dna["ai_optimized_at"] = result.get("ai_optimized_at")
        dna["description_template"] = result.get("description_template") or ""
        save_channel_dna(dna, description_footer=self.txt_footer.toPlainText())
        self.lbl_status.setText("✨ Profile optimized & saved! Future videos will use this Channel DNA automatically.")
        self.lbl_status.setStyleSheet("color: #2d9d78;")
        self.profile_saved.emit()

    def _on_optimize_failed(self, err: str) -> None:
        self.btn_optimize_profile.setEnabled(True)
        self.btn_optimize_profile.setText("✨ Optimize Profile with AI")
        self.lbl_status.setText(f"Could not optimize right now: {err}")
        self.lbl_status.setStyleSheet("color: #e68619;")
        QMessageBox.information(self, "Profile Optimization", err)
