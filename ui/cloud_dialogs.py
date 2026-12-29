"""Cloud-mode upgrade / error dialogs and usage ledger — kept out of desktop_app.py."""

from __future__ import annotations

import webbrowser
from typing import Any, Dict, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import TUBEDESK_TRIAL_URL
from core.cloud_client import CloudAPIError, TubeDeskCloudClient, format_pricing_reference
from ui.theme import apply_windows_titlebar, style_dialog


def trial_signup_url(error: Optional[Exception] = None) -> str:
    from_payload = getattr(error, "upgrade_url", None) if error else None
    if isinstance(from_payload, str) and from_payload.strip():
        return from_payload.strip()
    return TUBEDESK_TRIAL_URL or "https://tubedesk-cloud.vercel.app/auth"


def show_cloud_api_error(parent: Optional[QWidget], error: Exception) -> None:
    """Map CloudAPIError / HTTP failures to a clear modal with upgrade CTA when needed."""
    status = getattr(error, "status_code", 0) or 0
    code = getattr(error, "code", "") or ""
    message = str(error) or "Cloud request failed."
    upgrade = trial_signup_url(error)

    if status == 401 or code == "unauthorized":
        QMessageBox.warning(
            parent,
            "Invalid TubeDesk API Key",
            "Your TubeDesk API key is missing, invalid, or revoked.\n\n"
            "Open Settings → AI & Connections → TubeDesk Cloud, "
            "paste a valid td_live_… key, then click Verify Key.",
        )
        return

    if status == 402 or code == "payment_required":
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Trial Expired / Credits Exhausted")
        box.setText(
            "Your TubeDesk Cloud trial has ended or you have 0 credits remaining.\n\n"
            f"{message}"
        )
        box.setInformativeText("Upgrade or start a new plan to continue using Cloud mode.")
        upgrade_btn = box.addButton("Get Key / Upgrade", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Use Your Own AI Key", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is upgrade_btn:
            from core.net_guard import safe_open_url

            safe_open_url(upgrade)
        return

    if status == 429 or code == "quota_exceeded":
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Cloud Quota Exceeded")
        box.setText("TubeDesk Cloud rate limit or quota exceeded (HTTP 429).")
        box.setInformativeText(message)
        upgrade_btn = box.addButton("View Plans", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("OK", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is upgrade_btn:
            from core.net_guard import safe_open_url

            safe_open_url(upgrade)
        return

    if status == 413 or code == "payload_too_large":
        QMessageBox.warning(
            parent,
            "Upload Too Large",
            f"{message}\n\n"
            "Cloud accepts up to 4.2 MB of audio per request. "
            "Try a shorter clip or switch to Your Own AI Key for long videos.",
        )
        return

    if status == 408 or code == "timeout":
        QMessageBox.warning(
            parent,
            "Cloud Timeout",
            "The TubeDesk Cloud request timed out.\n\n"
            "Check your network, try again, or switch to Your Own AI Key in Settings.",
        )
        return

    QMessageBox.warning(
        parent,
        "TubeDesk Cloud Error",
        f"{message}\n\nYou can switch to Your Own AI Key in Settings to keep working offline.",
    )


def is_cloud_api_error(exc: Exception) -> bool:
    return isinstance(exc, CloudAPIError) or getattr(exc, "status_code", None) in (
        401,
        402,
        413,
        429,
        408,
    )


def _cell(text: Any) -> QTableWidgetItem:
    item = QTableWidgetItem("" if text is None else str(text))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class CloudUsageDialog(QDialog):
    """Usage & Cost Breakdown — owner, keys, remaining credits, recent ledger."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        api_key: str = "",
        base_url: Optional[str] = None,
        status: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Usage & Cost Breakdown")
        self.resize(860, 560)
        self._api_key = api_key
        self._base_url = base_url
        self._dialog_theme = style_dialog(self, parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.lbl_summary = QLabel("Loading account…")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setObjectName("engineBillingBanner")
        layout.addWidget(self.lbl_summary)

        self.lbl_pricing = QLabel(format_pricing_reference(status))
        self.lbl_pricing.setWordWrap(True)
        layout.addWidget(self.lbl_pricing)

        layout.addWidget(QLabel("Per-key spend (all keys on this account)"))
        self.tbl_keys = QTableWidget(0, 5)
        self.tbl_keys.setHorizontalHeaderLabels(["Label", "Preview", "Status", "Credits spent", "Last used"])
        self.tbl_keys.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_keys.verticalHeader().setVisible(False)
        self.tbl_keys.setAlternatingRowColors(True)
        layout.addWidget(self.tbl_keys)

        layout.addWidget(QLabel("Recent usage & cost log"))
        self.tbl_events = QTableWidget(0, 7)
        self.tbl_events.setHorizontalHeaderLabels(
            ["Time", "Key Used", "Skill", "Video/Job", "Action", "Credits", "Status"]
        )
        self.tbl_events.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_events.verticalHeader().setVisible(False)
        self.tbl_events.setAlternatingRowColors(True)
        layout.addWidget(self.tbl_events, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.clicked.connect(self.reload)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        if status:
            self._paint_status(status)
        self.reload()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        apply_windows_titlebar(self, self._dialog_theme != "light")

    def _paint_status(self, status: Dict[str, Any]) -> None:
        owner = status.get("owner") if isinstance(status.get("owner"), dict) else {}
        key = status.get("key") if isinstance(status.get("key"), dict) else {}
        email = owner.get("email") or "—"
        label = key.get("label") or "—"
        preview = key.get("preview") or "—"
        credits = status.get("credits_remaining")
        plan = status.get("plan") or "—"
        trial = "trial active" if status.get("trial_active") else "paid / inactive trial"
        ends = status.get("trial_ends_at") or ""
        trial_txt = f"{trial}" + (f" · ends {ends[:19]}" if ends else "")
        spent = key.get("credits_spent_by_this_key")
        self.lbl_summary.setText(
            f"Account: {email}    ·    Active key: '{label}' ({preview})"
            f"    ·    Remaining: {credits if credits is not None else '—'} credits"
            f"    ·    Plan: {plan} ({trial_txt})"
            + (f"    ·    This key spent: {spent} cr" if spent is not None else "")
        )
        self.lbl_pricing.setText(format_pricing_reference(status))

    def reload(self) -> None:
        if not self._api_key:
            self.lbl_summary.setText("No TubeDesk API key saved. Paste a td_live_… key in Settings and verify it.")
            return
        try:
            client = TubeDeskCloudClient(api_key=self._api_key, base_url=self._base_url)
            status = client.get_account_status()
            usage = client.get_usage_history(limit=25)
        except Exception as e:
            show_cloud_api_error(self, e if isinstance(e, CloudAPIError) else CloudAPIError(str(e)))
            self.lbl_summary.setText(f"Could not load usage: {e}")
            return

        self._paint_status(status)
        keys = usage.get("key_breakdown") or []
        self.tbl_keys.setRowCount(len(keys))
        for row, item in enumerate(keys):
            self.tbl_keys.setItem(row, 0, _cell(item.get("label")))
            self.tbl_keys.setItem(row, 1, _cell(item.get("preview")))
            self.tbl_keys.setItem(row, 2, _cell(item.get("status")))
            self.tbl_keys.setItem(row, 3, _cell(item.get("credits_spent")))
            self.tbl_keys.setItem(row, 4, _cell(item.get("last_used_at")))

        events = usage.get("events") or []
        self.tbl_events.setRowCount(len(events))
        for row, ev in enumerate(events):
            key_used = ev.get("api_key_label") or ev.get("api_key_preview") or ev.get("api_key_id")
            self.tbl_events.setItem(row, 0, _cell(ev.get("created_at")))
            self.tbl_events.setItem(row, 1, _cell(key_used))
            slug = str(ev.get("skill_slug") or "").strip()
            self.tbl_events.setItem(row, 2, _cell(slug or ev.get("action") or "—"))
            self.tbl_events.setItem(row, 3, _cell(ev.get("job_title")))
            self.tbl_events.setItem(row, 4, _cell(ev.get("action")))
            self.tbl_events.setItem(row, 5, _cell(ev.get("credits_charged")))
            self.tbl_events.setItem(row, 6, _cell(ev.get("status")))


def show_cloud_usage_dialog(
    parent: Optional[QWidget],
    *,
    api_key: str,
    base_url: Optional[str] = None,
    status: Optional[Dict[str, Any]] = None,
) -> None:
    dlg = CloudUsageDialog(parent, api_key=api_key, base_url=base_url, status=status)
    dlg.exec()
