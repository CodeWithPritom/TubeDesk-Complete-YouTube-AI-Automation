"""
Clean creator-first application chrome helpers for TubeDesk.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt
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
    ("queue", "Queue", "Drop videos to create SEO, captions & Shorts"),
    ("seo", "SEO", "Review titles, descriptions, tags & thumbnails"),
    ("publish", "Publish", "Upload and schedule to YouTube"),
    ("insights", "Insights", "Channel analytics and growth portal"),
    ("settings", "Settings", "Channel DNA, AI & Connections, and Advanced tools"),
]


def build_top_bar(
    *,
    on_theme: Callable[[], None],
    on_connect: Callable[[], None],
    on_portal: Callable[[], None],
    on_help: Optional[Callable[[], None]] = None,
    on_add_channel: Optional[Callable[[], None]] = None,
    on_ai_status: Optional[Callable[[], None]] = None,
    on_channel_menu: Optional[Callable[[], None]] = None,
) -> Tuple[QFrame, Dict[str, QWidget]]:
    """Minimal top bar: Brand · Workspace · AI Status Pill · Channel Switcher · ? · Theme."""
    bar = QFrame()
    bar.setObjectName("topBar")
    bar.setFixedHeight(48)

    layout = QHBoxLayout(bar)
    layout.setContentsMargins(14, 0, 14, 0)
    layout.setSpacing(10)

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
    divider.setFixedHeight(26)
    layout.addWidget(divider)

    workspace_title = QLabel("Queue")
    workspace_title.setObjectName("workspaceTitle")
    layout.addWidget(workspace_title)

    layout.addStretch(1)

    # Subtle AI status pill ("AI: Ready" green / "AI: Setup Needed" amber)
    btn_ai_status = QPushButton("AI: Setup Needed")
    btn_ai_status.setObjectName("aiStatusPill")
    btn_ai_status.setProperty("ready", "false")
    btn_ai_status.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_ai_status.setToolTip("Optional for Captions & Shorts. Click to connect AI in 30 seconds.")
    if on_ai_status:
        btn_ai_status.clicked.connect(on_ai_status)
    layout.addWidget(btn_ai_status)

    # Single sleek Channel Switcher Pill ("My Channel ▾")
    btn_channel_switcher = QPushButton("My Channel ▾")
    btn_channel_switcher.setObjectName("channelSwitcherBtn")
    btn_channel_switcher.setProperty("connected", "false")
    btn_channel_switcher.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_channel_switcher.setToolTip("Switch channel, edit Channel DNA, or connect YouTube")
    if on_channel_menu:
        btn_channel_switcher.clicked.connect(on_channel_menu)
    else:
        btn_channel_switcher.clicked.connect(on_connect)
    layout.addWidget(btn_channel_switcher)

    # Hidden compatibility frame/widgets so legacy references stay valid without clutter
    channel_chip = QFrame()
    channel_chip.setVisible(False)
    channel_chip.setProperty("connected", False)
    channel_label = QLabel("My Channel")
    channel_label.setVisible(False)
    btn_connect = QPushButton("Connect")
    btn_connect.setVisible(False)
    btn_connect.clicked.connect(on_connect)
    btn_add_channel = QPushButton("+ Add Channel")
    btn_add_channel.setVisible(False)
    btn_add_channel.clicked.connect(on_add_channel or on_connect)
    btn_portal = QPushButton("Insights Portal")
    btn_portal.setVisible(False)
    btn_portal.clicked.connect(on_portal)

    btn_help = QPushButton("?")
    btn_help.setObjectName("ghostBtn")
    btn_help.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_help.setFixedWidth(30)
    btn_help.setToolTip("Help & quick guide")
    if on_help:
        btn_help.clicked.connect(on_help)
    layout.addWidget(btn_help)

    btn_theme = QPushButton("Light")
    btn_theme.setObjectName("ghostBtn")
    btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_theme.setFixedWidth(56)
    btn_theme.clicked.connect(on_theme)
    layout.addWidget(btn_theme)

    refs = {
        "workspace_title": workspace_title,
        "btn_ai_status": btn_ai_status,
        "btn_channel_switcher": btn_channel_switcher,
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

    cloud = QPushButton("AI: Setup Needed")
    cloud.setObjectName("statusCloudPill")
    cloud.setFlat(True)
    cloud.setCursor(Qt.CursorShape.PointingHandCursor)
    cloud.setToolTip("Optional for Captions & Shorts. Click to connect AI in 30 seconds.")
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
    """Show clean AI readiness / Cloud credits badge in the status bar."""
    if not active:
        label.setVisible(False)
        if hasattr(label, "setText"):
            label.setText("")
        return
    label.setVisible(True)
    if hasattr(label, "setText"):
        label.setText(text or "AI: Setup Needed")
    label.setToolTip(tooltip or "")
    label.setCursor(Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor)


def update_ai_status_pill(
    pill: Optional[QPushButton],
    *,
    ready: bool,
    text: str,
    tooltip: str = "",
) -> None:
    if pill is None:
        return
    pill.setText(text)
    pill.setToolTip(tooltip)
    pill.setProperty("ready", "true" if ready else "false")
    pill.style().unpolish(pill)
    pill.style().polish(pill)


def update_channel_chip(
    chip: QFrame,
    label: QLabel,
    connect_btn: QPushButton,
    *,
    connected: bool,
    title: str = "",
    detail: str = "",
    switcher_btn: Optional[QPushButton] = None,
) -> None:
    chip.setProperty("connected", connected)
    chip.style().unpolish(chip)
    chip.style().polish(chip)

    clean_title = (title or "").strip()
    if clean_title in ("My Local Workspace (Offline)", "Local workspace", ""):
        clean_title = "My Channel"
    # Strip internal parenthetical tags for the sleek pill
    display_pill = clean_title.replace(" (Offline)", "").replace(" (YouTube)", "").strip() or "My Channel"

    if connected:
        text = clean_title
        if "(YouTube)" not in text:
            text = f"{text} (YouTube)"
        if detail:
            text = f"{text} · {detail}"
        label.setText(text)
        connect_btn.setText("Switch")
        if switcher_btn is not None:
            switcher_btn.setText(f"{display_pill} ▾")
            switcher_btn.setProperty("connected", "true")
            switcher_btn.style().unpolish(switcher_btn)
            switcher_btn.style().polish(switcher_btn)
    else:
        label.setText(clean_title)
        connect_btn.setText("Connect")
        if switcher_btn is not None:
            switcher_btn.setText(f"{display_pill} ▾")
            switcher_btn.setProperty("connected", "false")
            switcher_btn.style().unpolish(switcher_btn)
            switcher_btn.style().polish(switcher_btn)
