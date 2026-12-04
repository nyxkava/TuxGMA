"""Qt QThread workers for non-blocking GMA packing, extraction, and Workshop scanning."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal

from tuxgma.core.gma import (
    GMAArchiveInfo,
    extract_gma,
    inspect_gma,
    pack_gma,
    run_native_gmad_linux,
)
from tuxgma.core.steam_paths import SubscribedAddonItem, scan_subscribed_addons


class PackWorker(QThread):
    """Background worker that compiles an addon directory into a `.gma` file."""

    progress = Signal(int, str)
    finished_ok = Signal(object, str)  # (GMAArchiveInfo, backend_summary)
    failed = Signal(str)

    def __init__(
        self,
        *,
        backend: str,
        addon_dir: Path,
        output_gma: Path,
        title: str,
        description: str,
        addon_type: str,
        tags: list[str],
        author: str,
        custom_ignores: list[str] | None = None,
        auto_filter_defaults: bool = True,
        warn_invalid: bool = False,
        gmad_bin: Path | None = None,
        gmod_root: Path | None = None,
        steam_root: Path | None = None,
    ) -> None:
        super().__init__()
        self.backend = backend
        self.addon_dir = addon_dir
        self.output_gma = output_gma
        self.title = title
        self.description = description
        self.addon_type = addon_type
        self.tags = tags
        self.author = author
        self.custom_ignores = custom_ignores
        self.auto_filter_defaults = auto_filter_defaults
        self.warn_invalid = warn_invalid
        self.gmad_bin = gmad_bin
        self.gmod_root = gmod_root
        self.steam_root = steam_root

    def run(self) -> None:
        try:
            if self.backend == "gmad_linux":
                if self.gmad_bin is None or self.gmod_root is None:
                    raise RuntimeError(
                        "Native gmad_linux binary path is not configured. Switch packer to Pure Python GMAD v3."
                    )
                self.progress.emit(25, "Invoking native bin/linux64/gmad_linux...")
                rc, out_log = run_native_gmad_linux(
                    self.gmad_bin,
                    self.gmod_root,
                    "create",
                    folder=self.addon_dir,
                    out_path=self.output_gma,
                    warn_invalid=self.warn_invalid,
                    steam_root=self.steam_root,
                )
                if rc != 0 or not self.output_gma.is_file():
                    raise RuntimeError(f"gmad_linux exited with code {rc}:\n{out_log}")
                self.progress.emit(90, "Inspecting compiled .gma archive...")
                info = inspect_gma(self.output_gma)
                self.progress.emit(100, f"Packed {self.output_gma.name}")
                self.finished_ok.emit(info, out_log or "Packed via native gmad_linux")
            else:

                def _cb(cur: int, tot: int, label: str) -> None:
                    pct = int((cur / max(1, tot)) * 100)
                    self.progress.emit(pct, label)

                info = pack_gma(
                    self.addon_dir,
                    self.output_gma,
                    title=self.title,
                    description=self.description,
                    addon_type=self.addon_type,
                    tags=self.tags,
                    author=self.author,
                    custom_ignores=self.custom_ignores,
                    auto_filter_defaults=self.auto_filter_defaults,
                    warn_invalid=self.warn_invalid,
                    progress_cb=_cb,
                )
                self.finished_ok.emit(
                    info,
                    f"Packed {info.file_count} files ({info.archive_size:,} B) via Pure Python GMAD v3 (CRC 0x{(info.stored_archive_crc32 or 0):08X}).",
                )
        except Exception as exc:
            self.failed.emit(str(exc))


class ExtractWorker(QThread):
    """Background worker that extracts all or selected files from a `.gma` archive."""

    progress = Signal(int, str)
    finished_ok = Signal(str, int)  # (dest_dir_str, extracted_count)
    failed = Signal(str)

    def __init__(
        self,
        *,
        backend: str,
        gma_path: Path,
        dest_dir: Path,
        selected_paths: set[str] | None = None,
        write_addon_json: bool = True,
        gmad_bin: Path | None = None,
        gmod_root: Path | None = None,
        steam_root: Path | None = None,
    ) -> None:
        super().__init__()
        self.backend = backend
        self.gma_path = gma_path
        self.dest_dir = dest_dir
        self.selected_paths = selected_paths
        self.write_addon_json = write_addon_json
        self.gmad_bin = gmad_bin
        self.gmod_root = gmod_root
        self.steam_root = steam_root

    def run(self) -> None:
        try:
            # Note: selective extraction or Valve LZMA archives always use the Pure Python engine
            if (
                self.backend == "gmad_linux"
                and self.selected_paths is None
                and self.gmad_bin is not None
                and self.gmod_root is not None
            ):
                self.progress.emit(30, f"Extracting {self.gma_path.name} via gmad_linux...")
                rc, out_log = run_native_gmad_linux(
                    self.gmad_bin,
                    self.gmod_root,
                    "extract",
                    gma_file=self.gma_path,
                    out_path=self.dest_dir,
                    steam_root=self.steam_root,
                )
                if rc != 0:
                    raise RuntimeError(f"gmad_linux extract failed ({rc}):\n{out_log}")
                count = sum(1 for p in self.dest_dir.rglob("*") if p.is_file())
                self.progress.emit(100, "Extraction complete")
                self.finished_ok.emit(str(self.dest_dir), count)
                return

            def _cb(cur: int, tot: int, label: str) -> None:
                pct = int((cur / max(1, tot)) * 100)
                self.progress.emit(pct, label)

            files = extract_gma(
                self.gma_path,
                self.dest_dir,
                selected_paths=self.selected_paths,
                write_addon_json=self.write_addon_json,
                progress_cb=_cb,
            )
            self.finished_ok.emit(str(self.dest_dir), len(files))
        except Exception as exc:
            self.failed.emit(str(exc))


class WorkshopScanWorker(QThread):
    """Background worker that scans Steam Workshop libraries for subscribed `.gma` files."""

    progress = Signal(int, int, str)
    finished_ok = Signal(list)  # list[SubscribedAddonItem]
    failed = Signal(str)

    def __init__(
        self,
        libraries: list[Path],
        gmod_dir: Path | None = None,
        direct_folders: list[Path] | None = None,
    ) -> None:
        super().__init__()
        self.libraries = libraries
        self.gmod_dir = gmod_dir
        self.direct_folders = direct_folders or []

    def run(self) -> None:
        try:

            def _cb(cur: int, tot: int, name: str) -> None:
                self.progress.emit(cur, tot, name)

            items: list[SubscribedAddonItem] = scan_subscribed_addons(
                self.libraries,
                gmod_dir=self.gmod_dir,
                direct_folders=self.direct_folders,
                progress_cb=_cb,
            )
            self.finished_ok.emit(items)
        except Exception as exc:
            self.failed.emit(str(exc))
