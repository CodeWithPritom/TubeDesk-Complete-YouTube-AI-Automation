"""
"Connect AI in 30 Seconds" modal + reusable AI Key Gate.

Two clear choices:
  1. Bring Your Own Free AI Key (Groq / Google Gemini / OpenAI) — encrypted via DPAPI
  2. TubeDesk Cloud (1-Click — No API Setup)
"""

from __future__ import annotations

import webbrowser
from typing import Any, Optional

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config import EXECUTION_MODE_CLOUD, TUBEDESK_TRIAL_URL
from core.ai_gate import (
    PROVIDERS,
    get_active_byo_credentials,
    get_ai_status,
    normalize_provider,
    save_byo_key,
    save_ollama_selection,
    test_byo_key,
)
from core.cloud_client import CloudAPIError, TubeDeskCloudClient, format_account_badge
from core.user_settings import load_user_settings, save_user_settings
from ui.theme import apply_windows_titlebar, stylesheet_for


class _ByoTestWorker(QThread):
    done = pyqtSignal(bool, str)

    def __init__(self, provider: str, api_key: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.provider = provider
        self.api_key = api_key

    def run(self) -> None:
        ok, msg = test_byo_key(self.provider, self.api_key)
        self.done.emit(ok, msg)


class _CloudVerifyWorker(QThread):
    done = pyqtSignal(bool, str, dict)

    def __init__(self, api_key: str, base_url: Optional[str], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.api_key = api_key
        self.base_url = base_url

    def run(self) -> None:
        try:
            client = TubeDeskCloudClient(api_key=self.api_key, base_url=self.base_url)
            status = client.get_account_status()
            self.done.emit(True, format_account_badge(status), status if isinstance(status, dict) else {})
        except CloudAPIError as exc:
            self.done.emit(False, str(exc), {})
        except Exception as exc:
            self.done.emit(False, str(exc), {})


class ConnectAIDialog(QDialog):
    """Dead-simple 2-choice AI unlock dialog."""

    def __init__(self, parent: Optional[QWidget] = None, *, feature_name: str = "AI features"):
        super().__init__(parent)
        self.setWindowTitle("Connect AI in 30 Seconds")
        self.setModal(True)
        self.resize(580, 620)
        self.ai_connected = False
        self.cloud_status: Optional[dict] = None
        self._worker: Optional[QThread] = None
        self._theme = getattr(parent, "current_theme", "dark") if parent is not None else "dark"
        self.setStyleSheet(stylesheet_for(self._theme))

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel("Connect AI in 30 Seconds")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        root.addWidget(title)

        intro = QLabel(
            f"Captions, Shorts Cutter, Intro Merger & CTR Preview always work free with zero keys. "
            f"Add a key once to unlock {feature_name}:"
        )
        intro.setWordWrap(True)
        intro.setObjectName("statusLabel")
        root.addWidget(intro)

        root.addWidget(self._build_byo_card())
        root.addWidget(self._build_cloud_card())
        root.addWidget(self._build_ollama_card())

        footer = QHBoxLayout()
        note = QLabel("Keys are encrypted on this Windows account and never uploaded unless you choose Cloud.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8e8e8e; font-size: 11px;")
        footer.addWidget(note, 1)
        btn_later = QPushButton("Not Now")
        btn_later.clicked.connect(self.reject)
        footer.addWidget(btn_later)
        root.addLayout(footer)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        apply_windows_titlebar(self, self._theme != "light")

    def _build_byo_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panelCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(8)

        heading = QLabel("1. Bring Your Own Free AI Key")
        heading.setStyleSheet("font-size: 14px; font-weight: 700;")
        box.addWidget(heading)
        desc = QLabel("Recommended for free unlimited SEO using Groq, Google Gemini, or OpenAI.")
        desc.setWordWrap(True)
        desc.setObjectName("statusLabel")
        box.addWidget(desc)

        creds = get_active_byo_credentials()
        self.combo_provider = QComboBox()
        for pid in ("groq", "gemini", "openai"):
            self.combo_provider.addItem(PROVIDERS[pid]["label"], pid)
        idx = self.combo_provider.findData(normalize_provider(creds.get("provider")))
        self.combo_provider.setCurrentIndex(max(0, idx))
        self.combo_provider.currentIndexChanged.connect(self._on_provider_changed)
        box.addWidget(self.combo_provider)

        self.txt_byo_key = QLineEdit()
        self.txt_byo_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_byo_key.setText(creds.get("api_key") or "")
        box.addWidget(self.txt_byo_key)

        row = QHBoxLayout()
        self.btn_get_byo_key = QPushButton("Get Free Groq Key ↗")
        self.btn_get_byo_key.setObjectName("ghostBtn")
        self.btn_get_byo_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_get_byo_key.clicked.connect(self._open_provider_signup)
        row.addWidget(self.btn_get_byo_key)
        row.addStretch(1)
        self.btn_test_save_byo = QPushButton("Test && Save")
        self.btn_test_save_byo.setObjectName("primaryBtn")
        self.btn_test_save_byo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_save_byo.clicked.connect(self._on_test_save_byo)
        row.addWidget(self.btn_test_save_byo)
        box.addLayout(row)

        self.lbl_byo_status = QLabel("")
        self.lbl_byo_status.setWordWrap(True)
        self.lbl_byo_status.setStyleSheet("font-size: 11px;")
        box.addWidget(self.lbl_byo_status)

        self._on_provider_changed()
        return card

    def _build_cloud_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panelCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(8)

        heading = QLabel("2. TubeDesk Cloud (1-Click — No API Setup)")
        heading.setStyleSheet("font-size: 14px; font-weight: 700;")
        box.addWidget(heading)
        desc = QLabel("Skip API setup — paste one Cloud Key to run SEO, Thumbnails, and Creator Skills.")
        desc.setWordWrap(True)
        desc.setObjectName("statusLabel")
        box.addWidget(desc)

        settings = load_user_settings()
        self.txt_cloud_key = QLineEdit()
        self.txt_cloud_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_cloud_key.setPlaceholderText("td_live_…")
        self.txt_cloud_key.setText(settings.get("tubedesk_api_key") or "")
        box.addWidget(self.txt_cloud_key)

        row = QHBoxLayout()
        self.btn_browser_signin = QPushButton("Sign in in Browser (1-Click)")
        self.btn_browser_signin.setObjectName("primaryBtn")
        self.btn_browser_signin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browser_signin.clicked.connect(self._on_browser_signin)
        row.addWidget(self.btn_browser_signin)
        self.btn_get_trial = QPushButton("Get 100 Free Trial Credits ↗")
        self.btn_get_trial.setObjectName("ghostBtn")
        self.btn_get_trial.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_get_trial.clicked.connect(
            lambda: webbrowser.open(TUBEDESK_TRIAL_URL or "https://tubedesk-cloud.vercel.app/auth")
        )
        row.addWidget(self.btn_get_trial)
        row.addStretch(1)
        self.btn_verify_cloud = QPushButton("Verify && Save")
        self.btn_verify_cloud.setObjectName("actionBtn")
        self.btn_verify_cloud.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_verify_cloud.clicked.connect(self._on_verify_cloud)
        row.addWidget(self.btn_verify_cloud)
        box.addLayout(row)

        self.lbl_cloud_status = QLabel("")
        self.lbl_cloud_status.setWordWrap(True)
        self.lbl_cloud_status.setStyleSheet("font-size: 11px;")
        box.addWidget(self.lbl_cloud_status)
        return card

    def _build_ollama_card(self) -> QFrame:
        from core.ollama_client import CURATED_OLLAMA_MODELS, is_running, list_installed_models

        card = QFrame()
        card.setObjectName("panelCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(8)

        heading = QLabel("3. Local Offline AI (Ollama — 100% Free & Private)")
        heading.setStyleSheet("font-size: 14px; font-weight: 700;")
        box.addWidget(heading)

        running, ver = is_running(timeout=0.35)
        installed = list_installed_models(timeout=0.6) if running else []
        status_txt = (
            f"Ollama running (v{ver}) · {len(installed)} model(s) installed on 127.0.0.1:11434"
            if running
            else "Run 8B+ AI models locally on your GPU/RAM — no API keys or internet needed."
        )
        desc = QLabel(status_txt)
        desc.setWordWrap(True)
        desc.setObjectName("statusLabel")
        box.addWidget(desc)

        row = QHBoxLayout()
        self.combo_ollama_model = QComboBox()
        names = [m["name"] for m in installed if m.get("name")]
        if not names:
            names = [m["name"] for m in CURATED_OLLAMA_MODELS]
        self.combo_ollama_model.addItems(names)
        row.addWidget(self.combo_ollama_model, 1)

        btn_hub = QPushButton("Open Models Hub")
        btn_hub.setObjectName("ghostBtn")
        btn_hub.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_hub.clicked.connect(self._open_models_hub)
        row.addWidget(btn_hub)

        self.btn_use_ollama = QPushButton("Use Local Ollama")
        self.btn_use_ollama.setObjectName("actionBtn")
        self.btn_use_ollama.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_use_ollama.clicked.connect(self._on_use_ollama)
        row.addWidget(self.btn_use_ollama)
        box.addLayout(row)
        return card

    def _on_use_ollama(self) -> None:
        model = self.combo_ollama_model.currentText().strip() or "llama3.1:8b"
        save_ollama_selection(model)
        self.ai_connected = True
        self.accept()

    def _open_models_hub(self) -> None:
        parent = self.parent()
        self.reject()
        if parent is not None and hasattr(parent, "_switch_workspace"):
            parent._switch_workspace("models")

    def _on_provider_changed(self) -> None:
        prov = str(self.combo_provider.currentData() or "groq")
        meta = PROVIDERS[normalize_provider(prov)]
        self.txt_byo_key.setPlaceholderText(meta["placeholder"])
        if prov == "groq":
            self.btn_get_byo_key.setText("Get Free Groq Key ↗")
        elif prov == "gemini":
            self.btn_get_byo_key.setText("Get Gemini Key ↗")
        else:
            self.btn_get_byo_key.setText("Get OpenAI Key ↗")

    def _open_provider_signup(self) -> None:
        prov = str(self.combo_provider.currentData() or "groq")
        webbrowser.open(PROVIDERS[normalize_provider(prov)]["signup_url"])

    def _on_test_save_byo(self) -> None:
        prov = str(self.combo_provider.currentData() or "groq")
        key = self.txt_byo_key.text().strip()
        if not key:
            self.lbl_byo_status.setText("Paste your API key above first.")
            self.lbl_byo_status.setStyleSheet("color: #e68619; font-size: 11px;")
            return
        self.btn_test_save_byo.setEnabled(False)
        self.btn_verify_cloud.setEnabled(False)
        self.lbl_byo_status.setText("Testing key…")
        self.lbl_byo_status.setStyleSheet("font-size: 11px;")
        self._worker = _ByoTestWorker(prov, key, parent=self)
        self._worker.done.connect(lambda ok, msg: self._on_byo_done(prov, key, ok, msg))
        self._worker.start()

    def _on_byo_done(self, prov: str, key: str, ok: bool, msg: str) -> None:
        self.btn_test_save_byo.setEnabled(True)
        self.btn_verify_cloud.setEnabled(True)
        if not ok:
            self.lbl_byo_status.setText(msg)
            self.lbl_byo_status.setStyleSheet("color: #e34850; font-size: 11px;")
            return
        save_byo_key(prov, key)
        self.ai_connected = True
        self.lbl_byo_status.setText(msg)
        self.lbl_byo_status.setStyleSheet("color: #2d9d78; font-size: 11px;")
        self.accept()

    def _on_browser_signin(self) -> None:
        from ui.account_plan_card import CloudBrowserAuthWorker

        self.btn_browser_signin.setEnabled(False)
        self.btn_verify_cloud.setEnabled(False)
        self.lbl_cloud_status.setText("Opening your browser… Approve sign-in to connect automatically.")
        self.lbl_cloud_status.setStyleSheet("font-size: 11px;")
        settings = load_user_settings()
        self._worker = CloudBrowserAuthWorker(base_url=settings.get("tubedesk_cloud_url"), parent=self)
        self._worker.finished_ok.connect(self._on_browser_signin_ok)
        self._worker.failed.connect(self._on_browser_signin_fail)
        self._worker.start()

    def _on_browser_signin_ok(self, payload: dict) -> None:
        self.btn_browser_signin.setEnabled(True)
        self.btn_verify_cloud.setEnabled(True)
        self.cloud_status = {
            "owner": {"email": payload.get("email") or ""},
            "plan": payload.get("plan") or "trial",
            "trial_active": payload.get("trial_active", False),
            "trial_ends_at": payload.get("trial_ends_at"),
            "credits_remaining": payload.get("credits_remaining"),
            "credits_limit": payload.get("credits_limit") or 100,
        }
        self.ai_connected = True
        self.accept()

    def _on_browser_signin_fail(self, msg: str) -> None:
        self.btn_browser_signin.setEnabled(True)
        self.btn_verify_cloud.setEnabled(True)
        self.lbl_cloud_status.setText(msg)
        self.lbl_cloud_status.setStyleSheet("color: #e34850; font-size: 11px;")

    def _on_verify_cloud(self) -> None:
        key = self.txt_cloud_key.text().strip()
        if not key:
            self.lbl_cloud_status.setText("Paste a td_live_… key or click Get 100 Free Trial Credits.")
            self.lbl_cloud_status.setStyleSheet("color: #e68619; font-size: 11px;")
            return
        self.btn_test_save_byo.setEnabled(False)
        self.btn_verify_cloud.setEnabled(False)
        self.lbl_cloud_status.setText("Verifying Cloud Key…")
        self.lbl_cloud_status.setStyleSheet("font-size: 11px;")
        settings = load_user_settings()
        self._worker = _CloudVerifyWorker(key, settings.get("tubedesk_cloud_url"), parent=self)
        self._worker.done.connect(lambda ok, msg, st: self._on_cloud_done(key, ok, msg, st))
        self._worker.start()

    def _on_cloud_done(self, key: str, ok: bool, msg: str, status: dict) -> None:
        self.btn_test_save_byo.setEnabled(True)
        self.btn_verify_cloud.setEnabled(True)
        if not ok:
            self.lbl_cloud_status.setText(msg)
            self.lbl_cloud_status.setStyleSheet("color: #e34850; font-size: 11px;")
            return
        save_user_settings(execution_mode=EXECUTION_MODE_CLOUD, tubedesk_api_key=key)
        self.cloud_status = status
        self.ai_connected = True
        self.lbl_cloud_status.setText(f"Connected · {msg}")
        self.lbl_cloud_status.setStyleSheet("color: #2d9d78; font-size: 11px;")
        self.accept()


def ensure_ai_ready(parent: Optional[QWidget], *, feature_name: str = "AI features") -> bool:
    """Return True if AI is ready, else open the 30-second Connect AI modal."""
    status = get_ai_status()
    if status.get("ready"):
        return True
    dlg = ConnectAIDialog(parent, feature_name=feature_name)
    accepted = dlg.exec() == QDialog.DialogCode.Accepted
    if accepted and parent is not None:
        if dlg.cloud_status and hasattr(parent, "_cloud_account_status"):
            parent._cloud_account_status = dlg.cloud_status
        if hasattr(parent, "_sync_ai_widgets_after_connect"):
            parent._sync_ai_widgets_after_connect()
    return accepted and bool(get_ai_status().get("ready"))
