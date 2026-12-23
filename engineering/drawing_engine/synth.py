"""Build a ``DrawingModel`` from a C15 inspection without a CAD program (F24, ADR D-035).

Used by the mock adapter and by tests. It draws the bounding-box outline of each view and the holes
as circles in the top view. It is **not** a projection of the real shape (no hidden-line removal, no
fillets or slots), so a drawing made this way is marked ``simulated`` by its caller.
"""

from __future__ import annotations

import math
from typing import Any

from engineering.drawing_engine.models import DimensionModel, DrawingModel, ViewModel
from engineering.drawing_engine.plan import VIEW_AXES, PlannedDimension, plan_dimensions

CIRCLE_SEGMENTS = 48
_ISO = (math.cos(math.radians(30)), math.sin(math.radians(30)))


def _rect(a: float, b: float) -> list[tuple[float, float]]:
    return [
        (-a / 2, -b / 2),
        (a / 2, -b / 2),
        (a / 2, b / 2),
        (-a / 2, b / 2),
        (-a / 2, -b / 2),
    ]


def _circle(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    return [
        (
            cx + r * math.cos(2 * math.pi * i / CIRCLE_SEGMENTS),
            cy + r * math.sin(2 * math.pi * i / CIRCLE_SEGMENTS),
        )
        for i in range(CIRCLE_SEGMENTS + 1)
    ]


def _iso(x: float, y: float, z: float) -> tuple[float, float]:
    return ((x - y) * _ISO[0], (x + y) * _ISO[1] + z)


def view_edges(
    inspection: dict[str, Any], direction: str, scale: float
) -> tuple[list[list[tuple[float, float]]], tuple[float, float]]:
    """Edges (view units, centered) and the bounds size of one view of the bounding-box model."""
    box = inspection["body"]["bounding_box_mm"]
    lo, hi = box["min"], box["max"]
    size = {"x": hi[0] - lo[0], "y": hi[1] - lo[1], "z": hi[2] - lo[2]}
    if direction == "isometric":
        pts = {
            (i, j, k): _iso(i * size["x"], j * size["y"], k * size["z"])
            for i in (0, 1)
            for j in (0, 1)
            for k in (0, 1)
        }
        xs, ys = [p[0] for p in pts.values()], [p[1] for p in pts.values()]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        edges = []
        for a in pts:
            for b in pts:
                if a < b and sum(abs(a[n] - b[n]) for n in range(3)) == 1:
                    edges.append(
                        [
                            (pts[a][0] - cx, pts[a][1] - cy),
                            (pts[b][0] - cx, pts[b][1] - cy),
                        ]
                    )
        return edges, (max(xs) - min(xs), max(ys) - min(ys))
    ax, ay = VIEW_AXES[direction]
    a, b = size[ax], size[ay]
    edges = [_rect(a, b)]
    if direction == "top":
        for hole in inspection["body"].get("holes") or []:
            c = hole.get("center_mm")
            if c and hole.get("diameter_mm"):
                edges.append(
                    _circle(
                        c[0] - lo[0] - a / 2,
                        c[1] - lo[1] - b / 2,
                        hole["diameter_mm"] / 2,
                    )
                )
    return edges, (a, b)


def synthesize_drawing(
    inspection: dict[str, Any],
    *,
    title: str,
    source_document: str,
    source_sha256: str,
    sheet: str,
    standard: str,
    scale: float,
    view_positions: dict[str, tuple[float, float]],
) -> tuple[DrawingModel, list[PlannedDimension]]:
    """Views at ``view_positions`` (sheet mm) plus every planned dimension; returns the plan too."""
    views: list[ViewModel] = []
    for direction, center in view_positions.items():
        edges, (w, h) = view_edges(inspection, direction, scale)
        views.append(
            ViewModel(
                id=direction,
                direction=direction,
                scale=scale,
                center_mm=center,
                bounds={"min": (-w / 2, -h / 2), "max": (w / 2, h / 2)},
                edges=edges,
            )
        )
    plan = plan_dimensions(inspection, list(view_positions))
    dims = [_dimension(inspection, p) for p in plan.dimensions]
    model = DrawingModel(
        title=title,
        source_document=source_document,
        source_sha256=source_sha256,
        sheet=sheet,
        standard=standard,
        scale=scale,
        views=views,
        dimensions=dims,
        skipped=plan.skipped,
    )
    return model, plan.dimensions


def _dimension(inspection: dict[str, Any], p: PlannedDimension) -> DimensionModel:
    box = inspection["body"]["bounding_box_mm"]
    lo, hi = box["min"], box["max"]
    ax, ay = VIEW_AXES[p.view]
    size = {"x": hi[0] - lo[0], "y": hi[1] - lo[1], "z": hi[2] - lo[2]}
    a, b = size[ax], size[ay]
    if p.kind == "diameter":
        c = inspection["body"]["holes"][p.hole_index]["center_mm"]
        cx, cy = c[0] - lo[0] - a / 2, c[1] - lo[1] - b / 2
        return DimensionModel(
            id=p.id,
            view=p.view,
            kind="diameter",
            value_mm=p.expected_mm,
            source=p.source,
            p1=(cx, cy),
            p2=(cx + p.expected_mm / 2, cy),
        )
    corner = (-a / 2, -b / 2)
    if p.kind == "length":
        end = (a / 2, -b / 2) if p.axis == "x" else (-a / 2, b / 2)
        return DimensionModel(
            id=p.id,
            view=p.view,
            kind="length",
            axis=p.axis,
            value_mm=p.expected_mm,
            source=p.source,
            p1=corner,
            p2=end,
        )
    c = inspection["body"]["holes"][p.hole_index]["center_mm"]
    center = (c[0] - lo[0] - a / 2, c[1] - lo[1] - b / 2)
    return DimensionModel(
        id=p.id,
        view=p.view,
        kind="position",
        axis=p.axis,
        value_mm=p.expected_mm,
        source=p.source,
        p1=corner,
        p2=(center[0], corner[1]) if p.axis == "x" else (corner[0], center[1]),
    )


_AXIS_INDEX = {"x": 0, "y": 1, "z": 2}


def hidden_edges(
    inspection: dict[str, Any], direction: str
) -> list[list[tuple[float, float]]]:
    """Hidden lines of one orthographic view of the bounding-box model (view units, centered).

    The rule (F33 stage a2): a hole whose axis lies in the view plane shows its two bore walls as
    hidden lines, spanning the hole (its ``depth_mm``, or to the far face for a through hole). A hole
    along the viewing direction is a circle and has no hidden walls. Isometric views have none.
    """
    if direction == "isometric":
        return []
    box = inspection["body"]["bounding_box_mm"]
    lo, hi = box["min"], box["max"]
    ax, ay = VIEW_AXES[direction]
    ia, ib = _AXIS_INDEX[ax], _AXIS_INDEX[ay]
    mid_a, mid_b = (lo[ia] + hi[ia]) / 2, (lo[ib] + hi[ib]) / 2
    out: list[list[tuple[float, float]]] = []
    for hole in inspection["body"].get("holes", []):
        axis = hole["axis"]
        k = max(range(3), key=lambda n: abs(axis[n]))
        if k == ia:
            along, across = ia, ib
        elif k == ib:
            along, across = ib, ia
        else:
            continue
        c = hole["center_mm"]
        r = hole["diameter_mm"] / 2
        length = hole.get("depth_mm") or (hi[along] - c[along])
        for side in (-r, r):
            ends = []
            for s_along in (c[along], c[along] + length):
                q = [0.0, 0.0, 0.0]
                q[along] = s_along
                q[across] = c[across] + side
                ends.append((q[ia] - mid_a, q[ib] - mid_b))
            out.append(ends)
    return out
