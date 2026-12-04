"""Asynchronous QProcess Steam Workshop uploader using Garry's Mod's `gmpublish` (`bin/linux64/gmpublish` or `gmpublish_linux`) with automatic `LD_LIBRARY_PATH` repair."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from tuxgma.core.gma import build_gmod_linux_env
from tuxgma.core.icon_utils import process_workshop_icon

_ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
_PUBLISHED_ID_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"UID:\s*(\d{6,20})", re.IGNORECASE),
    re.compile(r"PublishedFileId[:\s=]+(\d{6,20})", re.IGNORECASE),
    re.compile(r"file\s+id[:\s=]+(\d{6,20})", re.IGNORECASE),
    re.compile(r"steamcommunity\.com/sharedfiles/filedetails/\?id=(\d{6,20})", re.IGNORECASE),
)
_PERCENT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")


@dataclass
class WorkshopPublishRequest:
    """Parameters for publishing or updating a Garry's Mod addon (AppID 4000) via `gmpublish`."""

    gma_path: Path
    title: str
    description: str
    changelog: str = ""
    published_file_id: str = ""
    icon_source_path: Path | None = None
    icon_resize_mode: str = "crop"
    gmpublish_bin: Path | None = None
    gmod_root: Path | None = None
    steam_root: Path | None = None


class WorkshopUploader(QObject):
    """Non-blocking Qt `QProcess` controller for Garry's Mod's `gmpublish`."""

    log_emitted = Signal(str, str)  # (level, message)
    progress_changed = Signal(int, str)  # (percent 0..100, status_label)
    upload_finished = Signal(bool, str, str)  # (success, published_file_id, summary)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._proc: QProcess | None = None
        self._staging_dir: Path | None = None
        self._request: WorkshopPublishRequest | None = None
        self._tail_buffer: str = ""
        self._full_output: list[str] = []

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning

    def cancel(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            self.log_emitted.emit("WARN", "Cancelling Workshop upload...")
            self._proc.terminate()
            if not self._proc.waitForFinished(2000):
                self._proc.kill()
        self._cleanup_staging()

    def start_upload(self, req: WorkshopPublishRequest) -> None:
        if self.is_running():
            self.log_emitted.emit("ERROR", "An upload is already in progress.")
            return

        self._request = req
        self._tail_buffer = ""
        self._full_output.clear()

        try:
            self._staging_dir = Path(tempfile.mkdtemp(prefix="tuxgma_upload_"))
            self._launch_gmpublish(req)
        except Exception as exc:
            self._cleanup_staging()
            self.log_emitted.emit("ERROR", f"Upload initialization failed: {exc}")
            self.upload_finished.emit(False, "", str(exc))

    def _prepare_staged_icon(self, req: WorkshopPublishRequest) -> Path | None:
        if req.icon_source_path is None:
            return None
        assert self._staging_dir is not None
        staged_jpg = self._staging_dir / "preview_512.jpg"
        out_path, byte_size, orig_dim = process_workshop_icon(
            req.icon_source_path,
            staged_jpg,
            mode=req.icon_resize_mode,
            output_format="JPEG",
        )
        self.log_emitted.emit(
            "INFO",
            f"Prepared 512x512 baseline 4:2:0 JPEG icon ({byte_size / 1024:.1f} KiB, from {orig_dim[0]}x{orig_dim[1]}).",
        )
        return out_path

    def _launch_gmpublish(self, req: WorkshopPublishRequest) -> None:
        if req.gmpublish_bin is None or not req.gmpublish_bin.is_file():
            raise FileNotFoundError(
                "Garry's Mod's gmpublish binary was not found. Select your Garry's Mod folder in Settings."
            )

        if not os.access(req.gmpublish_bin, os.X_OK):
            try:
                req.gmpublish_bin.chmod(req.gmpublish_bin.stat().st_mode | 0o111)
            except OSError:
                pass

        assert self._staging_dir is not None
        staged_icon = self._prepare_staged_icon(req)
        pfid = req.published_file_id.strip()
        is_update = bool(pfid and pfid != "0")

        if not is_update and staged_icon is None:
            raise ValueError("Creating a new Workshop addon requires a 512x512 icon image.")

        args: list[str] = []
        if is_update:
            args.extend(["update", "-addon", str(req.gma_path), "-id", pfid])
            if staged_icon is not None:
                args.extend(["-icon", str(staged_icon)])
            if req.changelog.strip():
                args.extend(["-changes", req.changelog.strip()])
        else:
            assert staged_icon is not None
            args.extend(["create", "-addon", str(req.gma_path), "-icon", str(staged_icon)])

        # Ensure `steam_appid.txt` exists in working directory so `libsteam_api.so` binds AppID 4000
        (self._staging_dir / "steam_appid.txt").write_text("4000\n", encoding="utf-8")

        effective_gmod_root = req.gmod_root or req.gmpublish_bin.parent.parent
        env_map = build_gmod_linux_env(
            effective_gmod_root,
            steam_root=req.steam_root,
            binary_path=req.gmpublish_bin,
        )
        qenv = QProcessEnvironment()
        for k, v in env_map.items():
            qenv.insert(k, v)

        self.log_emitted.emit("INFO", f"Using {req.gmpublish_bin}")
        self.log_emitted.emit("CMD", f"{req.gmpublish_bin} {' '.join(args)}")
        self.progress_changed.emit(15, "Connecting to running Steam client via gmpublish...")

        proc = QProcess(self)
        proc.setProcessEnvironment(qenv)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.setWorkingDirectory(str(self._staging_dir))
        proc.readyReadStandardOutput.connect(self._on_ready_read)
        proc.errorOccurred.connect(self._on_process_error)
        proc.finished.connect(self._on_process_finished)
        self._proc = proc
        proc.start(str(req.gmpublish_bin), args)

    def _on_ready_read(self) -> None:
        if self._proc is None:
            return
        raw_bytes = bytes(self._proc.readAllStandardOutput())
        if not raw_bytes:
            return
        chunk = _ANSI_ESCAPE_RE.sub("", raw_bytes.decode("utf-8", errors="replace"))
        chunk = chunk.replace("\r\n", "\n").replace("\r", "\n")
        self._full_output.append(chunk)
        self._tail_buffer += chunk

        while "\n" in self._tail_buffer:
            line, self._tail_buffer = self._tail_buffer.split("\n", 1)
            clean_line = line.strip()
            if clean_line:
                self._process_output_line(clean_line)

    def _process_output_line(self, line: str) -> None:
        low = line.lower()
        level = "INFO"
        if "error" in low or "failed" in low or "couldn't" in low:
            level = "ERROR"
        elif "warn" in low:
            level = "WARN"
        elif "success" in low or "done!" in low:
            level = "OK"

        self.log_emitted.emit(level, line)

        pct_match = _PERCENT_RE.search(line)
        if pct_match:
            try:
                pct = int(float(pct_match.group(1)))
                self.progress_changed.emit(max(15, min(95, pct)), line[:80])
            except ValueError:
                pass
        elif "creating" in low or "compressing" in low:
            self.progress_changed.emit(40, line[:80])
        elif "publishing" in low or "uploading" in low or "updating" in low:
            self.progress_changed.emit(70, line[:80])

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
        err_str = self._proc.errorString() if self._proc else str(error)
        self.log_emitted.emit("ERROR", f"gmpublish execution error: {err_str}")

    def _extract_result_id(self, combined_text: str) -> str:
        for rx in _PUBLISHED_ID_PATTERNS:
            m = rx.search(combined_text)
            if m:
                return m.group(1)
        if self._request and self._request.published_file_id.strip().isdigit():
            return self._request.published_file_id.strip()
        return ""

    def _on_process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        if self._tail_buffer.strip():
            self._process_output_line(self._tail_buffer.strip())
            self._tail_buffer = ""

        combined = "".join(self._full_output)
        low = combined.lower()
        resolved_id = self._extract_result_id(combined)

        explicit_fail = (
            exit_status != QProcess.ExitStatus.NormalExit
            or exit_code != 0
            or "error!" in low
            or "failed" in low
            or "couldn't initialize steam" in low
            or "error while loading shared libraries" in low
        )
        explicit_success = (
            "success" in low
            or "done!" in low
            or (exit_code == 0 and not explicit_fail)
        )

        self._cleanup_staging()
        self._proc = None

        if explicit_success and not explicit_fail:
            self.progress_changed.emit(100, "Published to Steam Workshop!")
            msg = (
                f"Published successfully to Steam Workshop (ID: {resolved_id})"
                if resolved_id
                else "Published successfully to Steam Workshop!"
            )
            self.log_emitted.emit("OK", msg)
            self.upload_finished.emit(True, resolved_id, msg)
        else:
            self.progress_changed.emit(0, "Workshop upload failed")
            hint = f"gmpublish exited with code {exit_code}."
            if "steam" in low and ("running" in low or "initialize" in low or "init" in low):
                hint += "\nMake sure your desktop Steam client is open and logged in."
            elif "error while loading shared libraries" in low:
                hint += f"\nShared library missing — check Logs for details."
            elif combined.strip():
                last_lines = "\n".join(combined.strip().splitlines()[-4:])
                hint += f"\n\n{last_lines}"
            self.log_emitted.emit("ERROR", hint)
            self.upload_finished.emit(False, resolved_id, hint)

    def _cleanup_staging(self) -> None:
        if self._staging_dir is not None and self._staging_dir.exists():
            shutil.rmtree(self._staging_dir, ignore_errors=True)
        self._staging_dir = None
