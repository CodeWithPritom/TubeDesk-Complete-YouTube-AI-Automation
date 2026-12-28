"""Creator-first Queue empty-state canvas, interactive Quick Start Launchpad & Activity Log."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.icons import svg_icon, svg_pixmap, theme_palette
from ui.theme import Tokens


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def build_quick_start_snapshot(*, cloud_status: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Collect honest, live onboarding readiness state without jargon or secrets."""
    from core.ai_gate import get_active_byo_credentials, get_ai_status
    from core.browser_session import get_session_status
    from core.channel_dna import channel_dna_is_configured, load_channel_dna
    from core.channel_workspace import load_meta, read_active_channel_id, token_path
    from core.model_manager import MODEL_CATALOG, model_is_installed
    from core.user_settings import load_user_settings

    settings = load_user_settings()

    # 1. Channel DNA
    dna_info = load_channel_dna()
    dna = dna_info.get("dna") or {}
    channel_ready = channel_dna_is_configured()
    ch_name = str(dna.get("channel_name") or dna.get("niche") or "Channel Saved").strip()
    ch_lang = str(dna.get("primary_language") or "Auto-Detect").strip()
    channel_summary = f"{ch_name} · {ch_lang}" if channel_ready else "Set your niche, language & tone once"

    # 2. AI Engine
    ai_state = get_ai_status(cloud_status=cloud_status)
    creds = get_active_byo_credentials()
    ai_ready = bool(ai_state.get("ready"))
    ai_mode = str(ai_state.get("mode") or "none")
    if ai_ready:
        if ai_mode == "ollama":
            ai_summary = f"Ollama · {creds.get('model') or 'Local'}"
        elif ai_mode == "cloud":
            ai_summary = "TubeDesk Cloud"
        else:
            prov_name = str(ai_state.get("provider") or "AI").title()
            if prov_name.lower() == "openai":
                prov_name = "OpenAI"
            ai_summary = f"{prov_name} Ready"
    elif ai_mode == "ollama":
        ai_summary = "Ollama selected — click Start in Models"
    else:
        ai_summary = "Use free local Ollama, API key, or 1-click Cloud"

    # 3. Captions & Thumbnails (honest Whisper + Thumbnail Engine status)
    whisper_ready = any(model_is_installed(item["id"]) for item in MODEL_CATALOG)
    t_mode = str(settings.get("thumbnail_mode") or "browser").strip().lower()
    if t_mode == "browser":
        b_prov = str(settings.get("thumbnail_browser_provider") or "gemini").strip().lower()
        p_label = "Gemini" if b_prov == "gemini" else "ChatGPT"
        sess = get_session_status(b_prov)
        thumb_ready = bool(sess.get("signed_in"))
        thumb_summary = f"{p_label} Signed In" if thumb_ready else f"{p_label} Sign-in Required"
    elif t_mode == "api":
        api_prov = str(settings.get("thumbnail_api_provider") or "cloud").strip().lower()
        if api_prov == "cloud":
            thumb_ready = bool(str(settings.get("tubedesk_api_key") or "").strip())
            thumb_summary = "Cloud Image API" if thumb_ready else "Cloud Key Needed"
        else:
            from core.ai_gate import get_image_api_key

            thumb_ready = bool(get_image_api_key(api_prov))
            lbl = {"fal": "Fal.ai", "gemini": "Gemini API", "openai": "OpenAI API"}.get(api_prov, api_prov.title())
            thumb_summary = lbl if thumb_ready else f"{lbl} Key Needed"
    else:
        thumb_ready = True
        thumb_summary = "Local Image Engine"

    media_ready = whisper_ready and thumb_ready
    if whisper_ready and thumb_ready:
        media_summary = f"Whisper Ready · {thumb_summary}"
    elif whisper_ready and not thumb_ready:
        media_summary = f"Whisper Ready · {thumb_summary}"
    elif not whisper_ready and thumb_ready:
        media_summary = f"Download Whisper · {thumb_summary}"
    else:
        media_summary = "Download Whisper or sign in to Gemini"

    # 4. YouTube connection (optional)
    active_cid = read_active_channel_id()
    meta = load_meta(active_cid)
    youtube_ready = bool(token_path(active_cid).is_file())
    yt_name = str(meta.get("title") or meta.get("handle") or "Channel").strip()
    youtube_summary = (
        f"Connected · {yt_name}"
        if youtube_ready
        else "Export ready folders offline, or link for 1-click upload"
    )

    return {
        "channel_ready": channel_ready,
        "channel_summary": channel_summary,
        "ai_ready": ai_ready,
        "ai_summary": ai_summary,
        "whisper_ready": whisper_ready,
        "thumbnail_ready": thumb_ready,
        "media_ready": media_ready,
        "media_summary": media_summary,
        "needs_whisper_download": not whisper_ready,
        "youtube_ready": youtube_ready,
        "youtube_summary": youtube_summary,
        "quick_start_hidden": bool(settings.get("quick_start_hidden", False)),
    }


class QuickStartStepCard(QFrame):
    """Clickable, keyboard-accessible Quick Start onboarding card."""

    def __init__(
        self,
        *,
        icon_name: str,
        title: str,
        subtitle: str,
        on_click: Callable[[], None],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("quickStartCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(76)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._icon_name = icon_name
        self._on_click = on_click
        self._ready = False
        self._is_next = False
        self._optional = False
        self._theme = "dark"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(12)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(28, 28)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)

        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet("font-size: 12.5px; font-weight: 700;")
        self.lbl_title.setWordWrap(True)
        text_col.addWidget(self.lbl_title)

        self.lbl_subtitle = QLabel(subtitle)
        self.lbl_subtitle.setObjectName("statusLabel")
        self.lbl_subtitle.setWordWrap(True)
        text_col.addWidget(self.lbl_subtitle)
        lay.addLayout(text_col, 1)

        self.lbl_badge = QLabel("Optional")
        self.lbl_badge.setObjectName("qsBadge")
        self.lbl_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_badge.setFixedHeight(22)
        lay.addWidget(self.lbl_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self._paint_icon()

    def _paint_icon(self) -> None:
        pal = theme_palette(self._theme)
        if self._ready:
            color = Tokens.success
        elif self._is_next:
            color = Tokens.accent
        else:
            color = pal["text_secondary"]
        self.icon_label.setPixmap(svg_pixmap(self._icon_name, color, 20))

    def set_state(
        self,
        *,
        ready: bool,
        is_next: bool,
        subtitle: str,
        optional: bool = False,
        theme_name: Optional[str] = None,
    ) -> None:
        if theme_name:
            self._theme = theme_name
        self._ready = bool(ready)
        self._is_next = bool(is_next and not ready)
        self._optional = bool(optional)
        self.lbl_subtitle.setText(subtitle)

        if self._ready:
            self.setProperty("ready", "true")
            self.setProperty("nextStep", "false")
            self.lbl_badge.setProperty("state", "ready")
            self.lbl_badge.setText("✓ Ready")
        elif self._is_next:
            self.setProperty("ready", "false")
            self.setProperty("nextStep", "true")
            self.lbl_badge.setProperty("state", "next")
            self.lbl_badge.setText("Set up →")
        else:
            self.setProperty("ready", "false")
            self.setProperty("nextStep", "false")
            self.lbl_badge.setProperty("state", "optional")
            self.lbl_badge.setText("Optional" if self._optional else "Configure")

        self._paint_icon()
        _repolish(self)
        _repolish(self.lbl_badge)

    def apply_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        self._paint_icon()
        _repolish(self)
        _repolish(self.lbl_badge)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._on_click()
            event.accept()
            return
        super().keyPressEvent(event)


class QueueEmptyStateWidget(QFrame):
    """Welcoming centered drag-and-drop card + interactive 2×2 Studio Quick Start Launchpad."""

    def __init__(
        self,
        *,
        on_add_video: Callable[[], None],
        on_add_folder: Callable[[], None],
        on_step_channel: Callable[[], None],
        on_step_ai: Callable[[], None],
        on_step_media: Optional[Callable[[], None]] = None,
        on_step_youtube: Optional[Callable[[], None]] = None,
        on_open_growth_studio: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("workspaceChrome")
        self._theme = "dark"
        self._qs_hidden = False
        self._spotlight_hidden = False
        self._last_snapshot: Dict[str, Any] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        canvas = QWidget()
        canvas.setObjectName("workspaceChrome")
        outer = QVBoxLayout(canvas)
        outer.setContentsMargins(24, 22, 24, 22)
        outer.addStretch(1)

        # ── Top Video Drop Zone ──────────────────────────────────
        self.drop_card = QFrame()
        self.drop_card.setObjectName("dropZoneCard")
        self.drop_card.setProperty("dragActive", "false")
        self.drop_card.setMinimumWidth(520)
        self.drop_card.setMaximumWidth(740)
        self.drop_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        dlay = QVBoxLayout(self.drop_card)
        dlay.setContentsMargins(40, 32, 40, 30)
        dlay.setSpacing(12)

        self._icon_label = QLabel()
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_label.setFixedHeight(42)
        self._icon_label.setPixmap(svg_pixmap("upload_video", Tokens.accent, 38))
        dlay.addWidget(self._icon_label)

        title = QLabel("Drop your video here to create SEO, Captions & Shorts")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        title.setMinimumHeight(46)
        title.setStyleSheet("font-size: 18px; font-weight: 700; line-height: 1.35; padding: 2px 4px;")
        dlay.addWidget(title)

        sub = QLabel(
            "Supports MP4, MKV, MOV, AVI & WebM. Captions (.srt / .vtt) and 9:16 Shorts work free locally."
        )
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        sub.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        sub.setMinimumHeight(28)
        sub.setObjectName("statusLabel")
        dlay.addWidget(sub)

        dlay.addSpacing(4)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        self.btn_add_video = QPushButton("Add Video")
        self.btn_add_video.setObjectName("primaryBtn")
        self.btn_add_video.setIcon(svg_icon("upload_video", "#ffffff", 16))
        self.btn_add_video.setIconSize(QSize(16, 16))
        self.btn_add_video.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_video.setFixedHeight(38)
        self.btn_add_video.setMinimumWidth(148)
        self.btn_add_video.clicked.connect(on_add_video)
        btn_row.addWidget(self.btn_add_video)

        self.btn_add_folder = QPushButton("Add Folder")
        self.btn_add_folder.setObjectName("ghostBtn")
        self.btn_add_folder.setIcon(svg_icon("folder", theme_palette("dark")["text_secondary"], 16))
        self.btn_add_folder.setIconSize(QSize(16, 16))
        self.btn_add_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_folder.setFixedHeight(38)
        self.btn_add_folder.clicked.connect(on_add_folder)
        btn_row.addWidget(self.btn_add_folder)
        btn_row.addStretch(1)
        dlay.addLayout(btn_row)

        outer.addWidget(self.drop_card, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addSpacing(16)

        # ── Interactive 2×2 Studio Quick Start Launchpad ─────────
        self.quick_start_panel = QFrame()
        self.quick_start_panel.setObjectName("quickStartPanel")
        self.quick_start_panel.setMinimumWidth(520)
        self.quick_start_panel.setMaximumWidth(740)
        self.quick_start_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        play = QVBoxLayout(self.quick_start_panel)
        play.setContentsMargins(16, 14, 16, 16)
        play.setSpacing(10)

        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        self._qs_icon = QLabel()
        self._qs_icon.setPixmap(svg_pixmap("sparkles", Tokens.accent, 18))
        hdr.addWidget(self._qs_icon)

        lbl_hdr = QLabel("Quick Start")
        lbl_hdr.setStyleSheet("font-size: 13.5px; font-weight: 700;")
        hdr.addWidget(lbl_hdr)

        self.lbl_qs_progress = QLabel("0 of 4 Ready")
        self.lbl_qs_progress.setObjectName("qsBadge")
        self.lbl_qs_progress.setProperty("state", "optional")
        hdr.addWidget(self.lbl_qs_progress)

        hdr.addStretch(1)

        self.btn_toggle_qs = QPushButton("Hide")
        self.btn_toggle_qs.setObjectName("ghostBtn")
        self.btn_toggle_qs.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_qs.setFixedHeight(26)
        self.btn_toggle_qs.clicked.connect(self.toggle_quick_start)
        hdr.addWidget(self.btn_toggle_qs)
        play.addLayout(hdr)

        self.quick_start_progress = QProgressBar()
        self.quick_start_progress.setObjectName("quickStartBar")
        self.quick_start_progress.setRange(0, 4)
        self.quick_start_progress.setValue(0)
        self.quick_start_progress.setTextVisible(False)
        self.quick_start_progress.setProperty("allReady", "false")
        play.addWidget(self.quick_start_progress)

        self.qs_grid_wrap = QWidget()
        grid = QGridLayout(self.qs_grid_wrap)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        noop = lambda: None
        self.card_channel = QuickStartStepCard(
            icon_name="sliders",
            title="1. Personalize Channel DNA",
            subtitle="Set your niche, language & tone once",
            on_click=on_step_channel,
        )
        self.card_ai = QuickStartStepCard(
            icon_name="sparkles",
            title="2. Choose AI Engine",
            subtitle="Use free local Ollama, API key, or 1-click Cloud",
            on_click=on_step_ai,
        )
        self.card_media = QuickStartStepCard(
            icon_name="models",
            title="3. Captions & Thumbnails",
            subtitle="Download Whisper or sign in to Gemini",
            on_click=on_step_media or noop,
        )
        self.card_youtube = QuickStartStepCard(
            icon_name="youtube",
            title="4. Connect YouTube (Optional)",
            subtitle="Export ready folders offline, or link for 1-click upload",
            on_click=on_step_youtube or noop,
        )

        self.step_cards: Dict[str, QuickStartStepCard] = {
            "channel": self.card_channel,
            "ai": self.card_ai,
            "media": self.card_media,
            "youtube": self.card_youtube,
        }
        grid.addWidget(self.card_channel, 0, 0)
        grid.addWidget(self.card_ai, 0, 1)
        grid.addWidget(self.card_media, 1, 0)
        grid.addWidget(self.card_youtube, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        play.addWidget(self.qs_grid_wrap)

        outer.addWidget(self.quick_start_panel, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addSpacing(12)

        # ── Sleek Collapsible AI Growth Studio Spotlight ─────────
        self.growth_spotlight_card = QFrame()
        self.growth_spotlight_card.setObjectName("growthSpotlightCard")
        self.growth_spotlight_card.setMinimumWidth(520)
        self.growth_spotlight_card.setMaximumWidth(740)
        self.growth_spotlight_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        gslay = QVBoxLayout(self.growth_spotlight_card)
        gslay.setContentsMargins(16, 12, 16, 12)
        gslay.setSpacing(8)

        gs_hdr = QHBoxLayout()
        gs_hdr.setSpacing(8)
        self._gs_icon = QLabel()
        self._gs_icon.setPixmap(svg_pixmap("insights", Tokens.accent, 18))
        gs_hdr.addWidget(self._gs_icon)

        gs_title = QLabel("AI Growth Studio")
        gs_title.setStyleSheet("font-size: 13.5px; font-weight: 700;")
        gs_hdr.addWidget(gs_title)

        gs_pill = QLabel("Free VidIQ Alternative")
        gs_pill.setObjectName("spotlightPill")
        gs_hdr.addWidget(gs_pill)

        gs_hdr.addStretch(1)

        self.btn_toggle_spotlight = QPushButton("Hide")
        self.btn_toggle_spotlight.setObjectName("ghostBtn")
        self.btn_toggle_spotlight.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_spotlight.setFixedHeight(26)
        self.btn_toggle_spotlight.clicked.connect(self.toggle_growth_spotlight)
        gs_hdr.addWidget(self.btn_toggle_spotlight)
        gslay.addLayout(gs_hdr)

        self.growth_spotlight_body = QWidget()
        gs_body = QHBoxLayout(self.growth_spotlight_body)
        gs_body.setContentsMargins(0, 0, 0, 0)
        gs_body.setSpacing(12)

        gs_desc = QLabel(
            "100-Pt Video Audit · Competitor Outlier Spy · Viral Ideas & Scripts"
        )
        gs_desc.setObjectName("statusLabel")
        gs_desc.setWordWrap(True)
        gs_body.addWidget(gs_desc, 1)

        self.btn_launch_growth_studio = QPushButton("Launch Growth Studio ↗")
        self.btn_launch_growth_studio.setObjectName("primaryBtn")
        self.btn_launch_growth_studio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_launch_growth_studio.setMinimumWidth(178)
        self.btn_launch_growth_studio.setFixedHeight(34)
        self.btn_launch_growth_studio.clicked.connect(on_open_growth_studio or noop)
        gs_body.addWidget(self.btn_launch_growth_studio, 0, Qt.AlignmentFlag.AlignVCenter)
        gslay.addWidget(self.growth_spotlight_body)

        outer.addWidget(self.growth_spotlight_card, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(2)

        scroll.setWidget(canvas)
        root.addWidget(scroll)

        # Backwards-compatible aliases
        self.btn_step_channel = self.card_channel
        self.btn_step_ai = self.card_ai

        # Hydrate initial hidden preferences without triggering writes
        try:
            from core.user_settings import load_user_settings

            _cfg = load_user_settings()
            self.set_quick_start_hidden(
                bool(_cfg.get("quick_start_hidden", False)),
                persist=False,
            )
            self.set_growth_spotlight_hidden(
                bool(_cfg.get("growth_spotlight_hidden", False)),
                persist=False,
            )
        except Exception:
            pass

    def is_growth_spotlight_hidden(self) -> bool:
        return self._spotlight_hidden

    def set_growth_spotlight_hidden(self, hidden: bool, *, persist: bool = True) -> None:
        self._spotlight_hidden = bool(hidden)
        self.growth_spotlight_body.setVisible(not self._spotlight_hidden)
        self.btn_toggle_spotlight.setText("Show" if self._spotlight_hidden else "Hide")
        if persist:
            try:
                from core.user_settings import save_user_settings

                save_user_settings(growth_spotlight_hidden=self._spotlight_hidden)
            except Exception:
                pass

    def toggle_growth_spotlight(self) -> None:
        self.set_growth_spotlight_hidden(not self._spotlight_hidden, persist=True)

    def set_drag_active(self, active: bool) -> None:
        val = "true" if active else "false"
        if str(self.drop_card.property("dragActive")) != val:
            self.drop_card.setProperty("dragActive", val)
            _repolish(self.drop_card)

    def is_quick_start_hidden(self) -> bool:
        return self._qs_hidden

    def set_quick_start_hidden(self, hidden: bool, *, persist: bool = True) -> None:
        self._qs_hidden = bool(hidden)
        self.qs_grid_wrap.setVisible(not self._qs_hidden)
        self.quick_start_progress.setVisible(not self._qs_hidden)
        self.btn_toggle_qs.setText("Show Quick Start" if self._qs_hidden else "Hide")
        if persist:
            try:
                from core.user_settings import save_user_settings

                save_user_settings(quick_start_hidden=self._qs_hidden)
            except Exception:
                pass

    def toggle_quick_start(self) -> None:
        self.set_quick_start_hidden(not self._qs_hidden, persist=True)

    def apply_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        pal = theme_palette(theme_name)
        self._icon_label.setPixmap(svg_pixmap("upload_video", Tokens.accent, 38))
        self.btn_add_video.setIcon(svg_icon("upload_video", "#ffffff", 16))
        self.btn_add_folder.setIcon(svg_icon("folder", pal["text_secondary"], 16))
        self._qs_icon.setPixmap(svg_pixmap("sparkles", Tokens.accent, 18))
        self._gs_icon.setPixmap(svg_pixmap("insights", Tokens.accent, 18))
        for card in self.step_cards.values():
            card.apply_theme(theme_name)
        _repolish(self.drop_card)
        _repolish(self.quick_start_panel)
        _repolish(self.growth_spotlight_card)
        _repolish(self.quick_start_progress)
        _repolish(self.lbl_qs_progress)

    def refresh_status(self, snapshot: Dict[str, Any]) -> None:
        """Update all 4 interactive Quick Start cards, progress bar & smart next-step highlight."""
        self._last_snapshot = dict(snapshot or {})
        s = self._last_snapshot

        steps = [
            (
                "channel",
                bool(s.get("channel_ready")),
                str(s.get("channel_summary") or "Set your niche, language & tone once"),
                False,
            ),
            (
                "ai",
                bool(s.get("ai_ready")),
                str(s.get("ai_summary") or "Use free local Ollama, API key, or 1-click Cloud"),
                False,
            ),
            (
                "media",
                bool(s.get("media_ready")),
                str(s.get("media_summary") or "Download Whisper or sign in to Gemini"),
                False,
            ),
            (
                "youtube",
                bool(s.get("youtube_ready")),
                str(s.get("youtube_summary") or "Export ready folders offline, or link for 1-click upload"),
                True,
            ),
        ]

        ready_count = sum(1 for _, is_ready, _, _ in steps if is_ready)
        next_key = next((key for key, is_ready, _, _ in steps if not is_ready), "")

        for key, is_ready, subtitle, optional in steps:
            self.step_cards[key].set_state(
                ready=is_ready,
                is_next=(key == next_key),
                subtitle=subtitle,
                optional=optional,
                theme_name=self._theme,
            )

        self.quick_start_progress.setValue(ready_count)
        all_ready = ready_count == 4
        self.quick_start_progress.setProperty("allReady", "true" if all_ready else "false")
        _repolish(self.quick_start_progress)

        if all_ready:
            self.lbl_qs_progress.setText("All Set — Ready to Create!")
            self.lbl_qs_progress.setProperty("state", "ready")
        else:
            self.lbl_qs_progress.setText(f"{ready_count} of 4 Ready")
            self.lbl_qs_progress.setProperty("state", "next" if ready_count > 0 else "optional")
        _repolish(self.lbl_qs_progress)

    def refresh_checklist(self, *, channel_ready: bool, ai_ready: bool, has_videos: bool = False) -> None:
        """Backwards-compatible wrapper forwarding to ``refresh_status``."""
        merged = dict(self._last_snapshot)
        merged["channel_ready"] = bool(channel_ready)
        merged["ai_ready"] = bool(ai_ready)
        self.refresh_status(merged)


class CollapsibleActivityLog(QWidget):
    """Slim Activity Log drawer that stays collapsed by default."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._expanded = False
        self._has_error = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        self.btn_toggle = QPushButton("Activity Log ▴")
        self.btn_toggle.setObjectName("activityLogToggle")
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.clicked.connect(self.toggle)
        bar.addWidget(self.btn_toggle)
        bar.addStretch(1)

        self.btn_clear = QPushButton("Clear")
        self.btn_clear.setObjectName("copyBtn")
        self.btn_clear.setVisible(False)
        self.btn_clear.clicked.connect(lambda: self.console_log.clear())
        bar.addWidget(self.btn_clear)
        layout.addLayout(bar)

        self.console_log = QTextEdit()
        self.console_log.setObjectName("consoleLog")
        self.console_log.setReadOnly(True)
        self.console_log.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.console_log.setFixedHeight(165)
        self.console_log.setVisible(False)
        layout.addWidget(self.console_log)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.console_log.setVisible(self._expanded)
        self.btn_clear.setVisible(self._expanded)
        if self._expanded:
            self._has_error = False
            self.btn_toggle.setText("Activity Log ▾")
            self.btn_toggle.setStyleSheet("")
        else:
            self.btn_toggle.setText("Activity Log ▴")

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def mark_error(self) -> None:
        self._has_error = True
        if not self._expanded:
            self.btn_toggle.setText("Activity Log (Needs Attention) ▴")
            self.btn_toggle.setStyleSheet("color: #e34850; font-weight: 600;")
