
import json
import subprocess
import time

from datetime import datetime
from pathlib import Path
from typing import Any

from cad_engine.executor.process import cad_process_environment
from common.logging import scrub_text
from backend.app.core.environment_check import (
    find_freecad_cmd,
    PROJECT_ROOT,
    OUTPUT_DIR,
)


class CADExecutionError(RuntimeError):
    """Raised when FreeCAD execution fails."""


class CADExecutor:
    """Executes FreeCAD macros in a separate process."""

    def __init__(
        self,
        freecad_cmd: str | Path | None = None,
        timeout_seconds: int = 60,
    ) -> None:
        self.freecad_cmd = (
            Path(freecad_cmd).expanduser().absolute()
            if freecad_cmd
            else find_freecad_cmd()
        )

        self.timeout_seconds = timeout_seconds

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    def run_macro(
        self,
        macro_path: str | Path,
        arguments: list[str] | None = None,
    ) -> dict[str, Any]:

        macro = Path(macro_path).expanduser().resolve()

        if not macro.is_file():
            raise CADExecutionError(
                f"Macro file does not exist: {macro}"
            )

        if macro.suffix.lower() != ".fcmacro":
            raise CADExecutionError(
                "Expected a FreeCAD .FCMacro file."
            )

        if arguments is None:
            arguments = []

        if not all(isinstance(arg, str) for arg in arguments):
            raise TypeError("Macro arguments must be strings.")

        command = [
            str(self.freecad_cmd),
            str(macro),
        ]

        if arguments:
            command.append("--")
            command.extend(arguments)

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
                env=cad_process_environment(),  # F30-03: no server secrets in the child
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

        log_path = self._save_log(report)
        report["log_file"] = str(log_path)

        return report

    @staticmethod
    def _decode_output(output: Any) -> str:
        if output is None:
            return ""

        if isinstance(output, bytes):
            return output.decode("utf-8", errors="replace")

        return str(output)

    @staticmethod
    def _save_log(report: dict[str, Any]) -> Path:
        log_dir = OUTPUT_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        log_path = log_dir / f"cad_execution_{timestamp}.json"

        # F30-03: the report keeps the raw output (the caller parses it); the file on disk keeps it scrubbed
        logged = {k: scrub_text(v) if k in ("stdout", "stderr") and isinstance(v, str) else v for k, v in report.items()}
        log_path.write_text(
            json.dumps(logged, indent=4),
            encoding="utf-8",
        )

        return log_path
