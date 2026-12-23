"""Build a ``DrawingModel`` from a C15 inspection without a CAD program (F24, ADR D-035).

Used by the mock adapter and by tests. It draws the bounding-box outline of each view and the holes
as circles in the top view. It is **not** a projection of the real shape (no hidden-line removal, no
fillets or slots), so a drawing made this way is marked ``simulated`` by its caller.
"""

from __future__ import annotations

import math
from typing import Any

from engineering.drawing_engine.models import DimensionModel, DrawingModel, ViewModel
from engineering.drawing_engine.layout import view_point
from engineering.drawing_engine.plan import VIEW_AXES, PlannedDimension, plan_dimensions
from engineering.drawing_engine.proposals import hidden_from
from engineering.drawing_engine.regions import cell_points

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
    """A true isometric projection, at the size FreeCAD draws it (each axis shortened by sqrt(2/3))."""
    k = math.sqrt(2 / 3)
    return ((x - y) * _ISO[0] * k, ((x + y) * _ISO[1] + z) * k)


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
            if c and hole.get("diameter_mm") and not hidden_from(hole, "top"):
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
    mid = [(a + b) / 2 for a, b in zip(lo, hi)]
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
                ends.append(view_point(direction, [a - m for a, m in zip(q, mid)]))
            out.append(ends)
    return out


# Normal axis of a cut -> the view that looks straight at it, and which way that view looks along the axis.
SECTION_DIRECTION = {"x": ("right", -1.0), "y": ("front", 1.0), "z": ("top", -1.0)}


def _principal(axis: Any) -> int:
    return max(range(3), key=lambda n: abs(axis[n]))


def section_fields(
    inspection: dict[str, Any], hole_index: int, axis: str, base_direction: str
) -> dict[str, Any]:
    """``ViewModel`` fields of a section of the bounding-box model through hole ``hole_index`` (F33 stage b).

    The caller has checked that the cut runs along the hole and that the base view shows it edge-on. A
    drilled block only: other features of the real part are not in this model.
    """
    body = inspection["body"]
    lo, hi = body["bounding_box_mm"]["min"], body["bounding_box_mm"]["max"]
    mid = [(a + b) / 2 for a, b in zip(lo, hi)]
    direction, sight = SECTION_DIRECTION[axis]
    n = _AXIS_INDEX[axis]
    ia, ib = (_AXIS_INDEX[a] for a in VIEW_AXES[direction])
    plane = body["holes"][hole_index]["center_mm"][n]
    w, h = hi[ia] - lo[ia], hi[ib] - lo[ib]
    boxes: list[tuple[float, float, float, float]] = []
    rounds: list[tuple[float, float, float]] = []
    for hole in body["holes"]:
        c, r, along = (
            hole["center_mm"],
            hole["diameter_mm"] / 2,
            _principal(hole["axis"]),
        )
        length = hole.get("depth_mm") or hi[along] - c[along]
        if along == n:
            if c[n] < plane < c[n] + length:
                rounds.append((c[ia] - mid[ia], c[ib] - mid[ib], r))
            continue
        off = abs(c[n] - plane)
        if off >= r:
            continue
        half = math.sqrt(r * r - off * off)
        across = ib if along == ia else ia
        low, high = [0.0] * 3, [0.0] * 3
        low[along], high[along] = c[along], c[along] + length
        low[across], high[across] = c[across] - half, c[across] + half
        boxes.append(
            (
                low[ia] - mid[ia],
                low[ib] - mid[ib],
                high[ia] - mid[ia],
                high[ib] - mid[ib],
            )
        )
    outer = _rect(w, h)
    cuts = [[(a, b), (a, d), (c, d), (c, b), (a, b)] for a, b, c, d in boxes]
    circles = [_circle(x, y, r)[::-1] for x, y, r in rounds]
    edges = [outer, *cuts, *circles]

    def material(p: tuple[float, float]) -> bool:
        return (
            abs(p[0]) < w / 2
            and abs(p[1]) < h / 2
            and not any(a < p[0] < c and b < p[1] < d for a, b, c, d in boxes)
            and not any(math.dist(p, (x, y)) < r for x, y, r in rounds)
        )

    ba, bb = (_AXIS_INDEX[a] for a in VIEW_AXES[base_direction])
    at = plane - mid[n]
    half_w, half_h = (hi[ba] - lo[ba]) / 2, (hi[bb] - lo[bb]) / 2
    if n == bb:
        ends, arrows = ((-half_w, at), (half_w, at)), (0.0, sight)
    else:
        side = view_point(base_direction, [1.0, 1.0, 1.0])[0]  # -1 in the left view
        at, sight = at * side, sight * side
        ends, arrows = ((at, -half_h), (at, half_h)), (sight, 0.0)
    return {
        "direction": direction,
        "bounds": {"min": (-w / 2, -h / 2), "max": (w / 2, h / 2)},
        "edges": edges,
        "hatch": [loop[:-1] for loop in edges],
        "expected_cut_area_mm2": w * h
        - sum((c - a) * (d - b) for a, b, c, d in boxes)
        - sum(math.pi * r * r for _, _, r in rounds),
        "cut_material_points": [p for p in cell_points(edges) if material(p)],
        "cut": {"p1": ends[0], "p2": ends[1], "arrows": arrows},
    }


def clip_to_circle(
    edges: list[list[tuple[float, float]]], center: tuple[float, float], radius: float
) -> list[list[tuple[float, float]]]:
    """The parts of ``edges`` inside a circle, moved so its center is the origin (a detail view)."""
    out: list[list[tuple[float, float]]] = []
    for line in edges:
        run: list[tuple[float, float]] = []
        for a, b in zip(line, line[1:]):
            ax, ay = a[0] - center[0], a[1] - center[1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            qa, qb = dx * dx + dy * dy, ax * dx + ay * dy
            disc = qb * qb - qa * (ax * ax + ay * ay - radius * radius)
            if qa == 0 or disc <= 0:
                continue
            root = math.sqrt(disc)
            t0, t1 = max(0.0, (-qb - root) / qa), min(1.0, (-qb + root) / qa)
            if t0 >= t1:
                continue
            p, q = (ax + dx * t0, ay + dy * t0), (ax + dx * t1, ay + dy * t1)
            if run and math.dist(run[-1], p) < 1e-9:
                run.append(q)
            else:
                if run:
                    out.append(run)
                run = [p, q]
        if run:
            out.append(run)
    return out


def bore_wall(
    inspection: dict[str, Any], hole_index: int, axis: str
) -> tuple[str, tuple[float, float], tuple[float, float]]:
    """View axis and the two ends of the bore wall of a hole cut through its axis, in the section view."""
    body = inspection["body"]
    lo, hi = body["bounding_box_mm"]["min"], body["bounding_box_mm"]["max"]
    ia, ib = (_AXIS_INDEX[a] for a in VIEW_AXES[SECTION_DIRECTION[axis][0]])
    hole = body["holes"][hole_index]
    along = _principal(hole["axis"])
    across = ib if along == ia else ia
    low = list(hole["center_mm"])
    low[across] -= hole["diameter_mm"] / 2
    high = list(low)
    high[along] += hole["depth_mm"]
    ends = [
        (q[ia] - (lo[ia] + hi[ia]) / 2, q[ib] - (lo[ib] + hi[ib]) / 2)
        for q in (low, high)
    ]
    return ("x" if along == ia else "y"), ends[0], ends[1]
