"""Layout edit of a drawing (F33 Step 4 part 6): a ``LayoutPatch`` becomes a new revision of the same drawing.

The edit is a person's own change, so applying it is the approval (C12). It is drawn again from the part revision
the drawing was made from: moving a view never brings in a changed part. Everything the spec and the part's
measurements can tell is refused in the request; the build checks it all again. The base revision must be the
current one here and once more when the job saves.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from backend.app.auth.permissions import Action
from backend.app.jobs.store import JobStore
from backend.app.repositories.runs import DrawingSpecRepository, RevisionRepository
from backend.app.services import idempotency
from backend.app.services.drawing_sheets import JOB_KIND, DrawingSheetService
from backend.app.services.jobs import check_timeout
from common.errors import CADError, ErrorCode
from engineering.drawing_engine.build import check_spec, plan_sheet
from engineering.drawing_engine.layout_patch import LayoutPatch, apply_patch
from engineering.drawing_engine.refusals import not_moved
from engineering.drawing_engine.spec import DrawingSpec, ViewSpec


def _regrouped(drawn: Mapping[str, Any]) -> list[dict[str, str]]:
    """The warning when this change turns an older drawing into one with grouped callouts (D-056 point 8).

    The one exception to D-054, "what the change does not name stays as drawn".
    """
    holes = [
        d
        for d in drawn.get("dimensions") or []
        if d.get("kind") in ("diameter", "position")
    ]
    if not holes or any(d.get("hole_indexes") for d in holes):
        return []
    return [
        {
            "code": "DIMENSIONS_REGROUPED",
            "message": "This drawing was made before grouped hole callouts. The new revision shows equal holes as "
            "one callout, such as 4× Ø8, and each equal position once.",
        }
    ]


_DOES_NOT_FIT = ("view_outside_sheet", "views_overlap", "views_do_not_fit")


def _known_views(session: Any, scope: Any, document_id: str) -> dict[str, ViewSpec]:
    """Every view any revision of the drawing had; the newest definition of an id wins."""
    specs = DrawingSpecRepository(session, scope)
    known: dict[str, ViewSpec] = {}
    for row in RevisionRepository(session, scope).for_document(document_id):
        if (made := specs.for_revision(row.id)) is not None:
            known |= {v.id: v for v in DrawingSpec.model_validate(made.spec).views}
    return known


def placed_by_person(
    patch: LayoutPatch, drawn: dict[str, Any], spec: DrawingSpec
) -> set[str]:
    """The views whose position a person chose, in this change or an earlier one."""
    before = set(drawn.get("placed") or []) - set(patch.positions)
    now = {i for i, center in patch.positions.items() if center is not None}
    return (before | now) & set(spec.layout)


def _fit(
    spec: DrawingSpec, shape: dict[str, Any], placed: set[str], moved: Collection[str]
) -> tuple[DrawingSpec, list[str]]:
    """``spec`` if its layout fits; else with the app's own positions that no longer fit left open.

    More notes make the area for views smaller, and the app likes to use the corner. A view it placed itself is
    placed again (the returned ids); a position a person chose is never changed: that is refused.
    """
    try:
        plan_sheet(spec, shape)
        return spec, []
    except CADError as exc:
        details = exc.details or {}
        outside = set(details.get("views") or [])
        free = outside & set(spec.layout) - placed
        if details.get("reason") != "view_outside_sheet" or free != outside:
            raise _name_placed(exc, spec, placed, moved) from exc
    kept = {i: c for i, c in spec.layout.items() if i not in outside}
    spec = spec.model_copy(update={"layout": kept})
    try:
        plan_sheet(spec, shape)
    except CADError as exc:
        raise _name_placed(exc, spec, placed, moved) from exc
    return spec, sorted(outside)


def _name_placed(
    exc: CADError, spec: DrawingSpec, placed: set[str], moved: Collection[str]
) -> CADError:
    """The same refusal; when the layout does not fit, it also names the views that were placed by hand.

    ``details.placed`` has all of them; the text names those placed before, not the ones ``moved`` by this change.
    """
    details = exc.details or {}
    if not placed or details.get("reason") not in _DOES_NOT_FIT:
        return exc
    before = placed - set(moved)
    return CADError(
        exc.code,
        f"{exc.message} {not_moved(before, spec)}" if before else exc.message,
        details={**details, "placed": sorted(placed)},
    )


def apply_layout(
    sheets: DrawingSheetService,
    project_id: str,
    name: str,
    patch: LayoutPatch,
    key: str | None,
) -> tuple[dict[str, Any], bool]:
    """Check the patch against the current drawing and queue the build of its next revision."""
    runtime = sheets.runtime
    scope = sheets.projects.scope(project_id, Action.DRAWING_EDIT)

    def create() -> tuple[str, dict[str, Any]]:
        with runtime.session_factory() as session:
            doc, row, made = sheets._drawing(
                session, scope, name, patch.base_revision_id
            )
            if doc.head_revision_id != row.id:
                raise CADError(
                    ErrorCode.CONFLICT,
                    "The drawing has a newer revision than the one this change was made on. Load it and try again.",
                    details={"reason": "stale_base", "head": doc.head_revision_id},
                )
            _, _, why = sheets._staleness(session, scope, made)
            if why == "source_missing":
                raise CADError(
                    ErrorCode.DOCUMENT_NOT_FOUND,
                    "The part this drawing was made from no longer exists, so it cannot be drawn again.",
                    details={"reason": why},
                )
            old = DrawingSpec.model_validate(made.spec)
            drawn = (row.validation_report or {}).get("sheet") or {}
            known = _known_views(session, scope, doc.id)
            document, base = doc.name, row.id
            adapter_id = doc.adapter_id or runtime.default_adapter
        spec = apply_patch(
            old,
            patch,
            drawn_scale=float(drawn["scale"]),
            drawn_centers=drawn["layout"],
            known_views=known,
            placed_views=drawn.get("placed") or [],
        )
        check_spec(spec)
        sheets._capable(adapter_id, {v.kind for v in spec.views})
        source = {
            "document": spec.source_document,
            "revision_id": spec.source_revision_id,
        }
        placed = placed_by_person(patch, drawn, spec)
        shape = sheets._measure(scope, source, adapter_id)
        spec, again = _fit(spec, shape, placed, patch.positions)
        job = JobStore(runtime.session_factory).create(
            scope,
            request_id=None,
            command={
                "action": "start",
                "document": document,
                "adapter_id": adapter_id,
                "spec": spec.model_dump(mode="json"),
                "base_revision_id": base,
                "placed": sorted(placed),
            },
            timeout_seconds=check_timeout(None),
            kind=JOB_KIND,
        )
        runtime.job_queue().submit(job.id)
        return job.id, {
            "job_id": job.id,
            "drawing_name": document,
            "base_revision_id": base,
            "spec_hash": spec.spec_hash,
            "placed_again": again,
            "warnings": _regrouped(drawn),
        }

    return idempotency.run_once(
        runtime.session_factory,
        project_id,
        "drawing_layout",
        key,
        {**patch.model_dump(mode="json"), "document": name},
        create,
    )
