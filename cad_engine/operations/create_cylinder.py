
import json
import re
import tempfile

from pathlib import Path

from cad_engine.executor.cad_executor import (
    CADExecutor,
    CADExecutionError,
)

from cad_engine.schemas.operation import CreateCylinderOperation

from backend.app.core.environment_check import (
    PROJECT_ROOT,
    OUTPUT_DIR,
)


MACRO_PATH = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "create_cylinder.FCMacro"
)


class CylinderCreationError(RuntimeError):
    """Raised when cylinder creation fails."""


def create_cylinder(
    operation: CreateCylinderOperation,
    executor: CADExecutor | None = None,
    output_name: str = "created_cylinder.FCStd",
) -> dict:

    if not re.fullmatch(
        r"[A-Za-z0-9_-]+\.FCStd",
        output_name,
        re.IGNORECASE,
    ):
        raise ValueError("Invalid output filename.")

    if not MACRO_PATH.is_file():
        raise FileNotFoundError(
            f"Cylinder macro not found: {MACRO_PATH}"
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
            raise CylinderCreationError(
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
            raise CylinderCreationError(
                "FreeCAD did not return a result."
            )

        result = json.loads(result_line)

        if not result.get("success"):
            raise CylinderCreationError(
                result.get("error", "Cylinder creation failed.")
            )

        result["execution_duration_seconds"] = (
            report["duration_seconds"]
        )

        return result

    finally:
        if request_path and request_path.exists():
            request_path.unlink()
