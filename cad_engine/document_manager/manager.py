import os
import shutil
import json
import tempfile

from pathlib import Path
from datetime import datetime

from cad_engine.executor.cad_executor import CADExecutor
from backend.app.core.environment_check import PROJECT_ROOT, OUTPUT_DIR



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

def _confine(document_path: str | Path) -> Path:
    """Resolve ``document_path`` (following links) and require it to be inside the output folder (F30-04).

    The legacy routes act on the shared output folder only; a path anywhere else would let a caller open, back up and
    replace a file that is not ours (CLAUDE.md rule 7).
    """
    resolved = Path(document_path).expanduser().resolve()
    root = OUTPUT_DIR.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError("The document must be inside the output folder.")
    return resolved


class DocumentManagerError(RuntimeError):
    """Raised when a document-management operation fails."""


class DocumentManager:
    """Manages existing FreeCAD documents through FreeCADCmd."""

    def __init__(self, executor: CADExecutor | None = None):
        self.executor = executor or CADExecutor()

    def list_documents(self):
        """List generated FCStd and STEP files from the output directory."""

        if not OUTPUT_DIR.is_dir():
            return []

        documents = []

        for file_path in OUTPUT_DIR.iterdir():

            if not file_path.is_file():
                continue

            if file_path.suffix.lower() not in {".fcstd", ".step"}:
                continue

            # Exclude backup and staging files.
            if ".backup_" in file_path.stem:
                continue

            if ".staging_" in file_path.stem:
                continue

            file_stat = file_path.stat()

            documents.append({
                "name": file_path.stem,
                "filename": file_path.name,
                "format": file_path.suffix.lstrip(".").upper(),
                "size_bytes": file_stat.st_size,
                "modified_at": datetime.fromtimestamp(
                    file_stat.st_mtime
                ).astimezone().isoformat(),
            })

        documents.sort(
            key=lambda document: document["filename"].lower()
        )

        return documents

    def inspect_document(self, document_path: str | Path) -> dict:
        """Open and inspect an existing FCStd document."""

        source_path = _confine(document_path)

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
        """Append a Pocket and synchronize FCStd and STEP files."""

        source_path = _confine(document_path)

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

        step_path = source_path.with_suffix(".STEP")

        if not step_path.is_file() or step_path.stat().st_size == 0:
            raise FileNotFoundError(
                f"Existing STEP file not found or empty: {step_path}"
            )

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        backup_path = source_path.with_name(
            f"{source_path.stem}.backup_{timestamp}.FCStd"
        )
        staging_path = source_path.with_name(
            f"{source_path.stem}.staging_{timestamp}.FCStd"
        )

        step_backup_path = step_path.with_name(
            f"{step_path.stem}.backup_{timestamp}.STEP"
        )
        step_staging_path = step_path.with_name(
            f"{step_path.stem}.staging_{timestamp}.STEP"
        )

        request_path = None
        document_replaced = False
        step_replaced = False

        REQUEST_DIR.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Back up both original files.
            shutil.copy2(source_path, backup_path)
            shutil.copy2(step_path, step_backup_path)

            # 2. Prepare the FreeCAD request.
            request = {
                "operation": "append_pocket",
                "document_path": str(source_path),
                "staging_path": str(staging_path),
                "step_staging_path": str(step_staging_path),
                "parameters": operation.parameters.model_dump(),
            }

            # 3. Write request JSON.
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

            # 5. Extract macro result.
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
                    "FreeCAD did not return an Append Pocket result."
                )

            result = json.loads(result_line)

            if not result.get("success"):
                raise DocumentManagerError(
                    result.get("error", "Pocket modification failed.")
                )

            # 6. Validate staged FCStd.
            if (
                not staging_path.is_file()
                or staging_path.stat().st_size == 0
            ):
                raise DocumentManagerError(
                    "Staging FCStd document is missing or empty."
                )

            # 7. Validate staged STEP.
            if (
                not step_staging_path.is_file()
                or step_staging_path.stat().st_size == 0
            ):
                raise DocumentManagerError(
                    "Staging STEP file is missing or empty."
                )

            # 8. Replace both original files.
            os.replace(staging_path, source_path)
            document_replaced = True

            os.replace(step_staging_path, step_path)
            step_replaced = True

            result["document_path"] = str(source_path)
            result["backup_path"] = str(backup_path)
            result["step_path"] = str(step_path)
            result["step_backup_path"] = str(step_backup_path)
            result["execution_duration_seconds"] = (
                report["duration_seconds"]
            )

            return result

        except Exception as exc:
            # Restore original files if either replacement failed.
            if document_replaced or step_replaced:
                try:
                    shutil.copy2(backup_path, source_path)
                    shutil.copy2(step_backup_path, step_path)
                except Exception as rollback_error:
                    raise DocumentManagerError(
                        f"Operation failed: {exc}. "
                        f"Rollback also failed: {rollback_error}. "
                        f"Backups retained at {backup_path} and "
                        f"{step_backup_path}."
                    ) from rollback_error

            raise

        finally:
            if request_path and request_path.exists():
                request_path.unlink()

            for temporary_path in (staging_path, step_staging_path):
                if temporary_path.exists():
                    temporary_path.unlink()


    
    def apply_pad(self, document_path, operation):
        """Append a Pad and synchronize the FCStd and STEP files."""

        source_path = _confine(document_path)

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

        step_path = source_path.with_suffix(".STEP")

        if not step_path.is_file() or step_path.stat().st_size == 0:
            raise FileNotFoundError(
                f"Existing STEP file not found or empty: {step_path}"
            )

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        backup_path = source_path.with_name(
            f"{source_path.stem}.backup_{timestamp}.FCStd"
        )
        staging_path = source_path.with_name(
            f"{source_path.stem}.staging_{timestamp}.FCStd"
        )

        step_backup_path = step_path.with_name(
            f"{step_path.stem}.backup_{timestamp}.STEP"
        )
        step_staging_path = step_path.with_name(
            f"{step_path.stem}.staging_{timestamp}.STEP"
        )

        request_path = None
        document_replaced = False
        step_replaced = False

        REQUEST_DIR.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Back up both original files.
            shutil.copy2(source_path, backup_path)
            shutil.copy2(step_path, step_backup_path)

            # 2. Prepare the FreeCAD request.
            request = {
                "operation": "append_pad",
                "document_path": str(source_path),
                "staging_path": str(staging_path),
                "step_staging_path": str(step_staging_path),
                "parameters": operation.parameters.model_dump(),
            }

            # 3. Write request JSON.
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

            # 5. Extract macro result.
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

            # 6. Validate staged FCStd.
            if not staging_path.is_file() or staging_path.stat().st_size == 0:
                raise DocumentManagerError(
                    "Staging FCStd document is missing or empty."
                )

            # 7. Validate staged STEP.
            if (
                not step_staging_path.is_file()
                or step_staging_path.stat().st_size == 0
            ):
                raise DocumentManagerError(
                    "Staging STEP file is missing or empty."
                )

            # 8. Replace both original files.
            os.replace(staging_path, source_path)
            document_replaced = True

            os.replace(step_staging_path, step_path)
            step_replaced = True

            result["document_path"] = str(source_path)
            result["backup_path"] = str(backup_path)
            result["step_path"] = str(step_path)
            result["step_backup_path"] = str(step_backup_path)
            result["execution_duration_seconds"] = (
                report["duration_seconds"]
            )

            return result

        except Exception as exc:
            # Restore original files if either replacement failed.
            if document_replaced or step_replaced:
                try:
                    shutil.copy2(backup_path, source_path)
                    shutil.copy2(step_backup_path, step_path)
                except Exception as rollback_error:
                    raise DocumentManagerError(
                        f"Operation failed: {exc}. "
                        f"Rollback also failed: {rollback_error}. "
                        f"Backups retained at {backup_path} and "
                        f"{step_backup_path}."
                    ) from rollback_error

            raise

        finally:
            if request_path and request_path.exists():
                request_path.unlink()

            for temporary_path in (staging_path, step_staging_path):
                if temporary_path.exists():
                    temporary_path.unlink()
