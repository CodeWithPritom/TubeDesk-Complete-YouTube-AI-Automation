"""Offline YouTube feed CTR preview — no network, no remote avatars."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

DESKTOP_TITLE_CUTOFF = 70
MOBILE_TITLE_CUTOFF = 40

REFERENCE_CARDS: List[Dict[str, str]] = [
    {"title": "How I ship a Python API in one afternoon", "channel": "North Studio", "views": "128K views", "age": "3 days ago", "duration": "12:04"},
    {"title": "React state without the confusion", "channel": "Code Kitchen", "views": "86K views", "age": "1 week ago", "duration": "18:22"},
    {"title": "The quiet habit that doubled my watch time", "channel": "Studio Notes", "views": "41K views", "age": "5 days ago", "duration": "9:41"},
]


def title_cutoff_limit(layout: str) -> int:
    return MOBILE_TITLE_CUTOFF if layout == "mobile" else DESKTOP_TITLE_CUTOFF


def title_is_cut_off(title: str, layout: str = "desktop") -> bool:
    return len((title or "").strip()) > title_cutoff_limit(layout)


def channel_initials(name: str) -> str:
    parts = [p for p in (name or "").replace("_", " ").split() if p]
    if not parts:
        return "TD"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


def local_channel_avatar_path() -> str:
    try:
        from core.channel_workspace import workspace_dir, read_active_channel_id

        folder = workspace_dir(read_active_channel_id())
        for name in ("avatar.png", "avatar.jpg", "channel_avatar.png"):
            path = folder / name
            if path.is_file():
                return str(path)
    except Exception:
        pass
    return ""


def _palette(theme: str) -> Dict[str, str]:
    if theme == "light":
        return {
            "bg": "#ffffff",
            "text": "#0f0f0f",
            "muted": "#606060",
            "card": "#f2f2f2",
            "accent": "#1473e6",
            "warn": "#c05600",
        }
    return {
        "bg": "#0f0f0f",
        "text": "#f1f1f1",
        "muted": "#aaaaaa",
        "card": "#272727",
        "accent": "#1473e6",
        "warn": "#f5a623",
    }


def _thumb_pixmap(path: str, width: int, height: int, fallback: str) -> QPixmap:
    pix = QPixmap(width, height)
    pix.fill(QColor("#1f1f1f"))
    if path and os.path.isfile(path):
        loaded = QPixmap(path)
        if not loaded.isNull():
            return loaded.scaled(
                width,
                height,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
    painter = QPainter(pix)
    painter.setPen(QColor("#d0d0d0"))
    painter.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, fallback)
    painter.end()
    return pix


class FeedCard(QWidget):
    def __init__(
        self,
        *,
        title: str,
        channel: str,
        views: str,
        age: str,
        duration: str,
        thumb_path: str = "",
        avatar_path: str = "",
        theme: str = "dark",
        compact: bool = False,
        highlight: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        colors = _palette(theme)
        self.setStyleSheet(
            f"background:{colors['bg']}; color:{colors['text']}; border-radius:8px;"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 8)
        layout.setSpacing(6)
        thumb_w, thumb_h = (316, 178) if compact else (280, 158)
        if compact:
            self.setFixedWidth(332)
        thumb = QLabel()
        thumb.setFixedSize(thumb_w, thumb_h)
        thumb.setPixmap(_thumb_pixmap(thumb_path, thumb_w, thumb_h, duration or "Preview"))
        thumb.setStyleSheet("border-radius: 8px;")
        layout.addWidget(thumb)

        row = QHBoxLayout()
        avatar = QLabel()
        avatar.setFixedSize(28, 28)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if avatar_path and os.path.isfile(avatar_path):
            avatar.setPixmap(
                QPixmap(avatar_path).scaled(
                    28, 28, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
                )
            )
        else:
            avatar.setText(channel_initials(channel))
            avatar.setStyleSheet(
                f"background:{colors['accent']}; color:#ffffff; border-radius:14px; font-weight:700;"
            )
        row.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)

        meta = QVBoxLayout()
        limit = MOBILE_TITLE_CUTOFF if compact else DESKTOP_TITLE_CUTOFF
        shown = title if len(title) <= limit else title[: max(0, limit - 1)].rstrip() + "…"
        title_lbl = QLabel(shown)
        title_lbl.setWordWrap(True)
        title_lbl.setStyleSheet(
            f"color:{colors['text']}; font-weight:600; font-size:{'12px' if compact else '13px'};"
        )
        if highlight:
            title_lbl.setStyleSheet(title_lbl.styleSheet() + f" border-left: 3px solid {colors['accent']}; padding-left: 6px;")
        meta.addWidget(title_lbl)
        sub = QLabel(f"{channel}\n{views} · {age}")
        sub.setStyleSheet(f"color:{colors['muted']}; font-size:11px;")
        meta.addWidget(sub)
        row.addLayout(meta, 1)
        layout.addLayout(row)


class CtrPreviewDialog(QDialog):
    title_applied = pyqtSignal(str)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_titlebar(self, self._dialog_theme != "light")

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        title: str = "",
        thumbnail_path: str = "",
        channel_name: str = "Your channel",
        theme: str = "dark",
    ):
        super().__init__(parent)
        self.setWindowTitle("CTR Preview")
        self.setMinimumSize(920, 620)
        self._thumbnail_path = thumbnail_path
        self._channel_name = channel_name or "Your channel"
        self._avatar_path = local_channel_avatar_path()
        self._theme = theme if theme in ("dark", "light") else "dark"
        from ui.theme import apply_windows_titlebar, style_dialog

        self._dialog_theme = style_dialog(self, parent, theme_name=getattr(parent, "current_theme", None) or self._theme)
        self._apply_titlebar = apply_windows_titlebar

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Title"))
        self.title_edit = QLineEdit(title)
        self.title_edit.setPlaceholderText("Video title")
        self.title_edit.textChanged.connect(self._rebuild_feed)
        controls.addWidget(self.title_edit, 1)

        self.combo_theme = QComboBox()
        self.combo_theme.addItem("Dark feed", "dark")
        self.combo_theme.addItem("Light feed", "light")
        self.combo_theme.setCurrentIndex(0 if self._theme == "dark" else 1)
        self.combo_theme.currentIndexChanged.connect(self._rebuild_feed)
        controls.addWidget(self.combo_theme)

        self.combo_layout = QComboBox()
        self.combo_layout.addItem("Desktop 3-column", "desktop")
        self.combo_layout.addItem("Mobile", "mobile")
        self.combo_layout.currentIndexChanged.connect(self._rebuild_feed)
        controls.addWidget(self.combo_layout)
        root.addLayout(controls)

        self.lbl_cutoff = QLabel()
        self.lbl_cutoff.setWordWrap(True)
        root.addWidget(self.lbl_cutoff)

        self.feed_host = QWidget()
        self.feed_layout = QGridLayout(self.feed_host)
        self.feed_layout.setContentsMargins(0, 0, 0, 0)
        self.feed_layout.setSpacing(12)
        root.addWidget(self.feed_host, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.btn_apply = QPushButton("Apply Title")
        self.btn_apply.setObjectName("primaryBtn")
        self.btn_apply.clicked.connect(self._apply)
        actions.addWidget(self.btn_apply)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        actions.addWidget(btn_close)
        root.addLayout(actions)
        self._rebuild_feed()

    def current_title(self) -> str:
        return self.title_edit.text().strip()

    def _apply(self) -> None:
        title = self.current_title()
        if title:
            self.title_applied.emit(title)
        self.accept()

    def _clear_feed(self) -> None:
        while self.feed_layout.count():
            item = self.feed_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _rebuild_feed(self) -> None:
        theme = str(self.combo_theme.currentData() or "dark")
        layout = str(self.combo_layout.currentData() or "desktop")
        colors = _palette(theme)
        self.setStyleSheet(f"QDialog {{ background: {colors['bg']}; color: {colors['text']}; }}")
        title = self.current_title() or "Untitled video"
        cut = title_is_cut_off(title, layout)
        limit = title_cutoff_limit(layout)
        if cut:
            self.lbl_cutoff.setText(
                f"Title may be truncated in the {layout} feed after ~{limit} characters "
                f"({len(title)} now)."
            )
            self.lbl_cutoff.setStyleSheet(f"color: {colors['warn']}; font-weight: 600;")
        else:
            self.lbl_cutoff.setText(
                f"Title fits the {layout} feed preview (limit ~{limit} characters)."
            )
            self.lbl_cutoff.setStyleSheet(f"color: {colors['muted']};")

        self._clear_feed()
        compact = layout == "mobile"
        cards = [
            {
                "title": title,
                "channel": self._channel_name,
                "views": "Your upload",
                "age": "Preview",
                "duration": "NEW",
                "thumb_path": self._thumbnail_path,
                "avatar_path": self._avatar_path,
                "highlight": True,
            }
        ]
        for ref in REFERENCE_CARDS:
            cards.append({**ref, "thumb_path": "", "avatar_path": "", "highlight": False})

        if compact:
            # Center the mobile feed column cleanly without an awkward blank right area.
            self.feed_layout.setColumnStretch(0, 1)
            self.feed_layout.setColumnStretch(1, 0)
            self.feed_layout.setColumnStretch(2, 1)
            for i in range(min(2, len(cards))):
                card = cards[i]
                widget = FeedCard(
                    title=card["title"],
                    channel=card["channel"],
                    views=card["views"],
                    age=card["age"],
                    duration=card["duration"],
                    thumb_path=card.get("thumb_path") or "",
                    avatar_path=card.get("avatar_path") or "",
                    theme=theme,
                    compact=True,
                    highlight=bool(card.get("highlight")),
                )
                self.feed_layout.addWidget(widget, i, 1, Qt.AlignmentFlag.AlignHCenter)
        else:
            self.feed_layout.setColumnStretch(0, 0)
            self.feed_layout.setColumnStretch(1, 0)
            self.feed_layout.setColumnStretch(2, 0)
            for i, card in enumerate(cards[:3]):
                widget = FeedCard(
                    title=card["title"],
                    channel=card["channel"],
                    views=card["views"],
                    age=card["age"],
                    duration=card["duration"],
                    thumb_path=card.get("thumb_path") or "",
                    avatar_path=card.get("avatar_path") or "",
                    theme=theme,
                    compact=False,
                    highlight=bool(card.get("highlight")),
                )
                self.feed_layout.addWidget(widget, 0, i)
            if len(cards) > 3:
                for i, card in enumerate(cards[3:], start=0):
                    widget = FeedCard(
                        title=card["title"],
                        channel=card["channel"],
                        views=card["views"],
                        age=card["age"],
                        duration=card["duration"],
                        theme=theme,
                        compact=False,
                    )
                    self.feed_layout.addWidget(widget, 1, i)
