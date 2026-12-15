"""Helpers for the F13 job tests: an adapter whose CAD step is a real, killable child process."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from cad_adapters.mock import MockAdapter
from cad_engine.executor.process import SubprocessLauncher
from common.errors import ErrorCode
from common.results import ResultEnvelope

SLEEPER = "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(120)"


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return Path(f"/proc/{pid}/stat").exists() is not False and not _is_zombie(pid)


def _is_zombie(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except OSError:
        return False


class SlowAdapter(MockAdapter):
    """Every ``execute_operation`` first runs a long-sleeping child through ``SubprocessLauncher``
    (the launcher the FreeCAD executor uses). ``in_cad`` is set while the child runs; ``gate``
    (if given) is awaited before the child is started. ``crash`` raises instead."""

    def __init__(self, work_dir: Path, hang: bool = True) -> None:
        super().__init__()
        self.work_dir, self.hang, self.crash = work_dir, hang, False
        self.in_cad = threading.Event()
        self.pid_file = work_dir / "child.pid"

    @property
    def child_pid(self) -> int:
        deadline = time.monotonic() + 5
        while not self.pid_file.exists() or not self.pid_file.read_text():
            assert time.monotonic() < deadline, "the child process never started"
            time.sleep(0.01)
        return int(self.pid_file.read_text())

    def execute_operation(self, operation: Any) -> ResultEnvelope[dict[str, Any]]:
        if self.crash:
            raise RuntimeError("simulated worker crash")
        if self.hang:
            self.in_cad.set()
            result = SubprocessLauncher().launch(
                [sys.executable, "-c", SLEEPER, str(self.pid_file)],
                env=dict(os.environ),
                cwd=self.work_dir,
                timeout_seconds=120,
            )
            if result.cancelled or result.timed_out:
                code = (
                    ErrorCode.EXECUTION_TIMEOUT
                    if result.timed_out
                    else ErrorCode.EXECUTION_FAILED
                )
                return ResultEnvelope.fail(
                    code, "The CAD process was stopped.", retryable=False
                )
        return super().execute_operation(operation)
