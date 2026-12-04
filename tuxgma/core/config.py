"""Persistent configuration manager (`~/.config/tuxgma/config.json`)."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CURRENT_CONFIG_VERSION = 2


def get_config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "tuxgma"


def get_config_path() -> Path:
    return get_config_dir() / "config.json"


@dataclass
class AppConfig:
    """User preferences and detected Linux Steam/GMod paths."""

    config_version: int = CURRENT_CONFIG_VERSION
    packer_backend: str = "python"  # "python" | "gmad_linux"
    uploader_backend: str = "gmpublish_linux"  # Always uses GMod's native gmpublish with LD_LIBRARY_PATH fix
    steam_root: str = ""
    extra_library_paths: list[str] = field(default_factory=list)
    gmod_path: str = ""
    last_directory: str = ""
    last_extract_directory: str = ""
    presets_directory: str = ""
    default_author: str = ""
    warn_invalid_whitelist: bool = False
    auto_filter_ignored: bool = True
    icon_resize_mode: str = "crop"  # "crop" | "pad" | "stretch"
    window_width: int = 1100
    window_height: int = 740

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        target = path or get_config_path()
        if not target.is_file():
            cfg = cls()
            cfg.ensure_defaults()
            return cfg
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                cfg = cls()
                cfg.ensure_defaults()
                return cfg

            # Migrate v1 configs that had `uploader_backend = "steamcmd"` saved by default
            loaded_ver = int(raw.get("config_version", 1))
            valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
            filtered: dict[str, Any] = {k: v for k, v in raw.items() if k in valid_keys}
            if loaded_ver < CURRENT_CONFIG_VERSION:
                filtered["config_version"] = CURRENT_CONFIG_VERSION
                filtered["uploader_backend"] = "gmpublish_linux"

            cfg = cls(**filtered)
            cfg.ensure_defaults()
            return cfg
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            cfg = cls()
            cfg.ensure_defaults()
            return cfg

    def ensure_defaults(self) -> None:
        self.config_version = CURRENT_CONFIG_VERSION
        if not self.last_directory:
            self.last_directory = str(Path.home())
        if not self.last_extract_directory:
            self.last_extract_directory = str(Path.home() / "Downloads")
        if not self.presets_directory:
            self.presets_directory = str(get_config_dir() / "presets")
        if self.packer_backend not in ("python", "gmad_linux"):
            self.packer_backend = "python"
        self.uploader_backend = "gmpublish_linux"
        if self.icon_resize_mode not in ("crop", "pad", "stretch"):
            self.icon_resize_mode = "crop"
        self.window_width = max(880, min(3840, int(self.window_width or 1100)))
        self.window_height = max(600, min(2160, int(self.window_height or 740)))

    def save_safe(self, path: Path | None = None) -> Path | None:
        """Save config without raising if the config directory is temporarily read-only."""
        try:
            return self.save(path=path)
        except OSError:
            return None

    def save(self, path: Path | None = None) -> Path:
        target = path or get_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        Path(self.presets_directory).mkdir(parents=True, exist_ok=True)

        payload = json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=".config_", suffix=".tmp", dir=str(target.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_name, target)
        except OSError:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            raise
        return target
