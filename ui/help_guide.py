"""
In-app Instructions / User Guide for TubeDesk.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from ui.theme import APP_NAME, APP_SUBTITLE, DARK, LIGHT, apply_windows_titlebar, style_dialog

def _build_guide_html(theme: str) -> str:
    pal = LIGHT if theme == "light" else DARK
    heading = "#1d1d1d" if theme == "light" else "#ffffff"
    return f"""
<html>
<body style="font-family: 'Segoe UI'; color: {pal['text']}; font-size: 13px; line-height: 1.5; background-color: {pal['bg_input']};">
<h2 style="color:{heading};">{APP_NAME} — How to use</h2>
<p style="color:{pal['text_secondary']};">{APP_SUBTITLE}. Personalize your channel, drop videos, and publish.</p>

<h3 style="color:#1473e6;">1. Personalize your channel (Channel DNA)</h3>
<ol>
<li>Open <b>Settings → Channel DNA</b> and enter your niche, language, and tone once.</li>
<li>Click <b>Optimize Profile with AI</b> to generate reusable SEO positioning and pillars.</li>
</ol>

<h3 style="color:#1473e6;">2. Connect AI (Optional for Captions &amp; Shorts)</h3>
<ol>
<li>Click the top-bar <b>AI</b> pill to connect a free AI key (Groq / Gemini / OpenAI) or TubeDesk Cloud.</li>
<li>Local captions (.srt / .vtt) and 9:16 Shorts always work free even without a key.</li>
</ol>

<h3 style="color:#1473e6;">3. Connect YouTube (Optional)</h3>
<ol>
<li>Click the channel switcher pill in the top bar → <b>Connect YouTube</b>.</li>
<li>Work Offline (export ready folder), use 1-Click TubeDesk Cloud, or follow the 4-Step Google App guide.</li>
</ol>

<h3 style="color:#1473e6;">4. Queue — Process videos</h3>
<ol>
<li>Add files / folder, or drag-and-drop into Queue.</li>
<li>Click <b>Start processing</b> (captions → SEO → ready folder → thumbnail).</li>
<li>Expand <b>Activity Log</b> at the bottom anytime to inspect detailed progress.</li>
</ol>

<h3 style="color:#1473e6;">5. SEO — Review deliverables</h3>
<ol>
<li>Open <b>SEO</b>, pick a processed video, and fine-tune title, description, tags, and thumbnail prompt.</li>
<li>Use <b>CTR Preview</b> to test how your title and thumbnail look in a real YouTube feed.</li>
<li>Click <b>Send to Publish</b> when ready.</li>
</ol>

<h3 style="color:#1473e6;">6. Publish — Upload &amp; schedule</h3>
<ol>
<li>Set privacy, playlist, and schedule time — or use <b>Auto-scheduler</b> for recurring release dates.</li>
<li>Click <b>Upload &amp; Schedule</b> (or export a ready folder for YouTube Studio).</li>
</ol>

<h3 style="color:#1473e6;">7. Insights Portal</h3>
<ol>
<li>From Insights, open the local analytics portal for deeper strategy and video ideas.</li>
<li>Runs strictly locally on <code>http://127.0.0.1:8000</code>.</li>
</ol>
</body>
</html>
"""


GUIDE_HTML = _build_guide_html("dark")


def show_instructions_dialog(parent=None) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"{APP_NAME} — Instructions")
    dialog.resize(720, 640)
    dialog.setMinimumSize(560, 480)
    theme = style_dialog(dialog, parent)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(12)

    title = QLabel("Quick guide")
    title.setStyleSheet("font-size: 16px; font-weight: 700;")
    layout.addWidget(title)

    browser = QTextBrowser()
    browser.setOpenExternalLinks(True)
    browser.setHtml(_build_guide_html(theme))
    layout.addWidget(browser, 1)

    row = QHBoxLayout()
    row.addStretch(1)
    close_btn = QPushButton("Close")
    close_btn.setObjectName("primaryBtn")
    close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    close_btn.clicked.connect(dialog.accept)
    row.addWidget(close_btn)
    layout.addLayout(row)

    apply_windows_titlebar(dialog, theme != "light")
    dialog.exec()
