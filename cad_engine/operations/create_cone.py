
import json
import re
import tempfile

from pathlib import Path

from cad_engine.executor.cad_executor import (
    CADExecutor,
)

from cad_engine.schemas.operation import CreateConeOperation

from backend.app.core.environment_check import (
    PROJECT_ROOT,
    OUTPUT_DIR,
)


MACRO_PATH = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "create_cone.FCMacro"
)


class ConeCreationError(RuntimeError):
    """Raised when cone creation fails."""


def create_cone(
    operation: CreateConeOperation,
    executor: CADExecutor | None = None,
    output_name: str = "created_cone.FCStd",
) -> dict:

    if not re.fullmatch(
        r"[A-Za-z0-9_-]+\.FCStd",
        output_name,
        re.IGNORECASE,
    ):
        raise ValueError("Invalid output filename.")

    if not MACRO_PATH.is_file():
        raise FileNotFoundError(
            f"Cone macro not found: {MACRO_PATH}"
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    request_dir = OUTPUT_DIR / "requests"
    request_dir.mkdir(parents=True, exist_ok=True)

    request = {
        "operation": operation.operation,
        "parameters": operation.parameters.model_dump(),
        "output_dir": str(OUTPUT_DIR.resolve()),
        "output_name": output_name,
    }

    request_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            prefix="cad_request_",
            encoding="utf-8",
            dir=request_dir,
            delete=False,
        ) as file:
            json.dump(request, file)
            request_path = Path(file.name)

        cad_executor = executor or CADExecutor()

        report = cad_executor.run_macro(
            MACRO_PATH,
            arguments=[str(request_path)],
        )

        if not report["success"]:
            raise ConeCreationError(
                f"FreeCAD execution failed: {report['stderr']}"
            )

        result_line = next(
            (
                line.split("CAD_RESULT_JSON:", 1)[1]
                for line in report["stdout"].splitlines()
                if "CAD_RESULT_JSON:" in line
            ),
            None,
        )

        if result_line is None:
            raise ConeCreationError(
                "FreeCAD did not return a result."
                f"\nSTDOUT:\n{report['stdout']}"
                f"\nSTDERR:\n{report['stderr']}"
            )

        result = json.loads(result_line)

        if not result.get("success"):
            raise ConeCreationError(
                result.get("error", "Cone creation failed.")
            )

        result["execution_duration_seconds"] = (
            report["duration_seconds"]
        )

        return result

    finally:
        if request_path and request_path.exists():
            request_path.unlink()
