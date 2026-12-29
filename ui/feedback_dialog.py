"""In-app Bug Report & Feature Request dialog for TubeDesk Desktop.

Requires a free TubeDesk Cloud account (`td_live_` key) to prevent spam.
When signed in, lets creators attach strictly redacted technical diagnostics
(with a Preview JSON button) and submit directly to POST /api/v1/feedback.
"""

from __future__ import annotations

import json
import threading
from typing import Any, Dict, Optional

import httpx
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import TUBEDESK_CLOUD_URL
from core.cloud_browser_auth import start_desktop_cloud_login
from core.diagnostics import collect_diagnostics
from core.user_settings import load_user_settings
from ui.theme import style_dialog

CATEGORIES = [
    ("Queue / Processing", "queue_processing"),
    ("Transcription & Language", "transcription_language"),
    ("SEO & Creator Skills", "seo_skills"),
    ("Thumbnails", "thumbnails"),
    ("YouTube Upload", "youtube_upload"),
    ("Auto-Updater", "auto_updater"),
    ("UI / UX", "ui_ux"),
    ("Other", "other"),
]

SEVERITIES = [
    ("Minor", "minor"),
    ("Major", "major"),
    ("Blocker (can't continue)", "blocker"),
    ("Suggestion", "suggestion"),
]


class _CloudSignInWorker(QThread):
    finished_ok = pyqtSignal(str)  # api_key
    failed = pyqtSignal(str)

    def __init__(self, cloud_url: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._cloud_url = cloud_url
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            res = start_desktop_cloud_login(
                base_url=self._cloud_url,
                open_browser=True,
                timeout_seconds=180.0,
                check_cancel=self._cancel.is_set,
                persist=True,
            )
            api_key = str((res or {}).get("api_key") or "").strip()
            if not api_key:
                raise RuntimeError("Cloud sign-in did not return an API key.")
            self.finished_ok.emit(api_key)
        except Exception as exc:
            if not self._cancel.is_set():
                self.failed.emit(str(exc))


class _FeedbackSubmitWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(
        self,
        *,
        cloud_url: str,
        api_key: str,
        payload: Dict[str, Any],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._cloud_url = cloud_url.rstrip("/")
        self._api_key = api_key
        self._payload = payload

    def run(self) -> None:
        try:
            url = f"{self._cloud_url}/api/v1/feedback"
            from core.cloud_client import sanitize_header_ascii

            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    url,
                    content=json.dumps(self._payload, ensure_ascii=False).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {sanitize_header_ascii(self._api_key, max_len=512)}",
                        "Content-Type": "application/json; charset=utf-8",
                    },
                )
            try:
                data = resp.json() if resp.content else {}
            except ValueError:
                data = {}
                if resp.status_code not in (200, 201):
                    raise RuntimeError(
                        f"HTTP {resp.status_code} — TubeDesk Cloud is temporarily unavailable. Please try again."
                    )
            if not isinstance(data, dict):
                data = {}
            if resp.status_code not in (200, 201):
                msg = str(data.get("message") or data.get("error") or f"HTTP {resp.status_code}")
                raise RuntimeError(msg)
            self.finished_ok.emit(data)
        except Exception as exc:
            self.failed.emit(str(exc))


class _DiagnosticsPreviewDialog(QDialog):
    def __init__(self, diagnostics: Dict[str, Any], *, theme: str = "dark", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Diagnostics Preview (Anonymized)")
        self.setMinimumSize(560, 420)
        style_dialog(self, theme)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        note = QLabel(
            "This exact JSON will be attached. API keys, tokens, emails, and user folder names are already redacted."
        )
        note.setWordWrap(True)
        note.setObjectName("statusLabel")
        lay.addWidget(note)

        txt = QTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText(json.dumps(diagnostics, indent=2, ensure_ascii=False))
        txt.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        lay.addWidget(txt, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setObjectName("primaryBtn")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        lay.addLayout(btn_row)


def _has_cloud_key(settings: Optional[Dict[str, Any]] = None) -> bool:
    cfg = settings if settings is not None else load_user_settings()
    key = str(cfg.get("tubedesk_api_key") or "").strip()
    return key.startswith("td_live_") or key.startswith("vs_live_")


class FeedbackDialog(QDialog):
    """Structured Bug Report / Feature Recommendation portal with Cloud sign-in gate."""

    def __init__(self, host: Any = None, *, parent: Optional[QWidget] = None):
        super().__init__(parent or host)
        self.host = host
        self._theme = str(getattr(host, "current_theme", "dark") or "dark")
        self._auth_worker: Optional[_CloudSignInWorker] = None
        self._submit_worker: Optional[_FeedbackSubmitWorker] = None

        self.setWindowTitle("Report Bug / Request Feature")
        self.setMinimumWidth(560)
        self.setModal(True)
        style_dialog(self, self._theme)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self._gate_page = self._build_signin_gate()
        self._form_page = self._build_form()
        self.stack.addWidget(self._gate_page)
        self.stack.addWidget(self._form_page)

        self.refresh_auth_state()

    def _build_signin_gate(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 18, 8, 18)
        lay.setSpacing(14)

        card = QFrame()
        card.setObjectName("panelCard")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(20, 20, 20, 20)
        c_lay.setSpacing(12)

        title = QLabel("Sign in to Send Feedback")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        c_lay.addWidget(title)

        body = QLabel(
            "Sign in with a free TubeDesk Cloud account to submit bug reports or feature ideas "
            "(helps us prevent spam and notify you when fixed)."
        )
        body.setWordWrap(True)
        body.setObjectName("statusLabel")
        c_lay.addWidget(body)

        self.lbl_gate_status = QLabel("")
        self.lbl_gate_status.setWordWrap(True)
        c_lay.addWidget(self.lbl_gate_status)

        btn_row = QHBoxLayout()
        self.btn_connect_account = QPushButton("Connect Free Account")
        self.btn_connect_account.setObjectName("primaryBtn")
        self.btn_connect_account.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_connect_account.setFixedHeight(36)
        self.btn_connect_account.clicked.connect(self._on_connect_clicked)
        btn_row.addWidget(self.btn_connect_account)
        btn_row.addStretch(1)

        btn_cancel = QPushButton("Close")
        btn_cancel.setObjectName("ghostBtn")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        c_lay.addLayout(btn_row)

        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _build_form(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        type_row = QHBoxLayout()
        type_row.setSpacing(16)
        self.radio_bug = QRadioButton("Bug Report")
        self.radio_feature = QRadioButton("Feature Recommendation")
        self.radio_bug.setChecked(True)
        self.radio_bug.setCursor(Qt.CursorShape.PointingHandCursor)
        self.radio_feature.setCursor(Qt.CursorShape.PointingHandCursor)
        self.radio_bug.toggled.connect(self._on_type_toggled)
        type_row.addWidget(self.radio_bug)
        type_row.addWidget(self.radio_feature)
        type_row.addStretch(1)
        lay.addLayout(type_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.addWidget(QLabel("Category"), 0, 0)
        self.combo_category = QComboBox()
        for label, code in CATEGORIES:
            self.combo_category.addItem(label, code)
        grid.addWidget(self.combo_category, 0, 1)

        grid.addWidget(QLabel("Impact / Severity"), 0, 2)
        self.combo_severity = QComboBox()
        for label, code in SEVERITIES:
            self.combo_severity.addItem(label, code)
        grid.addWidget(self.combo_severity, 0, 3)
        lay.addLayout(grid)

        lay.addWidget(QLabel("Title"))
        self.txt_title = QLineEdit()
        self.txt_title.setMaxLength(150)
        self.txt_title.setPlaceholderText("Short summary (e.g., Bangla transcript used wrong script)")
        lay.addWidget(self.txt_title)

        lay.addWidget(QLabel("Description"))
        self.txt_description = QTextEdit()
        self.txt_description.setMinimumHeight(100)
        self.txt_description.setMaximumHeight(160)
        self.txt_description.setPlaceholderText("Describe what happened or what you'd love TubeDesk to do...")
        lay.addWidget(self.txt_description)

        self.lbl_steps = QLabel("Steps to Reproduce (optional)")
        lay.addWidget(self.lbl_steps)
        self.txt_steps = QTextEdit()
        self.txt_steps.setMinimumHeight(64)
        self.txt_steps.setMaximumHeight(100)
        self.txt_steps.setPlaceholderText("1. Add video\n2. Click Start Queue\n3. ...")
        lay.addWidget(self.txt_steps)

        diag_row = QHBoxLayout()
        self.chk_attach_diag = QCheckBox("Attach anonymized technical diagnostics (recommended)")
        self.chk_attach_diag.setChecked(True)
        self.chk_attach_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        diag_row.addWidget(self.chk_attach_diag, 1)

        self.btn_preview_diag = QPushButton("Preview JSON")
        self.btn_preview_diag.setObjectName("ghostBtn")
        self.btn_preview_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_preview_diag.clicked.connect(self._on_preview_diagnostics)
        diag_row.addWidget(self.btn_preview_diag)
        lay.addLayout(diag_row)

        self.lbl_form_status = QLabel("")
        self.lbl_form_status.setWordWrap(True)
        lay.addWidget(self.lbl_form_status)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("ghostBtn")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_submit = QPushButton("Submit Report")
        self.btn_submit.setObjectName("primaryBtn")
        self.btn_submit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_submit.clicked.connect(self._on_submit)
        btn_row.addWidget(self.btn_submit)
        lay.addLayout(btn_row)
        return page

    def is_signed_in(self) -> bool:
        return _has_cloud_key()

    def refresh_auth_state(self) -> None:
        self.stack.setCurrentIndex(1 if self.is_signed_in() else 0)

    def _on_type_toggled(self) -> None:
        is_bug = self.radio_bug.isChecked()
        self.lbl_steps.setVisible(is_bug)
        self.txt_steps.setVisible(is_bug)
        if not is_bug:
            idx = self.combo_severity.findData("suggestion")
            if idx >= 0:
                self.combo_severity.setCurrentIndex(idx)
        elif str(self.combo_severity.currentData() or "") == "suggestion":
            idx = self.combo_severity.findData("minor")
            if idx >= 0:
                self.combo_severity.setCurrentIndex(idx)
        self.btn_submit.setText("Submit Report" if is_bug else "Submit Suggestion")

    def _on_preview_diagnostics(self) -> None:
        diag = collect_diagnostics(self.host)
        dlg = _DiagnosticsPreviewDialog(diag, theme=self._theme, parent=self)
        dlg.exec()

    def _on_connect_clicked(self) -> None:
        if self._auth_worker is not None and self._auth_worker.isRunning():
            return
        settings = load_user_settings()
        cloud_url = str(settings.get("tubedesk_cloud_url") or TUBEDESK_CLOUD_URL)
        self.btn_connect_account.setEnabled(False)
        self.lbl_gate_status.setText("Opening your browser to connect your free TubeDesk Cloud account…")
        self._auth_worker = _CloudSignInWorker(cloud_url, parent=self)
        self._auth_worker.finished_ok.connect(self._on_auth_ok)
        self._auth_worker.failed.connect(self._on_auth_failed)
        self._auth_worker.start()

    def _on_auth_ok(self, _api_key: str) -> None:
        self.btn_connect_account.setEnabled(True)
        self.lbl_gate_status.setText("")
        if self.host is not None and hasattr(self.host, "_refresh_ai_status_ui"):
            self.host._refresh_ai_status_ui()
        if self.host is not None and hasattr(self.host, "_refresh_cloud_status_bar"):
            self.host._refresh_cloud_status_bar(force=True)
        self.refresh_auth_state()

    def _on_auth_failed(self, err: str) -> None:
        self.btn_connect_account.setEnabled(True)
        self.lbl_gate_status.setText(f"Could not sign in: {err}")

    def _on_submit(self) -> None:
        title = self.txt_title.text().strip()
        desc = self.txt_description.toPlainText().strip()
        if len(title) < 3:
            self.lbl_form_status.setText("Please enter a short title (at least 3 characters).")
            return
        if len(desc) < 5:
            self.lbl_form_status.setText("Please add a brief description (at least 5 characters).")
            return

        settings = load_user_settings()
        api_key = str(settings.get("tubedesk_api_key") or "").strip()
        if not (api_key.startswith("td_live_") or api_key.startswith("vs_live_")):
            self.refresh_auth_state()
            return

        payload: Dict[str, Any] = {
            "type": "bug" if self.radio_bug.isChecked() else "feature",
            "category": str(self.combo_category.currentData() or "other"),
            "severity": str(self.combo_severity.currentData() or "minor"),
            "title": title[:150],
            "description": desc[:4000],
            "steps_to_reproduce": self.txt_steps.toPlainText().strip()[:3000] if self.radio_bug.isChecked() else "",
        }
        if self.chk_attach_diag.isChecked():
            payload["diagnostics"] = collect_diagnostics(self.host)

        self.btn_submit.setEnabled(False)
        self.btn_submit.setText("Submitting…")
        self.lbl_form_status.setText("Sending securely to TubeDesk Cloud…")

        cloud_url = str(settings.get("tubedesk_cloud_url") or TUBEDESK_CLOUD_URL)
        self._submit_worker = _FeedbackSubmitWorker(
            cloud_url=cloud_url,
            api_key=api_key,
            payload=payload,
            parent=self,
        )
        self._submit_worker.finished_ok.connect(self._on_submit_ok)
        self._submit_worker.failed.connect(self._on_submit_failed)
        self._submit_worker.start()

    def _on_submit_ok(self, data: Dict[str, Any]) -> None:
        ticket_id = str(data.get("id") or "submitted")[:12]
        QMessageBox.information(
            self,
            "Feedback Received",
            f"Thank you! Your submission was received.\n\nTicket ID: #{ticket_id}",
        )
        self.accept()

    def _on_submit_failed(self, err: str) -> None:
        self.btn_submit.setEnabled(True)
        self._on_type_toggled()
        self.lbl_form_status.setText(f"Could not submit right now: {err}")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._auth_worker is not None and self._auth_worker.isRunning():
            self._auth_worker.cancel()
            self._auth_worker.wait(1500)
        if self._submit_worker is not None and self._submit_worker.isRunning():
            self._submit_worker.wait(1500)
        super().closeEvent(event)
