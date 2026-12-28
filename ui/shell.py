"""
Clean creator-first application chrome helpers for TubeDesk.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui.icons import nav_icon_pair, svg_icon, theme_palette
from ui.theme import APP_NAME, APP_SUBTITLE, Tokens


WORKSPACES: List[Tuple[str, str, str]] = [
    ("queue", "Queue", "Drop videos to create SEO, captions & Shorts"),
    ("seo", "SEO", "Review titles, descriptions, tags & thumbnails"),
    ("publish", "Publish", "Upload and schedule to YouTube"),
    ("models", "Models", "Local AI models (Ollama & Whisper), GPU VRAM & system check"),
    ("insights", "Growth", "Free VidIQ Alternative — Outliers, SEO Audit, Competitor Spy, Ideas & Scripts"),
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
    on_feedback: Optional[Callable[[], None]] = None,
) -> Tuple[QFrame, Dict[str, QWidget]]:
    """Minimal top bar: Brand · Workspace · AI Status Pill · Channel Switcher · ? · Theme."""
    bar = QFrame()
    bar.setObjectName("topBar")
    bar.setFixedHeight(48)

    layout = QHBoxLayout(bar)
    layout.setContentsMargins(14, 0, 14, 0)
    layout.setSpacing(10)

    brand_wrap = QWidget()
    brand_row = QHBoxLayout(brand_wrap)
    brand_row.setContentsMargins(0, 0, 0, 0)
    brand_row.setSpacing(8)
    try:
        from PyQt6.QtGui import QPixmap
        from core.app_paths import bundle_root

        logo_path = bundle_root() / "assets" / "tubedesk_icon.png"
        if logo_path.is_file():
            logo_lbl = QLabel()
            pm = QPixmap(str(logo_path))
            if not pm.isNull():
                logo_lbl.setPixmap(
                    pm.scaled(26, 26, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                brand_row.addWidget(logo_lbl)
    except Exception:
        pass
    brand_col = QVBoxLayout()
    brand_col.setContentsMargins(0, 6, 0, 6)
    brand_col.setSpacing(0)
    brand = QLabel(APP_NAME)
    brand.setObjectName("brandTitle")
    sub = QLabel(APP_SUBTITLE)
    sub.setObjectName("brandSub")
    brand_col.addWidget(brand)
    brand_col.addWidget(sub)
    brand_row.addLayout(brand_col)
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
    btn_ai_status.setIcon(svg_icon("sparkles", Tokens.warning, 14))
    btn_ai_status.setIconSize(QSize(14, 14))
    btn_ai_status.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_ai_status.setToolTip("Optional for Captions & Shorts. Click to connect AI in 30 seconds.")
    if on_ai_status:
        btn_ai_status.clicked.connect(on_ai_status)
    layout.addWidget(btn_ai_status)

    # Single sleek Channel Switcher Pill ("My Channel ▾")
    btn_channel_switcher = QPushButton("My Channel ▾")
    btn_channel_switcher.setObjectName("channelSwitcherBtn")
    btn_channel_switcher.setProperty("connected", "false")
    btn_channel_switcher.setIcon(svg_icon("channel", theme_palette("dark")["text_secondary"], 15))
    btn_channel_switcher.setIconSize(QSize(15, 15))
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

    btn_feedback = QPushButton("")
    btn_feedback.setObjectName("ghostBtn")
    btn_feedback.setIcon(svg_icon("feedback", theme_palette("dark")["text_secondary"], 16))
    btn_feedback.setIconSize(QSize(16, 16))
    btn_feedback.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_feedback.setFixedWidth(34)
    btn_feedback.setFixedHeight(30)
    btn_feedback.setToolTip("Report Bug / Request Feature")
    if on_feedback:
        btn_feedback.clicked.connect(on_feedback)
    layout.addWidget(btn_feedback)

    btn_help = QPushButton("")
    btn_help.setObjectName("ghostBtn")
    btn_help.setIcon(svg_icon("help", theme_palette("dark")["text_secondary"], 16))
    btn_help.setIconSize(QSize(16, 16))
    btn_help.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_help.setFixedWidth(34)
    btn_help.setFixedHeight(30)
    btn_help.setToolTip("Help & quick guide")
    if on_help:
        btn_help.clicked.connect(on_help)
    layout.addWidget(btn_help)

    btn_theme = QPushButton("Light")
    btn_theme.setObjectName("ghostBtn")
    btn_theme.setIcon(svg_icon("sun", theme_palette("dark")["text_secondary"], 15))
    btn_theme.setIconSize(QSize(15, 15))
    btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
    btn_theme.setMinimumWidth(72)
    btn_theme.setFixedHeight(30)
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
        "btn_feedback": btn_feedback,
        "btn_help": btn_help,
    }
    return bar, refs


def build_nav_rail(
    on_select: Callable[[str], None],
    *,
    theme_name: str = "dark",
) -> Tuple[QFrame, Dict[str, QAbstractButton]]:
    """Left crisp SVG icon + label rail for workspace switching."""
    rail = QFrame()
    rail.setObjectName("navRail")
    rail.setFixedWidth(84)

    layout = QVBoxLayout(rail)
    layout.setContentsMargins(6, 10, 6, 10)
    layout.setSpacing(6)

    buttons: Dict[str, QAbstractButton] = {}
    for ws_id, label, tip in WORKSPACES:
        btn = QToolButton()
        btn.setObjectName("navBtn")
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        btn.setText(label)
        inactive_icon, _active_icon = nav_icon_pair(ws_id, theme_name, size=20)
        btn.setIcon(inactive_icon)
        btn.setIconSize(QSize(20, 20))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tip)
        btn.setProperty("ws_id", ws_id)
        btn.setProperty("active", "false")
        if ws_id == "insights":
            btn.setProperty("featured", "true")
            badge = QLabel("FREE", btn)
            badge.setObjectName("navFreeBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            badge.setGeometry(40, 3, 31, 13)
            btn._free_badge = badge  # type: ignore[attr-defined]
        btn.setFixedHeight(60)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(lambda _=False, i=ws_id: on_select(i))
        layout.addWidget(btn)
        buttons[ws_id] = btn

    layout.addStretch(1)
    return rail, buttons


def set_nav_active(
    buttons: Dict[str, QAbstractButton],
    active_id: str,
    theme_name: str = "dark",
) -> None:
    for ws_id, btn in buttons.items():
        is_active = ws_id == active_id
        inactive_icon, active_icon = nav_icon_pair(ws_id, theme_name, size=20)
        btn.setIcon(active_icon if is_active else inactive_icon)
        btn.setProperty("active", "true" if is_active else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)


def refresh_shell_icons(
    nav_buttons: Dict[str, QAbstractButton],
    top_refs: Dict[str, QWidget],
    theme_name: str,
    active_id: str = "queue",
) -> None:
    """Re-tint all shell SVG icons when switching between Dark and Light modes."""
    pal = theme_palette(theme_name)
    set_nav_active(nav_buttons, active_id, theme_name=theme_name)

    btn_fb = top_refs.get("btn_feedback")
    if isinstance(btn_fb, QAbstractButton):
        btn_fb.setIcon(svg_icon("feedback", pal["text_secondary"], 16))
        btn_fb.setIconSize(QSize(16, 16))

    btn_help = top_refs.get("btn_help")
    if isinstance(btn_help, QAbstractButton):
        btn_help.setIcon(svg_icon("help", pal["text_secondary"], 16))
        btn_help.setIconSize(QSize(16, 16))

    btn_theme = top_refs.get("btn_theme")
    if isinstance(btn_theme, QAbstractButton):
        btn_theme.setIcon(svg_icon("sun" if theme_name != "light" else "moon", pal["text_secondary"], 15))
        btn_theme.setIconSize(QSize(15, 15))

    btn_ai = top_refs.get("btn_ai_status")
    if isinstance(btn_ai, QAbstractButton):
        is_ready = str(btn_ai.property("ready") or "false").lower() == "true"
        btn_ai.setIcon(svg_icon("sparkles", Tokens.success if is_ready else Tokens.warning, 14))
        btn_ai.setIconSize(QSize(14, 14))

    btn_ch = top_refs.get("btn_channel_switcher")
    if isinstance(btn_ch, QAbstractButton):
        is_conn = str(btn_ch.property("connected") or "false").lower() == "true"
        btn_ch.setIcon(svg_icon("youtube" if is_conn else "channel", Tokens.success if is_conn else pal["text_secondary"], 15))
        btn_ch.setIconSize(QSize(15, 15))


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
    pill.setIcon(svg_icon("sparkles", Tokens.success if ready else Tokens.warning, 14))
    pill.setIconSize(QSize(14, 14))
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
            switcher_btn.setIcon(svg_icon("youtube", Tokens.success, 15))
            switcher_btn.setIconSize(QSize(15, 15))
            switcher_btn.style().unpolish(switcher_btn)
            switcher_btn.style().polish(switcher_btn)
    else:
        label.setText(clean_title)
        connect_btn.setText("Connect")
        if switcher_btn is not None:
            switcher_btn.setText(f"{display_pill} ▾")
            switcher_btn.setProperty("connected", "false")
            switcher_btn.setIcon(svg_icon("channel", theme_palette("dark")["text_secondary"], 15))
            switcher_btn.setIconSize(QSize(15, 15))
            switcher_btn.style().unpolish(switcher_btn)
            switcher_btn.style().polish(switcher_btn)
