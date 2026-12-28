"""Launches FreeCAD with a hard timeout and kills the whole process tree."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

from common.cancellation import current_token
from common.logging import get_logger, scrub_text

logger = get_logger(__name__)

MAX_CAPTURE_CHARS = 4000
# F30-02: a CAD process that writes more than this to one stream is stopped; only a short tail is ever kept in memory.
MAX_STREAM_BYTES = 64 * 1024 * 1024
_TAIL_BYTES = 64 * 1024
_WAIT_SECONDS = 10  # for the end of a process that was stopped
_READER_SECONDS = 5  # for each of its two streams after that
_POLL_SECONDS = 0.02  # how often a running process is looked at
_SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|authorization)\b(\s*[=:]\s*)\S+"
)


# Variables a CAD process may inherit (F30-01). Everything else, including every secret the server holds (signing
# secret, database URL, provider keys), is dropped. Matching is by exact name or prefix, case-insensitive on Windows.
_ENV_EXACT = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "LANG",
        "LANGUAGE",
        "TMPDIR",
        "TEMP",
        "TMP",
        "TZ",
        "SHELL",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "COMPUTERNAME",
        "NUMBER_OF_PROCESSORS",
    }
)
_ENV_PREFIXES = (
    "LC_",
    "XDG_",
    "QT_",
    "SNAP",
    "FREECAD",
    "FC_",
    "MESA_",
    "LIBGL_",
    "DBUS_SESSION",
    "OMP_",
)


def cad_process_environment(base: dict[str, str] | None = None) -> dict[str, str]:
    """A minimal environment for a CAD process: allowlisted names only, never a secret the server holds."""
    source = os.environ if base is None else base
    keep: dict[str, str] = {}
    for key, value in source.items():
        upper = key.upper()
        if upper in _ENV_EXACT or upper.startswith(_ENV_PREFIXES):
            keep[key] = value
    return keep


@dataclass(frozen=True)
class LaunchResult:
    """Outcome of one process launch."""

    returncode: int | None
    stdout: str
    stderr: str
    timed_out: bool
    duration_seconds: float
    cancelled: bool = False
    output_exceeded: bool = False
    # When the launcher decided to stop it (``time.perf_counter``). A kill can be refused, so it may have run on.
    stopped_at: float | None = None
    # Its number when it was stopped and was still alive after the last wait (D-088, 9a).
    process_left: int | None = None


class StopLaunch(Exception):
    """Raised by ``watch`` to end the process. The launcher fills in ``process_left`` before it goes to the caller."""

    process_left: int | None = None


class ProcessLauncher(Protocol):
    """Anything that can run a command line; tests substitute a fake."""

    def launch(
        self,
        command: list[str],
        *,
        env: dict[str, str],
        cwd: Path,
        timeout_seconds: float,
    ) -> LaunchResult: ...


def sanitize_output(text: str | bytes | None) -> str:
    """Truncate process output and mask secret-looking ``key=value`` pairs."""
    if text is None:
        return ""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    text = scrub_text(
        text
    )  # F30-06: by value first, so "Authorization: Bearer x" keeps no token
    text = _SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    if len(text) > MAX_CAPTURE_CHARS:
        text = "[truncated]..." + text[-MAX_CAPTURE_CHARS:]
    return text


class _BoundedReader(threading.Thread):
    """Drains one pipe, keeping only the last ``_TAIL_BYTES`` and counting what went by (F30-02)."""

    def __init__(self, pipe: IO[bytes]) -> None:
        super().__init__(daemon=True)
        self.pipe, self.tail, self.total = pipe, bytearray(), 0
        self.exceeded = threading.Event()
        self.ended: float | None = None  # when the process closed the pipe

    def run(self) -> None:
        try:
            while chunk := self.pipe.read(65536):
                self.total += len(chunk)
                self.tail += chunk
                if len(self.tail) > 2 * _TAIL_BYTES:
                    del self.tail[:-_TAIL_BYTES]
                if self.total > MAX_STREAM_BYTES:
                    self.exceeded.set()
        except (OSError, ValueError):  # the pipe was closed under us after a kill
            pass
        self.ended = time.perf_counter()

    def text(self) -> str:
        return bytes(self.tail[-_TAIL_BYTES:]).decode("utf-8", errors="replace")


def kill_process_tree(proc: subprocess.Popen[str], attempts: int = 50) -> bool:
    """Kill ``proc`` and all its children (FreeCAD launchers fork).

    A Snap launcher is briefly privileged right after start and refuses signals
    (``PermissionError``); retry for up to ``attempts * 0.1`` s.

    Returns:
        True once the process is gone, False if it could not be killed.
    """
    for _ in range(attempts):
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                )
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            return True
        except PermissionError:
            time.sleep(0.1)
            continue
        try:
            proc.wait(timeout=5)
            return True
        except subprocess.TimeoutExpired:
            continue
    return False


def _process_left(
    proc: subprocess.Popen[str], readers: Iterable[_BoundedReader]
) -> int | None:
    """The number of a stopped process that is still alive, or None. Also told to the job, on its cancel token.

    A stream that is still open belongs to a child of a process that has ended.
    """
    if proc.poll() is not None and not any(r.is_alive() for r in readers):
        return None
    logger.error("FreeCAD process %s was stopped but is still running", proc.pid)
    token = current_token()
    if token is not None:
        token.process_left = proc.pid
    return proc.pid


class SubprocessLauncher:
    """Real launcher: no shell, own process group, captured and sanitized output."""

    def launch(
        self,
        command: list[str],
        *,
        env: dict[str, str],
        cwd: Path,
        timeout_seconds: float,
        watch: Callable[[], float | None] | None = None,
    ) -> LaunchResult:
        """Run ``command``. ``watch`` (batches, F37) is called while it runs.

        It returns when the last step ended (``time.perf_counter``), or None; ``timeout_seconds`` then counts from
        there. If it raises, the process tree is killed and the exception goes to the caller.
        """
        token = current_token()
        if (
            token is not None and (early := token.stop_reason()) is not None
        ):  # stopped before it began
            return LaunchResult(
                None,
                "",
                "",
                timed_out=early == "timeout",
                duration_seconds=0.0,
                cancelled=early == "cancelled",
            )
        popen_kwargs: dict[str, object] = {}
        if sys.platform == "win32":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True
        start = time.perf_counter()
        proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            command,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            **popen_kwargs,
        )
        readers = (_BoundedReader(proc.stdout), _BoundedReader(proc.stderr))  # type: ignore[arg-type]
        for reader in readers:
            reader.start()
        timed_out = cancelled = flooded = False
        stopped_at: float | None = None
        deadline = start + timeout_seconds
        while proc.poll() is None:
            if watch is not None:
                try:
                    progress = watch()
                except BaseException as exc:
                    if not kill_process_tree(proc):
                        logger.error("could not kill FreeCAD process %s", proc.pid)
                    for reader in readers:
                        reader.join(timeout=_READER_SECONDS)
                    left = _process_left(proc, readers)
                    if isinstance(exc, StopLaunch):
                        exc.process_left = left
                    raise
                if progress is not None:
                    deadline = progress + timeout_seconds
                if proc.poll() is not None:
                    # It ended while ``watch`` was busy: what counts is when it ended, not when this was noticed.
                    for reader in readers:
                        reader.join(timeout=5)
                    ended = max(r.ended or time.perf_counter() for r in readers)
                    timed_out = ended > deadline + _POLL_SECONDS
                    break
            reason = token.stop_reason() if token else None
            flooded = any(r.exceeded.is_set() for r in readers)
            if reason is not None or flooded or time.perf_counter() >= deadline:
                # a job timeout counts as a timeout; an explicit cancel is reported separately
                cancelled = reason == "cancelled" and not flooded
                timed_out = not cancelled and not flooded
                stopped_at = time.perf_counter()
                if not kill_process_tree(proc):
                    logger.error("could not kill FreeCAD process %s", proc.pid)
                break
            time.sleep(_POLL_SECONDS)
        try:
            proc.wait(timeout=_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            pass
        for reader in readers:
            reader.join(timeout=_READER_SECONDS)
        flooded = flooded or any(r.exceeded.is_set() for r in readers)
        stopped = timed_out or cancelled or flooded
        return LaunchResult(
            returncode=None if stopped else proc.returncode,
            stdout=sanitize_output(readers[0].text()),
            stderr=sanitize_output(readers[1].text()),
            timed_out=timed_out,
            duration_seconds=round(time.perf_counter() - start, 3),
            cancelled=cancelled,
            output_exceeded=flooded,
            stopped_at=stopped_at,
            process_left=_process_left(proc, readers) if stopped else None,
        )
