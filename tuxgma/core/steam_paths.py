"""Linux Steam library discovery, Garry's Mod binary locator, and Workshop `.gma` scanner."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from tuxgma.core.gma import GMAArchiveInfo, GMAError, inspect_gma
from tuxgma.core.vdf import VDFSyntaxError, parse_vdf_file

GMOD_APPID = "4000"


@dataclass
class DetectedEnvironment:
    """Resolved Linux paths for Steam, libraries, Garry's Mod binaries, and `steamcmd`."""

    steam_root: Path | None = None
    library_folders: list[Path] = field(default_factory=list)
    gmod_dir: Path | None = None
    gmad_linux_bin: Path | None = None
    gmpublish_linux_bin: Path | None = None
    libsteam_api_so: Path | None = None
    steamcmd_bin: Path | None = None
    steam_username: str = ""
    steam_persona_name: str = ""


@dataclass
class SubscribedAddonItem:
    """Metadata and local file location for a downloaded Steam Workshop `.gma` addon."""

    workshop_id: str
    gma_path: Path
    library_path: Path
    title: str
    author: str
    description: str
    addon_type: str
    tags: list[str]
    file_size: int
    unpacked_size: int
    file_count: int
    timestamp: int
    thumbnail_path: Path | None = None
    is_compressed: bool = False
    source_kind: str = "workshop"  # "workshop" | "addons" | "cache"


def candidate_steam_roots() -> list[Path]:
    """Return standard Linux Steam root directories in priority order (including Debian/Flatpak/Snap)."""
    home = Path.home()
    candidates = [
        home / ".local" / "share" / "Steam",
        home / ".steam" / "debian-installation",
        home / ".steam" / "steam",
        home / ".steam" / "root",
        home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
        home / ".var" / "app" / "com.valvesoftware.Steam" / ".steam" / "debian-installation",
        home / ".var" / "app" / "com.valvesoftware.Steam" / "data" / "Steam",
        home / "snap" / "steam" / "common" / ".local" / "share" / "Steam",
    ]
    seen: set[str] = set()
    unique: list[Path] = []
    for c in candidates:
        try:
            if c.is_dir():
                resolved = str(c.resolve())
                if resolved not in seen:
                    seen.add(resolved)
                    unique.append(c.resolve())
        except OSError:
            continue
    return unique


def parse_library_folders_vdf(vdf_path: Path) -> list[Path]:
    """Read `<Steam>/steamapps/libraryfolders.vdf` and extract all valid library mount paths."""
    libraries: list[Path] = []
    if not vdf_path.is_file():
        return libraries

    try:
        parsed = parse_vdf_file(vdf_path)
    except (OSError, VDFSyntaxError):
        return libraries

    # Root key is case-insensitively `libraryfolders` or `LibraryFolders`
    root_block = None
    for k, v in parsed.items():
        if k.lower() == "libraryfolders" and isinstance(v, dict):
            root_block = v
            break
    if root_block is None:
        return libraries

    seen: set[str] = set()
    for key, entry in root_block.items():
        if not key.isdigit():
            continue
        raw_path = ""
        if isinstance(entry, dict):
            raw_path = str(entry.get("path", "")).strip()
        elif isinstance(entry, str):
            raw_path = entry.strip()
        if not raw_path:
            continue
        p = Path(raw_path)
        try:
            if p.is_dir():
                rp = str(p.resolve())
                if rp not in seen:
                    seen.add(rp)
                    libraries.append(p.resolve())
        except OSError:
            continue

    return libraries


def find_gmod_in_library(lib_path: Path) -> Path | None:
    """Locate Garry's Mod root folder inside a Steam library directory."""
    # Allow user pointing directly at GarrysMod root
    if (lib_path / "garrysmod").is_dir() and (lib_path / "bin").is_dir():
        return lib_path.resolve()

    steamapps = lib_path / "steamapps"
    manifest = steamapps / f"appmanifest_{GMOD_APPID}.acf"
    if manifest.is_file():
        try:
            acf = parse_vdf_file(manifest)
            app_state = None
            for k, v in acf.items():
                if k.lower() == "appstate" and isinstance(v, dict):
                    app_state = v
                    break
            if app_state:
                installdir = "GarrysMod"
                for k, v in app_state.items():
                    if k.lower() == "installdir":
                        installdir = str(v).strip()
                        break
                candidate = steamapps / "common" / installdir
                if candidate.is_dir():
                    return candidate.resolve()
        except (OSError, VDFSyntaxError):
            pass

    common_dir = steamapps / "common"
    for name in ("GarrysMod", "garrysmod", "Garry's Mod"):
        cand = common_dir / name
        if cand.is_dir():
            return cand.resolve()

    if common_dir.is_dir():
        try:
            for sub in common_dir.iterdir():
                if sub.is_dir() and sub.name.lower().replace(" ", "") == "garrysmod":
                    return sub.resolve()
        except OSError:
            pass
    return None


def resolve_gmod_binaries(
    gmod_dir: Path | None,
) -> tuple[Path | None, Path | None, Path | None]:
    """Locate `gmad` (`gmad_linux`/`gmad`), `gmpublish` (`gmpublish_linux`/`gmpublish`), and `libsteam_api.so`."""
    gmad_candidates: list[Path] = []
    gmpub_candidates: list[Path] = []
    steam_api_candidates: list[Path] = []

    if gmod_dir is not None and gmod_dir.is_dir():
        gmad_candidates.extend(
            [
                gmod_dir / "bin" / "linux64" / "gmad_linux",
                gmod_dir / "bin" / "linux64" / "gmad",
                gmod_dir / "bin" / "gmad_linux",
                gmod_dir / "bin" / "linux32" / "gmad_linux",
                gmod_dir / "bin" / "linux32" / "gmad",
                gmod_dir / "bin" / "gmad",
                gmod_dir / "garrysmod" / "bin" / "gmad_linux",
                gmod_dir / "garrysmod" / "bin" / "gmad",
            ]
        )
        gmpub_candidates.extend(
            [
                gmod_dir / "bin" / "linux64" / "gmpublish_linux",
                gmod_dir / "bin" / "linux64" / "gmpublish",
                gmod_dir / "bin" / "gmpublish_linux",
                gmod_dir / "bin" / "linux32" / "gmpublish_linux",
                gmod_dir / "bin" / "linux32" / "gmpublish",
                gmod_dir / "bin" / "gmpublish",
                gmod_dir / "garrysmod" / "bin" / "gmpublish_linux",
                gmod_dir / "garrysmod" / "bin" / "gmpublish",
            ]
        )
        steam_api_candidates.extend(
            [
                gmod_dir / "bin" / "linux64" / "libsteam_api.so",
                gmod_dir / "bin" / "libsteam_api.so",
                gmod_dir / "bin" / "linux32" / "libsteam_api.so",
                gmod_dir / "garrysmod" / "bin" / "libsteam_api.so",
            ]
        )

    for cmd_name in ("gmad_linux", "gmad"):
        hit = shutil.which(cmd_name)
        if hit:
            gmad_candidates.append(Path(hit))

    for cmd_name in ("gmpublish_linux", "gmpublish"):
        hit = shutil.which(cmd_name)
        if hit:
            gmpub_candidates.append(Path(hit))

    gmad = next((p.resolve() for p in gmad_candidates if p.is_file()), None)
    gmpub = next((p.resolve() for p in gmpub_candidates if p.is_file()), None)
    steam_api = next((p.resolve() for p in steam_api_candidates if p.is_file()), None)
    return gmad, gmpub, steam_api


def detect_steamcmd(configured_path: str = "") -> Path | None:
    """Locate `steamcmd` or `steamcmd.sh` on Linux."""
    if configured_path:
        cp = Path(configured_path).expanduser()
        if cp.is_file() and os.access(cp, os.X_OK):
            return cp.resolve()

    which_hit = shutil.which("steamcmd") or shutil.which("steamcmd.sh")
    if which_hit:
        return Path(which_hit).resolve()

    home = Path.home()
    common_paths = [
        Path("/usr/games/steamcmd"),
        Path("/usr/bin/steamcmd"),
        Path("/usr/local/bin/steamcmd"),
        home / ".steam" / "steamcmd" / "steamcmd.sh",
        home / ".local" / "share" / "Steam" / "steamcmd" / "steamcmd.sh",
        home / "steamcmd" / "steamcmd.sh",
        Path("/opt/steamcmd/steamcmd.sh"),
    ]
    for p in common_paths:
        if p.is_file() and os.access(p, os.X_OK):
            return p.resolve()
    return None


def detect_linux_environment(
    *,
    configured_steam_root: str = "",
    extra_libraries: list[str] | None = None,
    configured_gmod_path: str = "",
    configured_steamcmd: str = "",
) -> DetectedEnvironment:
    """Discover Steam root, all Steam library folders, GMod binaries, and `steamcmd`."""
    env = DetectedEnvironment()

    # 1. Steam root
    if configured_steam_root:
        custom_root = Path(configured_steam_root).expanduser()
        if custom_root.is_dir():
            env.steam_root = custom_root.resolve()
    if env.steam_root is None:
        roots = candidate_steam_roots()
        if roots:
            env.steam_root = roots[0]

    # 2. Steam libraries
    seen_libs: set[str] = set()

    def _add_lib(p: Path) -> None:
        try:
            if p.is_dir():
                rp = str(p.resolve())
                if rp not in seen_libs:
                    seen_libs.add(rp)
                    env.library_folders.append(p.resolve())
        except OSError:
            pass

    if env.steam_root is not None:
        for root_cand in [env.steam_root] + candidate_steam_roots():
            _add_lib(root_cand)
            vdf_candidates = [
                root_cand / "steamapps" / "libraryfolders.vdf",
                root_cand / "config" / "libraryfolders.vdf",
            ]
            for vdf_file in vdf_candidates:
                for lib in parse_library_folders_vdf(vdf_file):
                    _add_lib(lib)

    # Also check common Linux secondary drive mountpoints for SteamLibrary folders
    for mount_root in (Path("/mnt"), Path("/media"), Path("/run/media")):
        if not mount_root.is_dir():
            continue
        try:
            for child in mount_root.iterdir():
                if not child.is_dir():
                    continue
                for steam_lib_name in ("SteamLibrary", "Steam", "steam"):
                    direct = child / steam_lib_name
                    if (direct / "steamapps").is_dir():
                        _add_lib(direct)
                # Check /media/<user>/<drive>/SteamLibrary
                if mount_root in (Path("/media"), Path("/run/media")):
                    try:
                        for subchild in child.iterdir():
                            if subchild.is_dir():
                                for steam_lib_name in ("SteamLibrary", "Steam", "steam"):
                                    nested = subchild / steam_lib_name
                                    if (nested / "steamapps").is_dir():
                                        _add_lib(nested)
                    except OSError:
                        pass
        except OSError:
            pass

    for raw_extra in extra_libraries or []:
        if raw_extra.strip():
            _add_lib(Path(raw_extra).expanduser())

    # 3. Garry's Mod directory & binaries
    if configured_gmod_path:
        gp = Path(configured_gmod_path).expanduser()
        if gp.is_dir():
            nested_gmod = find_gmod_in_library(gp)
            if nested_gmod is not None:
                env.gmod_dir = nested_gmod
            elif gp.name in ("linux64", "linux32") and gp.parent.name == "bin":
                env.gmod_dir = gp.parent.parent.resolve()
            elif gp.name == "bin":
                env.gmod_dir = gp.parent.resolve()
            elif gp.name.lower() == "garrysmod" and (gp.parent / "bin").is_dir():
                env.gmod_dir = gp.parent.resolve()
            else:
                env.gmod_dir = gp.resolve()

    if env.gmod_dir is None:
        for lib in env.library_folders:
            found_gmod = find_gmod_in_library(lib)
            if found_gmod is not None:
                env.gmod_dir = found_gmod
                break

    env.gmad_linux_bin, env.gmpublish_linux_bin, env.libsteam_api_so = resolve_gmod_binaries(
        env.gmod_dir
    )
    if env.steam_root is not None:
        env.steam_username, env.steam_persona_name = parse_steam_login_user(env.steam_root)
    return env


def parse_steam_login_user(steam_root: Path) -> tuple[str, str]:
    """Read `<steam_root>/config/loginusers.vdf` to find the active Steam AccountName & PersonaName."""
    vdf_path = steam_root / "config" / "loginusers.vdf"
    if not vdf_path.is_file():
        return "", ""
    try:
        parsed = parse_vdf_file(vdf_path)
    except (OSError, VDFSyntaxError):
        return "", ""

    users_block = None
    for k, v in parsed.items():
        if k.lower() == "users" and isinstance(v, dict):
            users_block = v
            break
    if not users_block:
        return "", ""

    best_account = ""
    best_persona = ""
    best_score = -1

    for _steamid, info in users_block.items():
        if not isinstance(info, dict):
            continue
        ci = {k.lower(): str(v) for k, v in info.items() if not isinstance(v, dict)}
        acc = ci.get("accountname", "").strip()
        persona = ci.get("personaname", "").strip()
        if not acc:
            continue
        most_recent = 1 if ci.get("mostrecent", "0") == "1" else 0
        try:
            ts = int(ci.get("timestamp", "0"))
        except ValueError:
            ts = 0
        score = most_recent * 10_000_000_000 + ts
        if score > best_score:
            best_score = score
            best_account = acc
            best_persona = persona

    return best_account, best_persona


def _find_adjacent_thumbnail(gma_path: Path, workshop_id: str, gmod_dir: Path | None) -> Path | None:
    """Locate cached Workshop preview image if stored alongside `.gma` or in GMod cache."""
    for ext in (".jpg", ".jpeg", ".png"):
        sibling = gma_path.with_suffix(ext)
        if sibling.is_file():
            return sibling
        parent_icon = gma_path.parent / f"preview{ext}"
        if parent_icon.is_file():
            return parent_icon

    if gmod_dir is not None and workshop_id.isdigit():
        cache_dir = gmod_dir / "garrysmod" / "cache" / "workshop"
        for ext in (".jpg", ".png"):
            cached = cache_dir / f"{workshop_id}{ext}"
            if cached.is_file():
                return cached
    return None


def _extract_workshop_id(gma_path: Path) -> str:
    """Infer numeric PublishedFileID from Workshop directory name or filename."""
    if gma_path.parent.name.isdigit():
        return gma_path.parent.name
    stem = gma_path.stem
    if stem.isdigit():
        return stem
    # e.g. ds_123456789.gma or my_addon_123456789.gma
    parts = stem.replace("-", "_").split("_")
    for part in reversed(parts):
        if part.isdigit() and len(part) >= 6:
            return part
    return stem


def scan_subscribed_addons(
    libraries: list[Path],
    *,
    gmod_dir: Path | None = None,
    direct_folders: list[Path] | None = None,
    progress_cb: callable | None = None,
) -> list[SubscribedAddonItem]:
    """Scan Steam Workshop `content/4000/`, GMod `addons/`, and `cache/workshop/` for `.gma` files."""
    candidates: list[tuple[Path, Path, str]] = []  # (file_path, root_library, source_kind)
    seen_files: set[str] = set()

    def _collect(file_path: Path, lib_root: Path, kind: str) -> None:
        try:
            rp = str(file_path.resolve())
        except OSError:
            return
        if rp in seen_files:
            return
        seen_files.add(rp)
        candidates.append((file_path, lib_root, kind))

    for lib in libraries:
        # 1. Primary Steam Workshop content directory: steamapps/workshop/content/4000/<id>/
        ws_4000 = lib / "steamapps" / "workshop" / "content" / GMOD_APPID
        if ws_4000.is_dir():
            try:
                for sub in sorted(ws_4000.iterdir()):
                    if sub.is_dir():
                        for item in sorted(sub.iterdir()):
                            if item.is_file() and item.suffix.lower() in (".gma", ".bin"):
                                _collect(item, lib, "workshop")
                    elif sub.is_file() and sub.suffix.lower() == ".gma":
                        _collect(sub, lib, "workshop")
            except OSError:
                pass

        # 2. Garry's Mod `garrysmod/addons/*.gma` and `garrysmod/cache/workshop/*.gma`
        lib_gmod = find_gmod_in_library(lib)
        for gm_root in filter(None, [lib_gmod, gmod_dir]):
            addons_dir = gm_root / "garrysmod" / "addons"
            if addons_dir.is_dir():
                try:
                    for item in sorted(addons_dir.glob("*.gma")):
                        if item.is_file():
                            _collect(item, lib, "addons")
                except OSError:
                    pass
            cache_ws = gm_root / "garrysmod" / "cache" / "workshop"
            if cache_ws.is_dir():
                try:
                    for item in sorted(cache_ws.glob("*.gma")):
                        if item.is_file():
                            _collect(item, lib, "cache")
                except OSError:
                    pass

    # 3. Direct custom directories containing `.gma` files (e.g. manually picked folder)
    for dpath in direct_folders or []:
        if not dpath.is_dir():
            continue
        try:
            for item in sorted(dpath.rglob("*")):
                if item.is_file() and item.suffix.lower() in (".gma", ".bin"):
                    # Only include `.bin` if inside numeric Workshop folder
                    if item.suffix.lower() == ".bin" and not item.parent.name.isdigit():
                        continue
                    _collect(item, dpath, "custom")
        except OSError:
            pass

    results: list[SubscribedAddonItem] = []
    total = len(candidates)

    for idx, (fpath, lib_root, kind) in enumerate(candidates, start=1):
        if progress_cb is not None:
            progress_cb(idx, max(1, total), fpath.name)
        try:
            info: GMAArchiveInfo = inspect_gma(fpath)
        except GMAError:
            continue

        ws_id = _extract_workshop_id(fpath)
        thumb = _find_adjacent_thumbnail(fpath, ws_id, gmod_dir)
        results.append(
            SubscribedAddonItem(
                workshop_id=ws_id,
                gma_path=fpath,
                library_path=lib_root,
                title=info.title or fpath.stem,
                author=info.author or "Unknown Author",
                description=info.description,
                addon_type=info.addon_type or "addon",
                tags=info.tags,
                file_size=info.archive_size,
                unpacked_size=info.total_unpacked_size,
                file_count=info.file_count,
                timestamp=info.timestamp,
                thumbnail_path=thumb,
                is_compressed=info.is_valve_lzma,
                source_kind=kind,
            )
        )

    return results
