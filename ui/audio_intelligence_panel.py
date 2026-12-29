"""Collapsible Audio Intelligence & Viral Clips panel for the SEO tab (TubeDesk v0.8.0).

Pure Audio-First display (zero vision/storyboard UI):
  - Audio Health Score pill (score/100, LUFS, dead-air %, Avg WPM) + top tip
  - Detected TF-IDF Topic Shifts count & Silence-Snapped Chapters count
  - Clickable High-CTR Title Variants (emits ``title_selected``)
  - Top 3 Audio-Energy Viral Shorts Clips with 1-click ``Send to Shorts Cutter``
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def _fmt_ts(sec: float) -> str:
    total = max(0, int(round(float(sec or 0.0))))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _count_chapters(description: str) -> int:
    count = 0
    for line in str(description or "").splitlines():
        if re.match(r"^\s*(?:[-•*|]\s*)?(?:\d{1,2}:)?\d{1,2}:\d{2}\b", line):
            count += 1
    return count


class AudioIntelligencePanel(QFrame):
    """Collapsible panel showing 0-credit Audio-First signals, Title Variants, and Viral Clips."""

    title_selected = pyqtSignal(str)
    send_clip_to_shorts = pyqtSignal(float, float, str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("audioIntelligencePanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._expanded = False
        self._title_variants: List[str] = []
        self._viral_clips: List[Dict[str, Any]] = []
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 6, 10, 6)
        outer.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.btn_toggle = QToolButton()
        self.btn_toggle.setText("Audio Intelligence && Viral Clips ▸")
        self.btn_toggle.setAutoRaise(True)
        self.btn_toggle.clicked.connect(self._toggle_expanded)
        header.addWidget(self.btn_toggle)

        self.lbl_summary = QLabel("Run audio analysis to view loudness health, topic shifts, title variants, and viral clips.")
        self.lbl_summary.setObjectName("mutedLabel")
        header.addWidget(self.lbl_summary, 1)
        outer.addLayout(header)

        self.body = QWidget()
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(4, 2, 4, 4)
        body_layout.setSpacing(8)

        # Row 1: Audio Health Score + Topic/Chapter counts
        self.lbl_health = QLabel("")
        self.lbl_health.setWordWrap(True)
        body_layout.addWidget(self.lbl_health)

        self.lbl_tip = QLabel("")
        self.lbl_tip.setObjectName("mutedLabel")
        self.lbl_tip.setWordWrap(True)
        body_layout.addWidget(self.lbl_tip)

        # Row 2: High-CTR Title Variants
        lbl_t = QLabel("High-CTR Title Variants (click to apply):")
        lbl_t.setStyleSheet("font-weight: 600;")
        body_layout.addWidget(lbl_t)
        self.variants_box = QVBoxLayout()
        self.variants_box.setSpacing(4)
        body_layout.addLayout(self.variants_box)

        # Row 3: Top 3 Audio-Energy Viral Clips
        lbl_c = QLabel("Top 3 Audio-Energy Viral Clips (silence-snapped):")
        lbl_c.setStyleSheet("font-weight: 600;")
        body_layout.addWidget(lbl_c)
        self.clips_box = QVBoxLayout()
        self.clips_box.setSpacing(4)
        body_layout.addLayout(self.clips_box)

        self.body.setVisible(False)
        outer.addWidget(self.body)

    def _toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self.body.setVisible(self._expanded)
        arrow = "▾" if self._expanded else "▸"
        self.btn_toggle.setText(f"Audio Intelligence && Viral Clips {arrow}")

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                while sub.count():
                    si = sub.takeAt(0)
                    sw = si.widget()
                    if sw is not None:
                        sw.deleteLater()

    def update_from_result(self, res: Dict[str, Any] | None) -> None:
        self._clear_layout(self.variants_box)
        self._clear_layout(self.clips_box)
        self._title_variants = []
        self._viral_clips = []

        if not isinstance(res, dict) or not res:
            self.lbl_summary.setText("No audio intelligence loaded yet.")
            self.lbl_health.setText("")
            self.lbl_tip.setText("")
            return

        aa = res.get("audio_analysis") if isinstance(res.get("audio_analysis"), dict) else {}
        ta = res.get("topic_analysis") if isinstance(res.get("topic_analysis"), dict) else {}
        seo = res.get("seo") if isinstance(res.get("seo"), dict) else {}

        health = aa.get("audio_health") if isinstance(aa.get("audio_health"), dict) else {}
        score = health.get("score")
        lufs = aa.get("integrated_lufs", health.get("integrated_lufs"))
        dead_air = aa.get("dead_air_pct", health.get("dead_air_pct"))
        avg_wpm = ta.get("avg_wpm", aa.get("avg_wpm"))
        topic_shifts = len(ta.get("topic_boundaries") or aa.get("topic_boundaries") or [])
        chap_count = _count_chapters(str(seo.get("description") or ""))

        bits = []
        if score is not None:
            bits.append(f"Health {int(round(float(score)))}/100")
        if lufs is not None:
            bits.append(f"{float(lufs):.1f} LUFS")
        if dead_air is not None:
            bits.append(f"{float(dead_air):.1f}% dead air")
        if avg_wpm:
            bits.append(f"{float(avg_wpm):.0f} WPM")
        bits.append(f"{topic_shifts} topic shift(s)")
        bits.append(f"{chap_count} chapter(s)")
        summary_text = " · ".join(bits)
        self.lbl_summary.setText(summary_text)
        self.lbl_health.setText(f"Audio Profile: {summary_text}")

        tips = health.get("tips") if isinstance(health.get("tips"), list) else []
        self.lbl_tip.setText(str(tips[0]) if tips else "")
        self.lbl_tip.setVisible(bool(tips))

        variants = [str(v).strip() for v in (res.get("title_variants") or seo.get("title_variants") or []) if str(v).strip()]
        self._title_variants = variants[:5]
        if self._title_variants:
            for idx, title in enumerate(self._title_variants, start=1):
                btn = QPushButton(f"{idx}. {title}")
                btn.setMinimumHeight(32)
                btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
                btn.setStyleSheet("text-align: left; padding: 6px 10px;")
                btn.clicked.connect(lambda _checked=False, t=title: self.title_selected.emit(t))
                self.variants_box.addWidget(btn)
        else:
            empty_v = QLabel("No alternate title variants generated yet.")
            empty_v.setObjectName("mutedLabel")
            self.variants_box.addWidget(empty_v)

        clips = [c for c in (res.get("viral_clips") or seo.get("viral_clips") or []) if isinstance(c, dict)]
        self._viral_clips = clips[:3]
        if self._viral_clips:
            for c in self._viral_clips:
                row_w = QWidget()
                row = QHBoxLayout(row_w)
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(8)
                st = float(c.get("start") or 0.0)
                en = float(c.get("end") or st + 30.0)
                st_ts = str(c.get("start_ts") or _fmt_ts(st))
                en_ts = str(c.get("end_ts") or _fmt_ts(en))
                sc = float(c.get("energy_wpm_score") or c.get("energy_score") or 0.0)
                title = str(c.get("title") or "Viral Clip")
                reason = str(c.get("hook_reason") or "")

                info = QLabel(f"[{st_ts}–{en_ts}] {title}  •  Score {sc:.0f}/100  —  {reason}")
                info.setWordWrap(True)
                row.addWidget(info, 1)

                btn_cut = QPushButton("Send to Shorts Cutter")
                btn_cut.setMinimumHeight(32)
                btn_cut.setStyleSheet("padding: 6px 12px;")
                btn_cut.clicked.connect(
                    lambda _checked=False, s=st, e=en, t=title: self.send_clip_to_shorts.emit(s, e, t)
                )
                row.addWidget(btn_cut)
                self.clips_box.addWidget(row_w)
        else:
            empty_c = QLabel("No viral clips detected yet.")
            empty_c.setObjectName("mutedLabel")
            self.clips_box.addWidget(empty_c)
