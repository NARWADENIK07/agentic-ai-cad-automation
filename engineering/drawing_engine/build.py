"""Build one drawing from a ``DrawingSpec`` through a CAD adapter (F33 Step 4 part 3).

``build_drawing`` runs registered drawing operations, one after another, and returns what they made. It knows no
database and **saves nothing**: the caller decides whether the result becomes a revision, and removes the
workspace files of a failed build. The source part is only read: its file is copied into the adapter's
workspace, and its checksum is compared with the spec before and after the build.

Any refused operation, failed check or unreadable file raises ``CADError`` with ``details.stage``; there is no
partial result. Everything the spec alone can get wrong is refused before the first CAD process.

Units: part mm, sheet mm. The scale and every position come from ``sheet_layout`` (never ``auto``).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cad_adapters.base import (
    BatchExecutor,
    CADAdapter,
    DocumentImporter,
    DocumentRef,
    ExportRequest,
    OperationRequest,
    batch_executor,
)
from common.errors import CADError, ErrorCode
from engineering.drawing_engine.layout import VIEW_AXES, LayoutError, view_point
from engineering.drawing_engine.models import scale_label
from engineering.drawing_engine.plan import (
    PlannedDimension,
    callout_widths,
    plan_grouped_dimensions,
    within_hole_limit,
)
from engineering.drawing_engine.proposals import HOLE_VIEW_BY_AXIS, axis_index, hidden_from  # fmt: skip
from engineering.drawing_engine.refusals import layout_refusal
from engineering.drawing_engine.sheet_layout import SheetLayout, SheetView, layout_sheet
from engineering.drawing_engine.spec import DrawingSpec, ViewSpec
from engineering.drawing_engine.synth import SECTION_DIRECTION
from engineering.drawing_engine.titleblock import (
    REQUIRED_FIELDS,
    build_title_block,
    validate_notes,
)

STAGES: tuple[str, ...] = (
    "source",
    "layout",
    "sheet",
    "views",
    "sections",
    "details",
    "dimensions",
    "annotations",
    "title_block",
    "export",
)
DETAIL_RATIOS = (2.0, 5.0, 10.0)
# Which way each section looks: the cut normal reversed (the runtime's own rule).
_SIGHT = {"x": (-1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, -1.0)}
_OPTIONAL_FIELDS = ("general_tolerance", "material", "approved_by")
_FROM_SOURCE = ("source_part", "source_sha256")
_HOLE = re.compile(r"^hole_(0|[1-9]\d{0,4})$")


@dataclass(frozen=True)
class DrawingResult:
    """A finished, checked drawing that is not saved anywhere yet.

    ``native_file`` is the drawing document and ``preview_file`` its SVG, both in the adapter's workspace.
    ``validation`` is the C14 report of the export, ``status`` ``pass`` or ``warn``.
    """

    document: str
    native_file: str
    preview_file: str | None
    preview_sha256: str
    spec_hash: str
    layout: SheetLayout
    validation: dict[str, Any]
    report: dict[str, Any]
    warnings: list[dict[str, Any]] = field(default_factory=list)
    operation_ids: list[str] = field(default_factory=list)


def _bad(message: str, reason: str, **details: Any) -> CADError:
    return CADError(
        ErrorCode.INVALID_PARAMETERS, message, details={"reason": reason, **details}
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# ---- the spec on its own, before any CAD process


def title_fields(spec: DrawingSpec) -> dict[str, str]:
    """The fields for ``set_title_block``. A missing or bad one is refused by name; none is made up.

    ``source_revision`` is the source revision's id unless the person gave a readable one.
    """
    given = {k: v for k, v in spec.title_block.items() if v.strip()}
    allowed = (set(REQUIRED_FIELDS) - set(_FROM_SOURCE)) | set(_OPTIONAL_FIELDS)
    unknown = sorted(set(spec.title_block) - allowed)
    if unknown:
        raise _bad(
            f"The title block has no field {unknown[0]!r}.",
            "unknown_title_field",
            fields=unknown,
        )
    fields = {"source_revision": spec.source_revision_id, **given}
    missing = [f for f in REQUIRED_FIELDS if f not in fields and f not in _FROM_SOURCE]
    if missing:
        raise _bad(
            f"The title block needs {', '.join(f.replace('_', ' ') for f in missing)}.",
            "missing_title_field",
            fields=missing,
        )
    try:
        build_title_block(
            {
                **fields,
                "source_part": spec.source_document,
                "source_sha256": spec.source_sha256,
            },
            projection=spec.projection,
            standard=spec.standard,
            scale_label=scale_label(1.0),
            **{k: fields[k] for k in _OPTIONAL_FIELDS if k in fields},
        )
    except ValueError as exc:
        raise _bad(str(exc), "bad_title_field") from None
    return fields


def check_spec(spec: DrawingSpec) -> None:
    """Refuse what the drawing operations cannot do, from the spec alone."""
    title_fields(spec)
    try:
        validate_notes(spec.notes)
    except ValueError as exc:
        raise _bad(str(exc), "bad_note") from None
    plain = {v.id: v for v in spec.views if v.kind in ("orthographic", "isometric")}
    seen: set[str] = set()
    for v in plain.values():
        if v.direction in seen:
            raise _bad(
                f"The {v.direction} view is in the drawing twice.",
                "duplicate_direction",
                view=v.id,
            )
        seen.add(str(v.direction))
    for v in spec.views:
        if v.base_view is None:
            continue
        base = plain[v.base_view]
        if base.kind != "orthographic":
            raise _bad(
                f"The base view of {v.id!r} must be a front, top or side view.",
                "base_view_not_plain",
                view=v.id,
            )
        if v.show_hidden:
            raise _bad(
                f"View {v.id!r}: a {v.kind} view cannot show hidden lines.",
                "hidden_lines_not_available",
                view=v.id,
            )
        if v.cut is not None and v.cut.axis not in VIEW_AXES[str(base.direction)]:
            raise _bad(
                f"The {base.direction} view cannot show the cut of {v.id!r} edge-on.",
                "base_view_not_edge_on",
                view=v.id,
            )
        if v.kind == "detail" and v.scale not in DETAIL_RATIOS:
            raise _bad(
                f"The detail {v.id!r} must be drawn at 2:1, 5:1 or 10:1.",
                "detail_ratio",
                view=v.id,
            )


# ---- the part's measurements


def _hole_index(feature: str | None, holes: list[dict[str, Any]], view: str) -> int:
    found = _HOLE.match(feature or "")
    if found is None or int(found.group(1)) >= len(holes):
        raise _bad(
            f"View {view!r}: the part has no feature {feature!r}.",
            "unknown_feature",
            view=view,
            holes=len(holes),
        )
    return int(found.group(1))


def _shows_a_hole(direction: str, holes: list[dict[str, Any]]) -> bool:
    """True when the plain view sees at least one hole as a circle, so it gets center marks."""
    plain = "right" if direction == "left" else direction
    return any(
        (axis := axis_index(tuple(h["axis"]))) is not None
        and HOLE_VIEW_BY_AXIS[axis] == plain
        and not hidden_from(h, direction)
        for h in holes
    )


def _lead_first(d: PlannedDimension, holes: list[dict[str, Any]]) -> PlannedDimension:
    """A callout with the hole its leader goes to first: the one nearest the right side of the view (D-060)."""
    if d.kind != "diameter" or not d.hole_indexes:
        return d

    def place(k: int) -> tuple[float, float, int]:
        x, y = view_point(d.view, [float(c) for c in holes[k]["center_mm"]])
        return (round(x, 3), round(y, 3), -k)

    lead = max(d.hole_indexes, key=place)
    rest = [k for k in d.hole_indexes if k != lead]
    return d.model_copy(update={"hole_index": lead, "hole_indexes": [lead, *rest]})


@dataclass(frozen=True)
class _Plan:
    layout: SheetLayout
    dimensions: list[PlannedDimension]  # ``view`` is the view id
    holes: dict[str, int]  # section or detail view id -> hole index


def plan_sheet(spec: DrawingSpec, shape: Mapping[str, Any]) -> _Plan:
    """Dimensions, scale and positions for ``spec`` from the part's measurements (``inspect_shape`` data)."""
    body = shape.get("body") or {}
    box, holes = body.get("bounding_box_mm"), list(body.get("holes") or [])
    if not box:
        raise CADError(
            ErrorCode.INVALID_OPERATION,
            "The part has no measured size, so no drawing can be laid out.",
            details={"reason": "no_bounding_box"},
        )
    low, high = box["min"], box["max"]
    size = [float(b) - float(a) for a, b in zip(low, high, strict=True)]
    middle = [(float(a) + float(b)) / 2 for a, b in zip(low, high, strict=True)]
    by_id = {v.id: v for v in spec.views}
    id_of = {v.direction: v.id for v in spec.views if v.direction is not None}
    planned = plan_grouped_dimensions(dict(shape), list(id_of), limit=spec.hole_limit)
    dimensions = [
        (_lead_first(d, holes) if spec.layout_rules >= 2 else d).model_copy(
            update={"view": id_of[d.view]}
        )
        for d in planned.dimensions
    ]
    views: list[SheetView] = []
    indexes: dict[str, int] = {}
    for v in spec.views:
        if v.direction is not None:
            views.append(SheetView(v.id, v.kind, v.direction))
            continue
        base = str(by_id[str(v.base_view)].direction)
        if v.cut is not None:
            index = _hole_index(v.cut.feature, holes, v.id)
            views.append(
                SheetView(
                    v.id,
                    "section",
                    SECTION_DIRECTION[v.cut.axis][0],
                    v.base_view,
                    toward=view_point(base, _SIGHT[v.cut.axis]),
                )
            )
            # The length of the bore the section was made for, compared with the part's own measurement.
            dimensions.append(
                PlannedDimension(
                    id=f"{v.id}_depth",
                    view=v.id,
                    kind="depth",
                    axis=None,
                    expected_mm=round(float(holes[index]["depth_mm"]), 6),
                    source="measured",
                    hole_index=index,
                )
            )
        else:
            index = _hole_index(v.anchor, holes, v.id)
            offset = [
                float(c) - m
                for c, m in zip(holes[index]["center_mm"], middle, strict=True)
            ]
            views.append(
                SheetView(
                    v.id,
                    "detail",
                    base,
                    v.base_view,
                    anchor_mm=view_point(base, offset),
                    detail_mm=2 * float(v.radius_mm or 0) * float(v.scale or 0),
                )
            )
        indexes[v.id] = index
    ratios = [float(v.scale) for v in spec.views if v.kind == "detail" and v.scale]
    limit = min(ratios) if ratios else None
    if limit is not None and spec.scale != "auto" and float(spec.scale) >= limit:
        raise _bad(
            "A detail view must be larger than the rest of the sheet. Choose a smaller scale, or hide the detail view.",
            "ratio_not_larger",
            sheet_scale=spec.scale,
        )
    try:
        layout = layout_sheet(
            spec.sheet,
            size,
            views,
            spec.scale,
            projection=spec.projection,
            dimensions=[(d.view, d.kind, d.axis) for d in dimensions],
            note_count=len(spec.notes),
            positions=spec.layout,
            below=limit,
            callouts=callout_widths(dimensions, spec.standard)
            if spec.layout_rules >= 2
            else None,
        )
    except LayoutError as exc:
        raise _bad(
            layout_refusal(exc, spec),
            exc.reason,
            views=exc.view_ids,
            sheet=spec.sheet,
        ) from None
    return _Plan(layout, dimensions, indexes)


# ---- the build


class _Runner:
    """Runs operations one after another, each on the document the one before wrote.

    With an adapter that can batch (F37), ``step`` and ``enter`` between ``collect`` and ``flush`` are only noted;
    ``flush`` runs the steps together and enters each stage when the step before it is done.
    """

    def __init__(
        self, adapter: CADAdapter, prefix: str, on_stage: Callable[[str], None] | None
    ) -> None:
        self.adapter, self.prefix, self.on_stage = adapter, prefix, on_stage
        self.document: str | None = None
        self.count = 0
        self.stage = STAGES[0]
        self.operation_ids: list[str] = []
        self.batch: BatchExecutor | None = None
        self.waiting: list[str | OperationRequest] = []  # stages and steps, in order

    def enter(self, stage: str) -> None:
        if self.batch is not None:
            self.waiting.append(stage)
            return
        self.stage = stage
        if self.on_stage is not None:
            self.on_stage(stage)

    def collect(self) -> None:
        self.batch = batch_executor(self.adapter)

    def flush(self) -> None:
        """Run what was noted. A failed step or a stage callback that raises ends the batch."""
        batch, waiting, self.batch, self.waiting = self.batch, self.waiting, None, []
        if batch is None:
            return
        steps = [w for w in waiting if isinstance(w, OperationRequest)]

        def enter_next() -> None:
            """The stages up to the next step."""
            while waiting:
                item = waiting.pop(0)
                if isinstance(item, OperationRequest):
                    return
                self.enter(item)

        def on_result(index: int, envelope: Any) -> None:
            self.check(envelope, steps[index].operation)
            self.document = steps[index].target_name
            enter_next()

        enter_next()
        done = batch.execute_batch(steps, on_result)
        if len(done) != len(steps):
            raise CADError(
                ErrorCode.EXECUTION_FAILED,
                "The CAD adapter did not run every step of the drawing.",
                details={"stage": self.stage},
            )

    def check(self, envelope: Any, operation: str) -> dict[str, Any]:
        """The data of a successful envelope; a failed one becomes a ``CADError`` with its own code."""
        if envelope.ok and envelope.data is not None:
            if envelope.diagnostics.operation_id:
                self.operation_ids.append(envelope.diagnostics.operation_id)
            return envelope.data
        error = envelope.error
        raise CADError(
            ErrorCode(error.code) if error else ErrorCode.EXECUTION_FAILED,
            error.message if error else "The CAD adapter gave no result.",
            retryable=error.retryable if error else None,
            details={
                **(dict(error.details) if error else {}),
                "operation": operation,
                "stage": self.stage,
            },
        )

    def read(self, operation: str, params: dict[str, Any], source: str) -> Any:
        """A read-only operation on ``source``. Returns the envelope."""
        return self.adapter.execute_operation(
            OperationRequest(
                operation=operation, params=params, source=DocumentRef(name=source)
            )
        )

    def step(self, operation: str, params: dict[str, Any]) -> None:
        before = f"{self.prefix}_{self.count:03d}" if self.count else None
        self.count += 1
        target = f"{self.prefix}_{self.count:03d}"
        request = OperationRequest(
            operation=operation,
            params=params,
            source=DocumentRef(name=before) if before else None,
            target_name=target,
        )
        if self.batch is not None:
            self.waiting.append(request)
            return
        self.check(self.adapter.execute_operation(request), operation)
        self.document = target


def _at(point: tuple[float, float]) -> dict[str, Any]:
    return {axis: {"value": v, "unit": "mm"} for axis, v in zip("xy", point)}


def build_drawing(
    spec: DrawingSpec,
    adapter: CADAdapter,
    source_file: Path,
    *,
    prefix: str = "sheet",
    on_stage: Callable[[str], None] | None = None,
) -> DrawingResult:
    """Build, export and check the drawing of ``spec``. Raises ``CADError``; saves nothing.

    ``source_file`` is a copy of the source revision. The part is placed in the adapter's workspace under its own
    name (``spec.source_document``, shown in the title block), so **each build needs a workspace of its own**; a
    name that is already there is ``CONFLICT``. ``prefix`` names the drawing's documents. ``on_stage`` is
    called with each name of ``STAGES`` before it starts, and may raise to stop the build. With an adapter that
    batches (F37, D-088) the first step of a stage may have begun already; if ``on_stage`` raises, it is killed.
    """
    run = _Runner(adapter, prefix, on_stage)
    stage = run.enter

    stage("source")
    check_spec(spec)
    fields = title_fields(spec)
    if not isinstance(adapter, DocumentImporter):
        raise CADError(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            "This CAD adapter cannot load a stored part for a drawing.",
        )

    def same_source() -> None:
        if not source_file.is_file() or _sha256(source_file) != spec.source_sha256:
            raise CADError(
                ErrorCode.CONFLICT,
                "The source part is not the revision this drawing was asked for.",
                details={"reason": "source_checksum", "stage": run.stage},
            )

    same_source()
    part = spec.source_document
    run.check(adapter.import_document(part, source_file), "import_document")
    shape = run.check(run.read("inspect_shape", {}, part), "inspect_shape")
    shape = within_hole_limit(shape, spec.hole_limit)

    stage("layout")
    plan = plan_sheet(spec, shape)
    centers = plan.layout.centers

    run.collect()
    stage("sheet")
    run.step(
        "create_drawing",
        {
            "source_document": part,
            "sheet": spec.sheet,
            "standard": spec.standard,
            "projection": spec.projection,
            "scale": plan.layout.scale,
            "title": fields["title"],
            "hole_limit": spec.hole_limit,
            "layout_rules": spec.layout_rules,
        },
    )

    def of(kind: str) -> list[ViewSpec]:
        return [v for v in spec.views if v.kind == kind]

    stage("views")
    for v in (*of("orthographic"), *of("isometric")):
        run.step(
            "add_view",
            {
                "view_id": v.id,
                "direction": v.direction,
                "show_hidden": v.show_hidden,
                "position": _at(centers[v.id]),
            },
        )
    stage("sections")
    for v in of("section"):
        assert v.cut is not None
        run.step(
            "add_section_view",
            {
                "view_id": v.id,
                "base_view": v.base_view,
                "cut": {"hole_index": plan.holes[v.id], "axis": v.cut.axis},
                "label": v.label,
                "position": _at(centers[v.id]),
            },
        )
    stage("details")
    for v in of("detail"):
        run.step(
            "add_detail_view",
            {
                "view_id": v.id,
                "base_view": v.base_view,
                "anchor": {"hole_index": plan.holes[v.id]},
                "radius_mm": v.radius_mm,
                "ratio": int(v.scale or 0),
                "label": v.label,
                "position": _at(centers[v.id]),
            },
        )
    stage("dimensions")
    for d in plan.dimensions:
        params = {
            "dimension_id": d.id,
            "view_id": d.view,
            "kind": d.kind,
            "axis": d.axis,
            "hole_index": None if d.hole_indexes else d.hole_index,
            "hole_indexes": d.hole_indexes,
            "expected_mm": d.expected_mm,
        }
        run.step("add_dimension", {k: x for k, x in params.items() if x is not None})
    stage("annotations")
    holes = list(shape["body"].get("holes") or [])
    for v in of("orthographic"):
        if _shows_a_hole(str(v.direction), holes):
            run.step("add_annotation", {"kind": "center_marks", "view_id": v.id})
    for note in spec.notes:
        run.step("add_annotation", {"kind": "note", "text": note})
    stage("title_block")
    run.step("set_title_block", {"fields": fields})
    run.flush()

    stage("export")
    document = str(run.document)
    exported = run.read("export_drawing", {"format": "SVG", "name": prefix}, document)
    data = run.check(exported, "export_drawing")
    validation = data.get("validation") or {}
    # The adapter's verdict is not taken on trust: the status must follow from the checks themselves.
    checks = validation.get("checks") or []
    if not checks or any(c.get("status") not in ("pass", "warn") for c in checks):
        raise CADError(
            ErrorCode.GEOMETRY_VALIDATION_FAILED,
            "The drawing did not pass its checks.",
            details={
                "stage": run.stage,
                "failed_checks": [
                    c.get("id")
                    for c in checks
                    if c.get("status") not in ("pass", "warn")
                ],
            },
        )
    native = run.check(
        adapter.export_document(
            ExportRequest(document=DocumentRef(name=document), target_format="FCStd")
        ),
        "export_document",
    )
    preview, native_file = data.get("file"), str(native.get("file") or "")
    # A simulated adapter writes no files (it says so); a real one must have written both.
    if not data.get("simulated"):
        written = Path(str(preview))
        if not written.is_file() or _sha256(written) != data["sha256"]:
            raise CADError(
                ErrorCode.EXPORT_FAILED,
                "The preview file is missing or changed.",
                details={"reason": "preview_integrity", "stage": run.stage},
            )
        if not Path(native_file).is_file():
            raise CADError(
                ErrorCode.EXPORT_FAILED,
                "The adapter wrote no drawing document.",
                details={"reason": "no_native_file", "stage": run.stage},
            )
    same_source()
    return DrawingResult(
        document=document,
        native_file=native_file,
        preview_file=preview,
        preview_sha256=data["sha256"],
        spec_hash=spec.spec_hash,
        layout=plan.layout,
        validation={
            "status": "warn" if any(c["status"] == "warn" for c in checks) else "pass",
            "checks": checks,
        },
        report=data.get("report") or {},
        warnings=[w.model_dump(mode="json") for w in exported.warnings],
        operation_ids=run.operation_ids,
    )
