"""FreeCAD adapter (F07, ADR D-018).

Wraps the C13 ``PrimitiveExecutor`` (the typed, envelope-returning path that
``CADService`` has not yet migrated to). It never imports FreeCAD: capability
detection asks the FreeCAD runtime process to probe itself.
"""

from __future__ import annotations

import re

import shutil
import time
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from cad_adapters.base.models import (
    AdapterConfig,
    CapabilityReport,
    DocumentRef,
    ExportRequest,
    OperationRequest,
    Support,
)
from cad_engine.executor.batch import BatchCall
from cad_engine.executor.primitives import (
    MODELING_OPERATIONS,
    PRIMITIVE_OPERATIONS,
    PrimitiveExecutor,
)
from cad_engine.executor.protocol import BATCH_OPERATIONS
from cad_engine.schemas.assembly import ASSEMBLY_OPERATIONS, JOINT_TYPES
from cad_engine.schemas.drawing import DRAWING_EXPORT_FORMATS, DRAWING_OPERATIONS
from engineering.assembly_engine import assess_interference, compute_dof
from engineering.drawing_engine import auto_scale, x_levels
from common.errors import ErrorCode
from common.results import Diagnostics, ResultEnvelope
from common.logging import get_logger

ADAPTER_ID = "freecad"
ADAPTER_VERSION = "0.1.0"
# Operations that need Sketcher and PartDesign (everything F03/F04 added).
_BODY_OPERATIONS = tuple(MODELING_OPERATIONS)

logger = get_logger(__name__)
Probe = Callable[[], ResultEnvelope[dict[str, Any]]]


# Both were wrong on FreeCAD 1.0.0 in F31 (ADR D-042). Assemblies work there since F32 (ADR D-044): the joint reference
# form differs, and every joint is checked against its faces. TechDraw views still come out with no edges on 1.0.0. A version
# that parses and is older than the minimum is reported as unsupported for these operations, with the reason.
MIN_ASSEMBLY_VERSION = (1, 0)
MIN_DRAWING_VERSION = (1, 1)


def parse_version(text: Any) -> tuple[int, int] | None:
    """``(major, minor)`` from a FreeCAD version string such as ``1.1.4``; None when it does not parse (then nothing is blocked)."""
    match = re.match(r"\s*(\d+)\.(\d+)", str(text))
    return (int(match.group(1)), int(match.group(2))) if match else None


def build_capabilities(probe_data: dict[str, Any]) -> CapabilityReport:
    """Turn a runtime probe (``freecad_version``, ``modules``) into a C8 report."""
    modules: dict[str, bool] = probe_data.get("modules", {})
    part = bool(modules.get("part"))
    body = bool(modules.get("sketcher")) and bool(modules.get("partdesign"))
    operations: dict[str, Support] = {}
    reasons: dict[str, str] = {}

    for name in PRIMITIVE_OPERATIONS:
        operations[name] = "native" if part else "unsupported"
        if not part:
            reasons[name] = "FreeCAD Part module is not available."
    for name in _BODY_OPERATIONS:
        ok = body and (part or name == "inspect_document")
        operations[name] = "native" if ok else "unsupported"
        if not ok:
            reasons[name] = "FreeCAD Sketcher and PartDesign modules are required."
    version = parse_version(probe_data.get("freecad_version"))
    no_asm = version is not None and version < MIN_ASSEMBLY_VERSION
    no_draw = version is not None and version < MIN_DRAWING_VERSION
    found = probe_data.get("freecad_version")
    asm_reason = f"FreeCAD {found} is older than 1.0: assemblies were not checked on it (ADR D-044). Use 1.0 or newer."
    draw_reason = (
        f"FreeCAD {found} is older than 1.1: its results for this operation were wrong when checked (ADR D-042). "
        "Use FreeCAD 1.1 or newer."
    )
    asm_ok = part and not no_asm and bool(modules.get("assembly"))
    for name in ASSEMBLY_OPERATIONS:
        operations[name] = "native" if asm_ok else "unsupported"
        if not asm_ok:
            reasons[name] = (
                asm_reason
                if no_asm
                else "The FreeCAD Assembly workbench and the Part module are required."
            )
    draw_ok = part and not no_draw and bool(modules.get("techdraw"))
    for name in DRAWING_OPERATIONS:
        operations[name] = "native" if draw_ok else "unsupported"
        if not draw_ok:
            reasons[name] = (
                draw_reason
                if no_draw
                else "The FreeCAD TechDraw workbench and the Part module are required."
            )
    operations["validate_document"] = (
        "translated"
        if operations["inspect_document"] != "unsupported"
        else "unsupported"
    )
    reasons["validate_document"] = (
        "Runs inspect_document and returns its validation report."
    )
    operations["save_document"] = "unsupported"
    reasons["save_document"] = (
        "Every operation saves its own new document; revisions are promoted through the revision store."
    )
    operations["export_document"] = "limited"
    reasons["export_document"] = (
        "FCStd (a verified copy), STEP, IGES and STL are exported; each file is re-read and its bounding box, "
        "volume and solid count compared. STEP and IGES carry boundary geometry, not feature history; STL is a "
        "mesh (approximate volume). Assemblies, colors and PMI are not exported."
    )

    return CapabilityReport(
        adapter_id=ADAPTER_ID,
        adapter_version=ADAPTER_VERSION,
        cad_version=str(probe_data.get("freecad_version", "unknown")),
        operations=operations,
        features={
            "sketch_constraints": bool(modules.get("sketcher")),
            "assembly": bool(modules.get("assembly")) and not no_asm,
            "assembly_joints": list(JOINT_TYPES)
            if asm_ok
            else [],  # F23: fixed, revolute, slider on planar faces
            "drawing": bool(modules.get("techdraw")) and not no_draw,
            # D-048 (C8). Advertised only once implemented and tested: hidden lines in stage a2.
            # Details (stage c) stay False until then.
            "drawing_hidden_lines": bool(modules.get("techdraw")) and not no_draw,
            "drawing_sections": draw_ok,
            "drawing_details": draw_ok,
            # D-048 addendum 1: DXF omits hole position dimensions (declared limit).
            "drawing_dxf": bool(modules.get("techdraw")) and not no_draw,
            "preview_mesh": bool(
                part
            ),  # F17: export_document(target_format="GLB"), a derived display mesh
            "feature_recognition": bool(
                part
            ),  # F22: recognized (not original) holes and extrusions on imported geometry
            "batched_runtime": True,  # F37, D-088: the app's own runtime runs a chain of steps in one process
        },
        formats={
            "export": ["FCStd", "STEP", "IGES", "STL"] if part else ["FCStd"],
            "import": ["FCStd", "STEP", "IGES"] if part else ["FCStd"],
            "drawing_export": list(DRAWING_EXPORT_FORMATS) if draw_ok else [],
        },
        reasons=reasons,
    )


def _step_counted_from(
    first: int, envelope: ResultEnvelope[dict[str, Any]]
) -> ResultEnvelope[dict[str, Any]]:
    """``details.step`` of a crashed batch as an index of the caller's list, not of its part from ``first`` on."""
    error = envelope.error
    if error is not None and error.code == ErrorCode.CAD_PROCESS_FAILED:
        if "step" in error.details:
            error.details["step"] += first
    return envelope


class FreeCADAdapter:
    """CADAdapter for FreeCAD. ``executor`` and ``probe`` are injectable for tests."""

    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION

    def __init__(
        self, executor: PrimitiveExecutor | None = None, probe: Probe | None = None
    ) -> None:
        self._executor = executor
        self._probe = probe
        self._capabilities: CapabilityReport | None = None

    # ---------------------------------------------------------- helpers
    def _diag(self, start: float) -> Diagnostics:
        return Diagnostics(
            adapter_id=ADAPTER_ID, duration_ms=int((time.perf_counter() - start) * 1000)
        )

    def _not_connected(self, start: float) -> ResultEnvelope[Any]:
        return ResultEnvelope.fail(
            ErrorCode.SESSION_UNAVAILABLE,
            "The adapter is not connected. Call connect first.",
            diagnostics=self._diag(start),
        )

    def _run_probe(self) -> ResultEnvelope[dict[str, Any]]:
        if self._probe is not None:
            return self._probe()
        assert self._executor is not None
        return self._executor.probe_runtime()

    # --------------------------------------------------------- contract
    def connect(self, config: AdapterConfig) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._executor is None:
            self._executor = PrimitiveExecutor(
                workspace_root=config.workspace_root,
                freecad_cmd=config.cad_executable,
                timeout_seconds=config.timeout_seconds,
            )
        probed = self._run_probe()
        if not probed.ok or probed.data is None:
            return ResultEnvelope.fail(
                ErrorCode(probed.error.code)
                if probed.error
                else ErrorCode.CAD_PROCESS_FAILED,
                probed.error.message
                if probed.error
                else "FreeCAD could not be probed.",
                diagnostics=self._diag(start),
            )
        self._capabilities = build_capabilities(probed.data)
        return ResultEnvelope.ok_result(
            {"connected": True, "cad_version": self._capabilities.cad_version},
            diagnostics=self._diag(start),
        )

    def disconnect(self) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        self._capabilities = None
        return ResultEnvelope.ok_result(
            {"connected": False}, diagnostics=self._diag(start)
        )

    def health_check(self) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._capabilities is None:
            return self._not_connected(start)
        probed = self._run_probe()
        if not probed.ok or probed.data is None:
            return ResultEnvelope.fail(
                ErrorCode(probed.error.code)
                if probed.error
                else ErrorCode.CAD_PROCESS_FAILED,
                probed.error.message if probed.error else "FreeCAD did not respond.",
                diagnostics=self._diag(start),
            )
        return ResultEnvelope.ok_result(
            {"healthy": True, "cad_version": probed.data.get("freecad_version")},
            diagnostics=self._diag(start),
        )

    def get_capabilities(self) -> ResultEnvelope[CapabilityReport]:
        start = time.perf_counter()
        if self._capabilities is None:
            return self._not_connected(start)
        return ResultEnvelope.ok_result(
            self._capabilities, diagnostics=self._diag(start)
        )

    def inspect_document(self, document: DocumentRef) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._capabilities is None or self._executor is None:
            return self._not_connected(start)
        return self._guarded("inspect_document", start) or self._executor.execute(
            "inspect_document", {}, source_document=document.name
        )

    def import_document(self, name: str, file: Path) -> ResultEnvelope[dict[str, Any]]:
        """Copy an existing ``.FCStd`` into the workspace as ``name`` (F21). Never overwrites."""
        start = time.perf_counter()
        if self._capabilities is None or self._executor is None:
            return self._not_connected(start)
        try:
            target = self._executor._document_path(name)
        except Exception:
            return ResultEnvelope.fail(
                ErrorCode.INVALID_PARAMETERS,
                "Document name is not allowed.",
                diagnostics=self._diag(start),
            )
        if not Path(file).is_file() or not zipfile.is_zipfile(file):
            return ResultEnvelope.fail(
                ErrorCode.INVALID_PARAMETERS,
                "The file is not a FreeCAD document.",
                diagnostics=self._diag(start),
            )
        if target.exists():
            return ResultEnvelope.fail(
                ErrorCode.CONFLICT,
                "Document already exists; it is never overwritten.",
                diagnostics=self._diag(start),
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
        return ResultEnvelope.ok_result(
            {"document": name, "size_bytes": target.stat().st_size},
            diagnostics=self._diag(start),
        )

    def import_geometry(
        self, name: str, file: Path, source_format: str
    ) -> ResultEnvelope[dict[str, Any]]:
        """Read a STEP or IGES file into the history-free document ``name`` (F22). Never overwrites."""
        start = time.perf_counter()
        if self._capabilities is None or self._executor is None:
            return self._not_connected(start)
        fmt = source_format.upper()
        if fmt not in self._capabilities.formats["import"] or fmt == "FCSTD":
            return ResultEnvelope.fail(
                ErrorCode.IMPORT_FAILED,
                f"Import of {source_format} is not supported by this adapter.",
                details={
                    "reason": "unsupported_format",
                    "supported": self._capabilities.formats["import"],
                },
                diagnostics=self._diag(start),
            )
        return self._executor.import_geometry(file, name, fmt)

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._capabilities is None or self._executor is None:
            return self._not_connected(start)
        blocked = self._guarded(operation.operation, start)
        if blocked is not None:
            return blocked
        params = operation.params
        resolved: float | None = None
        if (
            operation.operation == "create_drawing"
            and isinstance(params, dict)
            and params.get("scale") == "auto"
        ):
            params, resolved, failure = self._resolve_auto_scale(params, start)
            if failure is not None:
                return failure
        result = self._executor.execute(
            operation.operation,
            params,
            operation_id=operation.operation_id,
            document_name=operation.target_name,
            source_document=operation.source.name if operation.source else None,
        )
        if resolved is not None and result.ok and result.data is not None:
            result = result.model_copy(
                update={
                    "data": {
                        **result.data,
                        "scale_resolved_from": "auto",
                        "scale": resolved,
                    }
                }
            )
        return self._finish_assembly(operation, result)

    def execute_batch(
        self,
        operations: Sequence[OperationRequest],
        on_result: Callable[[int, ResultEnvelope[dict[str, Any]]], None] | None = None,
    ) -> list[ResultEnvelope[dict[str, Any]]]:
        """C7 ``BatchExecutor``: neighbours that can share a process do; the others run as ``execute_operation``."""
        out: list[ResultEnvelope[dict[str, Any]]] = []

        def emit(index: int, envelope: ResultEnvelope[dict[str, Any]]) -> None:
            out.append(envelope)
            if on_result is not None:
                on_result(index, envelope)

        while len(out) < len(operations) and (not out or out[-1].ok):
            first = last = len(out)
            while last < len(operations) and self._can_batch(operations[last]):
                last += 1
            if last - first < 2:
                emit(first, self.execute_operation(operations[first]))
                continue
            assert self._executor is not None
            self._executor.execute_batch(
                [
                    BatchCall(
                        operation=o.operation,
                        params=o.params,
                        operation_id=o.operation_id,
                        document_name=o.target_name,
                        source_document=o.source.name if o.source else None,
                    )
                    for o in operations[first:last]
                ],
                lambda k, envelope, first=first: emit(
                    first + k, _step_counted_from(first, envelope)
                ),
            )
        return out

    def _can_batch(self, operation: OperationRequest) -> bool:
        """False for what ``execute_operation`` refuses, or does more for than one run of the runtime."""
        return (
            self._capabilities is not None
            and self._capabilities.supports(operation.operation)
            and operation.operation in BATCH_OPERATIONS
            and operation.params.get("scale") != "auto"
        )

    def _resolve_auto_scale(
        self, params: dict[str, Any], start: float
    ) -> tuple[dict[str, Any], float | None, ResultEnvelope[dict[str, Any]] | None]:
        """Replace ``scale: "auto"`` by the largest standard scale that fits the requested views (F24, ADR D-035).

        Never guesses: a missing part, bounding box, sheet or view list is left to the executor to reject, and
        a part that fits no standard scale on the sheet is ``INVALID_PARAMETERS``.
        """
        views, sheet, source = (
            params.get("views"),
            params.get("sheet"),
            params.get("source_document"),
        )
        if not views or not sheet or not source or self._executor is None:
            return params, None, None  # the schema rejects it with the exact reason
        inspected = self._executor.execute(
            "inspect_document", {}, source_document=source
        )
        if inspected.error is not None and inspected.error.code == ErrorCode.NOT_FOUND:
            # No PartDesign Body (a primitive): measure the solid itself (D-048 addendum 2).
            inspected = self._executor.execute(
                "inspect_shape", {}, source_document=source
            )
        if not inspected.ok or inspected.data is None:
            return params, None, inspected
        box = (inspected.data.get("body") or {}).get("bounding_box_mm")
        if not box:
            return (
                params,
                None,
                ResultEnvelope.fail(
                    ErrorCode.INVALID_OPERATION,
                    "The part has no measured bounding box, so no scale can be chosen.",
                    diagnostics=self._diag(start),
                ),
            )
        size = tuple(float(box["max"][i]) - float(box["min"][i]) for i in range(3))
        try:
            scale = auto_scale(
                str(sheet),
                size,
                list(views),
                x_levels(inspected.data, list(views)),
                projection=params["projection"],
            )  # type: ignore[arg-type]
        except KeyError:
            return params, None, None
        if scale is None:
            return (
                params,
                None,
                ResultEnvelope.fail(
                    ErrorCode.INVALID_PARAMETERS,
                    "No standard scale fits these views on the sheet; choose a larger sheet.",
                    details={"sheet": sheet, "size_mm": list(size)},
                    diagnostics=self._diag(start),
                ),
            )
        return {**params, "scale": scale}, scale, None

    def _finish_assembly(
        self, operation: OperationRequest, result: ResultEnvelope[dict[str, Any]]
    ) -> ResultEnvelope[dict[str, Any]]:
        """The app, not the CAD process, computes degrees of freedom and the interference verdict (F23, D-034)."""
        if not result.ok or result.data is None or self._executor is None:
            return result
        data = dict(result.data)
        if operation.operation == "inspect_assembly":
            data["degrees_of_freedom"] = compute_dof(
                data.get("components", []), data.get("joints", [])
            )
        elif operation.operation == "check_interference":
            floor = (
                float(operation.params.get("volume_floor_mm3", 1.0))
                if isinstance(operation.params, dict)
                else 1.0
            )
            data = {
                **data,
                **assess_interference(
                    data, self._executor.tolerances.volume_relative, floor
                ),
            }
        else:
            return result
        return result.model_copy(update={"data": data})

    def validate_document(
        self, document: DocumentRef
    ) -> ResultEnvelope[dict[str, Any]]:
        """Independent re-inspection: the validation report comes from the saved file."""
        inspected = self.inspect_document(document)
        if not inspected.ok or inspected.data is None:
            return inspected
        report = inspected.data.get("validation") or {"status": "fail", "checks": []}
        return ResultEnvelope.ok_result(
            {"document": document.name, "validation": report},
            warnings=inspected.warnings,
            diagnostics=inspected.diagnostics,
        )

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        start = time.perf_counter()
        if self._capabilities is None or self._executor is None:
            return self._not_connected(start)
        if request.target_format.lower() == "glb":
            if not self._capabilities.features.get("preview_mesh"):
                return ResultEnvelope.fail(
                    ErrorCode.EXPORT_UNSUPPORTED,
                    "Preview meshes need the FreeCAD Part module.",
                    details={"supported": self._capabilities.formats["export"]},
                    diagnostics=self._diag(start),
                )
            return self._executor.export_preview(
                request.document.name, request.document.name
            )
        if request.target_format.upper() in ("STEP", "IGES", "STL"):
            fmt = request.target_format.upper()
            if fmt not in self._capabilities.formats["export"]:
                return ResultEnvelope.fail(
                    ErrorCode.EXPORT_UNSUPPORTED,
                    f"{fmt} export needs the FreeCAD Part module.",
                    details={"supported": self._capabilities.formats["export"]},
                    diagnostics=self._diag(start),
                )
            return self._executor.export_geometry(
                request.document.name, request.document.name, fmt
            )
        if request.target_format.lower() != "fcstd":
            return ResultEnvelope.fail(
                ErrorCode.EXPORT_UNSUPPORTED,
                f"Export to {request.target_format} is not supported by this adapter.",
                details={"supported": self._capabilities.formats["export"]},
                diagnostics=self._diag(start),
            )
        try:
            source = self._executor._document_path(request.document.name)
        except Exception:
            return ResultEnvelope.fail(
                ErrorCode.INVALID_PARAMETERS,
                "Document name is not allowed.",
                diagnostics=self._diag(start),
            )
        if not source.is_file():
            return ResultEnvelope.fail(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The document does not exist.",
                diagnostics=self._diag(start),
            )
        target = (
            self._executor.workspace_root / "exports" / f"{request.document.name}.FCStd"
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)  # a copy; the source is never touched
        if not zipfile.is_zipfile(target):
            target.unlink(missing_ok=True)
            return ResultEnvelope.fail(
                ErrorCode.EXPORT_FAILED,
                "The exported file failed verification.",
                diagnostics=self._diag(start),
            )
        return ResultEnvelope.ok_result(
            {
                "format": "FCStd",
                "file": Path(target).as_posix(),
                "size_bytes": target.stat().st_size,
            },
            diagnostics=self._diag(start),
        )

    def _guarded(self, operation: str, start: float) -> ResultEnvelope[Any] | None:
        caps = self._capabilities
        assert caps is not None
        if operation in caps.operations and not caps.supports(operation):
            return ResultEnvelope.fail(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                f"This FreeCAD installation does not support '{operation}'.",
                details={"reason": caps.reasons.get(operation, "")},
                diagnostics=self._diag(start),
            )
        return None
