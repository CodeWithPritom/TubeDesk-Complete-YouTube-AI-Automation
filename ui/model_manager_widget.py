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
from ui.hw_scan import HardwareScanWorker


class ModelManagerWidget(QWidget):
    def __init__(self, win: Any, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.win = win
        self._worker: Optional[ModelDownloadWorker] = None
        self._scan: Optional[HardwareScanWorker] = None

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
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(180)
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

    def refresh_table(self) -> None:
        self.table.setRowCount(len(MODEL_CATALOG))
        for row, item in enumerate(MODEL_CATALOG):
            mid = item["id"]
            local = local_model_ready(mid)
            cached = model_is_installed(mid)
            if local:
                status = "Downloaded"
                size = f"{installed_size_mb(mid):.0f} MB"
                action_hint = "Ready"
            elif cached:
                status = "Ready"
                size = f"~{item['size_mb']} MB"
                action_hint = "Ready"
            else:
                status = "Not downloaded"
                size = f"~{item['size_mb']} MB"
                action_hint = "Select to download"
            quality_text = f"{item['speed']} · {item.get('accuracy') or item.get('bangla', '')}"
            values = [mid, size, quality_text, status, action_hint]
            for col, text in enumerate(values):
                cell = QTableWidgetItem(text)
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, mid)
                self.table.setItem(row, col, cell)
        if self.table.rowCount() and self.table.currentRow() < 0:
            self.table.selectRow(0)

    def selected_model_id(self) -> str:
        row = self.table.currentRow()
        if row < 0:
            return MODEL_CATALOG[0]["id"]
        item = self.table.item(row, 0)
        return str(item.data(Qt.ItemDataRole.UserRole) if item else MODEL_CATALOG[0]["id"])

    def _start_download(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        model_id = self.selected_model_id()
        if local_model_ready(model_id):
            QMessageBox.information(self, "Already downloaded", f"'{model_id}' is already downloaded on this PC.")
            return
        try:
            ensure_disk_space(model_id)
        except Exception as e:
            QMessageBox.warning(self, "Not enough disk space", str(e))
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
        self.btn_download.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(100)
        self.lbl_progress.setText(f"{model_id} downloaded.")
        self.refresh_table()
        if hasattr(self.win, "_log"):
            self.win._log(f"Whisper model '{model_id}' is downloaded and ready.", "success")
        if hasattr(self.win, "_refresh_empty_state_checklist"):
            self.win._refresh_empty_state_checklist()

    def _on_fail(self, err: str) -> None:
        self.btn_download.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.lbl_progress.setText(err)
        QMessageBox.warning(self, "Download failed", err)

    def _on_cancelled(self) -> None:
        self.btn_download.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(0)
        self.lbl_progress.setText("Download cancelled.")
        self.refresh_table()

    def _delete_selected(self) -> None:
        model_id = self.selected_model_id()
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


def build_model_manager_group(win: Any) -> QGroupBox:
    box = QGroupBox("Local Whisper models")
    layout = QVBoxLayout(box)
    win.model_manager = ModelManagerWidget(win)
    layout.addWidget(win.model_manager)
    return box
