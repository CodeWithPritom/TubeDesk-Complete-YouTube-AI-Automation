"""Transparent 3-Mode Thumbnail Engine selector card for Settings -> AI && Connections."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Optional

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from core.ai_gate import IMAGE_API_PROVIDERS, get_image_api_key, save_image_api_key
from core.app_paths import user_data_root
from core.browser_session import (
    BrowserProfileLockedError,
    get_session_status,
    verify_session_live,
)
from core.user_settings import load_user_settings, save_user_settings
from ui.theme import Tokens


class _VerifySessionWorker(QThread):
    finished_ok = pyqtSignal(str, bool, str)  # provider, logged_in, message
    failed = pyqtSignal(str, str)

    def __init__(self, provider: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.provider = provider

    def run(self) -> None:
        try:
            ok, msg = verify_session_live(self.provider, headless=False, wait_seconds=10)
            self.finished_ok.emit(self.provider, ok, msg)
        except BrowserProfileLockedError as exc:
            self.failed.emit(self.provider, str(exc))
        except Exception as exc:
            self.failed.emit(self.provider, str(exc))


class _TestThumbnailWorker(QThread):
    progress = pyqtSignal(str)
    login_needed = pyqtSignal(str)
    finished_ok = pyqtSignal(str, str)  # provider, path
    failed = pyqtSignal(str, str)

    def __init__(self, provider: str, show_browser: bool, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.provider = provider
        self.show_browser = show_browser
        self._login_event = threading.Event()
        self._login_continue = False

    def respond_login_prompt(self, should_continue: bool) -> None:
        self._login_continue = bool(should_continue)
        self._login_event.set()

    def _on_login_required(self, prov: str) -> bool:
        self._login_event.clear()
        self._login_continue = False
        self.login_needed.emit(prov)
        self._login_event.wait(timeout=300)
        return self._login_continue

    def run(self) -> None:
        out_dir = user_data_root() / "temp"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = str(out_dir / "test_thumbnail.jpg")
        title = "TubeDesk Test Thumbnail"
        prompt = (
            "A crisp studio shot of a modern video creator desk with a camera, soft blue "
            "and amber rim lighting, high contrast, minimal bold composition, no text clutter"
        )
        cb = lambda _pct, msg: self.progress.emit(str(msg))
        try:
            if self.provider == "chatgpt":
                from core.chatgpt_thumbnail import ChatGPTThumbnailGenerator

                gen = ChatGPTThumbnailGenerator(headless=not self.show_browser)
            else:
                from core.gemini_thumbnail import GeminiThumbnailGenerator

                gen = GeminiThumbnailGenerator(headless=not self.show_browser)
            ok, result = gen.generate_thumbnail(
                seo_title=title,
                thumbnail_prompt=prompt,
                output_path=out_path,
                progress_callback=cb,
                on_login_required=self._on_login_required,
            )
            gen.close()
            if ok:
                self.finished_ok.emit(self.provider, result)
            else:
                self.failed.emit(self.provider, result)
        except Exception as exc:
            self.failed.emit(self.provider, str(exc))


class ThumbnailEngineCard(QGroupBox):
    """3 clear choices: Visible Browser · Fast Image API · Local Image Engine."""

    def __init__(self, win: Any, parent: Optional[QWidget] = None):
        super().__init__("Thumbnail Engine (3 Transparent Modes)", parent)
        self.win = win
        self._verify_worker: Optional[_VerifySessionWorker] = None
        self._test_worker: Optional[_TestThumbnailWorker] = None
        settings = load_user_settings()
        current_mode = str(settings.get("thumbnail_mode") or "browser").lower()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 16, 12, 12)
        lay.setSpacing(10)

        # ── Mode 1: Visible Browser Automation (Free) ────────────
        self.radio_browser = QRadioButton("1. Visible Browser Automation (Free — Gemini / ChatGPT)")
        self.radio_browser.setMinimumHeight(24)
        self.radio_browser.setStyleSheet("font-weight: 700; padding: 2px 0;")
        lay.addWidget(self.radio_browser)

        self.panel_browser = QFrame()
        self.panel_browser.setObjectName("panelCard")
        blay = QVBoxLayout(self.panel_browser)
        blay.setContentsMargins(12, 10, 12, 10)
        blay.setSpacing(8)

        bdesc = QLabel(
            "Opens your installed Chrome or Edge visibly so you can watch TubeDesk attach your reference image, "
            "send the prompt, and save the thumbnail straight into your video folder. "
            "Google Gemini is selected by default."
        )
        bdesc.setObjectName("statusLabel")
        bdesc.setWordWrap(True)
        blay.addWidget(bdesc)

        brow = QHBoxLayout()
        brow.addWidget(QLabel("Provider:"))
        win.thumb_engine_combo = QComboBox()
        win.thumb_engine_combo.addItem("Google Gemini (Default)", "gemini")
        win.thumb_engine_combo.addItem("ChatGPT", "chatgpt")
        b_prov = str(settings.get("thumbnail_browser_provider") or "gemini").lower()
        idx = win.thumb_engine_combo.findData(b_prov)
        win.thumb_engine_combo.setCurrentIndex(idx if idx >= 0 else 0)
        win.thumb_engine_combo.currentIndexChanged.connect(self._persist)
        brow.addWidget(win.thumb_engine_combo, 1)
        blay.addLayout(brow)

        win.chk_show_browser = QCheckBox("Show live browser window while generating")
        win.chk_show_browser.setChecked(not bool(settings.get("thumbnail_headless", False)))
        win.chk_show_browser.toggled.connect(self._persist)
        blay.addWidget(win.chk_show_browser)

        # Honest two-part session status badges
        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self.lbl_gemini_status = QLabel("Gemini: Checking…")
        self.lbl_gemini_status.setStyleSheet("font-size: 11px; font-weight: 600;")
        self.lbl_chatgpt_status = QLabel("ChatGPT: Checking…")
        self.lbl_chatgpt_status.setStyleSheet("font-size: 11px; font-weight: 600;")
        status_row.addWidget(self.lbl_gemini_status)
        status_row.addWidget(QLabel("·"))
        status_row.addWidget(self.lbl_chatgpt_status)
        status_row.addStretch(1)
        blay.addLayout(status_row)

        # Live 4-step indicator strip
        step_row = QHBoxLayout()
        step_row.setSpacing(6)
        self._step_labels = []
        for idx, text in enumerate(
            ("1. Open Browser", "2. Send Prompt", "3. Generate", "4. Save"), start=1
        ):
            lbl = QLabel(text)
            lbl.setStyleSheet("font-size: 11px; color: #8e8e8e; padding: 2px 6px;")
            lbl.setProperty("step_idx", idx)
            step_row.addWidget(lbl)
            self._step_labels.append(lbl)
        step_row.addStretch(1)
        blay.addLayout(step_row)

        tbtns = QHBoxLayout()
        tbtns.setSpacing(8)
        win.btn_login_gemini = QPushButton("Sign in to Gemini")
        win.btn_login_gemini.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_login_gemini.clicked.connect(win._launch_gemini_login)
        win.btn_login_chatgpt = QPushButton("Sign in to ChatGPT")
        win.btn_login_chatgpt.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_login_chatgpt.clicked.connect(win._launch_chatgpt_login)
        self.btn_verify_session = QPushButton("Verify Session")
        self.btn_verify_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_verify_session.clicked.connect(
            lambda: self.verify_provider_session(self.current_browser_provider())
        )
        self.btn_test_thumbnail = QPushButton("Test Thumbnail")
        self.btn_test_thumbnail.setObjectName("primaryBtn")
        self.btn_test_thumbnail.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_thumbnail.clicked.connect(self._run_test_thumbnail)
        win.btn_settings_ctr_preview = QPushButton("CTR Preview")
        win.btn_settings_ctr_preview.setObjectName("actionBtn")
        win.btn_settings_ctr_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_settings_ctr_preview.clicked.connect(win._open_ctr_preview)

        for b in (
            win.btn_login_gemini,
            win.btn_login_chatgpt,
            self.btn_verify_session,
            self.btn_test_thumbnail,
            win.btn_settings_ctr_preview,
        ):
            tbtns.addWidget(b)
        tbtns.addStretch(1)
        blay.addLayout(tbtns)

        self.lbl_browser_feedback = QLabel("")
        self.lbl_browser_feedback.setObjectName("statusLabel")
        self.lbl_browser_feedback.setWordWrap(True)
        blay.addWidget(self.lbl_browser_feedback)
        lay.addWidget(self.panel_browser)

        # ── Mode 2: Fast Image API ───────────────────────────────
        self.radio_api = QRadioButton("2. Fast Image API (TubeDesk Cloud or Your Own Key)")
        self.radio_api.setMinimumHeight(24)
        self.radio_api.setStyleSheet("font-weight: 700; padding: 2px 0;")
        lay.addWidget(self.radio_api)

        self.panel_api = QFrame()
        self.panel_api.setObjectName("panelCard")
        alay = QVBoxLayout(self.panel_api)
        alay.setContentsMargins(12, 10, 12, 10)
        alay.setSpacing(6)

        self.combo_api_provider = QComboBox()
        self.combo_api_provider.addItem("TubeDesk Cloud (1-Click)", "cloud")
        self.combo_api_provider.addItem("Fal.ai (Flux Schnell)", "fal")
        self.combo_api_provider.addItem("Google Gemini Image API", "gemini")
        self.combo_api_provider.addItem("OpenAI Image API", "openai")
        api_prov = str(settings.get("thumbnail_api_provider") or "cloud").lower()
        self.combo_api_provider.setCurrentIndex(max(0, self.combo_api_provider.findData(api_prov)))
        self.combo_api_provider.currentIndexChanged.connect(self._on_api_provider_changed)
        alay.addWidget(self.combo_api_provider)

        self._api_key_row = QWidget()
        k_lay = QHBoxLayout(self._api_key_row)
        k_lay.setContentsMargins(0, 0, 0, 0)
        self.txt_image_api_key = QLineEdit()
        self.txt_image_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        k_lay.addWidget(self.txt_image_api_key, 1)
        self.btn_save_image_key = QPushButton("Save Key")
        self.btn_save_image_key.setObjectName("primaryBtn")
        self.btn_save_image_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_image_key.clicked.connect(self._save_image_key)
        k_lay.addWidget(self.btn_save_image_key)
        alay.addWidget(self._api_key_row)
        lay.addWidget(self.panel_api)

        # ── Mode 3: Local Image Engine (Optional) ────────────────
        self.radio_local = QRadioButton("3. Local Image Engine (Optional — ComfyUI / SD Forge)")
        self.radio_local.setStyleSheet("font-weight: 700;")
        lay.addWidget(self.radio_local)

        self.panel_local = QFrame()
        self.panel_local.setObjectName("panelCard")
        llay = QHBoxLayout(self.panel_local)
        llay.setContentsMargins(12, 10, 12, 10)
        self.combo_local_backend = QComboBox()
        self.combo_local_backend.addItem("Auto-Detect Local Engine", "auto")
        self.combo_local_backend.addItem("SD WebUI / Forge (127.0.0.1:7860)", "sd_forge")
        self.combo_local_backend.addItem("ComfyUI (127.0.0.1:8188)", "comfyui")
        loc_b = str(settings.get("thumbnail_local_backend") or "auto").lower()
        self.combo_local_backend.setCurrentIndex(max(0, self.combo_local_backend.findData(loc_b)))
        self.combo_local_backend.currentIndexChanged.connect(self._persist)
        llay.addWidget(self.combo_local_backend, 1)

        btn_open_models = QPushButton("Open Models Tab")
        btn_open_models.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open_models.clicked.connect(lambda: win._switch_workspace("models"))
        llay.addWidget(btn_open_models)
        lay.addWidget(self.panel_local)

        # Bind radios
        if current_mode == "api":
            self.radio_api.setChecked(True)
        elif current_mode == "local":
            self.radio_local.setChecked(True)
        else:
            self.radio_browser.setChecked(True)

        for r in (self.radio_browser, self.radio_api, self.radio_local):
            r.toggled.connect(self._on_mode_toggled)

        self._on_mode_toggled()
        self._on_api_provider_changed(save=False)
        self.refresh_session_badges()

    def current_mode(self) -> str:
        if self.radio_api.isChecked():
            return "api"
        if self.radio_local.isChecked():
            return "local"
        return "browser"

    def current_browser_provider(self) -> str:
        return str(self.win.thumb_engine_combo.currentData() or "gemini")

    def current_api_provider(self) -> str:
        return str(self.combo_api_provider.currentData() or "cloud")

    def current_local_backend(self) -> str:
        return str(self.combo_local_backend.currentData() or "auto")

    def refresh_session_badges(self) -> None:
        g = get_session_status("gemini")
        c = get_session_status("chatgpt")
        g_color = Tokens.success if g["signed_in"] else Tokens.warning
        c_color = Tokens.success if c["signed_in"] else Tokens.warning
        self.lbl_gemini_status.setText(f"Gemini: {g['label']}")
        self.lbl_gemini_status.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {g_color};")
        self.lbl_chatgpt_status.setText(f"ChatGPT: {c['label']}")
        self.lbl_chatgpt_status.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {c_color};")

    def verify_provider_session(self, provider: str) -> None:
        if self._verify_worker and self._verify_worker.isRunning():
            return
        self.btn_verify_session.setEnabled(False)
        self.lbl_browser_feedback.setText(f"Checking {provider.title()} sign-in status…")
        self._verify_worker = _VerifySessionWorker(provider, parent=self)
        self._verify_worker.finished_ok.connect(self._on_verify_ok)
        self._verify_worker.failed.connect(self._on_verify_fail)
        self._verify_worker.start()

    def _on_verify_ok(self, _prov: str, ok: bool, msg: str) -> None:
        self.btn_verify_session.setEnabled(True)
        self.refresh_session_badges()
        self.lbl_browser_feedback.setText(msg)
        self.lbl_browser_feedback.setStyleSheet(
            f"font-size: 11px; color: {Tokens.success if ok else Tokens.warning};"
        )
        models_hub = getattr(self.win, "models_hub", None)
        if models_hub is not None and hasattr(models_hub, "refresh_all"):
            models_hub.refresh_all()

    def _on_verify_fail(self, _prov: str, err: str) -> None:
        self.btn_verify_session.setEnabled(True)
        self.refresh_session_badges()
        self.lbl_browser_feedback.setText(err)
        self.lbl_browser_feedback.setStyleSheet(f"font-size: 11px; color: {Tokens.warning};")
        QMessageBox.information(self, "Browser Session Check", err)

    def _run_test_thumbnail(self) -> None:
        if self._test_worker and self._test_worker.isRunning():
            return
        prov = self.current_browser_provider()
        self.btn_test_thumbnail.setEnabled(False)
        self.btn_test_thumbnail.setText("Testing…")
        self.lbl_browser_feedback.setText(f"Running visible {prov.title()} thumbnail test…")
        self.lbl_browser_feedback.setStyleSheet("")
        self._test_worker = _TestThumbnailWorker(
            prov,
            show_browser=bool(self.win.chk_show_browser.isChecked()),
            parent=self,
        )
        self._test_worker.progress.connect(self._on_test_progress)
        self._test_worker.login_needed.connect(self._on_test_login_needed)
        self._test_worker.finished_ok.connect(self._on_test_ok)
        self._test_worker.failed.connect(self._on_test_fail)
        self._test_worker.start()

    def _on_test_progress(self, msg: str) -> None:
        self.set_live_step(msg)
        self.lbl_browser_feedback.setText(msg)

    def _on_test_login_needed(self, prov: str) -> None:
        self.refresh_session_badges()
        ans = QMessageBox.information(
            self,
            f"{prov.title()} Sign-In Required",
            f"Please sign in to {prov.title()} in the open Chrome/Edge window, then click OK to continue.",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Ok,
        )
        if self._test_worker is not None:
            self._test_worker.respond_login_prompt(ans == QMessageBox.StandardButton.Ok)

    def _on_test_ok(self, prov: str, out_path: str) -> None:
        self.btn_test_thumbnail.setEnabled(True)
        self.btn_test_thumbnail.setText("Test Thumbnail")
        self.refresh_session_badges()
        self.lbl_browser_feedback.setText(f"Saved test thumbnail ({prov.title()}): {Path(out_path).name}")
        self.lbl_browser_feedback.setStyleSheet(f"font-size: 11px; color: {Tokens.success};")
        QMessageBox.information(
            self,
            "Test Thumbnail Ready",
            f"{prov.title()} generated and saved a test thumbnail:\n{out_path}",
        )

    def _on_test_fail(self, _prov: str, err: str) -> None:
        self.btn_test_thumbnail.setEnabled(True)
        self.btn_test_thumbnail.setText("Test Thumbnail")
        self.refresh_session_badges()
        self.lbl_browser_feedback.setText(err)
        self.lbl_browser_feedback.setStyleSheet(f"font-size: 11px; color: {Tokens.warning};")
        QMessageBox.warning(self, "Test Thumbnail Notice", err)

    def _on_mode_toggled(self) -> None:
        mode = self.current_mode()
        self.panel_browser.setEnabled(mode == "browser")
        self.panel_api.setEnabled(mode == "api")
        self.panel_local.setEnabled(mode == "local")
        self._persist()

    def _on_api_provider_changed(self, _idx: int = 0, *, save: bool = True) -> None:
        prov = self.current_api_provider()
        needs_key = prov in IMAGE_API_PROVIDERS
        self._api_key_row.setVisible(needs_key)
        if needs_key:
            self.txt_image_api_key.setPlaceholderText(IMAGE_API_PROVIDERS[prov]["placeholder"])
            self.txt_image_api_key.setText(get_image_api_key(prov))
        if save:
            self._persist()

    def _save_image_key(self) -> None:
        prov = self.current_api_provider()
        if prov not in IMAGE_API_PROVIDERS:
            return
        key = self.txt_image_api_key.text().strip()
        save_image_api_key(prov, key)
        self._persist()
        QMessageBox.information(
            self,
            "Key Saved",
            f"Encrypted {IMAGE_API_PROVIDERS[prov]['label']} key saved securely on this PC.",
        )

    def _persist(self, *_args) -> None:
        save_user_settings(
            thumbnail_mode=self.current_mode(),
            thumbnail_browser_provider=self.current_browser_provider(),
            thumbnail_headless=not bool(self.win.chk_show_browser.isChecked()),
            thumbnail_api_provider=self.current_api_provider(),
            thumbnail_local_backend=self.current_local_backend(),
        )
        if self.win is not None:
            if hasattr(self.win, "_update_character_ui"):
                self.win._update_character_ui()
            if hasattr(self.win, "_refresh_queue_cost_estimate"):
                self.win._refresh_queue_cost_estimate()

    def set_live_step(self, message: str) -> None:
        """Highlight live 4-step badge progress from [STEP:N/4] log lines."""
        active_idx = 0
        for n in (1, 2, 3, 4):
            if f"[STEP:{n}/4]" in str(message or ""):
                active_idx = n
                break
        if active_idx == 0:
            return
        for lbl in self._step_labels:
            idx = int(lbl.property("step_idx") or 0)
            if idx < active_idx:
                lbl.setStyleSheet(f"font-size: 11px; color: {Tokens.success}; font-weight: 600; padding: 2px 6px;")
            elif idx == active_idx:
                lbl.setStyleSheet(f"font-size: 11px; color: {Tokens.accent}; font-weight: 700; padding: 2px 6px;")
            else:
                lbl.setStyleSheet("font-size: 11px; color: #8e8e8e; padding: 2px 6px;")

    def shutdown_workers(self) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            self._test_worker.respond_login_prompt(False)
            self._test_worker.wait(2000)
        if self._verify_worker is not None and self._verify_worker.isRunning():
            self._verify_worker.wait(2000)
