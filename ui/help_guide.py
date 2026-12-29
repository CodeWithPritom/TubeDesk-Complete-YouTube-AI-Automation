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

from config import APP_VERSION
from ui.theme import APP_NAME, APP_SUBTITLE, DARK, LIGHT, apply_windows_titlebar, style_dialog

GITHUB_REPO_URL = "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation"
GITHUB_LICENSE_URL = f"{GITHUB_REPO_URL}/blob/main/LICENSE"
GITHUB_ISSUES_URL = f"{GITHUB_REPO_URL}/issues"


def _build_third_party_notices_html(theme: str) -> str:
    pal = LIGHT if theme == "light" else DARK
    heading = "#1d1d1d" if theme == "light" else "#ffffff"
    return f"""
<html>
<body style="font-family: 'Segoe UI'; color: {pal['text']}; font-size: 13px; line-height: 1.5; background-color: {pal['bg_input']};">
<h2 style="color:{heading};">Open Source &amp; Third-Party Notices</h2>
<p style="color:{pal['text_secondary']};">
  <b>{APP_NAME} v{APP_VERSION}</b> is open-source software licensed under the <b>MIT License</b>
  (Copyright &copy; 2026 Arup Bhowmik Pritom).
  <br><a href="{GITHUB_REPO_URL}" style="color:#1473e6;">{GITHUB_REPO_URL}</a>
</p>
<h3 style="color:#1473e6;">Core Open-Source Libraries</h3>
<ul>
  <li><b>PyQt6</b> (Riverbank Computing) — Desktop UI framework (GPL v3 / Commercial)</li>
  <li><b>faster-whisper &amp; CTranslate2</b> — Fast local speech transcription (MIT)</li>
  <li><b>FFmpeg / imageio-ffmpeg</b> — Video, audio &amp; 9:16 Shorts processing (LGPL / GPL)</li>
  <li><b>FastAPI &amp; Uvicorn</b> — Local Growth Studio API server (MIT / BSD-3)</li>
  <li><b>httpx</b> — Async &amp; sync HTTP client (BSD-3)</li>
  <li><b>Pillow</b> — Thumbnail processing &amp; 16:9 cropping (HPND / MIT-CMU)</li>
  <li><b>Pydantic</b> — Request &amp; schema validation (MIT)</li>
  <li><b>google-api-python-client &amp; google-auth</b> — YouTube Data API v3 &amp; OAuth2 (Apache-2.0)</li>
  <li><b>Playwright</b> — Optional visible browser thumbnail automation (Apache-2.0)</li>
  <li><b>MoviePy</b> — Video editing helpers (MIT)</li>
  <li><b>Jinja2</b> — Local Growth Studio HTML templates (BSD-3)</li>
  <li><b>psutil</b> — Hardware / RAM monitoring (BSD-3)</li>
</ul>
<p style="color:{pal['text_secondary']}; font-size: 12px;">
  Each third-party component remains copyright of its respective authors and subject to its own license terms.
</p>
</body>
</html>
"""


def show_third_party_notices_dialog(parent=None) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"{APP_NAME} — Third-Party Open-Source Notices")
    dialog.resize(660, 520)
    dialog.setMinimumSize(500, 380)
    theme = style_dialog(dialog, parent)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(12)

    title = QLabel("Third-Party Open-Source Notices")
    title.setStyleSheet("font-size: 16px; font-weight: 700;")
    layout.addWidget(title)

    browser = QTextBrowser()
    browser.setOpenExternalLinks(True)
    browser.setHtml(_build_third_party_notices_html(theme))
    layout.addWidget(browser, 1)

    row = QHBoxLayout()
    oss_link = QLabel(f'<a href="{GITHUB_LICENSE_URL}" style="color:#1473e6;">View MIT License on GitHub</a>')
    oss_link.setOpenExternalLinks(True)
    row.addWidget(oss_link)
    row.addStretch(1)
    close_btn = QPushButton("Close")
    close_btn.setObjectName("primaryBtn")
    close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    close_btn.clicked.connect(dialog.accept)
    row.addWidget(close_btn)
    layout.addLayout(row)

    apply_windows_titlebar(dialog, theme != "light")
    dialog.exec()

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

<h3 style="color:#1473e6;">8. Supported Languages &amp; Fallback</h3>
<ul>
<li><b>Transcription (Whisper):</b> 99+ languages (auto-detected per video by default).</li>
<li><b>AI SEO &amp; Growth Studio:</b> 50+ languages plus mixed styles (Banglish, Hinglish, Spanglish).</li>
<li><b>If misdetected or unsupported:</b> Upgrade local Whisper to <code>large-v3-turbo</code> (or Cloud Whisper), pick a manual Video Language override in <b>Settings → Advanced</b>, or paste/import your own <code>.srt</code> / summary directly in the <b>SEO</b> tab.</li>
</ul>
</body>
</html>
"""


def _build_language_guide_html(theme: str) -> str:
    from core.language_support import SUPPORTED_LANGUAGES_GUIDE_DATA as G

    pal = LIGHT if theme == "light" else DARK
    heading = "#1d1d1d" if theme == "light" else "#ffffff"
    steps_html = "".join(f"<li>{step}</li>" for step in G["fallback_steps"])
    return f"""
<html>
<body style="font-family: 'Segoe UI', 'Nirmala UI', 'Noto Sans Bengali', sans-serif; color: {pal['text']}; font-size: 13px; line-height: 1.55; background-color: {pal['bg_input']};">
<h2 style="color:{heading};">Supported Languages &amp; Fallback Guide</h2>
<p style="color:{pal['text_secondary']};">
  TubeDesk detects each video's spoken language dynamically by default so multilingual channels
  (e.g. English + Bengali + Spanish) work automatically without forcing one language on every video.
</p>

<h3 style="color:#1473e6;">Transcription (Whisper)</h3>
<p>{G['whisper_summary']}</p>
<ul>
  <li><b>Tier 1 (Highest Accuracy):</b> {G['tier1']}</li>
  <li><b>Tier 2 (Regional / Supported):</b> {G['tier2']}</li>
</ul>

<h3 style="color:#1473e6;">AI SEO, Packaging &amp; Growth Studio</h3>
<p>{G['seo_summary']}</p>

<h3 style="color:#1473e6;">What to do if your language is misdetected or unsupported</h3>
<ol>
  {steps_html}
</ol>
<p style="color:{pal['text_secondary']}; font-size: 12px;">
  Tip: For Bengali channels, TubeDesk includes a smart Devanagari/Bangla disambiguation guard that
  automatically retries once with Bengali when phonetic Bangla is misdetected as Hindi.
</p>
</body>
</html>
"""


def show_language_guide_dialog(parent=None) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"{APP_NAME} — Supported Languages & Fallback Guide")
    dialog.resize(660, 480)
    dialog.setMinimumSize(480, 360)
    theme = style_dialog(dialog, parent)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(12)

    title = QLabel("Supported Languages & Fallback Guide")
    title.setStyleSheet("font-size: 16px; font-weight: 700;")
    layout.addWidget(title)

    browser = QTextBrowser()
    browser.setOpenExternalLinks(True)
    browser.setHtml(_build_language_guide_html(theme))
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
    oss_link = QLabel(
        f'<a href="{GITHUB_REPO_URL}" style="color:#1473e6; text-decoration:none;">'
        f'Open Source &middot; MIT License</a>'
    )
    oss_link.setOpenExternalLinks(True)
    row.addWidget(oss_link)
    row.addStretch(1)
    close_btn = QPushButton("Close")
    close_btn.setObjectName("primaryBtn")
    close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    close_btn.clicked.connect(dialog.accept)
    row.addWidget(close_btn)
    layout.addLayout(row)

    apply_windows_titlebar(dialog, theme != "light")
    dialog.exec()
