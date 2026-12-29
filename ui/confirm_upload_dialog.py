"""Mandatory pre-upload confirmation dialog for TubeDesk Publish tab.

Guarantees zero silent YouTube uploads by showing:
  - Target Channel (name / handle)
  - Video Title & Filename for every item in the batch
  - Visibility / Schedule status
  - Thumbnail attachment status

``Cancel`` is always the default focused button so accidental Enter presses cancel safely.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


def _format_visibility(item: Dict[str, Any]) -> str:
    priv = str(item.get("privacy") or "private").strip().lower()
    sched = str(item.get("publish_at_iso") or "").strip()
    if priv == "scheduled" and sched:
        return f"Scheduled ({sched})"
    if priv == "scheduled":
        return "Private (no schedule time set)"
    return priv.title()


def _format_thumbnail(item: Dict[str, Any]) -> str:
    tp = str(item.get("thumbnail_path") or "").strip()
    if tp and Path(tp).is_file():
        return f"Will upload custom thumbnail ({Path(tp).name})"
    return "No thumbnail attached"


class ConfirmUploadDialog(QDialog):
    """Explicit confirmation gate shown before ANY YouTube upload begins."""

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_titlebar(self, self._dialog_theme != "light")
        self.btn_cancel.setFocus(Qt.FocusReason.OtherFocusReason)

    def __init__(
        self,
        items: List[Dict[str, Any]],
        *,
        channel_display: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Confirm YouTube Upload")
        self.setMinimumWidth(520)
        self.setModal(True)

        from ui.theme import apply_windows_titlebar, style_dialog

        self._dialog_theme = style_dialog(self, parent)
        self._apply_titlebar = apply_windows_titlebar

        self.items = list(items or [])
        self.channel_display = (channel_display or "Connected YouTube Channel").strip()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        heading = QLabel(
            f"Upload {len(self.items)} video{'s' if len(self.items) != 1 else ''} to YouTube?"
        )
        heading.setStyleSheet("font-size: 15px; font-weight: 700;")
        root.addWidget(heading)

        ch_banner = QLabel(f"Target Channel:  {self.channel_display}")
        ch_banner.setObjectName("panelCard")
        ch_banner.setWordWrap(True)
        ch_banner.setStyleSheet("font-weight: 600; padding: 8px 10px;")
        root.addWidget(ch_banner)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        list_host = QWidget()
        list_lay = QVBoxLayout(list_host)
        list_lay.setContentsMargins(0, 0, 4, 0)
        list_lay.setSpacing(8)

        for idx, item in enumerate(self.items, start=1):
            card = QFrame()
            card.setObjectName("panelCard")
            clay = QVBoxLayout(card)
            clay.setContentsMargins(10, 8, 10, 8)
            clay.setSpacing(4)

            title_txt = str(item.get("title") or item.get("video_name") or "Untitled video")
            vfile = Path(str(item.get("video_path") or "")).name or "Unknown file"
            vis = _format_visibility(item)
            thumb = _format_thumbnail(item)

            lbl_title = QLabel(f"{idx}. {title_txt}")
            lbl_title.setWordWrap(True)
            lbl_title.setStyleSheet("font-weight: 700;")
            clay.addWidget(lbl_title)

            lbl_meta = QLabel(
                f"File: {vfile}\n"
                f"Visibility: {vis}\n"
                f"Thumbnail: {thumb}"
            )
            lbl_meta.setWordWrap(True)
            lbl_meta.setObjectName("statusLabel")
            clay.addWidget(lbl_meta)
            list_lay.addWidget(card)

        list_lay.addStretch(1)
        scroll.setWidget(list_host)
        scroll.setMaximumHeight(280)
        root.addWidget(scroll, 1)

        note = QLabel("Nothing is uploaded until you click Confirm Upload.")
        note.setObjectName("statusLabel")
        root.addWidget(note)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.setDefault(True)
        self.btn_cancel.setAutoDefault(True)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_confirm = QPushButton("Confirm Upload")
        self.btn_confirm.setObjectName("primaryBtn")
        self.btn_confirm.setMinimumHeight(34)
        self.btn_confirm.setDefault(False)
        self.btn_confirm.setAutoDefault(False)
        self.btn_confirm.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_confirm)

        root.addLayout(btn_row)
        self.btn_cancel.setFocus()
