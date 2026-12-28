"""Drawings: detail views (F33)."""

from .common import _Failure
from .drawing_dimensions import _hole_in_view
from .drawing_sheet import (
    DRAWING_SOURCE,
    _drawing_parts,
    _meta_get,
    _meta_json,
    _meta_put_json,
    _techdraw,
)
from .drawing_views import (
    _basis,
    _detail_geometry,
    _model_view_bounds,
    _notes,
    _project,
    _require_notes_clear,
    _view_geometry,
    _view_object,
    _view_record,
)
from .validation import _check, _recompute_check, _report


def _op_add_detail_view(App, doc, params, ctx):
    _techdraw()
    page, source = _drawing_parts(doc)
    sheet_scale = float(_meta_get(doc, "cadstudio_scale"))
    vid, label = params["view_id"], params["label"]
    hole_index, ratio = params["anchor"]["hole_index"], params["ratio"]
    radius = float(params["radius_mm"])
    views = _meta_json(doc, "cadstudio_views")
    if doc.getObject("view_" + vid) is not None:
        raise _Failure(
            "INVALID_OPERATION", "View id %r is already used." % vid, {"view_id": vid}
        )
    if any(v.get("label") == label for v in views):
        raise _Failure(
            "INVALID_OPERATION",
            "View label %r is already used." % label,
            {"reason": "label_used", "label": label},
        )
    base = _view_object(doc, params["base_view"])
    base_rec = _view_record(doc, params["base_view"])
    if (
        base_rec.get("kind") in ("section", "detail")
        or base_rec["direction"] == "isometric"
    ):
        raise _Failure(
            "INVALID_PARAMETERS",
            "The base view of a detail must be a plain view.",
            {"reason": "base_view_not_plain", "base_view": params["base_view"]},
        )
    if any(
        v.get("kind") == "detail" and v["base_view"] == params["base_view"]
        for v in views
    ):
        raise _Failure(
            "INVALID_OPERATION",
            "View %r already has a detail circle; one per view is supported."
            % params["base_view"],
            {"reason": "base_view_has_detail", "base_view": params["base_view"]},
        )
    if ratio <= sheet_scale:
        raise _Failure(
            "INVALID_PARAMETERS",
            "The detail ratio must be larger than the sheet scale.",
            {
                "reason": "ratio_not_larger",
                "ratio": ratio,
                "sheet_scale": sheet_scale,
            },
        )
    base_geom = _view_geometry(base, sheet_scale)
    hole, _ = _hole_in_view(source, base_rec, base_geom, hole_index)
    if radius <= hole["diameter_mm"] / 2.0 * 1.05:
        raise _Failure(
            "INVALID_PARAMETERS",
            "The detail circle must be larger than the hole.",
            {
                "reason": "radius_too_small",
                "radius_mm": radius,
                "hole_diameter_mm": hole["diameter_mm"],
            },
        )
    direction = base_rec["direction"]
    dv, xv, _ = _basis(direction)
    mx0, my0, mx1, my1 = _model_view_bounds(source.Shape, direction)
    px, py = _project(direction, App.Vector(*hole["center_mm"]))
    view = doc.addObject("TechDraw::DrawViewDetail", "view_" + vid)
    page.addView(view)
    view.BaseView = base
    view.Source = [source]
    view.Direction = dv
    view.XDirection = xv
    # Base view 2D coordinates (S2): part mm, Y up, origin at the center of the base view. Not world coordinates.
    view.AnchorPoint = App.Vector(px - (mx0 + mx1) / 2, py - (my0 + my1) / 2, 0)
    view.Radius = radius
    view.Reference = label
    view.ScaleType = "Custom"
    view.Scale = ratio
    view.X = params["position"]["x"]
    view.Y = params["position"]["y"]
    view.Label = vid
    doc.recompute()
    geom = _detail_geometry(view)
    views.append(
        {
            "id": vid,
            "kind": "detail",
            "direction": direction,
            "x": params["position"]["x"],
            "y": params["position"]["y"],
            "show_hidden": False,
            "base_view": params["base_view"],
            "label": label,
            "hole_index": hole_index,
            "ratio": ratio,
        }
    )
    _meta_put_json(doc, "cadstudio_views", views)
    _require_notes_clear(doc, len(_notes(doc)))
    count = len(geom["edges"])
    checks = [
        _recompute_check(doc),
        _check(
            "view_%s_scale" % vid,
            "scale",
            ratio,
            float(view.Scale),
            1e-6,
            "",
            abs(float(view.Scale) - ratio) <= 1e-6,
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
    ]
    return {
        "validation": _report(checks),
        "view": {
            "id": vid,
            "kind": "detail",
            "direction": direction,
            "label": label,
            "base_view": params["base_view"],
            "ratio": ratio,
            "edge_count": count,
        },
    }
