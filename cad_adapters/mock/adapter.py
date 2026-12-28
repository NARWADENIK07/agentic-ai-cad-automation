"""Deterministic in-memory adapter for agent and API tests (F07).

No CAD, no files, no clock-dependent output. It records every operation and can
inject failures and timeouts:

    mock = MockAdapter()
    mock.inject_failure("add_pad", ErrorCode.EXECUTION_FAILED, times=1)
    mock.inject_timeout("create_box")
    mock.recorded            # list[OperationRequest], in call order
    mock.documents           # {name: {"operations": [...]}}
    mock.clear_injections()

Parameters are validated with the same pure-pydantic schemas the real executor
uses, so an invalid request fails the same way. Results are plausible shapes, not
geometry: the mock never claims a real validation.
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from cad_adapters.base.models import (
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
    Support,
)
from cad_adapters.mock import assembly as mock_assembly
from cad_adapters.mock import drawing as mock_drawing
from cad_engine.executor.primitives import (
    MODELING_OPERATIONS,
    PRIMITIVE_OPERATIONS,
    _header_ok,
)
from cad_engine.schemas.assembly import (
    ASSEMBLY_OPERATIONS,
    ASSEMBLY_READ_ONLY,
    JOINT_TYPES,
    normalize_assembly_params,
)
from cad_engine.schemas.drawing import (
    DRAWING_EXPORT_FORMATS,
    DRAWING_OPERATIONS,
    DRAWING_READ_ONLY,
    normalize_drawing_params,
)
from engineering.assembly_engine import assess_interference
from cad_engine.schemas.features import normalize_params
from cad_engine.validators.operation_validator import validate_operation
from engineering.drawing_engine import (
    dxf_center_mark_warning,
    dxf_omission_warning,
    dxf_projection_warning,
    dxf_title_block_warning,
    dxf_hidden_edges_warning,
    dxf_view_graphics_warning,
)
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.results import Diagnostics, ResultEnvelope
from common.units import parse_quantity

ADAPTER_ID = "mock"
ADAPTER_VERSION = "0.1.0"
ALL_OPERATIONS = (
    PRIMITIVE_OPERATIONS
    + tuple(MODELING_OPERATIONS)
    + ASSEMBLY_OPERATIONS
    + DRAWING_OPERATIONS
)


class _Injection:
    def __init__(self, code: ErrorCode, message: str, times: int | None) -> None:
        self.code = code
        self.message = message
        self.times = times  # None = every call


class MockAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION

    def __init__(
        self,
        operations: dict[str, Support] | None = None,
        cad_version: str = "mock-1.0",
        export_formats: list[str] | None = None,
        import_formats: list[str] | None = None,
        adapter_id: str = ADAPTER_ID,
        simulated: bool = True,
        writes_files: bool = False,
    ) -> None:
        # ``simulated`` adapters are never proposed as alternatives by routing.
        # Routing tests pass ``simulated=False`` to stand in for a real CAD.
        self.simulated = simulated
        # F33: write exported drawings and documents under ``workspace_root`` (still no CAD geometry).
        self.writes_files = writes_files
        self._root: Path | None = None
        self.adapter_id = adapter_id
        self.cad_version = cad_version
        self._operations: dict[str, Support] = operations or {
            **{name: "native" for name in ALL_OPERATIONS},
            "validate_document": "native",
            "export_document": "native",
            "save_document": "unsupported",
        }
        self._export_formats = (
            export_formats if export_formats is not None else ["MOCK"]
        )
        self._import_formats = import_formats if import_formats is not None else []
        self._connected = False
        self._injections: dict[str, _Injection] = {}
        self._results: dict[str, ResultEnvelope[dict[str, Any]]] = {}
        self.recorded: list[OperationRequest] = []
        self.documents: dict[str, dict[str, Any]] = {}
        # F21: scripted C15 inspections per document, and how ``modify_parameter`` changes them.
        # ``modify_effect(source_inspection, params)`` returns the target's inspection or raises CADError.
        self.inspections: dict[str, dict[str, Any]] = {}
        self.modify_effect: (
            Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None
        ) = None
        # F23: simulated assemblies per document name, and the solver code every solve reports (0 = solved).
        self.assemblies: dict[str, dict[str, Any]] = {}
        # F24: simulated drawings per document name (built from scripted inspections).
        self.drawings: dict[str, dict[str, Any]] = {}
        self.solver_code = 0

    # ------------------------------------------------------- injection
    def inject_failure(
        self,
        operation: str,
        code: ErrorCode = ErrorCode.EXECUTION_FAILED,
        message: str = "Injected failure.",
        times: int | None = None,
    ) -> None:
        """Make ``operation`` fail with ``code`` (``times`` calls, or always)."""
        self._injections[operation] = _Injection(code, message, times)

    def inject_timeout(self, operation: str, times: int | None = None) -> None:
        self.inject_failure(
            operation, ErrorCode.EXECUTION_TIMEOUT, "The operation timed out.", times
        )

    def clear_injections(self) -> None:
        self._injections.clear()

    # ---------------------------------------------------------- helpers
    @staticmethod
    def _diag(op_id: str | None = None) -> Diagnostics:
        return Diagnostics(operation_id=op_id, adapter_id=ADAPTER_ID, duration_ms=0)

    def _not_connected(self) -> ResultEnvelope[Any]:
        return ResultEnvelope.fail(
            ErrorCode.SESSION_UNAVAILABLE,
            "The adapter is not connected. Call connect first.",
            diagnostics=self._diag(),
        )

    def _take_injection(self, operation: str) -> _Injection | None:
        injection = self._injections.get(operation)
        if injection is None:
            return None
        if injection.times is not None:
            injection.times -= 1
            if injection.times <= 0:
                del self._injections[operation]
        return injection

    @staticmethod
    def _check_params(operation: str, params: dict[str, Any]) -> None:
        try:
            if operation in ASSEMBLY_OPERATIONS:
                normalize_assembly_params(operation, params)
            elif operation in DRAWING_OPERATIONS:
                normalize_drawing_params(operation, params)
            elif operation in MODELING_OPERATIONS:
                normalize_params(operation, params)
            else:
                in_mm = {
                    k: parse_quantity(v, name=k).to_mm(allow_negative=False)
                    for k, v in params.items()
                }
                validate_operation({"operation": operation, "parameters": in_mm})
        except ValidationError as exc:
            missing = any(e["type"] == "missing" for e in exc.errors())
            raise CADError(
                ErrorCode.MISSING_REQUIRED_PARAMETER
                if missing
                else ErrorCode.INVALID_PARAMETERS,
                "Parameters failed validation.",
            ) from exc

    # --------------------------------------------------------- contract
    def connect(self, config: AdapterConfig) -> ResultEnvelope[dict[str, Any]]:
        self._connected = True
        self._root = Path(config.workspace_root)
        return ResultEnvelope.ok_result(
            {"connected": True, "cad_version": self.cad_version},
            diagnostics=self._diag(),
        )

    def disconnect(self) -> ResultEnvelope[dict[str, Any]]:
        self._connected = False
        return ResultEnvelope.ok_result({"connected": False}, diagnostics=self._diag())

    def health_check(self) -> ResultEnvelope[dict[str, Any]]:
        if not self._connected:
            return self._not_connected()
        return ResultEnvelope.ok_result(
            {"healthy": True, "cad_version": self.cad_version}, diagnostics=self._diag()
        )

    def get_capabilities(self) -> ResultEnvelope[CapabilityReport]:
        if not self._connected:
            return self._not_connected()
        report = CapabilityReport(
            adapter_id=self.adapter_id,
            adapter_version=ADAPTER_VERSION,
            cad_version=self.cad_version,
            operations=dict(self._operations),
            features={
                "simulated": True,
                "assembly": True,
                "batched_runtime": False,
                "assembly_joints": list(JOINT_TYPES),
                "drawing": True,
                # D-048 (C8): same keys and values as the FreeCAD adapter (see test_drawing_adapters).
                "drawing_hidden_lines": True,
                "drawing_sections": True,
                "drawing_details": True,
                "drawing_dxf": True,  # same omissions as TechDraw (D-048 addendum 1)
            },
            reasons={
                op: "The mock adapter does not implement this operation."
                for op, level in self._operations.items()
                if level in ("limited", "unsupported")
            },
            formats={
                "export": list(self._export_formats),
                "import": list(self._import_formats),
                "drawing_export": list(DRAWING_EXPORT_FORMATS),
            },
        )
        return ResultEnvelope.ok_result(report, diagnostics=self._diag())

    def import_document(self, name: str, file: Path) -> ResultEnvelope[dict[str, Any]]:
        """Register a document by name (the file is only checked to exist; the mock reads no geometry)."""
        if not self._connected:
            return self._not_connected()
        if not Path(file).is_file():
            return ResultEnvelope.fail(
                ErrorCode.INVALID_PARAMETERS,
                "The file does not exist.",
                diagnostics=self._diag(),
            )
        if name in self.documents:
            return ResultEnvelope.fail(
                ErrorCode.CONFLICT,
                "Document already exists; it is never overwritten.",
                diagnostics=self._diag(),
            )
        self.documents[name] = {
            "operations": ["imported"],
            "file": Path(file).as_posix(),
        }
        if self.writes_files and zipfile.is_zipfile(file):  # a drawing it wrote itself
            with zipfile.ZipFile(file) as archive:
                if "drawing.json" in archive.namelist():
                    self.drawings[name] = json.loads(archive.read("drawing.json"))
        return ResultEnvelope.ok_result({"document": name}, diagnostics=self._diag())

    def import_geometry(
        self, name: str, file: Path, source_format: str
    ) -> ResultEnvelope[dict[str, Any]]:
        """History-free document from a STEP or IGES file (F22). Only formats in ``import_formats`` work.

        The mock reads no geometry: it checks the header, registers ``name`` and answers with an
        inspection that says ``feature_history: none`` and ``recognized.status: not_run``.
        """
        if not self._connected:
            return self._not_connected()
        fmt = source_format.upper()
        if fmt not in self._import_formats:
            return ResultEnvelope.fail(
                ErrorCode.IMPORT_FAILED,
                f"Import of {source_format} is not supported by this adapter.",
                details={
                    "reason": "unsupported_format",
                    "supported": list(self._import_formats),
                },
                diagnostics=self._diag(),
            )
        path = Path(file)
        if not path.is_file() or path.stat().st_size == 0 or not _header_ok(fmt, path):
            return ResultEnvelope.fail(
                ErrorCode.IMPORT_FAILED,
                f"The file is not a valid {fmt} file.",
                details={
                    "reason": "empty"
                    if path.is_file() and path.stat().st_size == 0
                    else "unreadable",
                    "format": fmt,
                },
                diagnostics=self._diag(),
            )
        if name in self.documents:
            return ResultEnvelope.fail(
                ErrorCode.CONFLICT,
                "Document already exists; it is never overwritten.",
                diagnostics=self._diag(),
            )
        self.documents[name] = {
            "operations": ["imported_geometry"],
            "file": path.as_posix(),
        }
        self.inspections.setdefault(
            name,
            {
                "body": {
                    "id": "ImportedShape",
                    "tip": None,
                    "solid_count": 1,
                    "volume_mm3": 0.0,
                    "bounding_box_mm": None,
                    "holes": [],
                },
                "features": [],
                "provenance": {
                    "feature_history": "none",
                    "imported": True,
                    "source_format": fmt,
                    "source_sha256": "",
                },
                "recognized": {
                    "status": "not_run",
                    "method": "geometry_v0",
                    "features": [],
                    "faces_total": 0,
                    "unrecognized": {"face_count": 0, "by_surface": {}, "reasons": []},
                    "note": "The mock adapter reads no geometry.",
                },
            },
        )
        return ResultEnvelope.ok_result(
            {
                "operation": "import_geometry",
                "document": name,
                "feature_history": "none",
                "source_format": fmt,
                "validation": self._validation(),
            },
            diagnostics=self._diag(),
        )

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        if not self._connected:
            return self._not_connected()
        op_id = operation.operation_id or new_id(IdPrefix.OPERATION)
        diagnostics = self._diag(op_id)
        if operation.operation_id and operation.operation_id in self._results:
            return self._results[
                operation.operation_id
            ]  # same id: stored result, nothing new
        self.recorded.append(operation)
        if operation.operation not in ALL_OPERATIONS:
            return ResultEnvelope.fail(
                ErrorCode.UNKNOWN_OPERATION,
                "Operation is not registered.",
                diagnostics=diagnostics,
            )
        if self._operations.get(operation.operation, "unsupported") == "unsupported":
            return ResultEnvelope.fail(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                f"The mock adapter does not support '{operation.operation}'.",
                diagnostics=diagnostics,
            )
        injection = self._take_injection(operation.operation)
        if injection is not None:
            return ResultEnvelope.fail(
                injection.code, injection.message, diagnostics=diagnostics
            )
        try:
            self._check_params(operation.operation, operation.params)
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=diagnostics)

        if operation.operation in ASSEMBLY_OPERATIONS:
            result = self._assembly_operation(operation, diagnostics)
            if operation.operation_id and result.ok:
                self._results[operation.operation_id] = result
            return result
        if operation.operation in DRAWING_OPERATIONS:
            result = self._drawing_operation(operation, diagnostics)
            if operation.operation_id and result.ok:
                self._results[operation.operation_id] = result
            return result
        read_only = operation.operation == "inspect_document"
        source = operation.source.name if operation.source else None
        if source is not None and source not in self.documents:
            return ResultEnvelope.fail(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The source document does not exist.",
                diagnostics=diagnostics,
            )
        if (
            source is None
            and operation.operation in MODELING_OPERATIONS
            and operation.operation != "create_sketch"
        ):
            return ResultEnvelope.fail(
                ErrorCode.MISSING_REQUIRED_PARAMETER,
                "This operation needs a source document.",
                diagnostics=diagnostics,
            )
        if read_only:
            result = ResultEnvelope.ok_result(
                self._inspection(source or ""), diagnostics=diagnostics
            )
        else:
            name = operation.target_name or op_id
            if name in self.documents:
                return ResultEnvelope.fail(
                    ErrorCode.CONFLICT,
                    "Document already exists; it is never overwritten.",
                    diagnostics=diagnostics,
                )
            history = list(self.documents[source]["operations"]) if source else []
            history.append(operation.operation)
            if (
                operation.operation == "modify_parameter"
                and self.modify_effect
                and source in self.inspections
            ):
                try:
                    self.inspections[name] = self.modify_effect(
                        self.inspections[source], operation.params
                    )
                except CADError as exc:
                    return ResultEnvelope.from_error(exc, diagnostics=diagnostics)
            self.documents[name] = {"operations": history}
            result = ResultEnvelope.ok_result(
                {
                    "operation": operation.operation,
                    "document": name,
                    "validation": self._validation(),
                },
                diagnostics=diagnostics,
            )
        if operation.operation_id:
            self._results[operation.operation_id] = result
        return result

    def _assembly_operation(
        self, operation: OperationRequest, diagnostics: Diagnostics
    ) -> ResultEnvelope[dict[str, Any]]:
        """Simulated F23 operations. A failed validation is ``GEOMETRY_VALIDATION_FAILED`` and creates no document."""
        name = operation.operation
        source = operation.source.name if operation.source else None
        if name != "create_assembly" and (
            source is None or source not in self.assemblies
        ):
            code = (
                ErrorCode.MISSING_REQUIRED_PARAMETER
                if source is None
                else ErrorCode.DOCUMENT_NOT_FOUND
            )
            return ResultEnvelope.fail(
                code,
                "This operation needs an existing assembly document.",
                diagnostics=diagnostics,
            )
        read_only = name in ASSEMBLY_READ_ONLY
        target = (
            operation.target_name
            or operation.operation_id
            or new_id(IdPrefix.OPERATION)
        )
        if not read_only and target in self.documents:
            return ResultEnvelope.fail(
                ErrorCode.CONFLICT,
                "Document already exists; it is never overwritten.",
                diagnostics=diagnostics,
            )
        try:
            data, state = mock_assembly.run(
                name,
                normalize_assembly_params(name, operation.params),
                self.assemblies.get(source) if source else None,
                self.inspections,
                set(self.documents),
                self.solver_code,
            )
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=diagnostics)
        if name == "check_interference":
            floor = float(operation.params.get("volume_floor_mm3", 1.0))
            data = {**data, **assess_interference(data, 1e-4, floor)}
        report = data.get("validation")
        if not read_only and report and report["status"] != "pass":
            return ResultEnvelope.fail(
                ErrorCode.GEOMETRY_VALIDATION_FAILED,
                "The geometry did not pass validation.",
                details={"validation": report},
                diagnostics=diagnostics,
            )
        if not read_only and state is not None:
            history = list(self.documents[source]["operations"]) if source else []
            self.documents[target] = {"operations": [*history, name]}
            self.assemblies[target] = state
            data = {**data, "operation": name, "document": target}
        return ResultEnvelope.ok_result(data, diagnostics=diagnostics)

    def _drawing_operation(
        self, operation: OperationRequest, diagnostics: Diagnostics
    ) -> ResultEnvelope[dict[str, Any]]:
        """Simulated F24 operations; a failed check is ``GEOMETRY_VALIDATION_FAILED`` and creates no document."""
        name = operation.operation
        source = operation.source.name if operation.source else None
        # ``inspect_shape`` reads a part; the other operations with a source read a drawing.
        known = self.documents if name == "inspect_shape" else self.drawings
        if name != "create_drawing" and (source is None or source not in known):
            code = (
                ErrorCode.MISSING_REQUIRED_PARAMETER
                if source is None
                else ErrorCode.DOCUMENT_NOT_FOUND
            )
            return ResultEnvelope.fail(
                code,
                "This operation needs an existing source document.",
                diagnostics=diagnostics,
            )
        read_only = name in DRAWING_READ_ONLY
        target = (
            operation.target_name
            or operation.operation_id
            or new_id(IdPrefix.OPERATION)
        )
        if not read_only and target in self.documents:
            return ResultEnvelope.fail(
                ErrorCode.CONFLICT,
                "Document already exists; it is never overwritten.",
                diagnostics=diagnostics,
            )
        try:
            if name == "inspect_shape":
                normalize_drawing_params(name, operation.params)
                data = mock_drawing.inspect_shape(self.inspections.get(source or ""))
                return ResultEnvelope.ok_result(data, diagnostics=diagnostics)
            data, state = mock_drawing.run(
                name,
                normalize_drawing_params(name, operation.params),
                self.drawings.get(source) if source else None,
                self.inspections,
                set(self.documents),
            )
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=diagnostics)
        if not read_only and state is not None:
            history = list(self.documents[source]["operations"]) if source else []
            self.documents[target] = {"operations": [*history, name]}
            self.drawings[target] = state
            data = {**data, "operation": name, "document": target}
        payload = data.pop("payload", None)
        if payload is not None and self.writes_files:
            data["file"] = self._write(
                f"{operation.params['name']}.{data['format'].lower()}", payload
            )
        warnings = []
        if hole_warning := data.pop("hole_warning", None):
            warnings.append(hole_warning)
        if "dxf_title_block" in data.get("report", {}):
            warnings.append(dxf_title_block_warning())
        if "dxf_projection" in data.get("report", {}):
            warnings.append(dxf_projection_warning(data["report"]["projection"]))
        omitted = (
            data.get("report", {}).get("dxf_omitted")
            if data.get("format") == "DXF"
            else None
        )
        if omitted:
            warnings.append(dxf_omission_warning(omitted))
        unmarked = data.get("report", {}).get("dxf_omitted_center_marks")
        if unmarked:
            warnings.append(dxf_center_mark_warning(unmarked))
        undrawn = data.get("report", {}).get("dxf_omitted_view_graphics")
        if undrawn:
            warnings.append(dxf_view_graphics_warning(undrawn))
        solid = data.get("report", {}).get("dxf_solid_hidden_edges")
        if solid:
            warnings.append(dxf_hidden_edges_warning(solid))
        return ResultEnvelope.ok_result(
            data, warnings=warnings, diagnostics=diagnostics
        )

    def _write(self, name: str, data: bytes) -> str:
        assert self._root is not None
        folder = self._root / "exports"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        return (folder / name).as_posix()

    @staticmethod
    def _validation() -> dict[str, Any]:
        return {
            "status": "pass",
            "checks": [
                {
                    "id": "mock_recorded",
                    "type": "mock",
                    "status": "pass",
                    "message": "Simulated; no geometry was built.",
                }
            ],
        }

    def _inspection(self, name: str) -> dict[str, Any]:
        if name in self.inspections:
            return {
                **self.inspections[name],
                "document": name,
                "validation": self._validation(),
            }
        return {
            "document": name,
            "features": [
                {"id": f"f{i}", "type": op, "state": "valid"}
                for i, op in enumerate(self.documents[name]["operations"])
            ],
            "validation": self._validation(),
        }

    def inspect_document(self, document: DocumentRef) -> ResultEnvelope[dict[str, Any]]:
        if not self._connected:
            return self._not_connected()
        if document.name not in self.documents:
            return ResultEnvelope.fail(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The document does not exist.",
                diagnostics=self._diag(),
            )
        return ResultEnvelope.ok_result(
            self._inspection(document.name), diagnostics=self._diag()
        )

    def validate_document(
        self, document: DocumentRef
    ) -> ResultEnvelope[dict[str, Any]]:
        inspected = self.inspect_document(document)
        if not inspected.ok or inspected.data is None:
            return inspected
        return ResultEnvelope.ok_result(
            {"document": document.name, "validation": inspected.data["validation"]},
            diagnostics=self._diag(),
        )

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        if not self._connected:
            return self._not_connected()
        if request.target_format not in self._export_formats:
            return ResultEnvelope.fail(
                ErrorCode.EXPORT_UNSUPPORTED,
                f"Export to {request.target_format} is not supported by this adapter.",
                details={"supported": list(self._export_formats)},
                diagnostics=self._diag(),
            )
        if request.document.name not in self.documents:
            return ResultEnvelope.fail(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The document does not exist.",
                diagnostics=self._diag(),
            )
        if self.writes_files and request.target_format == "FCStd":
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                history = self.documents[request.document.name].get("operations", [])
                archive.writestr("Document.xml", f"<Document>{history}</Document>")
                if request.document.name in self.drawings:
                    archive.writestr(
                        "drawing.json", json.dumps(self.drawings[request.document.name])
                    )
            return ResultEnvelope.ok_result(
                {
                    "format": "FCStd",
                    "file": self._write(
                        f"{request.document.name}.FCStd", buffer.getvalue()
                    ),
                },
                diagnostics=self._diag(),
            )
        return ResultEnvelope.ok_result(
            {
                "format": request.target_format,
                "file": f"memory://{request.document.name}.{request.target_format.lower()}",
            },
            diagnostics=self._diag(),
        )
