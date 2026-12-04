"""Linux desktop integration helpers (resource resolution, AppImage-safe `xdg-open`, URLs)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def resolve_app_root() -> Path:
    """Return the root directory containing `assets/`, supporting source and PyInstaller/AppImage runs."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent.parent.parent


def clean_host_env() -> dict[str, str]:
    """Return a copy of `os.environ` stripped of AppImage / PyInstaller runtime overrides.

    When running inside a frozen PyInstaller bundle or `.AppImage`, `LD_LIBRARY_PATH`,
    `QT_PLUGIN_PATH`, and `PYTHONHOME` point into `/tmp/.mount_...` or `_MEIPASS`.
    Restoring the host environment prevents `xdg-open`, browsers, file managers, and
    Garry's Mod's `gmpublish` from linking against bundled Qt/GLib libraries.
    """
    env = dict(os.environ)

    # Restore PyInstaller's saved LD_LIBRARY_PATH_ORIG or our AppRun's TUXGMA_HOST_LD_LIBRARY_PATH
    if "TUXGMA_HOST_LD_LIBRARY_PATH" in env:
        orig = env["TUXGMA_HOST_LD_LIBRARY_PATH"]
        if orig:
            env["LD_LIBRARY_PATH"] = orig
        else:
            env.pop("LD_LIBRARY_PATH", None)
    elif "LD_LIBRARY_PATH_ORIG" in env:
        orig = env["LD_LIBRARY_PATH_ORIG"]
        if orig:
            env["LD_LIBRARY_PATH"] = orig
        else:
            env.pop("LD_LIBRARY_PATH", None)
    elif "LD_LIBRARY_PATH" in env:
        meipass = getattr(sys, "_MEIPASS", "")
        parts = [
            p
            for p in env["LD_LIBRARY_PATH"].split(":")
            if p and "/.mount_" not in p and (not meipass or not p.startswith(meipass))
        ]
        if parts:
            env["LD_LIBRARY_PATH"] = ":".join(parts)
        else:
            env.pop("LD_LIBRARY_PATH", None)

    for var in (
        "QT_PLUGIN_PATH",
        "QML2_IMPORT_PATH",
        "PYTHONHOME",
        "PYTHONPATH",
        "PYINSTALLER_RESET_ENVIRONMENT",
    ):
        env.pop(var, None)

    return env


def open_in_file_manager(path: Path) -> bool:
    """Open a folder (or reveal a file's parent folder) in the user's Linux file manager."""
    target = path if path.is_dir() else path.parent
    if not target.exists():
        return False
    xdg = shutil.which("xdg-open")
    if xdg:
        try:
            subprocess.Popen(
                [xdg, str(target)],
                env=clean_host_env(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            pass

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))


def open_local_file(file_path: Path) -> bool:
    """Open a local file with the user's default Linux desktop application."""
    if not file_path.is_file():
        return False
    xdg = shutil.which("xdg-open")
    if xdg:
        try:
            subprocess.Popen(
                [xdg, str(file_path)],
                env=clean_host_env(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            pass

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(file_path)))


def open_external_url(url: str) -> bool:
    """Open an `https://` or `steam://` URL in the host browser / Steam client."""
    xdg = shutil.which("xdg-open")
    if xdg:
        try:
            subprocess.Popen(
                [xdg, url],
                env=clean_host_env(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            pass

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    return QDesktopServices.openUrl(QUrl(url))
