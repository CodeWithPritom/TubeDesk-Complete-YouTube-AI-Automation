"""Creator-first YouTube Connect dialog. Zero internal auth_mode enums in UI."""

from __future__ import annotations

from typing import Any, Dict, Optional

from PyQt6.QtCore import QThread, Qt, pyqtSignal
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
    QVBoxLayout,
    QWidget,
)

from core.channel_workspace import (
    list_workspaces,
    load_meta,
    read_active_channel_id,
    remove_workspace,
    set_active_channel,
    workspace_display_name,
)
from core.youtube_oauth import (
    CloudKeyMissing,
    CloudOAuthNotConfigured,
    cloud_key_configured,
    start_byo_oauth,
    start_cloud_oauth,
)
from ui.theme import apply_windows_titlebar, stylesheet_for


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


class YouTubeConnectDialog(QDialog):
    """Clean 2-choice YouTube connect modal with collapsed Advanced Google App card."""

    def __init__(self, parent: Optional[QWidget] = None, *, add_mode: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Connect YouTube" if add_mode else "Manage Channels")
        self.setModal(True)
        self.resize(560, 520 if add_mode else 620)
        self.result_payload: Dict[str, Any] = {}
        self._worker: Optional[_ConnectWorker] = None
        self._secrets_path = ""
        self._guide_open = False
        self._advanced_open = False
        self._add_mode = bool(add_mode)
        theme = getattr(parent, "current_theme", "dark") if parent is not None else "dark"
        self._theme = theme
        self.setStyleSheet(stylesheet_for(theme))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        title = QLabel("Connect YouTube" if add_mode else "Your Channels")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        layout.addWidget(title)
        subtitle = QLabel(
            "You can create SEO, captions, and Shorts with no login. Connect YouTube only when you want direct upload."
        )
        subtitle.setWordWrap(True)
        subtitle.setObjectName("statusLabel")
        layout.addWidget(subtitle)

        # Saved channel switcher stays hidden in Connect mode (top-bar dropdown handles switching)
        self.saved_channels_wrap = QWidget()
        sw_lay = QVBoxLayout(self.saved_channels_wrap)
        sw_lay.setContentsMargins(0, 0, 0, 0)
        sw_lay.setSpacing(6)
        sw_lay.addWidget(QLabel("Saved channels"))
        self.list_channels = QListWidget()
        self.list_channels.setMaximumHeight(130)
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

        # 2 clear primary choices
        layout.addWidget(self._card_offline())
        layout.addWidget(self._card_cloud())

        # Collapsed Advanced disclosure for BYO Google OAuth JSON
        self.btn_toggle_advanced = QPushButton("Advanced: Use Your Own Google App ▸")
        self.btn_toggle_advanced.setObjectName("ghostBtn")
        self.btn_toggle_advanced.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_advanced.clicked.connect(self._toggle_advanced)
        layout.addWidget(self.btn_toggle_advanced, 0, Qt.AlignmentFlag.AlignLeft)

        self.card_google_advanced = self._card_google()
        self.card_google_advanced.setVisible(False)
        layout.addWidget(self.card_google_advanced)

        layout.addStretch(1)
        close_row = QHBoxLayout()
        close_row.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        close_row.addWidget(btn_close)
        layout.addLayout(close_row)

    def showEvent(self, event):
        super().showEvent(event)
        apply_windows_titlebar(self, self._theme != "light")

    def _card(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("panelCard")
        return frame

    def _card_offline(self) -> QFrame:
        card = self._card()
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        heading = QLabel("Export Ready Folder — No Login (Work Offline)")
        heading.setStyleSheet("font-size: 14px; font-weight: 700;")
        box.addWidget(heading)
        body = QLabel(
            "Best for getting started in seconds. Create SEO, captions, and 9:16 Shorts locally, "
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

    def _card_cloud(self) -> QFrame:
        card = self._card()
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        heading = QLabel("Direct YouTube Upload — 1-Click Connect via TubeDesk Cloud")
        heading.setStyleSheet("font-size: 14px; font-weight: 700;")
        box.addWidget(heading)
        if cloud_key_configured():
            body = QLabel("Sign in with Google once through TubeDesk Cloud. No setup files needed.")
            body.setWordWrap(True)
            body.setObjectName("statusLabel")
            box.addWidget(body)
            btn = QPushButton("Sign in with Google (1-Click)")
            btn.setObjectName("primaryBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(self._start_cloud)
            box.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        else:
            body = QLabel(
                "Optional: add a TubeDesk Cloud key in AI & Connections to enable 1-click Google sign-in."
            )
            body.setWordWrap(True)
            body.setObjectName("statusLabel")
            box.addWidget(body)
            btn = QPushButton("Open AI & Connections →")
            btn.setObjectName("primaryBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(self._open_cloud_settings)
            box.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _card_google(self) -> QFrame:
        card = self._card()
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        heading = QLabel("Connect Your Own Google App")
        heading.setStyleSheet("font-size: 13px; font-weight: 700;")
        box.addWidget(heading)
        body = QLabel(
            "For advanced creators: upload directly using your own free Google Cloud OAuth credentials. "
            "Your file stays strictly on this PC."
        )
        body.setWordWrap(True)
        body.setObjectName("statusLabel")
        box.addWidget(body)
        row = QHBoxLayout()
        self.btn_guide = QPushButton("Show 3-step setup")
        self.btn_guide.clicked.connect(self._toggle_guide)
        row.addWidget(self.btn_guide)
        btn = QPushButton("Choose Google Credentials (.json)")
        btn.setObjectName("actionBtn")
        btn.clicked.connect(self._import_google)
        row.addWidget(btn)
        row.addStretch(1)
        box.addLayout(row)
        self.lbl_guide = QLabel(
            "1. Create a Desktop OAuth client in Google Cloud Console.\n"
            "2. Download the JSON file.\n"
            "3. Choose that file here. TubeDesk keeps it encrypted/local on this PC."
        )
        self.lbl_guide.setWordWrap(True)
        self.lbl_guide.setVisible(False)
        box.addWidget(self.lbl_guide)
        return card

    def _toggle_advanced(self) -> None:
        self._advanced_open = not self._advanced_open
        self.card_google_advanced.setVisible(self._advanced_open)
        self.btn_toggle_advanced.setText(
            "Advanced: Use Your Own Google App ▾"
            if self._advanced_open
            else "Advanced: Use Your Own Google App ▸"
        )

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
        self.lbl_guide.setVisible(self._guide_open)
        self.btn_guide.setText("Hide 3-step setup" if self._guide_open else "Show 3-step setup")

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

    def _import_google(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose Google Credentials", "", "JSON Files (*.json)")
        if not path:
            return
        self._secrets_path = path
        self._start_worker("byo")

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
