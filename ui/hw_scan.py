"""Background hardware scan so the GUI thread never blocks on nvidia-smi / CUDA."""

from __future__ import annotations

from PyQt6.QtCore import QThread, pyqtSignal

from core.hardware_profiler import profile_hardware
from core.system_monitor import get_system_stats


class HardwareScanWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, *, force: bool = False, parent=None):
        super().__init__(parent)
        self.force = force

    def run(self) -> None:
        try:
            self.finished_ok.emit(profile_hardware(force=self.force))
        except Exception as e:
            self.failed.emit(str(e))


class SystemStatsWorker(QThread):
    finished_ok = pyqtSignal(dict)

    def run(self) -> None:
        try:
            self.finished_ok.emit(get_system_stats())
        except Exception:
            self.finished_ok.emit({})
