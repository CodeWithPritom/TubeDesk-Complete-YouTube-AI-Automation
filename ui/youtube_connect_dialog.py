"""n8n-style YouTube connect / switch dialog. No internal auth_mode strings in the UI."""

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
    def __init__(self, parent: Optional[QWidget] = None, *, add_mode: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Add Channel" if add_mode else "Channels")
        self.setModal(True)
        self.resize(640, 720)
        self.result_payload: Dict[str, Any] = {}
        self._worker: Optional[_ConnectWorker] = None
        self._secrets_path = ""
        self._guide_open = False
        theme = getattr(parent, "current_theme", "dark") if parent is not None else "dark"
        self._theme = theme
        self.setStyleSheet(stylesheet_for(theme))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel("Add a channel" if add_mode else "Your channels")
        title.setObjectName("workspaceTitle")
        layout.addWidget(title)
        subtitle = QLabel("Switch saved channels, or add a new connection. Nothing here requires a paid account.")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        layout.addWidget(QLabel("Saved channels"))
        self.list_channels = QListWidget()
        layout.addWidget(self.list_channels, 1)
        self._reload_workspaces()

        manage = QHBoxLayout()
        self.btn_switch = QPushButton("Switch")
        self.btn_switch.clicked.connect(self._switch_selected)
        self.btn_remove = QPushButton("Remove / Disconnect")
        self.btn_remove.clicked.connect(self._remove_selected)
        manage.addWidget(self.btn_switch)
        manage.addWidget(self.btn_remove)
        manage.addStretch(1)
        layout.addLayout(manage)

        layout.addWidget(self._card_offline())
        layout.addWidget(self._card_google())
        layout.addWidget(self._card_cloud())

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
        heading = QLabel("Work Offline")
        heading.setObjectName("workspaceTitle")
        box.addWidget(heading)
        body = QLabel(
            "Best for getting started in 10 seconds. Generate AI SEO, Thumbnails, SRT Captions "
            "& 9:16 Shorts locally, then export a ready-to-upload folder for YouTube Studio."
        )
        body.setWordWrap(True)
        box.addWidget(body)
        btn = QPushButton("Use Offline Workspace")
        btn.setObjectName("primaryBtn")
        btn.clicked.connect(self._use_offline)
        box.addWidget(btn)
        return card

    def _card_google(self) -> QFrame:
        card = self._card()
        box = QVBoxLayout(card)
        heading = QLabel("Connect Your Own Google App")
        heading.setObjectName("workspaceTitle")
        box.addWidget(heading)
        body = QLabel(
            "Full direct YouTube upload & analytics using your own free Google Cloud OAuth file. "
            "Your credentials never leave this PC."
        )
        body.setWordWrap(True)
        box.addWidget(body)
        self.btn_guide = QPushButton("Show 3-step setup")
        self.btn_guide.clicked.connect(self._toggle_guide)
        box.addWidget(self.btn_guide)
        self.lbl_guide = QLabel(
            "1. Open Google Cloud Console and create a free Desktop OAuth client.\n"
            "2. Download the JSON file.\n"
            "3. Import that file here. TubeDesk stores it only on this PC."
        )
        self.lbl_guide.setWordWrap(True)
        self.lbl_guide.setVisible(False)
        box.addWidget(self.lbl_guide)
        btn = QPushButton("Import Google Credentials (.json)")
        btn.setObjectName("actionBtn")
        btn.clicked.connect(self._import_google)
        box.addWidget(btn)
        return card

    def _card_cloud(self) -> QFrame:
        card = self._card()
        box = QVBoxLayout(card)
        heading = QLabel("1-Click Connect via TubeDesk Cloud")
        heading.setObjectName("workspaceTitle")
        box.addWidget(heading)
        if cloud_key_configured():
            body = QLabel("Optional. Sign in with Google through TubeDesk Cloud. No Google client file needed.")
            body.setWordWrap(True)
            box.addWidget(body)
            btn = QPushButton("Sign in with Google (1-Click)")
            btn.setObjectName("primaryBtn")
            btn.clicked.connect(self._start_cloud)
            box.addWidget(btn)
        else:
            body = QLabel(
                "Optional: connect a TubeDesk Cloud Key in Settings to unlock 1-click sign-in and Cloud AI Skills."
            )
            body.setWordWrap(True)
            box.addWidget(body)
            btn = QPushButton("Open Cloud Settings →")
            btn.clicked.connect(self._open_cloud_settings)
            box.addWidget(btn)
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
        path, _ = QFileDialog.getOpenFileName(self, "Import Google Credentials", "", "JSON Files (*.json)")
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
