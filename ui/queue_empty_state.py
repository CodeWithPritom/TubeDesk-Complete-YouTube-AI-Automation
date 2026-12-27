"""
Creator-first Queue empty-state canvas & collapsible Activity Log drawer.
"""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.icons import svg_icon, svg_pixmap, theme_palette
from ui.theme import Tokens


class QueueEmptyStateWidget(QFrame):
    """Welcoming centered drag-and-drop card + live 3-step checklist."""

    def __init__(
        self,
        *,
        on_add_video: Callable[[], None],
        on_add_folder: Callable[[], None],
        on_step_channel: Callable[[], None],
        on_step_ai: Callable[[], None],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("workspaceChrome")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)

        drop_card = QFrame()
        drop_card.setObjectName("dropZoneCard")
        drop_card.setMinimumWidth(520)
        drop_card.setMaximumWidth(680)
        drop_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        dlay = QVBoxLayout(drop_card)
        dlay.setContentsMargins(40, 36, 40, 34)
        dlay.setSpacing(14)

        self._icon_label = QLabel()
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_label.setFixedHeight(44)
        self._icon_label.setPixmap(svg_pixmap("upload_video", Tokens.accent, 38))
        dlay.addWidget(self._icon_label)

        title = QLabel("Drop your video here to create SEO, Captions & Shorts")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        title.setMinimumHeight(54)
        title.setStyleSheet("font-size: 18px; font-weight: 700; line-height: 1.35; padding: 2px 4px;")
        dlay.addWidget(title)

        sub = QLabel(
            "Supports MP4, MKV, MOV, AVI & WebM. Captions (.srt / .vtt) and 9:16 Shorts work free locally."
        )
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        sub.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        sub.setMinimumHeight(34)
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

        outer.addWidget(drop_card, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addSpacing(18)

        checklist = QFrame()
        checklist.setObjectName("checklistCard")
        checklist.setMinimumWidth(520)
        checklist.setMaximumWidth(680)
        clay = QHBoxLayout(checklist)
        clay.setContentsMargins(16, 12, 16, 12)
        clay.setSpacing(10)

        self.btn_step_channel = QPushButton("1. Personalize Channel")
        self.btn_step_channel.setObjectName("ghostBtn")
        self.btn_step_channel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_step_channel.clicked.connect(on_step_channel)
        clay.addWidget(self.btn_step_channel)

        self._arrow_1 = QLabel()
        self._arrow_1.setPixmap(svg_pixmap("arrow_right", theme_palette("dark")["text_muted"], 14))
        clay.addWidget(self._arrow_1)

        self.btn_step_ai = QPushButton("2. Connect AI Key (Optional)")
        self.btn_step_ai.setObjectName("ghostBtn")
        self.btn_step_ai.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_step_ai.clicked.connect(on_step_ai)
        clay.addWidget(self.btn_step_ai)

        self._arrow_2 = QLabel()
        self._arrow_2.setPixmap(svg_pixmap("arrow_right", theme_palette("dark")["text_muted"], 14))
        clay.addWidget(self._arrow_2)

        self.lbl_step_drop = QLabel("3. Drop Video")
        self.lbl_step_drop.setObjectName("statusLabel")
        clay.addWidget(self.lbl_step_drop)

        outer.addWidget(checklist, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(2)

    def apply_theme(self, theme_name: str) -> None:
        pal = theme_palette(theme_name)
        self._icon_label.setPixmap(svg_pixmap("upload_video", Tokens.accent, 38))
        self.btn_add_video.setIcon(svg_icon("upload_video", "#ffffff", 16))
        self.btn_add_folder.setIcon(svg_icon("folder", pal["text_secondary"], 16))
        self._arrow_1.setPixmap(svg_pixmap("arrow_right", pal["text_muted"], 14))
        self._arrow_2.setPixmap(svg_pixmap("arrow_right", pal["text_muted"], 14))

    def refresh_checklist(self, *, channel_ready: bool, ai_ready: bool, has_videos: bool) -> None:
        self.btn_step_channel.setText(
            "✓ 1. Channel Personalized" if channel_ready else "1. Personalize Channel"
        )
        self.btn_step_channel.setStyleSheet("color: #2d9d78;" if channel_ready else "")
        self.btn_step_ai.setText(
            "✓ 2. AI Key Connected" if ai_ready else "2. Connect AI Key (Optional)"
        )
        self.btn_step_ai.setStyleSheet("color: #2d9d78;" if ai_ready else "")
        self.lbl_step_drop.setText("✓ 3. Video Ready" if has_videos else "3. Drop Video")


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
