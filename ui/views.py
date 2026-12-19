"""
Workspace view builders for TubeDesk. Attach widgets onto the main window instance.
"""

from __future__ import annotations

import os
from typing import Any

from PyQt6.QtCore import Qt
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
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QProgressBar,
)

from config import (
    DEFAULT_WHISPER_MODEL,
    DEFAULT_WHISPER_DEVICE,
    DEFAULT_WHISPER_COMPUTE_TYPE,
    AVAILABLE_WHISPER_MODELS,
    AVAILABLE_COMPUTE_TYPES,
    DEFAULT_GROQ_MODEL,
    PRIMARY_GROQ_KEY,
    FALLBACK_GROQ_KEY,
    DEFAULT_AUTO_ATTACH_INTRO,
    EXECUTION_MODE_LOCAL,
    EXECUTION_MODE_CLOUD,
    TUBEDESK_TRIAL_URL,
)


def _toolbar_strip() -> QFrame:
    frame = QFrame()
    frame.setObjectName("toolbarStrip")
    return frame


def build_queue_workspace(win: Any) -> QWidget:
    page = QWidget()
    page.setObjectName("workspaceChrome")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.setSpacing(8)

    toolbar = _toolbar_strip()
    toolbar_layout = QHBoxLayout(toolbar)
    toolbar_layout.setContentsMargins(8, 6, 8, 6)
    toolbar_layout.setSpacing(6)

    btn_add_files = QPushButton("Add files")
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
    win.txt_filter_queue.setFixedWidth(160)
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

    toolbar_layout.addStretch()
    win.lbl_queue_count = QLabel("Queue: 0")
    toolbar_layout.addWidget(win.lbl_queue_count)
    layout.addWidget(toolbar)

    queue_splitter = QSplitter(Qt.Orientation.Vertical)
    queue_splitter.setChildrenCollapsible(False)

    table_container = QWidget()
    table_layout = QVBoxLayout(table_container)
    table_layout.setContentsMargins(0, 0, 0, 0)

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
    table_layout.addWidget(win.table)
    queue_splitter.addWidget(table_container)

    log_box = QGroupBox("Console")
    log_box_layout = QVBoxLayout(log_box)
    log_toolbar = QHBoxLayout()
    btn_clear_log = QPushButton("Clear log")
    btn_clear_log.setObjectName("copyBtn")
    btn_clear_log.clicked.connect(lambda: win.console_log.clear())
    log_toolbar.addStretch()
    log_toolbar.addWidget(btn_clear_log)
    log_box_layout.addLayout(log_toolbar)
    win.console_log = QTextEdit()
    win.console_log.setObjectName("consoleLog")
    win.console_log.setReadOnly(True)
    win.console_log.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
    log_box_layout.addWidget(win.console_log)
    queue_splitter.addWidget(log_box)
    queue_splitter.setSizes([360, 180])
    layout.addWidget(queue_splitter, 1)

    win.lbl_queue_cost_estimate = QLabel("0 TubeDesk credits (Local BYOK)")
    win.lbl_queue_cost_estimate.setObjectName("statusLabel")
    win.lbl_queue_cost_estimate.setWordWrap(True)
    layout.addWidget(win.lbl_queue_cost_estimate)

    action_layout = QHBoxLayout()
    win.btn_start = QPushButton("Start processing")
    win.btn_start.setObjectName("primaryBtn")
    win.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_start.setFixedHeight(40)
    win.btn_start.clicked.connect(win._start_processing)
    action_layout.addWidget(win.btn_start, 3)
    win.btn_stop = QPushButton("Cancel")
    win.btn_stop.setObjectName("dangerBtn")
    win.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_stop.setEnabled(False)
    win.btn_stop.setFixedHeight(40)
    win.btn_stop.clicked.connect(win._cancel_processing)
    action_layout.addWidget(win.btn_stop, 1)
    layout.addLayout(action_layout)

    win.progress_bar = QProgressBar()
    win.progress_bar.setValue(0)
    layout.addWidget(win.progress_bar)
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
    win.combo_inspect_video.setMinimumWidth(240)
    win.combo_inspect_video.currentIndexChanged.connect(win._on_inspect_combo_changed)
    inspect_header_layout.addWidget(win.combo_inspect_video)

    win.btn_open_folder = QPushButton("Open folder")
    win.btn_open_folder.setObjectName("actionBtn")
    win.btn_open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_open_folder.clicked.connect(win._open_current_video_folder)
    inspect_header_layout.addWidget(win.btn_open_folder)

    win.btn_save_edits = QPushButton("Save edits")
    win.btn_save_edits.setObjectName("actionBtn")
    win.btn_save_edits.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_save_edits.clicked.connect(win._save_inspector_edits)
    inspect_header_layout.addWidget(win.btn_save_edits)

    win.btn_send_to_uploader = QPushButton("Send to Publish")
    win.btn_send_to_uploader.setObjectName("primaryBtn")
    win.btn_send_to_uploader.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_send_to_uploader.clicked.connect(win._send_current_to_uploader)
    inspect_header_layout.addWidget(win.btn_send_to_uploader)

    win.btn_ctr_preview = QPushButton("CTR Preview")
    win.btn_ctr_preview.setObjectName("actionBtn")
    win.btn_ctr_preview.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_ctr_preview.setToolTip("Preview this title and thumbnail in a local YouTube feed mock")
    win.btn_ctr_preview.clicked.connect(win._open_ctr_preview)
    inspect_header_layout.addWidget(win.btn_ctr_preview)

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
    btn_copy_trans = QPushButton("Copy transcript")
    btn_copy_trans.setObjectName("copyBtn")
    btn_copy_trans.clicked.connect(
        lambda: win._copy_to_clipboard(win.insp_transcript.toPlainText(), "Transcript")
    )
    trans_row.addWidget(btn_copy_trans)
    insp_right_layout.addLayout(trans_row)
    win.insp_transcript = QTextEdit()
    win.insp_transcript.setReadOnly(True)
    insp_right_layout.addWidget(win.insp_transcript)
    inspector_splitter.addWidget(insp_right)
    inspector_splitter.setSizes([560, 440])
    layout.addWidget(inspector_splitter, 1)

    from ui.cloud_skills_widget import CloudSkillsPanel

    win.cloud_skills_panel = CloudSkillsPanel(win)
    layout.addWidget(win.cloud_skills_panel)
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
    win.lbl_channel_name = QLabel("Checking YouTube connection…")
    win.lbl_channel_name.setWordWrap(True)
    yt_auth_layout.addWidget(win.lbl_channel_name, 1)
    win.btn_auth_yt = QPushButton("Connect YouTube")
    win.btn_auth_yt.setObjectName("actionBtn")
    win.btn_auth_yt.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_auth_yt.clicked.connect(win._authenticate_youtube)
    yt_auth_layout.addWidget(win.btn_auth_yt)
    win.btn_select_secrets = QPushButton("client_secrets.json")
    win.btn_select_secrets.setCursor(Qt.CursorShape.PointingHandCursor)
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

    win.chk_auto_captions = QCheckBox("YouTube Auto-Upload Captions (400 quota / force-ssl)")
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
    win.txt_filter_yt.setFixedWidth(160)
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
    win.btn_start_upload = QPushButton("Upload & schedule")
    win.btn_start_upload.setObjectName("primaryBtn")
    win.btn_start_upload.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_start_upload.setFixedHeight(40)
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
    title = QLabel("Channel Insights")
    title.setStyleSheet("font-size: 18px; font-weight: 700;")
    header_row.addWidget(title)
    header_row.addStretch(1)
    win.btn_refresh_memory = QPushButton("Refresh channel memory")
    win.btn_refresh_memory.setObjectName("primaryBtn")
    win.btn_refresh_memory.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_refresh_memory.setToolTip(
        "Scan your connected channel videos, topics, tags, and rebuild AI agent memory"
    )
    win.btn_refresh_memory.clicked.connect(win._refresh_channel_memory)
    header_row.addWidget(win.btn_refresh_memory)
    win.btn_open_portal = QPushButton("Open Insights Portal")
    win.btn_open_portal.setObjectName("actionBtn")
    win.btn_open_portal.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_open_portal.clicked.connect(win._open_ai_portal)
    header_row.addWidget(win.btn_open_portal)
    layout.addLayout(header_row)

    blurb = QLabel(
        "Personalized intelligence for your connected channel. Refresh memory so SEO and AI agents "
        "understand entity, flavour, topics, tags, and indexing — not generic defaults."
    )
    blurb.setWordWrap(True)
    layout.addWidget(blurb)

    win.lbl_memory_status = QLabel("Memory: not built yet")
    win.lbl_memory_status.setWordWrap(True)
    layout.addWidget(win.lbl_memory_status)

    cols = QHBoxLayout()
    cols.setSpacing(12)

    left = QVBoxLayout()
    entity_box = QGroupBox("Channel entity")
    entity_layout = QVBoxLayout(entity_box)
    win.lbl_insight_brand = QLabel("Brand: —")
    win.lbl_insight_brand.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_brand)
    win.lbl_insight_persona = QLabel("Persona: —")
    win.lbl_insight_persona.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_persona)
    win.lbl_insight_audience = QLabel("Audience: —")
    win.lbl_insight_audience.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_audience)
    win.lbl_insight_language = QLabel("Language: —")
    entity_layout.addWidget(win.lbl_insight_language)
    win.lbl_insight_tone = QLabel("Flavour / tone: —")
    win.lbl_insight_tone.setWordWrap(True)
    entity_layout.addWidget(win.lbl_insight_tone)
    left.addWidget(entity_box)

    pillars_box = QGroupBox("Content pillars & topics")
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
    tags_box = QGroupBox("Tags & indexing")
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

    brief_box = QGroupBox("AI agent memory brief")
    brief_layout = QVBoxLayout(brief_box)
    win.txt_agent_brief = QTextEdit()
    win.txt_agent_brief.setReadOnly(True)
    win.txt_agent_brief.setMinimumHeight(220)
    win.txt_agent_brief.setPlaceholderText(
        "After you refresh channel memory, the living agent brief appears here and "
        "is injected into SEO + Insights AI automatically."
    )
    brief_layout.addWidget(win.txt_agent_brief)
    right.addWidget(brief_box)
    right.addStretch(1)

    cols.addLayout(left, 1)
    cols.addLayout(right, 1)
    layout.addLayout(cols)

    tip = QLabel(
        "Tip: Connect YouTube first, then Refresh. Memory is stored in the active channel workspace "
        "and reused across Queue SEO and the Insights Portal."
    )
    tip.setWordWrap(True)
    tip.setStyleSheet("color: #8e8e8e; font-size: 11px;")
    layout.addWidget(tip)

    scroll.setWidget(container)
    outer.addWidget(scroll)
    return page


def build_settings_workspace(win: Any) -> QWidget:
    """Full Settings workspace — all app engine / API / automation controls."""
    page = QWidget()
    page.setObjectName("workspaceChrome")
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)

    container = QWidget()
    container.setObjectName("propertiesInner")
    layout = QVBoxLayout(container)
    layout.setContentsMargins(20, 16, 20, 24)
    layout.setSpacing(14)

    header = QLabel("Settings")
    header.setObjectName("workspaceTitle")
    header.setStyleSheet("font-size: 18px; font-weight: 700;")
    layout.addWidget(header)

    sub = QLabel("Full control of workflow, APIs, Whisper, automation, intro merger, and thumbnails.")
    sub.setWordWrap(True)
    layout.addWidget(sub)

    win.lbl_engine_billing_banner = QLabel(
        "Active: Local / BYOK — Uses your PC + your own Groq key (0 TubeDesk Cloud credits)"
    )
    win.lbl_engine_billing_banner.setObjectName("engineBillingBanner")
    win.lbl_engine_billing_banner.setWordWrap(True)
    win.lbl_engine_billing_banner.setStyleSheet(
        "padding: 8px 10px; border: 1px solid #3e3e3e; border-radius: 4px; font-weight: 600;"
    )
    layout.addWidget(win.lbl_engine_billing_banner)

    columns = QHBoxLayout()
    columns.setSpacing(14)

    left = QVBoxLayout()
    left.setSpacing(12)
    right = QVBoxLayout()
    right.setSpacing(12)

    # --- Execution engine (Local BYOK vs TubeDesk Cloud) ---
    from core.user_settings import load_user_settings, mask_api_key

    _settings = load_user_settings()
    engine_box = QGroupBox("Execution Engine Mode")
    engine_layout = QVBoxLayout(engine_box)
    win.execution_mode_combo = QComboBox()
    win.execution_mode_combo.addItem(
        "Local / BYOK (Free Open-Source)", EXECUTION_MODE_LOCAL
    )
    win.execution_mode_combo.addItem(
        "TubeDesk Cloud API (Recommended for Low-Spec PCs / Zero Setup)",
        EXECUTION_MODE_CLOUD,
    )
    idx = win.execution_mode_combo.findData(_settings.get("execution_mode") or EXECUTION_MODE_LOCAL)
    win.execution_mode_combo.setCurrentIndex(max(0, idx))
    engine_layout.addWidget(win.execution_mode_combo)

    win.cloud_engine_panel = QFrame()
    win.cloud_engine_panel.setObjectName("panelCard")
    cloud_layout = QVBoxLayout(win.cloud_engine_panel)
    cloud_layout.setContentsMargins(8, 8, 8, 8)
    cloud_layout.setSpacing(6)
    cloud_layout.addWidget(QLabel("TubeDesk API Key (td_live_…)"))
    key_row = QHBoxLayout()
    win.vidstudio_key_input = QLineEdit()
    win.vidstudio_key_input.setEchoMode(QLineEdit.EchoMode.Password)
    win.vidstudio_key_input.setPlaceholderText("td_live_…")
    win.vidstudio_key_input.setText(_settings.get("tubedesk_api_key") or "")
    key_row.addWidget(win.vidstudio_key_input, 1)
    win.btn_toggle_vidstudio_key = QPushButton("Show")
    win.btn_toggle_vidstudio_key.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_toggle_vidstudio_key.clicked.connect(win._toggle_vidstudio_key_visibility)
    key_row.addWidget(win.btn_toggle_vidstudio_key)
    cloud_layout.addLayout(key_row)
    win.lbl_vidstudio_key_masked = QLabel()
    win.lbl_vidstudio_key_masked.setText(
        f"Saved: {mask_api_key(_settings.get('tubedesk_api_key') or '')}"
        if _settings.get("tubedesk_api_key")
        else "No key saved yet."
    )
    cloud_layout.addWidget(win.lbl_vidstudio_key_masked)
    btn_row = QHBoxLayout()
    win.btn_verify_vidstudio_key = QPushButton("Verify Key")
    win.btn_verify_vidstudio_key.setObjectName("primaryButton")
    win.btn_verify_vidstudio_key.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_verify_vidstudio_key.clicked.connect(win._verify_vidstudio_key)
    btn_row.addWidget(win.btn_verify_vidstudio_key)
    win.btn_view_cloud_usage = QPushButton("View Usage & Cost Breakdown")
    win.btn_view_cloud_usage.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_view_cloud_usage.clicked.connect(win._open_cloud_usage_dialog)
    btn_row.addWidget(win.btn_view_cloud_usage)
    win.btn_vidstudio_trial = QPushButton("Start 3-Day Free Trial / Get Key")
    win.btn_vidstudio_trial.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_vidstudio_trial.clicked.connect(win._open_vidstudio_trial)
    btn_row.addWidget(win.btn_vidstudio_trial)
    cloud_layout.addLayout(btn_row)
    win.lbl_cloud_pricing = QLabel("Credit pricing: Transcribe: 1 cr/min · SEO: 2 cr · Thumbnail: 5 cr")
    win.lbl_cloud_pricing.setWordWrap(True)
    cloud_layout.addWidget(win.lbl_cloud_pricing)
    win.lbl_vidstudio_status = QLabel("Cloud status: not verified")
    win.lbl_vidstudio_status.setWordWrap(True)
    cloud_layout.addWidget(win.lbl_vidstudio_status)
    engine_layout.addWidget(win.cloud_engine_panel)
    win.execution_mode_combo.currentIndexChanged.connect(win._on_execution_mode_changed)
    left.addWidget(engine_box)

    # --- Workflow ---
    mode_box = QGroupBox("Workflow")
    mode_layout = QVBoxLayout(mode_box)
    win.mode_combo = QComboBox()
    win.mode_combo.addItems([
        "Mode 1: Generate deliverables only (review first)",
        "Mode 2: Full Auto-Pilot (generate + upload private)",
    ])
    mode_layout.addWidget(win.mode_combo)
    left.addWidget(mode_box)

    # --- Groq (Local / BYOK) ---
    groq_box = QGroupBox("Groq API (Local / BYOK)")
    groq_layout = QVBoxLayout(groq_box)
    win.lbl_groq_hint = QLabel()
    win.lbl_groq_hint.setWordWrap(True)
    groq_layout.addWidget(win.lbl_groq_hint)
    groq_layout.addWidget(QLabel("Primary key"))
    win.key_input = QLineEdit()
    win.key_input.setEchoMode(QLineEdit.EchoMode.Password)
    win.key_input.setPlaceholderText("Required for Local / BYOK SEO")
    win.key_input.setText(os.getenv("GROQ_API_KEY", PRIMARY_GROQ_KEY or ""))
    win.key_input.textChanged.connect(win._update_groq_hint)
    groq_layout.addWidget(win.key_input)
    groq_layout.addWidget(QLabel("Fallback key"))
    win.fallback_key_input = QLineEdit()
    win.fallback_key_input.setEchoMode(QLineEdit.EchoMode.Password)
    win.fallback_key_input.setText(os.getenv("GROQ_FALLBACK_KEY", FALLBACK_GROQ_KEY or ""))
    groq_layout.addWidget(win.fallback_key_input)
    groq_layout.addWidget(QLabel("Model"))
    win.groq_model_combo = QComboBox()
    win.groq_model_combo.addItems([DEFAULT_GROQ_MODEL or "openai/gpt-oss-20b", "openai/gpt-oss-20b"])
    seen = set()
    for i in range(win.groq_model_combo.count() - 1, -1, -1):
        t = win.groq_model_combo.itemText(i)
        if t in seen:
            win.groq_model_combo.removeItem(i)
        else:
            seen.add(t)
    groq_layout.addWidget(win.groq_model_combo)
    win.local_byok_panel = groq_box
    left.addWidget(groq_box)

    # --- Whisper (Local / BYOK) ---
    whisper_box = QGroupBox("Whisper engine (Local / BYOK)")
    win.whisper_panel = whisper_box
    whisper_layout = QVBoxLayout(whisper_box)
    win.lbl_hw_chip = QLabel("Hardware recommendation loads in the background.")
    win.lbl_hw_chip.setWordWrap(True)
    whisper_layout.addWidget(win.lbl_hw_chip)
    whisper_layout.addWidget(QLabel("Device"))
    win.device_combo = QComboBox()
    win.device_combo.addItems(["cuda", "cpu"])
    win.device_combo.setCurrentText(_settings.get("whisper_device") or DEFAULT_WHISPER_DEVICE)
    whisper_layout.addWidget(win.device_combo)
    whisper_layout.addWidget(QLabel("Model"))
    win.model_combo = QComboBox()
    win.model_combo.addItems(AVAILABLE_WHISPER_MODELS)
    win.model_combo.setCurrentText(_settings.get("whisper_model") or DEFAULT_WHISPER_MODEL)
    whisper_layout.addWidget(win.model_combo)
    whisper_layout.addWidget(QLabel("Compute"))
    win.compute_combo = QComboBox()
    win.compute_combo.addItems(AVAILABLE_COMPUTE_TYPES)
    win.compute_combo.setCurrentText(_settings.get("whisper_compute_type") or DEFAULT_WHISPER_COMPUTE_TYPE)
    whisper_layout.addWidget(win.compute_combo)
    whisper_layout.addWidget(QLabel("Language"))
    win.lang_combo = QComboBox()
    win.lang_combo.addItems([
        "Auto-Detect",
        "Bangla + English (Banglish)",
        "Bangla (bn)",
        "English (en)",
    ])
    saved_lang = _settings.get("whisper_language") or "Auto-Detect"
    if win.lang_combo.findText(saved_lang) >= 0:
        win.lang_combo.setCurrentText(saved_lang)
    whisper_layout.addWidget(win.lang_combo)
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
    left.addWidget(whisper_box)

    from ui.model_manager_widget import build_model_manager_group
    left.addWidget(build_model_manager_group(win))

    # --- Automation toggles ---
    auto_box = QGroupBox("Automation")
    auto_layout = QVBoxLayout(auto_box)
    win.chk_auto_bundle = QCheckBox("Organize each video into a folder")
    win.chk_auto_bundle.setChecked(True)
    auto_layout.addWidget(win.chk_auto_bundle)
    win.chk_auto_rename = QCheckBox("Auto-rename video files")
    win.chk_auto_rename.setChecked(True)
    auto_layout.addWidget(win.chk_auto_rename)
    win.chk_auto_export = QCheckBox("Export .txt & .json metadata")
    win.chk_auto_export.setChecked(True)
    auto_layout.addWidget(win.chk_auto_export)
    win.chk_auto_thumbnail = QCheckBox("Generate AI thumbnail")
    win.chk_auto_thumbnail.setChecked(True)
    win.chk_auto_thumbnail.toggled.connect(lambda *_: getattr(win, "_refresh_queue_cost_estimate", lambda: None)())
    auto_layout.addWidget(win.chk_auto_thumbnail)
    win.chk_auto_intro = QCheckBox("Auto-attach intro (NVENC)")
    win.chk_auto_intro.setChecked(DEFAULT_AUTO_ATTACH_INTRO)
    win.chk_auto_intro.toggled.connect(win._toggle_intro_options)
    auto_layout.addWidget(win.chk_auto_intro)
    auto_layout.addWidget(QLabel("Custom SEO directives"))
    win.txt_custom_instructions = QLineEdit()
    win.txt_custom_instructions.setPlaceholderText("e.g. Target beginner developers")
    auto_layout.addWidget(win.txt_custom_instructions)
    left.addWidget(auto_box)
    left.addStretch(1)

    # --- Intro ---
    intro_box = QGroupBox("Intro merger")
    intro_layout = QVBoxLayout(intro_box)
    win.intro_card = QFrame()
    win.intro_card.setObjectName("panelCard")
    intro_card_layout = QVBoxLayout(win.intro_card)
    intro_card_layout.setContentsMargins(8, 8, 8, 8)
    intro_card_layout.setSpacing(6)
    intro_card_layout.addWidget(QLabel("Intro video (.mp4)"))
    win.lbl_intro_status = QLabel()
    win.lbl_intro_status.setWordWrap(True)
    intro_card_layout.addWidget(win.lbl_intro_status)
    intro_file_row = QHBoxLayout()
    win.txt_intro_path = QLineEdit()
    win.txt_intro_path.setPlaceholderText("Path to intro.mp4")
    win.txt_intro_path.setText(win.intro_video_path)
    win.txt_intro_path.textChanged.connect(win._on_intro_path_changed)
    intro_file_row.addWidget(win.txt_intro_path, 1)
    win.btn_browse_intro = QPushButton("Browse")
    win.btn_browse_intro.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_browse_intro.clicked.connect(win._browse_intro_dialog)
    intro_file_row.addWidget(win.btn_browse_intro)
    win.btn_reset_intro = QPushButton("Default")
    win.btn_reset_intro.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_reset_intro.clicked.connect(win._reset_intro_dialog)
    intro_file_row.addWidget(win.btn_reset_intro)
    intro_card_layout.addLayout(intro_file_row)
    intro_card_layout.addWidget(QLabel("Trigger phrases (Bangla / Banglish / English)"))
    win.lbl_triggers_info = QLabel(
        "Detects start phrases in the first 300s and merges the intro before that point."
    )
    win.lbl_triggers_info.setWordWrap(True)
    intro_card_layout.addWidget(win.lbl_triggers_info)
    win.txt_custom_triggers = QLineEdit()
    win.txt_custom_triggers.setPlaceholderText("Optional custom triggers, comma-separated")
    intro_card_layout.addWidget(win.txt_custom_triggers)
    intro_layout.addWidget(win.intro_card)
    right.addWidget(intro_box)

    # --- Thumbnails ---
    thumb_box = QGroupBox("Thumbnails")
    thumb_layout = QVBoxLayout(thumb_box)
    thumb_layout.addWidget(QLabel("Engine"))
    win.thumb_engine_combo = QComboBox()
    win.thumb_engine_combo.addItems([
        "ChatGPT browser (@createimage + character)",
        "Google Gemini browser (Imagen + character)",
        "Pollinations AI (no login)",
    ])
    thumb_layout.addWidget(win.thumb_engine_combo)

    char_card = QFrame()
    char_card.setObjectName("panelCard")
    char_card_layout = QVBoxLayout(char_card)
    char_card_layout.setContentsMargins(8, 8, 8, 8)
    char_card_layout.addWidget(QLabel("Character reference"))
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
    win.btn_select_character = QPushButton("Change")
    win.btn_select_character.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_select_character.clicked.connect(win._select_character_image_dialog)
    btn_char_row.addWidget(win.btn_select_character)
    win.btn_reset_character = QPushButton("Default")
    win.btn_reset_character.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_reset_character.clicked.connect(win._reset_character_image)
    btn_char_row.addWidget(win.btn_reset_character)
    char_card_layout.addLayout(btn_char_row)
    thumb_layout.addWidget(char_card)

    win.chk_show_browser = QCheckBox("Show browser (debug)")
    win.chk_show_browser.setChecked(False)
    thumb_layout.addWidget(win.chk_show_browser)

    win.btn_settings_ctr_preview = QPushButton("CTR Preview")
    win.btn_settings_ctr_preview.setCursor(Qt.CursorShape.PointingHandCursor)
    win.btn_settings_ctr_preview.setToolTip("Preview the current SEO title and thumbnail in a local feed mock")
    win.btn_settings_ctr_preview.clicked.connect(win._open_ctr_preview)
    thumb_layout.addWidget(win.btn_settings_ctr_preview)

    login_grid = QGridLayout()
    win.btn_login_chatgpt = QPushButton("Login ChatGPT")
    win.btn_login_chatgpt.setToolTip("Log into ChatGPT once; session is remembered.")
    win.btn_login_chatgpt.clicked.connect(win._launch_chatgpt_login)
    win.btn_login_gemini = QPushButton("Login Gemini")
    win.btn_login_gemini.setToolTip("Log into Gemini once; session is remembered.")
    win.btn_login_gemini.clicked.connect(win._launch_gemini_login)
    login_grid.addWidget(win.btn_login_chatgpt, 0, 0)
    login_grid.addWidget(win.btn_login_gemini, 0, 1)
    thumb_layout.addLayout(login_grid)
    right.addWidget(thumb_box)
    right.addStretch(1)

    columns.addLayout(left, 1)
    columns.addLayout(right, 1)
    layout.addLayout(columns)
    layout.addStretch(1)

    win._update_intro_ui()
    win._toggle_intro_options(win.chk_auto_intro.isChecked())
    win._update_character_ui()
    win._update_groq_hint()
    win._on_execution_mode_changed()

    scroll.setWidget(container)
    outer.addWidget(scroll)
    return page
