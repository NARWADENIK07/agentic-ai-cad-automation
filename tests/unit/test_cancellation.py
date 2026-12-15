"""F13: cooperative cancellation and the process launcher's reaction to it."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

from cad_engine.executor.process import SubprocessLauncher
from common.cancellation import CancelToken, current_token, use_token

SLEEPER = [
    "-c",
    "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)",
]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return (
            "Z"
            not in Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        )
    except OSError:
        return False


def test_token_reports_cancel_before_timeout_and_is_per_context():
    token = CancelToken(timeout_seconds=0.0)
    assert token.stop_reason() == "timeout"
    token.cancel()
    assert token.stop_reason() == "cancelled"
    assert current_token() is None
    with use_token(token):
        assert current_token() is token
    assert current_token() is None
    assert CancelToken().stop_reason() is None


def test_cancelling_kills_the_launched_process_tree(tmp_path: Path):
    token, pid_file = CancelToken(), tmp_path / "pid"
    threading.Timer(0.5, token.cancel).start()
    with use_token(token):
        start = time.monotonic()
        result = SubprocessLauncher().launch(
            [sys.executable, *SLEEPER, str(pid_file)],
            env=dict(os.environ),
            cwd=tmp_path,
            timeout_seconds=60,
        )
    assert result.cancelled and not result.timed_out and result.returncode is None
    assert time.monotonic() - start < 10
    assert not alive(int(pid_file.read_text()))


def test_a_job_deadline_kills_the_process_as_a_timeout(tmp_path: Path):
    pid_file = tmp_path / "pid"
    with use_token(CancelToken(timeout_seconds=0.5)):
        result = SubprocessLauncher().launch(
            [sys.executable, *SLEEPER, str(pid_file)],
            env=dict(os.environ),
            cwd=tmp_path,
            timeout_seconds=60,
        )
    assert result.timed_out and not result.cancelled
    assert not alive(int(pid_file.read_text()))


def test_a_stopped_token_prevents_the_launch_and_no_token_changes_nothing(
    tmp_path: Path,
):
    token = CancelToken()
    token.cancel()
    marker = tmp_path / "pid"
    with use_token(token):
        result = SubprocessLauncher().launch(
            [sys.executable, *SLEEPER, str(marker)],
            env=dict(os.environ),
            cwd=tmp_path,
            timeout_seconds=60,
        )
    assert result.cancelled and not marker.exists()
    plain = SubprocessLauncher().launch(
        [sys.executable, "-c", "print('ok')"],
        env=dict(os.environ),
        cwd=tmp_path,
        timeout_seconds=30,
    )
    assert (
        plain.returncode == 0 and plain.stdout.strip() == "ok" and not plain.cancelled
    )
