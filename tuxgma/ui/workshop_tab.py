"""Tab 3: Clean Subscribed Workshop Addons Browser & 1-Click Extractor."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from tuxgma.core.config import AppConfig
from tuxgma.core.desktop import open_in_file_manager
from tuxgma.core.steam_paths import DetectedEnvironment, SubscribedAddonItem
from tuxgma.core.workers import ExtractWorker, WorkshopScanWorker
from tuxgma.ui.svg_icons import make_svg_icon
from tuxgma.ui.theme import ACCENT_COBALT_HOVER, format_bytes
from tuxgma.ui.widgets import WorkshopAddonCard


class WorkshopTab(QWidget):
    """Browse, search, sort, and 1-click extract locally downloaded Workshop addons."""

    log_message = Signal(str, str)
    status_changed = Signal(str, str)
    inspect_gma_requested = Signal(Path)
    update_addon_requested = Signal(object)  # SubscribedAddonItem

    def __init__(
        self,
        config: AppConfig,
        detected_env: DetectedEnvironment,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.detected_env = detected_env

        self._all_items: list[SubscribedAddonItem] = []
        self._custom_scan_dirs: list[Path] = []
        self._card_map: dict[str, WorkshopAddonCard] = {}
        self._scan_worker: WorkshopScanWorker | None = None
        self._extract_worker: ExtractWorker | None = None
        self._active_extract_key: str = ""

        self._build_ui()

    def update_environment(self, env: DetectedEnvironment) -> None:
        self.detected_env = env

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        # Clean single-row toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search subscribed addons by name or ID...")
        self.search_edit.textChanged.connect(self._rebuild_cards)
        toolbar.addWidget(self.search_edit, 1)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Largest First", "size_desc")
        self.sort_combo.addItem("Smallest First", "size_asc")
        self.sort_combo.addItem("Name (A–Z)", "name_asc")
        self.sort_combo.addItem("Newest", "time_desc")
        self.sort_combo.currentIndexChanged.connect(self._rebuild_cards)
        toolbar.addWidget(self.sort_combo)

        add_dir_btn = QPushButton("Add Folder...")
        add_dir_btn.setToolTip("Scan an external Steam library or custom folder")
        add_dir_btn.clicked.connect(self._add_manual_library_or_folder)
        toolbar.addWidget(add_dir_btn)

        self.scan_btn = QPushButton("Refresh")
        self.scan_btn.setIcon(make_svg_icon("refresh", color=ACCENT_COBALT_HOVER, size=14))
        self.scan_btn.clicked.connect(self.refresh_workshop_addons)
        toolbar.addWidget(self.scan_btn)

        root.addLayout(toolbar)

        self.summary_lbl = QLabel("0 addons")
        self.summary_lbl.setProperty("labelRole", "muted")
        root.addWidget(self.summary_lbl)

        self.scan_progress = QProgressBar()
        self.scan_progress.setRange(0, 100)
        self.scan_progress.setVisible(False)
        root.addWidget(self.scan_progress)

        # Scrollable Addon Cards
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.cards_host = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 2, 4, 8)
        self.cards_layout.setSpacing(8)

        self.empty_state = QFrame()
        self.empty_state.setProperty("panelRole", "card")
        es_lay = QVBoxLayout(self.empty_state)
        es_lay.setContentsMargins(24, 42, 24, 42)
        es_lay.setSpacing(6)
        es_title = QLabel("No Subscribed Addons Found")
        es_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es_title.setStyleSheet("font-size: 15px; font-weight: 600; color: #E5E9F0;")
        es_sub = QLabel(
            "Subscribed Garry's Mod Workshop addons downloaded by Steam appear here automatically.\n"
            "If your Steam library is on another drive, click 'Add Folder...'."
        )
        es_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        es_sub.setProperty("labelRole", "muted")
        es_lay.addWidget(es_title)
        es_lay.addWidget(es_sub)
        self.cards_layout.addWidget(self.empty_state)
        self.cards_layout.addStretch(1)

        self.scroll_area.setWidget(self.cards_host)
        root.addWidget(self.scroll_area, 1)

    def _add_manual_library_or_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Steam Library or Addon Folder", self.config.last_directory
        )
        if not chosen:
            return
        p = Path(chosen).resolve()
        self.config.last_directory = str(p)

        if (p / "steamapps").is_dir():
            if str(p) not in self.config.extra_library_paths:
                self.config.extra_library_paths.append(str(p))
            if p not in self.detected_env.library_folders:
                self.detected_env.library_folders.append(p)
        else:
            if p not in self._custom_scan_dirs:
                self._custom_scan_dirs.append(p)
            if str(p) not in self.config.extra_library_paths:
                self.config.extra_library_paths.append(str(p))

        self.config.save_safe()
        self.refresh_workshop_addons()

    def refresh_workshop_addons(self) -> None:
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return

        direct_dirs = list(self._custom_scan_dirs)
        for raw_p in self.config.extra_library_paths:
            cand = Path(raw_p)
            if cand.is_dir() and not (cand / "steamapps").is_dir() and cand not in direct_dirs:
                direct_dirs.append(cand)

        self.scan_btn.setEnabled(False)
        self.scan_progress.setVisible(True)
        self.scan_progress.setValue(0)
        self.scan_progress.setFormat("Scanning Workshop addons...")

        self._scan_worker = WorkshopScanWorker(
            libraries=list(self.detected_env.library_folders),
            gmod_dir=self.detected_env.gmod_dir,
            direct_folders=direct_dirs,
        )
        self._scan_worker.progress.connect(
            lambda cur, tot, name: (
                self.scan_progress.setValue(int((cur / max(1, tot)) * 100)),
                self.scan_progress.setFormat(f"Scanning ({cur}/{tot}): {name}"),
            )
        )
        self._scan_worker.finished_ok.connect(self._on_scan_done)
        self._scan_worker.failed.connect(self._on_scan_failed)
        self._scan_worker.start()

    def _on_scan_done(self, items: list[SubscribedAddonItem]) -> None:
        self.scan_btn.setEnabled(True)
        self.scan_progress.setVisible(False)
        self.status_changed.emit("Ready", "ok")

        self._all_items = items
        total_bytes = sum(i.file_size for i in items)
        self.summary_lbl.setText(f"{len(items)} subscribed addons  •  {format_bytes(total_bytes)} total")

        self._rebuild_cards()
        self.log_message.emit(
            "INFO", f"Found {len(items)} Workshop addons ({format_bytes(total_bytes)})."
        )

    def _on_scan_failed(self, err: str) -> None:
        self.scan_btn.setEnabled(True)
        self.scan_progress.setVisible(False)
        self.log_message.emit("ERROR", f"Workshop scan failed: {err}")

    def _rebuild_cards(self) -> None:
        self._card_map.clear()
        while self.cards_layout.count() > 0:
            child = self.cards_layout.takeAt(0)
            w = child.widget()
            if w is not None and w is not self.empty_state:
                w.deleteLater()

        query = self.search_edit.text().strip().lower()
        sort_mode = str(self.sort_combo.currentData() or "size_desc")

        filtered: list[SubscribedAddonItem] = []
        for item in self._all_items:
            if query:
                haystack = (
                    f"{item.title} {item.workshop_id} {item.author} "
                    f"{item.addon_type} {' '.join(item.tags)}"
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(item)

        if sort_mode == "size_desc":
            filtered.sort(key=lambda x: x.file_size, reverse=True)
        elif sort_mode == "size_asc":
            filtered.sort(key=lambda x: x.file_size)
        elif sort_mode == "name_asc":
            filtered.sort(key=lambda x: x.title.lower())
        elif sort_mode == "time_desc":
            filtered.sort(key=lambda x: x.timestamp, reverse=True)

        if not filtered:
            self.empty_state.setVisible(True)
            self.cards_layout.addWidget(self.empty_state)
            self.cards_layout.addStretch(1)
            return

        self.empty_state.setVisible(False)
        for item in filtered[:300]:
            card = WorkshopAddonCard(item)
            card.extract_requested.connect(self._quick_extract_item)
            card.inspect_requested.connect(lambda it: self.inspect_gma_requested.emit(it.gma_path))
            card.update_requested.connect(self.update_addon_requested.emit)
            self._card_map[str(item.gma_path)] = card
            self.cards_layout.addWidget(card)

        self.cards_layout.addStretch(1)

    def _quick_extract_item(self, item: SubscribedAddonItem) -> None:
        if self._extract_worker is not None and self._extract_worker.isRunning():
            return

        chosen_dir = QFileDialog.getExistingDirectory(
            self, f"Extract '{item.title}' To", self.config.last_extract_directory
        )
        if not chosen_dir:
            return

        base_dest = Path(chosen_dir)
        self.config.last_extract_directory = str(base_dest)
        self.config.save_safe()

        safe_folder = "".join(
            ch if (ch.isalnum() or ch in "-_ ") else "_" for ch in item.title
        ).strip() or f"workshop_{item.workshop_id}"
        dest_dir = base_dest / f"{safe_folder}_{item.workshop_id}"

        self._active_extract_key = str(item.gma_path)
        card = self._card_map.get(self._active_extract_key)
        if card:
            card.set_extraction_progress(True, 5, "Extracting...")

        self._extract_worker = ExtractWorker(
            backend=self.config.packer_backend,
            gma_path=item.gma_path,
            dest_dir=dest_dir,
            write_addon_json=True,
            gmad_bin=self.detected_env.gmad_linux_bin,
            gmod_root=self.detected_env.gmod_dir,
            steam_root=self.detected_env.steam_root,
        )
        self._extract_worker.progress.connect(self._on_card_extract_progress)
        self._extract_worker.finished_ok.connect(self._on_card_extract_done)
        self._extract_worker.failed.connect(self._on_card_extract_failed)
        self._extract_worker.start()

    def _on_card_extract_progress(self, pct: int, label: str) -> None:
        card = self._card_map.get(self._active_extract_key)
        if card:
            card.set_extraction_progress(True, pct, label[:36])

    def _on_card_extract_done(self, dest_str: str, count: int) -> None:
        card = self._card_map.get(self._active_extract_key)
        if card:
            card.set_extraction_progress(False)
        self._active_extract_key = ""
        self.log_message.emit("OK", f"Extracted {count} files to {dest_str}")

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Extracted")
        box.setText(f"Extracted {count} file(s) to:\n{dest_str}")
        open_btn = box.addButton("Open Folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() == open_btn:
            open_in_file_manager(Path(dest_str))

    def _on_card_extract_failed(self, err: str) -> None:
        card = self._card_map.get(self._active_extract_key)
        if card:
            card.set_extraction_progress(False)
        self._active_extract_key = ""
        self.log_message.emit("ERROR", err)
        QMessageBox.critical(self, "Extraction Failed", err)
