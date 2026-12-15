"""F30-02 and F30-03: a CAD process cannot flood the server with output, and the legacy executor hands it no secrets.

Real child processes (``sys.executable``), no FreeCAD. The output cap is monkeypatched small so the test is fast.
"""

from __future__ import annotations

import os
import stat
import sys
import time
from pathlib import Path

import pytest

import cad_engine.executor.process as process
from cad_engine.executor.process import SubprocessLauncher, cad_process_environment

# 150 MB in 1 MiB writes, then the process idles. Bounded on purpose: against a launcher that keeps everything this costs
# 150 MB, not the machine (an endless writer exhausted memory in the first draft of this test).
FLOOD = (
    "import sys, time\n"
    "for _ in range(150):\n"
    "    sys.stdout.write('x' * 1048576)\n"
    "    sys.stdout.flush()\n"
    "time.sleep(60)\n"
)


def test_a_process_that_floods_its_output_is_stopped_early_and_flagged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(process, "MAX_STREAM_BYTES", 2 * 1024 * 1024, raising=False)
    start = time.perf_counter()
    result = SubprocessLauncher().launch(
        [sys.executable, "-I", "-c", FLOOD],
        env=cad_process_environment(),
        cwd=tmp_path,
        timeout_seconds=6,
    )
    elapsed = time.perf_counter() - start
    assert getattr(result, "output_exceeded", False) is True, (
        "the flood was not flagged"
    )
    assert elapsed < 4, f"the flood ran for {elapsed:.1f} s (the timeout was 6 s)"
    assert len(result.stdout) <= 5000, "unbounded output was kept"


def test_a_quiet_process_is_not_flagged(tmp_path: Path):
    result = SubprocessLauncher().launch(
        [sys.executable, "-I", "-c", "print('hello')"],
        env=cad_process_environment(),
        cwd=tmp_path,
        timeout_seconds=20,
    )
    assert result.returncode == 0 and "hello" in result.stdout
    assert getattr(result, "output_exceeded", False) is False


def test_the_executor_reports_a_flood_as_a_failed_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from cad_engine.executor.primitives import PrimitiveExecutor
    from common.errors import ErrorCode

    monkeypatch.setattr(process, "MAX_STREAM_BYTES", 2 * 1024 * 1024, raising=False)

    class FloodingLauncher(SubprocessLauncher):
        def launch(self, command, *, env, cwd, timeout_seconds):  # noqa: ANN001, ANN201
            return super().launch(
                [sys.executable, "-I", "-c", FLOOD],
                env=env,
                cwd=cwd,
                timeout_seconds=timeout_seconds,
            )

    fake = tmp_path / "freecadcmd"
    fake.write_text("")
    result = PrimitiveExecutor(
        tmp_path / "ws",
        freecad_cmd=fake,
        launcher=FloodingLauncher(),
        timeout_seconds=6,
    ).execute("create_sphere", {"radius": {"value": 5, "unit": "mm"}})
    assert not result.ok and result.error.code == ErrorCode.CAD_PROCESS_FAILED
    assert result.error.details.get("reason") == "output_limit", result.error.details


# ---- F30-03: the legacy executor ----------------------------------------------------------------
SECRET = "legacy-secret-value-123"


@pytest.mark.skipif(
    sys.platform == "win32", reason="uses a shell-script stand-in for FreeCAD"
)
def test_the_legacy_executor_does_not_pass_server_secrets_to_the_cad_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from cad_engine.executor import cad_executor

    monkeypatch.setattr(cad_executor, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setenv("CADSTUDIO_AUTH_SECRET", SECRET)
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    fake = tmp_path / "fakecad"
    fake.write_text(
        f"#!{sys.executable}\nimport os\nprint('ENV:' + ','.join(sorted(os.environ)))\nprint('VALUES:' + '|'.join(os.environ.values()))\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    macro = tmp_path / "m.FCMacro"
    macro.write_text("# nothing")
    report = cad_executor.CADExecutor(freecad_cmd=fake, timeout_seconds=30).run_macro(
        macro
    )
    assert report["success"], report
    assert (
        "CADSTUDIO_AUTH_SECRET" not in report["stdout"]
        and "ANTHROPIC_API_KEY" not in report["stdout"]
    )
    assert SECRET not in report["stdout"]
    assert "PATH" in report["stdout"]


@pytest.mark.skipif(
    sys.platform == "win32", reason="uses a shell-script stand-in for FreeCAD"
)
def test_the_legacy_log_file_does_not_keep_secrets_printed_by_the_cad_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from cad_engine.executor import cad_executor

    monkeypatch.setattr(cad_executor, "OUTPUT_DIR", tmp_path / "out")
    fake = tmp_path / "fakecad"
    fake.write_text(
        f"#!{sys.executable}\nprint('call failed: Authorization: Bearer abc.DEF-123_456 and key sk-live-abcdef1234567890')\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    macro = tmp_path / "m.FCMacro"
    macro.write_text("# nothing")
    report = cad_executor.CADExecutor(freecad_cmd=fake, timeout_seconds=30).run_macro(
        macro
    )
    log = Path(report["log_file"]).read_text()
    assert "abc.DEF-123_456" not in log and "abcdef1234567890" not in log
    assert os.path.exists(report["log_file"])
