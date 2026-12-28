"""Drawing sheets (F33 Step 4 part 5): options, create, read and preview of a drawing made from a part revision.

``create`` only checks the request and queues a ``drawing_build`` job (``backend.app.jobs.drawing_build``); the CAD
work runs in the worker. A drawing is an ordinary document of type ``drawing``. Its spec and its link to the part
revision are rows (D-051); what was drawn (views, dimensions, checks) and the preview's checksum are in the
revision's stored report. The files are found by ids the server generated, never by a name from the request.
"""

from __future__ import annotations

import hashlib
import shutil
from typing import Any

from pydantic import ValidationError

from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.jobs.store import JobStore
from backend.app.repositories.base import Scope, not_found
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import (
    DocumentRepository,
    DrawingSpecRepository,
    RevisionRepository,
)
from backend.app.services import idempotency
from backend.app.services.documents import revision_view
from backend.app.services.jobs import check_timeout
from backend.app.services.projects import ProjectService
from backend.app.services.sheet_files import cad_workspace, preview_path
from cad_adapters.base import (
    DocumentImporter,
    DocumentRef,
    OperationRequest,
)
from common.cancellation import PROCESS_LEFT_AFTER_TIMEOUT, CancelToken, use_token
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from engineering.drawing_engine.build import DETAIL_RATIOS, check_spec
from engineering.drawing_engine.layout import LayoutError
from engineering.drawing_engine.models import (
    LAYOUT_RULES,
    MAX_HOLES_DIMENSIONED,
    SHEET_SIZES_MM,
    STANDARD_SCALES,
    scale_label,
)
from engineering.drawing_engine.plan import callout_widths, plan_grouped_dimensions
from engineering.drawing_engine.proposals import propose_views
from engineering.drawing_engine.sheet_layout import SheetView, layout_sheet
from engineering.drawing_engine.spec import DrawingSpec
from engineering.drawing_engine.standards import default_projection
from engineering.drawing_engine.titleblock import (
    GENERAL_TOLERANCES,
    MAX_FIELD_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_NOTES,
    REQUIRED_FIELDS,
)
from storage.revisions.paths import check_name

JOB_KIND = "drawing_build"
SPEC_FIELDS = ("standard", "projection", "sheet", "scale", "views", "title_block", "notes", "layout")  # fmt: skip
PROJECTIONS = {"ISO": ["first_angle", "third_angle"], "ASME": ["third_angle"]}
BASE_VIEWS = ("front", "top", "left", "isometric")
# Read from the source by the server, so a person is not asked for them.
FILLED_FIELDS = ("source_part", "source_sha256", "source_revision")
MAX_MEASURED = 64  # measurements kept in memory; a revision never changes
_NEEDED = ("inspect_shape", "create_drawing", "add_view", "add_dimension", "add_annotation", "set_title_block", "export_drawing")  # fmt: skip
_BY_KIND = {"section": "add_section_view", "detail": "add_detail_view"}


def envelope_data(result: Any) -> dict[str, Any]:
    """The data of a successful adapter call; a failed one becomes a ``CADError`` with its own code."""
    if result.ok and result.data is not None:
        return result.data
    error = result.error
    raise CADError(
        ErrorCode(error.code) if error else ErrorCode.EXECUTION_FAILED,
        error.message if error else "The CAD adapter gave no result.",
        details=dict(error.details) if error else None,
        retryable=error.retryable if error else None,
    )


class DrawingSheetService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    def _files(self) -> DbRevisionStore:
        return DbRevisionStore(
            self.runtime.session_factory, self.runtime.workspace / "store", self.actor
        )

    # ---- the part ---------------------------------------------------------------------
    def _source(
        self, scope: Scope, name: str, revision_id: str | None
    ) -> dict[str, Any]:
        """The part revision to draw (default: the head), as plain values."""
        with self.runtime.session_factory() as session:
            doc = self._document(session, scope, name)
            if doc.document_type == "drawing":
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "This document is a drawing. Choose the part it was made from.",
                    details={"reason": "source_is_a_drawing"},
                )
            row = self._revision(session, scope, doc, revision_id)
            return {
                "document": doc.name,
                "document_type": doc.document_type,
                "revision_id": row.id,
                "revision_number": row.number,
                "sha256": row.sha256,
            }

    @staticmethod
    def _document(session: Any, scope: Scope, name: str) -> Any:
        row = DocumentRepository(session, scope).find_by_name(
            check_name(name, "document")
        )
        if row is None:
            raise CADError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "The document does not exist in this project.",
            )
        return row

    @staticmethod
    def _revision(session: Any, scope: Scope, doc: Any, revision_id: str | None) -> Any:
        row = RevisionRepository(session, scope).get(
            revision_id or doc.head_revision_id or ""
        )
        if row.document_id != doc.id:
            raise CADError(
                ErrorCode.NOT_FOUND, "The revision does not exist in this document."
            )
        return row

    def _capable(self, adapter_id: str, kinds: set[str]) -> None:
        """Refuse an adapter that cannot make this drawing, before anything is queued."""
        missing: list[str] = []
        if not self.runtime.is_bridge(adapter_id):
            adapter = self.runtime.adapters.get(adapter_id)
            if isinstance(adapter, DocumentImporter):
                found = self.runtime.adapter(adapter_id).get_capabilities()
                needed = [*_NEEDED, *(_BY_KIND[k] for k in sorted(kinds) if k in _BY_KIND)]  # fmt: skip
                missing = [o for o in needed if not found.ok or not found.data.supports(o)]  # fmt: skip
                if not missing:
                    return
        raise CADError(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            f"The CAD adapter {adapter_id!r} cannot make this drawing"
            + (f" (missing: {', '.join(missing)})." if missing else "."),
            details={"adapter_id": adapter_id, "missing": missing},
        )

    def _measure(
        self, scope: Scope, source: dict[str, Any], adapter_id: str
    ) -> dict[str, Any]:
        """``inspect_shape`` of the stored revision. Measured once per revision and adapter.

        Runs in the request, so it is limited: ``measure_slots`` at the same time (``RATE_LIMITED`` when none gets
        free) and ``measure_timeout_seconds`` for all of it (``EXECUTION_TIMEOUT``; the CAD process is killed).
        """
        key = (source["revision_id"], adapter_id)
        cache = self.runtime.measured_shapes
        if key in cache:
            return cache[key]
        if not self.runtime.measure_slots.acquire(
            timeout=self.runtime.measure_wait_seconds
        ):
            raise CADError(
                ErrorCode.RATE_LIMITED,
                "Other parts are being measured right now. Try again in a few seconds.",
                details={"reason": "measuring_busy"},
            )
        try:
            if key not in cache:  # another request may have measured it meanwhile
                shape = self._measure_now(scope, source, adapter_id)
                while len(cache) >= MAX_MEASURED:
                    cache.pop(next(iter(cache)), None)
                cache[key] = shape
                return shape
            return cache[key]
        finally:
            self.runtime.measure_slots.release()

    def _measure_now(
        self, scope: Scope, source: dict[str, Any], adapter_id: str
    ) -> dict[str, Any]:
        name, limit = source["document"], self.runtime.measure_timeout_seconds
        stored = self._files().revision_path(
            scope.project_id, name, source["revision_id"]
        )
        token = CancelToken(limit)
        try:
            with (
                use_token(token),
                cad_workspace(self.runtime, adapter_id, new_id(IdPrefix.OPERATION)) as (
                    adapter,
                    folder,
                ),
            ):
                staged = folder / "source.FCStd"
                shutil.copyfile(stored, staged)
                envelope_data(adapter.import_document(name, staged))  # type: ignore[attr-defined]
                return envelope_data(
                    adapter.execute_operation(
                        OperationRequest(
                            operation="inspect_shape", source=DocumentRef(name=name)
                        )
                    )
                )
        except CADError as exc:
            # The killed process is reported in several ways (the connect probe too): say what happened.
            if token.stop_reason() != "timeout":
                raise
            if token.process_left is not None:
                raise CADError(
                    ErrorCode.EXECUTION_TIMEOUT,
                    PROCESS_LEFT_AFTER_TIMEOUT,
                    details={"reason": "process_left", "timeout_seconds": limit},
                ) from exc
            raise CADError(
                ErrorCode.EXECUTION_TIMEOUT,
                f"Measuring the part took longer than {limit:g} seconds and was stopped. Try again.",
                details={"reason": "measure_timeout", "timeout_seconds": limit},
            ) from exc

    # ---- options ----------------------------------------------------------------------
    def options(
        self,
        project_id: str,
        name: str,
        revision_id: str | None,
        adapter_id: str | None,
        standard: str,
        sheet: str,
    ) -> dict[str, Any]:
        """What can be chosen for a drawing of this part, and the views the app proposes with their reasons."""
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        source = self._source(scope, name, revision_id)
        adapter_id = adapter_id or self.runtime.default_adapter
        self._capable(adapter_id, set())
        shape = self._measure(scope, source, adapter_id)
        box = shape["body"].get("bounding_box_mm") or {}
        scale = self._fitting_scale(shape, standard, sheet)
        # Without a scale that fits, details are judged at the smallest one; nothing is hidden from the person.
        found = propose_views(
            shape,
            sheet_scale=scale or min(STANDARD_SCALES),
            standard=standard,  # type: ignore[arg-type]
            views=BASE_VIEWS,
        )
        return {
            "source": source,
            "adapter_id": adapter_id,
            "part": {
                "size_mm": box.get("size"),
                "solid_count": shape["body"].get("solid_count"),
                "hole_count": len(shape["body"].get("holes") or []),
                # D-059: a new drawing dimensions at most this many holes; ``holes_truncated`` says what was not measured.
                "holes_dimensioned_max": MAX_HOLES_DIMENSIONED,
                "holes_truncated": shape["body"].get("holes_truncated"),
            },
            "standards": [
                {"id": s, "projections": p, "suggested_projection": default_projection(s)}
                for s, p in PROJECTIONS.items()
            ],
            "sheets": [
                {"id": k, "width_mm": w, "height_mm": h}
                for k, (w, h) in SHEET_SIZES_MM.items()
            ],
            "scales": ["auto", *({"value": s, "label": scale_label(s)} for s in STANDARD_SCALES)],
            "detail_scales": list(DETAIL_RATIOS),
            "directions": ["front", "top", "right", "left", "isometric"],
            "title_block": {
                "required": [f for f in REQUIRED_FIELDS if f not in FILLED_FIELDS],
                "optional": ["general_tolerance", "material", "approved_by", "source_revision"],
                "general_tolerances": list(GENERAL_TOLERANCES),
                "max_length": MAX_FIELD_LENGTH,
            },
            "notes": {"max_count": MAX_NOTES, "max_length": MAX_NOTE_LENGTH},
            "proposed": {
                "standard": standard,
                "sheet": sheet,
                "scale": None if scale is None else {"value": scale, "label": scale_label(scale)},
                "views": [
                    {
                        "id": d,
                        "kind": "isometric" if d == "isometric" else "orthographic",
                        "direction": d,
                        "show_hidden": False,
                    }
                    for d in BASE_VIEWS
                ],
                "proposals": [p.model_dump(mode="json") for p in found.proposals],
            },
            "drawing_name": f"{source['document']}_drw",
        }  # fmt: skip

    @staticmethod
    def _fitting_scale(
        shape: dict[str, Any], standard: str, sheet: str
    ) -> float | None:
        """The scale ``auto`` would take for the four base views, or ``None`` when no standard scale fits."""
        size = (shape["body"].get("bounding_box_mm") or {}).get("size")
        if not size:
            return None
        views = [
            SheetView(d, "isometric" if d == "isometric" else "orthographic", d)
            for d in BASE_VIEWS
        ]
        dims = plan_grouped_dimensions(shape, list(BASE_VIEWS)).dimensions
        try:
            return layout_sheet(
                sheet,
                size,
                views,
                "auto",
                projection=default_projection(standard),  # type: ignore[arg-type]
                dimensions=[(d.view, d.kind, d.axis) for d in dims],
                callouts=callout_widths(dims, standard),  # type: ignore[arg-type]
            ).scale
        except LayoutError:
            return None

    # ---- create -----------------------------------------------------------------------
    def create(
        self, project_id: str, name: str, body: dict[str, Any], key: str | None
    ) -> tuple[dict[str, Any], bool]:
        """Check the request and queue the build. The server fills in the source revision and its checksum."""
        scope = self.projects.scope(project_id, Action.DRAWING_CREATE)

        def create() -> tuple[str, dict[str, Any]]:
            source = self._source(scope, name, body.get("revision_id"))
            target = body.get("drawing_name") or f"{source['document']}_drw"
            check_name(target, "drawing")
            timeout = check_timeout(body.get("timeout_seconds"))
            spec = self._spec(body, source)
            with self.runtime.session_factory() as session:
                if DocumentRepository(session, scope).find_by_name(target) is not None:
                    raise CADError(
                        ErrorCode.CONFLICT,
                        f"A document named {target!r} already exists. Choose another drawing name.",
                        details={"reason": "name_used", "document": target},
                    )
            adapter_id = body.get("adapter_id") or self.runtime.default_adapter
            self._capable(adapter_id, {v.kind for v in spec.views})
            job = JobStore(self.runtime.session_factory).create(
                scope,
                request_id=None,
                command={
                    "action": "start",
                    "document": target,
                    "adapter_id": adapter_id,
                    "spec": spec.model_dump(mode="json"),
                },
                timeout_seconds=timeout,
                kind=JOB_KIND,
            )
            self.runtime.job_queue().submit(job.id)
            return job.id, {
                "job_id": job.id,
                "drawing_name": target,
                "source": source,
                "spec_hash": spec.spec_hash,
            }

        return idempotency.run_once(
            self.runtime.session_factory,
            project_id,
            "drawing_sheet",
            key,
            {**body, "source_document": name},
            create,
        )

    @staticmethod
    def _spec(body: dict[str, Any], source: dict[str, Any]) -> DrawingSpec:
        try:
            spec = DrawingSpec.model_validate(
                {
                    "drawing_spec_version": "1",
                    "source_document": source["document"],
                    "source_revision_id": source["revision_id"],
                    "source_sha256": source["sha256"],
                    **{k: body[k] for k in SPEC_FIELDS if k in body},
                    "hole_limit": MAX_HOLES_DIMENSIONED,  # D-059: of a new drawing, not a choice
                    "layout_rules": LAYOUT_RULES,  # D-060, the same
                }
            )
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first["loc"])
            message = str(first["msg"]).removeprefix("Value error, ")
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                f"The drawing request is not valid: {where + ': ' if where else ''}{message}",
                details={"field": where},
            ) from None
        check_spec(spec)
        return spec

    # ---- read -------------------------------------------------------------------------
    def sheet(
        self, project_id: str, name: str, revision_id: str | None
    ) -> dict[str, Any]:
        """The drawing of a revision (default: the head): what was asked, what was drawn, and the checks."""
        scope = self.projects.scope(project_id, Action.DOCUMENT_READ)
        with self.runtime.session_factory() as session:
            doc, row, made = self._drawing(session, scope, name, revision_id)
            report = row.validation_report or {}
            drawn = report.get("sheet") or {}
            spec = made.spec
            source, stale, why = self._staleness(session, scope, made)
            return {
                "document": doc.name,
                "document_type": doc.document_type,
                "revision": revision_view(row),
                "is_head": doc.head_revision_id == row.id,
                "source": source,
                "stale": stale,
                "stale_reason": why,
                "spec_hash": made.spec_hash,
                "standard": made.standard,
                "projection": made.projection,
                "sheet": made.sheet,
                "scale": {"requested": spec["scale"], "drawn": made.scale_text},
                "requested_views": spec["views"],
                "views": drawn.get("views", []),
                "dimensions": drawn.get("dimensions", []),
                "skipped": drawn.get("skipped", []),
                "layout": drawn.get("layout", {}),
                # D-058: from the stored report, never measured again; null on a drawing saved before.
                "layout_frames": drawn.get("layout_frames"),
                "layout_area": drawn.get("layout_area"),
                "title_block": spec["title_block"],
                "title_block_unfilled": drawn.get("titleblock_unfilled", []),
                "notes": spec["notes"],
                "validation": {
                    "status": row.validation_status,
                    "checks": report.get("checks", []),
                },
                "warnings": report.get("warnings", []),
                "preview_url": f"/api/v1/projects/{project_id}/documents/{doc.name}/sheet/preview.svg?revision={row.id}",
            }

    def _drawing(
        self, session: Any, scope: Scope, name: str, revision_id: str | None
    ) -> tuple[Any, Any, Any]:
        doc = self._document(session, scope, name)
        row = self._revision(session, scope, doc, revision_id)
        made = DrawingSpecRepository(session, scope).for_revision(row.id)
        if made is None:
            raise CADError(ErrorCode.NOT_FOUND, "This document is not a drawing.")
        return doc, row, made

    @staticmethod
    def _staleness(
        session: Any, scope: Scope, made: Any
    ) -> tuple[dict[str, Any], bool, str | None]:
        """The source, and whether its current revision still has the content the drawing was made from."""
        source = {
            "document": made.spec["source_document"],
            "revision_id": made.source_revision_id,
            "sha256": made.source_sha256,
            "current_revision_id": None,
        }
        try:
            part = DocumentRepository(session, scope).get(made.source_document_id)
            head = RevisionRepository(session, scope).get(part.head_revision_id or "")
        except CADError:  # the part was deleted
            return source, True, "source_missing"
        source["current_revision_id"] = head.id
        changed = head.sha256 != made.source_sha256
        return source, changed, "source_changed" if changed else None

    def preview(
        self, project_id: str, name: str, revision_id: str | None
    ) -> tuple[bytes, str]:
        """The stored preview SVG and its checksum, compared first (ADR D-052: ``artifact.download``)."""
        scope = self.projects.scope(project_id, Action.ARTIFACT_DOWNLOAD)
        with self.runtime.session_factory() as session:
            _, row, _ = self._drawing(session, scope, name, revision_id)
            stored = (row.validation_report or {}).get("preview")
        if not stored:
            raise not_found("preview")
        path = preview_path(self.runtime, scope.project_id, stored["id"])
        data = path.read_bytes() if path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != stored["sha256"]:
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "The preview file is missing or failed its integrity check.",
                details={"reason": "CHECKSUM_MISMATCH"},
            )
        return data, stored["sha256"]
