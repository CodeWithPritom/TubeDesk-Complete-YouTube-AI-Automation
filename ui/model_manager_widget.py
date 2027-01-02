"""Settings model manager: catalog, byte-level download, cancel, delete."""

from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.model_manager import (
    MODEL_CATALOG,
    ModelDownloadWorker,
    catalog_by_id,
    delete_local_model,
    ensure_disk_space,
    installed_size_mb,
    local_model_ready,
    model_is_installed,
)
from core.user_settings import load_user_settings, save_user_settings
from ui.hw_scan import HardwareScanWorker


class ModelManagerWidget(QWidget):
    def __init__(self, win: Any, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.win = win
        self._worker: Optional[ModelDownloadWorker] = None
        self._scan: Optional[HardwareScanWorker] = None
        self._processing_locked = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.lbl_hw_chip = QLabel("Scanning this PC…")
        self.lbl_hw_chip.setWordWrap(True)
        self.lbl_hw_chip.setObjectName("hwRecommendChip")
        layout.addWidget(self.lbl_hw_chip)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Model", "Size", "Speed & Accuracy", "Status", "Action"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setMinimumHeight(210)
        self.table.itemSelectionChanged.connect(self._sync_toolbar_buttons)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        self.btn_download = QPushButton("Download")
        self.btn_download.setObjectName("primaryBtn")
        self.btn_download.clicked.connect(self._start_download)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_download)
        self.btn_delete = QPushButton("Delete local copy")
        self.btn_delete.clicked.connect(self._delete_selected)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.clicked.connect(self.refresh_table)
        for btn in (self.btn_download, self.btn_cancel, self.btn_delete, self.btn_refresh):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_row.addWidget(btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.lbl_progress = QLabel("Idle")
        self.lbl_progress.setWordWrap(True)
        layout.addWidget(self.lbl_progress)

        self.refresh_table()
        self.start_hardware_scan(force=False)

    def start_hardware_scan(self, *, force: bool = False) -> None:
        if self._scan and self._scan.isRunning():
            return
        self.lbl_hw_chip.setText("Scanning this PC…")
        self._scan = HardwareScanWorker(force=force, parent=self)
        self._scan.finished_ok.connect(self._on_scan_ok)
        self._scan.failed.connect(self._on_scan_fail)
        self._scan.start()

    def _on_scan_ok(self, specs: dict) -> None:
        rec = specs.get("recommendation") or {}
        chip = rec.get("chip") or "Hardware scan complete."
        self.lbl_hw_chip.setText(chip)
        if rec.get("suggest_cloud"):
            self.lbl_hw_chip.setText(chip + "  ·  Cloud API is a good option on this PC.")

    def _on_scan_fail(self, err: str) -> None:
        self.lbl_hw_chip.setText(f"Hardware scan unavailable: {err}")

    def _active_model_id(self) -> str:
        try:
            return str(load_user_settings().get("whisper_model") or "medium").strip()
        except Exception:
            return "medium"

    def set_processing_lock(self, locked: bool) -> None:
        self._processing_locked = bool(locked)
        if self._processing_locked:
            self.btn_download.setEnabled(False)
            self.btn_delete.setEnabled(False)
            for row in range(self.table.rowCount()):
                cell_w = self.table.cellWidget(row, 4)
                if cell_w is not None:
                    for btn in cell_w.findChildren(QPushButton):
                        btn.setEnabled(False)
        else:
            self.refresh_table()

    def _activate_model(self, model_id: str) -> None:
        if self._processing_locked:
            return
        save_user_settings(whisper_model=model_id)
        if hasattr(self.win, "model_combo") and self.win.model_combo.findText(model_id) >= 0:
            self.win.model_combo.setCurrentText(model_id)
        self.lbl_progress.setText(f"Active Whisper model set to '{model_id}'.")
        self.refresh_table()
        if hasattr(self.win, "_refresh_pipeline_strips"):
            self.win._refresh_pipeline_strips()
        if hasattr(self.win, "_log"):
            self.win._log(f"Selected Whisper model: {model_id}", "success")

    def _sync_toolbar_buttons(self) -> None:
        downloading = bool(self._worker and self._worker.isRunning())
        mid = self.selected_model_id()
        ready = model_is_installed(mid)
        local = local_model_ready(mid)
        active = mid == self._active_model_id()
        if self._processing_locked:
            self.btn_download.setEnabled(False)
            self.btn_delete.setEnabled(False)
            if ready and active:
                self.btn_download.setText("Active ✓")
            elif ready:
                self.btn_download.setText("Ready ✓")
            else:
                self.btn_download.setText("Download")
            return
        if downloading:
            self.btn_download.setEnabled(False)
            self.btn_download.setText("Downloading…")
        elif ready and active:
            self.btn_download.setEnabled(False)
            self.btn_download.setText("Active ✓")
        elif ready:
            self.btn_download.setEnabled(False)
            self.btn_download.setText("Ready ✓")
        else:
            self.btn_download.setEnabled(True)
            self.btn_download.setText("Download")
        self.btn_delete.setEnabled(local and not downloading)

    def refresh_table(self) -> None:
        active_id = self._active_model_id()
        self.table.setRowCount(len(MODEL_CATALOG))
        for row, item in enumerate(MODEL_CATALOG):
            mid = item["id"]
            local = local_model_ready(mid)
            cached = model_is_installed(mid)
            is_active = mid == active_id
            if local:
                status = "Active ✓" if is_active else "Ready"
                size = f"{installed_size_mb(mid):.0f} MB"
            elif cached:
                status = "Active (HF) ✓" if is_active else "Ready (HF)"
                size = f"~{item['size_mb']} MB"
            else:
                status = "Not downloaded"
                size = f"~{item['size_mb']} MB"
            quality_text = f"{item['speed']} · {item.get('accuracy') or item.get('bangla', '')}"
            for col, text in enumerate([mid, size, quality_text, status]):
                cell = QTableWidgetItem(text)
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, mid)
                self.table.setItem(row, col, cell)

            # Column 4: real per-row action buttons (NEVER re-download Ready models!)
            act_wrap = QWidget()
            act_lay = QHBoxLayout(act_wrap)
            act_lay.setContentsMargins(4, 2, 4, 2)
            act_lay.setSpacing(6)
            if cached:
                if is_active:
                    btn_act = QPushButton("Active ✓")
                    btn_act.setEnabled(False)
                    btn_act.setStyleSheet(
                        "background: #14532d; color: #bbf7d0; border: 1px solid #16a34a; "
                        "border-radius: 4px; padding: 3px 10px; font-weight: 600;"
                    )
                    act_lay.addWidget(btn_act)
                else:
                    btn_use = QPushButton("Select / Use")
                    btn_use.setObjectName("primaryBtn")
                    btn_use.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_use.clicked.connect(lambda _=False, m=mid: self._activate_model(m))
                    act_lay.addWidget(btn_use)
                if local:
                    btn_del = QPushButton("Delete")
                    btn_del.setObjectName("dangerBtn")
                    btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_del.clicked.connect(lambda _=False, m=mid: self._delete_model_id(m))
                    act_lay.addWidget(btn_del)
            else:
                btn_dl = QPushButton("Download")
                btn_dl.setObjectName("primaryBtn")
                btn_dl.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_dl.clicked.connect(lambda _=False, m=mid: self._start_download_for(m))
                act_lay.addWidget(btn_dl)
            if self._processing_locked:
                for btn in act_wrap.findChildren(QPushButton):
                    btn.setEnabled(False)
            self.table.setCellWidget(row, 4, act_wrap)
            self.table.setRowHeight(row, 38)

        if self.table.rowCount() and self.table.currentRow() < 0:
            self.table.selectRow(0)
        self._sync_toolbar_buttons()

    def selected_model_id(self) -> str:
        row = self.table.currentRow()
        if row < 0:
            return MODEL_CATALOG[0]["id"]
        item = self.table.item(row, 0)
        return str(item.data(Qt.ItemDataRole.UserRole) if item else MODEL_CATALOG[0]["id"])

    def _start_download(self) -> None:
        self._start_download_for(self.selected_model_id())

    def _start_download_for(self, model_id: str) -> None:
        if self._processing_locked:
            return
        if self._worker and self._worker.isRunning():
            return
        if model_is_installed(model_id):
            self._activate_model(model_id)
            return
        try:
            ensure_disk_space(model_id)
        except Exception as e:
            from ui.error_dialog import show_human_error

            show_human_error(self, e, context="model_download")
            return
        if catalog_by_id(model_id) is None:
            QMessageBox.warning(self, "Unknown model", model_id)
            return
        self.btn_download.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setValue(0)
        self.lbl_progress.setText(f"Starting download of {model_id}…")
        self._worker = ModelDownloadWorker(model_id, parent=self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)
        self._worker.cancelled.connect(self._on_cancelled)
        self._worker.start()

    def _cancel_download(self) -> None:
        if self._worker and self._worker.isRunning():
            self.lbl_progress.setText("Cancelling…")
            self._worker.cancel()

    def _on_progress(self, pct, done_mb, total_mb, speed, eta, filename) -> None:
        self.progress.setValue(int(pct))
        eta_txt = f"{int(eta)}s left" if eta else ""
        self.lbl_progress.setText(
            f"{filename}  ·  {done_mb:.1f}/{total_mb:.1f} MB  ·  {speed:.2f} MB/s  {eta_txt}".strip()
        )

    def _on_ok(self, model_id: str) -> None:
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(100)
        self.lbl_progress.setText(f"{model_id} downloaded.")
        self.refresh_table()
        if hasattr(self.win, "_log"):
            self.win._log(f"Whisper model '{model_id}' is downloaded and ready.", "success")
        if hasattr(self.win, "_refresh_empty_state_checklist"):
            self.win._refresh_empty_state_checklist()
        if hasattr(self.win, "_refresh_pipeline_strips"):
            self.win._refresh_pipeline_strips()

    def _on_fail(self, err: str) -> None:
        from ui.error_dialog import show_human_error

        self.btn_cancel.setEnabled(False)
        self._sync_toolbar_buttons()
        he = show_human_error(self, err, context="model_download")
        self.lbl_progress.setText(he.summary)

    def _on_cancelled(self) -> None:
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(0)
        self.lbl_progress.setText("Download cancelled.")
        self.refresh_table()

    def _delete_selected(self) -> None:
        self._delete_model_id(self.selected_model_id())

    def _delete_model_id(self, model_id: str) -> None:
        if self._processing_locked:
            return
        if not local_model_ready(model_id):
            QMessageBox.information(
                self,
                "Nothing to delete",
                "Only local copies managed by TubeDesk can be removed here.",
            )
            return
        if QMessageBox.question(self, "Delete model", f"Delete local files for '{model_id}'?") != QMessageBox.StandardButton.Yes:
            return
        delete_local_model(model_id)
        self.refresh_table()
        if hasattr(self.win, "_refresh_pipeline_strips"):
            self.win._refresh_pipeline_strips()


def build_model_manager_group(win: Any) -> QGroupBox:
    box = QGroupBox("Local Whisper models")
    layout = QVBoxLayout(box)
    win.model_manager = ModelManagerWidget(win)
    layout.addWidget(win.model_manager)
    return box
