"""
Adobe-inspired application chrome helpers for TubeDesk.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui.theme import APP_NAME, APP_SUBTITLE


WORKSPACES: List[Tuple[str, str, str]] = [
    ("queue", "Queue", "Batch process videos"),
    ("seo", "SEO", "Review titles, tags, thumbnails"),
    ("publish", "Publish", "Upload and schedule to YouTube"),
    ("insights", "Insights", "Channel analytics and AI strategy"),
    ("settings", "Settings", "Full app control — APIs, Whisper, automation, intro, thumbnails"),
]


def build_top_bar(
    *,
    on_theme: Callable[[], None],
    on_connect: Callable[[], None],
    on_portal: Callable[[], None],
    on_help: Optional[Callable[[], None]] = None,
    on_add_channel: Optional[Callable[[], None]] = None,
) -> Tuple[QFrame, Dict[str, QWidget]]:
    """Application top bar: brand, workspace title, channel chip, actions."""
    bar = QFrame()
    bar.setObjectName("topBar")
    bar.setFixedHeight(48)

    layout = QHBoxLayout(bar)
    layout.setContentsMargins(12, 0, 12, 0)
    layout.setSpacing(12)

    brand_wrap = QWidget()
    brand_col = QVBoxLayout(brand_wrap)
    brand_col.setContentsMargins(0, 6, 0, 6)
    brand_col.setSpacing(0)
    brand = QLabel(APP_NAME)
    brand.setObjectName("brandTitle")
    sub = QLabel(APP_SUBTITLE)
    sub.setObjectName("brandSub")
    brand_col.addWidget(brand)
    brand_col.addWidget(sub)
    layout.addWidget(brand_wrap)

    divider = QFrame()
    divider.setObjectName("topBarDivider")
    divider.setFixedWidth(1)
    divider.setFixedHeight(28)
    layout.addWidget(divider)

    workspace_title = QLabel("Queue")
    workspace_title.setObjectName("workspaceTitle")
    layout.addWidget(workspace_title)

    layout.addStretch(1)

    channel_chip = QFrame()
    channel_chip.setObjectName("channelChip")
    channel_chip.setProperty("connected", False)
    chip_layout = QHBoxLayout(channel_chip)
    chip_layout.setContentsMargins(10, 4, 8, 4)
    chip_layout.setSpacing(8)

    channel_label = QLabel("YouTube · Not connected")
    channel_label.setObjectName("statusLabel")
    chip_layout.addWidget(channel_label)

    btn_connect = QPushButton("Connect")
    btn_connect.setObjectName("actionBtn")
    btn_connect.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_connect.setFixedHeight(26)
    btn_connect.clicked.connect(on_connect)
    chip_layout.addWidget(btn_connect)
    btn_add_channel = QPushButton("+ Add Channel")
    btn_add_channel.setObjectName("ghostBtn")
    btn_add_channel.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_add_channel.setFixedHeight(26)
    if on_add_channel:
        btn_add_channel.clicked.connect(on_add_channel)
    else:
        btn_add_channel.clicked.connect(on_connect)
    chip_layout.addWidget(btn_add_channel)
    layout.addWidget(channel_chip)

    btn_help = QPushButton("Instructions")
    btn_help.setObjectName("ghostBtn")
    btn_help.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_help.setToolTip("Full software guidelines — how to use TubeDesk properly")
    if on_help:
        btn_help.clicked.connect(on_help)
    layout.addWidget(btn_help)

    btn_portal = QPushButton("Insights Portal")
    btn_portal.setObjectName("ghostBtn")
    btn_portal.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_portal.setToolTip("Open the local AI analytics portal")
    btn_portal.clicked.connect(on_portal)
    layout.addWidget(btn_portal)

    btn_theme = QPushButton("Light")
    btn_theme.setObjectName("ghostBtn")
    btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_theme.setFixedWidth(64)
    btn_theme.clicked.connect(on_theme)
    layout.addWidget(btn_theme)

    refs = {
        "workspace_title": workspace_title,
        "channel_chip": channel_chip,
        "channel_label": channel_label,
        "btn_connect": btn_connect,
        "btn_add_channel": btn_add_channel,
        "btn_theme": btn_theme,
        "btn_portal": btn_portal,
        "btn_help": btn_help,
    }
    return bar, refs


def build_nav_rail(
    on_select: Callable[[str], None],
) -> Tuple[QFrame, Dict[str, QPushButton]]:
    """Left icon/text rail for workspace switching."""
    rail = QFrame()
    rail.setObjectName("navRail")
    rail.setFixedWidth(72)

    layout = QVBoxLayout(rail)
    layout.setContentsMargins(6, 10, 6, 10)
    layout.setSpacing(4)

    buttons: Dict[str, QPushButton] = {}
    icons = {
        "queue": "▣",
        "seo": "≡",
        "publish": "⬆",
        "insights": "◈",
        "settings": "⚙",
    }

    for ws_id, label, tip in WORKSPACES:
        btn = QPushButton(f"{icons.get(ws_id, '·')}\n{label}")
        btn.setObjectName("navBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tip)
        btn.setProperty("active", "false")
        btn.setFixedHeight(56)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(lambda _=False, i=ws_id: on_select(i))
        layout.addWidget(btn)
        buttons[ws_id] = btn

    layout.addStretch(1)
    return rail, buttons


def set_nav_active(buttons: Dict[str, QPushButton], active_id: str) -> None:
    for ws_id, btn in buttons.items():
        is_active = ws_id == active_id
        btn.setProperty("active", "true" if is_active else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)


def build_status_bar() -> Tuple[QFrame, Dict[str, QWidget]]:
    bar = QFrame()
    bar.setObjectName("statusBarFrame")
    bar.setFixedHeight(26)

    layout = QHBoxLayout(bar)
    layout.setContentsMargins(12, 0, 12, 0)
    layout.setSpacing(16)

    job = QLabel("Ready")
    job.setObjectName("statusLabel")
    layout.addWidget(job)

    queue = QLabel("Queue: 0")
    queue.setObjectName("statusLabel")
    layout.addWidget(queue)

    cloud = QPushButton("Engine: Local BYOK")
    cloud.setObjectName("statusCloudPill")
    cloud.setFlat(True)
    cloud.setCursor(Qt.CursorShape.ArrowCursor)
    cloud.setToolTip("Local / BYOK — uses this PC and your Groq key (0 TubeDesk Cloud credits)")
    layout.addWidget(cloud)

    layout.addStretch(1)

    meter = QLabel("Hardware —")
    meter.setObjectName("sysMeter")
    layout.addWidget(meter)

    return bar, {"job": job, "queue": queue, "cloud": cloud, "meter": meter}


def update_cloud_status_label(
    label: QWidget,
    *,
    active: bool,
    text: str = "",
    tooltip: str = "",
    clickable: bool = False,
) -> None:
    """Show engine / cloud credits badge in the status bar."""
    if not active:
        label.setVisible(False)
        if hasattr(label, "setText"):
            label.setText("")
        return
    label.setVisible(True)
    if hasattr(label, "setText"):
        label.setText(text or "Engine: Local BYOK")
    label.setToolTip(tooltip or "")
    if clickable:
        label.setCursor(Qt.CursorShape.PointingHandCursor)
    else:
        label.setCursor(Qt.CursorShape.ArrowCursor)


def update_channel_chip(
    chip: QFrame,
    label: QLabel,
    connect_btn: QPushButton,
    *,
    connected: bool,
    title: str = "",
    detail: str = "",
) -> None:
    chip.setProperty("connected", connected)
    chip.style().unpolish(chip)
    chip.style().polish(chip)
    if connected:
        text = title or "YouTube channel"
        if "(YouTube)" not in text and "(Offline)" not in text:
            text = f"{text} (YouTube)"
        if detail:
            text = f"{text} · {detail}"
        label.setText(text)
        connect_btn.setText("Switch")
    else:
        label.setText(title or "My Local Workspace (Offline)")
        connect_btn.setText("Connect")
