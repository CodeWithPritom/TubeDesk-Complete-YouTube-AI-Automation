"""Unified Account & Plan card for TubeDesk Cloud — 1-click browser login + live analytics."""

from __future__ import annotations

import os
import time
import webbrowser
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QSize, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import EXECUTION_MODE_CLOUD, EXECUTION_MODE_LOCAL, TUBEDESK_CLOUD_URL, TUBEDESK_TRIAL_URL
from core.cloud_browser_auth import DesktopCloudAuthError, start_desktop_cloud_login
from core.cloud_client import TubeDeskCloudClient, format_pricing_reference
from core.user_settings import load_user_settings, mask_api_key, save_user_settings
from ui.icons import svg_icon
from ui.theme import Tokens


class CloudBrowserAuthWorker(QThread):
    finished_ok = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, base_url: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.base_url = base_url
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            payload = start_desktop_cloud_login(
                base_url=self.base_url,
                open_browser=True,
                check_cancel=lambda: self._cancel,
            )
            self.finished_ok.emit(payload)
        except DesktopCloudAuthError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))


_OFFLINE_ERR_TOKENS = (
    "network error",
    "timed out",
    "timeout",
    "getaddrinfo",
    "name or service not known",
    "connection",
    "unreachable",
    "dns",
    "errno 11001",
    "connecterror",
    "remoteprotocolerror",
)


def is_offline_error(err: Any) -> bool:
    """Return True when an exception or message represents a network/DNS/timeout outage."""
    code = str(getattr(err, "code", "") or "").strip().lower()
    if code in ("network", "timeout"):
        return True
    msg = str(err or "").strip().lower()
    return any(tok in msg for tok in _OFFLINE_ERR_TOKENS)


class _AccountRefreshWorker(QThread):
    finished_ok = pyqtSignal(dict, dict)
    failed = pyqtSignal(str)
    failed_detail = pyqtSignal(str, bool)

    def __init__(self, api_key: str, base_url: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.api_key = api_key
        self.base_url = base_url

    def run(self) -> None:
        try:
            client = TubeDeskCloudClient(api_key=self.api_key, base_url=self.base_url, timeout=12.0)
            status = client.get_account_status()
            usage = client.get_usage_history(limit=25)
            self.finished_ok.emit(status if isinstance(status, dict) else {}, usage if isinstance(usage, dict) else {})
        except Exception as exc:
            offline = is_offline_error(exc)
            self.failed_detail.emit(str(exc), offline)
            self.failed.emit(str(exc))


def summarize_usage_breakdown(events: List[Dict[str, Any]]) -> Dict[str, int]:
    """Group credit spend by creator-facing feature category."""
    buckets: Dict[str, int] = {
        "SEO": 0,
        "Thumbnails": 0,
        "Transcription": 0,
        "Skills": 0,
        "Profile Optimize": 0,
    }
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        credits = int(ev.get("credits_charged") or 0)
        if credits <= 0:
            continue
        action = str(ev.get("action") or "").lower()
        slug = str(ev.get("skill_slug") or "").lower()
        if "profile" in action or "optimize" in action:
            buckets["Profile Optimize"] += credits
        elif "thumb" in action:
            buckets["Thumbnails"] += credits
        elif "transcri" in action:
            buckets["Transcription"] += credits
        elif slug or "skill" in action:
            buckets["Skills"] += credits
        elif "seo" in action:
            buckets["SEO"] += credits
        else:
            buckets["Skills"] += credits
    return buckets


class AccountPlanCard(QGroupBox):
    """Single consolidated Cloud account, 1-click browser login, and credit analytics card."""

    ONLINE_REFRESH_MS = 90_000
    OFFLINE_REFRESH_MS = 30_000
    FOCUS_THROTTLE_SECONDS = 25.0

    def __init__(self, win: Any, parent: Optional[QWidget] = None):
        super().__init__("Account && Plan — TubeDesk Cloud", parent)
        self.win = win
        self._auth_worker: Optional[CloudBrowserAuthWorker] = None
        self._refresh_worker: Optional[_AccountRefreshWorker] = None
        self._manual_open = False
        self._paused_mode = False
        self._is_offline = False
        self._last_refresh_attempt_monotonic = 0.0
        self._last_refresh_silent = False
        self._closing = False
        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.timeout.connect(self._on_heartbeat_tick)
        settings = load_user_settings()

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # ── Paused Compact Strip (shown in Mode 2 Hybrid & Mode 3 Offline) ──
        self.paused_strip = QFrame()
        self.paused_strip.setObjectName("panelCard")
        ps_lay = QHBoxLayout(self.paused_strip)
        ps_lay.setContentsMargins(12, 10, 12, 10)
        ps_lay.setSpacing(10)
        ps_col = QVBoxLayout()
        ps_col.setSpacing(2)
        self.lbl_paused_title = QLabel("TubeDesk Cloud: PAUSED (0 credits used)")
        self.lbl_paused_title.setStyleSheet("font-weight: 700; color: #94a3b8;")
        ps_col.addWidget(self.lbl_paused_title)
        self.lbl_paused_sub = QLabel(
            "No Cloud credits are being used while in Local/BYO mode."
        )
        self.lbl_paused_sub.setObjectName("statusLabel")
        self.lbl_paused_sub.setWordWrap(True)
        ps_col.addWidget(self.lbl_paused_sub)
        ps_lay.addLayout(ps_col, 1)
        self.btn_switch_to_cloud = QPushButton("Switch to Cloud")
        self.btn_switch_to_cloud.setObjectName("actionBtn")
        self.btn_switch_to_cloud.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_switch_to_cloud.clicked.connect(self._request_switch_to_cloud)
        ps_lay.addWidget(self.btn_switch_to_cloud)
        self.paused_strip.setVisible(False)
        root.addWidget(self.paused_strip)

        # ── Signed-Out Panel ─────────────────────────────────────
        self.signed_out_panel = QFrame()
        self.signed_out_panel.setObjectName("panelCard")
        so_lay = QVBoxLayout(self.signed_out_panel)
        so_lay.setContentsMargins(12, 12, 12, 12)
        so_lay.setSpacing(8)

        so_desc = QLabel(
            "One single TubeDesk Cloud sign-in powers AI SEO, Thumbnails, Cloud Skills, "
            "and 1-click YouTube uploads — zero API setup needed."
        )
        so_desc.setObjectName("statusLabel")
        so_desc.setWordWrap(True)
        so_lay.addWidget(so_desc)

        so_btns = QHBoxLayout()
        self.btn_sign_in_browser = QPushButton("Sign in with TubeDesk Cloud (1-Click)")
        self.btn_sign_in_browser.setObjectName("primaryBtn")
        self.btn_sign_in_browser.setIcon(svg_icon("cloud", "#ffffff", 16))
        self.btn_sign_in_browser.setIconSize(QSize(16, 16))
        self.btn_sign_in_browser.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sign_in_browser.clicked.connect(self.start_browser_login)
        so_btns.addWidget(self.btn_sign_in_browser)

        self.btn_cancel_browser = QPushButton("Cancel")
        self.btn_cancel_browser.setVisible(False)
        self.btn_cancel_browser.clicked.connect(self.cancel_browser_login)
        so_btns.addWidget(self.btn_cancel_browser)

        self.btn_create_account = QPushButton("Create Free Account (100 Credits)")
        self.btn_create_account.setObjectName("ghostBtn")
        self.btn_create_account.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_create_account.clicked.connect(
            lambda: self._open_url_safe(TUBEDESK_TRIAL_URL or "https://tubedesk-cloud.vercel.app/auth?mode=signup")
        )
        so_btns.addWidget(self.btn_create_account)
        so_btns.addStretch(1)
        so_lay.addLayout(so_btns)

        self.lbl_browser_auth_status = QLabel("")
        self.lbl_browser_auth_status.setObjectName("statusLabel")
        self.lbl_browser_auth_status.setWordWrap(True)
        so_lay.addWidget(self.lbl_browser_auth_status)
        root.addWidget(self.signed_out_panel)

        # ── Signed-In Panel ──────────────────────────────────────
        self.signed_in_panel = QFrame()
        self.signed_in_panel.setObjectName("panelCard")
        si_lay = QVBoxLayout(self.signed_in_panel)
        si_lay.setContentsMargins(12, 12, 12, 12)
        si_lay.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.lbl_account_email = QLabel("Signed in")
        self.lbl_account_email.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.lbl_account_email.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.lbl_account_email.setMinimumWidth(0)
        top_row.addWidget(self.lbl_account_email, 1)

        self.lbl_plan_badge = QLabel("Free Trial")
        self.lbl_plan_badge.setObjectName("skillCreditPill")
        self.lbl_plan_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_plan_badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        top_row.addWidget(self.lbl_plan_badge)
        si_lay.addLayout(top_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.btn_refresh_account = QPushButton("Refresh")
        self.btn_refresh_account.setObjectName("ghostBtn")
        self.btn_refresh_account.setMinimumWidth(78)
        self.btn_refresh_account.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_refresh_account.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_account.clicked.connect(lambda: self.refresh_account_async(silent=False, force=True))
        action_row.addWidget(self.btn_refresh_account)

        self.btn_upgrade_plan = QPushButton("Upgrade Plan")
        self.btn_upgrade_plan.setObjectName("actionBtn")
        self.btn_upgrade_plan.setMinimumWidth(110)
        self.btn_upgrade_plan.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_upgrade_plan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_upgrade_plan.clicked.connect(self._open_upgrade)
        action_row.addWidget(self.btn_upgrade_plan)

        self.btn_sign_out = QPushButton("Sign Out")
        self.btn_sign_out.setObjectName("ghostBtn")
        self.btn_sign_out.setMinimumWidth(86)
        self.btn_sign_out.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_sign_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sign_out.clicked.connect(self._sign_out)
        action_row.addWidget(self.btn_sign_out)
        action_row.addStretch(1)
        si_lay.addLayout(action_row)

        self.lbl_sync_status = QLabel("")
        self.lbl_sync_status.setObjectName("statusLabel")
        self.lbl_sync_status.setWordWrap(True)
        self.lbl_sync_status.setVisible(False)
        si_lay.addWidget(self.lbl_sync_status)

        # Trial Progress Box
        self.trial_box = QWidget()
        tb_lay = QVBoxLayout(self.trial_box)
        tb_lay.setContentsMargins(0, 0, 0, 0)
        tb_lay.setSpacing(4)
        self.lbl_trial_credits = QLabel("Used 0 / 100 Free Credits • 100 remaining")
        self.lbl_trial_credits.setStyleSheet("font-weight: 600;")
        tb_lay.addWidget(self.lbl_trial_credits)
        self.bar_trial_credits = QProgressBar()
        self.bar_trial_credits.setRange(0, 100)
        self.bar_trial_credits.setValue(0)
        tb_lay.addWidget(self.bar_trial_credits)
        self.lbl_trial_countdown = QLabel("")
        self.lbl_trial_countdown.setObjectName("statusLabel")
        tb_lay.addWidget(self.lbl_trial_countdown)
        si_lay.addWidget(self.trial_box)

        # Paid / Usage Breakdown Analytics Box
        self.analytics_box = QWidget()
        ab_lay = QVBoxLayout(self.analytics_box)
        ab_lay.setContentsMargins(0, 0, 0, 0)
        ab_lay.setSpacing(6)
        self.lbl_paid_summary = QLabel("Credits remaining: —")
        self.lbl_paid_summary.setStyleSheet("font-weight: 600;")
        ab_lay.addWidget(self.lbl_paid_summary)

        breakdown_grid = QGridLayout()
        breakdown_grid.setHorizontalSpacing(6)
        breakdown_grid.setVerticalSpacing(6)
        self._bucket_labels: Dict[str, QLabel] = {}
        for idx, bucket in enumerate(("SEO", "Thumbnails", "Transcription", "Skills", "Profile Optimize")):
            pill = QLabel(f"{bucket}: 0 cr")
            pill.setStyleSheet(
                "background: rgba(20,115,230,0.12); border: 1px solid #3e3e3e; "
                "border-radius: 4px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
            )
            breakdown_grid.addWidget(pill, idx // 3, idx % 3)
            self._bucket_labels[bucket] = pill
        breakdown_grid.setColumnStretch(3, 1)
        ab_lay.addLayout(breakdown_grid)

        self.tbl_recent_usage = QTableWidget(0, 4)
        self.tbl_recent_usage.setHorizontalHeaderLabels(["Time", "Feature", "Video / Job", "Credits"])
        self.tbl_recent_usage.verticalHeader().setVisible(False)
        self.tbl_recent_usage.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_recent_usage.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_recent_usage.setMaximumHeight(135)
        ab_lay.addWidget(self.tbl_recent_usage)
        si_lay.addWidget(self.analytics_box)

        self.btn_view_cloud_usage = QPushButton("Full Usage Ledger")
        self.btn_view_cloud_usage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_view_cloud_usage.clicked.connect(win._open_cloud_usage_dialog)
        win.btn_view_cloud_usage = self.btn_view_cloud_usage
        si_lay.addWidget(self.btn_view_cloud_usage, 0, Qt.AlignmentFlag.AlignLeft)
        root.addWidget(self.signed_in_panel)

        # ── Collapsed Manual Key Fallback (compatibility preserved) ──
        self.btn_toggle_manual = QPushButton("Or paste Cloud Key manually ▸")
        self.btn_toggle_manual.setObjectName("ghostBtn")
        self.btn_toggle_manual.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_manual.clicked.connect(self._toggle_manual)
        root.addWidget(self.btn_toggle_manual, 0, Qt.AlignmentFlag.AlignLeft)

        win.cloud_engine_panel = QFrame()
        win.cloud_engine_panel.setObjectName("panelCard")
        cloud_layout = QVBoxLayout(win.cloud_engine_panel)
        cloud_layout.setContentsMargins(10, 10, 10, 10)
        cloud_layout.setSpacing(6)
        cloud_layout.addWidget(QLabel("TubeDesk Cloud Key"))
        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        win.vidstudio_key_input = QLineEdit()
        win.vidstudio_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        win.vidstudio_key_input.setPlaceholderText("td_live_…")
        win.vidstudio_key_input.setMinimumWidth(100)
        win.vidstudio_key_input.setText(settings.get("tubedesk_api_key") or "")
        key_row.addWidget(win.vidstudio_key_input, 1)
        win.btn_toggle_vidstudio_key = QPushButton("Show")
        win.btn_toggle_vidstudio_key.setMinimumWidth(72)
        win.btn_toggle_vidstudio_key.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        win.btn_toggle_vidstudio_key.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_toggle_vidstudio_key.clicked.connect(win._toggle_vidstudio_key_visibility)
        key_row.addWidget(win.btn_toggle_vidstudio_key)
        cloud_layout.addLayout(key_row)
        win.lbl_vidstudio_key_masked = QLabel(
            f"Saved: {mask_api_key(settings.get('tubedesk_api_key') or '')}"
            if settings.get("tubedesk_api_key")
            else "No Cloud Key saved yet."
        )
        cloud_layout.addWidget(win.lbl_vidstudio_key_masked)
        m_btns = QHBoxLayout()
        win.btn_verify_vidstudio_key = QPushButton("Verify Key")
        win.btn_verify_vidstudio_key.setObjectName("primaryBtn")
        win.btn_verify_vidstudio_key.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_verify_vidstudio_key.clicked.connect(win._verify_vidstudio_key)
        m_btns.addWidget(win.btn_verify_vidstudio_key)
        win.btn_vidstudio_trial = QPushButton("Get 100 Free Credits")
        win.btn_vidstudio_trial.setCursor(Qt.CursorShape.PointingHandCursor)
        win.btn_vidstudio_trial.clicked.connect(win._open_vidstudio_trial)
        m_btns.addWidget(win.btn_vidstudio_trial)
        m_btns.addStretch(1)
        cloud_layout.addLayout(m_btns)
        win.lbl_cloud_pricing = QLabel(format_pricing_reference(None))
        win.lbl_cloud_pricing.setWordWrap(True)
        cloud_layout.addWidget(win.lbl_cloud_pricing)
        win.lbl_vidstudio_status = QLabel("Cloud status: not verified")
        win.lbl_vidstudio_status.setWordWrap(True)
        cloud_layout.addWidget(win.lbl_vidstudio_status)
        win.cloud_engine_panel.setVisible(False)
        root.addWidget(win.cloud_engine_panel)

        self._sync_signed_in_visibility()

    def _toggle_manual(self) -> None:
        self._manual_open = not self._manual_open
        self.win.cloud_engine_panel.setVisible(self._manual_open)
        self.btn_toggle_manual.setText(
            "Or paste Cloud Key manually ▾" if self._manual_open else "Or paste Cloud Key manually ▸"
        )

    def _request_switch_to_cloud(self) -> None:
        if hasattr(self.win, "_select_engine_mode"):
            self.win._select_engine_mode("cloud")

    def set_paused_mode(self, paused: bool) -> None:
        """Collapse Cloud card into a muted PAUSED strip with zero background polling."""
        self._paused_mode = bool(paused)
        has_key = bool((load_user_settings().get("tubedesk_api_key") or "").strip())
        if self._paused_mode:
            self.stop_auto_refresh()
            self.paused_strip.setVisible(True)
            self.lbl_paused_sub.setText(
                "Signed in — staying ready if you switch back. Zero credits used."
                if has_key
                else "Not signed in. Switch to Mode 1 anytime for zero-setup Cloud AI."
            )
            self.signed_out_panel.setVisible(False)
            self.signed_in_panel.setVisible(False)
            self.btn_toggle_manual.setVisible(False)
            if hasattr(self.win, "cloud_engine_panel"):
                self.win.cloud_engine_panel.setVisible(False)
        else:
            self.paused_strip.setVisible(False)
            self.btn_toggle_manual.setVisible(True)
            self._sync_signed_in_visibility()
            if hasattr(self.win, "cloud_engine_panel"):
                self.win.cloud_engine_panel.setVisible(self._manual_open)
            self.start_auto_refresh()

    def _sync_signed_in_visibility(self) -> None:
        if self._paused_mode:
            return
        has_key = bool((load_user_settings().get("tubedesk_api_key") or "").strip())
        self.signed_out_panel.setVisible(not has_key)
        self.signed_in_panel.setVisible(has_key)

    def _open_url_safe(self, url: str) -> None:
        from core.net_guard import safe_open_url

        safe_open_url(url)

    def _open_upgrade(self) -> None:
        base = (load_user_settings().get("tubedesk_cloud_url") or TUBEDESK_CLOUD_URL or "https://tubedesk-cloud.vercel.app").rstrip("/")
        self._open_url_safe(f"{base}/dashboard")

    def start_browser_login(self) -> None:
        if self._auth_worker and self._auth_worker.isRunning():
            return
        base_url = load_user_settings().get("tubedesk_cloud_url") or TUBEDESK_CLOUD_URL
        self.btn_sign_in_browser.setEnabled(False)
        self.btn_cancel_browser.setVisible(True)
        self.lbl_browser_auth_status.setText("Opening your browser… Approve sign-in to connect automatically.")
        self.lbl_browser_auth_status.setStyleSheet("")
        self._auth_worker = CloudBrowserAuthWorker(base_url=base_url, parent=self)
        self._auth_worker.finished_ok.connect(self._on_browser_login_ok)
        self._auth_worker.failed.connect(self._on_browser_login_fail)
        self._auth_worker.start()

    def cancel_browser_login(self) -> None:
        if self._auth_worker and self._auth_worker.isRunning():
            self._auth_worker.cancel()
            self.lbl_browser_auth_status.setText("Cancelling browser sign-in…")

    def _on_browser_login_ok(self, payload: dict) -> None:
        self.btn_sign_in_browser.setEnabled(True)
        self.btn_cancel_browser.setVisible(False)
        self.lbl_browser_auth_status.setText("Connected!")
        api_key = str(payload.get("api_key") or "")
        if api_key and hasattr(self.win, "vidstudio_key_input"):
            self.win.vidstudio_key_input.setText(api_key)
            self.win.lbl_vidstudio_key_masked.setText(f"Saved: {mask_api_key(api_key)}")
        self._sync_signed_in_visibility()
        self.apply_account_data(
            {
                "owner": {"email": payload.get("email") or ""},
                "plan": payload.get("plan") or "trial",
                "trial_active": payload.get("trial_active", False),
                "trial_ends_at": payload.get("trial_ends_at"),
                "credits_remaining": payload.get("credits_remaining"),
                "credits_limit": payload.get("credits_limit") or 100,
            },
            {"events": []},
        )
        if hasattr(self.win, "_sync_ai_widgets_after_connect"):
            self.win._sync_ai_widgets_after_connect()
        self.refresh_account_async()

    def _on_browser_login_fail(self, err: str) -> None:
        self.btn_sign_in_browser.setEnabled(True)
        self.btn_cancel_browser.setVisible(False)
        self.lbl_browser_auth_status.setText(err)
        self.lbl_browser_auth_status.setStyleSheet(f"color: {Tokens.danger};")

    def _sign_out(self) -> None:
        if QMessageBox.question(self, "Sign out", "Disconnect TubeDesk Cloud from this PC?") != QMessageBox.StandardButton.Yes:
            return
        save_user_settings(execution_mode=EXECUTION_MODE_LOCAL, tubedesk_api_key="")
        if hasattr(self.win, "vidstudio_key_input"):
            self.win.vidstudio_key_input.setText("")
            self.win.lbl_vidstudio_key_masked.setText("No Cloud Key saved yet.")
        if hasattr(self.win, "lbl_vidstudio_status"):
            self.win.lbl_vidstudio_status.setText("Cloud status: not signed in")
            self.win.lbl_vidstudio_status.setStyleSheet("")
        self._sync_signed_in_visibility()
        if hasattr(self.win, "_sync_ai_widgets_after_connect"):
            self.win._sync_ai_widgets_after_connect()

    def start_auto_refresh(self) -> bool:
        """Start silent background Cloud sync heartbeat (skipped in offscreen/CI/self-check)."""
        if self._closing:
            return False
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
            return False
        if os.environ.get("TUBEDESK_SKIP_WIZARD", "").strip() == "1":
            return False
        interval = self.OFFLINE_REFRESH_MS if self._is_offline else self.ONLINE_REFRESH_MS
        self._heartbeat_timer.start(interval)
        return True

    def stop_auto_refresh(self) -> None:
        if self._heartbeat_timer.isActive():
            self._heartbeat_timer.stop()

    def _on_heartbeat_tick(self) -> None:
        if self._closing:
            return
        settings = load_user_settings()
        if (settings.get("execution_mode") or "").strip().lower() != EXECUTION_MODE_CLOUD:
            return
        if not (settings.get("tubedesk_api_key") or "").strip():
            return
        self.refresh_account_async(silent=True, force=True)

    def maybe_refresh_on_focus(self) -> bool:
        return self.refresh_account_async(silent=True, force=False)

    def maybe_refresh_on_settings_open(self) -> bool:
        return self.refresh_account_async(silent=True, force=False)

    def refresh_account_async(self, *, silent: bool = False, force: bool = True) -> bool:
        if self._closing:
            return False
        self._sync_signed_in_visibility()
        settings = load_user_settings()
        key = (settings.get("tubedesk_api_key") or "").strip()
        if not key:
            return False
        if silent and (settings.get("execution_mode") or "").strip().lower() != EXECUTION_MODE_CLOUD:
            return False
        if self._refresh_worker and self._refresh_worker.isRunning():
            return False
        now = time.monotonic()
        if not force and self._last_refresh_attempt_monotonic > 0.0:
            if (now - self._last_refresh_attempt_monotonic) < self.FOCUS_THROTTLE_SECONDS:
                return False
        self._last_refresh_attempt_monotonic = now
        self._last_refresh_silent = silent
        if not silent:
            self.btn_refresh_account.setEnabled(False)
        self._refresh_worker = _AccountRefreshWorker(
            api_key=key,
            base_url=settings.get("tubedesk_cloud_url"),
            parent=self,
        )
        self._refresh_worker.finished_ok.connect(self._on_refresh_ok)
        self._refresh_worker.failed_detail.connect(self._on_refresh_fail)
        self._refresh_worker.start()
        return True

    def _on_refresh_ok(self, status: dict, usage: dict) -> None:
        if self._closing:
            return
        self.btn_refresh_account.setEnabled(True)
        self._is_offline = False
        self.lbl_sync_status.setText("")
        self.lbl_sync_status.setStyleSheet("")
        self.lbl_sync_status.setVisible(False)
        if self._heartbeat_timer.isActive() and self._heartbeat_timer.interval() != self.ONLINE_REFRESH_MS:
            self._heartbeat_timer.setInterval(self.ONLINE_REFRESH_MS)
        self.apply_account_data(status, usage)
        if hasattr(self.win, "_cloud_offline"):
            self.win._cloud_offline = False
        if hasattr(self.win, "_cloud_account_status"):
            self.win._cloud_account_status = status
        if hasattr(self.win, "_refresh_cloud_status_bar"):
            self.win._refresh_cloud_status_bar(force=False)
        else:
            if hasattr(self.win, "_refresh_ai_status_ui"):
                self.win._refresh_ai_status_ui()
            if hasattr(self.win, "_refresh_engine_billing_ui"):
                self.win._refresh_engine_billing_ui()
            if hasattr(self.win, "_refresh_queue_cost_estimate"):
                self.win._refresh_queue_cost_estimate()

    def _on_refresh_fail(self, err: str, is_offline: Optional[bool] = None) -> None:
        if self._closing:
            return
        self.btn_refresh_account.setEnabled(True)
        offline = is_offline_error(err) if is_offline is None else bool(is_offline)
        if offline:
            self._is_offline = True
            self.lbl_sync_status.setText("Offline — waiting for internet (auto-syncs when reconnected)")
            self.lbl_sync_status.setStyleSheet(f"color: {Tokens.warning}; font-weight: 600;")
            self.lbl_sync_status.setVisible(True)
            if self._heartbeat_timer.isActive() and self._heartbeat_timer.interval() != self.OFFLINE_REFRESH_MS:
                self._heartbeat_timer.setInterval(self.OFFLINE_REFRESH_MS)
            if hasattr(self.win, "_cloud_offline"):
                self.win._cloud_offline = True
            if hasattr(self.win, "_refresh_cloud_status_bar"):
                self.win._refresh_cloud_status_bar(force=False)
            else:
                if hasattr(self.win, "_refresh_ai_status_ui"):
                    self.win._refresh_ai_status_ui()
                if hasattr(self.win, "_refresh_queue_cost_estimate"):
                    self.win._refresh_queue_cost_estimate()
            return
        if not self._last_refresh_silent:
            self.lbl_sync_status.setText(f"Could not refresh right now: {err}")
            self.lbl_sync_status.setStyleSheet(f"color: {Tokens.danger};")
            self.lbl_sync_status.setVisible(True)

    def apply_account_data(self, status: dict, usage: Optional[dict] = None) -> None:
        self._sync_signed_in_visibility()
        owner = status.get("owner") if isinstance(status.get("owner"), dict) else {}
        email = str(owner.get("email") or "TubeDesk Cloud Account")
        plan = str(status.get("plan") or "trial").lower()
        trial_active = bool(status.get("trial_active", plan == "trial"))
        remaining = int(status.get("credits_remaining") if status.get("credits_remaining") is not None else 0)
        limit = int(status.get("credits_limit") if status.get("credits_limit") is not None else 100)
        limit = max(limit, remaining, 1)
        used = max(0, limit - remaining)

        self.lbl_account_email.setText(email)
        if hasattr(self.win, "lbl_vidstudio_status"):
            self.win.lbl_vidstudio_status.setText(f"Cloud status: Verified ({remaining} cr remaining)")
            self.win.lbl_vidstudio_status.setStyleSheet(f"color: {Tokens.success}; font-weight: 600;")
        is_trial = plan == "trial" or (trial_active and plan == "free")
        self.lbl_plan_badge.setText("Free Trial" if is_trial else f"Plan: {plan.title()}")
        self.trial_box.setVisible(is_trial)
        self.analytics_box.setVisible(not is_trial)

        if is_trial:
            self.lbl_trial_credits.setText(
                f"Used {used} / {limit} Free Credits • {remaining} remaining"
            )
            self.bar_trial_credits.setRange(0, limit)
            self.bar_trial_credits.setValue(used)
            ends = str(status.get("trial_ends_at") or "")
            self.lbl_trial_countdown.setText(
                f"Trial ends: {ends[:16].replace('T', ' ')} UTC" if ends else "Trial active"
            )
        else:
            self.lbl_paid_summary.setText(
                f"Remaining: {remaining} credits (used {used} of {limit})"
            )
            events = (usage or {}).get("events") if isinstance(usage, dict) else []
            events = events if isinstance(events, list) else []
            buckets = summarize_usage_breakdown(events)
            for name, amt in buckets.items():
                lbl = self._bucket_labels.get(name)
                if lbl is not None:
                    lbl.setText(f"{name}: {amt} cr")
            self.tbl_recent_usage.setRowCount(min(10, len(events)))
            for row, ev in enumerate(events[:10]):
                when = str(ev.get("created_at") or "")[:16].replace("T", " ")
                feat = str(ev.get("skill_slug") or ev.get("action") or "—")
                job = str(ev.get("job_title") or "—")
                cr = str(ev.get("credits_charged") or 0)
                for col, text in enumerate((when, feat, job, cr)):
                    self.tbl_recent_usage.setItem(row, col, QTableWidgetItem(text))

    def shutdown_workers(self) -> None:
        self._closing = True
        self.stop_auto_refresh()
        if self._auth_worker and self._auth_worker.isRunning():
            self._auth_worker.cancel()
            self._auth_worker.wait(2000)
        if self._refresh_worker and self._refresh_worker.isRunning():
            self._refresh_worker.wait(2000)
