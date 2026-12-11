import os
import shutil
import json
import tempfile

from pathlib import Path
from datetime import datetime

from cad_engine.executor.cad_executor import CADExecutor
from backend.app.core.environment_check import PROJECT_ROOT



MACRO_PATH = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "manage_document.FCMacro"
)


APPEND_POCKET_MACRO = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "append_pocket.FCMacro"
)

APPEND_PAD_MACRO = (
    PROJECT_ROOT
    / "cad_engine"
    / "macros"
    / "append_pad.FCMacro"
)

REQUEST_DIR = PROJECT_ROOT / "output" / "requests"

class DocumentManagerError(RuntimeError):
    """Raised when a document-management operation fails."""


class DocumentManager:
    """Manages existing FreeCAD documents through FreeCADCmd."""

    def __init__(self, executor: CADExecutor | None = None):
        self.executor = executor or CADExecutor()

    def inspect_document(self, document_path: str | Path) -> dict:
        """Open and inspect an existing FCStd document."""

        source_path = Path(document_path).expanduser().resolve()

        if source_path.suffix.lower() != ".fcstd":
            raise ValueError("Only .FCStd documents are supported.")

        if not source_path.is_file():
            raise FileNotFoundError(
                f"FreeCAD document not found: {source_path}"
            )

        if not MACRO_PATH.is_file():
            raise FileNotFoundError(
                f"Document manager macro not found: {MACRO_PATH}"
            )

        request = {
            "operation": "inspect_document",
            "document_path": str(source_path),
        }

        request_path = None

        REQUEST_DIR.mkdir(parents=True, exist_ok=True)

        try:
            # Create temporary JSON request.
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".json",
                prefix="cad_document_request_",
                encoding="utf-8",
                dir=REQUEST_DIR,
                delete=False,
            ) as file:
                json.dump(request, file)
                request_path = Path(file.name)

            # Run FreeCAD in a separate process.
            report = self.executor.run_macro(
                MACRO_PATH,
                arguments=[str(request_path)],
            )

            if not report["success"]:
                raise DocumentManagerError(
                    "FreeCAD execution failed: "
                    + report.get("stderr", "")
                )

            # Extract structured JSON response.
            result_line = next(
                (
                    line.split("CAD_RESULT_JSON:", 1)[1]
                    for line in report["stdout"].splitlines()
                    if "CAD_RESULT_JSON:" in line
                ),
                None,
            )

            if result_line is None:
                raise DocumentManagerError(
                    "FreeCAD did not return document information."
                )

            result = json.loads(result_line)

            if not result.get("success"):
                raise DocumentManagerError(
                    result.get("error", "Document inspection failed.")
                )

            result["execution_duration_seconds"] = (
                report["duration_seconds"]
            )

            return result

        finally:
            if request_path and request_path.exists():
                request_path.unlink()




    def apply_pocket(self, document_path, operation):
        """Append a Pocket to an existing FCStd document.

        A backup is retained. The source document is replaced only
        after FreeCAD successfully creates and validates the Pocket.
        """

        source_path = Path(document_path).expanduser().resolve()

        if source_path.suffix.lower() != ".fcstd":
            raise ValueError("Only .FCStd documents are supported.")

        if not source_path.is_file():
            raise FileNotFoundError(
                f"FreeCAD document not found: {source_path}"
            )

        if not APPEND_POCKET_MACRO.is_file():
            raise FileNotFoundError(
                f"Append Pocket macro not found: {APPEND_POCKET_MACRO}"
            )

        if operation.operation != "create_pocket":
            raise ValueError("Expected a CreatePocketOperation.")

        # Keep staging and backup files in the same directory
        # so os.replace() can perform an atomic replacement.
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        backup_path = source_path.with_name(
            f"{source_path.stem}.backup_{timestamp}.FCStd"
        )

        staging_path = source_path.with_name(
            f"{source_path.stem}.staging_{timestamp}.FCStd"
        )

        request_path = None

        REQUEST_DIR.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Create a backup before attempting any modification.
            shutil.copy2(source_path, backup_path)

            # 2. Prepare the staging path.
            # FreeCAD will create this file when it saves the document.
            request = {
                "operation": "append_pocket",
                "document_path": str(source_path),
                "staging_path": str(staging_path),
                "parameters": operation.parameters.model_dump(),
            }

            # 3. Write temporary request JSON.
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".json",
                prefix="cad_append_pocket_",
                encoding="utf-8",
                dir=REQUEST_DIR,
                delete=False,
            ) as file:
                json.dump(request, file)
                request_path = Path(file.name)

            # 4. Execute FreeCAD macro.
            report = self.executor.run_macro(
                APPEND_POCKET_MACRO,
                arguments=[str(request_path)],
            )

            if not report["success"]:
                raise DocumentManagerError(
                    "FreeCAD execution failed: "
                    + report.get("stderr", "")
                )

            # 5. Extract structured response.
            result_line = next(
                (
                    line.split("CAD_RESULT_JSON:", 1)[1]
                    for line in report["stdout"].splitlines()
                    if "CAD_RESULT_JSON:" in line
                ),
                None,
            )

            if result_line is None:
                raise DocumentManagerError(
                    "FreeCAD did not return an append result."
                )

            result = json.loads(result_line)

            if not result.get("success"):
                raise DocumentManagerError(
                    result.get("error", "Pocket modification failed.")
                )

            # 6. Verify staging document exists and is non-empty.
            if not staging_path.is_file():
                raise DocumentManagerError(
                    "FreeCAD did not create the staging document."
                )

            if staging_path.stat().st_size == 0:
                raise DocumentManagerError(
                    "Staging document is empty."
                )

            # 7. Replace the original only after successful validation.
            os.replace(staging_path, source_path)

            result["document_path"] = str(source_path)
            result["backup_path"] = str(backup_path)
            result["execution_duration_seconds"] = (
                report["duration_seconds"]
            )

            return result

        finally:
            if request_path and request_path.exists():
                request_path.unlink()

            # A failed operation may leave a staging file.
            if staging_path.exists():
                staging_path.unlink()



    def apply_pad(self, document_path, operation):
        """Append a Pad to an existing FCStd document.

        A backup is retained. The source document is replaced only
        after FreeCAD successfully creates and validates the Pad.
        """

        source_path = Path(document_path).expanduser().resolve()

        if source_path.suffix.lower() != ".fcstd":
            raise ValueError("Only .FCStd documents are supported.")

        if not source_path.is_file():
            raise FileNotFoundError(
                f"FreeCAD document not found: {source_path}"
            )

        if not APPEND_PAD_MACRO.is_file():
            raise FileNotFoundError(
                f"Append Pad macro not found: {APPEND_PAD_MACRO}"
            )

        if operation.operation != "append_pad":
            raise ValueError("Expected an AppendPadOperation.")

        # Keep backup and staging in the same directory
        # for atomic replacement using os.replace().
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        backup_path = source_path.with_name(
            f"{source_path.stem}.backup_{timestamp}.FCStd"
        )

        staging_path = source_path.with_name(
            f"{source_path.stem}.staging_{timestamp}.FCStd"
        )

        request_path = None

        REQUEST_DIR.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Create backup.
            shutil.copy2(source_path, backup_path)

            # 2. Prepare the Append Pad request.
            request = {
                "operation": "append_pad",
                "document_path": str(source_path),
                "staging_path": str(staging_path),
                "parameters": operation.parameters.model_dump(),
            }

            # 3. Write temporary JSON request.
            with tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".json",
                prefix="cad_append_pad_",
                encoding="utf-8",
                dir=REQUEST_DIR,
                delete=False,
            ) as file:
                json.dump(request, file)
                request_path = Path(file.name)

            # 4. Execute FreeCAD macro.
            report = self.executor.run_macro(
                APPEND_PAD_MACRO,
                arguments=[str(request_path)],
            )

            if not report["success"]:
                raise DocumentManagerError(
                    "FreeCAD execution failed: "
                    + report.get("stderr", "")
                )

            # 5. Extract structured JSON response.
            result_line = next(
                (
                    line.split("CAD_RESULT_JSON:", 1)[1]
                    for line in report["stdout"].splitlines()
                    if "CAD_RESULT_JSON:" in line
                ),
                None,
            )

            if result_line is None:
                raise DocumentManagerError(
                    "FreeCAD did not return an Append Pad result."
                )

            result = json.loads(result_line)

            if not result.get("success"):
                raise DocumentManagerError(
                    result.get("error", "Pad modification failed.")
                )

            # 6. Verify staging document.
            if not staging_path.is_file():
                raise DocumentManagerError(
                    "FreeCAD did not create the staging document."
                )

            if staging_path.stat().st_size == 0:
                raise DocumentManagerError(
                    "Staging document is empty."
                )

            # 7. Replace original only after successful validation.
            os.replace(staging_path, source_path)

            result["document_path"] = str(source_path)
            result["backup_path"] = str(backup_path)
            result["execution_duration_seconds"] = (
                report["duration_seconds"]
            )

            return result

        finally:
            if request_path and request_path.exists():
                request_path.unlink()

            if staging_path.exists():
                staging_path.unlink()
