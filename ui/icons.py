"""Embedded crisp SVG vector icons for TubeDesk (DPI-aware, theme-tinted)."""

from __future__ import annotations

from typing import Dict, Tuple

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from ui.theme import DARK, LIGHT, Tokens

# Lucide-style 24x24 viewBox stroke icons. `{color}` is replaced at render time.
_SVG_PATHS: Dict[str, str] = {
    # Navigation workspaces
    "queue": (
        '<rect x="2" y="4" width="20" height="16" rx="2"/>'
        '<path d="M2 9h20"/>'
        '<path d="M10 13.5l5 2.5-5 2.5v-5z"/>'
    ),
    "seo": (
        '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/>'
        '<path d="M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16z"/>'
    ),
    "publish": (
        '<path d="M12 16V4"/>'
        '<path d="M7 9l5-5 5 5"/>'
        '<path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>'
    ),
    "models": (
        '<rect x="6" y="6" width="12" height="12" rx="2"/>'
        '<rect x="9.5" y="9.5" width="5" height="5" rx="0.8"/>'
        '<path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>'
    ),
    "insights": (
        '<path d="M3 17l6-6 4 4 8-8"/>'
        '<path d="M15 7h6v6"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06'
        'a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09'
        'A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83'
        'l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09'
        'A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83'
        'l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09'
        'a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83'
        'l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09'
        'a1.65 1.65 0 0 0-1.51 1z"/>'
    ),
    # Top bar & chrome
    "sparkles": (
        '<path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3z"/>'
        '<path d="M5 17l.7 1.8L7.5 19.5l-1.8.7L5 22l-.7-1.8L2.5 19.5l1.8-.7L5 17z"/>'
        '<path d="M19 14l.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4-1.4-.6 1.4-.6.6-1.4z"/>'
    ),
    "channel": (
        '<circle cx="12" cy="8.5" r="3.5"/>'
        '<path d="M5 20a7 7 0 0 1 14 0"/>'
    ),
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41'
        'M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/>'
    ),
    "moon": '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
    "help": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M9.4 9.2a2.6 2.6 0 1 1 4.2 2c-.9.7-1.6 1.2-1.6 2.5"/>'
        '<circle cx="12" cy="17.2" r="0.6" fill="{color}" stroke="none"/>'
    ),
    "feedback": (
        '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>'
        '<path d="M12 8v3.5"/>'
        '<circle cx="12" cy="14" r="0.6" fill="{color}" stroke="none"/>'
    ),
    "activity": '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    # Actions & cards
    "upload_video": (
        '<rect x="3" y="5" width="18" height="14" rx="2.5"/>'
        '<path d="M12 15V9"/>'
        '<path d="M9.2 11.8L12 9l2.8 2.8"/>'
    ),
    "folder": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>'
    ),
    "check": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M8.5 12.5l2.3 2.3 4.8-5.2"/>'
    ),
    "warning": (
        '<path d="M10.3 3.9L2.2 18a2 2 0 0 0 1.7 3h16.2a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
        '<path d="M12 9v4.5"/>'
        '<circle cx="12" cy="17" r="0.6" fill="{color}" stroke="none"/>'
    ),
    "youtube": (
        '<rect x="2.5" y="5" width="19" height="14" rx="4"/>'
        '<path d="M10 9.2l5.2 2.8L10 14.8V9.2z"/>'
    ),
    "cloud": (
        '<path d="M17.5 19H7a4.5 4.5 0 0 1-.8-8.9A5.5 5.5 0 0 1 17 8.5a4 4 0 0 1 .5 10.5z"/>'
    ),
    "key": (
        '<circle cx="8" cy="15" r="4"/>'
        '<path d="M10.8 12.2L20 3"/>'
        '<path d="M16 7l2.5 2.5"/>'
        '<path d="M18.5 4.5l2 2"/>'
    ),
    "external_link": (
        '<path d="M14 4h6v6"/>'
        '<path d="M10 14L20 4"/>'
        '<path d="M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5"/>'
    ),
    "arrow_right": (
        '<path d="M5 12h14"/>'
        '<path d="M13 6l6 6-6 6"/>'
    ),
    "shield": (
        '<path d="M12 3l8 3.5v5.5c0 4.6-3.2 7.8-8 9-4.8-1.2-8-4.4-8-9V6.5L12 3z"/>'
        '<path d="M9 12l2 2 4-4"/>'
    ),
    "sliders": (
        '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3"/>'
        '<path d="M2 14h4M10 8h4M18 16h4"/>'
    ),
    "refresh": (
        '<path d="M20 11a8 8 0 1 0-2.3 5.7L20 14"/>'
        '<path d="M20 6v5h-5"/>'
    ),
}

_PIXMAP_CACHE: Dict[Tuple[str, str, int, float], QPixmap] = {}


def available_icon_names() -> Tuple[str, ...]:
    return tuple(_SVG_PATHS.keys())


def svg_markup(name: str, color: str = "#f5f5f5") -> str:
    body = _SVG_PATHS.get(name, _SVG_PATHS["sparkles"]).replace("{color}", color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.85" '
        'stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    )


def svg_pixmap(
    name: str,
    color: str = "#f5f5f5",
    size: int = 20,
    dpr: float = 2.0,
) -> QPixmap:
    """Render an embedded SVG icon to a DPI-sharp QPixmap (cached)."""
    key = (name, color.lower(), int(size), float(dpr))
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached

    px_size = max(8, int(round(size * dpr)))
    pm = QPixmap(px_size, px_size)
    pm.fill(Qt.GlobalColor.transparent)

    renderer = QSvgRenderer(QByteArray(svg_markup(name, color).encode("utf-8")))
    if renderer.isValid():
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter)
        painter.end()

    pm.setDevicePixelRatio(float(dpr))
    _PIXMAP_CACHE[key] = pm
    return pm


def svg_icon(
    name: str,
    color: str = "#f5f5f5",
    size: int = 20,
    dpr: float = 2.0,
) -> QIcon:
    return QIcon(svg_pixmap(name, color=color, size=size, dpr=dpr))


def theme_palette(theme_name: str) -> Dict[str, str]:
    return LIGHT if theme_name == "light" else DARK


def nav_icon_pair(name: str, theme_name: str, size: int = 20) -> Tuple[QIcon, QIcon]:
    """Return (inactive_icon, active_icon) tinted for the active theme."""
    pal = theme_palette(theme_name)
    return (
        svg_icon(name, color=pal["text_secondary"], size=size),
        svg_icon(name, color=Tokens.accent, size=size),
    )
