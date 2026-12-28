"""Protocol-based execution of primitive solids (box, cylinder, sphere, cone).

Flow (CONTRACTS C13/C14): validate parameters in-process -> write
``request.json`` in a per-run directory under the workspace -> launch the
FreeCAD runtime with a hard timeout -> read ``response.json`` -> check it and
the saved document independently -> return a C1 ``ResultEnvelope``.

The app never imports FreeCAD. Parameters are ``Quantity`` mappings
(``{"value": 50, "unit": "mm"}``); a bare number is a missing unit.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import time
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from backend.app.core.environment_check import find_freecad_cmd
from cad_engine.executor.batch import BatchCall, OnResult, run_batch
from cad_engine.executor.process import (
    LaunchResult,
    ProcessLauncher,
    SubprocessLauncher,
    cad_process_environment,
)
from cad_engine.executor.protocol import (
    PROTOCOL_VERSION,
    REQUEST_ENV_VAR,
    REQUEST_FILE_NAME,
    RESPONSE_FILE_NAME,
    RUNTIME_PATH_ENV_VAR,
    RuntimeRequest,
    RuntimeResponse,
)
from cad_engine.executor.runtime_files import RUNTIME_SCRIPT
from cad_engine.schemas.assembly import (
    ASSEMBLY_NEW_DOCUMENT,
    ASSEMBLY_OPERATIONS,
    ASSEMBLY_READ_ONLY,
    normalize_assembly_params,
)
from engineering.drawing_engine import (
    SkippedItem,
    DrawingModel,
    drawing_checks,
    dxf_checks,
    dxf_place_checks,
    place_texts,
    dxf_omission_warning,
    dxf_omissions,
    export_checks,
    overall_status,
    plan_like,
    within_hole_limit,
    render_pdf,
    render_svg,
    PlannedDimension,
    build_title_block,
    center_mark_checks,
    detail_checks,
    detail_target,
    dxf_center_mark_omissions,
    dxf_center_mark_warning,
    arrangement_checks,
    dxf_omits_projection,
    dxf_projection_warning,
    dxf_title_block_warning,
    dxf_hidden_edges_warning,
    dxf_solid_hidden_edges,
    dxf_view_graphics_omissions,
    dxf_view_graphics_warning,
    export_refusal,
    callout_checks,
    hidden_hole_checks,
    label_checks,
    hole_skip_warning,
    hole_skips,
    scale_label,
    sheet_checks,
    unfilled_fields,
    vector_checks,
    section_checks,
    view_report,
)
from engineering.drawing_engine.primitives import dxf_places
from cad_engine.schemas.drawing import (
    DRAWING_NEW_DOCUMENT,
    DRAWING_OPERATIONS,
    DRAWING_READ_ONLY,
    normalize_drawing_params,
)
from cad_engine.schemas.features import ALL_MODELING_PARAMS, normalize_params
from cad_engine.validators.operation_validator import validate_operation
from common.cancellation import (
    PROCESS_LEFT_AFTER_CANCEL,
    PROCESS_LEFT_AFTER_TIMEOUT,
    call_timeout_cap,
)
from common.config import Tolerances
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from common.logging import get_logger, log_context
from common.results import Diagnostics, ResultEnvelope, Warning
from common.units import parse_quantity

PRIMITIVE_OPERATIONS = ("create_box", "create_cylinder", "create_sphere", "create_cone")
# F03 modeling operations edit a PartDesign Body: they read a source document and
# write a new one (``create_sketch`` may start from nothing). ``inspect_document``
# is read-only and writes nothing.
MODELING_OPERATIONS = tuple(ALL_MODELING_PARAMS)
# ``probe_runtime``, ``export_step``, ``export_geometry``, ``export_preview`` and ``import_geometry`` are reachable only through their own methods, never ``execute``.
READ_ONLY_OPERATIONS = (
    "inspect_document",
    "probe_runtime",
    "export_step",
    "export_geometry",
    "export_preview",
    *ASSEMBLY_READ_ONLY,
    *DRAWING_READ_ONLY,
)
EXPORT_EXTENSIONS = {"STEP": ".step", "IGES": ".iges", "STL": ".stl"}
IMPORT_EXTENSIONS = {"STEP": ".step", "IGES": ".iges"}
MAX_IMPORT_BYTES = 50 * 1024 * 1024
# F23 assembly operations: same read-source, write-new-document pattern, but kept apart from the Body operations
# (they need the Assembly workbench, not Sketcher/PartDesign).
SUPPORTED_OPERATIONS = (
    PRIMITIVE_OPERATIONS
    + MODELING_OPERATIONS
    + ASSEMBLY_OPERATIONS
    + DRAWING_OPERATIONS
)
_DOCUMENT_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,80}")

logger = get_logger(__name__)


def _header_ok(fmt: str, path: Path) -> bool:
    """Cheap format check on a file's first bytes (F22). Not a proof the geometry is valid."""
    try:
        with path.open("rb") as handle:
            head = handle.read(4096)
        if fmt == "STEP":
            return head.lstrip().startswith(b"ISO-10303-21")
        if fmt == "IGES":
            first = head.decode("latin-1").splitlines()[0] if head else ""
            return len(first) >= 73 and first[72] == "S"
        if fmt == "STL":
            if head.lstrip().startswith(b"solid") and b"facet" in head:
                return True
            size = path.stat().st_size
            return (
                len(head) >= 84
                and size == 84 + 50 * struct.unpack("<I", head[80:84])[0]
            )
    except (OSError, UnicodeDecodeError, IndexError):
        return False
    return False


def _fingerprint(
    operation: str,
    params: dict[str, Any],
    document_path: Path,
    source: Path | None = None,
) -> str:
    blob = json.dumps(
        {
            "op": operation,
            "params": params,
            "doc": document_path.name,
            **({"source": source.name} if source else {}),
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _tail(result: LaunchResult) -> dict[str, Any]:
    return {"stderr_tail": result.stderr[-1000:], "exit_code": result.returncode}


def _warnings(response: RuntimeResponse) -> list[Warning]:
    return [
        Warning(code=str(w.get("code", "WARNING")), message=str(w.get("message", "")))
        for w in response.warnings
    ]


def _invalid_params(exc: ValidationError, depth: int) -> CADError:
    """Convert a pydantic error into a safe CADError listing parameter paths."""
    problems = [
        {"parameter": ".".join(str(p) for p in e["loc"][depth:]), "reason": e["type"]}
        # The user needs to know which character, and what to type instead.
        | ({"message": e["msg"]} if e["type"] == "unsupported_character" else {})
        for e in exc.errors()
    ]
    named = next((p["message"] for p in problems if "message" in p), None)
    code = (
        ErrorCode.MISSING_REQUIRED_PARAMETER
        if any(e["type"] == "missing" for e in exc.errors())
        else ErrorCode.INVALID_PARAMETERS
    )
    return CADError(
        code, named or "Parameters failed validation.", details={"problems": problems}
    )


def validate_params(operation: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate the parameters of one registered operation; return them in mm (degrees).

    The same check ``PrimitiveExecutor`` runs before it starts any process (F27 reuses it to
    validate workflow steps without a CAD process).
    """
    if operation not in SUPPORTED_OPERATIONS:
        raise CADError(ErrorCode.UNKNOWN_OPERATION, "Operation is not registered.")
    if not isinstance(params, dict):
        raise CADError(ErrorCode.INVALID_PARAMETERS, "Parameters must be an object.")
    if operation in ASSEMBLY_OPERATIONS:
        try:
            return normalize_assembly_params(operation, params)
        except ValidationError as exc:
            raise _invalid_params(exc, depth=0) from exc
    if operation in DRAWING_OPERATIONS:
        try:
            return normalize_drawing_params(operation, params)
        except ValidationError as exc:
            raise _invalid_params(exc, depth=0) from exc
    if operation in MODELING_OPERATIONS:
        try:
            return normalize_params(operation, params)
        except ValidationError as exc:
            raise _invalid_params(exc, depth=0) from exc
    in_mm = {
        name: parse_quantity(raw, name=name).to_mm(allow_negative=False)
        for name, raw in params.items()
    }
    try:
        validate_operation({"operation": operation, "parameters": in_mm})
    except ValidationError as exc:
        raise _invalid_params(exc, depth=2) from exc
    return in_mm


class PrimitiveExecutor:
    """Runs primitive-creation operations through the C13 protocol.

    Args:
        workspace_root: Directory all documents, run folders and idempotency
            records live under. Every path is resolved and must stay inside it.
        freecad_cmd: FreeCAD command-line executable; discovered when omitted.
        timeout_seconds: Hard limit for one FreeCAD run, in seconds.
        launcher: Process launcher; tests pass a fake.
        tolerances: Validation tolerances (mm, relative volume).
    """

    def __init__(
        self,
        workspace_root: str | Path,
        freecad_cmd: str | Path | None = None,
        timeout_seconds: float = 60,
        launcher: ProcessLauncher | None = None,
        tolerances: Tolerances | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).expanduser().resolve()
        self.freecad_cmd = (
            Path(freecad_cmd).expanduser().absolute()
            if freecad_cmd
            else find_freecad_cmd()
        )
        self.timeout_seconds = timeout_seconds
        self.launcher: ProcessLauncher = launcher or SubprocessLauncher()
        self.tolerances = tolerances or Tolerances()

    # ------------------------------------------------------------ public
    def execute(
        self,
        operation: str,
        params: dict[str, Any],
        operation_id: str | None = None,
        document_name: str | None = None,
        source_document: str | None = None,
    ) -> ResultEnvelope[dict[str, Any]]:
        """Run one operation and return a C1 envelope.

        Primitives create ``document_name``. Modeling operations (F03) read
        ``source_document`` (never modified) and write ``document_name`` as a new
        document; ``create_sketch`` may omit the source and start a new part.
        ``inspect_document`` reads ``source_document`` and writes nothing.

        Success means: a well-formed response file, a passing C14 report, and a
        saved document that exists on disk. Nothing else counts.
        """
        start = time.perf_counter()
        op_id = operation_id or new_id(IdPrefix.OPERATION)

        def diag() -> Diagnostics:
            return Diagnostics(
                operation_id=op_id,
                adapter_id="freecad",
                duration_ms=int((time.perf_counter() - start) * 1000),
            )

        with log_context(operation_id=op_id):
            try:
                parse_id(op_id, IdPrefix.OPERATION)
                clean = self._validate(operation, params)
                read_only = operation in READ_ONLY_OPERATIONS
                source_path = self._source_path(operation, source_document)
                document_path = (
                    source_path
                    if read_only and source_path is not None
                    else self._document_path(
                        op_id if document_name is None else document_name
                    )
                )
            except CADError as exc:
                return ResultEnvelope.from_error(exc, diagnostics=diag())

            missing = ResultEnvelope.fail(
                ErrorCode.CAD_NOT_INSTALLED,
                "FreeCAD was not found. Install it or set FREECAD_CMD.",
                diagnostics=diag(),
            )
            freecad_ready = self.freecad_cmd is not None and self.freecad_cmd.is_file()
            if read_only:  # nothing is created, so nothing to make idempotent
                if not freecad_ready:
                    return missing
                envelope = self._run(
                    op_id, operation, clean, document_path, diag, source_path
                )
                if operation == "export_drawing":
                    if clean.get("format") != "DXF":
                        return self._finish_export_drawing(envelope, clean, diag)
                    return self._finish_export_drawing(
                        envelope,
                        clean,
                        diag,
                        write_dxf=lambda places: self._run(
                            op_id,
                            operation,
                            {**clean, "dxf_places": places},
                            document_path,
                            diag,
                            source_path,
                        ),
                    )
                return envelope

            fingerprint = _fingerprint(operation, clean, document_path, source_path)
            record = self._record(op_id)
            try:
                replay = self._replay(record, fingerprint, document_path)
            except CADError as exc:
                return ResultEnvelope.from_error(exc, diagnostics=diag())
            if replay is not None:
                return self._finish_replay(replay, diag())
            if not freecad_ready:
                return missing

            envelope = self._run(
                op_id, operation, clean, document_path, diag, source_path
            )
            if envelope.ok and envelope.data is not None:
                self._store(record, fingerprint, envelope.data)
            return envelope

    def _record(self, op_id: str) -> Path:
        """The idempotency record of an operation id."""
        return self.workspace_root / "idempotency" / f"{op_id}.json"

    @staticmethod
    def _store(record: Path, fingerprint: str, data: dict[str, Any]) -> None:
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(
            json.dumps({"fingerprint": fingerprint, "data": data}), encoding="utf-8"
        )

    def execute_batch(
        self, calls: Sequence[BatchCall], on_result: OnResult | None = None
    ) -> list[ResultEnvelope[dict[str, Any]]]:
        """Run ``calls`` in order, chains of them in one FreeCAD process (F37, D-088); stop at the first failure.

        Returns one envelope for each call that ran, the same as :meth:`execute` gives. ``on_result(index, envelope)``
        is called when a result is accepted or has failed. If it raises, the process is killed, the accepted steps
        stay, the others leave no files, and the exception goes to the caller.
        """
        return run_batch(self, calls, on_result)

    @staticmethod
    def _take_staged_dxf(staged: str | None, diag) -> bytes | ResultEnvelope:
        """Read and delete the DXF that TechDraw wrote into the staging folder (never left behind)."""
        if not staged:
            return ResultEnvelope.fail(
                ErrorCode.CAD_PROCESS_FAILED,
                "FreeCAD did not return a DXF file.",
                diagnostics=diag(),
            )
        path = Path(staged)
        try:
            return path.read_bytes()
        except OSError:
            return ResultEnvelope.fail(
                ErrorCode.CAD_PROCESS_FAILED,
                "The DXF file FreeCAD wrote could not be read.",
                diagnostics=diag(),
            )
        finally:
            path.unlink(missing_ok=True)

    def _finish_export_drawing(
        self,
        envelope: ResultEnvelope[dict[str, Any]],
        params: dict[str, Any],
        diag,
        write_dxf: Callable[[dict[str, Any]], ResultEnvelope[dict[str, Any]]]
        | None = None,
    ) -> ResultEnvelope[dict[str, Any]]:
        """Verify, render and re-read a drawing export (F24, ADR D-035). The app, not the CAD process, writes the file.

        The runtime returns the drawing model and the part's own measurements. The plan is rebuilt from
        those measurements, every dimension is compared with it, the file is written (never over an
        existing one) and read back from disk. Any failed check deletes the file and fails the call.
        ``write_dxf`` runs the export again with the places of the dimensions (D-060, D-061); it is called only for a DXF
        that the first run left out for that reason.
        """
        if not envelope.ok or envelope.data is None:
            return envelope
        try:
            model = DrawingModel.model_validate(envelope.data["drawing"])
            source_model = envelope.data["source_model"]
        except (KeyError, ValidationError):
            return ResultEnvelope.fail(
                ErrorCode.CAD_PROCESS_FAILED,
                "FreeCAD returned a drawing that does not match its schema.",
                diagnostics=diag(),
            )
        # A section or detail repeats the direction of a plain view; the plan covers the plain views, and each depth
        # drawn on a section is compared with the part's own measurement.
        directions = [
            v.direction for v in model.views if v.kind not in ("section", "detail")
        ]
        source_model = within_hole_limit(source_model, model.hole_limit)
        plan = plan_like(
            source_model,
            directions,
            grouped=model.grouped,
            limit=model.hole_limit,
        )
        try:
            model.skipped = [
                *plan.skipped,
                *(
                    SkippedItem.model_validate(s)
                    for s in envelope.data.get("center_marks_skipped", [])
                ),
            ]
            fields = envelope.data.get("title_fields")
            if fields:
                model.title_block = build_title_block(
                    {
                        **fields,
                        "source_part": model.source_document,
                        "source_sha256": model.source_sha256,
                    },
                    projection=model.projection,
                    standard=model.standard,
                    scale_label=scale_label(model.scale),
                    **{
                        k: fields[k]
                        for k in ("general_tolerance", "material", "approved_by")
                        if k in fields
                    },
                )
        except ValueError:
            return ResultEnvelope.fail(
                ErrorCode.CAD_PROCESS_FAILED,
                "FreeCAD returned a title block that is not valid.",
                diagnostics=diag(),
            )
        try:
            depths = [
                PlannedDimension.model_validate(d)
                for d in envelope.data.get("expected_depths", [])
            ]
            directions_by_id = {v.id: v.direction for v in model.views}
            targets = {
                view_id: detail_target(
                    source_model, hole_index, directions_by_id[view_id]
                )
                for view_id, hole_index in envelope.data.get("detail_holes", {}).items()
            }
        except (ValidationError, KeyError, IndexError):
            return ResultEnvelope.fail(
                ErrorCode.CAD_PROCESS_FAILED,
                "FreeCAD returned a drawing that does not match its schema.",
                diagnostics=diag(),
            )
        checks = drawing_checks(
            model,
            list(envelope.data.get("expected_views", directions)),
            [*plan.dimensions, *depths],
            self.tolerances.linear_mm,
        )
        fmt = params["format"]
        ext = {"SVG": ".svg", "PDF": ".pdf", "DXF": ".dxf"}[fmt]
        target = (self.workspace_root / "exports" / f"{params['name']}{ext}").resolve()
        if not target.is_relative_to(self.workspace_root):
            return ResultEnvelope.fail(
                ErrorCode.INVALID_PARAMETERS,
                "Path is outside the workspace.",
                diagnostics=diag(),
            )
        if target.exists():
            return ResultEnvelope.fail(
                ErrorCode.CONFLICT,
                "An export with this name already exists; it is never overwritten.",
                diagnostics=diag(),
            )
        if fmt == "DXF":
            staged = envelope.data.get("dxf_path")
            if staged is None and model.layout_rules >= 2 and write_dxf is not None:
                written = write_dxf(dxf_places(model))
                if not written.ok or written.data is None:
                    return written
                staged = written.data.get("dxf_path")
            payload = self._take_staged_dxf(staged, diag)
            if isinstance(payload, ResultEnvelope):
                return payload
            if model.layout_rules >= 3:
                try:
                    payload = place_texts(payload, model)
                except (ValueError, KeyError):
                    return ResultEnvelope.fail(
                        ErrorCode.CAD_PROCESS_FAILED,
                        "FreeCAD wrote a DXF that cannot be read.",
                        diagnostics=diag(),
                    )
        else:
            payload = (
                render_svg(model).encode("utf-8") if fmt == "SVG" else render_pdf(model)
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        if fmt == "DXF":
            checks += dxf_checks(target.read_bytes(), model)
            if model.layout_rules >= 3:
                checks += dxf_place_checks(target.read_bytes(), model)
        else:
            checks += export_checks(fmt, target.read_bytes(), model)
        # Measured in the saved SVG. A PDF or DXF of the same drawing is measured on its SVG form.
        svg = target.read_bytes() if fmt == "SVG" else render_svg(model).encode("utf-8")
        checks += section_checks(svg, model) + detail_checks(svg, model, targets)
        checks += center_mark_checks(
            svg,
            model,
            list(envelope.data.get("center_mark_views", [])),
            source_model,
            list(envelope.data.get("recognized_holes", [])),
        )
        checks += callout_checks(svg, model, source_model)
        checks += hidden_hole_checks(svg, model, source_model)
        # Before layout rules 3 TechDraw placed the texts of a DXF itself.
        if fmt != "DXF" or model.layout_rules >= 3:
            checks += label_checks(svg, model)
        if model.title_block:
            checks += sheet_checks(model)
            if fmt == "PDF":
                checks += vector_checks(target.read_bytes())
        elif model.projection_stated:
            checks += arrangement_checks(model)
        status = overall_status(checks)
        if status == "fail":
            target.unlink(missing_ok=True)
            failed = [c["id"] for c in checks if c["status"] == "fail"]
            return ResultEnvelope.fail(
                ErrorCode.GEOMETRY_VALIDATION_FAILED,
                export_refusal(checks),
                details={
                    "failed_checks": failed,
                    "validation": {"status": status, "checks": checks},
                },
                diagnostics=diag(),
            )
        data = {
            "operation": "export_drawing",
            "format": fmt,
            "file": target.as_posix(),
            "size_bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "validation": {"status": status, "checks": checks},
            "report": {
                "geometry_only": True,
                "scale": model.scale,
                "sheet": model.sheet,
                "standard": model.standard,
                "projection": model.projection,
                "views": [view_report(v) for v in model.views],
                "dimensions": [
                    {
                        "id": d.id,
                        "view": d.view,
                        "kind": d.kind,
                        "value_mm": d.value_mm,
                        "source": d.source,
                        "text": d.text_for(model.standard),
                        **(
                            {"hole_indexes": d.hole_indexes, "count": d.count}
                            if d.hole_indexes
                            else {}
                        ),
                    }
                    for d in model.dimensions
                ],
                "skipped": [s.model_dump() for s in model.skipped],
                **(
                    {"titleblock_unfilled": unfilled_fields(model.title_block)}
                    if model.title_block
                    else {}
                ),
            },
        }
        warnings = list(envelope.warnings)
        if hole_skips(model):
            warnings.append(hole_skip_warning(model))
        if fmt == "DXF":
            data["report"]["dxf_title_block"] = False
            warnings.append(dxf_title_block_warning())
            if dxf_omits_projection(model):
                data["report"]["dxf_projection"] = False
                warnings.append(dxf_projection_warning(model.projection))
            omitted = dxf_omissions(model)
            data["report"]["dxf_omitted"] = omitted
            if omitted:
                warnings.append(dxf_omission_warning(omitted))
            unmarked = dxf_center_mark_omissions(model)
            if unmarked:
                data["report"]["dxf_omitted_center_marks"] = unmarked
                warnings.append(dxf_center_mark_warning(unmarked))
            undrawn = dxf_view_graphics_omissions(model)
            if undrawn:
                data["report"]["dxf_omitted_view_graphics"] = undrawn
                warnings.append(dxf_view_graphics_warning(undrawn))
            solid = dxf_solid_hidden_edges(model)
            if solid:
                data["report"]["dxf_solid_hidden_edges"] = solid
                warnings.append(dxf_hidden_edges_warning(solid))
        return ResultEnvelope.ok_result(data, warnings=warnings, diagnostics=diag())

    def probe_runtime(self) -> ResultEnvelope[dict[str, Any]]:
        """Ask the FreeCAD runtime for its version and workbench availability (F07).

        Reads and writes no document. ``data`` holds ``freecad_version`` and
        ``modules`` (``part``, ``sketcher``, ``partdesign``, ``techdraw``,
        ``assembly`` -> bool).
        """
        start = time.perf_counter()
        op_id = new_id(IdPrefix.OPERATION)

        def diag() -> Diagnostics:
            return Diagnostics(
                operation_id=op_id,
                adapter_id="freecad",
                duration_ms=int((time.perf_counter() - start) * 1000),
            )

        if self.freecad_cmd is None or not self.freecad_cmd.is_file():
            return ResultEnvelope.fail(
                ErrorCode.CAD_NOT_INSTALLED,
                "FreeCAD was not found. Install it or set FREECAD_CMD.",
                diagnostics=diag(),
            )
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        return self._run(
            op_id, "probe_runtime", {}, self.workspace_root / "probe_unused.FCStd", diag
        )

    def export_step(
        self, source_document: str, target_name: str
    ) -> ResultEnvelope[dict[str, Any]]:
        """STEP export (F10); a thin wrapper over :meth:`export_geometry`."""
        return self.export_geometry(source_document, target_name, "STEP")

    def export_geometry(
        self,
        source_document: str,
        target_name: str,
        target_format: str,
        mesh_volume_relative: float | None = None,
    ) -> ResultEnvelope[dict[str, Any]]:
        """Write ``<workspace>/exports/<target_name>.<ext>`` (STEP, IGES or STL) from a saved document (F22).

        The source is never modified and an existing export is never overwritten. The runtime
        checks the file header and re-reads the file; this method checks again that the file exists,
        is non-empty and has the right header. ``data`` holds ``file``, ``size_bytes``, ``format``
        and ``round_trip`` (before and after bounding box in mm, volume in mm3, solid count, checks,
        ``mesh`` and ``exact``). A file that fails verification is deleted, never returned.
        """
        start = time.perf_counter()
        op_id = new_id(IdPrefix.OPERATION)

        def diag() -> Diagnostics:
            return Diagnostics(
                operation_id=op_id,
                adapter_id="freecad",
                duration_ms=int((time.perf_counter() - start) * 1000),
            )

        fmt = target_format.upper()
        try:
            if fmt not in EXPORT_EXTENSIONS:
                raise CADError(
                    ErrorCode.EXPORT_UNSUPPORTED,
                    f"Export to {target_format} is not supported.",
                    details={"supported": sorted(EXPORT_EXTENSIONS)},
                )
            source = self._document_path(source_document)
            if not _DOCUMENT_NAME_RE.fullmatch(target_name):
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS, "Document name is not allowed."
                )
            if not source.is_file():
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND, "The source document does not exist."
                )
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=diag())
        if self.freecad_cmd is None or not self.freecad_cmd.is_file():
            return ResultEnvelope.fail(
                ErrorCode.CAD_NOT_INSTALLED,
                "FreeCAD was not found. Install it or set FREECAD_CMD.",
                diagnostics=diag(),
            )
        target = (
            self.workspace_root / "exports" / f"{target_name}{EXPORT_EXTENSIONS[fmt]}"
        ).resolve()
        if not target.is_relative_to(self.workspace_root):
            return ResultEnvelope.fail(
                ErrorCode.INVALID_PARAMETERS,
                "Path is outside the workspace.",
                diagnostics=diag(),
            )
        params: dict[str, Any] = {"format": fmt}
        if mesh_volume_relative is not None:
            params["mesh_volume_relative"] = float(mesh_volume_relative)
        result = self._run(op_id, "export_geometry", params, target, diag, source)
        if result.ok:
            if (
                not target.is_file()
                or target.stat().st_size == 0
                or not _header_ok(fmt, target)
            ):
                target.unlink(missing_ok=True)
                return ResultEnvelope.fail(
                    ErrorCode.EXPORT_FAILED,
                    f"The exported {fmt} file failed verification.",
                    diagnostics=diag(),
                )
        return result

    def import_geometry(
        self, file: str | Path, name: str, source_format: str
    ) -> ResultEnvelope[dict[str, Any]]:
        """Read a STEP or IGES file into the new history-free document ``name`` (F22).

        The file is checked here first (exists, not empty, at most ``MAX_IMPORT_BYTES``, header)
        and copied into ``<workspace>/imports`` so FreeCAD only reads inside the workspace; the
        copy is removed afterwards. Failures are ``IMPORT_FAILED`` with ``details.reason`` (``unreadable``,
        ``empty``, ``too_large``, ``no_solid``, ``invalid_shape``) and leave no document behind.
        An existing document name is ``CONFLICT``. ``data`` is the runtime report (``geometry``,
        ``feature_history: "none"``, ``source_sha256``, ``validation``).
        """
        start = time.perf_counter()
        op_id = new_id(IdPrefix.OPERATION)

        def diag() -> Diagnostics:
            return Diagnostics(
                operation_id=op_id,
                adapter_id="freecad",
                duration_ms=int((time.perf_counter() - start) * 1000),
            )

        fmt = source_format.upper()

        def bad(reason: str, message: str) -> ResultEnvelope[dict[str, Any]]:
            return ResultEnvelope.fail(
                ErrorCode.IMPORT_FAILED,
                message,
                details={"reason": reason, "format": fmt},
                diagnostics=diag(),
            )

        try:
            if fmt not in IMPORT_EXTENSIONS:
                raise CADError(
                    ErrorCode.IMPORT_FAILED,
                    f"Import of {source_format} is not supported.",
                    details={
                        "reason": "unsupported_format",
                        "supported": sorted(IMPORT_EXTENSIONS),
                    },
                )
            target = self._document_path(name)
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=diag())
        source = Path(file)
        if not source.is_file():
            return bad("unreadable", "The file to import does not exist.")
        size = source.stat().st_size
        if size == 0:
            return bad("empty", "The file is empty.")
        if size > MAX_IMPORT_BYTES:
            return bad("too_large", "The file is too large to import.")
        if not _header_ok(fmt, source):
            return bad("unreadable", f"The file is not a valid {fmt} file.")
        if target.exists():
            return ResultEnvelope.fail(
                ErrorCode.CONFLICT,
                "Document already exists; it is never overwritten.",
                diagnostics=diag(),
            )
        if self.freecad_cmd is None or not self.freecad_cmd.is_file():
            return ResultEnvelope.fail(
                ErrorCode.CAD_NOT_INSTALLED,
                "FreeCAD was not found. Install it or set FREECAD_CMD.",
                diagnostics=diag(),
            )
        staged = self.workspace_root / "imports" / f"{op_id}{IMPORT_EXTENSIONS[fmt]}"
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, staged)
        try:
            result = self._run(
                op_id, "import_geometry", {"format": fmt}, target, diag, staged
            )
        finally:
            staged.unlink(missing_ok=True)
        if not result.ok:
            target.unlink(missing_ok=True)  # a failed import never leaves a document
            if (
                result.error is not None
                and result.error.code == ErrorCode.CAD_PROCESS_FAILED
            ):
                # FreeCAD died or gave no answer while reading: treat an unreadable file as an import failure
                return ResultEnvelope.fail(
                    ErrorCode.IMPORT_FAILED,
                    f"FreeCAD could not read the {fmt} file.",
                    details={"reason": "unreadable", "format": fmt},
                    diagnostics=diag(),
                )
        return result

    def export_preview(
        self, source_document: str, target_name: str, max_triangles: int = 200_000
    ) -> ResultEnvelope[dict[str, Any]]:
        """Write ``<workspace>/previews/<target_name>.glb`` (mm, Z up) from a saved document (F17).

        A derived display mesh: the source is never modified and an existing file is never
        overwritten. More than ``max_triangles`` triangles fails with ``EXPORT_FAILED`` and
        ``details.reason == "preview_too_large"``. ``data`` holds ``file``, ``size_bytes``,
        ``triangle_count``, ``bounds_mm`` (from the written vertices) and ``bounding_box_mm``
        (from the CAD shape).
        """
        start = time.perf_counter()
        op_id = new_id(IdPrefix.OPERATION)

        def diag() -> Diagnostics:
            return Diagnostics(
                operation_id=op_id,
                adapter_id="freecad",
                duration_ms=int((time.perf_counter() - start) * 1000),
            )

        try:
            source = self._document_path(source_document)
            if not _DOCUMENT_NAME_RE.fullmatch(target_name):
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS, "Document name is not allowed."
                )
            if not source.is_file():
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND, "The source document does not exist."
                )
        except CADError as exc:
            return ResultEnvelope.from_error(exc, diagnostics=diag())
        if self.freecad_cmd is None or not self.freecad_cmd.is_file():
            return ResultEnvelope.fail(
                ErrorCode.CAD_NOT_INSTALLED,
                "FreeCAD was not found. Install it or set FREECAD_CMD.",
                diagnostics=diag(),
            )
        target = (self.workspace_root / "previews" / f"{target_name}.glb").resolve()
        if not target.is_relative_to(self.workspace_root):
            return ResultEnvelope.fail(
                ErrorCode.INVALID_PARAMETERS,
                "Path is outside the workspace.",
                diagnostics=diag(),
            )
        result = self._run(
            op_id,
            "export_preview",
            {"max_triangles": int(max_triangles)},
            target,
            diag,
            source,
        )
        if result.ok and (not target.is_file() or target.stat().st_size == 0):
            return ResultEnvelope.fail(
                ErrorCode.EXPORT_FAILED,
                "The preview file was not written.",
                diagnostics=diag(),
            )
        return result

    # ----------------------------------------------------------- helpers
    def _validate(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        """Validate before any process starts. Returns parameters in mm (degrees)."""
        return validate_params(operation, params)

    @staticmethod
    def _invalid(exc: ValidationError, depth: int) -> CADError:
        return _invalid_params(exc, depth)

    def _source_path(self, operation: str, source_document: str | None) -> Path | None:
        """Resolve the source document of a modeling operation (must already exist)."""
        if (
            operation not in MODELING_OPERATIONS
            and operation not in ASSEMBLY_OPERATIONS
            and operation not in DRAWING_OPERATIONS
        ):
            return None
        if source_document is None:
            if (
                operation == "create_sketch"
                or operation in ASSEMBLY_NEW_DOCUMENT
                or operation in DRAWING_NEW_DOCUMENT
            ):
                return None
            raise CADError(
                ErrorCode.MISSING_REQUIRED_PARAMETER,
                "This operation needs a source document.",
                details={"parameter": "source_document"},
            )
        path = self._document_path(source_document)
        if not path.is_file():
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND, "The source document does not exist."
            )
        return path

    def _document_path(self, name: str) -> Path:
        if not _DOCUMENT_NAME_RE.fullmatch(name):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS, "Document name is not allowed."
            )
        path = (self.workspace_root / "documents" / f"{name}.FCStd").resolve()
        if not path.is_relative_to(self.workspace_root):
            raise CADError(
                ErrorCode.INVALID_PARAMETERS, "Path is outside the workspace."
            )
        return path

    @staticmethod
    def _replay(
        record: Path, fingerprint: str, document_path: Path
    ) -> dict[str, Any] | None:
        if not record.is_file():
            return None
        stored = json.loads(record.read_text(encoding="utf-8"))
        if stored["fingerprint"] != fingerprint:
            raise CADError(
                ErrorCode.CONFLICT,
                "This operation_id was already used with different input.",
            )
        return stored["data"] if document_path.is_file() else None

    @staticmethod
    def _finish_replay(
        data: dict[str, Any], diagnostics: Diagnostics
    ) -> ResultEnvelope[dict[str, Any]]:
        return ResultEnvelope.ok_result(
            data,
            warnings=[
                Warning(
                    code="IDEMPOTENT_REPLAY",
                    message="Stored result returned; nothing was created.",
                )
            ],
            diagnostics=diagnostics,
        )

    def _run(
        self, op_id, operation, params, document_path, diag, source_path=None
    ) -> ResultEnvelope[dict[str, Any]]:
        run_dir = self.workspace_root / "runs" / f"{op_id}_{os.urandom(4).hex()}"
        run_dir.mkdir(parents=True, exist_ok=True)
        request = RuntimeRequest(
            operation_id=op_id,
            operation=operation,
            params=params,
            document_path=document_path.as_posix(),
            workspace_root=self.workspace_root.as_posix(),
            source_document_path=source_path.as_posix() if source_path else None,
            tolerances={
                "linear_mm": self.tolerances.linear_mm,
                "volume_relative": self.tolerances.volume_relative,
            },
        )
        request_file = run_dir / REQUEST_FILE_NAME
        request_file.write_text(request.model_dump_json(), encoding="utf-8")
        env = self._environment(request_file)
        try:
            result = self.launcher.launch(
                [str(self.freecad_cmd), str(RUNTIME_SCRIPT)],
                env=env,
                cwd=run_dir,
                timeout_seconds=self._effective_timeout(),
            )
        except OSError:
            shutil.rmtree(run_dir, ignore_errors=True)
            return ResultEnvelope.fail(
                ErrorCode.CAD_NOT_INSTALLED,
                "FreeCAD could not be started.",
                diagnostics=diag(),
            )
        try:
            return self._interpret(
                result,
                run_dir / RESPONSE_FILE_NAME,
                document_path,
                diag(),
                writes_document=operation not in READ_ONLY_OPERATIONS,
            )
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)

    @staticmethod
    def _environment(request_file: Path) -> dict[str, str]:
        env = cad_process_environment()
        env[REQUEST_ENV_VAR] = str(request_file)
        env[RUNTIME_PATH_ENV_VAR] = str(RUNTIME_SCRIPT.parent)
        return env

    def _effective_timeout(self) -> float:
        """The executor's limit, lowered by ``use_call_timeout`` when a caller asked for a tighter one (F21)."""
        cap = call_timeout_cap()
        return self.timeout_seconds if cap is None else min(self.timeout_seconds, cap)

    def _interpret(
        self,
        result: LaunchResult,
        response_file: Path,
        document_path: Path,
        diagnostics: Diagnostics,
        writes_document: bool = True,
    ) -> ResultEnvelope[dict[str, Any]]:
        stopped = self._stopped(result, diagnostics)
        if stopped is not None:
            return stopped
        try:
            response = RuntimeResponse.model_validate_json(
                response_file.read_text(encoding="utf-8")
            )
            if response.protocol_version != PROTOCOL_VERSION:
                raise ValueError("protocol version")
        except (OSError, ValueError):  # missing, unparsable or schema-invalid
            return self._no_response(result, diagnostics)
        return self._check_response(
            response, result, document_path, diagnostics, writes_document
        )

    def _stopped(
        self, result: LaunchResult, diagnostics: Diagnostics
    ) -> ResultEnvelope[dict[str, Any]] | None:
        """The failure of a process that was stopped; None when it ended by itself."""
        tail: dict[str, Any] = _tail(result)
        left = result.process_left
        if left is not None:  # D-088, 9a
            tail |= {"process_left": True, "process_id": left}
        if result.output_exceeded:  # F30-02
            return ResultEnvelope.fail(
                ErrorCode.CAD_PROCESS_FAILED,
                "FreeCAD wrote far more output than expected and was stopped.",
                details={**tail, "reason": "output_limit"},
                diagnostics=diagnostics,
            )
        if result.cancelled:
            return ResultEnvelope.fail(
                ErrorCode.EXECUTION_FAILED,
                "The operation was cancelled and FreeCAD was stopped."
                if left is None
                else PROCESS_LEFT_AFTER_CANCEL,
                details={**tail, "reason": "cancelled"},
                diagnostics=diagnostics,
            )
        if result.timed_out:
            return ResultEnvelope.fail(
                ErrorCode.EXECUTION_TIMEOUT,
                f"FreeCAD did not finish within {self._effective_timeout():g} s and was stopped."
                if left is None
                else PROCESS_LEFT_AFTER_TIMEOUT,
                details=tail,
                diagnostics=diagnostics,
            )
        return None

    @staticmethod
    def _no_response(
        result: LaunchResult, diagnostics: Diagnostics
    ) -> ResultEnvelope[dict[str, Any]]:
        logger.error(
            "runtime produced no valid response file; exit=%s", result.returncode
        )
        return ResultEnvelope.fail(
            ErrorCode.CAD_PROCESS_FAILED,
            "FreeCAD did not return a valid response.",
            details=_tail(result),
            diagnostics=diagnostics,
        )

    @staticmethod
    def _check_response(
        response: RuntimeResponse,
        result: LaunchResult,
        document_path: Path,
        diagnostics: Diagnostics,
        writes_document: bool = True,
    ) -> ResultEnvelope[dict[str, Any]]:
        """Accept a well-formed response only with a passing C14 report and a readable document."""
        if not response.ok:
            code = response.error.code if response.error else ""
            known = code in {c.value for c in ErrorCode}
            details = {
                **(response.error.details if response.error else {}),
                **response.diagnostics,
            }
            return ResultEnvelope.fail(
                ErrorCode(code) if known else ErrorCode.EXECUTION_FAILED,
                response.error.message
                if response.error
                else "FreeCAD reported a failure.",
                details=details,
                diagnostics=diagnostics,
            )
        if result.returncode != 0 or response.data is None:
            return ResultEnvelope.fail(
                ErrorCode.CAD_PROCESS_FAILED,
                "FreeCAD reported success but exited abnormally.",
                details=_tail(result),
                diagnostics=diagnostics,
            )
        if not writes_document:  # inspection reports state; it does not require a pass
            return ResultEnvelope.ok_result(
                response.data, warnings=_warnings(response), diagnostics=diagnostics
            )
        report = response.data.get("validation") or {}
        checks = report.get("checks") or []
        if (
            report.get("status") != "pass"
            or not checks
            or any(c.get("status") != "pass" for c in checks)
        ):
            return ResultEnvelope.fail(
                ErrorCode.GEOMETRY_VALIDATION_FAILED,
                "The geometry did not pass validation.",
                details={"validation": report},
                diagnostics=diagnostics,
            )
        if not (document_path.is_file() and zipfile.is_zipfile(document_path)):
            return ResultEnvelope.fail(
                ErrorCode.VALIDATION_FAILED,
                "The saved document is missing or unreadable.",
                diagnostics=diagnostics,
            )
        return ResultEnvelope.ok_result(
            response.data, warnings=_warnings(response), diagnostics=diagnostics
        )
