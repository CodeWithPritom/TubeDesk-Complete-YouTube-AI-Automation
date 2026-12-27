"""Creator-first 3-Choice YouTube Connect Dialog with 5-Step 2026 Google Auth Platform Wizard.

Zero internal auth_mode enums appear in UI text.
"""

from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Any, Dict, Optional

from PyQt6.QtCore import QSize, QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from config import TUBEDESK_CLOUD_URL
from core.channel_workspace import (
    list_workspaces,
    load_meta,
    read_active_channel_id,
    remove_workspace,
    set_active_channel,
    workspace_display_name,
)
from core.user_settings import load_user_settings
from core.youtube_oauth import (
    CloudKeyMissing,
    CloudOAuthNotConfigured,
    cloud_key_configured,
    start_byo_oauth,
    start_cloud_oauth,
    validate_client_secrets,
)
from ui.icons import svg_icon, svg_pixmap, theme_palette
from ui.theme import Tokens, apply_windows_titlebar, style_dialog

GOOGLE_CONSOLE_PROJECT_URL = "https://console.cloud.google.com/projectcreate"
GOOGLE_YOUTUBE_API_URL = "https://console.cloud.google.com/apis/library/youtube.googleapis.com"
GOOGLE_AUTH_AUDIENCE_URL = "https://console.cloud.google.com/auth/audience"
GOOGLE_AUTH_CREATE_CLIENT_URL = "https://console.cloud.google.com/auth/clients/create"


def _web_help_guide_url() -> str:
    base = str(load_user_settings().get("tubedesk_cloud_url") or TUBEDESK_CLOUD_URL).strip().rstrip("/")
    if not base.startswith("https://") and not base.startswith("http://"):
        base = TUBEDESK_CLOUD_URL.rstrip("/")
    return f"{base}/help/youtube-setup"


class _ConnectWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, mode: str, secrets_path: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.mode = mode
        self.secrets_path = secrets_path

    def run(self) -> None:
        try:
            if self.mode == "cloud":
                result = start_cloud_oauth(open_browser=True)
            else:
                result = start_byo_oauth(self.secrets_path or None)
            self.finished_ok.emit(result)
        except (CloudKeyMissing, CloudOAuthNotConfigured) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))


class _JsonDropZone(QFrame):
    """Drag-and-drop zone accepting a Google OAuth Desktop JSON file."""

    file_dropped = pyqtSignal(str)

    def __init__(self, theme_name: str = "dark", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("jsonDropZone")
        self.setAcceptDrops(True)
        self.setProperty("dragActive", "false")
        self.setMinimumHeight(74)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)

        pal = theme_palette(theme_name)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(svg_pixmap("key", Tokens.accent, 22))
        lay.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title = QLabel("Drop your downloaded Google OAuth JSON file here")
        title.setStyleSheet(f"font-weight: 600; color: {pal['text']};")
        title.setWordWrap(True)
        sub = QLabel("Stored strictly on this PC. Never shared or uploaded.")
        sub.setObjectName("statusLabel")
        sub.setWordWrap(True)
        text_col.addWidget(title)
        text_col.addWidget(sub)
        lay.addLayout(text_col, 1)

    def _set_active(self, active: bool) -> None:
        self.setProperty("dragActive", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime.hasUrls() and any(u.toLocalFile().lower().endswith(".json") for u in mime.urls()):
            self._set_active(True)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_active(False)
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if local and local.lower().endswith(".json") and Path(local).is_file():
                event.acceptProposedAction()
                self.file_dropped.emit(local)
                return
        event.ignore()


class YouTubeConnectDialog(QDialog):
    """3-choice YouTube connect modal with 5-step 2026 Google Auth Platform wizard."""

    def __init__(self, parent: Optional[QWidget] = None, *, add_mode: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Connect YouTube" if add_mode else "Manage Channels")
        self.setModal(True)
        self.resize(650, 640 if add_mode else 700)
        self.result_payload: Dict[str, Any] = {}
        self._worker: Optional[_ConnectWorker] = None
        self._cloud_login_worker = None
        self._secrets_path = ""
        self._guide_open = False
        self._add_mode = bool(add_mode)
        self._theme = style_dialog(self, parent)
        pal = theme_palette(self._theme)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(10)

        header_row = QHBoxLayout()
        header_icon = QLabel()
        header_icon.setPixmap(svg_pixmap("youtube", Tokens.accent, 26))
        header_row.addWidget(header_icon)
        title = QLabel("Connect YouTube" if add_mode else "Your Channels")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        header_row.addWidget(title, 1)
        root.addLayout(header_row)

        subtitle = QLabel(
            "Choose how you want to work. SEO, captions, and 9:16 Shorts work free with zero login."
        )
        subtitle.setWordWrap(True)
        subtitle.setObjectName("statusLabel")
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll_inner = QWidget()
        layout = QVBoxLayout(scroll_inner)
        layout.setContentsMargins(0, 2, 6, 4)
        layout.setSpacing(12)

        # Saved channel switcher (hidden in Connect mode — top bar handles switching)
        self.saved_channels_wrap = QWidget()
        sw_lay = QVBoxLayout(self.saved_channels_wrap)
        sw_lay.setContentsMargins(0, 0, 0, 0)
        sw_lay.setSpacing(6)
        sw_lay.addWidget(QLabel("Saved channels"))
        self.list_channels = QListWidget()
        self.list_channels.setMaximumHeight(120)
        sw_lay.addWidget(self.list_channels)
        self._reload_workspaces()
        manage = QHBoxLayout()
        self.btn_switch = QPushButton("Switch")
        self.btn_switch.clicked.connect(self._switch_selected)
        self.btn_remove = QPushButton("Remove / Disconnect")
        self.btn_remove.clicked.connect(self._remove_selected)
        manage.addWidget(self.btn_switch)
        manage.addWidget(self.btn_remove)
        manage.addStretch(1)
        sw_lay.addLayout(manage)
        self.saved_channels_wrap.setVisible(not add_mode)
        layout.addWidget(self.saved_channels_wrap)

        # 3 crystal-clear choices
        layout.addWidget(self._card_offline(pal))
        layout.addWidget(self._card_cloud(pal))
        layout.addWidget(self._card_google(pal))
        layout.addStretch(1)

        scroll.setWidget(scroll_inner)
        root.addWidget(scroll, 1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.reject)
        close_row.addWidget(btn_close)
        root.addLayout(close_row)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        apply_windows_titlebar(self, self._theme != "light")

    def _card(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("panelCard")
        return frame

    def _card_heading(self, icon_name: str, text: str, color: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(svg_pixmap(icon_name, color, 18))
        row.addWidget(icon)
        heading = QLabel(text)
        heading.setStyleSheet("font-size: 14px; font-weight: 700;")
        heading.setWordWrap(True)
        row.addWidget(heading, 1)
        return row

    def _card_offline(self, pal: Dict[str, str]) -> QFrame:
        card = self._card()
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(8)
        box.addLayout(self._card_heading("folder", "1. Work Offline — Export Ready Folder", pal["text"]))
        body = QLabel(
            "Instant start with zero login. Create SEO, captions, and 9:16 Shorts locally, "
            "then export a ready-to-upload folder for YouTube Studio."
        )
        body.setWordWrap(True)
        body.setObjectName("statusLabel")
        box.addWidget(body)
        btn = QPushButton("Use Offline Workspace")
        btn.setObjectName("actionBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self._use_offline)
        box.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _card_cloud(self, pal: Dict[str, str]) -> QFrame:
        card = self._card()
        self._cloud_card = card
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(8)
        box.addLayout(self._card_heading("cloud", "2. 1-Click Connect via TubeDesk Cloud", Tokens.accent))
        self._lbl_cloud_body = QLabel()
        self._lbl_cloud_body.setWordWrap(True)
        self._lbl_cloud_body.setObjectName("statusLabel")
        box.addWidget(self._lbl_cloud_body)

        row = QHBoxLayout()
        self.btn_cloud_primary = QPushButton()
        self.btn_cloud_primary.setObjectName("primaryBtn")
        self.btn_cloud_primary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cloud_primary.clicked.connect(self._on_cloud_card_clicked)
        row.addWidget(self.btn_cloud_primary)

        self.btn_cloud_cancel = QPushButton("Cancel")
        self.btn_cloud_cancel.setVisible(False)
        self.btn_cloud_cancel.clicked.connect(self._cancel_inline_cloud_login)
        row.addWidget(self.btn_cloud_cancel)
        row.addStretch(1)
        box.addLayout(row)

        self._refresh_cloud_card_state()
        return card

    def _refresh_cloud_card_state(self) -> None:
        if cloud_key_configured():
            self._lbl_cloud_body.setText(
                "TubeDesk Cloud is connected. Sign in with Google once for direct upload — no setup files needed."
            )
            self.btn_cloud_primary.setText("Sign in with Google (1-Click)")
            self.btn_cloud_primary.setIcon(svg_icon("youtube", "#ffffff", 16))
            self.btn_cloud_primary.setIconSize(QSize(16, 16))
            self.btn_cloud_primary.setEnabled(True)
        else:
            self._lbl_cloud_body.setText(
                "Sign in to TubeDesk Cloud in 1 click right in your browser to unlock Google sign-in and direct upload."
            )
            self.btn_cloud_primary.setText("Sign in with TubeDesk Cloud (1-Click)")
            self.btn_cloud_primary.setIcon(svg_icon("cloud", "#ffffff", 16))
            self.btn_cloud_primary.setIconSize(QSize(16, 16))
            self.btn_cloud_primary.setEnabled(True)

    def _on_cloud_card_clicked(self) -> None:
        if cloud_key_configured():
            self._start_cloud()
            return
        self._start_inline_cloud_login()

    def _start_inline_cloud_login(self) -> None:
        if self._cloud_login_worker and self._cloud_login_worker.isRunning():
            return
        from ui.account_plan_card import CloudBrowserAuthWorker

        base_url = load_user_settings().get("tubedesk_cloud_url")
        self.btn_cloud_primary.setEnabled(False)
        self.btn_cloud_cancel.setVisible(True)
        self._lbl_cloud_body.setText("Opening your browser… Approve sign-in to connect TubeDesk Cloud.")
        self._cloud_login_worker = CloudBrowserAuthWorker(base_url=base_url, parent=self)
        self._cloud_login_worker.finished_ok.connect(self._on_inline_cloud_login_ok)
        self._cloud_login_worker.failed.connect(self._on_inline_cloud_login_fail)
        self._cloud_login_worker.start()

    def _cancel_inline_cloud_login(self) -> None:
        if self._cloud_login_worker and self._cloud_login_worker.isRunning():
            self._cloud_login_worker.cancel()

    def _on_inline_cloud_login_ok(self, _payload: dict) -> None:
        self.btn_cloud_cancel.setVisible(False)
        self._refresh_cloud_card_state()
        parent = self.parent()
        if parent is not None and hasattr(parent, "_sync_ai_widgets_after_connect"):
            parent._sync_ai_widgets_after_connect()

    def _on_inline_cloud_login_fail(self, message: str) -> None:
        self.btn_cloud_cancel.setVisible(False)
        self._refresh_cloud_card_state()
        self._lbl_cloud_body.setText(message)

    def reject(self) -> None:
        self._cancel_inline_cloud_login()
        if self._cloud_login_worker and self._cloud_login_worker.isRunning():
            self._cloud_login_worker.wait(1500)
        super().reject()

    def _step_row(
        self,
        num: str,
        title: str,
        detail: str,
        button_text: str,
        url: str,
        pal: Dict[str, str],
        warning_text: str = "",
    ) -> QFrame:
        step = QFrame()
        step.setObjectName("wizardStepCard")
        outer = QVBoxLayout(step)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)

        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        badge = QLabel(num)
        badge.setObjectName("stepBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        t_lbl = QLabel(title)
        t_lbl.setStyleSheet(f"font-weight: 700; color: {pal['text']}; font-size: 12.5px;")
        t_lbl.setWordWrap(True)
        d_lbl = QLabel(detail)
        d_lbl.setObjectName("statusLabel")
        d_lbl.setWordWrap(True)
        col.addWidget(t_lbl)
        col.addWidget(d_lbl)
        lay.addLayout(col, 1)

        btn = QPushButton(button_text)
        btn.setObjectName("ghostBtn")
        btn.setIcon(svg_icon("external_link", pal["text_secondary"], 13))
        btn.setIconSize(QSize(13, 13))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _=False, target=url: webbrowser.open(target))
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(lay)

        if warning_text:
            warn_box = QFrame()
            warn_box.setObjectName("infoCallout")
            wlay = QHBoxLayout(warn_box)
            wlay.setContentsMargins(10, 8, 10, 8)
            wlay.setSpacing(8)
            w_icon = QLabel()
            w_icon.setPixmap(svg_pixmap("shield", Tokens.accent, 16))
            wlay.addWidget(w_icon, 0, Qt.AlignmentFlag.AlignTop)
            w_lbl = QLabel(warning_text)
            w_lbl.setWordWrap(True)
            w_lbl.setStyleSheet(f"color: {pal['text']}; font-size: 11.5px; font-weight: 600;")
            wlay.addWidget(w_lbl, 1)
            outer.addWidget(warn_box)

        return step

    def _card_google(self, pal: Dict[str, str]) -> QFrame:
        card = self._card()
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(8)
        box.addLayout(
            self._card_heading("shield", "3. Connect Your Own Google App (Free Self-Hosted Guide)", Tokens.success)
        )
        body = QLabel(
            "Use your own free Google Cloud OAuth app for direct uploads. Your credentials stay strictly on this PC."
        )
        body.setWordWrap(True)
        body.setObjectName("statusLabel")
        box.addWidget(body)

        btn_row = QHBoxLayout()
        self.btn_guide = QPushButton("Open 5-Step Setup Guide ▸")
        self.btn_guide.setObjectName("actionBtn")
        self.btn_guide.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_guide.clicked.connect(self._toggle_guide)
        btn_row.addWidget(self.btn_guide)

        btn_quick_json = QPushButton("Browse JSON File")
        btn_quick_json.setObjectName("ghostBtn")
        btn_quick_json.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_quick_json.clicked.connect(self._import_google)
        btn_row.addWidget(btn_quick_json)

        btn_web_help = QPushButton("Need visual help?")
        btn_web_help.setObjectName("ghostBtn")
        btn_web_help.setIcon(svg_icon("external_link", pal["text_secondary"], 13))
        btn_web_help.setIconSize(QSize(13, 13))
        btn_web_help.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_web_help.clicked.connect(lambda _=False: webbrowser.open(_web_help_guide_url()))
        btn_row.addWidget(btn_web_help)

        btn_row.addStretch(1)
        box.addLayout(btn_row)

        # Collapsible 5-Step Visual Guided Wizard (2026 Google Auth Platform UI)
        self.wizard_container = QWidget()
        wlay = QVBoxLayout(self.wizard_container)
        wlay.setContentsMargins(0, 6, 0, 0)
        wlay.setSpacing(8)

        wlay.addWidget(
            self._step_row(
                "1",
                "Create or Select a Google Cloud Project",
                "Create a free Google Cloud project (takes ~20 seconds, no billing card needed).",
                "Open Console",
                GOOGLE_CONSOLE_PROJECT_URL,
                pal,
            )
        )
        wlay.addWidget(
            self._step_row(
                "2",
                "Enable YouTube Data API v3",
                "Click Enable so your personal app can read your channel and upload videos.",
                "Enable API",
                GOOGLE_YOUTUBE_API_URL,
                pal,
            )
        )
        wlay.addWidget(
            self._step_row(
                "3",
                "Configure Branding and Add Yourself as a Test User (Google Auth Platform)",
                "Go to Google Auth Platform → Overview / Branding (fill App name TubeDesk, your email, "
                "Audience = External) → then open Audience → Test users → + Add users and add your exact YouTube Gmail.",
                "Open Audience / Test Users",
                GOOGLE_AUTH_AUDIENCE_URL,
                pal,
            )
        )
        wlay.addWidget(
            self._step_row(
                "4",
                "Create a Desktop app Client (NOT Web application!)",
                "In Google Auth Platform → Clients → Create client, select Application type: Desktop app. "
                "Click Create, then click Download JSON in the popup.",
                "Open Create Client",
                GOOGLE_AUTH_CREATE_CLIENT_URL,
                pal,
                warning_text=(
                    "IMPORTANT: In Application type, select Desktop app — do NOT choose Web application! "
                    "(No Redirect URI or JavaScript origin is needed; leave 'AI-powered agent' unchecked.)"
                ),
            )
        )

        # Step 5: Drag-and-drop JSON Zone + Browse button
        step5 = QFrame()
        step5.setObjectName("wizardStepCard")
        s5_lay = QVBoxLayout(step5)
        s5_lay.setContentsMargins(12, 10, 12, 10)
        s5_lay.setSpacing(8)

        s5_head = QHBoxLayout()
        s5_badge = QLabel("5")
        s5_badge.setObjectName("stepBadge")
        s5_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s5_head.addWidget(s5_badge)
        s5_title = QLabel("Drop or Browse Your Downloaded JSON File")
        s5_title.setStyleSheet(f"font-weight: 700; color: {pal['text']}; font-size: 12.5px;")
        s5_head.addWidget(s5_title, 1)
        s5_lay.addLayout(s5_head)

        self.json_drop_zone = _JsonDropZone(theme_name=self._theme)
        self.json_drop_zone.file_dropped.connect(self._on_json_dropped)
        s5_lay.addWidget(self.json_drop_zone)

        s5_btn_row = QHBoxLayout()
        self.btn_browse_json = QPushButton("Browse JSON File")
        self.btn_browse_json.setObjectName("primaryBtn")
        self.btn_browse_json.setIcon(svg_icon("folder", "#ffffff", 15))
        self.btn_browse_json.setIconSize(QSize(15, 15))
        self.btn_browse_json.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse_json.clicked.connect(self._import_google)
        s5_btn_row.addWidget(self.btn_browse_json)
        s5_btn_row.addStretch(1)
        s5_lay.addLayout(s5_btn_row)
        wlay.addWidget(step5)

        # Clear Private-only rule callout
        callout = QFrame()
        callout.setObjectName("infoCallout")
        clay = QHBoxLayout(callout)
        clay.setContentsMargins(12, 10, 12, 10)
        clay.setSpacing(10)
        c_icon = QLabel()
        c_icon.setPixmap(svg_pixmap("shield", Tokens.accent, 18))
        clay.addWidget(c_icon, 0, Qt.AlignmentFlag.AlignTop)
        c_text = QLabel(
            "Good to know — Private-only uploads: Google automatically sets videos uploaded by "
            "personal unverified apps to Private so you can review them and click Publish in YouTube Studio. "
            "This is completely normal and free."
        )
        c_text.setWordWrap(True)
        c_text.setStyleSheet(f"color: {pal['text']}; font-size: 11.5px;")
        clay.addWidget(c_text, 1)
        wlay.addWidget(callout)

        self.wizard_container.setVisible(False)
        box.addWidget(self.wizard_container)
        return card

    def _reload_workspaces(self) -> None:
        self.list_channels.clear()
        active = read_active_channel_id()
        for meta in list_workspaces():
            item = QListWidgetItem(workspace_display_name(meta))
            item.setData(Qt.ItemDataRole.UserRole, meta.get("channel_id"))
            self.list_channels.addItem(item)
            if meta.get("channel_id") == active:
                self.list_channels.setCurrentItem(item)

    def _toggle_guide(self) -> None:
        self._guide_open = not self._guide_open
        self.wizard_container.setVisible(self._guide_open)
        self.btn_guide.setText(
            "Hide 5-Step Setup Guide ▾" if self._guide_open else "Open 5-Step Setup Guide ▸"
        )
        if self._guide_open:
            self.resize(max(self.width(), 680), max(self.height(), 780))

    def _parent_job_guard(self) -> bool:
        parent = self.parent()
        guard = getattr(parent, "_guard_active_jobs", None)
        if callable(guard) and not guard():
            return False
        return True

    def _use_offline(self) -> None:
        if not self._parent_job_guard():
            return
        set_active_channel("local_workspace")
        self.result_payload = {"ok": True, "auth_mode": "publish_pack"}
        self.accept()

    def _open_cloud_settings(self) -> None:
        parent = self.parent()
        self.reject()
        if parent is not None and hasattr(parent, "_switch_workspace"):
            parent._switch_workspace("settings")
            if hasattr(parent, "settings_tabs"):
                parent.settings_tabs.setCurrentIndex(1)

    def _switch_selected(self) -> None:
        if not self._parent_job_guard():
            return
        item = self.list_channels.currentItem()
        if not item:
            return
        cid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not cid:
            return
        set_active_channel(cid)
        self.result_payload = {"ok": True, "switched": True, "channel": load_meta(cid)}
        self.accept()

    def _remove_selected(self) -> None:
        if not self._parent_job_guard():
            return
        item = self.list_channels.currentItem()
        if not item:
            return
        cid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not cid:
            return
        confirm = QMessageBox.question(
            self,
            "Remove channel",
            f"Remove {item.text()} from this PC? Local videos are not deleted.",
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        remove_workspace(cid)
        self._reload_workspaces()
        self.result_payload = {"ok": True, "switched": True, "removed": True}

    def _validate_and_start_byo(self, path: str) -> None:
        try:
            validate_client_secrets(path)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Google OAuth JSON", str(exc))
            return
        self._secrets_path = path
        self._start_worker("byo")

    def _on_json_dropped(self, path: str) -> None:
        self._validate_and_start_byo(path)

    def _import_google(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Google Credentials", "", "JSON Files (*.json)"
        )
        if not path:
            return
        self._validate_and_start_byo(path)

    def _start_cloud(self) -> None:
        if not cloud_key_configured():
            self._open_cloud_settings()
            return
        self._start_worker("cloud")

    def _start_worker(self, mode: str) -> None:
        self._worker = _ConnectWorker(mode, self._secrets_path, self)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)
        self._worker.start()

    def _on_ok(self, payload: dict) -> None:
        self.result_payload = payload
        self.accept()

    def _on_fail(self, message: str) -> None:
        QMessageBox.warning(self, "Could not connect", message)
