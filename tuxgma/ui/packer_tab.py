"""Tab 2: Clean Mode-Switched `.gma` Extractor & Local Folder Packer."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tuxgma.core.config import AppConfig
from tuxgma.core.desktop import open_in_file_manager, open_local_file
from tuxgma.core.gma import GMAArchiveInfo, GMAError, extract_gma, inspect_gma, verify_gma_crc
from tuxgma.core.steam_paths import DetectedEnvironment
from tuxgma.core.whitelist import ADDON_TAGS, ADDON_TYPES, scan_addon_directory
from tuxgma.core.workers import ExtractWorker, PackWorker
from tuxgma.ui.svg_icons import make_svg_icon
from tuxgma.ui.theme import ACCENT_AMBER, format_bytes
from tuxgma.ui.widgets import TacticalDropZone


class PackerExtractorTab(QWidget):
    """Focused 2-mode workspace: Extract a `.gma` archive OR Pack a folder locally."""

    log_message = Signal(str, str)
    status_changed = Signal(str, str)

    def __init__(
        self,
        config: AppConfig,
        detected_env: DetectedEnvironment,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.detected_env = detected_env

        self.loaded_gma_info: GMAArchiveInfo | None = None
        self.pack_source_dir: Path | None = None
        self._extract_worker: ExtractWorker | None = None
        self._pack_worker: PackWorker | None = None
        self._preview_tmp_dir = tempfile.TemporaryDirectory(prefix="tuxgma_preview_")

        self._build_ui()

    def cleanup_temp_dir(self) -> None:
        try:
            self._preview_tmp_dir.cleanup()
        except OSError:
            pass

    def update_environment(self, env: DetectedEnvironment) -> None:
        self.detected_env = env

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        # Segmented Mode Switcher: [ Extract .gma | Pack Folder ]
        mode_bar = QHBoxLayout()
        mode_bar.setSpacing(8)

        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)

        self.btn_extract_mode = QPushButton("Extract .gma")
        self.btn_extract_mode.setProperty("btnRole", "tagPill")
        self.btn_extract_mode.setCheckable(True)
        self.btn_extract_mode.setChecked(True)
        self.btn_extract_mode.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_pack_mode = QPushButton("Pack Folder")
        self.btn_pack_mode.setProperty("btnRole", "tagPill")
        self.btn_pack_mode.setCheckable(True)
        self.btn_pack_mode.setCursor(Qt.CursorShape.PointingHandCursor)

        self.mode_group.addButton(self.btn_extract_mode, 0)
        self.mode_group.addButton(self.btn_pack_mode, 1)

        mode_bar.addWidget(self.btn_extract_mode)
        mode_bar.addWidget(self.btn_pack_mode)
        mode_bar.addStretch(1)
        root.addLayout(mode_bar)

        self.mode_stack = QStackedWidget()
        self.mode_group.idClicked.connect(self.mode_stack.setCurrentIndex)

        # ================= PAGE 0: Extract .gma =================
        ex_page = QWidget()
        ex_lay = QVBoxLayout(ex_page)
        ex_lay.setContentsMargins(0, 0, 0, 0)
        ex_lay.setSpacing(10)

        self.gma_drop = TacticalDropZone(
            "Drop a .gma file here, or click to open",
            "Preview internal files and sizes before extracting",
            accept_dirs=False,
            allowed_extensions=(".gma", ".bin"),
            icon_name="crate",
            compact=True,
        )
        self.gma_drop.path_dropped.connect(self.load_gma_archive)
        self.gma_drop.clicked.connect(self._browse_gma_file)
        ex_lay.addWidget(self.gma_drop)

        ex_card = QFrame()
        ex_card.setProperty("panelRole", "card")
        ec_lay = QVBoxLayout(ex_card)
        ec_lay.setContentsMargins(14, 12, 14, 12)
        ec_lay.setSpacing(10)

        info_row = QHBoxLayout()
        self.lbl_gma_summary = QLabel("No .gma file opened yet")
        self.lbl_gma_summary.setProperty("labelRole", "muted")
        info_row.addWidget(self.lbl_gma_summary, 1)

        self.tree_filter_edit = QLineEdit()
        self.tree_filter_edit.setMaximumWidth(260)
        self.tree_filter_edit.setPlaceholderText("Search files...")
        self.tree_filter_edit.textChanged.connect(self._rebuild_file_tree)
        info_row.addWidget(self.tree_filter_edit)
        ec_lay.addLayout(info_row)

        self.file_tree = QTreeWidget()
        self.file_tree.setColumnCount(2)
        self.file_tree.setHeaderLabels(["File / Folder", "Size"])
        self.file_tree.setAlternatingRowColors(True)
        self.file_tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.file_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_tree.customContextMenuRequested.connect(self._show_tree_context_menu)
        self.file_tree.itemDoubleClicked.connect(self._preview_tree_item)
        self.file_tree.itemSelectionChanged.connect(self._on_tree_selection_changed)
        th = self.file_tree.header()
        th.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        th.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        ec_lay.addWidget(self.file_tree, 1)

        self.extract_progress = QProgressBar()
        self.extract_progress.setRange(0, 100)
        self.extract_progress.setVisible(False)
        ec_lay.addWidget(self.extract_progress)

        ex_footer = QHBoxLayout()
        ex_footer.addStretch(1)

        self.extract_sel_btn = QPushButton("Extract Selected...")
        self.extract_sel_btn.setEnabled(False)
        self.extract_sel_btn.clicked.connect(lambda: self._start_extraction(selected_only=True))
        ex_footer.addWidget(self.extract_sel_btn)

        self.extract_all_btn = QPushButton("Extract All...")
        self.extract_all_btn.setProperty("btnRole", "primary")
        self.extract_all_btn.setMinimumHeight(34)
        self.extract_all_btn.setIcon(make_svg_icon("extract", color="#FFFFFF", size=15))
        self.extract_all_btn.setEnabled(False)
        self.extract_all_btn.clicked.connect(lambda: self._start_extraction(selected_only=False))
        ex_footer.addWidget(self.extract_all_btn)

        ec_lay.addLayout(ex_footer)
        ex_lay.addWidget(ex_card, 1)

        self.mode_stack.addWidget(ex_page)

        # ================= PAGE 1: Pack Folder Locally =================
        pk_page = QWidget()
        pk_lay = QVBoxLayout(pk_page)
        pk_lay.setContentsMargins(0, 0, 0, 0)
        pk_lay.setSpacing(12)

        self.pack_drop = TacticalDropZone(
            "Drop an addon folder here, or click to choose",
            "Packs your folder into a local .gma file without uploading to Steam",
            accept_dirs=True,
            allowed_extensions=(),
            icon_name="folder",
            accent_mode="amber",
            compact=True,
        )
        self.pack_drop.path_dropped.connect(self.load_folder_for_packing)
        self.pack_drop.clicked.connect(self._browse_pack_folder)
        pk_lay.addWidget(self.pack_drop)

        pk_card = QFrame()
        pk_card.setProperty("panelRole", "card")
        pc_lay = QVBoxLayout(pk_card)
        pc_lay.setContentsMargins(18, 16, 18, 16)
        pc_lay.setSpacing(12)

        self.pack_scan_summary = QLabel("Select an addon folder above to prepare packing.")
        self.pack_scan_summary.setProperty("labelRole", "muted")
        pc_lay.addWidget(self.pack_scan_summary)

        pform = QGridLayout()
        pform.setHorizontalSpacing(12)
        pform.setVerticalSpacing(10)

        l_title = QLabel("Addon Title")
        l_title.setProperty("labelRole", "fieldLabel")
        pform.addWidget(l_title, 0, 0)
        self.pack_title_edit = QLineEdit()
        self.pack_title_edit.setPlaceholderText("My Local Addon")
        pform.addWidget(self.pack_title_edit, 0, 1, 1, 2)

        l_type = QLabel("Category")
        l_type.setProperty("labelRole", "fieldLabel")
        pform.addWidget(l_type, 1, 0)
        self.pack_type_combo = QComboBox()
        for t in ADDON_TYPES:
            self.pack_type_combo.addItem(t.capitalize(), t)
        self.pack_type_combo.setCurrentIndex(ADDON_TYPES.index("servercontent"))
        pform.addWidget(self.pack_type_combo, 1, 1, 1, 2)

        l_tags = QLabel("Tags")
        l_tags.setProperty("labelRole", "fieldLabel")
        pform.addWidget(l_tags, 2, 0)

        self.pack_tag1 = QComboBox()
        self.pack_tag1.addItem("None", "")
        for tg in ADDON_TAGS:
            self.pack_tag1.addItem(tg.capitalize(), tg)
        pform.addWidget(self.pack_tag1, 2, 1)

        self.pack_tag2 = QComboBox()
        self.pack_tag2.addItem("None", "")
        for tg in ADDON_TAGS:
            self.pack_tag2.addItem(tg.capitalize(), tg)
        pform.addWidget(self.pack_tag2, 2, 2)

        pc_lay.addLayout(pform)
        pc_lay.addStretch(1)

        self.pack_progress = QProgressBar()
        self.pack_progress.setProperty("barStyle", "amber")
        self.pack_progress.setRange(0, 100)
        self.pack_progress.setVisible(False)
        pc_lay.addWidget(self.pack_progress)

        pk_footer = QHBoxLayout()
        pk_footer.addStretch(1)
        self.pack_now_btn = QPushButton("Save as .gma...")
        self.pack_now_btn.setProperty("btnRole", "amber")
        self.pack_now_btn.setMinimumHeight(36)
        self.pack_now_btn.setMinimumWidth(170)
        self.pack_now_btn.setIcon(make_svg_icon("crate", color="#121417", size=15))
        self.pack_now_btn.setEnabled(False)
        self.pack_now_btn.clicked.connect(self._execute_offline_pack)
        pk_footer.addWidget(self.pack_now_btn)
        pc_lay.addLayout(pk_footer)

        pk_lay.addWidget(pk_card, 1)
        self.mode_stack.addWidget(pk_page)

        root.addWidget(self.mode_stack, 1)

    # ================= Extract .gma Methods =================
    def _browse_gma_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Open .gma Archive",
            self.config.last_directory,
            "Garry's Mod Addon (*.gma *.bin);;All Files (*)",
        )
        if chosen:
            p = Path(chosen)
            self.config.last_directory = str(p.parent)
            self.config.save_safe()
            self.load_gma_archive(p)

    def load_gma_archive(self, gma_path: Path) -> None:
        self.btn_extract_mode.setChecked(True)
        self.mode_stack.setCurrentIndex(0)
        try:
            info = inspect_gma(gma_path)
        except GMAError as exc:
            self.log_message.emit("ERROR", f"Failed to read '{gma_path.name}': {exc}")
            QMessageBox.critical(self, "Invalid .gma File", str(exc))
            return

        self.loaded_gma_info = info
        self.gma_drop.set_status_text(
            info.title or gma_path.name,
            str(gma_path),
        )
        self.lbl_gma_summary.setText(
            f"{info.title or gma_path.name}  •  {info.file_count} files  •  "
            f"{format_bytes(info.total_unpacked_size)} unpacked"
        )
        self.lbl_gma_summary.setStyleSheet("color: #E5E9F0; font-weight: 600;")
        self.extract_all_btn.setEnabled(info.file_count > 0)
        self.extract_sel_btn.setEnabled(False)
        self._rebuild_file_tree()

    def _on_tree_selection_changed(self) -> None:
        self.extract_sel_btn.setEnabled(len(self.file_tree.selectedItems()) > 0)

    def _rebuild_file_tree(self) -> None:
        self.file_tree.clear()
        if self.loaded_gma_info is None:
            return

        query = self.tree_filter_edit.text().strip().lower()
        dir_nodes: dict[str, QTreeWidgetItem] = {}
        dir_sizes: dict[str, int] = {}

        for entry in self.loaded_gma_info.entries:
            if query and query not in entry.path.lower():
                continue

            parts = [p for p in entry.path.split("/") if p]
            parent_item: QTreeWidgetItem | None = None
            accum = ""
            for folder_seg in parts[:-1]:
                accum = f"{accum}/{folder_seg}" if accum else folder_seg
                dir_sizes[accum] = dir_sizes.get(accum, 0) + entry.size
                if accum not in dir_nodes:
                    node = QTreeWidgetItem([folder_seg, ""])
                    node.setForeground(0, QColor("#93C5FD"))
                    node.setData(0, Qt.ItemDataRole.UserRole, None)
                    if parent_item is None:
                        self.file_tree.addTopLevelItem(node)
                    else:
                        parent_item.addChild(node)
                    dir_nodes[accum] = node
                parent_item = dir_nodes[accum]

            leaf_name = parts[-1] if parts else entry.path
            leaf = QTreeWidgetItem([leaf_name, format_bytes(entry.size)])
            leaf.setData(0, Qt.ItemDataRole.UserRole, entry.path)
            leaf.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if parent_item is None:
                self.file_tree.addTopLevelItem(leaf)
            else:
                parent_item.addChild(leaf)

        for dkey, dnode in dir_nodes.items():
            dnode.setText(1, format_bytes(dir_sizes.get(dkey, 0)))
            dnode.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        if len(self.loaded_gma_info.entries) <= 250 or query:
            self.file_tree.expandAll()
        else:
            self.file_tree.expandToDepth(0)

    def _collect_selected_entry_paths(self) -> set[str]:
        paths: set[str] = set()

        def _walk_item(item: QTreeWidgetItem) -> None:
            rel = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(rel, str) and rel:
                paths.add(rel)
            for i in range(item.childCount()):
                _walk_item(item.child(i))

        for sel in self.file_tree.selectedItems():
            _walk_item(sel)
        return paths

    def _start_extraction(self, selected_only: bool) -> None:
        if self.loaded_gma_info is None:
            return

        selected_paths: set[str] | None = None
        if selected_only:
            selected_paths = self._collect_selected_entry_paths()
            if not selected_paths:
                return

        chosen_dir = QFileDialog.getExistingDirectory(
            self, "Extract To Folder", self.config.last_extract_directory
        )
        if not chosen_dir:
            return

        base_dest = Path(chosen_dir)
        self.config.last_extract_directory = str(base_dest)
        self.config.save_safe()

        target_dir = (
            base_dest / self.loaded_gma_info.source_path.stem
            if not selected_only
            else base_dest
        )

        self.extract_all_btn.setEnabled(False)
        self.extract_sel_btn.setEnabled(False)
        self.extract_progress.setVisible(True)
        self.extract_progress.setValue(0)
        self.status_changed.emit("Extracting", "cobalt")

        self._extract_worker = ExtractWorker(
            backend=self.config.packer_backend,
            gma_path=self.loaded_gma_info.source_path,
            dest_dir=target_dir,
            selected_paths=selected_paths,
            write_addon_json=True,
            gmad_bin=self.detected_env.gmad_linux_bin,
            gmod_root=self.detected_env.gmod_dir,
            steam_root=self.detected_env.steam_root,
        )
        self._extract_worker.progress.connect(
            lambda pct, lbl: (
                self.extract_progress.setValue(pct),
                self.extract_progress.setFormat(f"{pct}% — {lbl}"),
            )
        )
        self._extract_worker.finished_ok.connect(self._on_extract_finished)
        self._extract_worker.failed.connect(self._on_extract_failed)
        self._extract_worker.start()

    def _preview_tree_item(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        """Extract a single file to a temp preview directory and open it in the user's default app."""
        if self.loaded_gma_info is None:
            return
        rel_path = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(rel_path, str) or not rel_path:
            return
        try:
            preview_root = Path(self._preview_tmp_dir.name) / self.loaded_gma_info.source_path.stem
            extracted = extract_gma(
                self.loaded_gma_info.source_path,
                preview_root,
                selected_paths={rel_path},
                write_addon_json=False,
            )
            if extracted:
                open_local_file(extracted[0])
        except Exception as exc:
            self.log_message.emit("ERROR", f"Preview failed: {exc}")

    def _show_tree_context_menu(self, pos) -> None:
        if self.loaded_gma_info is None:
            return
        menu = QMenu(self)
        clicked_item = self.file_tree.itemAt(pos)
        if clicked_item is not None:
            rel_path = clicked_item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(rel_path, str) and rel_path:
                menu.addAction(
                    "Open / Preview File",
                    lambda: self._preview_tree_item(clicked_item),
                )
                menu.addAction(
                    "Copy File Path",
                    lambda: QGuiApplication.clipboard()
                    and QGuiApplication.clipboard().setText(rel_path),
                )
        if self.file_tree.selectedItems():
            menu.addAction("Extract Selected...", lambda: self._start_extraction(selected_only=True))
        menu.addSeparator()
        menu.addAction("Verify Archive Integrity (CRC32)", self._verify_archive_integrity)
        menu.addAction(
            "Show .gma in File Manager",
            lambda: open_in_file_manager(self.loaded_gma_info.source_path)
            if self.loaded_gma_info
            else None,
        )
        menu.exec(self.file_tree.viewport().mapToGlobal(pos))

    def _verify_archive_integrity(self) -> None:
        if self.loaded_gma_info is None:
            return
        try:
            ok, errs = verify_gma_crc(self.loaded_gma_info.source_path)
            if ok:
                QMessageBox.information(
                    self,
                    "CRC32 Verified",
                    f"All {self.loaded_gma_info.file_count} file checksums and archive CRC32 passed verification.",
                )
            else:
                QMessageBox.warning(self, "CRC32 Mismatch", "\n".join(errs[:15]))
        except Exception as exc:
            QMessageBox.critical(self, "Verification Error", str(exc))

    def _on_extract_finished(self, dest_str: str, count: int) -> None:
        self.extract_all_btn.setEnabled(True)
        self.extract_progress.setVisible(False)
        self.status_changed.emit("Ready", "ok")
        self.log_message.emit("OK", f"Extracted {count} files to {dest_str}")

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Extraction Complete")
        box.setText(f"Extracted {count} file(s) to:\n{dest_str}")
        open_btn = box.addButton("Open Folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() == open_btn:
            open_in_file_manager(Path(dest_str))

    def _on_extract_failed(self, err: str) -> None:
        self.extract_all_btn.setEnabled(True)
        self.extract_progress.setVisible(False)
        self.status_changed.emit("Error", "amber")
        self.log_message.emit("ERROR", err)
        QMessageBox.critical(self, "Extraction Failed", err)

    # ================= Pack Folder Methods =================
    def _browse_pack_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Addon Folder to Pack", self.config.last_directory
        )
        if chosen:
            p = Path(chosen)
            self.config.last_directory = str(p.parent)
            self.config.save_safe()
            self.load_folder_for_packing(p)

    def load_folder_for_packing(self, folder: Path) -> None:
        if not folder.is_dir():
            return
        self.btn_pack_mode.setChecked(True)
        self.mode_stack.setCurrentIndex(1)

        self.pack_source_dir = folder.resolve()
        scan = scan_addon_directory(self.pack_source_dir, auto_filter_defaults=True)

        self.pack_drop.set_status_text(
            self.pack_source_dir.name,
            str(self.pack_source_dir),
        )
        if scan.invalid_files:
            self.pack_scan_summary.setText(
                f"⚠ {len(scan.invalid_files)} unsupported file(s) blocked by Garry's Mod  •  "
                f"{len(scan.valid_files)} valid files ({format_bytes(scan.total_valid_bytes)})"
            )
            self.pack_scan_summary.setStyleSheet(f"color: {ACCENT_AMBER}; font-weight: 600;")
        else:
            self.pack_scan_summary.setText(
                f"✓ {len(scan.valid_files)} files ready to pack ({format_bytes(scan.total_valid_bytes)})"
            )
            self.pack_scan_summary.setStyleSheet("color: #34D399; font-weight: 600;")

        if scan.addon_json_data:
            aj = scan.addon_json_data
            self.pack_title_edit.setText(str(aj.get("title", self.pack_source_dir.name)))
            t_idx = self.pack_type_combo.findData(str(aj.get("type", "servercontent")).lower())
            if t_idx >= 0:
                self.pack_type_combo.setCurrentIndex(t_idx)
            tags = aj.get("tags", [])
            if isinstance(tags, list):
                self.pack_tag1.setCurrentIndex(
                    max(0, self.pack_tag1.findData(str(tags[0]).lower())) if len(tags) >= 1 else 0
                )
                self.pack_tag2.setCurrentIndex(
                    max(0, self.pack_tag2.findData(str(tags[1]).lower())) if len(tags) >= 2 else 0
                )
        else:
            self.pack_title_edit.setText(self.pack_source_dir.name)

        self.pack_now_btn.setEnabled(len(scan.valid_files) > 0 or self.config.warn_invalid_whitelist)

    def _execute_offline_pack(self) -> None:
        if self.pack_source_dir is None:
            return
        default_gma = self.pack_source_dir.parent / f"{self.pack_source_dir.name}.gma"
        out_str, _ = QFileDialog.getSaveFileName(
            self, "Save .gma File", str(default_gma), "Garry's Mod Addon (*.gma)"
        )
        if not out_str:
            return
        out_gma = Path(out_str)
        if out_gma.suffix.lower() != ".gma":
            out_gma = out_gma.with_suffix(".gma")

        tags: list[str] = []
        for cb in (self.pack_tag1, self.pack_tag2):
            val = str(cb.currentData() or "")
            if val and val not in tags:
                tags.append(val)

        self.pack_now_btn.setEnabled(False)
        self.pack_progress.setVisible(True)
        self.pack_progress.setValue(0)
        self.status_changed.emit("Packing", "amber")

        self._pack_worker = PackWorker(
            backend=self.config.packer_backend,
            addon_dir=self.pack_source_dir,
            output_gma=out_gma,
            title=self.pack_title_edit.text().strip() or self.pack_source_dir.name,
            description="Packed locally via TuxGMA",
            addon_type=str(self.pack_type_combo.currentData() or "servercontent"),
            tags=tags,
            author=self.config.default_author or "Author Name",
            auto_filter_defaults=True,
            warn_invalid=self.config.warn_invalid_whitelist,
            gmad_bin=self.detected_env.gmad_linux_bin,
            gmod_root=self.detected_env.gmod_dir,
            steam_root=self.detected_env.steam_root,
        )
        self._pack_worker.progress.connect(
            lambda p, lbl: (
                self.pack_progress.setValue(p),
                self.pack_progress.setFormat(f"{p}% — {lbl}"),
            )
        )
        self._pack_worker.finished_ok.connect(self._on_offline_pack_done)
        self._pack_worker.failed.connect(self._on_offline_pack_failed)
        self._pack_worker.start()

    def _on_offline_pack_done(self, info: GMAArchiveInfo, summary: str) -> None:
        self.pack_now_btn.setEnabled(True)
        self.pack_progress.setVisible(False)
        self.status_changed.emit("Ready", "ok")
        self.log_message.emit("OK", summary)
        self.load_gma_archive(info.source_path)

    def _on_offline_pack_failed(self, err: str) -> None:
        self.pack_now_btn.setEnabled(True)
        self.pack_progress.setVisible(False)
        self.status_changed.emit("Error", "amber")
        self.log_message.emit("ERROR", err)
        QMessageBox.critical(self, "Pack Failed", err)
