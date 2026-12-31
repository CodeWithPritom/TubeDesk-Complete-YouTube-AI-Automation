"""
In-app Auto-Updater UI components for TubeDesk Desktop:
- UpdateCheckWorker (non-blocking QThread)
- UpdateDownloadWorker (streaming QThread with cancel + SHA-256 verification)
- UpdateBanner (slim dismissible top banner under the main top bar)
- UpdateDialog (release notes, checksum notice, download progress bar, install & relaunch)
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import APP_VERSION
from core.updater import (
    UpdateCancelledError,
    UpdateInfo,
    UpdateSecurityError,
    check_for_update_detailed,
    download_and_verify_installer,
    get_manual_update_url,
    get_platform_update_instructions,
    is_windows_installer_supported,
    launch_installer,
    normalize_version,
)
from ui.icons import svg_pixmap
from ui.theme import DARK, LIGHT, Tokens


class UpdateCheckWorker(QThread):
    """Background worker that checks for a newer TubeDesk release."""

    result_ready = pyqtSignal(object)  # Optional[UpdateInfo]
    check_summary = pyqtSignal(dict)  # {"current", "latest", "source", "status"}

    def __init__(
        self,
        *,
        current_version: str = APP_VERSION,
        ignore_skipped: bool = False,
        bust_cache: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._current_version = current_version
        self._ignore_skipped = ignore_skipped
        self._bust_cache = bust_cache

    def run(self) -> None:
        info, summary = check_for_update_detailed(
            current_version=self._current_version,
            ignore_skipped=self._ignore_skipped,
            bust_cache=self._bust_cache,
        )
        self.check_summary.emit(summary)
        self.result_ready.emit(info)


class UpdateDownloadWorker(QThread):
    """Background worker that downloads and SHA-256-verifies the installer."""

    progress = pyqtSignal(int, int)  # downloaded_bytes, total_bytes
    stage_changed = pyqtSignal(str)
    finished_ok = pyqtSignal(str)  # installer path
    cancelled = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, update: UpdateInfo, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._update = update
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            self.stage_changed.emit("Downloading installer from official GitHub release…")

            def _on_progress(downloaded: int, total: int) -> None:
                self.progress.emit(downloaded, total)

            path = download_and_verify_installer(
                self._update,
                progress_cb=_on_progress,
                cancel_event=self._cancel_event,
            )
            if self._update.sha256:
                self.stage_changed.emit("SHA-256 checksum verified! Preparing installer…")
            else:
                self.stage_changed.emit("Installer downloaded! Preparing installer…")
            self.finished_ok.emit(str(path))
        except UpdateCancelledError:
            self.cancelled.emit()
        except UpdateSecurityError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Could not download update: {exc}")


class UpdateBanner(QFrame):
    """Slim non-intrusive update notification bar placed below the top bar."""

    install_requested = pyqtSignal(object)  # UpdateInfo
    skip_requested = pyqtSignal(str)  # version
    dismiss_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("updateBanner")
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._update_info: Optional[UpdateInfo] = None
        self._theme = "dark"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 7, 12, 7)
        lay.setSpacing(10)

        self._icon = QLabel()
        self._icon.setFixedSize(16, 16)
        lay.addWidget(self._icon)

        self._label = QLabel("Update available")
        self._label.setWordWrap(False)
        lay.addWidget(self._label, 1)

        self.btn_install = QPushButton(
            "Download && Install" if is_windows_installer_supported() else "View Update"
        )
        self.btn_install.setObjectName("primaryBtn")
        self.btn_install.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_install.clicked.connect(self._on_install)
        lay.addWidget(self.btn_install)

        self.btn_skip = QPushButton("Skip Version")
        self.btn_skip.setObjectName("ghostBtn")
        self.btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip.clicked.connect(self._on_skip)
        lay.addWidget(self.btn_skip)

        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("ghostBtn")
        self.btn_close.setFixedWidth(28)
        self.btn_close.setToolTip("Dismiss for this session")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self._on_dismiss)
        lay.addWidget(self.btn_close)

        self.setVisible(False)
        self.apply_theme("dark")

    def show_update(self, info: UpdateInfo) -> None:
        self._update_info = info
        ver = normalize_version(info.version)
        self._label.setText(f"Update available: TubeDesk v{ver}")
        self.setVisible(True)
        self.show()
        self.raise_()
        self.adjustSize()

    def current_update(self) -> Optional[UpdateInfo]:
        return self._update_info

    def apply_theme(self, theme_name: str) -> None:
        self._theme = theme_name
        bg = "#eaf2ff" if theme_name == "light" else "#162436"
        border = "#b7d4ff" if theme_name == "light" else "#27476e"
        fg = LIGHT["text"] if theme_name == "light" else DARK["text"]
        accent = Tokens.accent
        self.setStyleSheet(
            f"#updateBanner {{ background: {bg}; border-bottom: 1px solid {border}; }}"
            f"#updateBanner QLabel {{ color: {fg}; font-weight: 600; font-size: 12px; background: transparent; }}"
        )
        self._icon.setPixmap(svg_pixmap("sparkles", accent, 15))

    def _on_install(self) -> None:
        if self._update_info is not None:
            self.install_requested.emit(self._update_info)

    def _on_skip(self) -> None:
        ver = normalize_version(self._update_info.version) if self._update_info else ""
        self.setVisible(False)
        if ver:
            self.skip_requested.emit(ver)

    def _on_dismiss(self) -> None:
        self.setVisible(False)
        self.dismiss_requested.emit()


def _format_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):.1f} MB"


class UpdateDialog(QDialog):
    """Modal dialog showing version diff, release notes, checksum status, and download progress."""

    def __init__(
        self,
        update: UpdateInfo,
        *,
        current_version: str = APP_VERSION,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._update = update
        self._worker: Optional[UpdateDownloadWorker] = None
        self._launching = False

        curr = normalize_version(current_version)
        nxt = normalize_version(update.version)

        self.setWindowTitle(f"Update TubeDesk to v{nxt}")
        self.setMinimumWidth(480)
        self.setModal(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        hdr_icon = QLabel()
        hdr_icon.setFixedSize(22, 22)
        hdr_icon.setPixmap(svg_pixmap("sparkles", Tokens.accent, 20))
        hdr.addWidget(hdr_icon)
        title = QLabel(f"TubeDesk v{curr} → v{nxt}")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        hdr.addWidget(title, 1)
        lay.addLayout(hdr)

        if is_windows_installer_supported():
            if update.sha256:
                check_lbl = QLabel(
                    f"SHA-256 verification enabled ({update.sha256[:12]}…{update.sha256[-6:]})."
                )
                check_lbl.setStyleSheet("color: #22c55e; font-size: 12px;")
                lay.addWidget(check_lbl)
            else:
                warn_lbl = QLabel(
                    "SHA-256 checksum is missing — automatic download will refuse to run until a digest is published."
                )
                warn_lbl.setWordWrap(True)
                warn_lbl.setStyleSheet("color: #f59e0b; font-size: 12px;")
                lay.addWidget(warn_lbl)
        else:
            plat_lbl = QLabel(
                "Source / manual update mode (automatic .exe installer is Windows-only)."
            )
            plat_lbl.setWordWrap(True)
            plat_lbl.setStyleSheet("color: #60a5fa; font-size: 12px;")
            lay.addWidget(plat_lbl)

        notes_lbl = QLabel("What's new")
        notes_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        lay.addWidget(notes_lbl)

        self.notes_box = QTextEdit()
        self.notes_box.setReadOnly(True)
        self.notes_box.setMinimumHeight(130)
        self.notes_box.setMaximumHeight(220)
        self.notes_box.setPlainText(
            update.release_notes.strip()
            or "Bug fixes, stability improvements, and general enhancements."
        )
        lay.addWidget(self.notes_box)

        self.lbl_stage = QLabel(
            "Your settings, Channel DNA, and connected YouTube tokens are kept safely during update."
            if is_windows_installer_supported()
            else get_platform_update_instructions(update)
        )
        self.lbl_stage.setWordWrap(True)
        self.lbl_stage.setStyleSheet("font-size: 12px;")
        lay.addWidget(self.lbl_stage)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        lay.addWidget(self.progress_bar)

        self.lbl_bytes = QLabel("")
        self.lbl_bytes.setStyleSheet("font-size: 11px;")
        self.lbl_bytes.setVisible(False)
        lay.addWidget(self.lbl_bytes)

        btns = QHBoxLayout()
        btns.addStretch(1)

        self.btn_cancel = QPushButton("Later")
        self.btn_cancel.setObjectName("ghostBtn")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        btns.addWidget(self.btn_cancel)

        self.btn_start = QPushButton(
            "Download && Install" if is_windows_installer_supported() else "Open GitHub Release"
        )
        self.btn_start.setObjectName("primaryBtn")
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(
            self.start_download if is_windows_installer_supported() else self._open_manual_release
        )
        btns.addWidget(self.btn_start)

        lay.addLayout(btns)

    def _open_manual_release(self) -> None:
        from core.net_guard import safe_open_url

        safe_open_url(get_manual_update_url(self._update))
        self.accept()

    def start_download(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.btn_start.setEnabled(False)
        self.btn_cancel.setText("Cancel")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.lbl_bytes.setVisible(True)
        self.lbl_bytes.setText("Starting download…")

        self._worker = UpdateDownloadWorker(self._update, parent=self)
        self._worker.progress.connect(self._on_progress)
        self._worker.stage_changed.connect(self.lbl_stage.setText)
        self._worker.finished_ok.connect(self._on_finished_ok)
        self._worker.cancelled.connect(self._on_cancelled)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, downloaded: int, total: int) -> None:
        if total > 0:
            pct = max(0, min(100, int((downloaded / total) * 100)))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
            self.lbl_bytes.setText(f"{_format_mb(downloaded)} / {_format_mb(total)} ({pct}%)")
        else:
            self.progress_bar.setRange(0, 0)
            self.lbl_bytes.setText(f"{_format_mb(downloaded)} downloaded")

    def _on_finished_ok(self, installer_path: str) -> None:
        self._launching = True
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.lbl_stage.setText("Closing TubeDesk and launching installer…")
        self.btn_cancel.setEnabled(False)
        parent = self.parent()
        if parent is not None and hasattr(parent, "prepare_for_update_exit"):
            try:
                parent.prepare_for_update_exit()
            except Exception:
                pass
        try:
            launch_installer(Path(installer_path))
        except Exception as exc:
            self._launching = False
            self.btn_cancel.setEnabled(True)
            self.btn_cancel.setText("Close")
            self.btn_start.setEnabled(True)
            QMessageBox.critical(self, "Update Failed", f"Could not launch installer:\n{exc}")
            return
        self.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _on_cancelled(self) -> None:
        self.progress_bar.setVisible(False)
        self.lbl_bytes.setVisible(False)
        self.lbl_stage.setText("Download cancelled. You can install this update anytime.")
        self.btn_start.setEnabled(True)
        self.btn_cancel.setText("Close")

    def _on_failed(self, message: str) -> None:
        self.progress_bar.setVisible(False)
        self.lbl_bytes.setVisible(False)
        self.lbl_stage.setText(message)
        self.btn_start.setEnabled(True)
        self.btn_cancel.setText("Close")
        QMessageBox.warning(self, "Update Error", message)

    def _on_cancel_clicked(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self.btn_cancel.setEnabled(False)
            self.lbl_stage.setText("Cancelling download…")
            self._worker.cancel()
            return
        self.reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(2500)
        super().closeEvent(event)
