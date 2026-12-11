
from __future__ import annotations

import json
import re
import tempfile

from pathlib import Path
from typing import Any

from cad_engine.executor.cad_executor import CADExecutor
from cad_engine.schemas.operation import CreateBoxOperation
from backend.app.core.environment_check import (
    PROJECT_ROOT,
    OUTPUT_DIR,
)


MACRO_PATH = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "create_box.FCMacro"
)


class BoxCreationError(Exception):
    """Raised when box creation fails."""


def create_box(
    operation: CreateBoxOperation,
    executor: CADExecutor | None = None,
    output_name: str = "created_box.FCStd",
) -> dict[str, Any]:
    """Create a validated parametric box using FreeCAD."""

    if not re.fullmatch(
        r"[A-Za-z0-9_-]+\.FCStd",
        output_name,
        flags=re.IGNORECASE,
    ):
        raise ValueError(
            "Output name must be a simple .FCStd filename."
        )

    if not MACRO_PATH.is_file():
        raise BoxCreationError(
            f"FreeCAD macro not found: {MACRO_PATH}"
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    request_dir = OUTPUT_DIR / "requests"
    request_dir.mkdir(parents=True, exist_ok=True)

    params = operation.parameters

    request = {
        "operation": "create_box",
        "parameters": {
            "length": params.length,
            "width": params.width,
            "height": params.height,
        },
        "output_dir": str(OUTPUT_DIR.resolve()),
        "output_name": output_name,
    }

    # Store the request outside the generated model directory.
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".json",
        prefix="cad_request_",
        encoding="utf-8",
        dir=request_dir,
        delete=False,
    ) as request_file:
        json.dump(request, request_file)
        request_path = Path(request_file.name)

    try:
        cad_executor = executor or CADExecutor()

        report = cad_executor.run_macro(
            MACRO_PATH,
            arguments=[str(request_path)],
        )

    finally:
        request_path.unlink(missing_ok=True)

    if not report["success"]:
        raise BoxCreationError(
            "FreeCAD execution failed. "
            f"Check log: {report.get('log_file')}"
        )

    marker = "CAD_RESULT_JSON:"

    result_line = next(
        (
            line.split(marker, 1)[1]
            for line in report["stdout"].splitlines()
            if marker in line
        ),
        None,
    )

    if result_line is None:
        raise BoxCreationError(
            "FreeCAD did not return a CAD result."
        )

    try:
        result = json.loads(result_line)
    except json.JSONDecodeError as exc:
        raise BoxCreationError(
            "FreeCAD returned invalid result JSON."
        ) from exc

    if not result.get("success"):
        raise BoxCreationError(
            result.get("error", "Unknown CAD error.")
        )

    result["execution"] = {
        "duration_seconds": report["duration_seconds"],
        "log_file": report.get("log_file"),
    }

    return result
