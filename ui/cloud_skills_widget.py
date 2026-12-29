"""Cloud Creator Skills panel — browse/run skills off the GUI thread.

Network work stays in QThread workers. 401/402/429 dialogs are shown on the
main thread via ``ui.cloud_dialogs.show_cloud_api_error``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import EXECUTION_MODE_CLOUD, TUBEDESK_TRIAL_URL
from core.channel_memory import get_channel_memory_store
from core.cloud_client import CloudAPIError, TubeDeskCloudClient
from core.user_settings import get_execution_mode, load_user_settings
from ui.cloud_dialogs import show_cloud_api_error

PREVIEW_SKILLS: List[Dict[str, Any]] = [
    {
        "slug": "viral-seo-pack",
        "name": "Viral SEO Pack",
        "category": "seo",
        "description": "High-CTR title, description, tags, chapters, and thumbnail prompt.",
        "credit_cost": 2,
    },
    {
        "slug": "retention-hook-doctor",
        "name": "Retention Hook Doctor",
        "category": "retention",
        "description": "Diagnose the first 30 seconds and rewrite a stronger cold open.",
        "credit_cost": 2,
    },
    {
        "slug": "shorts-clip-finder",
        "name": "Shorts Clip Finder",
        "category": "repurpose",
        "description": "Find short-form moments with timestamps, captions, and why they travel.",
        "credit_cost": 3,
    },
    {
        "slug": "thumbnail-art-director",
        "name": "Thumbnail Art Director",
        "category": "thumbnail",
        "description": "Art-direct a 16:9 thumbnail: composition, emotion, overlay text, prompt.",
        "credit_cost": 2,
    },
    {
        "slug": "script-broll-architect",
        "name": "Script & B-Roll Architect",
        "category": "scripting",
        "description": "Turn a topic or transcript into a structured script and B-roll shot list.",
        "credit_cost": 4,
    },
    {
        "slug": "multi-lang-repurpose",
        "name": "Multi-Language Repurposer",
        "category": "repurpose",
        "description": "Repurpose one video into global multi-language title, description, and caption packs.",
        "credit_cost": 3,
    },
]


def format_skill_result(result: Any) -> str:
    """Render a structured skill payload as readable markdown."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, (int, float, bool)):
        return str(result)
    if isinstance(result, list):
        lines = []
        for item in result:
            if isinstance(item, (dict, list)):
                nested = format_skill_result(item)
                lines.append(nested if nested.startswith("-") else f"- {nested}")
            else:
                lines.append(f"- {item}")
        return "\n".join(lines)
    if isinstance(result, dict):
        blocks: List[str] = []
        for key, value in result.items():
            label = str(key).replace("_", " ").strip().title()
            if isinstance(value, dict):
                blocks.append(f"## {label}\n{format_skill_result(value)}")
            elif isinstance(value, list):
                blocks.append(f"## {label}\n{format_skill_result(value)}")
            else:
                text = "" if value is None else str(value).strip()
                blocks.append(f"## {label}\n{text}" if "\n" in text or len(text) > 80 else f"**{label}:** {text}")
        return "\n\n".join(blocks).strip()
    try:
        return json.dumps(result, ensure_ascii=False, indent=2)
    except TypeError:
        return str(result)


def attribution_line(
    *,
    key: Optional[Dict[str, Any]] = None,
    owner: Optional[Dict[str, Any]] = None,
    cost: Optional[Any] = None,
) -> str:
    key = key or {}
    owner = owner or {}
    label = (key.get("label") or "unnamed key").strip()
    preview = (key.get("preview") or "td_live_…").strip()
    email = (owner.get("email") or "unknown account").strip()
    cost_txt = f"{cost} cr" if cost is not None and cost != "" else "— cr"
    return f'Billed to Key: "{label}" ({preview}) • {email} • Cost: {cost_txt}'


class SkillsListWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(object)

    def __init__(self, *, api_key: str, base_url: Optional[str], force_refresh: bool, parent=None):
        super().__init__(parent)
        self._api_key = api_key
        self._base_url = base_url
        self._force_refresh = force_refresh

    def run(self) -> None:
        try:
            client = TubeDeskCloudClient(api_key=self._api_key, base_url=self._base_url)
            payload = client.list_skills(force_refresh=self._force_refresh)
            self.finished_ok.emit(payload)
        except Exception as exc:
            self.failed.emit(exc)


class SkillRunWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(object)

    def __init__(
        self,
        *,
        api_key: str,
        base_url: Optional[str],
        skill_slug: str,
        transcript: str,
        topic: str,
        language: str,
        channel_memory: Dict[str, Any],
        extra_context: str,
        job_title: str,
        parent=None,
    ):
        super().__init__(parent)
        self._api_key = api_key
        self._base_url = base_url
        self._skill_slug = skill_slug
        self._transcript = transcript
        self._topic = topic
        self._language = language
        self._channel_memory = channel_memory
        self._extra_context = extra_context
        self._job_title = job_title

    def run(self) -> None:
        try:
            client = TubeDeskCloudClient(api_key=self._api_key, base_url=self._base_url, timeout=90.0)
            payload = client.run_skill(
                self._skill_slug,
                transcript=self._transcript,
                topic=self._topic,
                language=self._language,
                channel_memory=self._channel_memory,
                extra_context=self._extra_context,
                job_title=self._job_title,
            )
            self.finished_ok.emit(payload)
        except Exception as exc:
            self.failed.emit(exc)


class CloudSkillsPanel(QFrame):
    """SEO-workspace panel for Cloud Creator Skills (or a Local/BYOK preview)."""

    def __init__(self, host: Any, parent: Optional[QWidget] = None):
        super().__init__(parent or host)
        self.host = host
        self.setObjectName("panelCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self._list_worker: Optional[SkillsListWorker] = None
        self._run_worker: Optional[SkillRunWorker] = None
        self._skills: List[Dict[str, Any]] = []
        self._key: Dict[str, Any] = {}
        self._owner: Dict[str, Any] = {}
        self._selected: Optional[Dict[str, Any]] = None
        self._last_slug = ""
        self._last_markdown = ""
        self._last_result: Any = None

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Cloud Creator Skills")
        title.setObjectName("workspaceTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.btn_refresh = QPushButton("Refresh skills")
        self.btn_refresh.setObjectName("ghostBtn")
        self.btn_refresh.clicked.connect(lambda: self.refresh_from_host(force_refresh=True))
        header.addWidget(self.btn_refresh)
        root.addLayout(header)

        self.lbl_hint = QLabel("")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setObjectName("statusLabel")
        root.addWidget(self.lbl_hint)

        self.cards_host = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(8)
        self.cards_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.cards_host)
        scroll.setMinimumHeight(220)
        scroll.setMaximumHeight(360)
        root.addWidget(scroll)

        self.lbl_attribution = QLabel("Select a skill to see which key will be billed.")
        self.lbl_attribution.setWordWrap(True)
        self.lbl_attribution.setObjectName("engineBillingBanner")
        root.addWidget(self.lbl_attribution)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Skill output"))
        out_row.addStretch(1)
        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setObjectName("copyBtn")
        self.btn_copy.clicked.connect(self._copy_output)
        self.btn_save = QPushButton("Save to Bundle")
        self.btn_save.setObjectName("actionBtn")
        self.btn_save.clicked.connect(self._save_output)
        self.btn_send_clips = QPushButton("Send Clips to Shorts Cutter")
        self.btn_send_clips.setObjectName("actionBtn")
        self.btn_send_clips.clicked.connect(self._send_clips)
        self.btn_send_clips.setVisible(False)
        out_row.addWidget(self.btn_copy)
        out_row.addWidget(self.btn_save)
        out_row.addWidget(self.btn_send_clips)
        root.addLayout(out_row)

        self.txt_output = QTextEdit()
        self.txt_output.setReadOnly(True)
        self.txt_output.setMinimumHeight(110)
        self.txt_output.setPlaceholderText("Run a Creator Skill to see formatted output here.")
        root.addWidget(self.txt_output)

        self.refresh_from_host()

    def refresh_from_host(self, force_refresh: bool = False) -> None:
        cloud = get_execution_mode() == EXECUTION_MODE_CLOUD
        self.btn_refresh.setVisible(cloud)
        self.btn_copy.setEnabled(bool(self._last_markdown))
        self.btn_save.setEnabled(bool(self._last_markdown and self._last_slug))
        if hasattr(self, "btn_send_clips"):
            self.btn_send_clips.setVisible(self._last_slug == "shorts-clip-finder" and bool(self._last_markdown))
        if not cloud:
            self._paint_local_preview()
            return
        settings = load_user_settings()
        key = ""
        if hasattr(self.host, "vidstudio_key_input"):
            key = self.host.vidstudio_key_input.text().strip()
        key = key or (settings.get("tubedesk_api_key") or "")
        if not key:
            self.lbl_hint.setText("Cloud Mode is on, but no td_live_… key is saved. Paste and verify a key in Settings.")
            self._render_cards([], runnable=False)
            self.lbl_attribution.setText("Billed to Key: —  •  verify a Cloud Key in Settings")
            return
        self.lbl_hint.setText("Loading Creator Skills unlocked by this Cloud Key…")
        self._start_list_worker(key, settings.get("tubedesk_cloud_url"), force_refresh)

    def _paint_local_preview(self) -> None:
        trial = TUBEDESK_TRIAL_URL or "https://tubedesk-cloud.vercel.app/auth"
        self.lbl_hint.setText(
            "Local / BYOK stays free and default. TubeDesk Cloud Skills are available with 1 Cloud Key "
            f"(3-Day Free Trial): {trial}"
        )
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        card = QFrame()
        card.setObjectName("panelCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        title = QLabel("TubeDesk Cloud Skills")
        title.setStyleSheet("font-weight: 700;")
        layout.addWidget(title)
        names = ", ".join(str(s.get("name")) for s in PREVIEW_SKILLS)
        body = QLabel(
            f"{names}. Each skill shows its exact credit cost and bills a named Cloud Key. "
            "Switch Execution Engine Mode to TubeDesk Cloud when you want to run them."
        )
        body.setWordWrap(True)
        body.setObjectName("statusLabel")
        layout.addWidget(body)
        self.cards_layout.addWidget(card)
        self.cards_layout.addStretch(1)
        self.lbl_attribution.setText(
            "Local / BYOK is active — Creator Skills run only in TubeDesk Cloud and bill the selected key."
        )

    def _start_list_worker(self, api_key: str, base_url: Optional[str], force_refresh: bool) -> None:
        if self._list_worker is not None and self._list_worker.isRunning():
            return
        worker = SkillsListWorker(
            api_key=api_key,
            base_url=base_url,
            force_refresh=force_refresh,
            parent=self,
        )
        worker.finished_ok.connect(self._on_skills_loaded)
        worker.failed.connect(self._on_worker_failed)
        self._list_worker = worker
        worker.start()

    def _on_skills_loaded(self, payload: Dict[str, Any]) -> None:
        self._skills = list(payload.get("skills") or [])
        self._key = payload.get("key") if isinstance(payload.get("key"), dict) else {}
        self._owner = payload.get("owner") if isinstance(payload.get("owner"), dict) else {}
        count = len(self._skills)
        self.lbl_hint.setText(
            f"{count} Creator Skill{'s' if count != 1 else ''} unlocked for this key. "
            "Run uses the selected video transcript and Channel Memory."
        )
        self._render_cards(self._skills, runnable=True)
        preview = self._skills[0] if self._skills else None
        if self._selected:
            self._paint_attribution(self._selected)
        elif preview:
            self._paint_attribution(preview)

    def _render_cards(self, skills: List[Dict[str, Any]], *, runnable: bool) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not skills:
            empty = QLabel("No Creator Skills available for this key yet.")
            empty.setWordWrap(True)
            self.cards_layout.addWidget(empty)
            self.cards_layout.addStretch(1)
            return
        for skill in skills:
            self.cards_layout.addWidget(self._skill_card(skill, runnable=runnable))
        self.cards_layout.addStretch(1)

    def _skill_card(self, skill: Dict[str, Any], *, runnable: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("panelCard")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        top = QHBoxLayout()
        name = QLabel(str(skill.get("name") or skill.get("slug") or "Skill"))
        name.setStyleSheet("font-weight: 700;")
        top.addWidget(name, 1)
        cost = skill.get("credit_cost")
        pill = QLabel(f"{cost} credits" if cost is not None else "credits")
        pill.setObjectName("skillCreditPill")
        pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(pill)
        layout.addLayout(top)

        meta = QLabel(
            f"{skill.get('category') or 'skill'}  ·  {skill.get('description') or ''}"
        )
        meta.setWordWrap(True)
        meta.setObjectName("statusLabel")
        layout.addWidget(meta)

        billed = QLabel(
            attribution_line(key=self._key, owner=self._owner, cost=cost)
            if runnable
            else "Available after you connect 1 Cloud Key."
        )
        billed.setWordWrap(True)
        billed.setMinimumHeight(24)
        billed.setObjectName("engineBillingBanner")
        billed.setProperty("skillCost", cost)
        layout.addWidget(billed)

        btn = QPushButton("Run Skill")
        btn.setObjectName("primaryBtn")
        btn.setMinimumHeight(32)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setEnabled(runnable)
        if runnable:
            btn.clicked.connect(lambda _checked=False, s=skill: self._run_skill(s))
        else:
            btn.setToolTip("Switch to TubeDesk Cloud with a td_live_… key to run this skill.")
        layout.addWidget(btn, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _paint_attribution(self, skill: Dict[str, Any]) -> None:
        self.lbl_attribution.setText(
            attribution_line(key=self._key, owner=self._owner, cost=skill.get("credit_cost"))
        )

    def _host_context(self) -> Dict[str, Any]:
        host = self.host
        idx = -1
        if hasattr(host, "combo_inspect_video"):
            idx = host.combo_inspect_video.currentIndex()
        result = {}
        if hasattr(host, "processed_results") and idx in host.processed_results:
            result = host.processed_results.get(idx) or {}
        transcript = ""
        if hasattr(host, "insp_transcript"):
            transcript = host.insp_transcript.toPlainText().strip()
        if not transcript:
            transcript = str((result.get("transcript") or {}).get("text") or "")
        topic = ""
        if hasattr(host, "insp_title"):
            topic = host.insp_title.text().strip()
        job_title = str(result.get("filename") or topic or "")
        language = ""
        if hasattr(host, "lang_combo"):
            language = host.lang_combo.currentText()
        extra = ""
        if hasattr(host, "insp_desc"):
            extra = host.insp_desc.toPlainText().strip()[:1500]
        bundle = str(result.get("bundle_folder") or "")
        try:
            memory = get_channel_memory_store().load()
        except Exception:
            memory = {}
        return {
            "transcript": transcript,
            "topic": topic,
            "job_title": job_title,
            "language": language,
            "extra_context": extra,
            "bundle_folder": bundle,
            "channel_memory": memory if isinstance(memory, dict) else {},
        }

    def _run_skill(self, skill: Dict[str, Any]) -> None:
        if get_execution_mode() != EXECUTION_MODE_CLOUD:
            return
        if self._run_worker is not None and self._run_worker.isRunning():
            return
        self._selected = skill
        self._paint_attribution(skill)
        ctx = self._host_context()
        if not ctx["transcript"]:
            self.lbl_hint.setText("Select a processed video with a transcript before running a Creator Skill.")
            return
        settings = load_user_settings()
        key = ""
        if hasattr(self.host, "vidstudio_key_input"):
            key = self.host.vidstudio_key_input.text().strip()
        key = key or (settings.get("tubedesk_api_key") or "")
        if not key:
            from ui.ai_connect_dialog import ensure_ai_ready

            if not ensure_ai_ready(self.host, feature_name="Cloud Creator Skills"):
                return
            settings = load_user_settings()
            key = settings.get("tubedesk_api_key") or ""
            if not key:
                return
        self.lbl_hint.setText(f"Running {skill.get('name') or skill.get('slug')}…")
        self._set_run_enabled(False)
        worker = SkillRunWorker(
            api_key=key,
            base_url=settings.get("tubedesk_cloud_url"),
            skill_slug=str(skill.get("slug") or ""),
            transcript=ctx["transcript"],
            topic=ctx["topic"],
            language=ctx["language"],
            channel_memory=ctx["channel_memory"],
            extra_context=ctx["extra_context"],
            job_title=ctx["job_title"],
            parent=self,
        )
        worker.finished_ok.connect(self._on_skill_ran)
        worker.failed.connect(self._on_worker_failed)
        self._run_worker = worker
        worker.start()

    def _on_skill_ran(self, payload: Dict[str, Any]) -> None:
        self._set_run_enabled(True)
        slug = str(payload.get("skill_slug") or (self._selected or {}).get("slug") or "skill")
        self._last_slug = slug
        self._last_result = payload.get("result")
        markdown = format_skill_result(payload.get("result"))
        charged = payload.get("credits_charged")
        remaining = payload.get("credits_remaining")
        header = f"# {slug}\n\nCredits charged: {charged if charged is not None else '—'}  ·  Remaining: {remaining if remaining is not None else '—'}\n\n"
        self._last_markdown = header + markdown
        self.txt_output.setPlainText(self._last_markdown)
        self.btn_copy.setEnabled(True)
        self.btn_save.setEnabled(True)
        self.btn_save.setText(f"Save to Bundle ({slug}.md)")
        self.btn_send_clips.setVisible(slug == "shorts-clip-finder")
        key = payload.get("key") if isinstance(payload.get("key"), dict) else self._key
        owner = payload.get("owner") if isinstance(payload.get("owner"), dict) else self._owner
        self._key = key or self._key
        self._owner = owner or self._owner
        cost = charged if charged is not None else (self._selected or {}).get("credit_cost")
        self.lbl_attribution.setText(attribution_line(key=self._key, owner=self._owner, cost=cost))
        self.lbl_hint.setText(f"{slug} finished. Output is ready to copy or save into the video bundle.")
        host_status = getattr(self.host, "_cloud_account_status", None)
        if isinstance(host_status, dict) and remaining is not None:
            host_status["credits_remaining"] = remaining
            self.host._cloud_account_status = host_status
        if hasattr(self.host, "_refresh_cloud_status_bar"):
            self.host._refresh_cloud_status_bar(force=True)

    def _on_worker_failed(self, error: object) -> None:
        self._set_run_enabled(True)
        err = error if isinstance(error, Exception) else CloudAPIError(str(error))
        self.lbl_hint.setText(str(err))
        show_cloud_api_error(self, err if isinstance(err, CloudAPIError) else CloudAPIError(str(err)))

    def _set_run_enabled(self, enabled: bool) -> None:
        for i in range(self.cards_layout.count()):
            widget = self.cards_layout.itemAt(i).widget()
            if widget is None:
                continue
            for btn in widget.findChildren(QPushButton):
                if btn.text() == "Run Skill" and get_execution_mode() == EXECUTION_MODE_CLOUD:
                    btn.setEnabled(enabled)

    def _copy_output(self) -> None:
        text = self.txt_output.toPlainText().strip()
        if not text:
            return
        if hasattr(self.host, "_copy_to_clipboard"):
            self.host._copy_to_clipboard(text, "Skill output")
            return
        from PyQt6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)

    def _save_output(self) -> None:
        text = self.txt_output.toPlainText().strip()
        slug = self._last_slug or "skill"
        if not text:
            return
        bundle = self._host_context().get("bundle_folder") or ""
        if not bundle or not Path(bundle).is_dir():
            self.lbl_hint.setText("Process a video first so this skill can be saved into its bundle folder.")
            return
        path = Path(bundle) / f"{slug}.md"
        path.write_text(text, encoding="utf-8")
        self.lbl_hint.setText(f"Saved {path.name} to the video bundle.")

    def _send_clips(self) -> None:
        from core.shorts_cutter import parse_skill_clips

        clips = parse_skill_clips(self._last_result if self._last_result is not None else self._last_markdown)
        if not clips:
            clips = parse_skill_clips(self.txt_output.toPlainText())
        if not clips:
            self.lbl_hint.setText("No timestamped clips were found in the Shorts Clip Finder output.")
            return
        opener = getattr(self.host, "_open_shorts_cutter", None)
        if callable(opener):
            opener(clips=clips)
            return
        self.lbl_hint.setText("Shorts Cutter is not available in this window.")
