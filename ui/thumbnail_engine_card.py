"""Transparent 3-Mode Thumbnail Engine selector card for Settings -> AI && Connections."""

from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt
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
from core.user_settings import load_user_settings, save_user_settings
from ui.theme import Tokens


class ThumbnailEngineCard(QGroupBox):
    """3 clear choices: Visible Browser · Fast Image API · Local Image Engine."""

    def __init__(self, win: Any, parent: Optional[QWidget] = None):
        super().__init__("Thumbnail Engine (3 Transparent Modes)", parent)
        self.win = win
        settings = load_user_settings()
        current_mode = str(settings.get("thumbnail_mode") or "browser").lower()

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        # ── Mode 1: Visible Browser Automation (Free) ────────────
        self.radio_browser = QRadioButton("1. Visible Browser Automation (Free — Gemini / ChatGPT)")
        self.radio_browser.setStyleSheet("font-weight: 700;")
        lay.addWidget(self.radio_browser)

        self.panel_browser = QFrame()
        self.panel_browser.setObjectName("panelCard")
        blay = QVBoxLayout(self.panel_browser)
        blay.setContentsMargins(12, 10, 12, 10)
        blay.setSpacing(8)

        bdesc = QLabel(
            "Opens your installed Chrome or Edge visibly so you can watch TubeDesk attach your avatar, "
            "send the prompt, and save the thumbnail straight into your video folder."
        )
        bdesc.setObjectName("statusLabel")
        bdesc.setWordWrap(True)
        blay.addWidget(bdesc)

        brow = QHBoxLayout()
        win.thumb_engine_combo = QComboBox()
        win.thumb_engine_combo.addItem("Google Gemini (Imagen + avatar)", "gemini")
        win.thumb_engine_combo.addItem("ChatGPT (DALL-E + avatar)", "chatgpt")
        b_prov = str(settings.get("thumbnail_browser_provider") or "gemini").lower()
        win.thumb_engine_combo.setCurrentIndex(max(0, win.thumb_engine_combo.findData(b_prov)))
        win.thumb_engine_combo.currentIndexChanged.connect(self._persist)
        brow.addWidget(win.thumb_engine_combo, 1)

        win.chk_show_browser = QCheckBox("Show live browser window while generating")
        win.chk_show_browser.setChecked(not bool(settings.get("thumbnail_headless", False)))
        win.chk_show_browser.toggled.connect(self._persist)
        brow.addWidget(win.chk_show_browser)
        blay.addLayout(brow)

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
        win.btn_login_gemini = QPushButton("Login Gemini")
        win.btn_login_gemini.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_login_gemini.clicked.connect(win._launch_gemini_login)
        win.btn_login_chatgpt = QPushButton("Login ChatGPT")
        win.btn_login_chatgpt.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_login_chatgpt.clicked.connect(win._launch_chatgpt_login)
        win.btn_settings_ctr_preview = QPushButton("CTR Preview")
        win.btn_settings_ctr_preview.setObjectName("actionBtn")
        win.btn_settings_ctr_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_settings_ctr_preview.clicked.connect(win._open_ctr_preview)
        tbtns.addWidget(win.btn_login_gemini)
        tbtns.addWidget(win.btn_login_chatgpt)
        tbtns.addWidget(win.btn_settings_ctr_preview)
        tbtns.addStretch(1)
        blay.addLayout(tbtns)
        lay.addWidget(self.panel_browser)

        # ── Mode 2: Fast Image API ───────────────────────────────
        self.radio_api = QRadioButton("2. Fast Image API (TubeDesk Cloud or Your Own Key)")
        self.radio_api.setStyleSheet("font-weight: 700;")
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
