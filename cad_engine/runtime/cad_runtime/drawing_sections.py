"""Drawings: section views (F33, D-047)."""

import math

from .common import _Failure
from .drawing_sheet import (
    DRAWING_SOURCE,
    _SCALE_MEASURED_REL_TOL,
    _drawing_parts,
    _meta_get,
    _meta_json,
    _meta_put_json,
    _techdraw,
)
from .drawing_views import (
    _basis,
    _model_view_bounds,
    _notes,
    _project,
    _require_notes_clear,
    _round_edges,
    _step_boxes,
    _view_geometry,
    _view_object,
    _view_record,
)
from .holes import _measure_holes
from .validation import _check, _recompute_check, _report


# ---- section views (F33 stage b, ADR D-047 addendum 1)
# Normal axis of the cut -> the view direction that looks straight at it.
_SECTION_DIRECTION = {"x": "right", "y": "front", "z": "top"}


def _source_hole(source, hole_index):
    holes = _measure_holes(source.Shape)
    if hole_index >= len(holes):
        raise _Failure(
            "INVALID_PARAMETERS",
            "The part has %d holes; hole_index %d does not exist."
            % (len(holes), hole_index),
            {"holes": len(holes), "hole_index": hole_index},
        )
    return holes[hole_index]


def _section_plane(source, hole_index, axis):
    """``(normal toward the viewer, point on the plane)``: the plane through the hole's measured axis."""
    import FreeCAD as App

    hole = _source_hole(source, hole_index)
    normal, _, _ = _basis(_SECTION_DIRECTION[axis])
    if abs(normal.dot(App.Vector(*hole["axis"]))) > 1e-6:
        raise _Failure(
            "INVALID_PARAMETERS",
            "The cut normal must be perpendicular to the hole axis.",
            {"reason": "cut_not_along_hole", "hole_index": hole_index, "axis": axis},
        )
    return normal, App.Vector(*hole["center_mm"])


# ``(shape, normal, origin, half)`` of every section half that the running step has cut (D-097).
_step_halves = []


def _forget_step():
    """Empty what a step keeps. Called before and after every step, so no step sees a box of another one."""
    del _step_boxes[:], _step_halves[:]


def _kept_half(shape, normal, origin):
    """The half of ``shape`` behind the plane; cut once in a step."""
    import FreeCAD as App
    import Part

    plane = tuple(normal), tuple(origin)
    for known, *at, half in _step_halves:
        if known.isSame(shape) and tuple(at) == plane:
            return half
    size = 4.0 * (
        shape.BoundBox.DiagonalLength + (origin - shape.BoundBox.Center).Length
    )
    block = Part.makeBox(size, size, size, App.Vector(-size / 2, -size / 2, 0))
    block.Placement = App.Placement(
        origin, App.Rotation(App.Vector(0, 0, 1), normal * -1.0)
    )
    half = shape.common(block)
    _step_halves.append((shape, *plane, half))
    return half


def _kept_half_center(shape, direction, normal, origin):
    """Projected center of the half behind the plane, which TechDraw centers a section view on; with its size."""
    half = _kept_half(shape, normal, origin)
    x0, y0, x1, y1 = _model_view_bounds(half, direction)
    return (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0


def _cell_points(polylines):
    """One interior point per cell between the edges. Copy of ``regions.cell_points`` (equal by test):

    this file cannot import the app package.
    """
    segments = []
    for poly in polylines:
        for a, b in zip(poly, poly[1:]):
            if math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-9:
                segments.append((a, b) if a[1] <= b[1] else (b, a))
    levels = sorted({p[1] for s in segments for p in s})
    out = []
    for v0, v1 in zip(levels, levels[1:]):
        ends = []
        for (au, av), (bu, bv) in segments:
            if av <= v0 and bv >= v1:
                slope = (bu - au) / (bv - av)
                ends.append((au + slope * (v0 - av), au + slope * (v1 - av)))
        ends.sort(key=lambda e: e[0] + e[1])
        for a, b in zip(ends, ends[1:]):
            left, right = (a[0] + a[1]) / 2, (b[0] + b[1]) / 2
            if right - left > 1e-3 and v1 - v0 > 1e-3:
                out.append(((left + right) / 2, (v0 + v1) / 2))
    return out


def _wire_loop(wire, to_view, ccw):
    """A closed wire as view points without the repeated last point, turned counter-clockwise or clockwise."""
    pts = []
    for edge in wire.OrderedEdges:
        run = [to_view(p) for p in edge.discretize(Deflection=0.02)]
        if pts and math.dist(pts[-1], run[0]) > math.dist(pts[-1], run[-1]):
            run.reverse()
        elif not pts and len(wire.OrderedEdges) > 1:
            nxt = wire.OrderedEdges[1]
            ends = [to_view(v.Point) for v in nxt.Vertexes]
            if min(math.dist(run[0], e) for e in ends) < min(
                math.dist(run[-1], e) for e in ends
            ):
                run.reverse()
        pts.extend(run if not pts else run[1:])
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-6:
        pts.pop()
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    if (area > 0) != ccw:
        pts.reverse()
    return [(round(x, 4), round(y, 4)) for x, y in pts]


def _section_data(doc, view, rec, source, geom):
    """Cut data of a saved section view.

    Expected area and hatch: a ``Part`` slice of the solid. Material points: ``isInside`` at one point in
    each cell between TechDraw's own edges. The app compares the slice with the area those edges enclose.
    """
    import FreeCAD as App
    import Part

    shape, direction = source.Shape, rec["direction"]
    normal, origin = _section_plane(source, rec["hole_index"], rec["axis"])
    # The plane TechDraw really used, read from the saved view.
    drawn_n, drawn_o = App.Vector(view.SectionNormal), view.SectionOrigin
    if (drawn_n - normal).Length > 1e-6 or abs((drawn_o - origin).dot(normal)) > 1e-4:
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Section %r is not cut through its hole." % rec["id"],
            {"reason": "section_plane_moved", "view_id": rec["id"]},
        )
    _, xv, yv = _basis(direction)
    cx, cy, _, _ = _kept_half_center(shape, direction, normal, origin)
    depth = origin.dot(normal)

    def to_view(p):
        return (p.dot(xv) - cx, p.dot(yv) - cy)

    faces = []
    wires = shape.slice(normal, depth)
    if wires:
        faces = Part.makeFace(wires, "Part::FaceMakerBullseye").Faces
    if not faces:
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "The cut plane of section %r meets no material." % rec["id"],
            {"reason": "empty_cut", "view_id": rec["id"]},
        )
    hatch = []
    for face in faces:
        outer = face.OuterWire
        hatch.append(_wire_loop(outer, to_view, True))
        hatch.extend(
            _wire_loop(w, to_view, False) for w in face.Wires if not w.isSame(outer)
        )
    points = [
        (round(u, 4), round(v, 4))
        for u, v in _cell_points(_round_edges(geom["edges"]))
        if shape.isInside(xv * (u + cx) + yv * (v + cy) + normal * depth, 1e-6, False)
    ]
    base = _view_record(doc, rec["base_view"])
    bdir = base["direction"]
    bx0, by0, bx1, by1 = _model_view_bounds(shape, bdir)
    px, py = _project(bdir, origin)
    px, py = px - (bx0 + bx1) / 2, py - (by0 + by1) / 2
    ax, ay = _project(bdir, normal * -1.0)
    hw, hh = (bx1 - bx0) / 2, (by1 - by0) / 2
    ends = ((-hw, py), (hw, py)) if abs(ay) > abs(ax) else ((px, -hh), (px, hh))
    return {
        "kind": "section",
        "label": rec["label"],
        "base_view": rec["base_view"],
        "cut_line": {
            "p1": tuple(round(c, 4) for c in ends[0]),
            "p2": tuple(round(c, 4) for c in ends[1]),
            "label": rec["label"],
            "arrows": (round(ax, 6) + 0.0, round(ay, 6) + 0.0),
        },
        "hatch": hatch,
        "expected_cut_area_mm2": sum(f.Area for f in faces),
        "cut_material_points": points,
    }


def _op_add_section_view(App, doc, params, ctx):
    _techdraw()
    page, source = _drawing_parts(doc)
    scale = float(_meta_get(doc, "cadstudio_scale"))
    vid, label = params["view_id"], params["label"]
    views = _meta_json(doc, "cadstudio_views")
    if doc.getObject("view_" + vid) is not None:
        raise _Failure(
            "INVALID_OPERATION", "View id %r is already used." % vid, {"view_id": vid}
        )
    if any(v.get("label") == label for v in views):
        raise _Failure(
            "INVALID_OPERATION",
            "Section label %r is already used." % label,
            {"reason": "label_used", "label": label},
        )
    base, base_rec = (
        _view_object(doc, params["base_view"]),
        _view_record(doc, params["base_view"]),
    )
    hole_index, axis = params["cut"]["hole_index"], params["cut"]["axis"]
    normal, origin = _section_plane(source, hole_index, axis)
    base_normal, _, _ = _basis(base_rec["direction"])
    if (
        base_rec.get("kind") in ("section", "detail")
        or base_rec["direction"] == "isometric"
        or abs(base_normal.dot(normal)) > 1e-6
    ):
        raise _Failure(
            "INVALID_PARAMETERS",
            "The base view must be a plain view that shows the cut plane edge-on.",
            {"reason": "base_view_not_edge_on", "base_view": params["base_view"]},
        )
    direction = _SECTION_DIRECTION[axis]
    _, xv, _ = _basis(direction)
    view = doc.addObject("TechDraw::DrawViewSection", "view_" + vid)
    page.addView(view)
    view.BaseView = base
    view.Source = [source]
    view.SectionNormal = normal
    view.SectionOrigin = origin
    view.Direction = normal
    view.XDirection = xv
    view.SectionDirection = "Aligned"
    view.SectionSymbol = label
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X = params["position"]["x"]
    view.Y = params["position"]["y"]
    view.Label = vid
    doc.recompute()
    geom = _view_geometry(view, scale)
    rec = {
        "id": vid,
        "kind": "section",
        "direction": direction,
        "x": params["position"]["x"],
        "y": params["position"]["y"],
        "show_hidden": False,
        "base_view": params["base_view"],
        "label": label,
        "hole_index": hole_index,
        "axis": axis,
    }
    views.append(rec)
    _meta_put_json(doc, "cadstudio_views", views)
    _require_notes_clear(doc, len(_notes(doc)))
    data = _section_data(doc, view, rec, source, geom)
    _, _, half_w, half_h = _kept_half_center(source.Shape, direction, normal, origin)
    expected = (round(half_w * scale, 4), round(half_h * scale, 4))
    measured = (
        round(geom["measured_width"] * scale, 4),
        round(geom["measured_height"] * scale, 4),
    )
    same = all(
        abs(e - m) <= max(_SCALE_MEASURED_REL_TOL * e, 1e-3)
        for e, m in zip(expected, measured)
    )
    count = len(geom["edges"])
    checks = [
        _recompute_check(doc),
        _check(
            "view_%s_scale" % vid,
            "scale",
            scale,
            float(view.Scale),
            1e-6,
            "",
            abs(float(view.Scale) - scale) <= 1e-6,
        ),
        _check(
            "view_%s_from_brep" % vid,
            "edges",
            {"source": DRAWING_SOURCE, "edges": ">0"},
            {"source": [o.Name for o in view.Source], "edges": count},
            None,
            "",
            [o.Name for o in view.Source] == [DRAWING_SOURCE] and count > 0,
        ),
        _check(
            "view_%s_scale_measured" % vid,
            "scale",
            expected,
            measured,
            _SCALE_MEASURED_REL_TOL,
            "mm",
            same,
            "" if same else "The section does not show the half behind the cut plane.",
        ),
    ]
    return {
        "validation": _report(checks),
        "view": {
            "id": vid,
            "kind": "section",
            "direction": direction,
            "label": label,
            "base_view": params["base_view"],
            "edge_count": count,
            "bounds": [round(v, 4) for v in geom["bounds"]],
            "cut_area_mm2": round(data["expected_cut_area_mm2"], 6),
        },
    }
