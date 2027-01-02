"""
Workspace view builders for TubeDesk. Attach widgets onto the main window instance.
"""

from __future__ import annotations

import os
from typing import Any

from PyQt6.QtCore import QEvent, QObject, Qt


class _NoWheelFilter(QObject):
    """Ignore mouse-wheel events on QComboBox inside QScrollArea so scrolling never flips settings."""

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)


def _protect_combo_wheel(combo: QComboBox) -> QComboBox:
    combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    filt = _NoWheelFilter(combo)
    combo._no_wheel_filter = filt  # keep reference alive
    combo.installEventFilter(filt)
    return combo
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import (
    AVAILABLE_COMPUTE_TYPES,
    AVAILABLE_WHISPER_MODELS,
    DEFAULT_AUTO_ATTACH_INTRO,
    DEFAULT_GROQ_MODEL,
    DEFAULT_WHISPER_COMPUTE_TYPE,
    DEFAULT_WHISPER_DEVICE,
    DEFAULT_WHISPER_MODEL,
    EXECUTION_MODE_CLOUD,
    EXECUTION_MODE_LOCAL,
    FALLBACK_GROQ_KEY,
    PRIMARY_GROQ_KEY,
)


def _toolbar_strip() -> QFrame:
    frame = QFrame()
    frame.setObjectName("toolbarStrip")
    return frame


def _apply_multilingual_font(widget: Any, pt_size: int = 10) -> None:
    """Apply Windows Indic/Bengali fallback font stack so scripts never render as tofu boxes."""
    if widget is None:
        return
    try:
        font = widget.font()
        font.setFamilies(["Segoe UI", "Nirmala UI", "Noto Sans Bengali"])
        font.setPointSize(pt_size)
        widget.setFont(font)
    except Exception:
        pass


def build_queue_workspace(win: Any) -> QWidget:
    from ui.queue_empty_state import CollapsibleActivityLog, QueueEmptyStateWidget

    page = QWidget()
    page.setObjectName("workspaceChrome")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.setSpacing(8)

    # Stacked center: Empty-State Drop Canvas (0) vs Active Queue Table (1)
    win.queue_view_stack = QStackedWidget()

    win.queue_empty_state = QueueEmptyStateWidget(
        on_add_video=win._add_video_files_dialog,
        on_add_folder=win._add_folder_dialog,
        on_step_channel=win._open_channel_dna_settings,
        on_step_ai=win._open_ai_connect_dialog,
        on_step_media=win._open_quick_start_media,
        on_step_youtube=win._add_youtube_channel,
        on_open_growth_studio=win._open_ai_portal,
    )
    win.queue_view_stack.addWidget(win.queue_empty_state)

    active_wrap = QWidget()
    active_layout = QVBoxLayout(active_wrap)
    active_layout.setContentsMargins(0, 0, 0, 0)
    active_layout.setSpacing(8)

    toolbar = _toolbar_strip()
    toolbar_layout = QHBoxLayout(toolbar)
    toolbar_layout.setContentsMargins(8, 6, 8, 6)
    toolbar_layout.setSpacing(6)

    btn_add_files = QPushButton("+ Add Video")
    btn_add_files.setObjectName("actionBtn")
    btn_add_files.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_add_files.clicked.connect(win._add_video_files_dialog)
    toolbar_layout.addWidget(btn_add_files)

    btn_add_folder = QPushButton("Add folder")
    btn_add_folder.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_add_folder.clicked.connect(win._add_folder_dialog)
    toolbar_layout.addWidget(btn_add_folder)

    btn_select_all = QPushButton("Select all")
    btn_select_all.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_select_all.clicked.connect(lambda: win._select_all_queue(True))
    toolbar_layout.addWidget(btn_select_all)

    btn_deselect_all = QPushButton("Deselect")
    btn_deselect_all.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_deselect_all.clicked.connect(lambda: win._select_all_queue(False))
    toolbar_layout.addWidget(btn_deselect_all)

    btn_move_up = QPushButton("Up")
    btn_move_up.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_move_up.clicked.connect(lambda: win._move_queue_item_up())
    toolbar_layout.addWidget(btn_move_up)

    btn_move_down = QPushButton("Down")
    btn_move_down.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_move_down.clicked.connect(lambda: win._move_queue_item_down())
    toolbar_layout.addWidget(btn_move_down)

    toolbar_layout.addWidget(QLabel("Sort"))
    win.combo_sort_queue = QComboBox()
    win.combo_sort_queue.addItems([
        "Folder / disk order",
        "File date (oldest first)",
        "File date (newest first)",
        "Filename A–Z",
        "Filename Z–A",
        "Size (smallest)",
        "Size (largest)",
    ])
    win.combo_sort_queue.currentIndexChanged.connect(win._on_sort_queue_changed)
    toolbar_layout.addWidget(win.combo_sort_queue)

    toolbar_layout.addWidget(QLabel("Filter"))
    win.txt_filter_queue = QLineEdit()
    win.txt_filter_queue.setPlaceholderText("Filter…")
    win.txt_filter_queue.setClearButtonEnabled(True)
    win.txt_filter_queue.setFixedWidth(140)
    win.txt_filter_queue.textChanged.connect(win._filter_queue_table)
    toolbar_layout.addWidget(win.txt_filter_queue)

    btn_clear = QPushButton("Clear")
    btn_clear.setObjectName("dangerBtn")
    btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_clear.clicked.connect(win._clear_queue)
    toolbar_layout.addWidget(btn_clear)

    win.btn_shorts_cutter = QPushButton("Shorts Cutter")
    win.btn_shorts_cutter.setObjectName("actionBtn")
    win.btn_shorts_cutter.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_shorts_cutter.setToolTip("Cut local 9:16 Shorts from the selected video")
    win.btn_shorts_cutter.clicked.connect(win._open_shorts_cutter)
    toolbar_layout.addWidget(win.btn_shorts_cutter)

    win.chk_force_fresh_run = QCheckBox("Fresh re-run")
    win.chk_force_fresh_run.setToolTip("Bypass saved resumable checkpoints and re-run every stage from scratch")
    win.chk_force_fresh_run.setChecked(False)
    toolbar_layout.addWidget(win.chk_force_fresh_run)

    toolbar_layout.addStretch()
    win.lbl_queue_count = QLabel("Queue: 0")
    toolbar_layout.addWidget(win.lbl_queue_count)
    active_layout.addWidget(toolbar)

    win.table = QTableWidget(0, 8)
    win.table.setAlternatingRowColors(True)
    win.table.setHorizontalHeaderLabels([
        "#", "Select", "Status", "Filename", "Size (MB)", "Path", "Order", "Action"
    ])
    win.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    win.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
    win.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
    win.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
    win.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
    win.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
    win.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
    win.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
    win.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    win.table.cellClicked.connect(win._on_table_row_clicked)
    win.table.cellDoubleClicked.connect(win._on_table_row_double_clicked)
    active_layout.addWidget(win.table, 1)

    win.queue_view_stack.addWidget(active_wrap)
    win.queue_view_stack.setCurrentIndex(0)
    layout.addWidget(win.queue_view_stack, 1)

    # Active Pipeline Strip (always visible in Queue — exact live routing before Process Queue)
    win.lbl_queue_pipeline_strip = QLabel("")
    win.lbl_queue_pipeline_strip.setObjectName("statusLabel")
    win.lbl_queue_pipeline_strip.setWordWrap(True)
    win.lbl_queue_pipeline_strip.setStyleSheet(
        "padding: 6px 10px; border: 1px solid #3e3e3e; border-radius: 6px; font-size: 11.5px;"
    )
    layout.addWidget(win.lbl_queue_pipeline_strip)

    # Cloud-only estimate (hidden when empty or free local mode)
    win.lbl_queue_cost_estimate = QLabel("")
    win.lbl_queue_cost_estimate.setObjectName("statusLabel")
    win.lbl_queue_cost_estimate.setWordWrap(True)
    win.lbl_queue_cost_estimate.setVisible(False)
    layout.addWidget(win.lbl_queue_cost_estimate)

    # Action bar stays hidden until >= 1 video is queued
    win.queue_action_bar = QWidget()
    action_layout = QHBoxLayout(win.queue_action_bar)
    action_layout.setContentsMargins(0, 0, 0, 0)
    action_layout.setSpacing(8)
    win.btn_start = QPushButton("✨ Process Queue")
    win.btn_start.setObjectName("primaryBtn")
    win.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_start.setFixedHeight(38)
    win.btn_start.clicked.connect(win._start_processing)
    action_layout.addWidget(win.btn_start, 3)

    win.btn_queue_optimize = QPushButton("✨ Optimize Video")
    win.btn_queue_optimize.setObjectName("actionBtn")
    win.btn_queue_optimize.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_queue_optimize.setFixedHeight(38)
    win.btn_queue_optimize.setToolTip("Generate AI SEO for the selected video using your Channel DNA")
    win.btn_queue_optimize.clicked.connect(win._optimize_current_video)
    action_layout.addWidget(win.btn_queue_optimize, 1)

    win.btn_stop = QPushButton("Cancel")
    win.btn_stop.setObjectName("dangerBtn")
    win.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_stop.setEnabled(False)
    win.btn_stop.setFixedHeight(38)
    win.btn_stop.clicked.connect(win._cancel_processing)
    action_layout.addWidget(win.btn_stop, 1)
    win.queue_action_bar.setVisible(False)
    layout.addWidget(win.queue_action_bar)

    win.progress_bar = QProgressBar()
    win.progress_bar.setValue(0)
    win.progress_bar.setVisible(False)
    layout.addWidget(win.progress_bar)

    # Collapsed Activity Log drawer (replaces giant always-open black Console box)
    win.activity_log = CollapsibleActivityLog()
    win.console_log = win.activity_log.console_log
    if hasattr(win.console_log, "document"):
        win.console_log.document().setMaximumBlockCount(1500)
    layout.addWidget(win.activity_log)
    return page


def build_seo_workspace(win: Any) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.setSpacing(8)

    inspect_header = _toolbar_strip()
    inspect_header_layout = QHBoxLayout(inspect_header)
    inspect_header_layout.setContentsMargins(8, 6, 8, 6)
    inspect_header_layout.setSpacing(8)
    inspect_header_layout.addWidget(QLabel("Video"))
    win.combo_inspect_video = QComboBox()
    win.combo_inspect_video.setMinimumWidth(220)
    win.combo_inspect_video.currentIndexChanged.connect(win._on_inspect_combo_changed)
    inspect_header_layout.addWidget(win.combo_inspect_video)

    win.btn_optimize_video = QPushButton("✨ Optimize Video")
    win.btn_optimize_video.setObjectName("primaryBtn")
    win.btn_optimize_video.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_optimize_video.setToolTip("1-click AI SEO pass using your saved Channel DNA")
    win.btn_optimize_video.clicked.connect(win._optimize_current_video)
    inspect_header_layout.addWidget(win.btn_optimize_video)

    win.btn_ctr_preview = QPushButton("CTR Preview")
    win.btn_ctr_preview.setObjectName("actionBtn")
    win.btn_ctr_preview.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_ctr_preview.setToolTip("Preview this title and thumbnail in a local YouTube feed mock")
    win.btn_ctr_preview.clicked.connect(win._open_ctr_preview)
    inspect_header_layout.addWidget(win.btn_ctr_preview)

    win.btn_save_edits = QPushButton("Save edits")
    win.btn_save_edits.setObjectName("actionBtn")
    win.btn_save_edits.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_save_edits.clicked.connect(win._save_inspector_edits)
    inspect_header_layout.addWidget(win.btn_save_edits)

    win.btn_open_folder = QPushButton("Open folder")
    win.btn_open_folder.setObjectName("ghostBtn")
    win.btn_open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_open_folder.clicked.connect(win._open_current_video_folder)
    inspect_header_layout.addWidget(win.btn_open_folder)

    win.btn_send_to_uploader = QPushButton("Send to Publish")
    win.btn_send_to_uploader.setObjectName("actionBtn")
    win.btn_send_to_uploader.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_send_to_uploader.clicked.connect(win._send_current_to_uploader)
    inspect_header_layout.addWidget(win.btn_send_to_uploader)

    win.btn_seo_growth_studio = QPushButton("Audit && Ideas ↗")
    win.btn_seo_growth_studio.setObjectName("ghostBtn")
    win.btn_seo_growth_studio.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_seo_growth_studio.setToolTip("Open TubeDesk Growth Studio (100-Pt Audit, Competitor Spy & Viral Ideas)")
    win.btn_seo_growth_studio.clicked.connect(win._open_ai_portal)
    inspect_header_layout.addWidget(win.btn_seo_growth_studio)

    inspect_header_layout.addStretch()
    win.lbl_inspect_status = QLabel("Select a processed video")
    win.lbl_inspect_status.setWordWrap(True)
    inspect_header_layout.addWidget(win.lbl_inspect_status)
    layout.addWidget(inspect_header)

    inspector_splitter = QSplitter(Qt.Orientation.Horizontal)
    inspector_splitter.setChildrenCollapsible(False)

    left_scroll = QScrollArea()
    left_scroll.setWidgetResizable(True)
    insp_left = QWidget()
    insp_left_layout = QVBoxLayout(insp_left)
    insp_left_layout.setContentsMargins(4, 4, 8, 4)
    insp_left_layout.setSpacing(8)

    title_row = QHBoxLayout()
    title_row.addWidget(QLabel("Title"))
    title_row.addStretch()
    btn_copy_title = QPushButton("Copy")
    btn_copy_title.setObjectName("copyBtn")
    btn_copy_title.clicked.connect(lambda: win._copy_to_clipboard(win.insp_title.text(), "Title"))
    title_row.addWidget(btn_copy_title)
    insp_left_layout.addLayout(title_row)
    win.insp_title = QLineEdit()
    _apply_multilingual_font(win.insp_title, 10)
    insp_left_layout.addWidget(win.insp_title)

    desc_row = QHBoxLayout()
    desc_row.addWidget(QLabel("Description"))
    desc_row.addStretch()
    btn_copy_desc = QPushButton("Copy")
    btn_copy_desc.setObjectName("copyBtn")
    btn_copy_desc.clicked.connect(lambda: win._copy_to_clipboard(win.insp_desc.toPlainText(), "Description"))
    desc_row.addWidget(btn_copy_desc)
    insp_left_layout.addLayout(desc_row)
    win.insp_desc = QTextEdit()
    win.insp_desc.setMinimumHeight(160)
    _apply_multilingual_font(win.insp_desc, 10)
    insp_left_layout.addWidget(win.insp_desc)

    tags_row = QHBoxLayout()
    tags_row.addWidget(QLabel("Tags"))
    tags_row.addStretch()
    btn_copy_tags = QPushButton("Copy")
    btn_copy_tags.setObjectName("copyBtn")
    btn_copy_tags.clicked.connect(lambda: win._copy_to_clipboard(win.insp_tags.toPlainText(), "Tags"))
    tags_row.addWidget(btn_copy_tags)
    insp_left_layout.addLayout(tags_row)
    win.insp_tags = QTextEdit()
    win.insp_tags.setMaximumHeight(65)
    _apply_multilingual_font(win.insp_tags, 10)
    insp_left_layout.addWidget(win.insp_tags)

    thumb_prompt_row = QHBoxLayout()
    thumb_prompt_row.addWidget(QLabel("Thumbnail prompt"))
    thumb_prompt_row.addStretch()
    btn_copy_prompt = QPushButton("Copy")
    btn_copy_prompt.setObjectName("copyBtn")
    btn_copy_prompt.clicked.connect(
        lambda: win._copy_to_clipboard(win.insp_thumb_prompt.toPlainText(), "Thumbnail Prompt")
    )
    thumb_prompt_row.addWidget(btn_copy_prompt)
    insp_left_layout.addLayout(thumb_prompt_row)
    win.insp_thumb_prompt = QTextEdit()
    win.insp_thumb_prompt.setMaximumHeight(65)
    insp_left_layout.addWidget(win.insp_thumb_prompt)

    win.thumb_preview_box = QGroupBox("Thumbnail preview")
    thumb_box_layout = QVBoxLayout(win.thumb_preview_box)
    win.thumb_img_label = QLabel("No thumbnail yet")
    win.thumb_img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    win.thumb_img_label.setWordWrap(True)
    win.thumb_img_label.setObjectName("consoleLog")
    win.thumb_img_label.setMinimumHeight(180)
    thumb_box_layout.addWidget(win.thumb_img_label)
    insp_left_layout.addWidget(win.thumb_preview_box)
    left_scroll.setWidget(insp_left)
    inspector_splitter.addWidget(left_scroll)

    insp_right = QWidget()
    insp_right_layout = QVBoxLayout(insp_right)
    insp_right_layout.setContentsMargins(4, 4, 4, 4)
    trans_row = QHBoxLayout()
    trans_row.addWidget(QLabel("Transcript"))
    trans_row.addStretch()
    btn_import_srt = QPushButton("Import .srt / .txt")
    btn_import_srt.setObjectName("copyBtn")
    btn_import_srt.setToolTip("Load a manual transcript or .srt subtitle file (great fallback for rare languages)")
    btn_import_srt.clicked.connect(win._import_manual_transcript_dialog)
    trans_row.addWidget(btn_import_srt)
    btn_copy_trans = QPushButton("Copy transcript")
    btn_copy_trans.setObjectName("copyBtn")
    btn_copy_trans.clicked.connect(
        lambda: win._copy_to_clipboard(win.insp_transcript.toPlainText(), "Transcript")
    )
    trans_row.addWidget(btn_copy_trans)
    insp_right_layout.addLayout(trans_row)
    win.insp_transcript = QTextEdit()
    win.insp_transcript.setReadOnly(False)
    win.insp_transcript.setPlaceholderText(
        "Transcript appears here after processing — or paste / import your own .srt / summary and click Optimize Video."
    )
    _apply_multilingual_font(win.insp_transcript, 10)
    insp_right_layout.addWidget(win.insp_transcript)
    inspector_splitter.addWidget(insp_right)
    inspector_splitter.setSizes([560, 440])
    inspector_splitter.setMinimumHeight(340)

    # Outer scroll area prevents Audio Intelligence or Cloud Creator Skills from crushing Description/Transcript
    seo_scroll = QScrollArea()
    seo_scroll.setWidgetResizable(True)
    seo_scroll.setFrameShape(QFrame.Shape.NoFrame)
    seo_body = QWidget()
    seo_body_layout = QVBoxLayout(seo_body)
    seo_body_layout.setContentsMargins(0, 0, 4, 8)
    seo_body_layout.setSpacing(10)
    seo_body_layout.addWidget(inspector_splitter)

    from ui.audio_intelligence_panel import AudioIntelligencePanel

    win.audio_intel_panel = AudioIntelligencePanel(seo_body)
    win.audio_intel_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    win.audio_intel_panel.title_selected.connect(
        lambda t: win.insp_title.setText(t) if hasattr(win, "insp_title") else None
    )
    win.audio_intel_panel.send_clip_to_shorts.connect(
        lambda s, e, t: win._open_shorts_cutter(clips=[{"start": s, "end": e, "title": t}])
        if hasattr(win, "_open_shorts_cutter")
        else None
    )
    seo_body_layout.addWidget(win.audio_intel_panel)

    from ui.cloud_skills_widget import CloudSkillsPanel

    win.cloud_skills_panel = CloudSkillsPanel(win, parent=seo_body)
    win.cloud_skills_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    seo_body_layout.addWidget(win.cloud_skills_panel)
    seo_body_layout.addStretch(1)

    seo_scroll.setWidget(seo_body)
    layout.addWidget(seo_scroll, 1)
    return page


def build_publish_workspace(win: Any) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.setSpacing(8)

    yt_auth_card = QFrame()
    yt_auth_card.setObjectName("panelCard")
    yt_auth_layout = QHBoxLayout(yt_auth_card)
    yt_auth_layout.setContentsMargins(12, 8, 12, 8)
    win.lbl_channel_avatar = QLabel("YT")
    win.lbl_channel_avatar.setStyleSheet("font-weight: 700; font-size: 14px;")
    yt_auth_layout.addWidget(win.lbl_channel_avatar)
    win.lbl_channel_name = QLabel("Ready to export — connect YouTube only for direct upload")
    win.lbl_channel_name.setWordWrap(True)
    yt_auth_layout.addWidget(win.lbl_channel_name, 1)
    win.btn_auth_yt = QPushButton("Connect YouTube")
    win.btn_auth_yt.setObjectName("actionBtn")
    win.btn_auth_yt.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_auth_yt.clicked.connect(win._authenticate_youtube)
    yt_auth_layout.addWidget(win.btn_auth_yt)
    win.btn_select_secrets = QPushButton("Google App (.json)")
    win.btn_select_secrets.setObjectName("ghostBtn")
    win.btn_select_secrets.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_select_secrets.setVisible(False)
    win.btn_select_secrets.clicked.connect(win._select_secrets_file)
    yt_auth_layout.addWidget(win.btn_select_secrets)
    win.btn_disconnect_yt = QPushButton("Disconnect")
    win.btn_disconnect_yt.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_disconnect_yt.clicked.connect(win._disconnect_youtube)
    yt_auth_layout.addWidget(win.btn_disconnect_yt)
    layout.addWidget(yt_auth_card)

    toolbar = _toolbar_strip()
    yt_toolbar = QHBoxLayout(toolbar)
    yt_toolbar.setContentsMargins(8, 6, 8, 6)
    yt_toolbar.setSpacing(6)

    btn_load_bundles = QPushButton("Load bundles")
    btn_load_bundles.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_load_bundles.clicked.connect(win._load_bundle_folders_dialog)
    yt_toolbar.addWidget(btn_load_bundles)

    btn_sync_pl = QPushButton("Sync playlists")
    btn_sync_pl.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_sync_pl.clicked.connect(lambda: win._sync_channel_playlists(silent=False))
    yt_toolbar.addWidget(btn_sync_pl)

    btn_create_pl = QPushButton("Create playlist")
    btn_create_pl.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_create_pl.clicked.connect(win._show_create_playlist_dialog)
    yt_toolbar.addWidget(btn_create_pl)

    win.chk_made_for_kids = QCheckBox("Made for Kids")
    win.chk_made_for_kids.setChecked(False)
    yt_toolbar.addWidget(win.chk_made_for_kids)
    win.chk_ai_disclosure = QCheckBox("AI disclosure")
    win.chk_ai_disclosure.setChecked(False)
    win.chk_ai_disclosure.setToolTip("Send containsSyntheticMedia only when this is checked")
    yt_toolbar.addWidget(win.chk_ai_disclosure)
    from core.user_settings import load_user_settings as _load_caption_settings

    win.chk_auto_captions = QCheckBox("Upload Captions (400 quota)")
    win.chk_auto_captions.setChecked(bool(_load_caption_settings().get("auto_upload_captions")))
    win.chk_auto_captions.setToolTip(
        "Off by default. Uploading a captions.srt track uses about 400 YouTube quota units "
        "and requires the youtube.force-ssl scope."
    )
    win.chk_auto_captions.toggled.connect(win._persist_caption_upload_pref)
    yt_toolbar.addWidget(win.chk_auto_captions)
    win.btn_export_pack = QPushButton("Export Publish Pack")
    win.btn_export_pack.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_export_pack.clicked.connect(win._export_publish_pack)
    yt_toolbar.addWidget(win.btn_export_pack)

    btn_auto_sched = QPushButton("Auto-scheduler")
    btn_auto_sched.setObjectName("actionBtn")
    btn_auto_sched.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_auto_sched.setToolTip("Recurring release dates across the upload queue")
    btn_auto_sched.clicked.connect(win._show_smart_scheduler_dialog)
    yt_toolbar.addWidget(btn_auto_sched)

    btn_move_yt_up = QPushButton("Up")
    btn_move_yt_up.clicked.connect(lambda: win._move_yt_item_up())
    yt_toolbar.addWidget(btn_move_yt_up)
    btn_move_yt_down = QPushButton("Down")
    btn_move_yt_down.clicked.connect(lambda: win._move_yt_item_down())
    yt_toolbar.addWidget(btn_move_yt_down)

    yt_toolbar.addWidget(QLabel("Sort"))
    win.combo_sort_yt = QComboBox()
    win.combo_sort_yt.addItems([
        "Folder / disk order",
        "File date (oldest first)",
        "File date (newest first)",
        "Schedule (earliest)",
        "Schedule (latest)",
        "SEO title A–Z",
        "Filename A–Z",
        "Group by playlist",
        "Size (smallest)",
        "Size (largest)",
    ])
    win.combo_sort_yt.currentIndexChanged.connect(win._on_sort_yt_changed)
    yt_toolbar.addWidget(win.combo_sort_yt)

    yt_toolbar.addWidget(QLabel("Filter"))
    win.txt_filter_yt = QLineEdit()
    win.txt_filter_yt.setPlaceholderText("Filter…")
    win.txt_filter_yt.setClearButtonEnabled(True)
    win.txt_filter_yt.setFixedWidth(150)
    win.txt_filter_yt.textChanged.connect(win._filter_yt_table)
    yt_toolbar.addWidget(win.txt_filter_yt)

    btn_clear_yt = QPushButton("Clear")
    btn_clear_yt.setObjectName("dangerBtn")
    btn_clear_yt.clicked.connect(win._clear_upload_queue)
    yt_toolbar.addWidget(btn_clear_yt)
    yt_toolbar.addStretch()
    win.lbl_yt_queue_count = QLabel("Upload queue: 0")
    yt_toolbar.addWidget(win.lbl_yt_queue_count)
    layout.addWidget(toolbar)

    win.yt_table = QTableWidget(0, 10)
    win.yt_table.setAlternatingRowColors(True)
    win.yt_table.setHorizontalHeaderLabels([
        "#", "Status", "SEO Title", "Privacy", "Schedule", "Playlist",
        "Thumbnail", "URL", "Order", "Action",
    ])
    win.yt_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
    win.yt_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
    win.yt_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
    win.yt_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
    win.yt_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
    win.yt_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
    win.yt_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
    win.yt_table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Interactive)
    win.yt_table.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeMode.ResizeToContents)
    win.yt_table.horizontalHeader().setSectionResizeMode(9, QHeaderView.ResizeMode.ResizeToContents)
    win.yt_table.setColumnWidth(5, 210)
    win.yt_table.setColumnWidth(7, 180)
    win.yt_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    layout.addWidget(win.yt_table, 2)

    yt_action_layout = QHBoxLayout()
    win.btn_start_upload = QPushButton("Upload to YouTube")
    win.btn_start_upload.setObjectName("primaryBtn")
    win.btn_start_upload.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_start_upload.setMinimumHeight(42)
    win.btn_start_upload.setToolTip(
        "Review target channel, visibility, and thumbnail before uploading to YouTube"
    )
    win.btn_start_upload.clicked.connect(win._start_youtube_upload)
    yt_action_layout.addWidget(win.btn_start_upload, 3)
    win.btn_stop_upload = QPushButton("Cancel upload")
    win.btn_stop_upload.setObjectName("dangerBtn")
    win.btn_stop_upload.setEnabled(False)
    win.btn_stop_upload.setFixedHeight(40)
    win.btn_stop_upload.clicked.connect(win._cancel_youtube_upload)
    yt_action_layout.addWidget(win.btn_stop_upload, 1)
    layout.addLayout(yt_action_layout)

    win.yt_progress_bar = QProgressBar()
    win.yt_progress_bar.setValue(0)
    layout.addWidget(win.yt_progress_bar)
    return page


def build_insights_workspace(win: Any) -> QWidget:
    """Personalized channel intelligence + AI memory controls."""
    page = QWidget()
    page.setObjectName("workspaceChrome")
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)

    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(20, 16, 20, 24)
    layout.setSpacing(12)

    header_row = QHBoxLayout()
    title = QLabel("AI Growth Studio")
    title.setStyleSheet("font-size: 18px; font-weight: 700;")
    header_row.addWidget(title)
    header_row.addStretch(1)
    win.btn_refresh_memory = QPushButton("Sync from YouTube")
    win.btn_refresh_memory.setObjectName("actionBtn")
    win.btn_refresh_memory.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_refresh_memory.setToolTip(
        "Scan your connected channel videos, topics, and tags to enrich Channel DNA"
    )
    win.btn_refresh_memory.clicked.connect(win._refresh_channel_memory)
    header_row.addWidget(win.btn_refresh_memory)
    win.btn_open_portal = QPushButton("Launch Growth Studio ↗")
    win.btn_open_portal.setObjectName("primaryBtn")
    win.btn_open_portal.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_open_portal.setToolTip("Open Free VidIQ Alternative (100-Pt Audit, Competitor Spy, Ideas & Scripts)")
    win.btn_open_portal.clicked.connect(win._open_ai_portal)
    header_row.addWidget(win.btn_open_portal)
    layout.addLayout(header_row)

    blurb = QLabel(
        "Channel intelligence tailored to your real uploads and Channel DNA profile."
    )
    blurb.setWordWrap(True)
    layout.addWidget(blurb)

    win.lbl_memory_status = QLabel("Profile not personalized yet")
    win.lbl_memory_status.setWordWrap(True)
    layout.addWidget(win.lbl_memory_status)

    cols = QHBoxLayout()
    cols.setSpacing(12)

    left = QVBoxLayout()
    entity_box = QGroupBox("Channel identity")
    entity_layout = QVBoxLayout(entity_box)
    win.lbl_insight_brand = QLabel("Brand: —")
    win.lbl_insight_brand.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_brand)
    win.lbl_insight_persona = QLabel("Positioning: —")
    win.lbl_insight_persona.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_persona)
    win.lbl_insight_audience = QLabel("Audience: —")
    win.lbl_insight_audience.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_audience)
    win.lbl_insight_language = QLabel("Language: —")
    entity_layout.addWidget(win.lbl_insight_language)
    win.lbl_insight_tone = QLabel("Voice / tone: —")
    win.lbl_insight_tone.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_tone)
    left.addWidget(entity_box)

    pillars_box = QGroupBox("Content Pillars && Topics")
    pillars_layout = QVBoxLayout(pillars_box)
    win.lbl_insight_pillars = QLabel("Pillars: —")
    win.lbl_insight_pillars.setWordWrap(True)
    pillars_layout.addWidget(win.lbl_insight_pillars)
    win.lbl_insight_topics = QLabel("Frequent topics: —")
    win.lbl_insight_topics.setWordWrap(True)
    pillars_layout.addWidget(win.lbl_insight_topics)
    left.addWidget(pillars_box)
    left.addStretch(1)

    right = QVBoxLayout()
    tags_box = QGroupBox("Tags && Indexing")
    tags_layout = QVBoxLayout(tags_box)
    win.lbl_insight_tags = QLabel("Top tags: —")
    win.lbl_insight_tags.setWordWrap(True)
    tags_layout.addWidget(win.lbl_insight_tags)
    win.lbl_insight_index = QLabel("Index terms: —")
    win.lbl_insight_index.setWordWrap(True)
    tags_layout.addWidget(win.lbl_insight_index)
    win.lbl_insight_videos = QLabel("Videos analyzed: 0")
    tags_layout.addWidget(win.lbl_insight_videos)
    right.addWidget(tags_box)

    brief_box = QGroupBox("Channel brief")
    brief_layout = QVBoxLayout(brief_box)
    win.txt_agent_brief = QTextEdit()
    win.txt_agent_brief.setReadOnly(True)
    win.txt_agent_brief.setMinimumHeight(220)
    win.txt_agent_brief.setPlaceholderText(
        "Set your Channel DNA in Settings or sync your YouTube channel to populate your brief."
    )
    brief_layout.addWidget(win.txt_agent_brief)
    right.addWidget(brief_box)
    right.addStretch(1)

    cols.addLayout(left, 1)
    cols.addLayout(right, 1)
    layout.addLayout(cols)

    scroll.setWidget(container)
    outer.addWidget(scroll)
    return page


def build_settings_workspace(win: Any) -> QWidget:
    """3-Tab Settings workspace: Channel DNA · AI & Connections · Advanced."""
    from core.ai_gate import get_active_byo_credentials, get_ai_status
    from core.user_settings import load_user_settings
    from ui.account_plan_card import AccountPlanCard
    from ui.channel_dna_widget import ChannelDNAWidget
    from ui.thumbnail_engine_card import ThumbnailEngineCard

    _settings = load_user_settings()
    _byo = get_active_byo_credentials()
    _ai = get_ai_status()

    page = QWidget()
    page.setObjectName("workspaceChrome")
    outer = QVBoxLayout(page)
    outer.setContentsMargins(16, 12, 16, 12)
    outer.setSpacing(10)

    header = QLabel("Settings")
    header.setStyleSheet("font-size: 18px; font-weight: 700;")
    outer.addWidget(header)

    win.lbl_settings_lock_banner = QLabel(
        "🔒 Processing in progress — settings and model changes are paused "
        "until the current queue finishes or you click Cancel."
    )
    win.lbl_settings_lock_banner.setObjectName("processingLockBanner")
    win.lbl_settings_lock_banner.setWordWrap(True)
    win.lbl_settings_lock_banner.setStyleSheet(
        "padding: 9px 12px; border: 1px solid #d97706; border-radius: 6px; "
        "background-color: rgba(245, 158, 11, 0.14); color: #f59e0b; font-weight: 600;"
    )
    win.lbl_settings_lock_banner.setVisible(False)
    outer.addWidget(win.lbl_settings_lock_banner)

    win.settings_tabs = QTabWidget()
    win.settings_tabs.setObjectName("settingsTabs")

    # ── TAB 1: Channel DNA (Set-Once Personalization) ────────────
    tab_dna_scroll = QScrollArea()
    tab_dna_scroll.setWidgetResizable(True)
    tab_dna_scroll.setFrameShape(QFrame.Shape.NoFrame)
    tab_dna_inner = QWidget()
    dna_lay = QVBoxLayout(tab_dna_inner)
    dna_lay.setContentsMargins(14, 14, 14, 18)
    dna_lay.setSpacing(12)

    win.channel_dna_widget = ChannelDNAWidget(win)
    win.channel_dna_widget.profile_saved.connect(win._on_channel_dna_saved)
    dna_lay.addWidget(win.channel_dna_widget)

    # Creator media branding right inside Channel DNA (Intro clip + Face/Avatar)
    brand_media_row = QHBoxLayout()
    brand_media_row.setSpacing(12)

    intro_box = QGroupBox("Channel Intro Clip (Optional)")
    intro_layout = QVBoxLayout(intro_box)
    win.intro_card = QFrame()
    win.intro_card.setObjectName("panelCard")
    intro_card_layout = QVBoxLayout(win.intro_card)
    intro_card_layout.setContentsMargins(10, 8, 10, 8)
    intro_card_layout.setSpacing(6)
    win.chk_intro_enable_dna = QCheckBox("Auto-attach intro clip to processed videos")
    win.chk_intro_enable_dna.setCursor(Qt.CursorShape.PointingHandCursor)
    win.chk_intro_enable_dna.setChecked(bool(getattr(win, "auto_attach_intro", False)))
    win.chk_intro_enable_dna.toggled.connect(win._toggle_intro_options)
    intro_card_layout.addWidget(win.chk_intro_enable_dna)
    win.lbl_intro_status = QLabel()
    win.lbl_intro_status.setWordWrap(True)
    intro_card_layout.addWidget(win.lbl_intro_status)
    intro_file_row = QHBoxLayout()
    win.txt_intro_path = QLineEdit()
    win.txt_intro_path.setPlaceholderText("Select an intro clip (.mp4, .mov, .mkv, .webm)")
    win.txt_intro_path.setText(win.intro_video_path)
    win.txt_intro_path.textChanged.connect(win._on_intro_path_changed)
    intro_file_row.addWidget(win.txt_intro_path, 1)
    win.btn_browse_intro = QPushButton("Browse")
    win.btn_browse_intro.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_browse_intro.clicked.connect(win._browse_intro_dialog)
    intro_file_row.addWidget(win.btn_browse_intro)
    win.btn_reset_intro = QPushButton("Clear")
    win.btn_reset_intro.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_reset_intro.clicked.connect(win._reset_intro_dialog)
    intro_file_row.addWidget(win.btn_reset_intro)
    intro_card_layout.addLayout(intro_file_row)
    win.lbl_triggers_info = QLabel("Auto-inserts before your video intro phrase when enabled.")
    win.lbl_triggers_info.setWordWrap(True)
    win.lbl_triggers_info.setObjectName("statusLabel")
    intro_card_layout.addWidget(win.lbl_triggers_info)
    intro_layout.addWidget(win.intro_card)
    brand_media_row.addWidget(intro_box, 1)

    avatar_box = QGroupBox("Face / Avatar Reference (Thumbnails)")
    avatar_layout = QVBoxLayout(avatar_box)
    char_card = QFrame()
    char_card.setObjectName("panelCard")
    char_card_layout = QVBoxLayout(char_card)
    char_card_layout.setContentsMargins(10, 8, 10, 8)
    char_row = QHBoxLayout()
    win.lbl_char_preview = QLabel("—")
    win.lbl_char_preview.setFixedSize(48, 48)
    win.lbl_char_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
    char_row.addWidget(win.lbl_char_preview)
    win.lbl_char_name = QLabel()
    win.lbl_char_name.setWordWrap(True)
    char_row.addWidget(win.lbl_char_name, 1)
    char_card_layout.addLayout(char_row)
    btn_char_row = QHBoxLayout()
    win.btn_select_character = QPushButton("Choose Image")
    win.btn_select_character.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_select_character.clicked.connect(win._select_character_image_dialog)
    btn_char_row.addWidget(win.btn_select_character)
    win.btn_reset_character = QPushButton("Clear")
    win.btn_reset_character.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_reset_character.clicked.connect(win._reset_character_image)
    btn_char_row.addWidget(win.btn_reset_character)
    btn_char_row.addStretch(1)
    char_card_layout.addLayout(btn_char_row)
    avatar_layout.addWidget(char_card)
    brand_media_row.addWidget(avatar_box, 1)
    dna_lay.addLayout(brand_media_row)
    dna_lay.addStretch(1)
    tab_dna_scroll.setWidget(tab_dna_inner)
    win.settings_tabs.addTab(tab_dna_scroll, "Channel DNA")

    # ── TAB 2: AI & Connections ──────────────────────────────────
    tab_ai_scroll = QScrollArea()
    win.settings_ai_scroll = tab_ai_scroll
    tab_ai_scroll.setWidgetResizable(True)
    tab_ai_scroll.setFrameShape(QFrame.Shape.NoFrame)
    tab_ai_inner = QWidget()
    ai_lay = QVBoxLayout(tab_ai_inner)
    ai_lay.setContentsMargins(14, 14, 14, 18)
    ai_lay.setSpacing(12)

    ai_hero = QFrame()
    ai_hero.setObjectName("panelCard")
    ai_hero_lay = QHBoxLayout(ai_hero)
    ai_hero_lay.setContentsMargins(14, 12, 14, 12)
    win.lbl_engine_billing_banner = QLabel(_ai["pill_text"] + " — " + _ai["tooltip"])
    win.lbl_engine_billing_banner.setObjectName("engineBillingBanner")
    win.lbl_engine_billing_banner.setWordWrap(True)
    ai_hero_lay.addWidget(win.lbl_engine_billing_banner, 1)
    win.btn_connect_ai_quick = QPushButton("Connect / Change AI Key")
    win.btn_connect_ai_quick.setObjectName("primaryBtn")
    win.btn_connect_ai_quick.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_connect_ai_quick.clicked.connect(win._open_ai_connect_dialog)
    ai_hero_lay.addWidget(win.btn_connect_ai_quick)
    ai_lay.addWidget(ai_hero)

    # Live 1-line Active Pipeline Strip
    win.lbl_ai_pipeline_strip = QLabel("")
    win.lbl_ai_pipeline_strip.setWordWrap(True)
    win.lbl_ai_pipeline_strip.setStyleSheet(
        "padding: 8px 12px; border: 1px solid #2d9d78; border-radius: 6px; "
        "font-weight: 600; font-size: 12px;"
    )
    ai_lay.addWidget(win.lbl_ai_pipeline_strip)

    # 3 Mutually Exclusive Engine Mode Cards
    engine_box = QGroupBox("Choose Engine Mode (Mutually Exclusive)")
    engine_layout = QVBoxLayout(engine_box)
    engine_layout.setSpacing(8)
    cards_row = QHBoxLayout()
    cards_row.setSpacing(10)

    def _make_mode_card(title: str, subtitle: str, mode_key: str) -> QPushButton:
        btn = QPushButton(f"{title}\n{subtitle}")
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(68)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setStyleSheet(
            "QPushButton { text-align: left; padding: 10px 12px; border: 1px solid #3e3e3e; "
            "border-radius: 8px; font-weight: 600; font-size: 12px; }"
            "QPushButton:checked { border: 2px solid #1473e6; background-color: #1473e622; }"
        )
        btn.clicked.connect(lambda _=False, mk=mode_key: getattr(win, "_select_engine_mode", lambda *_: None)(mk))
        return btn

    win.btn_mode_cloud = _make_mode_card(
        "1. TubeDesk Cloud",
        "All-in-one managed · Transcribe + SEO + Thumbnails",
        "cloud",
    )
    win.btn_mode_hybrid = _make_mode_card(
        "2. Own API Key + Local",
        "Cloud PAUSED (0 cr) · Local Whisper + BYO SEO",
        "hybrid_byo",
    )
    win.btn_mode_offline = _make_mode_card(
        "3. 100% Offline PC",
        "Cloud && APIs PAUSED · Local Whisper + Ollama",
        "offline_local",
    )
    for _mc in (win.btn_mode_cloud, win.btn_mode_hybrid, win.btn_mode_offline):
        cards_row.addWidget(_mc, 1)
    engine_layout.addLayout(cards_row)

    # Hidden legacy combo kept synced for backward compatibility with existing slots/tests
    win.execution_mode_combo = QComboBox()
    win.execution_mode_combo.addItem("Your Own Free AI Key / Local Ollama", EXECUTION_MODE_LOCAL)
    win.execution_mode_combo.addItem("TubeDesk Cloud (Zero Setup)", EXECUTION_MODE_CLOUD)
    idx = win.execution_mode_combo.findData(_settings.get("execution_mode") or EXECUTION_MODE_LOCAL)
    win.execution_mode_combo.setCurrentIndex(max(0, idx))
    _protect_combo_wheel(win.execution_mode_combo)
    win.execution_mode_combo.setVisible(False)
    engine_layout.addWidget(win.execution_mode_combo)
    win.execution_mode_combo.currentIndexChanged.connect(win._on_execution_mode_changed)
    ai_lay.addWidget(engine_box)

    win.lbl_cloud_managed_note = QLabel(
        "Managed by TubeDesk Cloud — local models and personal API keys are paused."
    )
    win.lbl_cloud_managed_note.setObjectName("statusLabel")
    win.lbl_cloud_managed_note.setWordWrap(True)
    ai_lay.addWidget(win.lbl_cloud_managed_note)

    # Single unified Account & Plan card (collapses to compact PAUSED strip in Modes 2 & 3)
    win.account_plan_card = AccountPlanCard(win)
    ai_lay.addWidget(win.account_plan_card)

    # Mode 2 (Hybrid): BYO API Key SEO + Local Whisper Transcription
    groq_box = QGroupBox("Mode 2 — Own API Key + Local Models (Hybrid)")
    groq_layout = QVBoxLayout(groq_box)
    groq_layout.setSpacing(8)
    win.lbl_groq_hint = QLabel()
    win.lbl_groq_hint.setWordWrap(True)
    groq_layout.addWidget(win.lbl_groq_hint)

    prov_row = QHBoxLayout()
    prov_row.addWidget(QLabel("SEO Provider:"))
    win.byo_provider_combo = QComboBox()
    win.byo_provider_combo.addItem("Groq (Free & Fast)", "groq")
    win.byo_provider_combo.addItem("Google Gemini", "gemini")
    win.byo_provider_combo.addItem("OpenAI", "openai")
    _saved_byo_prov = str(_settings.get("ai_provider") or "groq").strip().lower()
    if _saved_byo_prov not in ("groq", "gemini", "openai"):
        _saved_byo_prov = "groq"
    win.byo_provider_combo.setCurrentIndex(max(0, win.byo_provider_combo.findData(_saved_byo_prov)))
    _protect_combo_wheel(win.byo_provider_combo)
    win.byo_provider_combo.currentIndexChanged.connect(
        lambda *_: getattr(win, "_on_byo_provider_changed", lambda *_: None)()
    )
    prov_row.addWidget(win.byo_provider_combo, 1)
    groq_layout.addLayout(prov_row)

    groq_layout.addWidget(QLabel("SEO / Titles / Descriptions — Primary API Key"))
    pk_row = QHBoxLayout()
    win.key_input = QLineEdit()
    win.key_input.setEchoMode(QLineEdit.EchoMode.Password)
    win.key_input.setPlaceholderText("Paste your Groq, Gemini, or OpenAI API key")
    win.key_input.setText(_byo.get("api_key") or os.getenv("GROQ_API_KEY", PRIMARY_GROQ_KEY or ""))
    win.key_input.textChanged.connect(win._update_groq_hint)
    pk_row.addWidget(win.key_input, 1)
    win.btn_test_primary_key = QPushButton("Test API Key")
    win.btn_test_primary_key.setObjectName("actionBtn")
    win.btn_test_primary_key.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_test_primary_key.clicked.connect(
        lambda: getattr(win, "_test_byo_key_async", lambda **_: None)(is_fallback=False)
    )
    pk_row.addWidget(win.btn_test_primary_key)
    groq_layout.addLayout(pk_row)
    win.lbl_primary_key_test = QLabel("")
    win.lbl_primary_key_test.setObjectName("statusLabel")
    win.lbl_primary_key_test.setWordWrap(True)
    groq_layout.addWidget(win.lbl_primary_key_test)

    groq_layout.addWidget(QLabel("Fallback API Key (optional)"))
    fk_row = QHBoxLayout()
    win.fallback_key_input = QLineEdit()
    win.fallback_key_input.setEchoMode(QLineEdit.EchoMode.Password)
    win.fallback_key_input.setText(_byo.get("fallback_key") or os.getenv("GROQ_FALLBACK_KEY", FALLBACK_GROQ_KEY or ""))
    fk_row.addWidget(win.fallback_key_input, 1)
    win.btn_test_fallback_key = QPushButton("Test Fallback")
    win.btn_test_fallback_key.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_test_fallback_key.clicked.connect(
        lambda: getattr(win, "_test_byo_key_async", lambda **_: None)(is_fallback=True)
    )
    fk_row.addWidget(win.btn_test_fallback_key)
    groq_layout.addLayout(fk_row)
    win.lbl_fallback_key_test = QLabel("")
    win.lbl_fallback_key_test.setObjectName("statusLabel")
    win.lbl_fallback_key_test.setWordWrap(True)
    groq_layout.addWidget(win.lbl_fallback_key_test)

    ai_model_row = QHBoxLayout()
    ai_model_row.addWidget(QLabel("SEO Model:"))
    win.groq_model_combo = QComboBox()
    _default_groq = DEFAULT_GROQ_MODEL or "openai/gpt-oss-20b"
    win.groq_model_combo.addItem("Groq Fast SEO (GPT-OSS 20B)", _default_groq)
    win.groq_model_combo.addItem("Groq Fast SEO (Llama 3.3 70B)", "llama-3.3-70b-versatile")
    _protect_combo_wheel(win.groq_model_combo)
    ai_model_row.addWidget(win.groq_model_combo, 1)
    groq_layout.addLayout(ai_model_row)

    # Transcription Row (Local Whisper)
    hw_row = QHBoxLayout()
    win.lbl_hybrid_whisper_status = QLabel("Video Transcription: Local Whisper")
    win.lbl_hybrid_whisper_status.setWordWrap(True)
    hw_row.addWidget(win.lbl_hybrid_whisper_status, 1)
    btn_hyb_models = QPushButton("Manage Models")
    btn_hyb_models.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_hyb_models.clicked.connect(lambda: getattr(win, "_switch_workspace", lambda *_: None)("models"))
    hw_row.addWidget(btn_hyb_models)
    groq_layout.addLayout(hw_row)

    win.local_byok_panel = groq_box
    ai_lay.addWidget(groq_box)

    # Mode 3 (100% Offline PC): Local Whisper + Local Ollama
    offline_box = QGroupBox("Mode 3 — 100% Offline / Local PC (Whisper + Ollama)")
    off_lay = QVBoxLayout(offline_box)
    off_lay.setSpacing(8)
    off_note = QLabel(
        "TubeDesk Cloud and external BYO API keys are strictly PAUSED. Everything runs locally on your PC."
    )
    off_note.setObjectName("statusLabel")
    off_note.setWordWrap(True)
    off_lay.addWidget(off_note)

    off_w_row = QHBoxLayout()
    win.lbl_offline_whisper_status = QLabel("Transcription: Local Whisper")
    win.lbl_offline_whisper_status.setWordWrap(True)
    off_w_row.addWidget(win.lbl_offline_whisper_status, 1)
    btn_off_w_models = QPushButton("Check / Manage Whisper")
    btn_off_w_models.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_off_w_models.clicked.connect(lambda: getattr(win, "_switch_workspace", lambda *_: None)("models"))
    off_w_row.addWidget(btn_off_w_models)
    off_lay.addLayout(off_w_row)

    off_o_row = QHBoxLayout()
    win.lbl_ollama_check_status = QLabel("SEO (Local Ollama): Click Check Ollama to test 127.0.0.1:11434.")
    win.lbl_ollama_check_status.setWordWrap(True)
    off_o_row.addWidget(win.lbl_ollama_check_status, 1)
    win.btn_check_ollama = QPushButton("Check Ollama")
    win.btn_check_ollama.setObjectName("actionBtn")
    win.btn_check_ollama.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_check_ollama.clicked.connect(lambda: getattr(win, "_check_ollama_async", lambda: None)())
    off_o_row.addWidget(win.btn_check_ollama)
    btn_off_o_models = QPushButton("Open Models Tab")
    btn_off_o_models.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_off_o_models.clicked.connect(lambda: getattr(win, "_switch_workspace", lambda *_: None)("models"))
    off_o_row.addWidget(btn_off_o_models)
    off_lay.addLayout(off_o_row)

    win.offline_local_panel = offline_box
    ai_lay.addWidget(offline_box)

    # Simple Automation Preferences
    auto_box = QGroupBox("Workflow Defaults")
    auto_layout = QVBoxLayout(auto_box)
    win.mode_combo = QComboBox()
    win.mode_combo.addItems([
        "Review first (local bundle only — never uploads automatically)",
    ])
    win.mode_combo.setCurrentIndex(0)
    _protect_combo_wheel(win.mode_combo)
    auto_layout.addWidget(win.mode_combo)
    safe_wf_note = QLabel(
        "Queue processing saves local bundles only. All YouTube uploads happen exclusively "
        "from the Publish tab after explicit confirmation."
    )
    safe_wf_note.setObjectName("statusLabel")
    safe_wf_note.setWordWrap(True)
    auto_layout.addWidget(safe_wf_note)
    win.chk_auto_bundle = QCheckBox("Organize each video into its own ready folder")
    win.chk_auto_bundle.setChecked(True)
    auto_layout.addWidget(win.chk_auto_bundle)
    win.chk_auto_rename = QCheckBox("Rename video files to match SEO title")
    win.chk_auto_rename.setChecked(True)
    auto_layout.addWidget(win.chk_auto_rename)
    win.chk_auto_export = QCheckBox("Save SEO metadata (.txt && .json)")
    win.chk_auto_export.setChecked(True)
    auto_layout.addWidget(win.chk_auto_export)
    win.chk_auto_thumbnail = QCheckBox("Generate AI thumbnail")
    win.chk_auto_thumbnail.setChecked(True)
    win.chk_auto_thumbnail.toggled.connect(lambda *_: getattr(win, "_refresh_queue_cost_estimate", lambda: None)())
    auto_layout.addWidget(win.chk_auto_thumbnail)
    win.chk_auto_intro = QCheckBox("Auto-attach intro clip")
    win.chk_auto_intro.setChecked(DEFAULT_AUTO_ATTACH_INTRO)
    win.chk_auto_intro.toggled.connect(win._toggle_intro_options)
    auto_layout.addWidget(win.chk_auto_intro)
    auto_layout.addWidget(QLabel("Extra SEO instructions (optional)"))
    win.txt_custom_instructions = QLineEdit()
    win.txt_custom_instructions.setPlaceholderText("e.g. Keep titles under 60 characters")
    auto_layout.addWidget(win.txt_custom_instructions)
    ai_lay.addWidget(auto_box)

    # Transparent 3-Mode Thumbnail Engine card
    win.thumbnail_engine_card = ThumbnailEngineCard(win)
    ai_lay.addWidget(win.thumbnail_engine_card)

    # Simple YouTube connection shortcut
    yt_card = QFrame()
    yt_card.setObjectName("panelCard")
    yt_card_lay = QHBoxLayout(yt_card)
    yt_card_lay.setContentsMargins(14, 12, 14, 12)
    yt_lbl = QLabel("YouTube Connection — Optional (required only for direct upload)")
    yt_lbl.setWordWrap(True)
    yt_card_lay.addWidget(yt_lbl, 1)
    btn_open_yt = QPushButton("Connect / Manage YouTube")
    btn_open_yt.setObjectName("actionBtn")
    btn_open_yt.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_open_yt.clicked.connect(win._add_youtube_channel)
    win.btn_open_yt_settings = btn_open_yt
    yt_card_lay.addWidget(btn_open_yt)
    ai_lay.addWidget(yt_card)
    ai_lay.addStretch(1)

    tab_ai_scroll.setWidget(tab_ai_inner)
    win.settings_tabs.addTab(tab_ai_scroll, "AI && Connections")

    # ── TAB 3: Advanced (Technical plumbing tucked away) ─────────
    tab_adv_scroll = QScrollArea()
    tab_adv_scroll.setWidgetResizable(True)
    tab_adv_scroll.setFrameShape(QFrame.Shape.NoFrame)
    tab_adv_inner = QWidget()
    adv_lay = QVBoxLayout(tab_adv_inner)
    adv_lay.setContentsMargins(14, 14, 14, 18)
    adv_lay.setSpacing(12)

    adv_note = QLabel("Technical engine settings. Most creators can leave these on default.")
    adv_note.setObjectName("statusLabel")
    adv_lay.addWidget(adv_note)

    whisper_box = QGroupBox("Local Transcription (Whisper Engine)")
    win.whisper_panel = whisper_box
    whisper_layout = QVBoxLayout(whisper_box)
    win.lbl_hw_chip = QLabel("Hardware recommendation loads in the background.")
    win.lbl_hw_chip.setWordWrap(True)
    whisper_layout.addWidget(win.lbl_hw_chip)
    wgrid = QGridLayout()
    wgrid.addWidget(QLabel("Processor"), 0, 0)
    win.device_combo = QComboBox()
    win.device_combo.addItem("GPU (Fast)", "cuda")
    win.device_combo.addItem("CPU (Compatible)", "cpu")
    _saved_dev = _settings.get("whisper_device") or DEFAULT_WHISPER_DEVICE
    _dev_idx = win.device_combo.findData(_saved_dev)
    win.device_combo.setCurrentIndex(max(0, _dev_idx))
    wgrid.addWidget(win.device_combo, 0, 1)
    wgrid.addWidget(QLabel("Model"), 0, 2)
    win.model_combo = QComboBox()
    win.model_combo.addItems(AVAILABLE_WHISPER_MODELS)
    win.model_combo.setCurrentText(_settings.get("whisper_model") or DEFAULT_WHISPER_MODEL)
    wgrid.addWidget(win.model_combo, 0, 3)
    wgrid.addWidget(QLabel("Quality / Memory"), 1, 0)
    win.compute_combo = QComboBox()
    _compute_labels = {
        "int8_float16": "Balanced",
        "float16": "High Precision (GPU)",
        "int8": "Low Memory",
        "float32": "Full Precision",
    }
    for _ctype in AVAILABLE_COMPUTE_TYPES:
        win.compute_combo.addItem(_compute_labels.get(_ctype, _ctype), _ctype)
    _saved_cmp = _settings.get("whisper_compute_type") or DEFAULT_WHISPER_COMPUTE_TYPE
    _cmp_idx = win.compute_combo.findData(_saved_cmp)
    win.compute_combo.setCurrentIndex(max(0, _cmp_idx))
    wgrid.addWidget(win.compute_combo, 1, 1)
    wgrid.addWidget(QLabel("Video Language"), 1, 2)
    from core.language_support import GLOBAL_LANGUAGES
    win.lang_combo = QComboBox()
    for _lang in GLOBAL_LANGUAGES:
        if _lang == "Auto-Detect":
            win.lang_combo.addItem("Auto-Detect (Dynamic per video)", "auto_dynamic")
        else:
            win.lang_combo.addItem(_lang, "override")
    saved_lang = _settings.get("whisper_language") or "Auto-Detect"
    if saved_lang.lower().startswith("auto-detect"):
        win.lang_combo.setCurrentIndex(0)
    elif win.lang_combo.findText(saved_lang) >= 0:
        win.lang_combo.setCurrentText(saved_lang)
    wgrid.addWidget(win.lang_combo, 1, 3)
    whisper_layout.addLayout(wgrid)

    win.chk_pin_seo_language = QCheckBox(
        "Pin SEO output language to Channel DNA (instead of each video's detected language)"
    )
    win.chk_pin_seo_language.setChecked(bool(_settings.get("pin_seo_language_to_dna", False)))
    win.chk_pin_seo_language.toggled.connect(
        lambda checked: win._persist_whisper_settings()
    )
    whisper_layout.addWidget(win.chk_pin_seo_language)

    win.deep_audio_analysis_cb = QCheckBox(
        "Deep Audio Intelligence && Resumable Checkpoints (0 AI credits)"
    )
    win.deep_audio_analysis_cb.setChecked(bool(_settings.get("deep_audio_analysis", True)))
    win.deep_audio_analysis_cb.toggled.connect(lambda _c: win._persist_whisper_settings())
    whisper_layout.addWidget(win.deep_audio_analysis_cb)

    win.speech_audio_cleanup_cb = QCheckBox(
        "Speech Audio Cleanup before Transcription (denoise + normalize)"
    )
    win.speech_audio_cleanup_cb.setChecked(bool(_settings.get("speech_audio_cleanup", True)))
    win.speech_audio_cleanup_cb.toggled.connect(lambda _c: win._persist_whisper_settings())
    whisper_layout.addWidget(win.speech_audio_cleanup_cb)

    whisper_btns = QHBoxLayout()
    win.btn_auto_whisper = QPushButton("Auto-configure for this PC")
    win.btn_auto_whisper.clicked.connect(win._auto_configure_whisper)
    win.btn_rerun_wizard = QPushButton("Run setup wizard")
    win.btn_rerun_wizard.clicked.connect(win._open_setup_wizard)
    win.btn_open_logs = QPushButton("Open log folder")
    win.btn_open_logs.clicked.connect(win._open_log_folder)
    win.btn_open_data = QPushButton("Open Data Folder")
    win.btn_open_data.clicked.connect(win._open_data_folder)
    win.btn_fresh_profile = QPushButton("Reset Local Data (Fresh User Test)")
    win.btn_fresh_profile.clicked.connect(win._fresh_user_test_help)
    for btn in (win.btn_auto_whisper, win.btn_rerun_wizard, win.btn_open_logs, win.btn_open_data, win.btn_fresh_profile):
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        whisper_btns.addWidget(btn)
    whisper_layout.addLayout(whisper_btns)
    adv_lay.addWidget(whisper_box)

    extra_triggers_box = QGroupBox("Custom Intro Trigger Phrases")
    et_lay = QVBoxLayout(extra_triggers_box)
    win.txt_custom_triggers = QLineEdit()
    win.txt_custom_triggers.setPlaceholderText("Optional custom triggers, comma-separated")
    et_lay.addWidget(win.txt_custom_triggers)
    adv_lay.addWidget(extra_triggers_box)

    google_adv_box = QGroupBox("Connect Your Own Google App")
    ga_lay = QHBoxLayout(google_adv_box)
    ga_lay.addWidget(QLabel("Connect with your own Google Cloud app (5-Step Guided Setup)"), 1)
    btn_guided_google = QPushButton("Open Guided Setup")
    btn_guided_google.setObjectName("actionBtn")
    btn_guided_google.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_guided_google.clicked.connect(win._add_youtube_channel)
    win.btn_guided_google = btn_guided_google
    ga_lay.addWidget(btn_guided_google)
    btn_adv_secrets = QPushButton("Browse JSON File")
    btn_adv_secrets.setObjectName("ghostBtn")
    btn_adv_secrets.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_adv_secrets.clicked.connect(win._select_secrets_file)
    ga_lay.addWidget(btn_adv_secrets)
    adv_lay.addWidget(google_adv_box)

    from config import APP_VERSION

    updates_box = QGroupBox("Updates")
    up_lay = QHBoxLayout(updates_box)
    win.lbl_update_version = QLabel(f"TubeDesk v{APP_VERSION}")
    win.lbl_update_version.setStyleSheet("font-weight: 600;")
    up_lay.addWidget(win.lbl_update_version)
    win.lbl_update_status = QLabel("Checks automatically on startup.")
    win.lbl_update_status.setObjectName("statusLabel")
    up_lay.addWidget(win.lbl_update_status, 1)
    win.btn_check_updates = QPushButton("Check for Updates")
    win.btn_check_updates.setObjectName("actionBtn")
    win.btn_check_updates.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_check_updates.clicked.connect(win._check_for_updates_manual)
    up_lay.addWidget(win.btn_check_updates)
    adv_lay.addWidget(updates_box)

    feedback_box = QGroupBox("Feedback && Community")
    fb_lay = QHBoxLayout(feedback_box)
    fb_lay.addWidget(
        QLabel("Found a bug or have an idea? Send a report with optional anonymized diagnostics."),
        1,
    )
    win.btn_open_feedback = QPushButton("Report Bug / Request Feature")
    win.btn_open_feedback.setObjectName("actionBtn")
    win.btn_open_feedback.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_open_feedback.clicked.connect(win._open_feedback_dialog)
    fb_lay.addWidget(win.btn_open_feedback)
    adv_lay.addWidget(feedback_box)

    privacy_box = QGroupBox("Privacy && Anonymous Analytics")
    pr_lay = QVBoxLayout(privacy_box)
    win.chk_telemetry_enabled = QCheckBox(
        "Share anonymous usage statistics to help improve TubeDesk"
    )
    win.chk_telemetry_enabled.setCursor(Qt.CursorShape.PointingHandCursor)
    win.chk_telemetry_enabled.setChecked(bool(_settings.get("telemetry_enabled", True)))
    win.chk_telemetry_enabled.toggled.connect(win._on_telemetry_toggled)
    pr_lay.addWidget(win.chk_telemetry_enabled)
    pr_note = QLabel(
        "Never collects video files, titles, transcripts, channel names, file paths, or personal data. "
        "Uses a random local UUIDv4 install ID."
    )
    pr_note.setObjectName("statusLabel")
    pr_note.setWordWrap(True)
    pr_lay.addWidget(pr_note)
    adv_lay.addWidget(privacy_box)

    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices
    from ui.help_guide import (
        GITHUB_ISSUES_URL,
        GITHUB_LICENSE_URL,
        GITHUB_REPO_URL,
        show_third_party_notices_dialog,
    )

    opensource_box = QGroupBox("Open Source && About TubeDesk")
    os_lay = QVBoxLayout(opensource_box)
    win.lbl_open_source_title = QLabel(f"TubeDesk v{APP_VERSION} — Open-Source Software (MIT License)")
    win.lbl_open_source_title.setStyleSheet("font-weight: 600;")
    os_lay.addWidget(win.lbl_open_source_title)
    os_note = QLabel(
        "Inspect the source code, verify releases, report issues, or contribute on GitHub."
    )
    os_note.setObjectName("statusLabel")
    os_note.setWordWrap(True)
    os_lay.addWidget(os_note)

    os_btn_row = QHBoxLayout()
    win.btn_os_github = QPushButton("View Source on GitHub")
    win.btn_os_github.setObjectName("actionBtn")
    win.btn_os_github.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPO_URL)))
    win.btn_os_license = QPushButton("MIT License")
    win.btn_os_license.setObjectName("ghostBtn")
    win.btn_os_license.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_LICENSE_URL)))
    win.btn_os_contribute = QPushButton("Contribute / Issues")
    win.btn_os_contribute.setObjectName("ghostBtn")
    win.btn_os_contribute.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_ISSUES_URL)))
    win.btn_os_notices = QPushButton("Third-Party Notices")
    win.btn_os_notices.setObjectName("ghostBtn")
    win.btn_os_notices.clicked.connect(lambda: show_third_party_notices_dialog(win))
    for btn in (win.btn_os_github, win.btn_os_license, win.btn_os_contribute, win.btn_os_notices):
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        os_btn_row.addWidget(btn)
    os_btn_row.addStretch(1)
    os_lay.addLayout(os_btn_row)
    adv_lay.addWidget(opensource_box)

    adv_lay.addStretch(1)
    tab_adv_scroll.setWidget(tab_adv_inner)
    win.settings_tabs.addTab(tab_adv_scroll, "Advanced")

    outer.addWidget(win.settings_tabs, 1)

    win._reload_intro_from_workspace()
    win._update_character_ui()
    win._update_groq_hint()
    win._on_execution_mode_changed()
    return page
