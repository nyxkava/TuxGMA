#!/usr/bin/env python3
"""TuxGMA Entry Point — Linux Garry's Mod Addon Manager & Workshop Publisher."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tuxgma import __app_name__, __version__
from tuxgma.core.desktop import resolve_app_root


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tuxgma",
        description="TuxGMA — Linux-native Garry's Mod Addon Manager, GMAD v3 Engine & Steam Workshop Publisher.",
    )
    parser.add_argument(
        "target_path",
        nargs="?",
        help="Optional .gma file or addon directory to open immediately in the GUI.",
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"{__app_name__} {__version__}",
    )
    parser.add_argument(
        "--inspect",
        metavar="GMA_FILE",
        help="Inspect a .gma archive header and file table in the terminal and exit.",
    )
    parser.add_argument(
        "--extract",
        nargs=2,
        metavar=("GMA_FILE", "DEST_DIR"),
        help="Extract a .gma archive to DEST_DIR using Pure Python GMAD v3 and exit.",
    )
    parser.add_argument(
        "--pack",
        nargs=2,
        metavar=("ADDON_FOLDER", "OUTPUT_GMA"),
        help="Pack an addon folder into OUTPUT_GMA using Pure Python GMAD v3 and exit.",
    )
    parser.add_argument(
        "--open",
        metavar="PATH",
        help="Launch GUI and immediately open the specified .gma file or addon directory.",
    )
    return parser.parse_args(argv)


def _run_cli_mode(args: argparse.Namespace) -> int:
    from tuxgma.core.gma import GMAError, extract_gma, inspect_gma, pack_gma

    try:
        if args.inspect:
            info = inspect_gma(Path(args.inspect))
            print(f"Title       : {info.title}")
            print(f"Format      : GMAD v{info.format_version} ({'Valve LZMA' if info.is_valve_lzma else 'Raw'})")
            print(f"Author      : {info.author}")
            print(f"Type / Tags : {info.addon_type} / {', '.join(info.tags) or 'none'}")
            print(f"Files       : {info.file_count} ({info.total_unpacked_size:,} bytes unpacked)")
            if info.stored_archive_crc32 is not None:
                print(f"Archive CRC : 0x{info.stored_archive_crc32:08X}")
            for entry in info.entries:
                print(f"  [{entry.index:04d}] {entry.crc_hex}  {entry.size:>10,} B  {entry.path}")
            return 0

        if args.extract:
            src, dst = Path(args.extract[0]), Path(args.extract[1])
            files = extract_gma(src, dst)
            print(f"Extracted {len(files)} files from '{src.name}' -> '{dst}'")
            return 0

        if args.pack:
            folder, out = Path(args.pack[0]), Path(args.pack[1])
            info = pack_gma(folder, out)
            print(
                f"Packed '{folder}' -> '{out}' ({info.file_count} files, {info.archive_size:,} bytes, CRC 0x{(info.stored_archive_crc32 or 0):08X})"
            )
            return 0
    except GMAError as exc:
        print(f"TuxGMA Error: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.inspect or args.extract or args.pack:
        return _run_cli_mode(args)

    project_root = resolve_app_root()
    icon_svg = project_root / "assets" / "icon.svg"
    icon_png = project_root / "assets" / "icon_512.png"
    if (not icon_svg.is_file() or not icon_png.is_file()) and not getattr(sys, "frozen", False):
        from scripts.generate_icons import ensure_project_icons

        ensure_project_icons(project_root)

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv[:1])
    app.setApplicationName("TuxGMA")
    app.setApplicationDisplayName("TuxGMA")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("tuxgma")

    if icon_png.is_file():
        app.setWindowIcon(QIcon(str(icon_png)))

    from tuxgma.ui.main_window import MainWindow
    from tuxgma.ui.theme import (
        build_stylesheet,
        resolve_mono_font_family,
        resolve_sans_font_family,
    )

    sans_family = resolve_sans_font_family()
    mono_family = resolve_mono_font_family()
    app.setStyleSheet(build_stylesheet(sans_family, mono_family))

    window = MainWindow(project_root=project_root, mono_family=mono_family)
    open_candidate = args.open or args.target_path
    if open_candidate:
        target = Path(open_candidate).expanduser().resolve()
        if target.is_file() and target.suffix.lower() in (".gma", ".bin"):
            window.switch_tab(1)
            window.packer_tab.load_gma_archive(target)
        elif target.is_dir():
            window.switch_tab(0)
            window.publish_tab.load_addon_folder(target)

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
