"""Clean, streamlined tactical UI widgets for TuxGMA."""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from tuxgma.core.desktop import open_external_url, open_in_file_manager
from tuxgma.core.steam_paths import SubscribedAddonItem
from tuxgma.ui.svg_icons import make_svg_icon, render_svg_pixmap
from tuxgma.ui.theme import (
    ACCENT_AMBER,
    ACCENT_COBALT,
    ACCENT_COBALT_HOVER,
    BG_INPUT,
    BORDER_SUBTLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_bytes,
)


class SidebarNavButton(QPushButton):
    """Clean vertical navigation button with left cobalt active bar."""

    def __init__(self, icon_name: str, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.icon_name = icon_name
        self.nav_title = title
        self._hovered = False
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44)
        self.setMinimumWidth(176)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        active = self.isChecked()

        if active:
            grad = QLinearGradient(QPointF(0, 0), QPointF(rect.width(), 0))
            grad.setColorAt(0.0, QColor(30, 136, 229, 44))
            grad.setColorAt(0.85, QColor(30, 136, 229, 8))
            grad.setColorAt(1.0, QColor(21, 24, 30, 0))
            painter.fillRect(rect, grad)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(ACCENT_COBALT_HOVER))
            painter.drawRoundedRect(QRectF(0, 8, 3.5, rect.height() - 16), 1.5, 1.5)
        elif self._hovered:
            painter.fillRect(rect, QColor(255, 255, 255, 9))

        icon_color = ACCENT_COBALT_HOVER if active else ("#CBD5E1" if self._hovered else "#7C8BA1")
        pix = render_svg_pixmap(self.icon_name, color=icon_color, size=19)
        painter.drawPixmap(18, (rect.height() - 19) // 2, pix)

        title_font = QFont(self.font())
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.DemiBold if active else QFont.Weight.Medium)
        painter.setFont(title_font)
        painter.setPen(QColor(TEXT_PRIMARY if active or self._hovered else TEXT_SECONDARY))
        painter.drawText(
            QRectF(48, 0, rect.width() - 56, rect.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.nav_title,
        )
        painter.end()


class TacticalDropZone(QFrame):
    """Clean Drag-and-Drop area with subtle dashed border."""

    path_dropped = Signal(Path)
    clicked = Signal()

    def __init__(
        self,
        title: str,
        subtitle: str,
        *,
        accept_dirs: bool = True,
        allowed_extensions: tuple[str, ...] = (),
        icon_name: str = "crate",
        accent_mode: str = "cobalt",
        compact: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.title_text = title
        self.subtitle_text = subtitle
        self.accept_dirs = accept_dirs
        self.allowed_extensions = tuple(ext.lower() for ext in allowed_extensions)
        self.icon_name = icon_name
        self.accent_mode = accent_mode
        self._drag_active = False
        self._hovered = False

        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(74 if compact else 90)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_status_text(self, title: str, subtitle: str) -> None:
        self.title_text = title
        self.subtitle_text = subtitle
        self.update()

    def _matches_path(self, p: Path) -> bool:
        if p.is_dir() and self.accept_dirs:
            return True
        if p.is_file() and self.allowed_extensions:
            return p.suffix.lower() in self.allowed_extensions
        return False

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    candidate = Path(url.toLocalFile())
                    if self._matches_path(candidate):
                        self._drag_active = True
                        self.update()
                        event.acceptProposedAction()
                        return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802
        self._drag_active = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._drag_active = False
        self.update()
        for url in event.mimeData().urls():
            if url.isLocalFile():
                candidate = Path(url.toLocalFile())
                if self._matches_path(candidate):
                    event.acceptProposedAction()
                    self.path_dropped.emit(candidate.resolve())
                    return

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)

        primary_col = QColor(ACCENT_AMBER if self.accent_mode == "amber" else ACCENT_COBALT_HOVER)
        if self._drag_active:
            bg = QColor(primary_col.red(), primary_col.green(), primary_col.blue(), 30)
            border_col = primary_col
        elif self._hovered:
            bg = QColor(28, 33, 42)
            border_col = QColor(ACCENT_COBALT)
        else:
            bg = QColor(BG_INPUT)
            border_col = QColor("#323946")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(r, 6.0, 6.0)

        dash_pen = QPen(border_col, 1.4, Qt.PenStyle.DashLine)
        dash_pen.setDashPattern([6.0, 4.0])
        painter.setPen(dash_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(r.adjusted(2.0, 2.0, -2.0, -2.0), 5.0, 5.0)

        icon_col = primary_col.name() if (self._drag_active or self._hovered) else ACCENT_COBALT_HOVER
        pix = render_svg_pixmap(self.icon_name, color=icon_col, size=24)
        ix = int(r.left()) + 20
        iy = int(r.center().y()) - 12
        painter.drawPixmap(ix, iy, pix)

        tx = r.left() + 58
        tw = r.width() - 74
        t_font = QFont(self.font())
        t_font.setPixelSize(13)
        t_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(t_font)
        painter.setPen(QColor(TEXT_PRIMARY))
        painter.drawText(
            QRectF(tx, r.center().y() - 18, tw, 19),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.title_text,
        )

        s_font = QFont(self.font())
        s_font.setPixelSize(11)
        painter.setFont(s_font)
        painter.setPen(QColor(TEXT_SECONDARY if self._hovered else TEXT_MUTED))
        painter.drawText(
            QRectF(tx, r.center().y() + 2, tw, 17),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.subtitle_text,
        )
        painter.end()


def _build_procedural_addon_thumb(addon_type: str, size: int = 52) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#1D2533"))
    grad.setColorAt(1.0, QColor("#12151C"))
    painter.setBrush(grad)
    painter.setPen(QPen(QColor("#2D3748"), 1.0))
    painter.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 6.0, 6.0)

    crate_pix = render_svg_pixmap("crate", color=ACCENT_COBALT_HOVER, size=22)
    painter.drawPixmap((size - 22) // 2, (size - 22) // 2, crate_pix)
    painter.end()
    return pix


class WorkshopAddonCard(QFrame):
    """Clean visual card for a subscribed Workshop addon."""

    extract_requested = Signal(object)  # SubscribedAddonItem
    inspect_requested = Signal(object)  # SubscribedAddonItem
    update_requested = Signal(object)  # SubscribedAddonItem

    def __init__(self, item: SubscribedAddonItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self.setObjectName("AddonCard")
        self.setMinimumHeight(74)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 9, 12, 9)
        outer.setSpacing(12)

        # Thumbnail (52x52)
        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(52, 52)
        self.thumb_label.setScaledContents(True)
        if item.thumbnail_path and item.thumbnail_path.is_file():
            loaded = QPixmap(str(item.thumbnail_path))
            if not loaded.isNull():
                self.thumb_label.setPixmap(
                    loaded.scaled(
                        52,
                        52,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                self.thumb_label.setPixmap(_build_procedural_addon_thumb(item.addon_type))
        else:
            self.thumb_label.setPixmap(_build_procedural_addon_thumb(item.addon_type))
        outer.addWidget(self.thumb_label)

        # Center details
        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        title_lbl = QLabel(item.title)
        title_lbl.setStyleSheet("font-size: 14px; font-weight: 600; color: #E5E9F0;")
        top_row.addWidget(title_lbl, 1)

        size_badge = QLabel(format_bytes(item.file_size))
        size_badge.setProperty("badgeRole", "cobalt")
        top_row.addWidget(size_badge)

        mid.addLayout(top_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)

        self.id_btn = QPushButton(f"ID: {item.workshop_id}")
        self.id_btn.setProperty("btnRole", "idChip")
        self.id_btn.setIcon(make_svg_icon("copy", color="#60A5FA", size=12))
        self.id_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.id_btn.setToolTip("Click to copy Workshop ID")
        self.id_btn.clicked.connect(self._copy_workshop_id)
        meta_row.addWidget(self.id_btn)

        details_lbl = QLabel(f"{item.addon_type.capitalize()}  •  {item.file_count} files")
        details_lbl.setProperty("labelRole", "muted")
        meta_row.addWidget(details_lbl, 1)

        mid.addLayout(meta_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        mid.addWidget(self.progress_bar)

        outer.addLayout(mid, 1)

        # Single primary action + subtle browse icon button
        self.inspect_btn = QPushButton("View Files")
        self.inspect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.inspect_btn.clicked.connect(lambda: self.inspect_requested.emit(self.item))
        outer.addWidget(self.inspect_btn)

        self.extract_btn = QPushButton("Extract")
        self.extract_btn.setProperty("btnRole", "primary")
        self.extract_btn.setIcon(make_svg_icon("extract", color="#FFFFFF", size=14))
        self.extract_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.extract_btn.clicked.connect(lambda: self.extract_requested.emit(self.item))
        outer.addWidget(self.extract_btn)

    def _show_context_menu(self, pos) -> None:
        menu = QMenu(self)
        menu.addAction("Extract Addon...", lambda: self.extract_requested.emit(self.item))
        menu.addAction("View Internal Files", lambda: self.inspect_requested.emit(self.item))
        if self.item.workshop_id.isdigit():
            menu.addAction(
                "Load into Publish (Update This Addon)",
                lambda: self.update_requested.emit(self.item),
            )
        menu.addSeparator()
        if self.item.workshop_id.isdigit():
            menu.addAction(
                "Open on Steam Workshop",
                lambda: open_external_url(
                    f"https://steamcommunity.com/sharedfiles/filedetails/?id={self.item.workshop_id}"
                ),
            )
        menu.addAction(
            "Show .gma in File Manager",
            lambda: open_in_file_manager(self.item.gma_path),
        )
        menu.addAction("Copy Workshop ID", self._copy_workshop_id)
        menu.exec(self.mapToGlobal(pos))

    def _copy_workshop_id(self) -> None:
        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(self.item.workshop_id)
        self.id_btn.setText("Copied!")
        self.id_btn.setIcon(make_svg_icon("check", color="#34D399", size=12))
        QTimer.singleShot(1300, self._restore_id_chip)

    def _restore_id_chip(self) -> None:
        self.id_btn.setText(f"ID: {self.item.workshop_id}")
        self.id_btn.setIcon(make_svg_icon("copy", color="#60A5FA", size=12))

    def set_extraction_progress(self, active: bool, percent: int = 0, label: str = "") -> None:
        self.progress_bar.setVisible(active)
        self.extract_btn.setEnabled(not active)
        if active:
            self.progress_bar.setValue(percent)
            self.progress_bar.setFormat(f"{percent}%  {label}" if label else f"{percent}%")


class LogConsoleWidget(QFrame):
    """Collapsible bottom log drawer (hidden by default to keep workspace calm)."""

    close_requested = Signal()

    def __init__(self, mono_family: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("panelRole", "card")
        self.mono_family = mono_family

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 8)
        layout.setSpacing(5)

        header = QHBoxLayout()
        header.setSpacing(8)

        title = QLabel("Activity Log")
        title.setStyleSheet("font-size: 12px; font-weight: 600; color: #94A3B8;")
        header.addWidget(title)

        self.status_badge = QLabel("Ready")
        self.status_badge.setProperty("badgeRole", "neutral")
        header.addWidget(self.status_badge)

        header.addStretch(1)

        clear_btn = QPushButton("Clear")
        clear_btn.setStyleSheet("padding: 2px 9px; font-size: 11px;")
        clear_btn.clicked.connect(self.clear)
        header.addWidget(clear_btn)

        hide_btn = QPushButton("Hide")
        hide_btn.setStyleSheet("padding: 2px 9px; font-size: 11px;")
        hide_btn.clicked.connect(self.close_requested.emit)
        header.addWidget(hide_btn)

        layout.addLayout(header)

        self.editor = QPlainTextEdit()
        self.editor.setReadOnly(True)
        self.editor.setMaximumBlockCount(2000)
        font = QFont(mono_family)
        font.setPixelSize(12)
        self.editor.setFont(font)
        self.editor.setStyleSheet(
            f"background-color: #0E1014; border: 1px solid {BORDER_SUBTLE}; border-radius: 4px; padding: 6px;"
        )
        layout.addWidget(self.editor, 1)

    def append_log(self, level: str, message: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        lvl = level.upper()
        palette = {
            "INFO": "#94A3B8",
            "OK": "#34D399",
            "WARN": "#FBBF24",
            "ERROR": "#F87171",
            "CMD": "#60A5FA",
        }
        col = palette.get(lvl, "#CBD5E1")
        escaped = (
            message.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )
        html = (
            f'<span style="color:#475569;">[{ts}]</span> '
            f'<span style="color:{col}; font-weight:600;">{lvl}</span>  '
            f'<span style="color:#E2E8F0;">{escaped}</span>'
        )
        self.editor.appendHtml(html)
        sb = self.editor.verticalScrollBar()
        sb.setValue(sb.maximum())

    def set_status(self, text: str, badge_role: str = "cobalt") -> None:
        self.status_badge.setText(text)
        self.status_badge.setProperty("badgeRole", badge_role)
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)
        self.status_badge.adjustSize()

    def clear(self) -> None:
        self.editor.clear()
