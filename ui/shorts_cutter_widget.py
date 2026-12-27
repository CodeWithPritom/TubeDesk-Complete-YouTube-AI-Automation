"""Shorts Cutter dialog — FFmpeg work stays on a QThread with Cancel."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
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

from core.shorts_cutter import (
    FRAME_BLUR,
    FRAME_CROP,
    ShortsCancelled,
    duration_flag,
    ffmpeg_supports_subtitles,
    format_mmss,
    parse_timecode,
    render_selected_clips,
    terminate_ffmpeg,
)
from core.subtitle_exporter import find_caption_files


class ShortsRenderWorker(QThread):
    progress_signal = pyqtSignal(float, str)
    finished_signal = pyqtSignal(bool, str, object)

    def __init__(
        self,
        *,
        video_path: str,
        bundle_dir: str,
        clips: List[Dict[str, Any]],
        burn_subtitles: bool,
        srt_path: str = "",
    ):
        super().__init__()
        self.video_path = video_path
        self.bundle_dir = bundle_dir
        self.clips = clips
        self.burn_subtitles = burn_subtitles
        self.srt_path = srt_path
        self._cancelled = False
        self._active: Dict[str, Any] = {"proc": None, "output": ""}

    def cancel(self) -> None:
        self._cancelled = True
        proc = self._active.get("proc")
        if proc is not None:
            terminate_ffmpeg(proc)
            output = Path(str(self._active.get("output") or ""))
            if output.suffix.lower() == ".mp4":
                from core.shorts_cutter import _safe_unlink

                _safe_unlink(output)

    def run(self) -> None:
        try:
            results = render_selected_clips(
                video_path=self.video_path,
                bundle_dir=self.bundle_dir,
                clips=self.clips,
                burn_subtitles=self.burn_subtitles,
                srt_path=self.srt_path or None,
                progress=lambda pct, msg: self.progress_signal.emit(pct, msg),
                check_cancel=lambda: self._cancelled,
                active_proc=self._active,
            )
            warnings = [r.get("warning") for r in results if r.get("warning")]
            msg = f"Rendered {len(results)} Short(s) into {Path(self.bundle_dir) / 'shorts'}"
            if warnings:
                msg += "\n" + "\n".join(str(w) for w in warnings if w)
            self.finished_signal.emit(True, msg, results)
        except ShortsCancelled as exc:
            self.finished_signal.emit(False, str(exc), [])
        except Exception as exc:
            self.finished_signal.emit(False, str(exc), [])


class ShortsCutterDialog(QDialog):
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_titlebar(self, self._dialog_theme != "light")
    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        video_path: str = "",
        bundle_dir: str = "",
        clips: Optional[List[Dict[str, Any]]] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Shorts Cutter")
        self.setMinimumSize(860, 560)
        self.video_path = video_path
        self.bundle_dir = bundle_dir or (str(Path(video_path).parent) if video_path else "")
        from ui.theme import apply_windows_titlebar, style_dialog

        self._dialog_theme = style_dialog(self, parent)
        self._apply_titlebar = apply_windows_titlebar
        self.worker: Optional[ShortsRenderWorker] = None
        captions = find_caption_files(video_path, extra_dirs=[self.bundle_dir] if self.bundle_dir else None)
        self.srt_path = captions.get("srt") or ""

        root = QVBoxLayout(self)
        hint = QLabel(
            "Cut local 9:16 Shorts with bundled FFmpeg. Clips over 60s are flagged; "
            "clips over 180s exceed YouTube Shorts max length and can still be exported."
        )
        hint.setWordWrap(True)
        root.addWidget(hint)
        src = QLabel(f"Source: {Path(video_path).name if video_path else 'No video selected'}")
        src.setWordWrap(True)
        root.addWidget(src)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Use", "Title", "Start", "End", "Duration", "Framing"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)

        row = QHBoxLayout()
        btn_add = QPushButton("Add clip")
        btn_add.clicked.connect(lambda: self._add_clip({"title": "Clip", "start": 0, "end": 15, "framing": FRAME_BLUR}))
        row.addWidget(btn_add)
        self.combo_default_framing = QComboBox()
        self.combo_default_framing.addItem("Blurred background pad", FRAME_BLUR)
        self.combo_default_framing.addItem("Center 9:16 crop", FRAME_CROP)
        row.addWidget(self.combo_default_framing)
        self.chk_burn = QCheckBox("Burn in captions")
        ok, reason = ffmpeg_supports_subtitles()
        if not ok:
            self.chk_burn.setEnabled(False)
            self.chk_burn.setToolTip(reason or "Subtitle burn-in is unavailable on this FFmpeg build.")
        elif not self.srt_path:
            self.chk_burn.setToolTip("Process the video first so captions.srt is available.")
        row.addWidget(self.chk_burn)
        row.addStretch(1)
        root.addLayout(row)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        root.addWidget(self.progress)
        self.lbl_status = QLabel("Ready")
        self.lbl_status.setWordWrap(True)
        root.addWidget(self.lbl_status)

        actions = QHBoxLayout()
        self.btn_render = QPushButton("Render selected")
        self.btn_render.setObjectName("primaryBtn")
        self.btn_render.clicked.connect(self._start_render)
        actions.addWidget(self.btn_render)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("dangerBtn")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_render)
        actions.addWidget(self.btn_cancel)
        self.btn_open = QPushButton("Open Shorts Folder")
        self.btn_open.clicked.connect(self._open_folder)
        actions.addWidget(self.btn_open)
        actions.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        actions.addWidget(btn_close)
        root.addLayout(actions)

        for clip in clips or [{"title": "Clip 1", "start": 0, "end": 15, "framing": FRAME_BLUR}]:
            self._add_clip(clip)

    def _add_clip(self, clip: Dict[str, Any]) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        use = QTableWidgetItem()
        use.setCheckState(Qt.CheckState.Checked)
        self.table.setItem(row, 0, use)
        self.table.setItem(row, 1, QTableWidgetItem(str(clip.get("title") or f"Clip {row + 1}")))
        start = float(clip.get("start") or 0.0)
        end = float(clip.get("end") or start + 15.0)
        self.table.setItem(row, 2, QTableWidgetItem(format_mmss(start)))
        self.table.setItem(row, 3, QTableWidgetItem(format_mmss(end)))
        self._refresh_duration_cell(row)
        framing = QComboBox()
        framing.addItem("Blur pad", FRAME_BLUR)
        framing.addItem("Center crop", FRAME_CROP)
        idx = framing.findData(clip.get("framing") or self.combo_default_framing.currentData())
        framing.setCurrentIndex(max(0, idx))
        self.table.setCellWidget(row, 5, framing)
        self.table.itemChanged.connect(self._on_item_changed)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() in (2, 3):
            self._refresh_duration_cell(item.row())

    def _refresh_duration_cell(self, row: int) -> None:
        start_item = self.table.item(row, 2)
        end_item = self.table.item(row, 3)
        start = parse_timecode(start_item.text() if start_item else 0)
        end = parse_timecode(end_item.text() if end_item else 0)
        duration = max(0.0, end - start)
        cell = QTableWidgetItem(f"{duration:.1f}s")
        cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
        flag = duration_flag(duration)
        if flag == "over_shorts_max":
            cell.setBackground(QColor("#7a1f24"))
            cell.setToolTip("Exceeds YouTube Shorts max length of 180 seconds.")
            cell.setText(f"{duration:.1f}s · over 180s")
        elif flag == "over_60":
            cell.setBackground(QColor("#6a4b12"))
            cell.setToolTip("Longer than 60 seconds. Export is still allowed.")
            cell.setText(f"{duration:.1f}s · over 60s")
        self.table.blockSignals(True)
        self.table.setItem(row, 4, cell)
        self.table.blockSignals(False)

    def _selected_clips(self) -> List[Dict[str, Any]]:
        clips: List[Dict[str, Any]] = []
        for row in range(self.table.rowCount()):
            use = self.table.item(row, 0)
            if use is None or use.checkState() != Qt.CheckState.Checked:
                continue
            title = (self.table.item(row, 1).text() if self.table.item(row, 1) else f"Clip {row + 1}").strip()
            start = parse_timecode(self.table.item(row, 2).text() if self.table.item(row, 2) else 0)
            end = parse_timecode(self.table.item(row, 3).text() if self.table.item(row, 3) else 0)
            framing_widget = self.table.cellWidget(row, 5)
            framing = framing_widget.currentData() if isinstance(framing_widget, QComboBox) else FRAME_BLUR
            if end <= start:
                continue
            clips.append({"title": title or f"Clip {row + 1}", "start": start, "end": end, "framing": framing})
        return clips

    def _start_render(self) -> None:
        if not self.video_path or not Path(self.video_path).is_file():
            QMessageBox.information(self, "Shorts Cutter", "Select a processed video first.")
            return
        clips = self._selected_clips()
        if not clips:
            QMessageBox.information(self, "Shorts Cutter", "Check at least one clip with a valid start/end.")
            return
        burn = self.chk_burn.isChecked()
        if burn:
            ok, reason = ffmpeg_supports_subtitles()
            if not ok:
                QMessageBox.warning(
                    self,
                    "Subtitle burn-in unavailable",
                    (reason or "This FFmpeg build cannot burn subtitles.")
                    + "\n\nRendering will continue without burn-in.",
                )
                burn = False
                self.chk_burn.setChecked(False)
        self.btn_render.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.lbl_status.setText("Rendering…")
        self.worker = ShortsRenderWorker(
            video_path=self.video_path,
            bundle_dir=self.bundle_dir or str(Path(self.video_path).parent),
            clips=clips,
            burn_subtitles=burn,
            srt_path=self.srt_path,
        )
        self.worker.progress_signal.connect(self._on_progress)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.start()

    def _cancel_render(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.lbl_status.setText("Cancelling…")

    def _on_progress(self, pct: float, msg: str) -> None:
        self.progress.setValue(int(max(0.0, min(1.0, pct)) * 100))
        self.lbl_status.setText(msg)

    def _on_finished(self, ok: bool, message: str, _results: object) -> None:
        self.btn_render.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setValue(100 if ok else 0)
        self.lbl_status.setText(message)
        if ok:
            QMessageBox.information(self, "Shorts ready", message)
        elif "cancelled" in message.lower():
            QMessageBox.information(self, "Cancelled", message)
        else:
            QMessageBox.warning(self, "Shorts Cutter failed", message)

    def _open_folder(self) -> None:
        folder = Path(self.bundle_dir or Path(self.video_path).parent) / "shorts"
        folder.mkdir(parents=True, exist_ok=True)
        from PyQt6.QtGui import QDesktopServices
        from PyQt6.QtCore import QUrl

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(4000)
        super().closeEvent(event)
