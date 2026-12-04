"""Tactical / Industrial Qt6 Style Sheet (QSS) and typography configuration for TuxGMA."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase

# Palette Constants
BG_DEEP = "#121417"
BG_PANEL = "#1A1D23"
BG_ELEVATED = "#20242C"
BG_INPUT = "#14171C"
BORDER_SUBTLE = "#2A2F3A"
BORDER_HOVER = "#3A4252"

ACCENT_COBALT = "#1E88E5"
ACCENT_COBALT_HOVER = "#42A5F5"
ACCENT_COBALT_DIM = "#15324F"

ACCENT_AMBER = "#F59E0B"
ACCENT_AMBER_HOVER = "#FBBF24"
ACCENT_AMBER_DIM = "#3D2B0D"

STATUS_OK = "#10B981"
STATUS_ERROR = "#EF4444"
TEXT_PRIMARY = "#E5E9F0"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"


def resolve_sans_font_family() -> str:
    available = set(QFontDatabase.families())
    for candidate in ("Inter", "Cantarell", "Noto Sans", "DejaVu Sans"):
        if candidate in available:
            return candidate
    return QFont().defaultFamily()


def resolve_mono_font_family() -> str:
    available = set(QFontDatabase.families())
    for candidate in ("JetBrains Mono", "Fira Code", "Noto Sans Mono", "DejaVu Sans Mono"):
        if candidate in available:
            return candidate
    return "Monospace"


def format_bytes(num_bytes: int) -> str:
    """Format byte count into crisp technical units (`KiB`, `MiB`, `GiB`)."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kib = num_bytes / 1024.0
    if kib < 1024.0:
        return f"{kib:.1f} KiB"
    mib = kib / 1024.0
    if mib < 1024.0:
        return f"{mib:.2f} MiB"
    gib = mib / 1024.0
    return f"{gib:.2f} GiB"


def build_stylesheet(sans_family: str, mono_family: str) -> str:
    """Build the complete TuxGMA QSS inspired by Source 2 / Steam Deck / Blender."""
    return f"""
/* Global Reset & Base */
QWidget {{
    background-color: {BG_DEEP};
    color: {TEXT_PRIMARY};
    font-family: "{sans_family}", sans-serif;
    font-size: 13px;
    selection-background-color: {ACCENT_COBALT};
    selection-color: #FFFFFF;
}}

QMainWindow, QDialog {{
    background-color: {BG_DEEP};
}}

/* Tactical Top Header Bar */
QFrame#TopHeaderBar {{
    background-color: {BG_PANEL};
    border-bottom: 1px solid {BORDER_SUBTLE};
}}

/* Left Navigation Rail */
QFrame#SidebarRail {{
    background-color: #15181E;
    border-right: 1px solid {BORDER_SUBTLE};
}}

/* Elevated Cards & Panels */
QFrame[panelRole="card"] {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
}}

QFrame[panelRole="subcard"] {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 5px;
}}

QFrame#AddonCard {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 6px;
}}

QFrame#AddonCard:hover {{
    background-color: #1E222B;
    border: 1px solid {ACCENT_COBALT};
}}

/* Section Headers & Labels */
QLabel {{
    background: transparent;
}}

QLabel[labelRole="sectionTitle"] {{
    color: {TEXT_PRIMARY};
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}

QLabel[labelRole="fieldLabel"] {{
    color: {TEXT_SECONDARY};
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}}

QLabel[labelRole="muted"] {{
    color: {TEXT_MUTED};
    font-size: 12px;
}}

QLabel[labelRole="mono"] {{
    font-family: "{mono_family}", monospace;
    font-size: 12px;
    color: {TEXT_SECONDARY};
}}

QLabel[badgeRole="cobalt"] {{
    background-color: {ACCENT_COBALT_DIM};
    color: #60A5FA;
    border: 1px solid #1E4E79;
    border-radius: 4px;
    padding: 2px 7px;
    font-family: "{mono_family}", monospace;
    font-size: 11px;
    font-weight: 600;
}}

QLabel[badgeRole="amber"] {{
    background-color: {ACCENT_AMBER_DIM};
    color: #FBBF24;
    border: 1px solid #6B4710;
    border-radius: 4px;
    padding: 2px 7px;
    font-family: "{mono_family}", monospace;
    font-size: 11px;
    font-weight: 600;
}}

QLabel[badgeRole="ok"] {{
    background-color: #0E2F26;
    color: #34D399;
    border: 1px solid #135340;
    border-radius: 4px;
    padding: 2px 7px;
    font-family: "{mono_family}", monospace;
    font-size: 11px;
    font-weight: 600;
}}

QLabel[badgeRole="neutral"] {{
    background-color: #161920;
    color: {TEXT_SECONDARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 4px;
    padding: 2px 7px;
    font-family: "{mono_family}", monospace;
    font-size: 11px;
}}

/* Inputs */
QLineEdit, QPlainTextEdit, QTextEdit {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 4px;
    padding: 6px 9px;
}}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {ACCENT_COBALT};
    background-color: #111419;
}}

QLineEdit[monoInput="true"] {{
    font-family: "{mono_family}", monospace;
    font-size: 12px;
}}

/* ComboBox */
QComboBox {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 4px;
    padding: 5px 10px;
    min-height: 20px;
}}

QComboBox:hover {{
    border: 1px solid {BORDER_HOVER};
}}

QComboBox:focus {{
    border: 1px solid {ACCENT_COBALT};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_HOVER};
    selection-background-color: {ACCENT_COBALT};
    selection-color: #FFFFFF;
    outline: 0;
    padding: 3px;
}}

/* Buttons */
QPushButton {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 4px;
    padding: 6px 13px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: #272C37;
    border: 1px solid {BORDER_HOVER};
}}

QPushButton:pressed {{
    background-color: #191D24;
}}

QPushButton:disabled {{
    background-color: #16181D;
    color: #475569;
    border: 1px solid #20242C;
}}

QPushButton[btnRole="primary"] {{
    background-color: {ACCENT_COBALT};
    color: #FFFFFF;
    border: 1px solid #2596F5;
}}

QPushButton[btnRole="primary"]:hover {{
    background-color: {ACCENT_COBALT_HOVER};
    border: 1px solid #64B5F6;
}}

QPushButton[btnRole="primary"]:pressed {{
    background-color: #1565C0;
}}

QPushButton[btnRole="primary"]:disabled {{
    background-color: #182738;
    color: #546E8A;
    border: 1px solid #1E334A;
}}

QPushButton[btnRole="amber"] {{
    background-color: #D97706;
    color: #121417;
    border: 1px solid {ACCENT_AMBER};
    font-weight: 700;
}}

QPushButton[btnRole="amber"]:hover {{
    background-color: {ACCENT_AMBER};
    border: 1px solid {ACCENT_AMBER_HOVER};
}}

QPushButton[btnRole="danger"] {{
    background-color: #3B181E;
    color: #FCA5A5;
    border: 1px solid #7F1D1D;
}}

QPushButton[btnRole="danger"]:hover {{
    background-color: #7F1D1D;
    color: #FFFFFF;
}}

/* Interactive Workshop ID Copy Chip */
QPushButton[btnRole="idChip"] {{
    background-color: #14171C;
    color: #60A5FA;
    border: 1px solid #263244;
    border-radius: 4px;
    padding: 2px 8px;
    font-family: "{mono_family}", monospace;
    font-size: 11px;
    font-weight: 600;
}}

QPushButton[btnRole="idChip"]:hover {{
    background-color: {ACCENT_COBALT_DIM};
    border: 1px solid {ACCENT_COBALT};
    color: #93C5FD;
}}

/* Tag Toggle Pills */
QPushButton[btnRole="tagPill"] {{
    background-color: {BG_INPUT};
    color: {TEXT_SECONDARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 4px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}}

QPushButton[btnRole="tagPill"]:hover {{
    border: 1px solid {BORDER_HOVER};
    color: {TEXT_PRIMARY};
}}

QPushButton[btnRole="tagPill"]:checked {{
    background-color: {ACCENT_COBALT_DIM};
    color: #60A5FA;
    border: 1px solid {ACCENT_COBALT};
}}

/* CheckBoxes */
QCheckBox {{
    background: transparent;
    spacing: 7px;
    color: {TEXT_SECONDARY};
}}

QCheckBox:hover {{
    color: {TEXT_PRIMARY};
}}

QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border-radius: 3px;
    border: 1px solid {BORDER_HOVER};
    background-color: {BG_INPUT};
}}

QCheckBox::indicator:checked {{
    background-color: {ACCENT_COBALT};
    border: 1px solid {ACCENT_COBALT_HOVER};
}}

/* Progress Bars */
QProgressBar {{
    background-color: {BG_INPUT};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 4px;
    text-align: center;
    color: {TEXT_PRIMARY};
    font-family: "{mono_family}", monospace;
    font-size: 11px;
    min-height: 16px;
    max-height: 18px;
}}

QProgressBar::chunk {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                      stop:0 #1565C0, stop:0.6 {ACCENT_COBALT}, stop:1 {ACCENT_COBALT_HOVER});
    border-radius: 3px;
}}

QProgressBar[barStyle="amber"]::chunk {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                      stop:0 #D97706, stop:1 {ACCENT_AMBER_HOVER});
    border-radius: 3px;
}}

/* TreeWidget & TableWidget */
QTreeWidget, QTableWidget, QListWidget {{
    background-color: {BG_INPUT};
    alternate-background-color: #171B21;
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 5px;
    gridline-color: #202530;
    outline: 0;
    font-family: "{mono_family}", monospace;
    font-size: 12px;
}}

QTreeWidget::item, QTableWidget::item, QListWidget::item {{
    padding: 4px 6px;
}}

QTreeWidget::item:hover, QTableWidget::item:hover, QListWidget::item:hover {{
    background-color: #1D232D;
}}

QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{
    background-color: {ACCENT_COBALT_DIM};
    color: #FFFFFF;
}}

QHeaderView::section {{
    background-color: {BG_PANEL};
    color: {TEXT_SECONDARY};
    border: none;
    border-bottom: 1px solid {BORDER_SUBTLE};
    border-right: 1px solid #222731;
    padding: 5px 8px;
    font-family: "{sans_family}", sans-serif;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
}}

/* Splitter */
QSplitter::handle {{
    background-color: #181B22;
}}

QSplitter::handle:vertical {{
    height: 5px;
    border-top: 1px solid {BORDER_SUBTLE};
    border-bottom: 1px solid #0F1114;
}}

QSplitter::handle:horizontal {{
    width: 5px;
    border-left: 1px solid {BORDER_SUBTLE};
}}

QSplitter::handle:hover {{
    background-color: {ACCENT_COBALT};
}}

/* ScrollAreas & Thin Industrial ScrollBars */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: {BG_DEEP};
    width: 9px;
    margin: 0px;
}}

QScrollBar::handle:vertical {{
    background: #2C3340;
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {ACCENT_COBALT};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background: {BG_DEEP};
    height: 9px;
    margin: 0px;
}}

QScrollBar::handle:horizontal {{
    background: #2C3340;
    min-width: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {ACCENT_COBALT};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

/* Menus */
QMenu {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_HOVER};
    border-radius: 5px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 20px 6px 12px;
    border-radius: 3px;
}}

QMenu::item:selected {{
    background-color: {ACCENT_COBALT};
    color: #FFFFFF;
}}

QMenu::separator {{
    height: 1px;
    background: {BORDER_SUBTLE};
    margin: 4px 6px;
}}

/* ToolTip */
QToolTip {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {ACCENT_COBALT};
    padding: 5px 8px;
}}
"""
