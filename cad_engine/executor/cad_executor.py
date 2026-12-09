
from __future__ import annotations

import os
import subprocess
import time

from pathlib import Path
from typing import Any

from backend.app.core.environment_check import (
    find_freecad_cmd,
    PROJECT_ROOT,
    OUTPUT_DIR,
)


class CADExecutionError(Exception):
    """Raised when CAD execution cannot be started."""


class CADExecutor:
    """Execute FreeCAD macros in a separate process."""

    def __init__(
        self,
        freecad_cmd: str | Path | None = None,
        timeout_seconds: int = 120,
    ) -> None:
        self.freecad_cmd = (
            Path(freecad_cmd).expanduser()
            if freecad_cmd
            else find_freecad_cmd()
        )

        self.timeout_seconds = timeout_seconds
        self.logs_dir = OUTPUT_DIR / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)

        if self.freecad_cmd is None:
            raise CADExecutionError(
                "FreeCAD command-line executable was not found."
            )

        if not self.freecad_cmd.is_file():
            raise CADExecutionError(
                f"FreeCAD executable does not exist: {self.freecad_cmd}"
            )

        if timeout_seconds <= 0:
            raise ValueError("Timeout must be greater than zero.")

    def run_macro(
        self,
        macro_path: str | Path,
    ) -> dict[str, Any]:
        """Run a macro and return a structured execution report."""

        macro = Path(macro_path).expanduser().resolve()

        if not macro.is_file():
            raise CADExecutionError(
                f"Macro file does not exist: {macro}"
            )

        if macro.suffix.lower() != ".fcmacro":
            raise CADExecutionError(
                "Expected a FreeCAD .FCMacro file."
            )

        command = [
            str(self.freecad_cmd),
            str(macro),
        ]

        started_at = time.time()
        start = time.perf_counter()

        try:
            result = subprocess.run(
                command,
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                check=False,
                shell=False,
            )

            duration = round(time.perf_counter() - start, 3)

            report = {
                "success": result.returncode == 0,
                "status": (
                    "SUCCESS"
                    if result.returncode == 0
                    else "FAILED"
                ),
                "return_code": result.returncode,
                "macro": str(macro),
                "freecad_executable": str(self.freecad_cmd),
                "duration_seconds": duration,
                "started_at": started_at,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "timed_out": False,
            }

        except subprocess.TimeoutExpired as exc:
            duration = round(time.perf_counter() - start, 3)

            report = {
                "success": False,
                "status": "TIMEOUT",
                "return_code": None,
                "macro": str(macro),
                "freecad_executable": str(self.freecad_cmd),
                "duration_seconds": duration,
                "started_at": started_at,
                "stdout": self._decode_output(exc.stdout),
                "stderr": self._decode_output(exc.stderr),
                "timed_out": True,
                "timeout_seconds": self.timeout_seconds,
            }

        except OSError as exc:
            raise CADExecutionError(
                f"Could not start FreeCAD: {exc}"
            ) from exc

        self._save_log(report)

        return report

    @staticmethod
    def _decode_output(value: str | bytes | None) -> str:
        if value is None:
            return ""

        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")

        return value

    def _save_log(self, report: dict[str, Any]) -> None:
        """Persist execution output for troubleshooting."""

        timestamp = int(report["started_at"])

        log_file = self.logs_dir / f"cad_execution_{timestamp}.log"

        content = (
            f"Status: {report['status']}\n"
            f"Return code: {report['return_code']}\n"
            f"Macro: {report['macro']}\n"
            f"Duration: {report['duration_seconds']} seconds\n"
            f"Timed out: {report['timed_out']}\n\n"
            f"STDOUT:\n{report['stdout']}\n\n"
            f"STDERR:\n{report['stderr']}\n"
        )

        log_file.write_text(content, encoding="utf-8")

        report["log_file"] = str(log_file)
