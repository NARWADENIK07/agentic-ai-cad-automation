"""Drawings: dimensions and hole callouts."""

import math

from .common import _Failure
from .drawing_sections import _kept_half_center, _section_plane, _source_hole
from .drawing_sheet import (
    _CIRCLE_MATCH_MM,
    _drawing_parts,
    _meta_get,
    _meta_json,
    _meta_put_json,
    _techdraw,
)
from .drawing_views import (
    _basis,
    _model_view_bounds,
    _project,
    _view_geometry,
    _view_object,
    _view_record,
)
from .holes import _measure_holes
from .validation import _check, _recompute_check, _report


def _drawn_between(edges, a, b):
    """True when the drawn edges cover the straight line from ``a`` to ``b`` without a gap.

    Vertices at both ends are not enough: two separate bores on one axis can have an end at each point
    (F33-HOLE-MERGE), and the length between them would then be a false depth.
    """
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length <= _CIRCLE_MATCH_MM:
        return False
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    spans = []
    for poly in edges:
        for p, q in zip(poly, poly[1:]):
            on = [
                (
                    (x - a[0]) * ux + (y - a[1]) * uy,
                    abs((y - a[1]) * ux - (x - a[0]) * uy),
                )
                for x, y in (p, q)
            ]
            if max(on[0][1], on[1][1]) <= _CIRCLE_MATCH_MM:
                spans.append(sorted((on[0][0], on[1][0])))
    reached = 0.0
    for lo, hi in sorted(spans):
        if lo > reached + _CIRCLE_MATCH_MM:
            break
        reached = max(reached, hi)
    return reached >= length - _CIRCLE_MATCH_MM


def _bore_wall(view, view_rec, source, hole_index, scale, geom):
    """The two ends of one bore wall in a section view, found among TechDraw's own vertices.

    Returns ``(hole, axis in the view, (vertex index, u, v) at each end)``.
    """
    import FreeCAD as App

    hole = _source_hole(source, hole_index)
    normal, origin = _section_plane(source, view_rec["hole_index"], view_rec["axis"])
    low, along = App.Vector(*hole["center_mm"]), App.Vector(*hole["axis"])
    if abs(along.dot(normal)) > 1e-6 or abs((low - origin).dot(normal)) > 1e-3:
        raise _Failure(
            "INVALID_OPERATION",
            "Hole %d is not cut through its axis in view %r."
            % (hole_index, view_rec["id"]),
            {"reason": "hole_not_in_section", "hole_index": hole_index},
        )
    direction = view_rec["direction"]
    cx, cy, _, _ = _kept_half_center(source.Shape, direction, normal, origin)
    gx, gy = geom["center"]
    verts = [
        (k, q.x / scale - gx, -q.y / scale - gy)
        for k, q in enumerate(view.getVisibleVertexes())
    ]
    across = normal.cross(along) * (hole["diameter_mm"] / 2.0)
    for side in (across, across * -1.0):
        found = []
        for point in (low + side, low + side + along * hole["depth_mm"]):
            u, v = _project(direction, point)
            near = [
                q
                for q in verts
                if math.hypot(q[1] - (u - cx), q[2] - (v - cy)) <= _CIRCLE_MATCH_MM
            ]
            if near:
                found.append(near[0])
        if len(found) == 2 and _drawn_between(
            geom["edges"], found[0][1:], found[1][1:]
        ):
            du, dv = found[1][1] - found[0][1], found[1][2] - found[0][2]
            return hole, ("x" if abs(du) > abs(dv) else "y"), found
    raise _Failure(
        "INVALID_OPERATION",
        "The wall of hole %d is not drawn from end to end in view %r."
        % (hole_index, view_rec["id"]),
        {"reason": "hole_not_visible", "hole_index": hole_index},
    )


def _hole_in_view(source, view_rec, geom, hole_index):
    """The measured source hole, its center in view units (origin at the view bounds center) and its circle edge."""
    direction = view_rec["direction"]
    holes = _measure_holes(source.Shape)
    if hole_index >= len(holes):
        raise _Failure(
            "INVALID_PARAMETERS",
            "The part has %d holes; hole_index %d does not exist."
            % (len(holes), hole_index),
            {"holes": len(holes), "hole_index": hole_index},
        )
    hole = holes[hole_index]
    dv, _, _ = _basis(direction)
    axis = hole["axis"]
    if (
        direction == "isometric"
        or abs(abs(dv.x * axis[0] + dv.y * axis[1] + dv.z * axis[2]) - 1.0) > 1e-6
    ):
        raise _Failure(
            "INVALID_OPERATION",
            "Hole %d is not seen as a circle in the %s view." % (hole_index, direction),
            {
                "reason": "hole_not_circle_in_view",
                "hole_index": hole_index,
                "view": view_rec["id"],
            },
        )
    import FreeCAD as App

    mx0, my0, mx1, my1 = _model_view_bounds(source.Shape, direction)
    px, py = _project(direction, App.Vector(*hole["center_mm"]))
    wanted = (px - (mx0 + mx1) / 2, py - (my0 + my1) / 2)
    best = None
    for k, cx, cy, r in geom["circles"]:
        dist = ((cx - wanted[0]) ** 2 + (cy - wanted[1]) ** 2) ** 0.5
        # Concentric circles (a counterbore) share a center, so the radius must match too (D-049 addendum 1).
        off = max(dist, abs(r - hole["diameter_mm"] / 2.0))
        if off <= _CIRCLE_MATCH_MM and (best is None or off < best[0]):
            best = (off, k, cx, cy, r)
    if best is None:
        raise _Failure(
            "INVALID_OPERATION",
            "Hole %d does not appear as a visible circle in view %r."
            % (hole_index, view_rec["id"]),
            {
                "reason": "hole_not_visible",
                "hole_index": hole_index,
                "view": view_rec["id"],
            },
        )
    return hole, best


_REACHED_MM = 1e-3  # corner points this close to the drawn outline carry the overall size; no check uses it (D-098)
_SAME_MM = 0.01  # holes of one callout, or of one shared position, differ by no more than this (D-056)


def _hole_group(source, view_rec, geom, kind, axis, indexes):
    """Measure every hole of a grouped dimension; returns how many different circles the view shows for them.

    Each hole must exist and be a visible circle. For a ``diameter`` all must have the first one's diameter and
    depth, for a ``position`` the first one's coordinate along ``axis``.
    """
    first, edges = None, set()
    for index in indexes:
        hole, (_, edge, cx, cy, _) = _hole_in_view(source, view_rec, geom, index)
        found = (
            {"diameter_mm": hole["diameter_mm"], "depth_mm": hole["depth_mm"]}
            if kind == "diameter"
            else {"position_mm": cx if axis == "x" else cy}
        )
        first = first or found
        for name, value in found.items():
            if abs(value - first[name]) > _SAME_MM:
                raise _Failure(
                    "INVALID_OPERATION",
                    "Hole %d does not belong to this dimension: %s is %.3f mm, the first hole has %.3f mm."
                    % (index, name[:-3], value, first[name]),
                    {
                        "reason": "holes_differ",
                        "hole_index": index,
                        "what": name,
                        "value_mm": round(value, 6),
                        "first_mm": round(first[name], 6),
                    },
                )
        if edge in edges:
            raise _Failure(
                "INVALID_OPERATION",
                "Hole %d is the same circle in this view as another hole of the group."
                % index,
                {"reason": "same_circle", "hole_index": index},
            )
        edges.add(edge)
    return len(edges)


def _callout_prefix(standard, count, dxf=False):
    """TechDraw format of a grouped diameter: ``4× Ø%.2w`` (``%.2w`` drops trailing zeros).

    In a DXF the signs are ASCII codes: TechDraw writes UTF-8 into a file that declares ANSI_1252 (D-056).
    """
    times, dia = ("X" if standard == "ASME" else "\u00d7"), "\u00d8"
    if dxf:
        times, dia = times.replace("\u00d7", "\\U+00D7"), "%%c"
    return ("%d%s " % (count, times) if count > 1 else "") + dia + "%.2w"


def _drawn_dimension(doc, rec, source, geom, view_rec):
    """Measure one recorded dimension on the drawing itself: ``{"value_mm", "p1", "p2", "valid"}``.

    ``length`` and ``diameter`` read the TechDraw object's raw value; ``position`` is measured from the
    circle center and the lower-left corner of the view geometry.
    """
    x0, y0, x1, y1 = geom["bounds"]
    obj = doc.getObject("dim_" + rec["id"])
    kind, axis = rec["kind"], rec.get("axis")
    if kind == "length":
        value = abs(obj.getRawValue())
        p1 = (x0, y0)
        p2 = (x1, y0) if axis == "x" else (x0, y1)
        return {"value_mm": value, "p1": p1, "p2": p2, "valid": bool(obj.isValid())}
    if kind == "depth":
        view = _view_object(doc, view_rec["id"])
        scale = float(_meta_get(doc, "cadstudio_scale"))
        _, _, ends = _bore_wall(view, view_rec, source, rec["hole_index"], scale, geom)
        return {
            "value_mm": abs(obj.getRawValue()),
            "p1": ends[0][1:],
            "p2": ends[1][1:],
            "valid": bool(obj.isValid()),
        }
    _, (_, k, cx, cy, r) = _hole_in_view(source, view_rec, geom, rec["hole_index"])
    if kind == "diameter":
        return {
            "value_mm": abs(obj.getRawValue()),
            "p1": (cx, cy),
            "p2": (cx + r, cy),
            "valid": bool(obj.isValid()),
        }
    if axis == "x":
        return {"value_mm": cx - x0, "p1": (x0, y0), "p2": (cx, y0), "valid": True}
    return {"value_mm": cy - y0, "p1": (x0, y0), "p2": (x0, cy), "valid": True}


def _model_dimension(source, view_rec, geom, rec):
    """What the source model says the dimension is, measured on the part's own shape (not on the view)."""
    if rec["kind"] == "depth":
        return _source_hole(source, rec["hole_index"])["depth_mm"]
    direction = view_rec["direction"]
    mx0, my0, mx1, my1 = _model_view_bounds(source.Shape, direction)
    idx = 0 if rec.get("axis") == "x" else 1
    if rec["kind"] == "length":
        return (mx1 - mx0) if idx == 0 else (my1 - my0)
    hole, best = _hole_in_view(source, view_rec, geom, rec["hole_index"])
    if rec["kind"] == "diameter":
        return hole["diameter_mm"]
    import FreeCAD as App

    px, py = _project(direction, App.Vector(*hole["center_mm"]))
    return (px - mx0) if idx == 0 else (py - my0)


def _overall_dimension(doc, view, rec, geom, scale):
    """The TechDraw dimension of an overall size.

    Between the two outermost corner points when they reach the drawn outline. A round end has no corner point; then
    TechDraw measures the whole outline itself (D-098). The expected size plays no part in this choice.
    """
    verts = view.getVisibleVertexes()
    if len(verts) < 2:
        raise _Failure(
            "INVALID_OPERATION",
            "View %r has too few vertices to dimension." % rec["view"],
            {"view_id": rec["view"]},
        )
    sel = 0 if rec["axis"] == "x" else 1
    pts = [(k, (q.x, q.y)[sel]) for k, q in enumerate(verts)]
    lo, hi = min(pts, key=lambda p: p[1]), max(pts, key=lambda p: p[1])
    drawn = geom[("measured_width", "measured_height")[sel]]
    name = "dim_" + rec["id"]
    if abs((hi[1] - lo[1]) / scale - drawn) <= _REACHED_MM:
        dim = doc.addObject("TechDraw::DrawViewDimension", name)
        ends = [(view, "Vertex%d" % lo[0]), (view, "Vertex%d" % hi[0])]
    else:
        dim = doc.addObject("TechDraw::DrawViewDimExtent", name)
        dim.DirExtent = sel
        dim.Source = [(view, [""])]
        ends = [(view, "")]
    dim.Type = "DistanceX" if sel == 0 else "DistanceY"
    dim.References2D = ends
    return dim


def _op_add_dimension(App, doc, params, ctx):
    _techdraw()
    page, source = _drawing_parts(doc)
    scale = float(_meta_get(doc, "cadstudio_scale"))
    did, vid, kind = params["dimension_id"], params["view_id"], params["kind"]
    view = _view_object(doc, vid)
    view_rec = _view_record(doc, vid)
    if doc.getObject("dim_" + did) is not None or any(
        r["id"] == did for r in _meta_json(doc, "cadstudio_dimensions")
    ):
        raise _Failure(
            "INVALID_OPERATION",
            "Dimension id %r is already used." % did,
            {"dimension_id": did},
        )
    if view_rec.get("kind") == "detail" or (view_rec.get("kind") == "section") != (
        kind == "depth"
    ):
        raise _Failure(
            "INVALID_OPERATION",
            "A depth is dimensioned on a section view, a section view takes only depths, and a detail view "
            "takes no dimensions.",
            {"reason": "kind_not_on_this_view", "view_id": vid, "kind": kind},
        )
    geom = _view_geometry(view, scale)
    if not geom["edges"]:
        raise _Failure(
            "INVALID_OPERATION",
            "View %r has no visible edges to dimension." % vid,
            {"view_id": vid},
        )
    rec = {
        "id": did,
        "view": vid,
        "kind": kind,
        "axis": params.get("axis"),
        "hole_index": params.get("hole_index"),
    }
    rec["source"] = "derived" if kind == "position" else "measured"
    count = None
    if params.get("hole_indexes"):
        group = list(params["hole_indexes"])
        count = _hole_group(source, view_rec, geom, kind, rec["axis"], group)
        # The dimension is drawn at the first hole; ``hole_indexes`` marks a grouped drawing.
        rec.update(hole_index=group[0], hole_indexes=group)
    if kind in ("length", "diameter", "depth"):
        if kind == "length":
            dim = _overall_dimension(doc, view, rec, geom, scale)
        else:
            dim = doc.addObject("TechDraw::DrawViewDimension", "dim_" + did)
        if kind == "depth":
            _, rec["axis"], ends = _bore_wall(
                view, view_rec, source, params["hole_index"], scale, geom
            )
            dim.Type = "DistanceX" if rec["axis"] == "x" else "DistanceY"
            dim.References2D = [(view, "Vertex%d" % e[0]) for e in ends]
        elif kind == "diameter":
            _, best = _hole_in_view(source, view_rec, geom, rec["hole_index"])
            dim.Type = "Diameter"
            if count:
                dim.FormatSpec = _callout_prefix(
                    _meta_get(doc, "cadstudio_standard"), count
                )
            dim.References2D = [(view, "Edge%d" % best[1])]
        page.addView(dim)
        dim.Label = did
        doc.recompute()
    recs = _meta_json(doc, "cadstudio_dimensions")
    recs.append(rec)
    _meta_put_json(doc, "cadstudio_dimensions", recs)
    drawn = _drawn_dimension(doc, rec, source, geom, view_rec)
    model_value = _model_dimension(source, view_rec, geom, rec)
    tol = ctx["linear_tol"]
    checks = [
        _recompute_check(doc),
        _check(
            "dimension_valid_%s" % did,
            "dimension",
            True,
            drawn["valid"],
            None,
            "",
            drawn["valid"],
        ),
        _check(
            "dimension_value_%s" % did,
            "dimension",
            round(model_value, 6),
            round(drawn["value_mm"], 6),
            tol,
            "mm",
            abs(drawn["value_mm"] - model_value) <= tol,
            ""
            if abs(drawn["value_mm"] - model_value) <= tol
            else "The drawing shows %.3f mm but the part measures %.3f mm."
            % (drawn["value_mm"], model_value),
        ),
    ]
    expected = params.get("expected_mm")
    if expected is not None:
        ok = abs(drawn["value_mm"] - expected) <= tol
        checks.append(
            _check(
                "dimension_expected_%s" % did,
                "dimension",
                expected,
                round(drawn["value_mm"], 6),
                tol,
                "mm",
                ok,
                ""
                if ok
                else "The drawing shows %.3f mm but %.3f mm was expected."
                % (drawn["value_mm"], expected),
            )
        )
    return {
        "validation": _report(checks),
        "dimension": {
            "id": did,
            "view": vid,
            "kind": kind,
            "value_mm": round(drawn["value_mm"], 6),
            "source": rec["source"],
            **({"hole_indexes": rec["hole_indexes"], "count": count} if count else {}),
        },
    }
