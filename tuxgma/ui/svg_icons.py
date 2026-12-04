"""Code-drawn inline SVG icons rendered cleanly via `QSvgRenderer`."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_ICON_PATHS: dict[str, str] = {
    "publish": (
        '<path d="M12 3L17 8H14V15H10V8H7L12 3Z" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
        '<path d="M4 17V20H20V17" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "crate": (
        '<polygon points="12,2.5 20.5,7.2 20.5,16.8 12,21.5 3.5,16.8 3.5,7.2" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
        '<polyline points="3.7,7.4 12,12 20.3,7.4" fill="none" stroke="{color}" stroke-width="1.6"/>'
        '<line x1="12" y1="12" x2="12" y2="21.3" stroke="{color}" stroke-width="1.6"/>'
    ),
    "workshop": (
        '<rect x="3" y="4" width="7.5" height="7.5" rx="1.5" fill="none" stroke="{color}" stroke-width="1.8"/>'
        '<rect x="13.5" y="4" width="7.5" height="7.5" rx="1.5" fill="none" stroke="{color}" stroke-width="1.8"/>'
        '<rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5" fill="none" stroke="{color}" stroke-width="1.8"/>'
        '<circle cx="17.25" cy="17.25" r="3.75" fill="none" stroke="{color}" stroke-width="1.8"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3.2" fill="none" stroke="{color}" stroke-width="1.8"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 '
        '1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06'
        'a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06'
        'a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 '
        '1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09'
        'a1.65 1.65 0 0 0-1.51 1z" fill="none" stroke="{color}" stroke-width="1.6"/>'
    ),
    "folder": (
        '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.2h8.5A1.5 1.5 0 0 1 21 8.7v9.8A1.5 1.5 0 0 1 19.5 20h-15A1.5 1.5 0 0 1 3 18.5V6.5Z" '
        'fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
    ),
    "extract": (
        '<path d="M12 15L7 10H10V3H14V10H17L12 15Z" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
        '<path d="M4 17V20H20V17" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "copy": (
        '<rect x="8" y="8" width="12" height="12" rx="2" fill="none" stroke="{color}" stroke-width="1.8"/>'
        '<path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" fill="none" stroke="{color}" stroke-width="1.8"/>'
    ),
    "check": (
        '<polyline points="4,12.5 9.5,18 20,6.5" fill="none" stroke="{color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "warning": (
        '<polygon points="12,3 22,20 2,20" fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
        '<line x1="12" y1="9.5" x2="12" y2="14" stroke="{color}" stroke-width="2" stroke-linecap="round"/>'
        '<circle cx="12" cy="17.2" r="1" fill="{color}"/>'
    ),
    "refresh": (
        '<path d="M20 11a8 8 0 1 0 2 5.3" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round"/>'
        '<polyline points="20,4 20,11 13,11" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "terminal": (
        '<polyline points="5,8 10,12 5,16" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'
        '<line x1="12" y1="16" x2="19" y2="16" stroke="{color}" stroke-width="1.9" stroke-linecap="round"/>'
    ),
    "shield": (
        '<path d="M12 2.5L19.5 5.8V11.5C19.5 16.4 16.3 20.3 12 21.8C7.7 20.3 4.5 16.4 4.5 11.5V5.8L12 2.5Z" '
        'fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round"/>'
        '<polyline points="8.8,12.2 11.2,14.6 15.6,9.8" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "image": (
        '<rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="{color}" stroke-width="1.8"/>'
        '<circle cx="8.5" cy="9.5" r="1.6" fill="{color}"/>'
        '<polyline points="21,15.5 15.5,10.5 6,19.8" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "file": (
        '<path d="M6 3H14L19 8V20A1 1 0 0 1 18 21H6A1 1 0 0 1 5 20V4A1 1 0 0 1 6 3Z" fill="none" stroke="{color}" stroke-width="1.7" stroke-linejoin="round"/>'
        '<polyline points="14,3 14,8 19,8" fill="none" stroke="{color}" stroke-width="1.7" stroke-linejoin="round"/>'
    ),
}


@lru_cache(maxsize=128)
def render_svg_pixmap(name: str, color: str = "#E5E9F0", size: int = 20) -> QPixmap:
    """Render one of the named vector icons into a crisp anti-aliased `QPixmap`."""
    body = _ICON_PATHS.get(name, _ICON_PATHS["crate"]).format(color=color)
    svg_xml = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}">'
        f"{body}</svg>"
    ).encode("utf-8")

    renderer = QSvgRenderer(QByteArray(svg_xml))
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, float(size), float(size)))
    painter.end()
    return QPixmap.fromImage(img)


def make_svg_icon(name: str, color: str = "#E5E9F0", size: int = 20) -> QIcon:
    return QIcon(render_svg_pixmap(name, color=color, size=size))
