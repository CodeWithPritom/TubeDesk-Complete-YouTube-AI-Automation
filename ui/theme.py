"""
TubeDesk design system — Spectrum-inspired creative-suite tokens + QSS.
Dark is the default product theme.
"""

from __future__ import annotations

APP_NAME = "TubeDesk"
APP_SUBTITLE = "YouTube Automation Studio"


class Tokens:
    """Shared semantic colors (Adobe Spectrum–adjacent)."""

    accent = "#1473e6"
    accent_hover = "#0d66d0"
    accent_press = "#095aba"
    success = "#2d9d78"
    warning = "#e68619"
    danger = "#e34850"
    danger_hover = "#c9252d"


DARK = {
    "bg_app": "#1d1d1d",
    "bg_panel": "#232323",
    "bg_elevated": "#2c2c2c",
    "bg_input": "#1f1f1f",
    "bg_hover": "#323232",
    "bg_selected": "#1473e633",
    "border": "#3e3e3e",
    "border_strong": "#525252",
    "text": "#f5f5f5",
    "text_secondary": "#b1b1b1",
    "text_muted": "#8e8e8e",
    "console_bg": "#0e0e0e",
    "console_fg": "#c6c6c6",
    "rail": "#1a1a1a",
    "topbar": "#262626",
    "status": "#222222",
    "table_alt": "#262626",
    "header_section": "#2a2a2a",
}

LIGHT = {
    "bg_app": "#f0f0f0",
    "bg_panel": "#fafafa",
    "bg_elevated": "#ffffff",
    "bg_input": "#ffffff",
    "bg_hover": "#eaeaea",
    "bg_selected": "#1473e622",
    "border": "#d1d1d1",
    "border_strong": "#b3b3b3",
    "text": "#1d1d1d",
    "text_secondary": "#6e6e6e",
    "text_muted": "#8e8e8e",
    "console_bg": "#1d1d1d",
    "console_fg": "#c6c6c6",
    "rail": "#e8e8e8",
    "topbar": "#ffffff",
    "status": "#f5f5f5",
    "table_alt": "#f7f7f7",
    "header_section": "#f0f0f0",
}


def _build_qss(t: dict) -> str:
    a = Tokens
    return f"""
/* === TubeDesk / Spectrum shell === */
QMainWindow, QWidget#centralWidget {{
    background-color: {t['bg_app']};
    color: {t['text']};
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Ubuntu', 'Cantarell', 'Noto Sans', 'Nirmala UI', 'Noto Sans Bengali', sans-serif;
    font-size: 13px;
}}

QFrame#topBar {{
    background-color: {t['topbar']};
    border: none;
    border-bottom: 1px solid {t['border']};
}}
QFrame#topBarDivider {{
    background-color: {t['border']};
}}

QFrame#navRail {{
    background-color: {t['rail']};
    border: none;
    border-right: 1px solid {t['border']};
}}

QFrame#propertiesPanel, QWidget#propertiesInner {{
    background-color: {t['bg_panel']};
    border: none;
}}

QFrame#statusBarFrame {{
    background-color: {t['status']};
    border: none;
    border-top: 1px solid {t['border']};
}}

QFrame#workspaceChrome {{
    background-color: {t['bg_app']};
    border: none;
}}

QFrame#channelChip {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 4px;
}}

QFrame#channelChip[connected="true"] {{
    border-color: {a.success};
}}

QLabel#brandTitle {{
    color: {t['text']};
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.2px;
}}

QLabel#brandSub {{
    color: {t['text_muted']};
    font-size: 11px;
    font-weight: 500;
}}

QLabel#workspaceTitle {{
    color: {t['text']};
    font-size: 13px;
    font-weight: 600;
}}

QLabel#statusLabel, QLabel#sysMeter {{
    color: {t['text_secondary']};
    font-size: 11px;
    font-weight: 500;
}}

QPushButton#statusCloudPill {{
    color: {t['text_secondary']};
    background: transparent;
    border: 1px solid {t['border']};
    border-radius: 3px;
    padding: 0px 8px;
    font-size: 11px;
    font-weight: 500;
    min-height: 18px;
}}
QPushButton#statusCloudPill:hover {{
    color: {t['text']};
    border-color: {a.accent};
}}

QPushButton#navBtn, QToolButton#navBtn {{
    background-color: transparent;
    color: {t['text_secondary']};
    border: none;
    border-radius: 6px;
    padding: 8px 4px;
    font-size: 10.5px;
    font-weight: 600;
    text-align: center;
}}
QPushButton#navBtn:hover, QToolButton#navBtn:hover {{
    background-color: {t['bg_hover']};
    color: {t['text']};
}}
QPushButton#navBtn[active="true"], QToolButton#navBtn[active="true"] {{
    background-color: {t['bg_selected']};
    color: {a.accent};
    border-left: 2px solid {a.accent};
}}
QToolButton#navBtn[featured="true"] {{
    background-color: rgba(45, 157, 120, 0.10);
    border: 1px solid rgba(45, 157, 120, 0.35);
    color: {t['text']};
}}
QToolButton#navBtn[featured="true"]:hover {{
    background-color: rgba(45, 157, 120, 0.18);
    border-color: {a.success};
}}
QToolButton#navBtn[featured="true"][active="true"] {{
    background-color: {t['bg_selected']};
    border: 1px solid {a.accent};
    border-left: 2px solid {a.accent};
    color: {a.accent};
}}
QLabel#navFreeBadge {{
    background-color: {a.success};
    color: #ffffff;
    border-radius: 5px;
    font-size: 7.5px;
    font-weight: 800;
    padding: 0px 2px;
}}
QFrame#growthSpotlightCard {{
    background-color: {t['bg_elevated']};
    border: 1px solid rgba(20, 115, 230, 0.45);
    border-radius: 10px;
}}
QLabel#spotlightPill {{
    background-color: rgba(45, 157, 120, 0.14);
    color: {a.success};
    border: 1px solid rgba(45, 157, 120, 0.45);
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 10.5px;
    font-weight: 700;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QScrollBar:vertical {{
    border: none;
    background: {t['bg_panel']};
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {t['border_strong']};
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: {a.accent};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    border: none;
    background: {t['bg_panel']};
    height: 10px;
}}
QScrollBar::handle:horizontal {{
    background: {t['border_strong']};
    min-width: 28px;
    border-radius: 4px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

QGroupBox {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 4px;
    margin-top: 16px;
    padding-top: 20px;
    padding-bottom: 10px;
    padding-left: 10px;
    padding-right: 10px;
    font-weight: 600;
    font-size: 12px;
    color: {t['text']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    top: 2px;
    left: 10px;
    padding: 2px 6px;
    color: {t['text_secondary']};
    background-color: {t['bg_elevated']};
}}

QLabel {{
    color: {t['text_secondary']};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton {{
    background-color: {t['bg_elevated']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 4px;
    padding: 6px 12px;
    font-weight: 600;
    font-size: 12px;
}}
QPushButton:hover {{
    background-color: {t['bg_hover']};
    border-color: {t['border_strong']};
}}
QPushButton:pressed {{
    background-color: {t['bg_input']};
}}
QPushButton:disabled {{
    color: {t['text_muted']};
    background-color: {t['bg_panel']};
}}

QPushButton#primaryBtn {{
    background-color: {a.accent};
    color: #ffffff;
    border: 1px solid {a.accent};
    font-weight: 700;
    border-radius: 4px;
    padding: 9px 16px;
}}
QPushButton#primaryBtn:hover {{
    background-color: {a.accent_hover};
    border-color: {a.accent_hover};
}}
QPushButton#primaryBtn:pressed {{
    background-color: {a.accent_press};
}}

QPushButton#actionBtn {{
    background-color: {t['bg_selected']};
    color: {a.accent};
    border: 1px solid {a.accent};
    font-weight: 650;
}}
QPushButton#actionBtn:hover {{
    background-color: {a.accent};
    color: #ffffff;
}}

QPushButton#copyBtn {{
    background-color: {t['bg_input']};
    color: {t['text_secondary']};
    border: 1px solid {t['border']};
    border-radius: 3px;
    padding: 3px 8px;
    font-size: 11px;
}}
QPushButton#copyBtn:hover {{
    color: {a.accent};
    border-color: {a.accent};
}}

QPushButton#dangerBtn {{
    background-color: transparent;
    color: {a.danger};
    border: 1px solid {a.danger};
    font-weight: 700;
}}
QPushButton#dangerBtn:hover {{
    background-color: {a.danger};
    color: #ffffff;
    border-color: {a.danger_hover};
}}

QPushButton#ghostBtn {{
    background-color: transparent;
    border: 1px solid {t['border']};
    color: {t['text_secondary']};
}}
QPushButton#ghostBtn:hover {{
    color: {t['text']};
    border-color: {t['border_strong']};
}}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateTimeEdit, QDateEdit, QTimeEdit, QSpinBox {{
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Ubuntu', 'Cantarell', 'Noto Sans', 'Nirmala UI', 'Noto Sans Bengali', sans-serif;
    background-color: {t['bg_input']};
    border: 1px solid {t['border']};
    border-radius: 3px;
    padding: 5px 8px;
    color: {t['text']};
    selection-background-color: {a.accent};
    selection-color: #ffffff;
}}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QSpinBox:focus {{
    border: 1px solid {a.accent};
}}

QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {t['bg_elevated']};
    color: {t['text']};
    border: 1px solid {t['border']};
    selection-background-color: {a.accent};
    selection-color: #ffffff;
}}

QCheckBox, QRadioButton {{
    color: {t['text_secondary']};
    spacing: 8px;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px;
    height: 14px;
}}

QTableWidget {{
    background-color: {t['bg_elevated']};
    alternate-background-color: {t['table_alt']};
    gridline-color: {t['border']};
    border: 1px solid {t['border']};
    border-radius: 3px;
    color: {t['text']};
    selection-background-color: {a.accent};
    selection-color: #ffffff;
    font-size: 12px;
}}
QHeaderView::section {{
    background-color: {t['header_section']};
    color: {t['text_secondary']};
    padding: 8px;
    border: none;
    border-bottom: 1px solid {t['border']};
    border-right: 1px solid {t['border']};
    font-weight: 650;
    font-size: 11px;
}}

QProgressBar {{
    border: 1px solid {t['border']};
    border-radius: 3px;
    text-align: center;
    background-color: {t['bg_input']};
    color: {t['text']};
    font-weight: 600;
    height: 16px;
}}
QProgressBar::chunk {{
    background-color: {a.accent};
    border-radius: 2px;
}}

QTabWidget::pane {{
    border: 1px solid {t['border']};
    border-radius: 3px;
    background-color: {t['bg_elevated']};
    padding: 6px;
}}
QTabBar::tab {{
    background-color: {t['bg_panel']};
    color: {t['text_muted']};
    padding: 7px 14px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
    font-weight: 600;
    font-size: 12px;
    margin-right: 2px;
}}
QTabBar::tab:selected {{
    background-color: {t['bg_elevated']};
    color: {t['text']};
    border-bottom: 2px solid {a.accent};
}}
QTabBar::tab:hover:!selected {{
    color: {t['text']};
    background-color: {t['bg_hover']};
}}

QSplitter::handle {{
    background-color: {t['border']};
}}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter::handle:hover {{
    background-color: {a.accent};
}}

QToolTip {{
    background-color: {t['bg_elevated']};
    color: {t['text']};
    border: 1px solid {t['border']};
    padding: 4px 8px;
}}

QCalendarWidget QWidget {{
    background-color: {t['bg_elevated']};
    color: {t['text']};
}}
QCalendarWidget QToolButton {{
    background-color: {t['bg_panel']};
    color: {t['text']};
    font-weight: 600;
    border-radius: 3px;
    padding: 4px 8px;
}}
QCalendarWidget QToolButton:hover {{
    background-color: {a.accent};
    color: #ffffff;
}}
QCalendarWidget QAbstractItemView:enabled {{
    background-color: {t['bg_elevated']};
    color: {t['text']};
    selection-background-color: {a.accent};
    selection-color: #ffffff;
}}

QTextEdit#consoleLog {{
    background-color: {t['console_bg']};
    color: {t['console_fg']};
    border: 1px solid {t['border']};
    border-radius: 3px;
    font-family: 'Cascadia Mono', Consolas, 'SF Mono', 'DejaVu Sans Mono', monospace;
    font-size: 12px;
}}

QFrame#panelCard {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 4px;
}}

QLabel#engineBillingBanner {{
    background-color: {t['bg_panel']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 4px;
    padding: 8px 10px;
    font-weight: 600;
}}

QLabel#skillCreditPill {{
    background-color: {t['bg_selected']};
    color: {a.accent};
    border: 1px solid {a.accent};
    border-radius: 10px;
    padding: 3px 10px;
    font-weight: 700;
    min-width: 72px;
}}

QFrame#toolbarStrip {{
    background-color: {t['bg_panel']};
    border: 1px solid {t['border']};
    border-radius: 3px;
}}

QPushButton#aiStatusPill {{
    background-color: {t['bg_elevated']};
    color: {t['text_secondary']};
    border: 1px solid {t['border']};
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
    min-height: 22px;
}}
QPushButton#aiStatusPill[ready="true"] {{
    border-color: {a.success};
    color: {a.success};
}}
QPushButton#aiStatusPill[ready="false"] {{
    border-color: {a.warning};
    color: {a.warning};
}}

QPushButton#channelSwitcherBtn {{
    background-color: {t['bg_elevated']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 14px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 600;
    min-height: 24px;
}}
QPushButton#channelSwitcherBtn:hover {{
    border-color: {a.accent};
}}
QPushButton#channelSwitcherBtn[connected="true"] {{
    border-color: {a.success};
}}

QFrame#dropZoneCard {{
    background-color: {t['bg_panel']};
    border: 2px dashed {t['border_strong']};
    border-radius: 12px;
}}
QFrame#dropZoneCard[dragActive="true"] {{
    background-color: rgba(20, 115, 230, 0.12);
    border: 2px dashed {a.accent};
}}

QFrame#checklistCard {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 8px;
}}

QFrame#quickStartPanel {{
    background-color: {t['bg_elevated']};
    border: 1px solid {t['border']};
    border-radius: 10px;
}}

QFrame#quickStartCard {{
    background-color: {t['bg_panel']};
    border: 1px solid {t['border']};
    border-radius: 8px;
}}
QFrame#quickStartCard:hover {{
    border: 1px solid {a.accent};
    background-color: {t['bg_hover']};
}}
QFrame#quickStartCard[nextStep="true"] {{
    border: 1px solid {a.accent};
    background-color: rgba(20, 115, 230, 0.10);
}}
QFrame#quickStartCard[ready="true"] {{
    border: 1px solid rgba(45, 157, 120, 0.55);
}}

QProgressBar#quickStartBar {{
    border: none;
    border-radius: 2px;
    background-color: {t['bg_input']};
    max-height: 4px;
    min-height: 4px;
}}
QProgressBar#quickStartBar::chunk {{
    border-radius: 2px;
    background-color: {a.accent};
}}
QProgressBar#quickStartBar[allReady="true"]::chunk {{
    background-color: {a.success};
}}

QLabel#qsBadge {{
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 9px;
    border: 1px solid {t['border']};
    color: {t['text_secondary']};
    background-color: {t['bg_input']};
}}
QLabel#qsBadge[state="ready"] {{
    color: {a.success};
    border-color: {a.success};
    background-color: rgba(45, 157, 120, 0.12);
}}
QLabel#qsBadge[state="next"] {{
    color: #ffffff;
    border-color: {a.accent};
    background-color: {a.accent};
}}
QLabel#qsBadge[state="optional"] {{
    color: {t['text_muted']};
    border-color: {t['border']};
    background-color: transparent;
}}

QPushButton#activityLogToggle {{
    background: transparent;
    color: {t['text_secondary']};
    border: none;
    padding: 2px 6px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#activityLogToggle:hover {{
    color: {t['text']};
}}

QTabWidget#settingsTabs::pane {{
    border: 1px solid {t['border']};
    border-radius: 6px;
    background-color: {t['bg_panel']};
    padding: 4px;
}}
QTabWidget#settingsTabs QTabBar::tab {{
    background-color: transparent;
    color: {t['text_secondary']};
    padding: 8px 16px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
    margin-right: 4px;
}}
QTabWidget#settingsTabs QTabBar::tab:selected {{
    color: {t['text']};
    border-bottom: 2px solid {a.accent};
}}
QTabWidget#settingsTabs QTabBar::tab:hover {{
    color: {t['text']};
}}

QDialog {{
    background-color: {t['bg_app']};
    color: {t['text']};
}}

QListWidget {{
    background-color: {t['bg_input']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 4px;
    padding: 6px;
}}
QListWidget::item {{
    padding: 8px 10px;
    min-height: 28px;
}}
QListWidget::item:selected {{
    background-color: {t['bg_selected']};
    color: {t['text']};
}}

QFrame#wizardStepCard {{
    background-color: {t['bg_panel']};
    border: 1px solid {t['border']};
    border-radius: 6px;
}}

QFrame#jsonDropZone {{
    background-color: {t['bg_input']};
    border: 1.5px dashed {t['border_strong']};
    border-radius: 6px;
}}
QFrame#jsonDropZone[dragActive="true"] {{
    border-color: {a.accent};
    background-color: {t['bg_selected']};
}}

QLabel#stepBadge {{
    background-color: {t['bg_selected']};
    color: {a.accent};
    border: 1px solid {a.accent};
    border-radius: 11px;
    font-size: 11px;
    font-weight: 700;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
}}

QFrame#infoCallout {{
    background-color: {t['bg_selected']};
    border: 1px solid {a.accent};
    border-radius: 6px;
}}

QMessageBox {{
    background-color: {t['bg_panel']};
    color: {t['text']};
}}
"""


def _hex_to_colorref(hex_str: str) -> int:
    """Convert '#RRGGBB' to Win32 COLORREF (0x00BBGGRR BGR byte order)."""
    cleaned = str(hex_str or "").strip().lstrip("#")
    if len(cleaned) != 6:
        raise ValueError(f"Expected #RRGGBB hex color, got {hex_str!r}")
    r = int(cleaned[0:2], 16)
    g = int(cleaned[2:4], 16)
    b = int(cleaned[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_windows_titlebar(widget, dark: bool) -> None:
    """Match the native Windows 10/11 title bar to the Spectrum theme."""
    import sys

    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = int(widget.winId())
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
        # Windows 11 (build 22000+): pin caption, text & border colors to avoid
        # OS accent tinting (e.g. pale-yellow dialog titlebars). Safely ignored
        # on pre-22000 Windows 10 builds.
        palette = DARK if dark else LIGHT
        for attr, hex_color in (
            (35, palette["topbar"]),  # DWMWA_CAPTION_COLOR
            (36, palette["text"]),    # DWMWA_TEXT_COLOR
            (34, palette["border"]),  # DWMWA_BORDER_COLOR
        ):
            try:
                colorref = ctypes.c_uint32(_hex_to_colorref(hex_color))
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(colorref), ctypes.sizeof(colorref)
                )
            except Exception:
                pass
    except Exception:
        pass


def style_dialog(dialog, parent=None, theme_name=None) -> str:
    """Apply Spectrum QSS and native Windows titlebar theming to any QDialog."""
    if theme_name is None:
        theme_name = getattr(parent, "current_theme", "dark") if parent is not None else "dark"
    resolved = "light" if theme_name == "light" else "dark"
    dialog.setStyleSheet(stylesheet_for(resolved))
    apply_windows_titlebar(dialog, resolved != "light")
    return resolved


DARK_QSS = _build_qss(DARK)
LIGHT_QSS = _build_qss(LIGHT)


def stylesheet_for(theme_name: str) -> str:
    return LIGHT_QSS if theme_name == "light" else DARK_QSS
