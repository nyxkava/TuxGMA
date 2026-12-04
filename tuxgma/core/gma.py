"""Pure-Python GMAD v3 binary parser, inspector, extractor, and packer.

Implements Garry's Mod `.gma` format v3 (`GMAD` magic, metadata JSON, CRC32 file table,
raw payload blocks, and trailing archive CRC32) using only Python standard library
(`struct`, `json`, `zlib`, `lzma`), plus optional delegation to native `gmad_linux`.
"""

from __future__ import annotations

import io
import json
import lzma
import os
import struct
import subprocess
import tempfile
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Callable

from tuxgma.core.whitelist import (
    ADDON_TAGS,
    ADDON_TYPES,
    normalize_addon_relpath,
    scan_addon_directory,
)

GMAD_MAGIC = b"GMAD"
VALVE_LZMA_MAGIC = b"LZMA"
GMAD_FORMAT_VERSION = 3

ProgressCallback = Callable[[int, int, str], None]


class GMAError(Exception):
    """Base exception for corrupted, invalid, or rejected `.gma` files."""


class GMAWhitelistError(GMAError):
    """Raised when an addon directory contains files blocked by Garry's Mod's whitelist."""


@dataclass
class GMAFileEntry:
    """Metadata and byte location of a single file inside a `.gma` archive."""

    index: int
    path: str
    size: int
    crc32: int
    offset: int = 0

    @property
    def crc_hex(self) -> str:
        return f"0x{self.crc32:08X}"


@dataclass
class GMAArchiveInfo:
    """Parsed header, JSON metadata, and file index of a `.gma` archive."""

    source_path: Path
    archive_size: int
    format_version: int
    steamid64: int
    timestamp: int
    required_content: list[str]
    title: str
    raw_description: str
    description: str
    addon_type: str
    tags: list[str]
    author: str
    addon_version: int
    entries: list[GMAFileEntry] = field(default_factory=list)
    data_block_offset: int = 0
    stored_archive_crc32: int | None = None
    is_valve_lzma: bool = False

    @property
    def total_unpacked_size(self) -> int:
        return sum(e.size for e in self.entries)

    @property
    def file_count(self) -> int:
        return len(self.entries)


def _read_cstring(stream: BinaryIO, max_len: int = 1024 * 1024) -> str:
    """Read a null-terminated UTF-8 string from `stream` safely."""
    buf = bytearray()
    while True:
        ch = stream.read(1)
        if not ch:
            raise GMAError("Unexpected end of file while reading null-terminated string.")
        if ch == b"\x00":
            break
        buf.extend(ch)
        if len(buf) > max_len:
            raise GMAError("Corrupted GMA header: string exceeds maximum allowed length.")
    return buf.decode("utf-8", errors="replace")


def _write_cstring(stream: BinaryIO, text: str) -> int:
    """Write a null-terminated UTF-8 string and return byte count written."""
    encoded = text.replace("\x00", "").encode("utf-8") + b"\x00"
    stream.write(encoded)
    return len(encoded)


def _read_exact(stream: BinaryIO, n: int) -> bytes:
    data = stream.read(n)
    if len(data) != n:
        raise GMAError(f"Truncated GMA archive: expected {n} bytes, got {len(data)}.")
    return data


def _maybe_decompress_valve_lzma(raw_head_stream: BinaryIO, total_file_size: int) -> bytes | None:
    """Detect and decompress Valve's Source Engine `LZMA` wrapper (used in Workshop `.bin`/`.gma`).

    Valve LZMA header layout (17 bytes):
      4B magic `LZMA`
      4B uint32 uncompressed_size
      4B uint32 compressed_size
      5B LZMA1 properties (lc/lp/pb byte + 4B uint32 dict_size)
    """
    pos = raw_head_stream.tell()
    head = raw_head_stream.read(17)
    raw_head_stream.seek(pos)
    if len(head) < 17 or head[:4] != VALVE_LZMA_MAGIC:
        return None

    actual_size, compressed_size = struct.unpack("<II", head[4:12])
    props = head[12:17]
    if actual_size == 0 or actual_size > 2 * 1024 * 1024 * 1024:
        raise GMAError(f"Invalid Valve LZMA uncompressed size: {actual_size}")
    if compressed_size > total_file_size:
        raise GMAError("Truncated Valve LZMA archive.")

    # Convert 17-byte Valve LZMA header into standard 13-byte LZMA_ALONE header
    # (5B props + 8B uint64 uncompressed_size)
    raw_head_stream.seek(pos + 17)
    compressed_payload = raw_head_stream.read(compressed_size)
    alone_header = props + struct.pack("<Q", actual_size)
    try:
        return lzma.decompress(alone_header + compressed_payload, format=lzma.FORMAT_ALONE)
    except lzma.LZMAError as exc:
        raise GMAError(f"Failed to decompress Valve LZMA Workshop archive: {exc}") from exc


def parse_description_json(raw_desc: str) -> tuple[str, str, list[str]]:
    """Parse GMAD `strDescription` JSON into `(description, addon_type, tags)`."""
    stripped = raw_desc.strip()
    if stripped.startswith("{"):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, dict):
                desc = str(obj.get("description", ""))
                atype = str(obj.get("type", "")).lower().strip()
                raw_tags = obj.get("tags", [])
                tags = (
                    [str(t).lower().strip() for t in raw_tags if isinstance(t, str)]
                    if isinstance(raw_tags, list)
                    else []
                )
                return desc, atype, tags
        except json.JSONDecodeError:
            pass
    return raw_desc, "", []


def build_description_json(description: str, addon_type: str, tags: list[str]) -> str:
    """Serialize addon metadata into GMAD's header JSON string."""
    norm_type = addon_type.lower().strip() or "servercontent"
    if norm_type not in ADDON_TYPES:
        norm_type = "servercontent"

    clean_tags: list[str] = []
    for t in tags:
        tl = t.lower().strip()
        if tl in ADDON_TAGS and tl not in clean_tags:
            clean_tags.append(tl)
        if len(clean_tags) == 2:
            break

    payload = {
        "description": description or "Description",
        "type": norm_type,
        "tags": clean_tags,
    }
    return json.dumps(payload, ensure_ascii=False)


def _parse_gma_stream(
    stream: BinaryIO,
    source_path: Path,
    stream_total_size: int,
    is_valve_lzma: bool = False,
) -> GMAArchiveInfo:
    magic = _read_exact(stream, 4)
    if magic != GMAD_MAGIC:
        raise GMAError(
            f"Invalid GMA magic header in '{source_path.name}': expected b'GMAD', got {magic!r}."
        )

    (version,) = struct.unpack("<B", _read_exact(stream, 1))
    if version > GMAD_FORMAT_VERSION or version < 1:
        raise GMAError(f"Unsupported GMAD format version {version} (expected 1..3).")

    steamid64, timestamp = struct.unpack("<QQ", _read_exact(stream, 16))

    required_content: list[str] = []
    if version > 1:
        while True:
            req = _read_cstring(stream)
            if req == "":
                break
            required_content.append(req)

    title = _read_cstring(stream)
    raw_description = _read_cstring(stream)
    author = _read_cstring(stream)
    (addon_version,) = struct.unpack("<i", _read_exact(stream, 4))

    description, addon_type, tags = parse_description_json(raw_description)

    entries: list[GMAFileEntry] = []
    while True:
        (file_num,) = struct.unpack("<I", _read_exact(stream, 4))
        if file_num == 0:
            break
        entry_path = _read_cstring(stream)
        size, crc = struct.unpack("<qI", _read_exact(stream, 12))
        if size < 0:
            raise GMAError(f"Corrupted file entry '{entry_path}' with negative size {size}.")
        entries.append(
            GMAFileEntry(
                index=file_num,
                path=entry_path.replace("\\", "/"),
                size=size,
                crc32=crc,
                offset=0,
            )
        )

    data_block_offset = stream.tell()
    running_offset = data_block_offset
    for entry in entries:
        entry.offset = running_offset
        running_offset += entry.size

    if running_offset > stream_total_size:
        raise GMAError(
            f"Truncated GMA payload: file table expects {running_offset} bytes, file has {stream_total_size} bytes."
        )

    stored_crc: int | None = None
    if stream_total_size - running_offset >= 4:
        stream.seek(running_offset)
        (stored_crc,) = struct.unpack("<I", stream.read(4))

    return GMAArchiveInfo(
        source_path=source_path,
        archive_size=source_path.stat().st_size if source_path.exists() else stream_total_size,
        format_version=version,
        steamid64=steamid64,
        timestamp=timestamp,
        required_content=required_content,
        title=title,
        raw_description=raw_description,
        description=description,
        addon_type=addon_type,
        tags=tags,
        author=author,
        addon_version=addon_version,
        entries=entries,
        data_block_offset=data_block_offset,
        stored_archive_crc32=stored_crc,
        is_valve_lzma=is_valve_lzma,
    )


def inspect_gma(path: Path) -> GMAArchiveInfo:
    """Fast header & file-table reader for `.gma` (and Valve LZMA `.gma`/`.bin`) archives."""
    path = path.resolve()
    if not path.is_file():
        raise GMAError(f"GMA file does not exist: {path}")

    try:
        file_size = path.stat().st_size
        with path.open("rb") as fh:
            decompressed = _maybe_decompress_valve_lzma(fh, file_size)
            if decompressed is not None:
                bio = io.BytesIO(decompressed)
                return _parse_gma_stream(bio, path, len(decompressed), is_valve_lzma=True)
            return _parse_gma_stream(fh, path, file_size, is_valve_lzma=False)
    except OSError as exc:
        raise GMAError(f"Cannot read '{path}': {exc}") from exc


def verify_gma_crc(path: Path) -> tuple[bool, list[str]]:
    """Verify archive trailing CRC32 and individual file CRC32 checksums."""
    errors: list[str] = []
    path = path.resolve()
    raw_bytes = path.read_bytes()

    bio_check = io.BytesIO(raw_bytes)
    decompressed = _maybe_decompress_valve_lzma(bio_check, len(raw_bytes))
    data = decompressed if decompressed is not None else raw_bytes

    info = _parse_gma_stream(io.BytesIO(data), path, len(data), is_valve_lzma=decompressed is not None)

    payload_end = info.data_block_offset + info.total_unpacked_size
    if info.stored_archive_crc32 is not None and info.stored_archive_crc32 != 0:
        computed_archive_crc = zlib.crc32(data[:payload_end]) & 0xFFFFFFFF
        if computed_archive_crc != info.stored_archive_crc32:
            errors.append(
                f"Archive CRC32 mismatch: expected 0x{info.stored_archive_crc32:08X}, got 0x{computed_archive_crc:08X}"
            )

    for entry in info.entries:
        if entry.crc32 == 0:
            continue
        chunk = data[entry.offset : entry.offset + entry.size]
        actual_crc = zlib.crc32(chunk) & 0xFFFFFFFF
        if actual_crc != entry.crc32:
            errors.append(
                f"CRC32 mismatch on '{entry.path}': expected 0x{entry.crc32:08X}, got 0x{actual_crc:08X}"
            )

    return len(errors) == 0, errors


def _safe_destination_path(dest_root: Path, entry_rel_path: str) -> Path:
    """Resolve an entry relative path safely inside `dest_root`, blocking path traversal."""
    cleaned = entry_rel_path.replace("\\", "/").lstrip("/")
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise GMAError(f"Blocked unsafe archive entry path: '{entry_rel_path}'")

    candidate = (dest_root / Path(*parts)).resolve()
    root_resolved = dest_root.resolve()
    if os.path.commonpath([str(root_resolved), str(candidate)]) != str(root_resolved):
        raise GMAError(f"Blocked path traversal attempt in GMA archive: '{entry_rel_path}'")
    return candidate


def extract_gma(
    gma_path: Path,
    dest_dir: Path,
    *,
    selected_paths: set[str] | None = None,
    write_addon_json: bool = True,
    verify_crc: bool = True,
    progress_cb: ProgressCallback | None = None,
) -> list[Path]:
    """Extract a `.gma` archive (pure Python) into `dest_dir` with CRC verification."""
    gma_path = gma_path.resolve()
    dest_dir = dest_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    file_size = gma_path.stat().st_size
    extracted: list[Path] = []

    with gma_path.open("rb") as raw_fh:
        decompressed = _maybe_decompress_valve_lzma(raw_fh, file_size)
        stream: BinaryIO = io.BytesIO(decompressed) if decompressed is not None else raw_fh
        total_len = len(decompressed) if decompressed is not None else file_size

        info = _parse_gma_stream(
            stream, gma_path, total_len, is_valve_lzma=decompressed is not None
        )

        targets = [
            e for e in info.entries if (selected_paths is None or e.path in selected_paths)
        ]
        total_targets = len(targets)

        for idx, entry in enumerate(targets, start=1):
            if progress_cb is not None:
                progress_cb(idx - 1, max(1, total_targets), entry.path)

            target_file = _safe_destination_path(dest_dir, entry.path)
            target_file.parent.mkdir(parents=True, exist_ok=True)

            stream.seek(entry.offset)
            remaining = entry.size
            running_crc = 0

            with target_file.open("wb") as out_fh:
                while remaining > 0:
                    chunk_len = min(256 * 1024, remaining)
                    chunk = stream.read(chunk_len)
                    if not chunk:
                        raise GMAError(f"Unexpected EOF while extracting '{entry.path}'.")
                    running_crc = zlib.crc32(chunk, running_crc)
                    out_fh.write(chunk)
                    remaining -= len(chunk)

            running_crc &= 0xFFFFFFFF
            if verify_crc and entry.crc32 != 0 and running_crc != entry.crc32:
                raise GMAError(
                    f"Corrupted file '{entry.path}' (CRC32 expected 0x{entry.crc32:08X}, got 0x{running_crc:08X})."
                )
            extracted.append(target_file)

        if progress_cb is not None:
            progress_cb(total_targets, max(1, total_targets), "Extraction complete")

    if write_addon_json and selected_paths is None:
        addon_json_file = dest_dir / "addon.json"
        if not addon_json_file.exists():
            meta = {
                "title": info.title or gma_path.stem,
                "type": info.addon_type or "servercontent",
                "tags": info.tags[:2],
                "ignore": ["*.psd", "*.pdn", "*.svn*", "*.git*"],
            }
            if info.description and info.description != "Description":
                meta["description"] = info.description
            addon_json_file.write_text(
                json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            extracted.append(addon_json_file)

    return extracted


def pack_gma(
    addon_dir: Path,
    output_gma: Path,
    *,
    title: str | None = None,
    description: str = "",
    addon_type: str | None = None,
    tags: list[str] | None = None,
    author: str = "Author Name",
    steamid64: int = 0,
    addon_version: int = 1,
    custom_ignores: list[str] | None = None,
    auto_filter_defaults: bool = True,
    warn_invalid: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> GMAArchiveInfo:
    """Pack `addon_dir` into a standard GMAD v3 `.gma` archive using pure Python."""
    addon_dir = addon_dir.resolve()
    output_gma = output_gma.resolve()

    scan = scan_addon_directory(
        addon_dir,
        custom_ignores=custom_ignores,
        auto_filter_defaults=auto_filter_defaults,
    )

    if scan.permission_errors:
        raise GMAError("Cannot pack addon:\n" + "\n".join(scan.permission_errors))
    if scan.duplicate_lowercase_paths:
        raise GMAError(
            "Case-sensitivity path collision detected:\n"
            + "\n".join(scan.duplicate_lowercase_paths)
        )
    if scan.invalid_files and not warn_invalid:
        preview = "\n".join(
            f"  - {f.original_rel_path} ({f.reason})" for f in scan.invalid_files[:15]
        )
        more = (
            f"\n  ... and {len(scan.invalid_files) - 15} more"
            if len(scan.invalid_files) > 15
            else ""
        )
        raise GMAWhitelistError(
            f"{len(scan.invalid_files)} file(s) failed the Garry's Mod whitelist:\n{preview}{more}"
        )

    files_to_pack = list(scan.valid_files)
    if warn_invalid and scan.invalid_files:
        files_to_pack.extend(scan.invalid_files)
        files_to_pack.sort(key=lambda item: item.normalized_rel_path)

    if not files_to_pack:
        raise GMAError("No valid Garry's Mod addon files found to pack in this folder.")

    # Resolve metadata from arguments or addon.json
    aj = scan.addon_json_data or {}
    final_title = (title or str(aj.get("title", "")) or addon_dir.name).strip()
    final_type = (addon_type or str(aj.get("type", "servercontent"))).lower().strip()
    if final_type not in ADDON_TYPES:
        final_type = "servercontent"

    if tags is not None:
        raw_tags = tags
    elif isinstance(aj.get("tags"), list):
        raw_tags = [str(x) for x in aj["tags"]]
    else:
        raw_tags = []

    final_tags: list[str] = []
    for t in raw_tags:
        tl = t.lower().strip()
        if tl in ADDON_TAGS and tl not in final_tags:
            final_tags.append(tl)
        if len(final_tags) == 2:
            break

    final_desc = description or str(aj.get("description", "Description"))
    desc_json = build_description_json(final_desc, final_type, final_tags)
    final_author = (author or str(aj.get("author", "")) or "Author Name").strip()
    timestamp = int(time.time())

    # Pre-compute per-file sizes and CRC32 checksums
    total_files = len(files_to_pack)
    prepared_entries: list[tuple[Path, GMAFileEntry]] = []
    for idx, fitem in enumerate(files_to_pack, start=1):
        if progress_cb is not None:
            progress_cb(idx - 1, total_files * 2, f"Indexing {fitem.normalized_rel_path}")

        file_crc = 0
        byte_count = 0
        with fitem.abs_path.open("rb") as rfh:
            while True:
                chunk = rfh.read(256 * 1024)
                if not chunk:
                    break
                file_crc = zlib.crc32(chunk, file_crc)
                byte_count += len(chunk)

        prepared_entries.append(
            (
                fitem.abs_path,
                GMAFileEntry(
                    index=idx,
                    path=normalize_addon_relpath(fitem.normalized_rel_path),
                    size=byte_count,
                    crc32=file_crc & 0xFFFFFFFF,
                ),
            )
        )

    output_gma.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path_str = tempfile.mkstemp(
        prefix=".pack_", suffix=".gma.tmp", dir=str(output_gma.parent)
    )
    tmp_path = Path(tmp_path_str)

    try:
        archive_crc = 0
        with os.fdopen(fd, "wb") as out_fh:

            def _write_tracked(buf: bytes) -> None:
                nonlocal archive_crc
                archive_crc = zlib.crc32(buf, archive_crc)
                out_fh.write(buf)

            # 1. Header
            _write_tracked(GMAD_MAGIC)
            _write_tracked(struct.pack("<B", GMAD_FORMAT_VERSION))
            _write_tracked(struct.pack("<QQ", steamid64 & 0xFFFFFFFFFFFFFFFF, timestamp))
            # Empty Required_Content list terminator
            _write_tracked(b"\x00")
            _write_tracked(final_title.replace("\x00", "").encode("utf-8") + b"\x00")
            _write_tracked(desc_json.replace("\x00", "").encode("utf-8") + b"\x00")
            _write_tracked(final_author.replace("\x00", "").encode("utf-8") + b"\x00")
            _write_tracked(struct.pack("<i", addon_version))

            # 2. File Entry Table
            for _, entry in prepared_entries:
                _write_tracked(struct.pack("<I", entry.index))
                _write_tracked(entry.path.encode("utf-8") + b"\x00")
                _write_tracked(struct.pack("<qI", entry.size, entry.crc32))

            # End of file table marker (uint32 0)
            _write_tracked(struct.pack("<I", 0))

            data_block_offset = out_fh.tell()

            # 3. Raw File Payloads
            for idx, (src_file, entry) in enumerate(prepared_entries, start=1):
                if progress_cb is not None:
                    progress_cb(
                        total_files + idx - 1,
                        total_files * 2,
                        f"Packing {entry.path}",
                    )
                entry.offset = out_fh.tell()
                written = 0
                with src_file.open("rb") as rfh:
                    while True:
                        chunk = rfh.read(256 * 1024)
                        if not chunk:
                            break
                        _write_tracked(chunk)
                        written += len(chunk)
                if written != entry.size:
                    raise GMAError(
                        f"File '{entry.path}' changed size while packing ({written} != {entry.size})."
                    )

            # 4. Trailing Archive CRC32
            final_crc = archive_crc & 0xFFFFFFFF
            out_fh.write(struct.pack("<I", final_crc))

        os.replace(tmp_path, output_gma)
        if progress_cb is not None:
            progress_cb(total_files * 2, total_files * 2, f"Saved {output_gma.name}")

        return GMAArchiveInfo(
            source_path=output_gma,
            archive_size=output_gma.stat().st_size,
            format_version=GMAD_FORMAT_VERSION,
            steamid64=steamid64,
            timestamp=timestamp,
            required_content=[],
            title=final_title,
            raw_description=desc_json,
            description=final_desc or "Description",
            addon_type=final_type,
            tags=final_tags,
            author=final_author,
            addon_version=addon_version,
            entries=[e for _, e in prepared_entries],
            data_block_offset=data_block_offset,
            stored_archive_crc32=final_crc,
            is_valve_lzma=False,
        )
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def build_gmod_linux_env(
    gmod_root: Path,
    steam_root: Path | None = None,
    binary_path: Path | None = None,
) -> dict[str, str]:
    """Construct environment variables with 64-bit & 32-bit `LD_LIBRARY_PATH` fixed for GMod `bin` tools."""
    from tuxgma.core.desktop import clean_host_env

    env = clean_host_env()
    ld_dirs: list[str] = []

    candidates: list[Path] = []
    if binary_path is not None:
        candidates.append(binary_path.parent)

    candidates.extend(
        [
            gmod_root / "bin" / "linux64",
            gmod_root / "bin",
            gmod_root / "bin" / "linux32",
            gmod_root / "garrysmod" / "bin",
        ]
    )
    if steam_root is not None:
        rt = steam_root / "ubuntu12_32" / "steam-runtime"
        candidates.extend(
            [
                steam_root / "linux64",
                steam_root / "ubuntu12_64",
                steam_root / "ubuntu12_32",
                steam_root / "linux32",
                rt / "pinned_libs_64",
                rt / "pinned_libs_32",
                rt / "amd64" / "lib" / "x86_64-linux-gnu",
                rt / "amd64" / "usr" / "lib" / "x86_64-linux-gnu",
                rt / "i386" / "lib" / "i386-linux-gnu",
                rt / "i386" / "usr" / "lib" / "i386-linux-gnu",
            ]
        )

    for cdir in candidates:
        try:
            if cdir.is_dir():
                s = str(cdir.resolve())
                if s not in ld_dirs:
                    ld_dirs.append(s)
        except OSError:
            continue

    existing_ld = env.get("LD_LIBRARY_PATH", "").strip()
    if existing_ld:
        ld_dirs.append(existing_ld)
    env["LD_LIBRARY_PATH"] = ":".join(ld_dirs)
    env["SteamAppId"] = "4000"
    env["SteamGameId"] = "4000"
    return env


def run_native_gmad_linux(
    gmad_binary: Path,
    gmod_root: Path,
    mode: str,
    *,
    folder: Path | None = None,
    gma_file: Path | None = None,
    out_path: Path | None = None,
    warn_invalid: bool = False,
    steam_root: Path | None = None,
) -> tuple[int, str]:
    """Invoke Garry's Mod's native `bin/linux64/gmad_linux` with repaired `LD_LIBRARY_PATH`."""
    if not gmad_binary.is_file():
        raise GMAError(f"Native gmad_linux binary not found at: {gmad_binary}")

    cmd: list[str] = [str(gmad_binary)]
    if mode == "create":
        if folder is None or out_path is None:
            raise ValueError("folder and out_path are required for gmad_linux create")
        cmd.extend(["create", "-folder", str(folder), "-out", str(out_path)])
        if warn_invalid:
            cmd.append("-warninvalid")
    elif mode == "extract":
        if gma_file is None or out_path is None:
            raise ValueError("gma_file and out_path are required for gmad_linux extract")
        cmd.extend(["extract", "-file", str(gma_file), "-out", str(out_path)])
    else:
        raise ValueError(f"Unsupported gmad_linux mode: {mode}")

    if not os.access(gmad_binary, os.X_OK):
        try:
            gmad_binary.chmod(gmad_binary.stat().st_mode | 0o111)
        except OSError:
            pass

    env = build_gmod_linux_env(gmod_root, steam_root=steam_root, binary_path=gmad_binary)
    proc = subprocess.run(
        cmd,
        env=env,
        cwd=str(gmad_binary.parent),
        capture_output=True,
        text=True,
        timeout=300,
    )
    combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    return proc.returncode, combined.strip()
