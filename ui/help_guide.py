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

from ui.theme import APP_NAME, APP_SUBTITLE

GUIDE_HTML = f"""
<html>
<body style="font-family: 'Segoe UI'; color: #e8e8e8; font-size: 13px; line-height: 1.45;">
<h2 style="color:#fff;">{APP_NAME} — How to use</h2>
<p style="color:#b1b1b1;">{APP_SUBTITLE}. Connect your channel, personalize AI memory, process videos, then publish.</p>

<h3 style="color:#1473e6;">1. Connect YouTube</h3>
<ol>
<li>Click <b>Connect</b> in the top bar (or Publish → Connect YouTube).</li>
<li>Select your <code>client_secrets.json</code> if prompted, then complete Google OAuth in the browser.</li>
<li>When connected, the top chip shows your real channel name and subscriber count.</li>
</ol>

<h3 style="color:#1473e6;">2. Build Channel Memory (critical for personalization)</h3>
<ol>
<li>Open the <b>Insights</b> workspace.</li>
<li>Click <b>Refresh channel memory</b>.</li>
<li>TubeDesk indexes your catalogue: entity, flavour/tone, topics, tags, title patterns, and SEO index terms.</li>
<li>Memory is saved to <code>data/channel_memory.json</code> and used by SEO + AI agents automatically.</li>
</ol>
<p>Without a refreshed memory, AI may sound generic. Refresh after major content shifts or new series.</p>

<h3 style="color:#1473e6;">3. Configure Settings</h3>
<ol>
<li>Open <b>Settings</b> from the left rail.</li>
<li>Set Groq API keys, Whisper device/model/language, automation toggles, or TubeDesk Cloud API (`td_live_…`).</li>
<li>Optional: intro merger path, thumbnail engine, character reference, ChatGPT/Gemini login.</li>
</ol>

<h3 style="color:#1473e6;">4. Queue — process videos</h3>
<ol>
<li>Add files / folder, or drag-and-drop into Queue.</li>
<li>Select videos, choose sort/filter if needed.</li>
<li>Click <b>Start processing</b> (transcribe → SEO → bundle → thumbnail → optional intro).</li>
<li>Watch the console for progress. Cancel anytime.</li>
</ol>

<h3 style="color:#1473e6;">5. SEO — review deliverables</h3>
<ol>
<li>Open <b>SEO</b>, pick a processed video.</li>
<li>Edit title, description, tags, thumbnail prompt; copy or save to the bundle folder.</li>
<li>Click <b>Send to Publish</b> when ready.</li>
</ol>

<h3 style="color:#1473e6;">6. Publish — upload &amp; schedule</h3>
<ol>
<li>Load processed bundles or items sent from SEO.</li>
<li>Set privacy (private / unlisted / public / scheduled), playlist, schedule time.</li>
<li>Use <b>Auto-scheduler</b> for recurring release patterns.</li>
<li>Click <b>Upload &amp; schedule</b>.</li>
</ol>

<h3 style="color:#1473e6;">7. Insights Portal</h3>
<ol>
<li>From Insights, open the local AI portal for deeper strategy, ideas, and scripts.</li>
<li>Portal AI uses the same OAuth token and the same channel memory.</li>
<li>Runs locally at <code>http://127.0.0.1:8000</code>.</li>
</ol>

<h3 style="color:#1473e6;">Recommended workflow</h3>
<p><b>Connect → Refresh memory → Settings → Queue → SEO review → Publish → Insights for next ideas.</b></p>

<h3 style="color:#1473e6;">Tips</h3>
<ul>
<li>Dark theme is default (creative-suite style). Toggle Light from the top bar.</li>
<li>Keep Groq keys in Settings or <code>.env</code> — never share them.</li>
<li>GPU Whisper (CUDA) is much faster; fall back to CPU if needed.</li>
<li>If SEO feels off-brand, refresh channel memory first, then re-process.</li>
</ul>
</body>
</html>
"""


def show_instructions_dialog(parent=None) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"{APP_NAME} — Instructions")
    dialog.resize(720, 640)
    dialog.setMinimumSize(560, 480)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(12)

    title = QLabel("Software guidelines")
    title.setStyleSheet("font-size: 16px; font-weight: 700;")
    layout.addWidget(title)

    browser = QTextBrowser()
    browser.setOpenExternalLinks(True)
    browser.setHtml(GUIDE_HTML)
    layout.addWidget(browser, 1)

    row = QHBoxLayout()
    row.addStretch(1)
    close_btn = QPushButton("Close")
    close_btn.setObjectName("primaryBtn")
    close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    close_btn.clicked.connect(dialog.accept)
    row.addWidget(close_btn)
    layout.addLayout(row)

    dialog.exec()
