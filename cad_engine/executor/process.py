"""Launches FreeCAD with a hard timeout and kills the whole process tree."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from common.logging import get_logger

logger = get_logger(__name__)

MAX_CAPTURE_CHARS = 4000
_SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|authorization)\b(\s*[=:]\s*)\S+"
)


@dataclass(frozen=True)
class LaunchResult:
    """Outcome of one process launch."""

    returncode: int | None
    stdout: str
    stderr: str
    timed_out: bool
    duration_seconds: float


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
    text = _SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    if len(text) > MAX_CAPTURE_CHARS:
        text = "[truncated]..." + text[-MAX_CAPTURE_CHARS:]
    return text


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


class SubprocessLauncher:
    """Real launcher: no shell, own process group, captured and sanitized output."""

    def launch(
        self,
        command: list[str],
        *,
        env: dict[str, str],
        cwd: Path,
        timeout_seconds: float,
    ) -> LaunchResult:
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
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            **popen_kwargs,
        )
        timed_out = False
        try:
            stdout, stderr = proc.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            if not kill_process_tree(proc):
                logger.error("could not kill FreeCAD process %s", proc.pid)
            try:
                stdout, stderr = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                stdout, stderr = "", ""
        return LaunchResult(
            returncode=None if timed_out else proc.returncode,
            stdout=sanitize_output(stdout),
            stderr=sanitize_output(stderr),
            timed_out=timed_out,
            duration_seconds=round(time.perf_counter() - start, 3),
        )
