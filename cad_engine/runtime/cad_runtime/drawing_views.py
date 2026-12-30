"""Drawings: plain views, their geometry, and the room the notes need."""

import json
import math

from .common import _Failure
from .drawing_sheet import (
    _SCALE_MEASURED_REL_TOL,
    _VIEW_BASIS,
    _drawing_parts,
    _meta_get,
    _meta_json,
    _meta_put_json,
    _techdraw,
)
from .validation import _check, _exact_box, _recompute_check, _report


def _basis(direction):
    import FreeCAD as App

    d, x = _VIEW_BASIS[direction]
    dv, xv = App.Vector(*d), App.Vector(*x)
    dv.normalize()
    xv.normalize()
    yv = dv.cross(xv)
    yv.normalize()
    return dv, xv, yv


def _project(direction, vec):
    """View coordinates (mm, Y up, unscaled, origin at the model origin) of a model point."""
    _, xv, yv = _basis(direction)
    return (vec.dot(xv), vec.dot(yv))


# ``(shape, exact box)`` of every shape that the running step has measured (D-097). ``_forget_step`` empties it.
_step_boxes = []


def _box_of_step(shape):
    """The exact box of ``shape``, read once in a step: it takes some milliseconds for each rounded face.

    The shape is kept beside its box, so FreeCAD can tell that it is the same one and not another in its place.
    """
    for known, box in _step_boxes:
        if known.isSame(shape):
            return box
    box = _exact_box(shape)
    _step_boxes.append((shape, box))
    return box


def _model_view_bounds(shape, direction):
    """Projected bounding box of the shape's bounding box in view coordinates: (xmin, ymin, xmax, ymax)."""
    import FreeCAD as App

    b = _box_of_step(shape)
    pts = [
        _project(direction, App.Vector(x, y, z))
        for x in (b.XMin, b.XMax)
        for y in (b.YMin, b.YMax)
        for z in (b.ZMin, b.ZMax)
    ]
    return (
        min(p[0] for p in pts),
        min(p[1] for p in pts),
        max(p[0] for p in pts),
        max(p[1] for p in pts),
    )


def _hidden_polylines(view, scale, geom):
    """Hidden edges of a TechDraw view in the frame of ``geom`` (unscaled view units, Y up, centered).

    Same transform as ``_view_geometry``; the visible-edge center is subtracted so the hidden lines
    line up with the drawn views. Returns polylines (possibly empty).
    """
    cx, cy = geom.get("center", (0.0, 0.0))
    out = []
    for edge in view.getHiddenEdges():
        pts = edge.discretize(Deflection=0.02)
        out.append([(p.x / scale - cx, -p.y / scale - cy) for p in pts])
    return out


def _reach_the_curves(view, edges, scale, xs, ys):
    """Add the real ends of the curved ``edges`` to the drawn coordinates: a polyline lies up to 0.02 mm inside (D-098).

    Only for a view straight along X, Y or Z. The isometric view has no dimensions and stays where older drawings
    have it.
    """
    import Part

    if sum(abs(c) > 1e-6 for c in view.Direction) != 1:
        return
    curved = [edge for edge in edges if type(edge.Curve).__name__ != "Line"]
    if not curved:
        return
    box = _exact_box(Part.makeCompound(curved))
    ends_x = box.XMin / scale, box.XMax / scale
    ends_y = -box.YMax / scale, -box.YMin / scale
    for drawn, ends in ((xs, ends_x), (ys, ends_y)):
        lo, hi = min(drawn), max(drawn)
        drawn.extend(e for e in ends if e < lo - 1e-6 or e > hi + 1e-6)


def _view_geometry(view, scale):
    """Visible edges of a TechDraw view as polylines in unscaled view units, Y up, centered on their bounds.

    Returns ``{"edges", "bounds", "circles", "measured_width", "raw_edges"}``; ``circles`` are
    ``(edge_index, cx, cy, r)`` in the same units. ``measured_width`` is the drawn width divided by
    the scale, i.e. the model width the view really shows. The bounds are those of the curves themselves (D-098).
    """
    raw = view.getVisibleEdges()
    polylines, circles = [], []
    for k, edge in enumerate(raw):
        pts = edge.discretize(Deflection=0.02)
        polylines.append([(p.x / scale, -p.y / scale) for p in pts])
        if type(edge.Curve).__name__ == "Circle" and edge.isClosed():
            c = edge.Curve.Center
            circles.append((k, c.x / scale, -c.y / scale, edge.Curve.Radius / scale))
    xs = [p[0] for poly in polylines for p in poly]
    ys = [p[1] for poly in polylines for p in poly]
    if not xs:
        return {
            "edges": [],
            "bounds": (0.0, 0.0, 0.0, 0.0),
            "circles": [],
            "measured_width": 0.0,
            "measured_height": 0.0,
            "raw_edges": raw,
        }
    _reach_the_curves(view, raw, scale, xs, ys)
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    shifted = [[(x - cx, y - cy) for x, y in poly] for poly in polylines]
    circles = [(k, x - cx, y - cy, r) for k, x, y, r in circles]
    b = (min(xs) - cx, min(ys) - cy, max(xs) - cx, max(ys) - cy)
    return {
        "edges": shifted,
        "bounds": b,
        "circles": circles,
        "raw_edges": raw,
        "center": (cx, cy),
        "measured_width": max(xs) - min(xs),
        "measured_height": max(ys) - min(ys),
    }


def _detail_geometry(view):
    """Edges of a ``DrawViewDetail`` in part mm, Y up, with the anchor at the origin.

    TechDraw closes the view with its own arcs at 1.01 x ``Radius``. They are a border, not part geometry,
    and are left out; the app draws the border.
    """
    scale, radius = float(view.Scale), float(view.Radius)
    edges = []
    for edge in view.getVisibleEdges():
        curve = edge.Curve
        if (
            type(curve).__name__ == "Circle"
            and math.hypot(curve.Center.x, curve.Center.y) <= 1e-4 * scale
            and abs(curve.Radius / scale - 1.01 * radius) <= 1e-4 * radius
        ):
            continue
        pts = edge.discretize(Deflection=0.02)
        edges.append([(p.x / scale, -p.y / scale) for p in pts])
    return {"edges": edges, "bounds": (-radius, -radius, radius, radius)}


def _round_edges(edges):
    return [[(round(x, 4), round(y, 4)) for x, y in poly] for poly in edges]


def _view_object(doc, view_id):
    view = doc.getObject("view_" + view_id)
    if view is None:
        raise _Failure(
            "NOT_FOUND",
            "View %r is not in the drawing." % view_id,
            {"view_id": view_id},
        )
    return view


def _view_record(doc, view_id):
    for rec in _meta_json(doc, "cadstudio_views"):
        if rec["id"] == view_id:
            return rec
    raise _Failure(
        "NOT_FOUND", "View %r is not in the drawing." % view_id, {"view_id": view_id}
    )


# Copies of the app's notes strip (engineering/drawing_engine/models.py); a test keeps them equal.
_SHEET_HEIGHT_MM = {"A4": 210.0, "A3": 297.0, "A2": 420.0, "A1": 594.0, "A0": 841.0}

_CAPTION_MM = 6.0

_MAX_NOTES = 10


def _notes_floor(sheet, count):
    """Lower edge, in sheet mm, of the strip kept for ``count`` notes; the frame's top without notes."""
    top = _SHEET_HEIGHT_MM[sheet] - 10.0
    return top - (9.0 + (count - 1) * 4.0 + 2.0) if count > 0 else top


def _view_top(doc, rec):
    """Upper edge in sheet mm of a view with its caption."""
    view = _view_object(doc, rec["id"])
    if rec.get("kind") == "detail":
        half = float(view.Radius) * float(view.Scale)
    else:
        scale = float(view.Scale)
        half = _view_geometry(view, scale)["bounds"][3] * scale
    return rec["y"] + half + _CAPTION_MM


def _require_notes_clear(doc, count):
    """Refuse when a view, with its caption, reaches into the strip kept for ``count`` notes."""
    if count == 0:
        return
    floor = _notes_floor(_meta_get(doc, "cadstudio_sheet"), count)
    blocked = [
        rec["id"]
        for rec in _meta_json(doc, "cadstudio_views")
        if _view_top(doc, rec) > floor + 0.001  # the layout rounds centers to 0.001 mm
    ]
    if blocked:
        raise _Failure(
            "INVALID_OPERATION",
            "The notes need the top of the sheet; move these views down: %s."
            % ", ".join(blocked),
            {"reason": "note_overlaps_view", "views": blocked},
        )


def _notes(doc):
    return json.loads(_meta_get(doc, "cadstudio_notes", "[]"))


def _op_add_view(App, doc, params, ctx):
    _techdraw()
    page, source = _drawing_parts(doc)
    scale = float(_meta_get(doc, "cadstudio_scale"))
    vid, direction = params["view_id"], params["direction"]
    if doc.getObject("view_" + vid) is not None:
        raise _Failure(
            "INVALID_OPERATION", "View id %r is already used." % vid, {"view_id": vid}
        )
    d, x = _VIEW_BASIS[direction]
    view = doc.addObject("TechDraw::DrawViewPart", "view_" + vid)
    page.addView(view)
    view.Source = [source]
    view.Direction = App.Vector(*d)
    view.XDirection = App.Vector(*x)
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X = params["position"]["x"]
    view.Y = params["position"]["y"]
    view.Label = vid
    view.HardHidden = bool(params["show_hidden"])
    doc.recompute()
    geom = _view_geometry(view, scale)
    views = _meta_json(doc, "cadstudio_views")
    views.append(
        {
            "id": vid,
            "direction": direction,
            "x": params["position"]["x"],
            "y": params["position"]["y"],
            "show_hidden": bool(params["show_hidden"]),
        }
    )
    _meta_put_json(doc, "cadstudio_views", views)
    _require_notes_clear(doc, len(_notes(doc)))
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
            "view_%s_visible_edges" % vid,
            "edges",
            ">0",
            len(geom["edges"]),
            None,
            "",
            len(geom["edges"]) > 0,
        ),
    ]
    if direction != "isometric" and geom["edges"]:
        mx0, my0, mx1, my1 = _model_view_bounds(source.Shape, direction)
        expected_w = mx1 - mx0
        rel = (
            abs(geom["measured_width"] - expected_w) / expected_w if expected_w else 1.0
        )
        checks.append(
            _check(
                "view_%s_scale_measured" % vid,
                "scale",
                round(expected_w * scale, 6),
                round(geom["measured_width"] * scale, 6),
                _SCALE_MEASURED_REL_TOL,
                "mm",
                rel <= _SCALE_MEASURED_REL_TOL,
                ""
                if rel <= _SCALE_MEASURED_REL_TOL
                else "The drawn width does not match the model width at the sheet scale.",
            )
        )
    return {
        "validation": _report(checks),
        "view": {
            "id": vid,
            "direction": direction,
            "edge_count": len(geom["edges"]),
            "bounds": [round(v, 4) for v in geom["bounds"]],
        },
    }
