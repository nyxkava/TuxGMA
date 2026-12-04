<div align="center">
  <img src="assets/icon.svg" alt="TuxGMA Logo" width="136" height="136" />

  # TuxGMA

  **Linux-Native Garry's Mod Addon Manager, Pure-Python GMAD v3 Engine & Steam Workshop Publisher**

  [![Platform: Linux Exclusive](https://img.shields.io/badge/Platform-Linux%20Exclusive-1E88E5?style=flat-square&logo=linux&logoColor=white)](#linux-exclusivity-notice)
  [![Download: AppImage x86_64](https://img.shields.io/badge/Package-AppImage%20x86__64-10B981?style=flat-square&logo=linux&logoColor=white)](#quick-start-appimage)
  [![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-42A5F5?style=flat-square&logo=python&logoColor=white)](#running-from-source)
  [![GUI: PySide6 / Qt6](https://img.shields.io/badge/GUI-PySide6%20%2F%20Qt6-1A1D23?style=flat-square&logo=qt&logoColor=white)](#features)
  [![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B?style=flat-square)](LICENSE)
</div>

---

> [!IMPORTANT]
> ### Linux-Exclusivity Notice
> **TuxGMA is developed exclusively with a focus on Linux** to solve the longstanding dynamic-linking, `LD_LIBRARY_PATH`, and Steam Runtime compatibility issues that affect Garry's Mod's native tools on Linux distributions.
>
> **There are no plans or support to port TuxGMA to Windows.**

---

## Overview

Publishing, inspecting, and extracting Garry's Mod (`AppID 4000`) addons on Linux frequently breaks because `gmpublish` and `gmad` fail to locate `libsteam_api.so`, 32-bit/64-bit Steam Runtime libraries, or `steam_appid.txt` outside Steam's launch environment—while WebView-based tools often break across rolling-release WebKitGTK updates.

**TuxGMA** solves this cleanly in a streamlined native Qt6 desktop app:
- **Zero-Dependency Pure-Python `GMAD` v3 Engine (Default):** Packs, inspects, verifies (`CRC32`), and extracts `.gma` archives (including Valve `LZMA`-compressed Workshop `.bin`/`.gma` files) 100% in pure Python (`struct`, `json`, `zlib`, `lzma`).
- **Seamless Workshop Publishing via Running Steam:** Automatically locates Garry's Mod (`bin/linux64/gmpublish`, `gmpublish_linux`, `bin/linux64/gmad`, `gmad_linux`), configures both 64-bit and 32-bit Steam Runtime `LD_LIBRARY_PATH` entries, generates compliant 512×512 `4:2:0` baseline JPEGs, and publishes directly through your already-open desktop Steam client—no `SteamCMD` login required.

---

## Features

- **Clean Publish & Update Workflow (`AppID 4000`):**
  - Switch effortlessly between **New Addon** and **Update Existing** modes.
  - Drag-and-drop addon folders with automatic filtering of dev clutter (`.git`, `.psd`, `.pdn`, `thumbs.db`, `.DS_Store`) and validation against Facepunch's official `AddonWhiteList.h` ruleset.
  - Configure `Title`, `Category`, up to `2 Tags`, `Description`, `Changelog`, and a live **512×512 Icon** preview (`PNG`/`JPG`/`WebP` auto-converted to Steam-compliant baseline JPEG).
  - Save and load reusable `.json` presets (`~/.config/tuxgma/presets/`) or write `addon.json` straight to your addon folder.
- **Local `.gma` Extractor & Offline Packer:**
  - Browse internal `.gma` directory trees and file sizes before extracting, **double-click any file inside a `.gma` to preview it**, verify archive `CRC32` checksums, or pack folders into local `.gma` files offline.
- **Subscribed Steam Workshop Browser:**
  - Automatically reads `~/.local/share/Steam/steamapps/libraryfolders.vdf` (plus Debian `~/.steam/debian-installation`, Flatpak Steam, and external `/mnt` or `/run/media` drives) to list all downloaded Workshop addons.
  - Instant search, sorting by size/name/date, 1-click copyable Workshop IDs, right-click **Load into Publish (Update This Addon)**, and **1-click Extract**.

---

## Quick Start (AppImage)

Download **`TuxGMA-x86_64.AppImage`** from the [Releases](../../releases) page, make it executable, and run it on any modern `x86_64` Linux distribution—no Python or Qt installation required:

```bash
chmod +x TuxGMA-x86_64.AppImage
./TuxGMA-x86_64.AppImage
```

You can also pass a `.gma` archive or addon folder directly, or use headless CLI flags:

```bash
# Open a .gma archive or addon folder directly in the GUI
./TuxGMA-x86_64.AppImage /path/to/addon.gma

# Headless CLI mode (Pure-Python GMAD v3 engine)
./TuxGMA-x86_64.AppImage --pack /path/to/addon_folder /path/to/output.gma
./TuxGMA-x86_64.AppImage --inspect /path/to/output.gma
./TuxGMA-x86_64.AppImage --extract /path/to/output.gma /path/to/extracted_dir
```

---

## Running from Source

### Debian 13+ / Ubuntu 24.04+
```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pyside6.qtwidgets python3-pyside6.qtsvg python3-pil

git clone https://github.com/your-username/tuxgma.git
cd tuxgma
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

### Arch Linux / EndeavourOS / Manjaro
```bash
sudo pacman -S --needed python pyside6 python-pillow

git clone https://github.com/your-username/tuxgma.git
cd tuxgma
python main.py
```

### Building the AppImage Locally
```bash
chmod +x packaging/build_appimage.sh packaging/AppRun
./packaging/build_appimage.sh
```
This produces `TuxGMA-x86_64.AppImage` and `TuxGMA-x86_64.AppImage.sha256` in the project root.

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+1` … `Ctrl+4` | Switch between **Publish**, **Extract & Pack**, **Workshop**, and **Settings** |
| `Ctrl+O` | Open an addon folder or `.gma` archive |
| `Ctrl+F` | Focus the file/Workshop search bar |
| `Ctrl+L` | Show or hide the bottom Activity Log drawer |
| `F5` | Rescan current addon folder or refresh Workshop addons |

---

## Technical Architecture

```text
tuxgma/
├── assets/
│   ├── icon.svg                                  # Programmatically generated vector icon
│   └── icon_512.png                              # 512x512 RGBA window/desktop icon
├── packaging/
│   ├── AppRun                                    # AppImage launcher (preserves host LD_LIBRARY_PATH)
│   ├── build_appimage.sh                         # Reproducible PyInstaller + appimagetool builder
│   └── io.github.tuxgma.TuxGMA.metainfo.xml      # Freedesktop AppStream metadata
├── scripts/
│   └── generate_icons.py                         # Pure XML/SVG + QSvgRenderer icon generator
├── tuxgma/
│   ├── core/
│   │   ├── gma.py                                # Pure-Python GMAD v3 + Valve LZMA parser/packer/extractor
│   │   ├── whitelist.py                          # Official Facepunch AddonWhiteList.h scanner
│   │   ├── vdf.py                                # Pure-Python Valve KeyValues (.vdf / .acf) parser
│   │   ├── steam_paths.py                        # Multi-drive Linux Steam & GMod binary discovery
│   │   ├── icon_utils.py                         # 512x512 4:2:0 baseline JPEG resizer (<= 1 MiB)
│   │   ├── uploader.py                           # Async QProcess gmpublish Workshop uploader
│   │   ├── desktop.py                            # AppImage-safe xdg-open & resource resolution
│   │   ├── workers.py                            # Non-blocking QThread workers
│   │   └── config.py                             # Atomic persistence at ~/.config/tuxgma/config.json
│   └── ui/
│       ├── theme.py                              # Custom Qt6 dark stylesheet (QSS)
│       ├── svg_icons.py                          # Code-drawn crisp inline SVG UI icons
│       ├── widgets.py                            # Sidebar rail, DropZone, Workshop cards & Log drawer
│       ├── publish_tab.py                        # Workshop Publish / Update tab & preset manager
│       ├── packer_tab.py                         # .gma Tree Inspector, Extractor & Offline Packer
│       ├── workshop_tab.py                       # Subscribed Workshop Browser & 1-Click Extractor
│       ├── settings_tab.py                       # Steam/GMod path & engine configuration
│       └── main_window.py                        # Main window shell, shortcuts & Drag-and-Drop router
├── tests/
│   └── test_tuxgma.py                            # Automated GMAD v3, LZMA, VDF, Whitelist & Qt6 test suite
├── main.py                                       # GUI & CLI entry point
├── pyproject.toml                                # PEP 621 project metadata
├── requirements.txt                              # Runtime Python dependencies
└── tuxgma.desktop                                # Freedesktop launcher entry
```

---

## License

Released under the [MIT License](LICENSE).
