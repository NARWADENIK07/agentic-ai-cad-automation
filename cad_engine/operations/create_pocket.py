
import json
import re
import tempfile

from pathlib import Path

from cad_engine.executor.cad_executor import (
    CADExecutor,
    CADExecutionError,
)

from cad_engine.schemas.operation import CreatePocketOperation

from backend.app.core.environment_check import (
    PROJECT_ROOT,
    OUTPUT_DIR,
)


MACRO_PATH = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "create_pocket.FCMacro"
)


class PocketCreationError(RuntimeError):
    """Raised when Pocket creation fails."""


def create_pocket(
    operation: CreatePocketOperation,
    executor: CADExecutor | None = None,
    output_name: str = "created_pocket.FCStd",
) -> dict:

    # 1. Validate output filename
    if not re.fullmatch(
        r"[A-Za-z0-9_-]+\.FCStd",
        output_name,
        re.IGNORECASE,
    ):
        raise ValueError("Invalid output filename.")

    # 2. Check macro availability
    if not MACRO_PATH.is_file():
        raise FileNotFoundError(
            f"Pocket macro not found: {MACRO_PATH}"
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    request_dir = OUTPUT_DIR / "requests"
    request_dir.mkdir(parents=True, exist_ok=True)

    # 3. Prepare request
    request = {
        "operation": operation.operation,
        "parameters": operation.parameters.model_dump(),
        "output_dir": str(OUTPUT_DIR.resolve()),
        "output_name": output_name,
    }

    request_path = None

    try:
        # 4. Write temporary JSON request
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".json",
            prefix="cad_pocket_request_",
            encoding="utf-8",
            dir=request_dir,
            delete=False,
        ) as file:
            json.dump(request, file)
            request_path = Path(file.name)

        # 5. Execute FreeCAD macro
        cad_executor = executor or CADExecutor()

        report = cad_executor.run_macro(
            MACRO_PATH,
            arguments=[str(request_path)],
        )

        if not report["success"]:
            raise PocketCreationError(
                "FreeCAD execution failed: "
                + report.get("stderr", "")
            )

        # 6. Extract structured result
        result_line = next(
            (
                line.split("CAD_RESULT_JSON:", 1)[1]
                for line in report["stdout"].splitlines()
                if "CAD_RESULT_JSON:" in line
            ),
            None,
        )

        if result_line is None:
            raise PocketCreationError(
                "FreeCAD did not return a result."
            )

        result = json.loads(result_line)

        if not result.get("success"):
            raise PocketCreationError(
                result.get("error", "Pocket creation failed.")
            )

        # 7. Include execution duration
        result["execution_duration_seconds"] = (
            report["duration_seconds"]
        )

        return result

    finally:
        # 8. Clean up temporary request file
        if request_path and request_path.exists():
            request_path.unlink()
