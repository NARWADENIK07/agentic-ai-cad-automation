"""Dimension planning and layout from a C15 inspection (F24, ADR D-035).

Nothing is invented: every planned dimension carries the value measured on the source document,
and an item that cannot be dimensioned is listed in ``skipped`` with a reason. Pure functions.

Views (third-angle style sheet, model X right, Y up in the top view, Z up in the front view):

* ``top`` looks down -Z: shows X (horizontal) and Y (vertical); holes with a Z axis are circles.
* ``front`` looks along +Y: shows X (horizontal) and Z (vertical).
* ``right`` looks along -X: shows Y (horizontal) and Z (vertical).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from engineering.drawing_engine.models import (
    MAX_HOLES_DIMENSIONED,
    SHEET_SIZES_MM,
    STANDARD_SCALES,
    DimensionKind,
    DimensionSource,
    SkippedItem,
    usable_rect,
)

# For each model axis: (view, drawn axis in that view), in order of preference.
AXIS_VIEWS: dict[str, tuple[tuple[str, str], ...]] = {
    "x": (("top", "x"), ("front", "x")),
    "y": (("top", "y"), ("right", "x")),
    "z": (("front", "y"), ("right", "y")),
}
VIEW_AXES: dict[str, tuple[str, str]] = {
    "top": ("x", "y"),
    "front": ("x", "z"),
    "right": ("y", "z"),
}
ZERO_AXIS_TOL = 1e-6
GAP_MM = 25.0  # space left between views and for dimension lines
DIM_STEP_MM = 7.0  # one stacked dimension line (same value as primitives.DIM_STEP_MM; a test keeps them equal)


class PlannedDimension(BaseModel):
    """A dimension the drawing must contain, with the value the model gives for it."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str
    view: str
    kind: DimensionKind
    axis: str | None
    expected_mm: float
    source: DimensionSource
    hole_index: int | None = None


class DimensionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimensions: list[PlannedDimension]
    skipped: list[SkippedItem]


def _size(inspection: dict[str, Any]) -> tuple[list[float], list[float]] | None:
    box = ((inspection.get("body") or {}).get("bounding_box_mm")) or None
    if not box or not box.get("min") or not box.get("max"):
        return None
    return list(box["min"]), list(box["max"])


def plan_dimensions(inspection: dict[str, Any], views: list[str]) -> DimensionPlan:
    """Choose the dimensions for the requested view directions from a C15 inspection.

    Overall X, Y and Z are always attempted. Holes: one diameter and one X and one Y position each
    (measured from the lower corner of the bounding box), up to 16; holes beyond that, holes
    without a measured center and holes whose axis is not the view axis are skipped with a reason.

    Args:
        inspection: the ``data`` of ``inspect_document`` (C15). Read only.
        views: view directions present in the drawing (``front``, ``top``, ``right``, ``isometric``).
    """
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
        if k >= MAX_HOLES_DIMENSIONED:
            skipped.append(
                SkippedItem(
                    id=hid,
                    reason=f"not_dimensioned: more than {MAX_HOLES_DIMENSIONED} holes",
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


def _extent(size: dict[str, float], view: str) -> tuple[float, float]:
    a, b = VIEW_AXES[view]
    return size[a], size[b]


def x_levels(inspection: dict[str, Any], views: list[str]) -> int:
    """How many horizontal dimension lines stack under the top view (they need room above the front view)."""
    return sum(
        1
        for d in plan_dimensions(inspection, views).dimensions
        if d.view == "top" and d.axis == "x"
    )


def auto_scale(
    sheet: str, size_mm: tuple[float, float, float], views: list[str], levels: int = 0
) -> float | None:
    """Largest standard scale at which the orthographic ``views`` fit the usable sheet area.

    Returns ``None`` when no standard scale fits (never guesses). The layout used for the fit is
    the one ``layout_views`` produces. ``isometric`` is not laid out here and does not count.
    """
    for scale in STANDARD_SCALES:
        if layout_views(sheet, size_mm, views, scale, levels) is not None:
            return scale
    return None


def layout_views(
    sheet: str,
    size_mm: tuple[float, float, float],
    views: list[str],
    scale: float,
    levels: int = 0,
) -> dict[str, tuple[float, float]] | None:
    """Sheet centers (mm) of the orthographic views at ``scale``, or ``None`` if they do not fit.

    Front at lower left, top above it (aligned in X), right beside the front (aligned in Z).
    Spacing is ``GAP_MM`` plus ``levels`` stacked dimension lines (``x_levels``) between front and top, so the
    dimensions under the top view stay clear of the front view. Only the requested views are placed.
    """
    size = dict(zip("xyz", size_mm, strict=True))
    ux0, uy0, ux1, uy1 = usable_rect(sheet)
    ortho = [v for v in ("front", "top", "right") if v in views]
    if not ortho:
        return {}
    ext = {v: (_extent(size, v)[0] * scale, _extent(size, v)[1] * scale) for v in ortho}
    col_w = max([ext[v][0] for v in ("front", "top") if v in ortho] or [0.0])
    right_w = ext["right"][0] if "right" in ortho else 0.0
    total_w = col_w + (GAP_MM + right_w if right_w else 0.0)
    vgap = GAP_MM + DIM_STEP_MM * levels
    total_h = (ext["front"][1] if "front" in ortho else 0.0) + (
        (vgap if "front" in ortho else 0.0) + ext["top"][1] if "top" in ortho else 0.0
    )
    if "front" not in ortho and "right" in ortho:
        total_h = max(total_h, ext["right"][1])
    if total_w + 2 * GAP_MM > ux1 - ux0 or total_h + 2 * GAP_MM > uy1 - uy0:
        return None
    x0 = ux0 + ((ux1 - ux0) - total_w) / 2
    y0 = uy0 + ((uy1 - uy0) - total_h) / 2
    out: dict[str, tuple[float, float]] = {}
    cursor_y = y0
    if "front" in ortho:
        w, h = ext["front"]
        out["front"] = (x0 + col_w / 2, cursor_y + h / 2)
        cursor_y += h + vgap
    if "top" in ortho:
        w, h = ext["top"]
        out["top"] = (x0 + col_w / 2, cursor_y + h / 2)
    if "right" in ortho:
        w, h = ext["right"]
        base = out["front"][1] if "front" in out else y0 + h / 2
        out["right"] = (x0 + col_w + GAP_MM + w / 2, base)
    return out


def sheet_dimensions(sheet: str) -> tuple[float, float]:
    """Width and height of a landscape sheet in mm."""
    return SHEET_SIZES_MM[sheet]
