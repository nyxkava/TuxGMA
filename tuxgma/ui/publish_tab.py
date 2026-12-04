"""Tab 1: Clean, Focused Addon Publisher for Garry's Mod Workshop."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tuxgma.core.config import AppConfig
from tuxgma.core.desktop import open_external_url
from tuxgma.core.gma import GMAArchiveInfo
from tuxgma.core.icon_utils import process_workshop_icon
from tuxgma.core.steam_paths import DetectedEnvironment, SubscribedAddonItem, detect_linux_environment
from tuxgma.core.uploader import WorkshopPublishRequest, WorkshopUploader
from tuxgma.core.whitelist import (
    ADDON_TAGS,
    ADDON_TYPES,
    AddonScanResult,
    scan_addon_directory,
)
from tuxgma.core.workers import PackWorker
from tuxgma.ui.svg_icons import make_svg_icon, render_svg_pixmap
from tuxgma.ui.theme import ACCENT_AMBER, format_bytes
from tuxgma.ui.widgets import TacticalDropZone

_TYPE_LABELS: dict[str, str] = {
    "servercontent": "Server Content",
    "gamemode": "Gamemode",
    "map": "Map",
    "weapon": "Weapon",
    "vehicle": "Vehicle",
    "npc": "NPC",
    "entity": "Entity",
    "tool": "Tool",
    "effects": "Effects",
    "model": "Model",
}


class IconPreviewBox(QFrame):
    """Clean 512x512 icon click/drop square."""

    image_dropped = Signal(Path)
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("panelRole", "subcard")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(156, 156)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        self.img_label = QLabel()
        self.img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.img_label, 1)

        self.caption_label = QLabel("Click or drop icon")
        self.caption_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption_label.setProperty("labelRole", "muted")
        self.caption_label.setStyleSheet("font-size: 11px;")
        lay.addWidget(self.caption_label)

        self.set_placeholder()

    def set_placeholder(self) -> None:
        pix = render_svg_pixmap("image", color="#64748B", size=34)
        self.img_label.setPixmap(pix)
        self.caption_label.setText("Click or drop icon")
        self.caption_label.setVisible(True)

    def set_preview_pixmap(self, pixmap: QPixmap) -> None:
        self.caption_label.setVisible(False)
        self.img_label.setPixmap(
            pixmap.scaled(
                142,
                142,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                    event.acceptProposedAction()
                    self.image_dropped.emit(p.resolve())
                    return


class FileScanDialog(QDialog):
    """On-demand pop-up showing allowed, ignored, and blocked files in the addon folder."""

    def __init__(self, scan: AddonScanResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Addon Files — {scan.folder.name}")
        self.resize(680, 440)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        summary = QLabel(
            f"{len(scan.valid_files)} valid files ({format_bytes(scan.total_valid_bytes)})  •  "
            f"{len(scan.ignored_files)} auto-ignored (.git, .psd, etc.)  •  "
            f"{len(scan.invalid_files)} blocked by Garry's Mod whitelist"
        )
        summary.setProperty("labelRole", "muted")
        lay.addWidget(summary)

        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Status", "File Path", "Size", "Note"])
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hh = table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

        rows = list(scan.invalid_files) + list(scan.valid_files) + list(scan.ignored_files)
        table.setRowCount(len(rows))
        for idx, item in enumerate(rows):
            status_map = {
                "valid": ("Ready", "#34D399"),
                "invalid": ("Blocked", ACCENT_AMBER),
                "ignored": ("Ignored", "#64748B"),
            }
            st_text, st_col = status_map.get(item.status, (item.status, "#CBD5E1"))
            st_cell = QTableWidgetItem(st_text)
            st_cell.setForeground(QColor(st_col))
            table.setItem(idx, 0, st_cell)
            table.setItem(idx, 1, QTableWidgetItem(item.normalized_rel_path))
            sz_cell = QTableWidgetItem(format_bytes(item.size))
            sz_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(idx, 2, sz_cell)
            table.setItem(idx, 3, QTableWidgetItem(item.reason))

        lay.addWidget(table, 1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        close_row.addWidget(close_btn)
        lay.addLayout(close_row)


class PublishTab(QWidget):
    """Streamlined, uncluttered Publish / Update tab using pure-Python GMA + native gmpublish."""

    log_message = Signal(str, str)
    status_changed = Signal(str, str)
    environment_updated = Signal(object)

    def __init__(
        self,
        config: AppConfig,
        detected_env: DetectedEnvironment,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.detected_env = detected_env

        self.current_addon_dir: Path | None = None
        self.current_scan: AddonScanResult | None = None
        self.current_icon_path: Path | None = None
        self._preview_tmp_dir = tempfile.TemporaryDirectory(prefix="tuxgma_iconprev_")
        self._pack_worker: PackWorker | None = None
        self._staged_pack_gma: Path | None = None

        self.uploader = WorkshopUploader(self)
        self.uploader.log_emitted.connect(self.log_message.emit)
        self.uploader.progress_changed.connect(self._on_upload_progress)
        self.uploader.upload_finished.connect(self._on_upload_finished)

        self._build_ui()

    def _cleanup_temp_dir(self) -> None:
        try:
            self._preview_tmp_dir.cleanup()
        except OSError:
            pass

    def update_environment(self, env: DetectedEnvironment) -> None:
        self.detected_env = env

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        # 1. Top Mode Bar: [ New Addon | Update Existing ]  ..........  [ Presets ▾ ]
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)

        self.btn_mode_new = QPushButton("New Addon")
        self.btn_mode_new.setProperty("btnRole", "tagPill")
        self.btn_mode_new.setCheckable(True)
        self.btn_mode_new.setChecked(True)
        self.btn_mode_new.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_mode_update = QPushButton("Update Existing")
        self.btn_mode_update.setProperty("btnRole", "tagPill")
        self.btn_mode_update.setCheckable(True)
        self.btn_mode_update.setCursor(Qt.CursorShape.PointingHandCursor)

        self.mode_group.addButton(self.btn_mode_new, 0)
        self.mode_group.addButton(self.btn_mode_update, 1)
        self.mode_group.idClicked.connect(self._on_mode_switched)

        top_bar.addWidget(self.btn_mode_new)
        top_bar.addWidget(self.btn_mode_update)
        top_bar.addStretch(1)

        preset_btn = QPushButton("Presets")
        menu = QMenu(preset_btn)
        menu.addAction("Load Preset (.json)...", self._load_preset_dialog)
        menu.addAction("Save Preset (.json)...", self._save_preset_dialog)
        menu.addSeparator()
        menu.addAction("Save addon.json into Addon Folder", self._write_addon_json_to_folder)
        preset_btn.setMenu(menu)
        top_bar.addWidget(preset_btn)

        outer.addLayout(top_bar)

        # 2. Addon Folder Drop Zone + 1-Line Validation Status
        self.drop_zone = TacticalDropZone(
            "Drop your addon folder here, or click to browse",
            "Contains lua/, materials/, models/, sound/, or maps/",
            accept_dirs=True,
            allowed_extensions=(),
            icon_name="folder",
            compact=True,
        )
        self.drop_zone.path_dropped.connect(self.load_addon_folder)
        self.drop_zone.clicked.connect(self._browse_addon_folder)
        outer.addWidget(self.drop_zone)

        self.scan_bar = QWidget()
        self.scan_bar.setVisible(False)
        sb_lay = QHBoxLayout(self.scan_bar)
        sb_lay.setContentsMargins(4, 0, 4, 0)
        sb_lay.setSpacing(10)

        self.scan_summary_lbl = QLabel()
        sb_lay.addWidget(self.scan_summary_lbl, 1)

        self.view_files_btn = QPushButton("Inspect Files")
        self.view_files_btn.setStyleSheet("padding: 3px 10px; font-size: 12px;")
        self.view_files_btn.clicked.connect(self._show_files_dialog)
        sb_lay.addWidget(self.view_files_btn)
        outer.addWidget(self.scan_bar)

        # 3. Main Details Card
        card = QFrame()
        card.setProperty("panelRole", "card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(18, 16, 18, 16)
        card_lay.setSpacing(14)

        upper_split = QHBoxLayout()
        upper_split.setSpacing(20)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        lbl_title = QLabel("Title")
        lbl_title.setProperty("labelRole", "fieldLabel")
        form.addWidget(lbl_title, 0, 0)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("My Garry's Mod Addon")
        form.addWidget(self.title_edit, 0, 1, 1, 2)

        lbl_cat = QLabel("Category")
        lbl_cat.setProperty("labelRole", "fieldLabel")
        form.addWidget(lbl_cat, 1, 0)
        self.type_combo = QComboBox()
        for t in ADDON_TYPES:
            self.type_combo.addItem(_TYPE_LABELS.get(t, t.capitalize()), t)
        self.type_combo.setCurrentIndex(ADDON_TYPES.index("servercontent"))
        form.addWidget(self.type_combo, 1, 1, 1, 2)

        lbl_tags = QLabel("Tags")
        lbl_tags.setProperty("labelRole", "fieldLabel")
        form.addWidget(lbl_tags, 2, 0)

        self.tag1_combo = QComboBox()
        self.tag1_combo.addItem("None", "")
        for tg in ADDON_TAGS:
            self.tag1_combo.addItem(tg.capitalize(), tg)
        form.addWidget(self.tag1_combo, 2, 1)

        self.tag2_combo = QComboBox()
        self.tag2_combo.addItem("None", "")
        for tg in ADDON_TAGS:
            self.tag2_combo.addItem(tg.capitalize(), tg)
        form.addWidget(self.tag2_combo, 2, 2)

        # Update-only row: Workshop ID
        self.lbl_pfid = QLabel("Workshop ID")
        self.lbl_pfid.setProperty("labelRole", "fieldLabel")
        self.lbl_pfid.setVisible(False)
        form.addWidget(self.lbl_pfid, 3, 0)

        self.pfid_edit = QLineEdit()
        self.pfid_edit.setProperty("monoInput", True)
        self.pfid_edit.setPlaceholderText("e.g. 3141592653")
        self.pfid_edit.setVisible(False)
        form.addWidget(self.pfid_edit, 3, 1, 1, 2)

        upper_split.addLayout(form, 1)

        # Right side: 512x512 Icon Box
        icon_col = QVBoxLayout()
        icon_col.setSpacing(4)
        self.icon_box = IconPreviewBox()
        self.icon_box.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.icon_box.customContextMenuRequested.connect(self._show_icon_context_menu)
        self.icon_box.clicked.connect(self._browse_icon_file)
        self.icon_box.image_dropped.connect(self.set_icon_file)
        icon_col.addWidget(self.icon_box, 0, Qt.AlignmentFlag.AlignTop)

        self.icon_info_lbl = QLabel("512×512 PNG/JPG")
        self.icon_info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_info_lbl.setProperty("labelRole", "muted")
        self.icon_info_lbl.setStyleSheet("font-size: 11px;")
        icon_col.addWidget(self.icon_info_lbl)
        upper_split.addLayout(icon_col)

        card_lay.addLayout(upper_split)

        # Description & (Update-only) Changelog
        texts_row = QHBoxLayout()
        texts_row.setSpacing(14)

        desc_col = QVBoxLayout()
        desc_col.setSpacing(4)
        desc_lbl = QLabel("Description")
        desc_lbl.setProperty("labelRole", "fieldLabel")
        desc_col.addWidget(desc_lbl)
        self.desc_edit = QPlainTextEdit()
        self.desc_edit.setPlaceholderText("Describe what your addon does...")
        desc_col.addWidget(self.desc_edit, 1)
        texts_row.addLayout(desc_col, 3)

        self.chg_widget = QWidget()
        self.chg_widget.setVisible(False)
        chg_col = QVBoxLayout(self.chg_widget)
        chg_col.setContentsMargins(0, 0, 0, 0)
        chg_col.setSpacing(4)
        chg_lbl = QLabel("Update Changelog")
        chg_lbl.setProperty("labelRole", "fieldLabel")
        chg_col.addWidget(chg_lbl)
        self.changelog_edit = QPlainTextEdit()
        self.changelog_edit.setPlaceholderText("What changed in this update?")
        chg_col.addWidget(self.changelog_edit, 1)
        texts_row.addWidget(self.chg_widget, 2)

        card_lay.addLayout(texts_row, 1)
        outer.addWidget(card, 1)

        # 4. Clean Action Footer
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        outer.addWidget(self.progress_bar)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch(1)

        self.abort_btn = QPushButton("Cancel")
        self.abort_btn.setProperty("btnRole", "danger")
        self.abort_btn.setVisible(False)
        self.abort_btn.clicked.connect(self._abort_active_job)
        footer.addWidget(self.abort_btn)

        self.publish_btn = QPushButton("Publish to Workshop")
        self.publish_btn.setProperty("btnRole", "primary")
        self.publish_btn.setMinimumHeight(36)
        self.publish_btn.setMinimumWidth(190)
        self.publish_btn.setIcon(make_svg_icon("publish", color="#FFFFFF", size=16))
        self.publish_btn.clicked.connect(self._start_publish_pipeline)
        footer.addWidget(self.publish_btn)

        outer.addLayout(footer)

    def _on_mode_switched(self, mode_id: int) -> None:
        is_update = mode_id == 1
        self.lbl_pfid.setVisible(is_update)
        self.pfid_edit.setVisible(is_update)
        self.chg_widget.setVisible(is_update)
        self.publish_btn.setText("Publish Update" if is_update else "Publish to Workshop")

    def selected_tags(self) -> list[str]:
        out: list[str] = []
        for cb in (self.tag1_combo, self.tag2_combo):
            val = str(cb.currentData() or "").strip()
            if val and val not in out:
                out.append(val)
        return out

    def set_selected_tags(self, tags: list[str]) -> None:
        clean = [t.lower().strip() for t in tags if t.lower().strip() in ADDON_TAGS]
        self.tag1_combo.setCurrentIndex(
            max(0, self.tag1_combo.findData(clean[0])) if len(clean) >= 1 else 0
        )
        self.tag2_combo.setCurrentIndex(
            max(0, self.tag2_combo.findData(clean[1])) if len(clean) >= 2 else 0
        )

    def _browse_addon_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Addon Folder", self.config.last_directory
        )
        if chosen:
            p = Path(chosen)
            self.config.last_directory = str(p.parent)
            self.config.save_safe()
            self.load_addon_folder(p)

    def load_addon_folder(self, folder: Path) -> None:
        if not folder.is_dir():
            return
        self.current_addon_dir = folder.resolve()
        self.drop_zone.set_status_text(
            self.current_addon_dir.name,
            str(self.current_addon_dir),
        )
        self._rescan_current_folder(populate_metadata=True)

    def _rescan_current_folder(self, populate_metadata: bool = False) -> None:
        if self.current_addon_dir is None:
            return
        scan = scan_addon_directory(
            self.current_addon_dir,
            auto_filter_defaults=self.config.auto_filter_ignored,
        )
        self.current_scan = scan
        self.scan_bar.setVisible(True)

        if scan.invalid_files:
            names = ", ".join(f.original_rel_path for f in scan.invalid_files[:2])
            more = f" +{len(scan.invalid_files) - 2} more" if len(scan.invalid_files) > 2 else ""
            self.scan_summary_lbl.setText(
                f"⚠ {len(scan.invalid_files)} unsupported file(s) blocked by Garry's Mod ({names}{more})  •  "
                f"{len(scan.valid_files)} valid files"
            )
            self.scan_summary_lbl.setStyleSheet(f"color: {ACCENT_AMBER}; font-size: 12px; font-weight: 600;")
        else:
            ig_note = f"  •  {len(scan.ignored_files)} dev files auto-ignored" if scan.ignored_files else ""
            self.scan_summary_lbl.setText(
                f"✓ {len(scan.valid_files)} files ready ({format_bytes(scan.total_valid_bytes)}){ig_note}"
            )
            self.scan_summary_lbl.setStyleSheet("color: #34D399; font-size: 12px; font-weight: 600;")

        if populate_metadata:
            if scan.addon_json_data:
                aj = scan.addon_json_data
                if isinstance(aj.get("title"), str) and aj["title"].strip():
                    self.title_edit.setText(aj["title"].strip())
                if isinstance(aj.get("type"), str):
                    idx = self.type_combo.findData(aj["type"].lower().strip())
                    if idx >= 0:
                        self.type_combo.setCurrentIndex(idx)
                if isinstance(aj.get("tags"), list):
                    self.set_selected_tags([str(x) for x in aj["tags"]])
                if isinstance(aj.get("description"), str) and not self.desc_edit.toPlainText().strip():
                    self.desc_edit.setPlainText(aj["description"])
            elif not self.title_edit.text().strip():
                self.title_edit.setText(self.current_addon_dir.name)

            for cand_name in ("icon.png", "icon.jpg", "icon.jpeg", "preview.png", "preview.jpg"):
                cand = self.current_addon_dir / cand_name
                if cand.is_file():
                    self.set_icon_file(cand)
                    break

    def _show_files_dialog(self) -> None:
        if self.current_scan is None:
            return
        dlg = FileScanDialog(self.current_scan, self)
        dlg.exec()

    def _browse_icon_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Addon Icon",
            self.config.last_directory,
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if chosen:
            self.set_icon_file(Path(chosen))

    def set_icon_file(self, image_path: Path) -> None:
        if not image_path.is_file():
            return
        self.current_icon_path = image_path.resolve()
        try:
            out_preview = Path(self._preview_tmp_dir.name) / "live_preview_512.jpg"
            _, nbytes, orig = process_workshop_icon(
                self.current_icon_path,
                out_preview,
                mode=self.config.icon_resize_mode,
                output_format="JPEG",
            )
            pix = QPixmap(str(out_preview))
            if not pix.isNull():
                self.icon_box.set_preview_pixmap(pix)
            self.icon_box.setToolTip(
                f"{self.current_icon_path.name} ({orig[0]}×{orig[1]} → 512×512 JPEG, {format_bytes(nbytes)})"
            )
            self.icon_info_lbl.setText(f"512×512 ({format_bytes(nbytes)})")
        except Exception as exc:
            self.icon_info_lbl.setText("Invalid image")
            self.log_message.emit("ERROR", f"Icon processing failed: {exc}")

    def clear_icon(self) -> None:
        self.current_icon_path = None
        self.icon_box.set_placeholder()
        self.icon_box.setToolTip("")
        self.icon_info_lbl.setText("512×512 PNG/JPG")

    def _show_icon_context_menu(self, pos) -> None:
        menu = QMenu(self)
        menu.addAction("Choose Icon Image...", self._browse_icon_file)
        if self.current_icon_path is not None:
            menu.addAction("Remove Icon", self.clear_icon)
        menu.exec(self.icon_box.mapToGlobal(pos))

    def populate_from_workshop_item(self, item: SubscribedAddonItem) -> None:
        """Pre-fill Update Existing mode from a Subscribed Workshop Addon card."""
        self.btn_mode_update.setChecked(True)
        self._on_mode_switched(1)
        if item.workshop_id.isdigit():
            self.pfid_edit.setText(item.workshop_id)
        if item.title:
            self.title_edit.setText(item.title)
        t_idx = self.type_combo.findData(item.addon_type.lower().strip())
        if t_idx >= 0:
            self.type_combo.setCurrentIndex(t_idx)
        if item.tags:
            self.set_selected_tags(item.tags)
        if item.description and item.description != "Description":
            self.desc_edit.setPlainText(item.description)
        if item.thumbnail_path and item.thumbnail_path.is_file():
            self.set_icon_file(item.thumbnail_path)

    def _write_addon_json_to_folder(self) -> None:
        if self.current_addon_dir is None:
            QMessageBox.information(self, "No Folder Selected", "Drop or select an addon folder first.")
            return
        meta = {
            "title": self.title_edit.text().strip() or self.current_addon_dir.name,
            "type": str(self.type_combo.currentData() or "servercontent"),
            "tags": self.selected_tags(),
            "ignore": ["*.psd", "*.pdn", "*.svn*", "*.git*"],
        }
        desc = self.desc_edit.toPlainText().strip()
        if desc:
            meta["description"] = desc
        out_file = self.current_addon_dir / "addon.json"
        out_file.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.log_message.emit("OK", f"Saved {out_file}")
        self._rescan_current_folder(populate_metadata=False)

    def _save_preset_dialog(self) -> None:
        presets_dir = Path(self.config.presets_directory)
        presets_dir.mkdir(parents=True, exist_ok=True)
        default_name = (self.title_edit.text().strip() or "preset").lower().replace(" ", "_") + ".json"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save Preset", str(presets_dir / default_name), "JSON Presets (*.json)"
        )
        if not out_path:
            return
        payload = {
            "addon_folder": str(self.current_addon_dir) if self.current_addon_dir else "",
            "title": self.title_edit.text().strip(),
            "type": str(self.type_combo.currentData()),
            "tags": self.selected_tags(),
            "published_file_id": self.pfid_edit.text().strip() if self.btn_mode_update.isChecked() else "",
            "description": self.desc_edit.toPlainText(),
            "changelog": self.changelog_edit.toPlainText(),
            "icon_path": str(self.current_icon_path) if self.current_icon_path else "",
        }
        target = Path(out_path)
        if target.suffix.lower() != ".json":
            target = target.with_suffix(".json")
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.log_message.emit("OK", f"Saved preset to {target}")

    def _load_preset_dialog(self) -> None:
        presets_dir = Path(self.config.presets_directory)
        presets_dir.mkdir(parents=True, exist_ok=True)
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Load Preset", str(presets_dir), "JSON Presets (*.json)"
        )
        if not chosen:
            return
        try:
            data = json.loads(Path(chosen).read_text(encoding="utf-8"))
            folder_str = str(data.get("addon_folder", "")).strip()
            if folder_str and Path(folder_str).is_dir():
                self.load_addon_folder(Path(folder_str))

            self.title_edit.setText(str(data.get("title", "")))
            t_idx = self.type_combo.findData(str(data.get("type", "servercontent")).lower())
            if t_idx >= 0:
                self.type_combo.setCurrentIndex(t_idx)
            if isinstance(data.get("tags"), list):
                self.set_selected_tags([str(t) for t in data["tags"]])

            pfid = str(data.get("published_file_id", "")).strip()
            if pfid:
                self.btn_mode_update.setChecked(True)
                self._on_mode_switched(1)
                self.pfid_edit.setText(pfid)
            else:
                self.btn_mode_new.setChecked(True)
                self._on_mode_switched(0)

            self.desc_edit.setPlainText(str(data.get("description", "")))
            self.changelog_edit.setPlainText(str(data.get("changelog", "")))

            icon_str = str(data.get("icon_path", "")).strip()
            if icon_str and Path(icon_str).is_file():
                self.set_icon_file(Path(icon_str))
        except Exception as exc:
            QMessageBox.critical(self, "Could Not Load Preset", str(exc))

    def _ensure_gmpublish_detected(self) -> bool:
        """Re-run discovery if needed; if still missing, prompt user to pick their GarrysMod folder."""
        if self.detected_env.gmpublish_linux_bin is not None and self.detected_env.gmpublish_linux_bin.is_file():
            return True

        refreshed = detect_linux_environment(
            configured_steam_root=self.config.steam_root,
            extra_libraries=self.config.extra_library_paths,
            configured_gmod_path=self.config.gmod_path,
        )
        if refreshed.gmpublish_linux_bin is not None:
            self.detected_env = refreshed
            self.environment_updated.emit(refreshed)
            return True

        ans = QMessageBox.question(
            self,
            "Locate Garry's Mod Folder",
            "TuxGMA couldn't automatically find Garry's Mod's Linux `gmpublish` binary in the default Steam directory.\n\n"
            "Would you like to select your `GarrysMod` installation folder now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return False

        chosen = QFileDialog.getExistingDirectory(
            self,
            "Select Garry's Mod Folder (e.g. .../steamapps/common/GarrysMod)",
            str(Path.home()),
        )
        if not chosen:
            return False

        self.config.gmod_path = chosen
        self.config.save_safe()
        refreshed = detect_linux_environment(
            configured_steam_root=self.config.steam_root,
            extra_libraries=self.config.extra_library_paths,
            configured_gmod_path=self.config.gmod_path,
        )
        self.detected_env = refreshed
        self.environment_updated.emit(refreshed)

        if refreshed.gmpublish_linux_bin is None:
            gmod_root = refreshed.gmod_dir or Path(chosen)
            proton_hint = ""
            if (gmod_root / "bin" / "gmpublish.exe").is_file() or (gmod_root / "bin" / "win64" / "gmpublish.exe").is_file():
                proton_hint = (
                    "\n\nNote: Your Garry's Mod folder currently has Windows `.exe` binaries (`gmpublish.exe`) "
                    "because Steam Play (Proton) is forced in Garry's Mod -> Properties -> Compatibility. "
                    "Uncheck 'Force the use of a specific Steam Play compatibility tool' (or select the `x86-64` Linux beta) "
                    "so Steam downloads native Linux `gmpublish`."
                )
            QMessageBox.warning(
                self,
                "Linux gmpublish Not Found",
                f"Could not find `gmpublish` or `gmpublish_linux` inside:\n{chosen}{proton_hint}",
            )
            return False
        return True

    def _start_publish_pipeline(self) -> None:
        if self.current_addon_dir is None or not self.current_addon_dir.is_dir():
            QMessageBox.warning(self, "Select Addon Folder", "Drop or choose your addon folder first.")
            return

        self._rescan_current_folder(populate_metadata=False)
        assert self.current_scan is not None

        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "Title Required", "Enter a title for your addon.")
            return

        is_update = self.btn_mode_update.isChecked()
        pfid = self.pfid_edit.text().strip() if is_update else ""
        if is_update and (not pfid or not pfid.isdigit()):
            QMessageBox.warning(
                self,
                "Workshop ID Required",
                "Enter the numeric Workshop ID of the addon you want to update.",
            )
            return

        if self.current_scan.invalid_files and not self.config.warn_invalid_whitelist:
            QMessageBox.warning(
                self,
                "Unsupported Files Found",
                f"{len(self.current_scan.invalid_files)} file(s) in your folder are blocked by Garry's Mod's whitelist.\n\n"
                "Click 'Inspect Files' to see which files need to be removed.",
            )
            return

        if not is_update and self.current_icon_path is None:
            QMessageBox.warning(
                self,
                "Icon Required",
                "Add an icon image on the right (it will be resized to 512×512 automatically).",
            )
            return

        if not self._ensure_gmpublish_detected():
            return

        if self.config.packer_backend == "gmad_linux":
            self._write_addon_json_to_folder()

        tmp_gma = Path(self._preview_tmp_dir.name) / f"{self.current_addon_dir.name.lower()}.gma"
        self._staged_pack_gma = tmp_gma

        self._set_busy(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(5)
        self.progress_bar.setFormat("Packing .gma...")
        self.status_changed.emit("Packing", "cobalt")

        author_name = (
            self.config.default_author
            or self.detected_env.steam_persona_name
            or self.detected_env.steam_username
            or "Author Name"
        )

        self._pack_worker = PackWorker(
            backend=self.config.packer_backend,
            addon_dir=self.current_addon_dir,
            output_gma=tmp_gma,
            title=self.title_edit.text().strip(),
            description=self.desc_edit.toPlainText().strip(),
            addon_type=str(self.type_combo.currentData() or "servercontent"),
            tags=self.selected_tags(),
            author=author_name,
            auto_filter_defaults=self.config.auto_filter_ignored,
            warn_invalid=self.config.warn_invalid_whitelist,
            gmad_bin=self.detected_env.gmad_linux_bin,
            gmod_root=self.detected_env.gmod_dir,
            steam_root=self.detected_env.steam_root,
        )
        self._pack_worker.progress.connect(
            lambda p, lbl: (
                self.progress_bar.setValue(p // 2),
                self.progress_bar.setFormat(f"{p // 2}% — {lbl}"),
            )
        )
        self._pack_worker.finished_ok.connect(self._on_pack_succeeded)
        self._pack_worker.failed.connect(self._on_pack_failed)
        self._pack_worker.start()

    def _set_busy(self, busy: bool) -> None:
        self.publish_btn.setEnabled(not busy)
        self.abort_btn.setVisible(busy)

    def _on_pack_succeeded(self, info: GMAArchiveInfo, summary: str) -> None:
        self.log_message.emit("OK", summary)
        self.status_changed.emit("Uploading", "amber")

        is_update = self.btn_mode_update.isChecked()
        pfid = self.pfid_edit.text().strip() if is_update else ""

        req = WorkshopPublishRequest(
            gma_path=info.source_path,
            title=self.title_edit.text().strip(),
            description=self.desc_edit.toPlainText().strip(),
            changelog=self.changelog_edit.toPlainText().strip() if is_update else "",
            published_file_id=pfid,
            icon_source_path=self.current_icon_path,
            icon_resize_mode=self.config.icon_resize_mode,
            gmpublish_bin=self.detected_env.gmpublish_linux_bin,
            gmod_root=self.detected_env.gmod_dir,
            steam_root=self.detected_env.steam_root,
        )
        self.uploader.start_upload(req)

    def _on_pack_failed(self, err: str) -> None:
        self._set_busy(False)
        self.progress_bar.setVisible(False)
        self.status_changed.emit("Error", "amber")
        self.log_message.emit("ERROR", err)
        QMessageBox.critical(self, "Packing Failed", err)

    def _on_upload_progress(self, pct: int, label: str) -> None:
        overall = 50 + (pct // 2)
        self.progress_bar.setValue(overall)
        self.progress_bar.setFormat(f"{overall}% — {label}")

    def _on_upload_finished(self, success: bool, published_id: str, summary: str) -> None:
        self._set_busy(False)
        if self._staged_pack_gma and self._staged_pack_gma.exists():
            try:
                self._staged_pack_gma.unlink()
            except OSError:
                pass

        if success:
            self.status_changed.emit("Published", "ok")
            self.progress_bar.setValue(100)
            self.progress_bar.setFormat("Published!")
            if published_id and published_id.isdigit():
                self.btn_mode_update.setChecked(True)
                self._on_mode_switched(1)
                self.pfid_edit.setText(published_id)

                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Information)
                box.setWindowTitle("Published to Workshop")
                box.setText(summary)
                open_ws_btn = box.addButton("Open on Steam Workshop", QMessageBox.ButtonRole.ActionRole)
                copy_id_btn = box.addButton("Copy ID", QMessageBox.ButtonRole.ActionRole)
                box.addButton(QMessageBox.StandardButton.Ok)
                box.exec()
                if box.clickedButton() == open_ws_btn:
                    open_external_url(
                        f"https://steamcommunity.com/sharedfiles/filedetails/?id={published_id}"
                    )
                elif box.clickedButton() == copy_id_btn:
                    clip = QGuiApplication.clipboard()
                    if clip is not None:
                        clip.setText(published_id)
            else:
                QMessageBox.information(self, "Published to Workshop", summary)
        else:
            self.progress_bar.setVisible(False)
            self.status_changed.emit("Upload Failed", "amber")
            QMessageBox.warning(self, "Upload Failed", summary)

    def _abort_active_job(self) -> None:
        if self.uploader.is_running():
            self.uploader.cancel()
        self._set_busy(False)
        self.progress_bar.setVisible(False)
        self.status_changed.emit("Ready", "neutral")
