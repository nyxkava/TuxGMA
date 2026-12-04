"""Main Window — Clean, Uncluttered Shell with Keyboard Shortcuts & Collapsible Activity Log."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from tuxgma import __app_name__, __version__
from tuxgma.core.config import AppConfig
from tuxgma.core.steam_paths import DetectedEnvironment, SubscribedAddonItem, detect_linux_environment
from tuxgma.ui.packer_tab import PackerExtractorTab
from tuxgma.ui.publish_tab import PublishTab
from tuxgma.ui.settings_tab import SettingsTab
from tuxgma.ui.svg_icons import make_svg_icon
from tuxgma.ui.widgets import LogConsoleWidget, SidebarNavButton
from tuxgma.ui.workshop_tab import WorkshopTab


class MainWindow(QMainWindow):
    """Primary desktop window for TuxGMA."""

    def __init__(
        self,
        *,
        project_root: Path,
        mono_family: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.project_root = project_root
        self.mono_family = mono_family

        self.config = AppConfig.load()
        self.config.save_safe()

        self.detected_env: DetectedEnvironment = detect_linux_environment(
            configured_steam_root=self.config.steam_root,
            extra_libraries=self.config.extra_library_paths,
            configured_gmod_path=self.config.gmod_path,
        )

        self.setWindowTitle(f"{__app_name__}")
        self.resize(self.config.window_width, self.config.window_height)
        self.setMinimumSize(880, 600)
        self.setAcceptDrops(True)

        icon_png = self.project_root / "assets" / "icon_512.png"
        if not icon_png.is_file():
            icon_png = self.project_root / "icon_512.png"
        if icon_png.is_file():
            self.setWindowIcon(QIcon(str(icon_png)))

        self._build_shell(icon_png)
        self._register_shortcuts()
        self.log_console.append_log("INFO", f"{__app_name__} v{__version__} ready.")

        QTimer.singleShot(180, self.workshop_tab.refresh_workshop_addons)

    def _build_shell(self, icon_png: Path) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 1. Minimal Top Bar
        header_bar = QFrame()
        header_bar.setObjectName("TopHeaderBar")
        header_bar.setFixedHeight(44)
        h_lay = QHBoxLayout(header_bar)
        h_lay.setContentsMargins(16, 6, 16, 6)
        h_lay.setSpacing(10)

        logo_lbl = QLabel()
        if icon_png.is_file():
            pix = QPixmap(str(icon_png)).scaled(
                26,
                26,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_lbl.setPixmap(pix)
        h_lay.addWidget(logo_lbl)

        brand_title = QLabel("TuxGMA")
        brand_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #E5E9F0;")
        h_lay.addWidget(brand_title)

        h_lay.addStretch(1)

        self.toggle_log_btn = QPushButton("Logs")
        self.toggle_log_btn.setProperty("btnRole", "tagPill")
        self.toggle_log_btn.setCheckable(True)
        self.toggle_log_btn.setChecked(False)
        self.toggle_log_btn.setToolTip("Toggle Activity Log (Ctrl+L)")
        self.toggle_log_btn.setIcon(make_svg_icon("terminal", color="#94A3B8", size=14))
        self.toggle_log_btn.toggled.connect(self._set_log_visible)
        h_lay.addWidget(self.toggle_log_btn)

        outer.addWidget(header_bar)

        # 2. Clean Sidebar + Workspace
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("SidebarRail")
        sidebar.setFixedWidth(182)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(0, 12, 0, 12)
        sb_lay.setSpacing(4)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        nav_specs = [
            ("publish", "Publish", "Publish or update Workshop addon (Ctrl+1)"),
            ("crate", "Extract & Pack", "Extract .gma or pack folder locally (Ctrl+2)"),
            ("workshop", "Workshop", "Browse subscribed Steam Workshop addons (Ctrl+3)"),
            ("settings", "Settings", "Configure Steam & Garry's Mod paths (Ctrl+4)"),
        ]
        self.nav_buttons: list[SidebarNavButton] = []
        for idx, (ic_name, n_title, tip) in enumerate(nav_specs):
            btn = SidebarNavButton(ic_name, n_title)
            btn.setToolTip(tip)
            if idx == 0:
                btn.setChecked(True)
            self.nav_group.addButton(btn, idx)
            self.nav_buttons.append(btn)
            sb_lay.addWidget(btn)

        sb_lay.addStretch(1)
        body_row.addWidget(sidebar)

        # Resizable Vertical Splitter (Log Console collapsed by default)
        self.v_splitter = QSplitter(Qt.Orientation.Vertical)
        self.v_splitter.setChildrenCollapsible(False)

        self.stack = QStackedWidget()
        self.publish_tab = PublishTab(self.config, self.detected_env)
        self.packer_tab = PackerExtractorTab(self.config, self.detected_env)
        self.workshop_tab = WorkshopTab(self.config, self.detected_env)
        self.settings_tab = SettingsTab(self.config, self.detected_env)

        self.stack.addWidget(self.publish_tab)
        self.stack.addWidget(self.packer_tab)
        self.stack.addWidget(self.workshop_tab)
        self.stack.addWidget(self.settings_tab)

        self.log_console = LogConsoleWidget(self.mono_family)
        self.log_console.setMinimumHeight(130)
        self.log_console.setVisible(False)
        self.log_console.close_requested.connect(lambda: self.toggle_log_btn.setChecked(False))

        self.v_splitter.addWidget(self.stack)
        self.v_splitter.addWidget(self.log_console)
        self.v_splitter.setStretchFactor(0, 4)
        self.v_splitter.setStretchFactor(1, 1)

        body_row.addWidget(self.v_splitter, 1)
        outer.addLayout(body_row, 1)

        # Signals
        self.nav_group.idClicked.connect(self.switch_tab)

        for tab in (self.publish_tab, self.packer_tab, self.workshop_tab, self.settings_tab):
            tab.log_message.connect(self._on_log_message)

        for tab in (self.publish_tab, self.packer_tab, self.workshop_tab):
            tab.status_changed.connect(self.log_console.set_status)

        self.workshop_tab.inspect_gma_requested.connect(self._open_gma_in_inspector)
        self.workshop_tab.update_addon_requested.connect(self._load_addon_into_publish_update)
        self.settings_tab.config_updated.connect(self._on_environment_updated)
        self.publish_tab.environment_updated.connect(self._on_environment_updated)

    def _register_shortcuts(self) -> None:
        for i in range(4):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda idx=i: self.switch_tab(idx))

        sc_logs = QShortcut(QKeySequence("Ctrl+L"), self)
        sc_logs.activated.connect(lambda: self.toggle_log_btn.setChecked(not self.toggle_log_btn.isChecked()))

        sc_open = QShortcut(QKeySequence("Ctrl+O"), self)
        sc_open.activated.connect(self._shortcut_open)

        sc_find = QShortcut(QKeySequence("Ctrl+F"), self)
        sc_find.activated.connect(self._shortcut_focus_search)

        sc_refresh = QShortcut(QKeySequence("F5"), self)
        sc_refresh.activated.connect(self._shortcut_refresh)

    def _shortcut_open(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 1:
            if self.packer_tab.mode_stack.currentIndex() == 1:
                self.packer_tab._browse_pack_folder()
            else:
                self.packer_tab._browse_gma_file()
        else:
            self.switch_tab(0)
            self.publish_tab._browse_addon_folder()

    def _shortcut_focus_search(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 2:
            self.workshop_tab.search_edit.setFocus()
            self.workshop_tab.search_edit.selectAll()
        elif idx == 1 and self.packer_tab.mode_stack.currentIndex() == 0:
            self.packer_tab.tree_filter_edit.setFocus()
            self.packer_tab.tree_filter_edit.selectAll()

    def _shortcut_refresh(self) -> None:
        idx = self.stack.currentIndex()
        if idx == 0:
            self.publish_tab._rescan_current_folder(populate_metadata=False)
        elif idx == 2:
            self.workshop_tab.refresh_workshop_addons()

    def _set_log_visible(self, visible: bool) -> None:
        self.log_console.setVisible(visible)
        if visible:
            self.v_splitter.setSizes([520, 165])

    def _on_log_message(self, level: str, message: str) -> None:
        self.log_console.append_log(level, message)
        if level.upper() == "ERROR" and not self.log_console.isVisible():
            self.toggle_log_btn.setChecked(True)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.config.window_width = self.width()
        self.config.window_height = self.height()
        self.config.save_safe()
        self.publish_tab._cleanup_temp_dir()
        self.packer_tab.cleanup_temp_dir()
        super().closeEvent(event)

    def switch_tab(self, index: int) -> None:
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            self.nav_buttons[index].setChecked(True)

    def _open_gma_in_inspector(self, gma_path: Path) -> None:
        self.switch_tab(1)
        self.packer_tab.load_gma_archive(gma_path)

    def _load_addon_into_publish_update(self, item: SubscribedAddonItem) -> None:
        self.switch_tab(0)
        self.publish_tab.populate_from_workshop_item(item)

    def _on_environment_updated(self, env: DetectedEnvironment) -> None:
        self.detected_env = env
        self.publish_tab.update_environment(env)
        self.packer_tab.update_environment(env)
        self.workshop_tab.update_environment(env)
        self.settings_tab.update_environment(env)

    # Global Window Drag-and-Drop Routing
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.is_dir() or p.suffix.lower() in (".gma", ".bin"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            p = Path(url.toLocalFile()).resolve()
            if p.is_file() and p.suffix.lower() in (".gma", ".bin"):
                event.acceptProposedAction()
                self._open_gma_in_inspector(p)
                return
            if p.is_dir():
                event.acceptProposedAction()
                if self.stack.currentIndex() == 1:
                    self.packer_tab.load_folder_for_packing(p)
                else:
                    self.switch_tab(0)
                    self.publish_tab.load_addon_folder(p)
                return
