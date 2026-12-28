"""Dimension planning and layout from a C15 inspection (F24, ADR D-035).

Nothing is invented: every planned dimension carries the value measured on the source document,
and an item that cannot be dimensioned is listed in ``skipped`` with a reason. Pure functions.

Views (model X right, Y up in the top view, Z up in the front view; the projection only decides where they lie):

* ``top`` looks down -Z: shows X (horizontal) and Y (vertical); holes with a Z axis are circles.
* ``front`` looks along +Y: shows X (horizontal) and Z (vertical).
* ``right`` looks along -X: shows Y (horizontal) and Z (vertical).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# Re-exported for F24 importers (synth, mock, tests). Defined in layout.py since F33 2c.
from engineering.drawing_engine.layout import (  # noqa: F401
    DIM_STEP_MM,
    GAP_MM,
    VIEW_AXES,
    layout_views,
    view_extent as _extent,
)
from engineering.drawing_engine.proposals import (
    HOLE_VIEW_BY_AXIS,
    axis_index,
    body_extent,
    hidden_from,
    is_through,
    view_that_shows,
)
from engineering.drawing_engine.models import (
    MAX_HOLES_DIMENSIONED,
    SHEET_SIZES_MM,
    STANDARD_SCALES,
    DimensionKind,
    DimensionSource,
    Projection,
    SkippedItem,
    Standard,
)
from engineering.drawing_engine.callouts import text_width
from engineering.drawing_engine.primitives import TEXT_MM
from engineering.drawing_engine.standards import hole_callout

# For each model axis: (view, drawn axis in that view), in order of preference.
AXIS_VIEWS: dict[str, tuple[tuple[str, str], ...]] = {
    "x": (("top", "x"), ("front", "x")),
    "y": (("top", "y"), ("right", "x")),
    "z": (("front", "y"), ("right", "y")),
}
ZERO_AXIS_TOL = 1e-6


def over_limit_reason(limit: int) -> str:
    """Why a hole beyond the drawing's limit has no dimensions."""
    return f"not_dimensioned: more than {limit} holes"


def within_hole_limit(inspection: dict[str, Any], limit: int) -> dict[str, Any]:
    """``inspection`` as it was measured for a drawing with ``limit`` (D-059).

    Only the first ``limit`` holes keep ``visible_from``; the hole list stays complete. A drawing with a smaller
    limit than today's is so planned and checked from the same facts as when it was made. Returns a copy.
    """
    body = inspection.get("body") or {}
    holes = list(body.get("holes") or [])
    if len(holes) <= limit or not any("visible_from" in h for h in holes[limit:]):
        return inspection
    kept = [
        h if k < limit else {n: v for n, v in h.items() if n != "visible_from"}
        for k, h in enumerate(holes)
    ]
    cut = {"field": "visible_from", "measured": limit, "total": len(holes)}
    return {**inspection, "body": {**body, "holes": kept, "holes_truncated": cut}}


class PlannedDimension(BaseModel):
    """A dimension the drawing must contain, with the value the model gives for it.

    ``count`` is the number of holes a grouped dimension stands for (1 otherwise), ``hole_indexes`` are those holes
    (D-056); ``hole_index`` is then the first of them.
    ``depth`` (F33) is drawn only on a section view.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str
    view: str
    kind: DimensionKind
    axis: str | None
    expected_mm: float
    source: DimensionSource
    hole_index: int | None = None
    hole_indexes: list[int] | None = None
    count: int = Field(default=1, ge=1)


class DimensionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimensions: list[PlannedDimension]
    skipped: list[SkippedItem]
    warnings: list[str] = []


def _size(inspection: dict[str, Any]) -> tuple[list[float], list[float]] | None:
    box = ((inspection.get("body") or {}).get("bounding_box_mm")) or None
    if not box or not box.get("min") or not box.get("max"):
        return None
    return list(box["min"]), list(box["max"])


def _hidden_skip(k: int, hole: dict[str, Any], view: str) -> SkippedItem:
    """The declared skip of a hole that ``view`` cannot show (D-050)."""
    add = (
        "the left view"
        if view_that_shows(hole) == "left"
        else "a section view through it"
    )
    return SkippedItem(
        id=f"hole_{k}",
        reason=f"hidden: the {view} view cannot show this hole as a circle; add {add} to show it",
    )


SAME_CIRCLE = (
    "on the axis of another hole of the same diameter, which has the dimensions"
)


def same_circle(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True for two bores of one diameter on one axis: the view along it shows them as one circle (D-089)."""
    if not all(h.get("axis") and h.get("center_mm") and h.get("diameter_mm") for h in (a, b)):  # fmt: skip
        return False
    delta = [float(p) - float(q) for p, q in zip(a["center_mm"], b["center_mm"])]
    along = sum(d * float(n) for d, n in zip(delta, b["axis"]))
    aside = math.dist(delta, [along * float(n) for n in b["axis"]])
    return (
        all(abs(p - q) <= ZERO_AXIS_TOL for p, q in zip(a["axis"], b["axis"]))
        and abs(float(a["diameter_mm"]) - float(b["diameter_mm"])) <= SAME_MM
        and aside <= SAME_MM
    )


def _dimensioned(
    hole: dict[str, Any], holes: list[dict[str, Any]], dims: list[PlannedDimension]
) -> bool:
    """True when ``dims`` already holds the diameter of the circle that ``hole`` is part of."""
    return any(
        d.kind == "diameter" and same_circle(hole, holes[int(d.hole_index or 0)])
        for d in dims
    )


def plan_dimensions(
    inspection: dict[str, Any],
    views: list[str],
    *,
    limit: int = MAX_HOLES_DIMENSIONED,
) -> DimensionPlan:
    """Choose the dimensions for the requested view directions from a C15 inspection.

    Overall X, Y and Z are always attempted. Holes: one diameter and one X and one Y position each
    (measured from the lower corner of the bounding box), up to ``limit``; holes beyond that, holes
    without a measured center and holes whose axis is not the view axis are skipped with a reason.

    Args:
        inspection: the ``data`` of ``inspect_document`` (C15). Read only.
        views: view directions present in the drawing (``front``, ``top``, ``right``, ``isometric``).
        limit: holes the drawing dimensions; the default is that of a new drawing (D-059).
    """
    inspection = within_hole_limit(inspection, limit)
    dims: list[PlannedDimension] = []
    skipped: list[SkippedItem] = []
    bounds = _size(inspection)
    if bounds is None:
        return DimensionPlan(
            dimensions=[],
            skipped=[
                SkippedItem(
                    id="overall",
                    reason="the source document has no measured bounding box",
                )
            ],
        )
    lo, hi = bounds
    size = {"x": hi[0] - lo[0], "y": hi[1] - lo[1], "z": hi[2] - lo[2]}
    for axis in "xyz":
        choice = next(((v, a) for v, a in AXIS_VIEWS[axis] if v in views), None)
        if choice is None:
            skipped.append(
                SkippedItem(
                    id=f"overall_{axis}",
                    reason=f"no requested view shows the {axis.upper()} direction",
                )
            )
            continue
        view, drawn_axis = choice
        dims.append(
            PlannedDimension(
                id=f"overall_{axis}",
                view=view,
                kind="length",
                axis=drawn_axis,
                expected_mm=round(size[axis], 6),
                source="measured",
            )
        )
    holes = ((inspection.get("body") or {}).get("holes")) or []
    if holes and "top" not in views:
        for k in range(len(holes)):
            skipped.append(
                SkippedItem(
                    id=f"hole_{k}",
                    reason="holes are dimensioned on the top view, which is not in the drawing",
                )
            )
        return DimensionPlan(dimensions=dims, skipped=skipped)
    for k, hole in enumerate(holes):
        hid = f"hole_{k}"
        if not hidden_from(hole, "top") and _dimensioned(hole, holes, dims):
            skipped.append(SkippedItem(id=hid, reason=SAME_CIRCLE))
            continue
        if k >= limit:
            skipped.append(
                SkippedItem(
                    id=hid,
                    reason=over_limit_reason(limit),
                )
            )
            continue
        center, axis_vec, diameter = (
            hole.get("center_mm"),
            hole.get("axis"),
            hole.get("diameter_mm"),
        )
        if not center or len(center) != 3:
            skipped.append(
                SkippedItem(id=hid, reason="the hole has no measured center")
            )
            continue
        if diameter is None or diameter <= 0:
            skipped.append(
                SkippedItem(id=hid, reason="the hole has no measured diameter")
            )
            continue
        if (
            not axis_vec
            or abs(axis_vec[0]) > ZERO_AXIS_TOL
            or abs(axis_vec[1]) > ZERO_AXIS_TOL
        ):
            skipped.append(
                SkippedItem(
                    id=hid,
                    reason="the hole axis is not parallel to Z, so the top view does not show it as a circle",
                )
            )
            continue
        if hidden_from(hole, "top"):
            skipped.append(_hidden_skip(k, hole, "top"))
            continue
        dims.append(
            PlannedDimension(
                id=f"{hid}_d",
                view="top",
                kind="diameter",
                axis=None,
                expected_mm=round(float(diameter), 6),
                source="measured",
                hole_index=k,
            )
        )
        for axis, idx in (("x", 0), ("y", 1)):
            dims.append(
                PlannedDimension(
                    id=f"{hid}_{axis}",
                    view="top",
                    kind="position",
                    axis=axis,
                    expected_mm=round(float(center[idx]) - lo[idx], 6),
                    source="derived",
                    hole_index=k,
                )
            )
    return DimensionPlan(dimensions=dims, skipped=skipped)


SAME_MM = 0.01  # holes of one callout, or of one shared position, differ by no more than this (C3, D-056)


def plan_grouped_dimensions(
    inspection: dict[str, Any],
    views: list[str],
    *,
    limit: int = MAX_HOLES_DIMENSIONED,
) -> DimensionPlan:
    """``plan_dimensions`` with grouped hole callouts (D-056): the plan of every new F33 drawing.

    Same choice of holes, same limits and skips. Identical holes share one diameter with ``hole_indexes`` and
    ``count``; an equal position is planned once per axis, for all holes that have it.
    """
    inspection = within_hole_limit(inspection, limit)
    plan = plan_dimensions(inspection, views, limit=limit)
    holes = list((inspection.get("body") or {}).get("holes") or [])
    dimensions, left_out = _grouped(plan.dimensions, holes, limit)
    return DimensionPlan(
        dimensions=dimensions,
        skipped=[*plan.skipped, *left_out],
        warnings=_density(dimensions),
    )


def plan_like(
    inspection: dict[str, Any], views: list[str], *, grouped: bool, limit: int
) -> DimensionPlan:
    """The plan a stored drawing was made with: ``grouped`` and ``hole_limit`` of its ``DrawingModel`` (D-056, D-059)."""
    plan = plan_grouped_dimensions if grouped else plan_dimensions
    return plan(inspection, views, limit=limit)


def _identical(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """One callout may stand for both holes: same direction, diameter, depth and open sides.

    A side that was not measured is unknown, not different; the caller decides what that means.
    """
    sides = [h.get("visible_from") for h in (a, b)]
    return (
        all(
            abs(abs(p) - abs(q)) <= ZERO_AXIS_TOL
            for p, q in zip(a["axis"], b["axis"], strict=True)
        )
        and abs(float(a["diameter_mm"]) - float(b["diameter_mm"])) <= SAME_MM
        and abs(float(a.get("depth_mm") or 0) - float(b.get("depth_mm") or 0))
        <= SAME_MM
        and (None in sides or sorted(sides[0]) == sorted(sides[1]))
    )


def _grouped(
    planned: list[PlannedDimension], holes: list[dict[str, Any]], limit: int
) -> tuple[list[PlannedDimension], list[SkippedItem]]:
    """One dimension per set of identical holes and per equal position; the others stay as they are.

    A group that a hole beyond ``limit`` belongs to has no callout, because its count would be
    wrong; it is listed as skipped.
    """
    dims = [d for d in planned if d.kind not in ("diameter", "position")]
    skipped: list[SkippedItem] = []
    callouts: list[list[PlannedDimension]] = []
    places: list[list[PlannedDimension]] = []
    for d in planned:
        if d.kind == "diameter":
            groups, same = (
                callouts,
                lambda g, d=d: _identical(holes[g[0].hole_index], holes[d.hole_index]),
            )
        elif d.kind == "position":
            groups, same = (
                places,
                lambda g, d=d: (
                    g[0].axis == d.axis
                    and abs(g[0].expected_mm - d.expected_mm) <= SAME_MM
                ),
            )
        else:
            continue
        found = next((g for g in groups if g[0].view == d.view and same(g)), None)
        if found is None:
            groups.append([d])
        else:
            found.append(d)

    def one(group: list[PlannedDimension], name: str) -> PlannedDimension:
        indexes = [int(d.hole_index or 0) for d in group]
        return group[0].model_copy(
            update={"id": name, "hole_indexes": indexes, "count": len(indexes)}
        )

    beyond = [h for h in holes[limit:] if h.get("diameter_mm") and h.get("axis")]
    for k, group in enumerate(callouts):
        first = holes[int(group[0].hole_index or 0)]
        # A bore on the axis of a dimensioned hole is no further circle, so it does not change the count.
        more = sum(
            _identical(first, h) and not _dimensioned(h, holes, planned) for h in beyond
        )
        if more:
            skipped.append(
                SkippedItem(
                    id=f"hole_group_{k}",
                    reason=f"no callout: {more} more hole(s) like these {len(group)} are beyond the "
                    f"{limit} holes a sheet dimensions, so a count would be wrong",
                )
            )
            continue
        dims.append(one(group, f"hole_group_{k}_d"))
    dims += [one(g, f"hole_{g[0].hole_index}_{g[0].axis}") for g in places]
    return dims, skipped


def callout_widths(
    dimensions: Iterable[PlannedDimension], standard: Standard
) -> dict[str, float]:
    """Sheet mm of the longest hole callout of each view, for the room right of it (layout rules 2, D-060)."""
    wide: dict[str, float] = {}
    for d in dimensions:
        if d.kind == "diameter":
            text = hole_callout(standard, d.count, d.expected_mm)
            wide[d.view] = max(wide.get(d.view, 0.0), text_width(text, TEXT_MM))
    return wide


def x_levels(inspection: dict[str, Any], views: list[str]) -> int:
    """How many horizontal dimension lines stack under the top view (they need room above the front view)."""
    return sum(
        1
        for d in plan_dimensions(inspection, views).dimensions
        if d.view == "top" and d.axis == "x"
    )


def auto_scale(
    sheet: str,
    size_mm: tuple[float, float, float],
    views: list[str],
    levels: int = 0,
    *,
    projection: Projection,
) -> float | None:
    """Largest standard scale at which the orthographic ``views`` fit the usable sheet area.

    Returns ``None`` when no standard scale fits (never guesses). The layout used for the fit is
    the one ``layout_views`` produces. ``isometric`` is not laid out here and does not count.
    """
    for scale in STANDARD_SCALES:
        if (
            layout_views(sheet, size_mm, views, scale, levels, projection=projection)
            is not None
        ):
            return scale
    return None


def sheet_dimensions(sheet: str) -> tuple[float, float]:
    """Width and height of a landscape sheet in mm."""
    return SHEET_SIZES_MM[sheet]


DENSITY_WARN_DIMENSIONS = 25  # spec risk table: a density warning above 25 dimensions


def plan_feature_dimensions(
    inspection: dict[str, Any],
    views: list[str],
    *,
    section_view: str | None = None,
) -> DimensionPlan:
    """The F33 (2f) plan with side holes and depths. Not used by any drawing yet (F33-SIDE-HOLES); the drawings use
    ``plan_grouped_dimensions``. Both group holes with the same function.

    Rules, all from measured values (never invented):

    * Overall X, Y, Z exactly as ``plan_dimensions`` (the Z overall is on the front or right view).
    * Identical holes of one base view share a diameter callout with ``count``, and equal positions one dimension.
    * A hole's base view is the one that looks down its axis: Z on top, Y on front, X on right. Its two
      position dimensions are from the lower corner of the body on that view's drawn axes. A hole whose base
      view is not in the drawing is skipped with a reason; so is a hole whose axis is not axis-aligned.
    * A blind hole (``is_through`` false) gets a ``depth`` dimension on ``section_view``. Without a section
      view it is skipped with a reason (a depth is never guessed).
    * More than ``DENSITY_WARN_DIMENSIONS`` dimensions adds a warning; the plan is still produced.
    * ``MAX_HOLES_DIMENSIONED`` holes are dimensioned; the rest are skipped with a reason.
    """
    base = plan_dimensions(inspection, views)
    dims: list[PlannedDimension] = [d for d in base.dimensions if d.kind == "length"]
    skipped: list[SkippedItem] = [s for s in base.skipped if s.id.startswith("overall")]
    extent = body_extent(inspection)
    holes = list((inspection.get("body") or {}).get("holes") or [])
    if extent is None or not holes:
        return DimensionPlan(dimensions=dims, skipped=skipped, warnings=_density(dims))
    lo, _ = extent
    per_hole: list[PlannedDimension] = []
    for k, hole in enumerate(holes):
        hid = f"hole_{k}"
        a = axis_index(tuple(hole.get("axis") or ()))
        if (
            a is not None
            and not hidden_from(hole, HOLE_VIEW_BY_AXIS[a])
            and _dimensioned(hole, holes, per_hole)
        ):
            skipped.append(SkippedItem(id=hid, reason=SAME_CIRCLE))
            continue
        if k >= MAX_HOLES_DIMENSIONED:
            skipped.append(
                SkippedItem(
                    id=hid,
                    reason=over_limit_reason(MAX_HOLES_DIMENSIONED),
                )
            )
            continue
        center, axis_vec, diameter = (
            hole.get("center_mm"),
            hole.get("axis"),
            hole.get("diameter_mm"),
        )
        if not center or len(center) != 3:
            skipped.append(
                SkippedItem(id=hid, reason="the hole has no measured center")
            )
            continue
        if diameter is None or diameter <= 0:
            skipped.append(
                SkippedItem(id=hid, reason="the hole has no measured diameter")
            )
            continue
        a = axis_index(tuple(axis_vec)) if axis_vec and len(axis_vec) == 3 else None
        if a is None:
            skipped.append(
                SkippedItem(id=hid, reason="the hole axis is not along X, Y or Z")
            )
            continue
        view = HOLE_VIEW_BY_AXIS[a]
        if view not in views:
            skipped.append(
                SkippedItem(
                    id=hid,
                    reason=f"the {view} view, which shows this hole round, is not in the drawing",
                )
            )
            continue
        if hidden_from(hole, view):
            skipped.append(_hidden_skip(k, hole, view))
            continue
        per_hole.append(
            PlannedDimension(
                id=f"{hid}_d", view=view, kind="diameter", axis=None, source="measured", hole_index=k,
                expected_mm=round(float(diameter), 6),
            )
        )  # fmt: skip
        # Drawn x and y of this view are the model axes VIEW_AXES[view]; positions from the lower corner.
        h_axis, v_axis = VIEW_AXES[view]
        idx = {"x": 0, "y": 1, "z": 2}
        per_hole.append(
            PlannedDimension(
                id=f"{hid}_x", view=view, kind="position", axis="x", source="derived", hole_index=k,
                expected_mm=round(float(center[idx[h_axis]]) - lo[idx[h_axis]], 6),
            )
        )  # fmt: skip
        per_hole.append(
            PlannedDimension(
                id=f"{hid}_y", view=view, kind="position", axis="y", source="derived", hole_index=k,
                expected_mm=round(float(center[idx[v_axis]]) - lo[idx[v_axis]], 6),
            )
        )  # fmt: skip
        if not is_through(hole, extent):
            if section_view is None:
                skipped.append(
                    SkippedItem(
                        id=f"{hid}_depth",
                        reason="a blind hole's depth needs a section view",
                    )
                )
            else:
                per_hole.append(
                    PlannedDimension(
                        id=f"{hid}_depth", view=section_view, kind="depth", axis=None, source="measured",
                        hole_index=k, expected_mm=round(float(hole["depth_mm"]), 6),
                    )
                )  # fmt: skip
    depths = [d for d in per_hole if d.kind == "depth"]
    found, left_out = _grouped(
        [d for d in per_hole if d.kind != "depth"], holes, MAX_HOLES_DIMENSIONED
    )
    dims += [*found, *depths]
    return DimensionPlan(
        dimensions=dims, skipped=[*skipped, *left_out], warnings=_density(dims)
    )


def _density(dims: list[PlannedDimension]) -> list[str]:
    if len(dims) > DENSITY_WARN_DIMENSIONS:
        return [
            f"{len(dims)} dimensions: above {DENSITY_WARN_DIMENSIONS}, the sheet may be dense"
        ]
    return []
