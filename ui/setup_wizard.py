"""First-run setup wizard. Closing with X leaves MainWindow running."""

from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import EXECUTION_MODE_CLOUD, EXECUTION_MODE_LOCAL
from core.model_manager import (
    ModelDownloadWorker,
    apply_recommended_settings,
    ensure_disk_space,
    local_model_ready,
    model_is_installed,
)
from core.user_settings import save_user_settings
from ui.hw_scan import HardwareScanWorker


class SetupWizard(QDialog):
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_titlebar(self, self._dialog_theme != "light")
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("TubeDesk — First-run setup")
        self.setModal(True)
        self.resize(560, 420)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, True)
        self._specs: dict = {}
        self._scan: Optional[HardwareScanWorker] = None
        self._dl: Optional[ModelDownloadWorker] = None
        self._completed = False
        from ui.theme import apply_windows_titlebar, style_dialog

        self._dialog_theme = style_dialog(self, parent)
        self._apply_titlebar = apply_windows_titlebar

        root = QVBoxLayout(self)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self.stack.addWidget(self._page_welcome())
        self.stack.addWidget(self._page_channel_dna())
        self.stack.addWidget(self._page_hardware())
        self.stack.addWidget(self._page_mode())
        self.stack.addWidget(self._page_model())
        self.stack.addWidget(self._page_done())

        nav = QHBoxLayout()
        self.btn_back = QPushButton("Back")
        self.btn_back.clicked.connect(self._back)
        self.btn_next = QPushButton("Next")
        self.btn_next.setObjectName("primaryButton")
        self.btn_next.clicked.connect(self._next)
        self.btn_skip = QPushButton("Skip for now")
        self.btn_skip.clicked.connect(self._skip)
        nav.addWidget(self.btn_back)
        nav.addStretch(1)
        nav.addWidget(self.btn_skip)
        nav.addWidget(self.btn_next)
        root.addLayout(nav)
        self._sync_nav()

    def _page_welcome(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        title = QLabel("Welcome to TubeDesk")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        body = QLabel(
            "This short setup scans your PC, recommends a local Whisper profile, "
            "and can download a model into data/models/. You can re-run this wizard "
            "anytime from Settings."
        )
        body.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(body)
        layout.addStretch(1)
        return page

    def _page_channel_dna(self) -> QWidget:
        from core.channel_dna import DEFAULT_LANGUAGES, DEFAULT_VOICE_TONES

        page = QWidget()
        layout = QVBoxLayout(page)
        title = QLabel("Personalize your channel (optional)")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(title)
        sub = QLabel("Set this once so every AI title, description, and tag matches your voice. You can edit anytime in Settings → Channel DNA.")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        layout.addWidget(QLabel("Channel name"))
        self.txt_dna_name = QLineEdit()
        self.txt_dna_name.setPlaceholderText("e.g. PixelCraft Studio")
        layout.addWidget(self.txt_dna_name)

        layout.addWidget(QLabel("Niche / topic"))
        self.txt_dna_niche = QLineEdit()
        self.txt_dna_niche.setPlaceholderText("e.g. Tech Reviews, Gaming, Cooking, Tutorials")
        layout.addWidget(self.txt_dna_niche)

        row = QHBoxLayout()
        col_l = QVBoxLayout()
        col_l.addWidget(QLabel("Primary language"))
        self.combo_dna_lang = QComboBox()
        self.combo_dna_lang.setEditable(True)
        self.combo_dna_lang.addItems(DEFAULT_LANGUAGES)
        self.combo_dna_lang.currentTextChanged.connect(self._update_dna_lang_hint)
        col_l.addWidget(self.combo_dna_lang)
        row.addLayout(col_l)

        col_t = QVBoxLayout()
        col_t.addWidget(QLabel("Voice / tone"))
        self.combo_dna_tone = QComboBox()
        self.combo_dna_tone.addItems(DEFAULT_VOICE_TONES)
        col_t.addWidget(self.combo_dna_tone)
        row.addLayout(col_t)
        layout.addLayout(row)

        self.lbl_dna_lang_hint = QLabel("")
        self.lbl_dna_lang_hint.setWordWrap(True)
        self.lbl_dna_lang_hint.setStyleSheet("font-size: 11px; color: #8e8e8e;")
        layout.addWidget(self.lbl_dna_lang_hint)
        self._update_dna_lang_hint()
        layout.addStretch(1)
        return page

    def _page_hardware(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Hardware scan"))
        self.lbl_scan = QLabel("Starting scan…")
        self.lbl_scan.setWordWrap(True)
        layout.addWidget(self.lbl_scan)
        self.lbl_recommend = QLabel("")
        self.lbl_recommend.setWordWrap(True)
        layout.addWidget(self.lbl_recommend)
        layout.addStretch(1)
        return page

    def _page_mode(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("How should TubeDesk run?"))
        self.radio_local = QRadioButton("Your Own Free AI Key (Local Whisper)")
        self.radio_cloud = QRadioButton("TubeDesk Cloud (Zero Setup — 100 Free Trial Credits)")
        self.radio_local.setChecked(True)
        group = QButtonGroup(page)
        group.addButton(self.radio_local)
        group.addButton(self.radio_cloud)
        layout.addWidget(self.radio_local)
        layout.addWidget(self.radio_cloud)
        self.lbl_mode_hint = QLabel("")
        self.lbl_mode_hint.setWordWrap(True)
        layout.addWidget(self.lbl_mode_hint)
        layout.addStretch(1)
        return page

    def _page_model(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.lbl_model = QLabel("Recommended model")
        self.lbl_model.setWordWrap(True)
        layout.addWidget(self.lbl_model)
        self.dl_progress = QProgressBar()
        self.dl_progress.setRange(0, 100)
        layout.addWidget(self.dl_progress)
        self.lbl_dl = QLabel("Idle")
        self.lbl_dl.setWordWrap(True)
        layout.addWidget(self.lbl_dl)
        row = QHBoxLayout()
        self.btn_dl = QPushButton("Download recommended model")
        self.btn_dl.setObjectName("primaryBtn")
        self.btn_dl.clicked.connect(self._start_download)
        self.btn_dl_cancel = QPushButton("Cancel download")
        self.btn_dl_cancel.setEnabled(False)
        self.btn_dl_cancel.clicked.connect(self._cancel_download)
        row.addWidget(self.btn_dl)
        row.addWidget(self.btn_dl_cancel)
        layout.addLayout(row)
        layout.addStretch(1)
        return page

    def _page_done(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Setup complete"))
        self.lbl_done = QLabel("TubeDesk is ready. You can change these choices later in Settings.")
        self.lbl_done.setWordWrap(True)
        layout.addWidget(self.lbl_done)
        layout.addStretch(1)
        return page

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.stack.currentIndex() == 0:
            self._start_scan()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._dl and self._dl.isRunning():
            self._dl.cancel()
            self._dl.wait(1500)
        if self._scan is not None and self._scan.isRunning():
            self._scan.wait(3000)
        event.accept()

    def reject(self) -> None:
        # Window X / Esc: close wizard only. Parent MainWindow stays alive.
        self.close()

    def _start_scan(self) -> None:
        if self._scan and self._scan.isRunning():
            return
        self.lbl_scan.setText("Scanning CPU, RAM, GPU, disk, and ffmpeg…")
        self._scan = HardwareScanWorker(force=True, parent=self)
        self._scan.finished_ok.connect(self._on_scan)
        self._scan.failed.connect(lambda err: self.lbl_scan.setText(f"Scan failed: {err}"))
        self._scan.start()

    def _update_dna_lang_hint(self, *_args) -> None:
        if not hasattr(self, "lbl_dna_lang_hint"):
            return
        from core.language_support import evaluate_whisper_compatibility

        lang = self.combo_dna_lang.currentText().strip() or "Auto-Detect"
        rec = (self._specs or {}).get("recommendation") or {}
        model = str(rec.get("whisper_model") or "medium")
        info = evaluate_whisper_compatibility(lang, model)
        self.lbl_dna_lang_hint.setText(f"Language tip: {info['message']}")

    def _on_scan(self, specs: dict) -> None:
        self._specs = specs
        rec = specs.get("recommendation") or {}
        self.lbl_scan.setText(
            f"CPU: {specs.get('cpu_name')}  ·  {specs.get('cpu_physical_cores')} cores\n"
            f"RAM: {specs.get('ram_total_gb')} GB  ·  Disk free: {specs.get('disk_free_gb')} GB\n"
            f"GPU: {specs.get('gpu_name') or 'None'}  ·  VRAM: {specs.get('vram_total_gb')} GB\n"
            f"CUDA for Whisper: {'yes' if specs.get('cuda_usable') else 'no'}  ·  "
            f"ffmpeg: {'ready' if specs.get('ffmpeg_ready') else 'missing'}"
        )
        self.lbl_recommend.setText(rec.get("chip") or rec.get("reason") or "")
        if rec.get("suggest_cloud"):
            self.radio_cloud.setChecked(True)
            self.lbl_mode_hint.setText(rec.get("reason") or "")
        else:
            self.radio_local.setChecked(True)
            self.lbl_mode_hint.setText(rec.get("reason") or "This PC can run local Whisper.")
        model = rec.get("whisper_model") or "small"
        installed = model_is_installed(model)
        speed_label = "GPU (Fast)" if rec.get("device") == "cuda" else "CPU (Compatible)"
        if installed:
            self.lbl_model.setText(
                f"Recommended local model: {model}  ·  {speed_label}"
            )
            self.lbl_dl.setText("✓ Ready on this PC — no download needed")
            self.lbl_dl.setStyleSheet("color: #2d9d78; font-weight: 600;")
            self.dl_progress.setValue(100)
            self.btn_dl.setEnabled(False)
            self.btn_dl.setVisible(False)
        else:
            self.lbl_model.setText(
                f"Recommended local model: {model} (not downloaded yet)  ·  {speed_label}"
            )
            self.lbl_dl.setText("Ready to download when you click below.")
            self.lbl_dl.setStyleSheet("")
            self.dl_progress.setValue(0)
            self.btn_dl.setEnabled(True)
            self.btn_dl.setVisible(True)
        self._update_dna_lang_hint()

    def _sync_nav(self) -> None:
        idx = self.stack.currentIndex()
        self.btn_back.setEnabled(idx > 0 and not (self._dl and self._dl.isRunning()))
        last = idx >= self.stack.count() - 1
        self.btn_next.setText("Finish" if last else "Next")

    def _back(self) -> None:
        idx = self.stack.currentIndex()
        if idx <= 0:
            return
        if idx == 5 and self.radio_cloud.isChecked():
            self.stack.setCurrentIndex(3)
        else:
            self.stack.setCurrentIndex(idx - 1)
        self._sync_nav()

    def _next(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 0:
            self.stack.setCurrentIndex(1)
        elif idx == 1:
            self.stack.setCurrentIndex(2)
            self._start_scan()
        elif idx == 2:
            self.stack.setCurrentIndex(3)
        elif idx == 3:
            if self.radio_cloud.isChecked():
                self.stack.setCurrentIndex(5)
            else:
                self.stack.setCurrentIndex(4)
        elif idx == 4:
            self.stack.setCurrentIndex(5)
        else:
            self._finish()
            return
        self._sync_nav()

    def _skip(self) -> None:
        save_user_settings(onboarding_completed=True)
        self._completed = True
        self.accept()

    def _finish(self) -> None:
        from core.channel_dna import save_channel_dna

        name = self.txt_dna_name.text().strip() if hasattr(self, "txt_dna_name") else ""
        niche = self.txt_dna_niche.text().strip() if hasattr(self, "txt_dna_niche") else ""
        if name or niche:
            save_channel_dna(
                {
                    "channel_name": name,
                    "niche": niche,
                    "primary_language": self.combo_dna_lang.currentText(),
                    "voice_tone": self.combo_dna_tone.currentText(),
                }
            )
        rec = (self._specs or {}).get("recommendation") or {}
        if self.radio_cloud.isChecked():
            save_user_settings(
                execution_mode=EXECUTION_MODE_CLOUD,
                onboarding_completed=True,
            )
        else:
            if rec:
                apply_recommended_settings(self._specs)
            save_user_settings(
                execution_mode=EXECUTION_MODE_LOCAL,
                onboarding_completed=True,
            )
        self._completed = True
        parent = self.parent()
        if parent is not None and hasattr(parent, "_apply_saved_whisper_settings"):
            parent._apply_saved_whisper_settings()
        if parent is not None and hasattr(parent, "_reload_execution_mode_ui"):
            parent._reload_execution_mode_ui()
        if parent is not None and hasattr(parent, "channel_dna_widget"):
            parent.channel_dna_widget.reload_from_workspace()
        self.accept()

    def _start_download(self) -> None:
        rec = (self._specs or {}).get("recommendation") or {}
        model = rec.get("whisper_model") or "small"
        if local_model_ready(model) or model_is_installed(model):
            self.lbl_dl.setText(f"{model} is already available.")
            self.dl_progress.setValue(100)
            return
        try:
            ensure_disk_space(model)
        except Exception as e:
            QMessageBox.warning(self, "Not enough disk space", str(e))
            return
        self.btn_dl.setEnabled(False)
        self.btn_dl_cancel.setEnabled(True)
        self._dl = ModelDownloadWorker(model, parent=self)
        self._dl.progress.connect(self._on_dl_progress)
        self._dl.finished_ok.connect(self._on_dl_ok)
        self._dl.failed.connect(self._on_dl_fail)
        self._dl.cancelled.connect(self._on_dl_cancel)
        self._dl.start()

    def _cancel_download(self) -> None:
        if self._dl and self._dl.isRunning():
            self.lbl_dl.setText("Cancelling…")
            self._dl.cancel()

    def _on_dl_progress(self, pct, done_mb, total_mb, speed, eta, filename) -> None:
        self.dl_progress.setValue(int(pct))
        self.lbl_dl.setText(
            f"{filename}  ·  {done_mb:.1f}/{total_mb:.1f} MB  ·  {speed:.2f} MB/s"
        )

    def _on_dl_ok(self, model_id: str) -> None:
        self.btn_dl.setEnabled(True)
        self.btn_dl_cancel.setEnabled(False)
        self.dl_progress.setValue(100)
        self.lbl_dl.setText(f"{model_id} downloaded.")

    def _on_dl_fail(self, err: str) -> None:
        self.btn_dl.setEnabled(True)
        self.btn_dl_cancel.setEnabled(False)
        self.lbl_dl.setText(err)
        QMessageBox.warning(self, "Download failed", err)

    def _on_dl_cancel(self) -> None:
        self.btn_dl.setEnabled(True)
        self.btn_dl_cancel.setEnabled(False)
        self.dl_progress.setValue(0)
        self.lbl_dl.setText("Download cancelled.")


def open_setup_wizard(parent: Any) -> None:
    dlg = SetupWizard(parent)
    dlg.exec()
    if parent is not None and hasattr(parent, "_apply_saved_whisper_settings"):
        parent._apply_saved_whisper_settings()
