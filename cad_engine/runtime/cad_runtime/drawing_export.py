"""Drawings: the drawing model for the app, and the DXF that TechDraw writes."""

import json
import math
import os

from .common import _Failure, _sha256_file
from .documents import _written_files
from .drawing_annotations import _marks_of_view, _recognized_holes
from .drawing_dimensions import _callout_prefix, _drawn_dimension, _hole_group
from .drawing_sections import _section_data, _source_hole
from .drawing_sheet import _drawing_parts, _meta_get, _meta_json, _techdraw
from .drawing_views import (
    _box_of_step,
    _detail_geometry,
    _hidden_polylines,
    _notes,
    _round_edges,
    _view_geometry,
    _view_object,
)
from .holes import _holes_info


# TechDraw's DXF writer draws a dimension line this far from the point ``X``, ``Y`` (fixed in its code).
_DXF_LINE_GAP_MM = 5.0


def _place_dimensions(App, doc, places, scale):
    """Move the dimensions and draw the leaders, only in memory: an export never saves the drawing (D-060, D-061).

    ``places``: dimension id -> ``text`` (middle of the baseline) and ``lines`` (segments), sheet mm from the center
    of the view; a size or depth has ``line`` instead, the place of its dimension line. TechDraw writes no leader for a diameter, so each one is drawn as cosmetic lines of the view.
    """
    views = {rec["id"]: rec["view"] for rec in _meta_json(doc, "cadstudio_dimensions")}
    touched = {}
    for did, place in places.items():
        dim = doc.getObject("dim_" + did)
        dim.X, dim.Y = place["text"]
        if "line" in place:
            # The side of the gap depends on the order of the two measured points.
            a, b = dim.getLinearPoints()
            if dim.Type == "DistanceX":
                dim.Y = place["line"] + math.copysign(_DXF_LINE_GAP_MM, b.x - a.x)
            else:
                dim.X = place["line"] - math.copysign(_DXF_LINE_GAP_MM, b.y - a.y)
            continue
        view = touched.setdefault(views[did], _view_object(doc, views[did]))
        for (ax, ay), (bx, by) in place["lines"]:
            view.makeCosmeticLine(
                App.Vector(ax / scale, ay / scale, 0),
                App.Vector(bx / scale, by / scale, 0),
            )
    for view in touched.values():
        view.recompute()


def _write_dxf(page, params, ctx):
    """Write the page with TechDraw's own DXF writer into the workspace staging folder (F33 D-048).

    The app copies the file to ``exports`` and re-reads it; the staged file is removed by the app.
    """
    import TechDraw

    staging = os.path.join(ctx["workspace"], "staging")
    os.makedirs(staging, exist_ok=True)
    path = os.path.join(staging, "%s.%s.dxf" % (params["name"], os.urandom(8).hex()))
    _written_files.append(path)
    TechDraw.writeDXFPage(page, path)
    if not os.path.isfile(path):
        raise _Failure(
            "EXPORT_FAILED",
            "TechDraw wrote no DXF file.",
            {"reason": "dxf_not_written"},
        )
    return path


def _op_export_drawing(App, doc, params, ctx):
    """Read-only: rebuild the drawing model and the part's own measurements for the app to render and verify."""
    _techdraw()
    page, source = _drawing_parts(doc)
    scale = float(_meta_get(doc, "cadstudio_scale"))
    views, dims = [], []
    circles, detail_holes = {}, {}
    marked, unmarked = [], []
    recorded = {rec["id"]: rec for rec in _meta_json(doc, "cadstudio_views")}
    for view in [
        o
        for o in doc.Objects
        if o.TypeId
        in (
            "TechDraw::DrawViewPart",
            "TechDraw::DrawViewSection",
            "TechDraw::DrawViewDetail",
        )
    ]:
        rec = recorded.get(view.Name[len("view_") :])
        if rec is None:
            continue
        view.recompute()
        detail = rec.get("kind") == "detail"
        geom = _detail_geometry(view) if detail else _view_geometry(view, scale)
        mx0, my0, mx1, my1 = geom["bounds"]
        if detail:
            # Where the saved view really points, not where it was asked to point.
            anchor = view.AnchorPoint
            circles[rec["base_view"]] = {
                "center": (round(anchor.x, 4), round(anchor.y, 4)),
                "radius_mm": float(view.Radius),
                "label": rec["label"],
                "ratio": rec["ratio"],
            }
            detail_holes[rec["id"]] = rec["hole_index"]
        marks = []
        if rec.get("center_marks"):
            marks, left_out = _marks_of_view(source, rec, geom)
            marked.append(rec["id"])
            unmarked.extend(left_out)
        views.append(
            {
                "id": rec["id"],
                "direction": rec["direction"],
                "scale": float(view.Scale),
                "center_mm": (rec["x"], rec["y"]),
                "bounds": {
                    "min": (round(mx0, 4), round(my0, 4)),
                    "max": (round(mx1, 4), round(my1, 4)),
                },
                "edges": _round_edges(geom["edges"]),
                "hidden_edges": _round_edges(
                    _hidden_polylines(view, scale, geom)
                    if rec.get("show_hidden")
                    else []
                ),
                **(
                    _section_data(doc, view, rec, source, geom)
                    if rec.get("kind") == "section"
                    else {}
                ),
                **({"kind": "detail", "label": rec["label"]} if detail else {}),
                "center_marks": marks,
                "_geom": geom,
                "_rec": rec,
            }
        )
    by_view = {v["id"]: v for v in views}
    expected_depths = []
    for rec in _meta_json(doc, "cadstudio_dimensions"):
        v = by_view[rec["view"]]
        drawn = _drawn_dimension(doc, rec, source, v["_geom"], v["_rec"])
        dims.append(
            {
                "id": rec["id"],
                "view": rec["view"],
                "kind": rec["kind"],
                "axis": rec.get("axis"),
                "value_mm": round(drawn["value_mm"], 6),
                "source": rec["source"],
                "p1": tuple(round(c, 4) for c in drawn["p1"]),
                "p2": tuple(round(c, 4) for c in drawn["p2"]),
            }
        )
        group = rec.get("hole_indexes")
        if group:  # counted again on the saved drawing, not taken from the record
            count = _hole_group(
                source, v["_rec"], v["_geom"], rec["kind"], rec.get("axis"), group
            )
            dims[-1].update(hole_indexes=group, count=count)
            if rec["kind"] == "diameter" and params.get("format") == "DXF":
                # Only in memory, for this file; the saved drawing keeps the plain signs.
                doc.getObject("dim_" + rec["id"]).FormatSpec = _callout_prefix(
                    _meta_get(doc, "cadstudio_standard"), count, dxf=True
                )
        if rec["kind"] == "depth":
            expected_depths.append(
                {
                    "id": rec["id"],
                    "view": rec["view"],
                    "kind": "depth",
                    "axis": rec["axis"],
                    "expected_mm": _source_hole(source, rec["hole_index"])["depth_mm"],
                    "source": "measured",
                    "hole_index": rec["hole_index"],
                }
            )
    for v in views:
        if v["id"] in circles:
            v["detail_circle"] = circles[v["id"]]
        v.pop("_geom")
        v.pop("_rec")
    shape = source.Shape
    box = _box_of_step(shape)
    part_path = os.path.join(
        ctx["workspace"],
        "documents",
        _meta_get(doc, "cadstudio_source_document") + ".FCStd",
    )
    current = _sha256_file(part_path) if os.path.isfile(part_path) else None
    stored = _meta_get(doc, "cadstudio_source_sha256")
    if current is not None and current != stored:
        ctx["warnings"].append(
            {
                "code": "SOURCE_CHANGED",
                "message": "The part document changed after this drawing was made; the drawing shows the earlier shape.",
            }
        )
    # D-060, D-061: with layout rules 2 the app decides where a callout stands, with 3 also a size or depth, from what
    # this call returns. It then calls again with ``dxf_places``, and only that call writes the DXF.
    layout_rules = int(_meta_get(doc, "cadstudio_layout_rules", "1"))
    dxf_path = None
    if params.get("format") == "DXF":
        places = params.get("dxf_places")
        if places is not None:
            _place_dimensions(App, doc, places, scale)
        if (
            places is not None
            or layout_rules < 2
            or not any(
                d["kind"] == "diameter"
                or (layout_rules >= 3 and d["kind"] != "position")
                for d in dims
            )
        ):
            dxf_path = _write_dxf(page, params, ctx)
    # D-059: a drawing without a record was made with 16, and is measured as it was then.
    hole_limit = int(_meta_get(doc, "cadstudio_hole_limit", "16"))
    return {
        "dxf_path": dxf_path,
        "drawing": {
            "title": _meta_get(doc, "cadstudio_title"),
            "source_document": _meta_get(doc, "cadstudio_source_document"),
            "source_sha256": stored,
            "sheet": _meta_get(doc, "cadstudio_sheet"),
            "standard": _meta_get(doc, "cadstudio_standard"),
            # Drawings saved before D-048 have no record; they were drawn third-angle (audit K-2).
            "projection": _meta_get(doc, "cadstudio_projection", "third_angle"),
            "projection_stated": _meta_get(doc, "cadstudio_projection") is not None,
            "hole_limit": hole_limit,
            "layout_rules": layout_rules,
            "scale": scale,
            "units": "mm",
            "views": views,
            "dimensions": dims,
            "skipped": [],
            "notes": _notes(doc),
        },
        "source_model": {
            "body": {
                "bounding_box_mm": {
                    "min": [box.XMin, box.YMin, box.ZMin],
                    "max": [box.XMax, box.YMax, box.ZMax],
                },
                **_holes_info(shape, hole_limit),
            },
        },
        "source_changed": current is not None and current != stored,
        "expected_views": [rec["direction"] for rec in recorded.values()],
        "expected_depths": expected_depths,
        "detail_holes": detail_holes,
        "center_mark_views": marked,
        "center_marks_skipped": unmarked,
        "recognized_holes": _recognized_holes(shape) if marked else [],
        "title_fields": json.loads(_meta_get(doc, "cadstudio_title_fields", "null")),
    }
