"""Tab 4: Clean, Plain-English Settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from tuxgma.core.config import AppConfig
from tuxgma.core.steam_paths import DetectedEnvironment, detect_linux_environment
from tuxgma.ui.svg_icons import make_svg_icon
from tuxgma.ui.theme import ACCENT_AMBER, ACCENT_COBALT_HOVER


class SettingsTab(QWidget):
    """Calm, plain-English settings page."""

    config_updated = Signal(object)  # DetectedEnvironment
    log_message = Signal(str, str)

    def __init__(
        self,
        config: AppConfig,
        detected_env: DetectedEnvironment,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.detected_env = detected_env
        self._build_ui()
        self._refresh_binary_status()

    def update_environment(self, env: DetectedEnvironment) -> None:
        self.detected_env = env
        if env.steam_root and not self.steam_root_edit.text().strip():
            self.steam_root_edit.setText(str(env.steam_root))
        if env.gmod_dir and not self.gmod_path_edit.text().strip():
            self.gmod_path_edit.setText(str(env.gmod_dir))
        self._refresh_binary_status()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        host = QWidget()
        root = QVBoxLayout(host)
        root.setContentsMargins(0, 0, 6, 8)
        root.setSpacing(14)

        # 1. Steam & Garry's Mod Folders
        paths_card = QFrame()
        paths_card.setProperty("panelRole", "card")
        p_lay = QVBoxLayout(paths_card)
        p_lay.setContentsMargins(18, 16, 18, 16)
        p_lay.setSpacing(12)

        hdr = QHBoxLayout()
        t1 = QLabel("Steam & Garry's Mod Folders")
        t1.setStyleSheet("font-size: 14px; font-weight: 700; color: #E5E9F0;")
        hdr.addWidget(t1)
        hdr.addStretch(1)

        autodetect_btn = QPushButton("Auto-Detect")
        autodetect_btn.setIcon(make_svg_icon("refresh", color=ACCENT_COBALT_HOVER, size=14))
        autodetect_btn.clicked.connect(self._auto_detect_paths)
        hdr.addWidget(autodetect_btn)
        p_lay.addLayout(hdr)

        pgrid = QGridLayout()
        pgrid.setHorizontalSpacing(10)
        pgrid.setVerticalSpacing(10)

        pgrid.addWidget(QLabel("Steam Folder"), 0, 0)
        self.steam_root_edit = QLineEdit(
            self.config.steam_root
            or (str(self.detected_env.steam_root) if self.detected_env.steam_root else "")
        )
        self.steam_root_edit.setPlaceholderText("~/.local/share/Steam or ~/.steam/debian-installation")
        pgrid.addWidget(self.steam_root_edit, 0, 1)
        s_btn = QPushButton("Browse...")
        s_btn.clicked.connect(lambda: self._pick_dir_into(self.steam_root_edit, "Select Steam Folder"))
        pgrid.addWidget(s_btn, 0, 2)

        pgrid.addWidget(QLabel("Garry's Mod Folder"), 1, 0)
        self.gmod_path_edit = QLineEdit(
            self.config.gmod_path
            or (str(self.detected_env.gmod_dir) if self.detected_env.gmod_dir else "")
        )
        self.gmod_path_edit.setPlaceholderText(".../steamapps/common/GarrysMod")
        pgrid.addWidget(self.gmod_path_edit, 1, 1)
        g_btn = QPushButton("Browse...")
        g_btn.clicked.connect(lambda: self._pick_dir_into(self.gmod_path_edit, "Select Garry's Mod Folder"))
        pgrid.addWidget(g_btn, 1, 2)

        p_lay.addLayout(pgrid)

        self.gmod_status_lbl = QLabel()
        self.gmod_status_lbl.setWordWrap(True)
        p_lay.addWidget(self.gmod_status_lbl)

        root.addWidget(paths_card)

        # 2. Packing Preferences
        eng_card = QFrame()
        eng_card.setProperty("panelRole", "card")
        e_lay = QVBoxLayout(eng_card)
        e_lay.setContentsMargins(18, 16, 18, 16)
        e_lay.setSpacing(12)

        t2 = QLabel("Packing Preferences")
        t2.setStyleSheet("font-size: 14px; font-weight: 700; color: #E5E9F0;")
        e_lay.addWidget(t2)

        egrid = QGridLayout()
        egrid.setHorizontalSpacing(12)
        egrid.setVerticalSpacing(10)

        egrid.addWidget(QLabel(".gma Packer"), 0, 0)
        self.packer_combo = QComboBox()
        self.packer_combo.addItem("Built-in Python GMAD v3 (Recommended)", "python")
        self.packer_combo.addItem("Garry's Mod gmad Binary", "gmad_linux")
        p_idx = self.packer_combo.findData(self.config.packer_backend)
        if p_idx >= 0:
            self.packer_combo.setCurrentIndex(p_idx)
        egrid.addWidget(self.packer_combo, 0, 1)

        egrid.addWidget(QLabel("Icon Resize"), 1, 0)
        self.resize_combo = QComboBox()
        self.resize_combo.addItem("Center Crop to 512×512", "crop")
        self.resize_combo.addItem("Fit with Padding (512×512)", "pad")
        self.resize_combo.addItem("Stretch to 512×512", "stretch")
        r_idx = self.resize_combo.findData(self.config.icon_resize_mode)
        if r_idx >= 0:
            self.resize_combo.setCurrentIndex(r_idx)
        egrid.addWidget(self.resize_combo, 1, 1)

        e_lay.addLayout(egrid)

        self.warn_invalid_cb = QCheckBox(
            "Allow packing files outside Garry's Mod's strict file whitelist (-warninvalid)"
        )
        self.warn_invalid_cb.setChecked(self.config.warn_invalid_whitelist)
        e_lay.addWidget(self.warn_invalid_cb)

        root.addWidget(eng_card)

        save_row = QHBoxLayout()
        self.saved_status_lbl = QLabel("")
        self.saved_status_lbl.setStyleSheet("color: #34D399; font-weight: 600;")
        save_row.addWidget(self.saved_status_lbl)
        save_row.addStretch(1)

        save_btn = QPushButton("Save Settings")
        save_btn.setProperty("btnRole", "primary")
        save_btn.setMinimumHeight(34)
        save_btn.setMinimumWidth(140)
        save_btn.setIcon(make_svg_icon("check", color="#FFFFFF", size=14))
        save_btn.clicked.connect(self.apply_and_save)
        save_row.addWidget(save_btn)
        root.addLayout(save_row)

        root.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll)

    def _refresh_binary_status(self) -> None:
        env = self.detected_env
        if env.gmpublish_linux_bin is not None:
            gmad_note = f"  •  gmad: {env.gmad_linux_bin.name}" if env.gmad_linux_bin else ""
            self.gmod_status_lbl.setText(
                f"✓ Detected {env.gmpublish_linux_bin}{gmad_note} (LD_LIBRARY_PATH configured automatically)"
            )
            self.gmod_status_lbl.setStyleSheet("color: #34D399; font-size: 12px;")
        elif env.gmod_dir is not None:
            self.gmod_status_lbl.setText(
                f"⚠ Found {env.gmod_dir}, but Linux `gmpublish` was not inside `bin/` (check if Proton is forced for Garry's Mod)."
            )
            self.gmod_status_lbl.setStyleSheet(f"color: {ACCENT_AMBER}; font-size: 12px;")
        else:
            self.gmod_status_lbl.setText(
                "Garry's Mod folder not detected yet — click Auto-Detect or Browse to locate it."
            )
            self.gmod_status_lbl.setStyleSheet("color: #64748B; font-size: 12px;")

    def _pick_dir_into(self, line_edit: QLineEdit, caption: str) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, caption, line_edit.text().strip() or str(Path.home())
        )
        if chosen:
            line_edit.setText(chosen)

    def _auto_detect_paths(self) -> None:
        env = detect_linux_environment(extra_libraries=self.config.extra_library_paths)
        if env.steam_root:
            self.steam_root_edit.setText(str(env.steam_root))
        if env.gmod_dir:
            self.gmod_path_edit.setText(str(env.gmod_dir))
        self.detected_env = env
        self._refresh_binary_status()
        self.saved_status_lbl.setText("Paths detected")

    def apply_and_save(self) -> None:
        self.config.packer_backend = str(self.packer_combo.currentData() or "python")
        self.config.icon_resize_mode = str(self.resize_combo.currentData() or "crop")
        self.config.warn_invalid_whitelist = self.warn_invalid_cb.isChecked()
        self.config.steam_root = self.steam_root_edit.text().strip()
        self.config.gmod_path = self.gmod_path_edit.text().strip()

        try:
            saved_file = self.config.save()
            self.saved_status_lbl.setText("Settings saved ✓")
            self.log_message.emit("OK", f"Saved settings to {saved_file}")
        except OSError as exc:
            self.saved_status_lbl.setText("Applied for this session")
            self.log_message.emit("WARN", f"Could not write config file: {exc}")

        self.detected_env = detect_linux_environment(
            configured_steam_root=self.config.steam_root,
            extra_libraries=self.config.extra_library_paths,
            configured_gmod_path=self.config.gmod_path,
        )
        self._refresh_binary_status()
        self.config_updated.emit(self.detected_env)
