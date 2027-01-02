"""Dedicated Models Hub workspace — Local AI Engines, Ollama Control Center & Whisper."""

from __future__ import annotations

import webbrowser
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QSize, QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.ai_gate import save_ollama_selection
from core.ollama_client import (
    CURATED_OLLAMA_MODELS,
    OLLAMA_DOWNLOAD_URL,
    delete_model,
    hardware_fit_badge,
    is_running as ollama_is_running,
    list_installed_models,
    list_running_models,
    pull_model,
    start_ollama,
    stop_ollama,
    unload_all_models,
    unload_model,
    warm_up_model,
)
from core.runtime_models import list_loaded_whisper_models, unload_whisper_model
from core.system_detector import CHROME_DOWNLOAD_URL, COMFYUI_GUIDE_URL, detect_system_dependencies
from ui.icons import svg_icon, svg_pixmap, theme_palette
from ui.model_manager_widget import ModelManagerWidget
from ui.theme import Tokens


class _SystemDetectWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def run(self) -> None:
        try:
            deps = detect_system_dependencies(include_hardware=True)
            running, _ = ollama_is_running(timeout=0.6)
            installed = list_installed_models(timeout=1.5) if running else []
            live = list_running_models(timeout=1.2) if running else []
            self.finished_ok.emit(
                {
                    "deps": deps,
                    "ollama_running": running,
                    "ollama_installed": installed,
                    "ollama_live": live,
                }
            )
        except Exception as exc:
            self.failed.emit(str(exc))


class _OllamaActionWorker(QThread):
    finished_ok = pyqtSignal(str, str)  # action, message
    failed = pyqtSignal(str, str)

    def __init__(self, action: str, model: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.action = action
        self.model = model

    def run(self) -> None:
        try:
            if self.action == "start":
                ok, msg = start_ollama()
            elif self.action == "stop":
                ok, msg = stop_ollama()
            elif self.action == "warm_up":
                ok, msg = warm_up_model(self.model)
            elif self.action == "unload_ollama":
                ok, msg = unload_model(self.model)
            elif self.action == "unload_whisper":
                count = unload_whisper_model(self.model or None)
                ok, msg = True, f"Unloaded {count} Whisper model(s) from memory."
            elif self.action == "stop_all":
                o_cnt = unload_all_models()
                w_cnt = unload_whisper_model(None)
                ok, msg = True, f"Stopped {o_cnt} Ollama and {w_cnt} Whisper model(s). VRAM freed."
            elif self.action == "delete":
                ok, msg = delete_model(self.model)
            else:
                ok, msg = False, f"Unknown action: {self.action}"
            if ok:
                self.finished_ok.emit(self.action, msg)
            else:
                self.failed.emit(self.action, msg)
        except Exception as exc:
            self.failed.emit(self.action, str(exc))


class _OllamaPullWorker(QThread):
    progress = pyqtSignal(int, str)
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, model: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.model = model
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        ok, msg = pull_model(
            self.model,
            progress_cb=lambda pct, text: self.progress.emit(int(pct), str(text)),
            check_cancel=lambda: self._cancel,
        )
        if ok:
            self.finished_ok.emit(msg)
        else:
            self.failed.emit(msg)


class ModelsHubView(QWidget):
    """Unified Local AI Hub: System Check, Live VRAM/Models, Ollama 8B+ & Whisper."""

    def __init__(self, win: Any, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("workspaceChrome")
        self._detect_worker: Optional[_SystemDetectWorker] = None
        self._action_worker: Optional[_OllamaActionWorker] = None
        self._pull_worker: Optional[_OllamaPullWorker] = None
        self._deps: Dict[str, Any] = {}
        self._ollama_installed: List[Dict[str, Any]] = []
        self._ollama_live: List[Dict[str, Any]] = []
        self._ollama_running = False
        self._vram_total_gb = 0.0
        self._ram_total_gb = 0.0
        self._processing_locked = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 16, 20, 24)
        layout.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        hdr_icon = QLabel()
        hdr_icon.setPixmap(svg_pixmap("models", Tokens.accent, 24))
        hdr.addWidget(hdr_icon)
        title = QLabel("Local AI Hub & System Engines")
        title.setStyleSheet("font-size: 18px; font-weight: 700;")
        hdr.addWidget(title)
        hdr.addStretch(1)
        self.btn_rescan = QPushButton("Re-scan System")
        self.btn_rescan.setObjectName("actionBtn")
        self.btn_rescan.setIcon(svg_icon("refresh", Tokens.accent, 14))
        self.btn_rescan.setIconSize(QSize(14, 14))
        self.btn_rescan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rescan.clicked.connect(self.refresh_all)
        hdr.addWidget(self.btn_rescan)
        layout.addLayout(hdr)

        sub = QLabel(
            "Manage local AI engines without bloating the installer. "
            "All local endpoints run strictly on 127.0.0.1 — 100% private and free."
        )
        sub.setObjectName("statusLabel")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        self.lbl_models_lock_banner = QLabel(
            "🔒 Processing in progress — settings and model changes are paused "
            "until the current queue finishes or you click Cancel."
        )
        self.lbl_models_lock_banner.setObjectName("processingLockBanner")
        self.lbl_models_lock_banner.setWordWrap(True)
        self.lbl_models_lock_banner.setStyleSheet(
            "padding: 9px 12px; border: 1px solid #d97706; border-radius: 6px; "
            "background-color: rgba(245, 158, 11, 0.14); color: #f59e0b; font-weight: 600;"
        )
        self.lbl_models_lock_banner.setVisible(False)
        layout.addWidget(self.lbl_models_lock_banner)

        layout.addWidget(self._build_storage_card())
        layout.addWidget(self._build_system_card())
        layout.addWidget(self._build_live_card())
        layout.addWidget(self._build_ollama_card())
        layout.addWidget(self._build_whisper_card())
        layout.addStretch(1)

        scroll.setWidget(container)
        outer.addWidget(scroll)

        self._populate_ollama_table()
        self._populate_running_table()

    # ── Model Storage Location Bar ───────────────────────────────
    def _build_storage_card(self) -> QGroupBox:
        box = QGroupBox("Model Storage Location")
        lay = QHBoxLayout(box)
        lay.setSpacing(10)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.lbl_models_dir_path = QLabel("")
        self.lbl_models_dir_path.setStyleSheet("font-weight: 600;")
        self.lbl_models_dir_path.setWordWrap(True)
        col.addWidget(self.lbl_models_dir_path)
        self.lbl_models_dir_free = QLabel("")
        self.lbl_models_dir_free.setObjectName("statusLabel")
        col.addWidget(self.lbl_models_dir_free)
        lay.addLayout(col, 1)

        self.btn_change_models_dir = QPushButton("Change Folder...")
        self.btn_change_models_dir.setObjectName("actionBtn")
        self.btn_change_models_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_change_models_dir.clicked.connect(self._choose_models_dir)
        lay.addWidget(self.btn_change_models_dir)

        self.btn_open_models_dir = QPushButton("Open Folder")
        self.btn_open_models_dir.setObjectName("ghostBtn")
        self.btn_open_models_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_models_dir.clicked.connect(self._open_models_dir)
        lay.addWidget(self.btn_open_models_dir)

        self.btn_reset_models_dir = QPushButton("Reset Default")
        self.btn_reset_models_dir.setObjectName("ghostBtn")
        self.btn_reset_models_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_models_dir.clicked.connect(self._reset_models_dir)
        lay.addWidget(self.btn_reset_models_dir)

        self._refresh_storage_bar()
        return box

    def _refresh_storage_bar(self) -> None:
        from pathlib import Path
        from core.hardware_profiler import disk_free_bytes
        from core.model_manager import get_models_dir
        from core.user_settings import load_user_settings

        cur = get_models_dir()
        is_custom = bool(str(load_user_settings().get("models_dir") or "").strip())
        self.lbl_models_dir_path.setText(str(cur) + ("  (Custom)" if is_custom else "  (Default)"))
        try:
            probe = cur if cur.exists() else cur.parent
            free_gb = disk_free_bytes(Path(probe)) / (1024 ** 3)
            self.lbl_models_dir_free.setText(f"{free_gb:.1f} GB free on this drive")
        except Exception:
            self.lbl_models_dir_free.setText("Disk free space unavailable")
        self.btn_reset_models_dir.setEnabled(is_custom and not self._processing_locked)
        self.btn_change_models_dir.setEnabled(not self._processing_locked)

    def set_processing_lock(self, locked: bool) -> None:
        self._processing_locked = bool(locked)
        self.lbl_models_lock_banner.setVisible(self._processing_locked)
        self.btn_change_models_dir.setEnabled(not self._processing_locked)
        if self._processing_locked:
            self.btn_reset_models_dir.setEnabled(False)
            for attr in (
                "btn_pull_ollama",
                "btn_use_ollama",
                "btn_warm_ollama",
                "btn_delete_ollama",
                "btn_use_custom_ollama",
                "combo_custom_ollama",
                "btn_stop_selected",
                "btn_stop_all",
            ):
                w = getattr(self, attr, None)
                if w is not None:
                    w.setEnabled(False)
            ollama_row = self._dep_rows.get("ollama") if hasattr(self, "_dep_rows") else None
            if ollama_row and ollama_row.get("btn") is not None:
                ollama_row["btn"].setEnabled(False)
        else:
            self._refresh_storage_bar()
            for attr in (
                "btn_use_custom_ollama",
                "combo_custom_ollama",
                "btn_stop_selected",
                "btn_stop_all",
            ):
                w = getattr(self, attr, None)
                if w is not None:
                    w.setEnabled(True)
            ollama_row = self._dep_rows.get("ollama") if hasattr(self, "_dep_rows") else None
            if ollama_row and ollama_row.get("btn") is not None:
                ollama_row["btn"].setEnabled(True)
            self._sync_ollama_row_buttons()
            self._paint_dependencies()
        if hasattr(self, "model_manager"):
            self.model_manager.set_processing_lock(self._processing_locked)

    def _choose_models_dir(self) -> None:
        from core.model_manager import get_models_dir, set_custom_models_dir

        start_dir = str(get_models_dir())
        picked = QFileDialog.getExistingDirectory(self, "Choose Whisper Models Folder", start_dir)
        if not picked:
            return
        try:
            target = set_custom_models_dir(picked)
        except Exception as exc:
            from ui.error_dialog import show_human_error

            show_human_error(self, exc, context="models_folder")
            return
        self._refresh_storage_bar()
        self.model_manager.refresh_table()
        if hasattr(self.win, "_refresh_pipeline_strips"):
            self.win._refresh_pipeline_strips()
        if hasattr(self.win, "_log"):
            self.win._log(f"Whisper model storage moved to: {target}", "info")

    def _open_models_dir(self) -> None:
        from core.model_manager import get_models_dir
        from core.win_process import open_local_path

        folder = get_models_dir()
        folder.mkdir(parents=True, exist_ok=True)
        open_local_path(folder)

    def _reset_models_dir(self) -> None:
        from core.model_manager import reset_models_dir

        reset_models_dir()
        self._refresh_storage_bar()
        self.model_manager.refresh_table()
        if hasattr(self.win, "_refresh_pipeline_strips"):
            self.win._refresh_pipeline_strips()

    # ── Card A: System & Dependency Check ────────────────────────
    def _build_system_card(self) -> QGroupBox:
        box = QGroupBox("A. System && Dependency Check")
        lay = QVBoxLayout(box)
        lay.setSpacing(8)

        self._dep_rows: Dict[str, Dict[str, Any]] = {}

        def _row(key: str, label_text: str, action_text: str = "", on_click=None) -> None:
            row = QHBoxLayout()
            row.setSpacing(10)
            name_lbl = QLabel(label_text)
            name_lbl.setMinimumWidth(210)
            name_lbl.setStyleSheet("font-weight: 600;")
            row.addWidget(name_lbl)

            status_lbl = QLabel("Checking…")
            status_lbl.setMinimumWidth(110)
            status_lbl.setStyleSheet("font-weight: 600;")
            row.addWidget(status_lbl)

            detail_lbl = QLabel("—")
            detail_lbl.setObjectName("statusLabel")
            detail_lbl.setWordWrap(True)
            row.addWidget(detail_lbl, 1)

            btn = QPushButton(action_text or "Check")
            btn.setObjectName("ghostBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(136)
            if on_click:
                btn.clicked.connect(on_click)
            btn.setVisible(bool(action_text))
            row.addWidget(btn)

            lay.addLayout(row)
            self._dep_rows[key] = {"status": status_lbl, "detail": detail_lbl, "btn": btn}

        _row("ffmpeg", "FFmpeg (Media Engine)")
        _row("gpu", "GPU & CUDA")
        _row("ollama", "Ollama (Local LLM Engine)", "Download Ollama", self._on_ollama_dep_action)
        _row("browser", "Browser (Chrome / Edge)", "Download Chrome", self._on_browser_dep_action)
        _row("local_image", "Local Image Engine", "Setup Guide", lambda: webbrowser.open(COMFYUI_GUIDE_URL))
        return box

    # ── Card B: Live Running Models & VRAM/RAM ───────────────────
    def _build_live_card(self) -> QGroupBox:
        box = QGroupBox("B. Live Running Models && VRAM/RAM Control")
        lay = QVBoxLayout(box)
        lay.setSpacing(8)

        bars = QHBoxLayout()
        bars.setSpacing(14)

        vram_col = QVBoxLayout()
        self.lbl_vram_bar = QLabel("GPU VRAM: —")
        self.lbl_vram_bar.setObjectName("statusLabel")
        self.bar_vram = QProgressBar()
        self.bar_vram.setRange(0, 100)
        self.bar_vram.setValue(0)
        vram_col.addWidget(self.lbl_vram_bar)
        vram_col.addWidget(self.bar_vram)
        bars.addLayout(vram_col, 1)

        ram_col = QVBoxLayout()
        self.lbl_ram_bar = QLabel("System RAM: —")
        self.lbl_ram_bar.setObjectName("statusLabel")
        self.bar_ram = QProgressBar()
        self.bar_ram.setRange(0, 100)
        self.bar_ram.setValue(0)
        ram_col.addWidget(self.lbl_ram_bar)
        ram_col.addWidget(self.bar_ram)
        bars.addLayout(ram_col, 1)
        lay.addLayout(bars)

        self.tbl_running = QTableWidget(0, 4)
        self.tbl_running.setHorizontalHeaderLabels(["Model", "Engine", "Memory", "Action"])
        self.tbl_running.verticalHeader().setVisible(False)
        self.tbl_running.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_running.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_running.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_running.setMinimumHeight(110)
        self.tbl_running.setMaximumHeight(180)
        lay.addWidget(self.tbl_running)

        btn_row = QHBoxLayout()
        self.btn_stop_selected = QPushButton("Stop / Unload Selected")
        self.btn_stop_selected.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_selected.clicked.connect(self._unload_selected_running)
        btn_row.addWidget(self.btn_stop_selected)

        self.lbl_live_status = QLabel("No active local models loaded.")
        self.lbl_live_status.setObjectName("statusLabel")
        btn_row.addWidget(self.lbl_live_status, 1)

        self.btn_stop_all = QPushButton("Stop All Local Models")
        self.btn_stop_all.setObjectName("dangerBtn")
        self.btn_stop_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_all.clicked.connect(self._stop_all_models)
        btn_row.addWidget(self.btn_stop_all)
        lay.addLayout(btn_row)
        return box

    # ── Card C: Local AI Text Models (Ollama 8B+) ────────────────
    def _build_ollama_card(self) -> QGroupBox:
        box = QGroupBox("C. Local AI Text Models (Ollama 8B+)")
        lay = QVBoxLayout(box)
        lay.setSpacing(8)

        self.tbl_ollama = QTableWidget(0, 5)
        self.tbl_ollama.setHorizontalHeaderLabels(["Model", "Size", "Best For", "Hardware Fit", "Status"])
        self.tbl_ollama.verticalHeader().setVisible(False)
        self.tbl_ollama.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_ollama.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tbl_ollama.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_ollama.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_ollama.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_ollama.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_ollama.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_ollama.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_ollama.setMinimumHeight(160)
        self.tbl_ollama.itemSelectionChanged.connect(self._sync_ollama_row_buttons)
        lay.addWidget(self.tbl_ollama)

        self.lbl_ollama_lang_hint = QLabel("")
        self.lbl_ollama_lang_hint.setObjectName("statusLabel")
        self.lbl_ollama_lang_hint.setWordWrap(True)
        lay.addWidget(self.lbl_ollama_lang_hint)

        actions = QHBoxLayout()
        self.btn_pull_ollama = QPushButton("Download Model")
        self.btn_pull_ollama.setObjectName("primaryBtn")
        self.btn_pull_ollama.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pull_ollama.clicked.connect(self._pull_selected_ollama)
        actions.addWidget(self.btn_pull_ollama)

        self.btn_cancel_pull = QPushButton("Cancel")
        self.btn_cancel_pull.setEnabled(False)
        self.btn_cancel_pull.clicked.connect(self._cancel_pull)
        actions.addWidget(self.btn_cancel_pull)

        self.btn_use_ollama = QPushButton("Use as Active AI")
        self.btn_use_ollama.setObjectName("actionBtn")
        self.btn_use_ollama.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_use_ollama.clicked.connect(self._use_selected_ollama)
        actions.addWidget(self.btn_use_ollama)

        self.btn_warm_ollama = QPushButton("Start / Warm Up")
        self.btn_warm_ollama.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_warm_ollama.clicked.connect(self._warm_selected_ollama)
        actions.addWidget(self.btn_warm_ollama)

        self.btn_delete_ollama = QPushButton("Delete")
        self.btn_delete_ollama.setObjectName("dangerBtn")
        self.btn_delete_ollama.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete_ollama.clicked.connect(self._delete_selected_ollama)
        actions.addWidget(self.btn_delete_ollama)
        actions.addStretch(1)
        lay.addLayout(actions)

        custom_row = QHBoxLayout()
        custom_row.addWidget(QLabel("Custom pulled model:"))
        self.combo_custom_ollama = QComboBox()
        self.combo_custom_ollama.setEditable(True)
        self.combo_custom_ollama.setMinimumWidth(220)
        custom_row.addWidget(self.combo_custom_ollama, 1)
        self.btn_use_custom_ollama = QPushButton("Use Custom Model")
        self.btn_use_custom_ollama.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_use_custom_ollama.clicked.connect(self._use_custom_ollama)
        custom_row.addWidget(self.btn_use_custom_ollama)
        lay.addLayout(custom_row)

        self.bar_ollama_pull = QProgressBar()
        self.bar_ollama_pull.setRange(0, 100)
        self.bar_ollama_pull.setValue(0)
        lay.addWidget(self.bar_ollama_pull)
        self.lbl_ollama_status = QLabel("Idle — select a model to download or activate.")
        self.lbl_ollama_status.setObjectName("statusLabel")
        self.lbl_ollama_status.setWordWrap(True)
        lay.addWidget(self.lbl_ollama_status)
        return box

    # ── Card D: Local Audio Models (Whisper) ─────────────────────
    def _build_whisper_card(self) -> QGroupBox:
        box = QGroupBox("D. Local Audio Models (Whisper)")
        lay = QVBoxLayout(box)
        self.lbl_whisper_lang_hint = QLabel("")
        self.lbl_whisper_lang_hint.setObjectName("statusLabel")
        self.lbl_whisper_lang_hint.setWordWrap(True)
        lay.addWidget(self.lbl_whisper_lang_hint)
        self.model_manager = ModelManagerWidget(self.win)
        self.win.model_manager = self.model_manager
        self.model_manager.table.itemSelectionChanged.connect(self._update_whisper_lang_hint)
        lay.addWidget(self.model_manager)
        self._update_whisper_lang_hint()
        return box

    # ── Live updates & actions ───────────────────────────────────
    def update_system_stats(self, stats: dict) -> None:
        if not stats:
            return
        gpu = stats.get("gpu") or {}
        v_used = float(gpu.get("vram_used_gb") or 0.0)
        v_total = float(gpu.get("vram_total_gb") or 0.0)
        if gpu.get("available") and v_total > 0:
            self._vram_total_gb = v_total
            pct = min(100, int((v_used / v_total) * 100))
            self.bar_vram.setValue(pct)
            self.lbl_vram_bar.setText(f"GPU VRAM: {v_used:.1f} / {v_total:.1f} GB ({pct}%)")
        else:
            self.bar_vram.setValue(0)
            self.lbl_vram_bar.setText("GPU VRAM: CPU mode")

        r_used = float(stats.get("ram_used_gb") or (stats.get("ram") or {}).get("used_gb") or 0.0)
        r_total = float(stats.get("ram_total_gb") or (stats.get("ram") or {}).get("total_gb") or 0.0)
        if r_total > 0:
            self._ram_total_gb = r_total
            rpct = min(100, int((r_used / r_total) * 100))
            self.bar_ram.setValue(rpct)
            self.lbl_ram_bar.setText(f"System RAM: {r_used:.1f} / {r_total:.1f} GB ({rpct}%)")

    def refresh_all(self) -> None:
        if self._detect_worker and self._detect_worker.isRunning():
            return
        self.btn_rescan.setEnabled(False)
        self._detect_worker = _SystemDetectWorker(parent=self)
        self._detect_worker.finished_ok.connect(self._on_detect_ok)
        self._detect_worker.failed.connect(self._on_detect_fail)
        self._detect_worker.start()

    def _on_detect_ok(self, payload: dict) -> None:
        self.btn_rescan.setEnabled(True)
        self._deps = payload.get("deps") or {}
        self._ollama_running = bool(payload.get("ollama_running"))
        self._ollama_installed = list(payload.get("ollama_installed") or [])
        self._ollama_live = list(payload.get("ollama_live") or [])

        gpu = self._deps.get("gpu") or {}
        if gpu.get("vram_total_gb"):
            self._vram_total_gb = float(gpu["vram_total_gb"])
        if gpu.get("ram_total_gb"):
            self._ram_total_gb = float(gpu["ram_total_gb"])

        self._paint_dependencies()
        self._populate_ollama_table()
        self._populate_running_table()
        self._sync_custom_ollama_combo()

    def _on_detect_fail(self, err: str) -> None:
        self.btn_rescan.setEnabled(True)
        self.lbl_ollama_status.setText(f"System check notice: {err}")

    def _paint_dependencies(self) -> None:
        for key in ("ffmpeg", "gpu", "ollama", "browser", "local_image"):
            info = self._deps.get(key) or {}
            row = self._dep_rows.get(key)
            if not row:
                continue
            status = str(info.get("status") or "—")
            detail = str(info.get("detail") or "—")
            is_good = status in ("Ready", "Ready (GPU)", "Running")
            is_warn = status in ("Stopped", "Driver Missing", "CPU Mode")
            color = Tokens.success if is_good else (Tokens.warning if is_warn else "#8e8e8e")
            row["status"].setText(status)
            row["status"].setStyleSheet(f"font-weight: 600; color: {color};")
            row["detail"].setText(detail)

        ollama = self._deps.get("ollama") or {}
        obtn = self._dep_rows["ollama"]["btn"]
        if ollama.get("running"):
            obtn.setText("Stop Ollama")
            obtn.setVisible(True)
        elif ollama.get("installed"):
            obtn.setText("Start Ollama")
            obtn.setVisible(True)
        else:
            obtn.setText("Download Ollama")
            obtn.setVisible(True)

        # Honest two-part browser status & button label
        browser = self._deps.get("browser") or {}
        brow_row = self._dep_rows["browser"]
        try:
            from core.browser_session import get_session_status

            g = get_session_status("gemini")
            c = get_session_status("chatgpt")
            session_summary = f"Gemini: {g['label']} · ChatGPT: {c['label']}"
            both_base = str(browser.get("detail") or "")
            if browser.get("ready"):
                brow_row["detail"].setText(f"{both_base} — {session_summary}")
                brow_row["btn"].setText("Check / Sign In")
                if not g["signed_in"] and not c["signed_in"]:
                    brow_row["status"].setText("Sign-in Req.")
                    brow_row["status"].setStyleSheet(f"font-weight: 600; color: {Tokens.warning};")
            else:
                brow_row["btn"].setText("Download Chrome")
        except Exception:
            pass

    def _on_browser_dep_action(self) -> None:
        browser = self._deps.get("browser") or {}
        if browser.get("ready"):
            if hasattr(self.win, "_switch_workspace"):
                self.win._switch_workspace("settings")
            if hasattr(self.win, "settings_tabs"):
                self.win.settings_tabs.setCurrentIndex(1)
        else:
            webbrowser.open(CHROME_DOWNLOAD_URL)

    def _is_ollama_model_installed(self, name: str) -> bool:
        installed_names = {m.get("name", "") for m in self._ollama_installed}
        return name in installed_names

    def _sync_ollama_row_buttons(self) -> None:
        if self._processing_locked:
            for attr in ("btn_pull_ollama", "btn_use_ollama", "btn_warm_ollama", "btn_delete_ollama"):
                w = getattr(self, attr, None)
                if w is not None:
                    w.setEnabled(False)
            return
        name = self._selected_ollama_name()
        is_inst = self._is_ollama_model_installed(name)
        pulling = bool(self._pull_worker and self._pull_worker.isRunning())
        if hasattr(self, "btn_pull_ollama"):
            self.btn_pull_ollama.setEnabled(not is_inst and not pulling)
        if hasattr(self, "btn_use_ollama"):
            self.btn_use_ollama.setEnabled(is_inst)
        if hasattr(self, "btn_warm_ollama"):
            self.btn_warm_ollama.setEnabled(is_inst)
        if hasattr(self, "btn_delete_ollama"):
            self.btn_delete_ollama.setEnabled(is_inst)
        self._update_ollama_lang_hint(name)

    def _active_language_label(self) -> str:
        combo = getattr(self.win, "lang_combo", None)
        if combo is not None:
            return str(combo.currentText() or "Auto-Detect")
        from core.user_settings import load_user_settings

        return str(load_user_settings().get("whisper_language") or "Auto-Detect")

    def _update_ollama_lang_hint(self, model_name: Optional[str] = None) -> None:
        if not hasattr(self, "lbl_ollama_lang_hint"):
            return
        from core.language_support import evaluate_llm_compatibility

        lang = self._active_language_label()
        target = model_name or self._selected_ollama_name()
        info = evaluate_llm_compatibility(lang, target)
        self.lbl_ollama_lang_hint.setText(
            f"Language compatibility ({lang}) — {target}: {info['label']}. {info['message']}"
        )

    def _update_whisper_lang_hint(self) -> None:
        if not hasattr(self, "lbl_whisper_lang_hint") or not hasattr(self, "model_manager"):
            return
        from core.language_support import evaluate_whisper_compatibility

        lang = self._active_language_label()
        model_id = self.model_manager.selected_model_id()
        info = evaluate_whisper_compatibility(lang, model_id)
        self.lbl_whisper_lang_hint.setText(
            f"Language compatibility ({lang}) — {model_id}: {info['label']}. {info['message']}"
        )

    def _populate_ollama_table(self) -> None:
        installed_names = {m.get("name", "") for m in self._ollama_installed}
        self.tbl_ollama.setRowCount(len(CURATED_OLLAMA_MODELS))
        for row, entry in enumerate(CURATED_OLLAMA_MODELS):
            name = entry["name"]
            base_tag = name.split(":")[0]
            is_inst = name in installed_names or any(
                n.startswith(base_tag + ":") and n == name for n in installed_names
            )
            fit = hardware_fit_badge(entry["size_gb"], self._vram_total_gb, self._ram_total_gb)
            status = "Installed" if is_inst else "Not downloaded"
            vals = [name, f"{entry['size_gb']:.1f} GB", entry["best_for"], fit, status]
            for col, text in enumerate(vals):
                cell = QTableWidgetItem(text)
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, name)
                if col == 4 and is_inst:
                    cell.setForeground(Qt.GlobalColor.darkGreen)
                self.tbl_ollama.setItem(row, col, cell)
        if self.tbl_ollama.rowCount() and self.tbl_ollama.currentRow() < 0:
            self.tbl_ollama.selectRow(0)
        self._sync_ollama_row_buttons()

    def _sync_custom_ollama_combo(self) -> None:
        current = self.combo_custom_ollama.currentText().strip()
        self.combo_custom_ollama.clear()
        names = [m["name"] for m in self._ollama_installed if m.get("name")]
        for n in names:
            self.combo_custom_ollama.addItem(n)
        if current:
            self.combo_custom_ollama.setCurrentText(current)

    def _populate_running_table(self) -> None:
        rows: List[Dict[str, str]] = []
        for m in self._ollama_live:
            mem = f"{m.get('vram_gb', 0):.1f} GB VRAM" if m.get("vram_gb") else f"{m.get('size_gb', 0):.1f} GB RAM"
            rows.append({"name": m["name"], "engine": "Ollama", "memory": mem})
        for w in list_loaded_whisper_models():
            rows.append({"name": w["name"], "engine": "Whisper", "memory": f"{w.get('device', 'CPU')} loaded"})

        self.tbl_running.setRowCount(len(rows))
        for r, item in enumerate(rows):
            c0 = QTableWidgetItem(item["name"])
            c0.setData(Qt.ItemDataRole.UserRole, item)
            self.tbl_running.setItem(r, 0, c0)
            self.tbl_running.setItem(r, 1, QTableWidgetItem(item["engine"]))
            self.tbl_running.setItem(r, 2, QTableWidgetItem(item["memory"]))
            self.tbl_running.setItem(r, 3, QTableWidgetItem("Loaded"))
        self.lbl_live_status.setText(
            f"{len(rows)} active local model(s) loaded." if rows else "No active local models loaded."
        )

    def _selected_ollama_name(self) -> str:
        row = self.tbl_ollama.currentRow()
        if row < 0:
            return CURATED_OLLAMA_MODELS[0]["name"]
        cell = self.tbl_ollama.item(row, 0)
        return str(cell.data(Qt.ItemDataRole.UserRole) if cell else CURATED_OLLAMA_MODELS[0]["name"])

    def _on_ollama_dep_action(self) -> None:
        ollama = self._deps.get("ollama") or {}
        if ollama.get("running"):
            self._run_action("stop")
        elif ollama.get("installed"):
            self._run_action("start")
        else:
            webbrowser.open(OLLAMA_DOWNLOAD_URL)

    def _run_action(self, action: str, model: str = "") -> None:
        if self._action_worker and self._action_worker.isRunning():
            return
        self.lbl_ollama_status.setText(f"Running {action.replace('_', ' ')}…")
        self._action_worker = _OllamaActionWorker(action, model=model, parent=self)
        self._action_worker.finished_ok.connect(self._on_action_ok)
        self._action_worker.failed.connect(self._on_action_fail)
        self._action_worker.start()

    def _on_action_ok(self, action: str, msg: str) -> None:
        self.lbl_ollama_status.setText(msg)
        self.lbl_live_status.setText(msg)
        if hasattr(self.win, "_log"):
            self.win._log(msg, "success")
        if hasattr(self.win, "_refresh_ai_status_ui"):
            self.win._refresh_ai_status_ui()
        self.refresh_all()

    def _on_action_fail(self, _action: str, err: str) -> None:
        from ui.error_dialog import show_human_error

        he = show_human_error(self, err, context="ollama")
        self.lbl_ollama_status.setText(he.summary)

    def _pull_selected_ollama(self) -> None:
        if self._pull_worker and self._pull_worker.isRunning():
            return
        model = self._selected_ollama_name()
        if not self._ollama_running:
            QMessageBox.information(self, "Start Ollama first", "Click 'Start Ollama' in System Check before downloading models.")
            return
        self.btn_pull_ollama.setEnabled(False)
        self.btn_cancel_pull.setEnabled(True)
        self.bar_ollama_pull.setValue(0)
        self.lbl_ollama_status.setText(f"Downloading {model}…")
        self._pull_worker = _OllamaPullWorker(model, parent=self)
        self._pull_worker.progress.connect(self._on_pull_progress)
        self._pull_worker.finished_ok.connect(self._on_pull_ok)
        self._pull_worker.failed.connect(self._on_pull_fail)
        self._pull_worker.start()

    def _cancel_pull(self) -> None:
        if self._pull_worker and self._pull_worker.isRunning():
            self.lbl_ollama_status.setText("Cancelling download…")
            self._pull_worker.cancel()

    def _on_pull_progress(self, pct: int, label: str) -> None:
        self.bar_ollama_pull.setValue(int(pct))
        self.lbl_ollama_status.setText(label)

    def _on_pull_ok(self, msg: str) -> None:
        self.btn_pull_ollama.setEnabled(True)
        self.btn_cancel_pull.setEnabled(False)
        self.bar_ollama_pull.setValue(100)
        self.lbl_ollama_status.setText(msg)
        self.refresh_all()

    def _on_pull_fail(self, err: str) -> None:
        self.btn_pull_ollama.setEnabled(not self._processing_locked)
        self.btn_cancel_pull.setEnabled(False)
        if "cancelled" not in err.lower():
            from ui.error_dialog import show_human_error

            he = show_human_error(self, err, context="ollama_download")
            self.lbl_ollama_status.setText(he.summary)
        else:
            self.lbl_ollama_status.setText(err)

    def _activate_ollama_model(self, model: str) -> None:
        clean = str(model or "").strip()
        if not clean:
            return
        save_ollama_selection(clean)
        self.lbl_ollama_status.setText(f"Active AI set to Local Ollama: {clean}")
        if hasattr(self.win, "_sync_ai_widgets_after_connect"):
            self.win._sync_ai_widgets_after_connect()
        elif hasattr(self.win, "_refresh_ai_status_ui"):
            self.win._refresh_ai_status_ui()

    def _use_selected_ollama(self) -> None:
        self._activate_ollama_model(self._selected_ollama_name())

    def _use_custom_ollama(self) -> None:
        self._activate_ollama_model(self.combo_custom_ollama.currentText())

    def _warm_selected_ollama(self) -> None:
        if not self._ollama_running:
            QMessageBox.information(self, "Start Ollama first", "Start Ollama before warming up a model.")
            return
        self._run_action("warm_up", self._selected_ollama_name())

    def _delete_selected_ollama(self) -> None:
        model = self._selected_ollama_name()
        if QMessageBox.question(self, "Delete Ollama model", f"Delete '{model}' from local Ollama storage?") != QMessageBox.StandardButton.Yes:
            return
        self._run_action("delete", model)

    def _unload_selected_running(self) -> None:
        row = self.tbl_running.currentRow()
        if row < 0:
            return
        cell = self.tbl_running.item(row, 0)
        info = cell.data(Qt.ItemDataRole.UserRole) if cell else {}
        if not isinstance(info, dict):
            return
        if info.get("engine") == "Whisper":
            self._run_action("unload_whisper", str(info.get("name") or ""))
        else:
            self._run_action("unload_ollama", str(info.get("name") or ""))

    def _stop_all_models(self) -> None:
        self._run_action("stop_all")

    def shutdown_workers(self) -> None:
        """Stop background workers cleanly during window close / tests."""
        if self._pull_worker and self._pull_worker.isRunning():
            self._pull_worker.cancel()
            self._pull_worker.wait(2000)
        for worker in (
            self._detect_worker,
            self._action_worker,
            getattr(self.model_manager, "_scan", None),
        ):
            if worker is not None and worker.isRunning():
                worker.wait(2500)
