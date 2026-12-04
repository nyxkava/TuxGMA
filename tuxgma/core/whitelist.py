"""Official Garry's Mod Addon Whitelist (`AddonWhiteList.h`), metadata constants, and folder scanner."""

from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# Official Garry's Mod Addon Types (lowercase as serialized into GMAD JSON)
ADDON_TYPES: tuple[str, ...] = (
    "gamemode",
    "map",
    "weapon",
    "vehicle",
    "npc",
    "entity",
    "tool",
    "effects",
    "model",
    "servercontent",
)

# Official Garry's Mod Addon Tags (maximum 2 allowed)
ADDON_TAGS: tuple[str, ...] = (
    "fun",
    "roleplay",
    "scenic",
    "movie",
    "realism",
    "cartoon",
    "water",
    "comic",
    "build",
)

# Default ignored patterns (matched against relative path or basename, case-insensitive)
DEFAULT_IGNORE_PATTERNS: tuple[str, ...] = (
    "addon.json",
    "addon.txt",
    ".git",
    ".git/*",
    "*/.git/*",
    ".gitignore",
    ".gitattributes",
    ".gitmodules",
    ".github/*",
    ".svn/*",
    "*/.svn/*",
    ".hg/*",
    ".vscode/*",
    "*/.vscode/*",
    ".idea/*",
    "*/.idea/*",
    "*.psd",
    "*.pdn",
    "*.xcf",
    "*.kra",
    "*.ai",
    "*.blend",
    "*.blend1",
    "*.blend2",
    "*.vmf",
    "*.vmx",
    "*.prt",
    "*.lin",
    "*.qc",
    "*.smd",
    "*.dmx",
    "*.fbx",
    "*.obj",
    "*.bak",
    "*.tmp",
    "*.swp",
    "*.swo",
    "*~",
    "thumbs.db",
    "*/thumbs.db",
    "desktop.ini",
    "*/desktop.ini",
    ".ds_store",
    "*/.ds_store",
    "*.vcproj",
    "*.vcxproj",
    "*.sln",
    "*.rar",
    "*.zip",
    "*.7z",
    "*.gma",
)

# Official Facepunch `AddonWhiteList.h` wildcard patterns.
# Note: In Facepunch's `Bootil::String::Wildcard`, `*` matches any sequence of characters
# INCLUDING `/` inside the final directory segment (e.g., `lua/*.lua` matches `lua/autorun/init.lua`
# and `models/*.vtx` matches `models/weapons/v_pistol.dx90.vtx`).
FACEPUNCH_WHITELIST_PATTERNS: tuple[str, ...] = (
    "lua/*.lua",
    "scenes/*.vcd",
    "particles/*.pcf",
    "resource/fonts/*.ttf",
    "scripts/vehicles/*.txt",
    "resource/localization/*/*.properties",
    "maps/*.bsp",
    "maps/*.nav",
    "maps/*.ain",
    "maps/thumb/*.png",
    "sound/*.wav",
    "sound/*.mp3",
    "sound/*.ogg",
    "materials/*.vmt",
    "materials/*.vtf",
    "materials/*.png",
    "materials/*.jpg",
    "materials/*.jpeg",
    "materials/colorcorrection/*.raw",
    "models/*.mdl",
    "models/*.phy",
    "models/*.ani",
    "models/*.vvd",
    "models/*.vtx",
    "gamemodes/*/*.txt",
    "gamemodes/*/*.fgd",
    "gamemodes/*/logo.png",
    "gamemodes/*/icon24.png",
    "gamemodes/*/gamemode/*.lua",
    "gamemodes/*/entities/effects/*.lua",
    "gamemodes/*/entities/weapons/*.lua",
    "gamemodes/*/entities/entities/*.lua",
    "gamemodes/*/backgrounds/*.png",
    "gamemodes/*/backgrounds/*.jpg",
    "gamemodes/*/backgrounds/*.jpeg",
    "gamemodes/*/content/models/*.mdl",
    "gamemodes/*/content/models/*.phy",
    "gamemodes/*/content/models/*.ani",
    "gamemodes/*/content/models/*.vvd",
    "gamemodes/*/content/models/*.vtx",
    "gamemodes/*/content/materials/*.vmt",
    "gamemodes/*/content/materials/*.vtf",
    "gamemodes/*/content/materials/*.png",
    "gamemodes/*/content/materials/*.jpg",
    "gamemodes/*/content/materials/*.jpeg",
    "gamemodes/*/content/materials/colorcorrection/*.raw",
    "gamemodes/*/content/scenes/*.vcd",
    "gamemodes/*/content/particles/*.pcf",
    "gamemodes/*/content/resource/fonts/*.ttf",
    "gamemodes/*/content/scripts/vehicles/*.txt",
    "gamemodes/*/content/resource/localization/*/*.properties",
    "gamemodes/*/content/maps/*.bsp",
    "gamemodes/*/content/maps/*.nav",
    "gamemodes/*/content/maps/*.ain",
    "gamemodes/*/content/maps/thumb/*.png",
    "gamemodes/*/content/sound/*.wav",
    "gamemodes/*/content/sound/*.mp3",
    "gamemodes/*/content/sound/*.ogg",
    "data_static/*.txt",
    "data_static/*.dat",
    "data_static/*.json",
    "data_static/*.xml",
    "data_static/*.csv",
    "data_static/*.dem",
    "data_static/*.vcd",
    "data_static/*.vmt",
    "data_static/*.vtf",
    "data_static/*.png",
    "data_static/*.jpg",
    "data_static/*.jpeg",
    "data_static/*.mp3",
    "data_static/*.wav",
    "data_static/*.ogg",
    "shaders/fxc/*.vcs",
    "backgrounds/*.png",
    "backgrounds/*.jpg",
    "backgrounds/*.jpeg",
)


def _bootil_pattern_to_regex(pattern: str) -> re.Pattern[str]:
    """Compile a Facepunch `Bootil::String::Wildcard` pattern into a Python regex.

    In `Facepunch/gmad`, `*` matches zero or more characters including `/` and `.`
    except for `gamemodes/*/*.txt` and `gamemodes/*/*.fgd` where the first `*` is the
    gamemode folder name (single segment) and the second `*` is a single filename without `/`.
    """
    if pattern in ("gamemodes/*/*.txt", "gamemodes/*/*.fgd"):
        ext = pattern.rsplit(".", 1)[1]
        return re.compile(rf"^gamemodes/[^/]+/[^/]+\.{re.escape(ext)}$")
    if pattern.startswith("gamemodes/*/") and pattern.count("*") == 1:
        suffix = re.escape(pattern[len("gamemodes/*/") :])
        return re.compile(rf"^gamemodes/[^/]+/{suffix}$")
    if pattern.startswith("gamemodes/*/") and pattern.count("*") == 2:
        # e.g. gamemodes/*/gamemode/*.lua -> first * is single segment, second * can span subdirs
        rest = pattern[len("gamemodes/*/") :]
        before_star, after_star = rest.split("*", 1)
        return re.compile(
            rf"^gamemodes/[^/]+/{re.escape(before_star)}.+{re.escape(after_star)}$"
        )
    if pattern == "resource/localization/*/*.properties":
        return re.compile(r"^resource/localization/[^/]+/[^/]+\.properties$")
    if pattern == "gamemodes/*/content/resource/localization/*/*.properties":
        return re.compile(
            r"^gamemodes/[^/]+/content/resource/localization/[^/]+/[^/]+\.properties$"
        )

    # Standard Bootil wildcard: `*` matches one or more chars across subdirectories
    parts = [re.escape(p) for p in pattern.split("*")]
    return re.compile("^" + ".+".join(parts) + "$")


_COMPILED_WHITELIST: tuple[re.Pattern[str], ...] = tuple(
    _bootil_pattern_to_regex(p) for p in FACEPUNCH_WHITELIST_PATTERNS
)


def normalize_addon_relpath(rel_path: str) -> str:
    """Normalize an addon relative path to forward-slash lowercase (GMAD standard)."""
    cleaned = rel_path.replace("\\", "/").lstrip("/")
    while "//" in cleaned:
        cleaned = cleaned.replace("//", "/")
    return cleaned.lower()


def is_whitelisted(rel_path: str) -> bool:
    """Return True if `rel_path` passes the official Garry's Mod `AddonWhiteList`."""
    norm = normalize_addon_relpath(rel_path)
    if not norm or ".." in norm.split("/"):
        return False
    return any(rx.match(norm) is not None for rx in _COMPILED_WHITELIST)


def matches_ignore_patterns(
    rel_path: str,
    custom_patterns: list[str] | tuple[str, ...] = (),
    include_defaults: bool = True,
) -> bool:
    """Return True if `rel_path` matches default GMod ignore patterns or custom `addon.json` ignores."""
    norm = normalize_addon_relpath(rel_path)
    basename = norm.rsplit("/", 1)[-1]
    segments = norm.split("/")

    # Hidden VCS/editor directories anywhere in tree
    if include_defaults:
        for seg in segments[:-1]:
            if seg in (".git", ".svn", ".hg", ".vscode", ".idea", "__pycache__"):
                return True
        if basename in ("addon.json", "addon.txt", "thumbs.db", "desktop.ini", ".ds_store"):
            return True
        # Root preview icon files (e.g. icon.jpg / icon.png at addon root) are Workshop thumbnails, not GMA assets
        if len(segments) == 1 and basename in ("icon.jpg", "icon.jpeg", "icon.png", "preview.jpg", "preview.png"):
            return True

    patterns: list[str] = []
    if include_defaults:
        patterns.extend(DEFAULT_IGNORE_PATTERNS)
    patterns.extend(custom_patterns)

    for raw_pat in patterns:
        pat = raw_pat.strip().replace("\\", "/").lower()
        if not pat:
            continue
        if fnmatch.fnmatchcase(norm, pat) or fnmatch.fnmatchcase(basename, pat):
            return True
    return False


@dataclass
class ScannedAddonFile:
    """Single file discovered during an addon directory scan."""

    abs_path: Path
    original_rel_path: str
    normalized_rel_path: str
    size: int
    status: str  # "valid" | "ignored" | "invalid"
    reason: str = ""


@dataclass
class AddonScanResult:
    """Complete validation & file classification report for an addon folder."""

    folder: Path
    valid_files: list[ScannedAddonFile] = field(default_factory=list)
    ignored_files: list[ScannedAddonFile] = field(default_factory=list)
    invalid_files: list[ScannedAddonFile] = field(default_factory=list)
    case_warnings: list[str] = field(default_factory=list)
    permission_errors: list[str] = field(default_factory=list)
    duplicate_lowercase_paths: list[str] = field(default_factory=list)
    total_valid_bytes: int = 0
    addon_json_data: dict | None = None

    @property
    def is_packable(self) -> bool:
        return (
            len(self.valid_files) > 0
            and len(self.invalid_files) == 0
            and len(self.duplicate_lowercase_paths) == 0
            and len(self.permission_errors) == 0
        )


def scan_addon_directory(
    folder: Path,
    *,
    custom_ignores: list[str] | None = None,
    auto_filter_defaults: bool = True,
) -> AddonScanResult:
    """Walk `folder`, parse `addon.json` if present, filter ignored files, and validate against whitelist."""
    import json

    folder = folder.resolve()
    result = AddonScanResult(folder=folder)

    if not folder.exists() or not folder.is_dir():
        result.permission_errors.append(f"Directory does not exist or is not accessible: {folder}")
        return result

    merged_ignores: list[str] = list(custom_ignores or [])

    addon_json_path = folder / "addon.json"
    if addon_json_path.is_file():
        try:
            raw_json = json.loads(addon_json_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(raw_json, dict):
                result.addon_json_data = raw_json
                extra_ig = raw_json.get("ignore")
                if isinstance(extra_ig, list):
                    for item in extra_ig:
                        if isinstance(item, str) and item not in merged_ignores:
                            merged_ignores.append(item)
        except (OSError, json.JSONDecodeError) as exc:
            result.permission_errors.append(f"Malformed addon.json: {exc}")

    seen_norm_paths: dict[str, str] = {}

    def _on_walk_error(err: OSError) -> None:
        result.permission_errors.append(str(err))

    for root, dirs, files in os.walk(folder, topdown=True, onerror=_on_walk_error, followlinks=False):
        root_path = Path(root)
        # Prune VCS/IDE hidden folders immediately if auto_filter_defaults is active
        if auto_filter_defaults:
            dirs[:] = [
                d
                for d in sorted(dirs)
                if d.lower() not in (".git", ".svn", ".hg", ".vscode", ".idea", "__pycache__")
            ]
        else:
            dirs.sort()

        for fname in sorted(files):
            fpath = root_path / fname
            try:
                rel_orig = fpath.relative_to(folder).as_posix()
            except ValueError:
                continue

            norm_rel = normalize_addon_relpath(rel_orig)

            # Skip symlinks pointing outside or unreadable files gracefully
            try:
                st = fpath.stat()
                if not os.access(fpath, os.R_OK):
                    result.permission_errors.append(f"Permission denied: {rel_orig}")
                    continue
                fsize = st.st_size
            except OSError as exc:
                result.permission_errors.append(f"{rel_orig}: {exc}")
                continue

            if matches_ignore_patterns(
                rel_orig, custom_patterns=merged_ignores, include_defaults=auto_filter_defaults
            ):
                result.ignored_files.append(
                    ScannedAddonFile(
                        abs_path=fpath,
                        original_rel_path=rel_orig,
                        normalized_rel_path=norm_rel,
                        size=fsize,
                        status="ignored",
                        reason="Filtered by ignore pattern",
                    )
                )
                continue

            if rel_orig != norm_rel:
                result.case_warnings.append(
                    f"Uppercase characters normalized on Linux: '{rel_orig}' -> '{norm_rel}'"
                )

            if norm_rel in seen_norm_paths:
                result.duplicate_lowercase_paths.append(
                    f"Case-insensitive collision on Linux: '{seen_norm_paths[norm_rel]}' vs '{rel_orig}'"
                )
                result.invalid_files.append(
                    ScannedAddonFile(
                        abs_path=fpath,
                        original_rel_path=rel_orig,
                        normalized_rel_path=norm_rel,
                        size=fsize,
                        status="invalid",
                        reason="Duplicate lowercase path collision",
                    )
                )
                continue

            seen_norm_paths[norm_rel] = rel_orig

            if is_whitelisted(norm_rel):
                result.valid_files.append(
                    ScannedAddonFile(
                        abs_path=fpath,
                        original_rel_path=rel_orig,
                        normalized_rel_path=norm_rel,
                        size=fsize,
                        status="valid",
                        reason="Allowed by GMAD whitelist",
                    )
                )
                result.total_valid_bytes += fsize
            else:
                top_dir = norm_rel.split("/", 1)[0] if "/" in norm_rel else "(root)"
                result.invalid_files.append(
                    ScannedAddonFile(
                        abs_path=fpath,
                        original_rel_path=rel_orig,
                        normalized_rel_path=norm_rel,
                        size=fsize,
                        status="invalid",
                        reason=f"Blocked by Garry's Mod whitelist (folder: {top_dir})",
                    )
                )

    return result
