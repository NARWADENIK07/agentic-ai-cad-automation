"""Drawings: center marks, notes and the title block (F33)."""

import math

from .common import _Failure
from .drawing_sheet import (
    _CIRCLE_MATCH_MM,
    _drawing_parts,
    _fill_template,
    _meta_get,
    _meta_json,
    _meta_put_json,
    _techdraw,
)
from .drawing_views import (
    _MAX_NOTES,
    _SHEET_HEIGHT_MM,
    _basis,
    _model_view_bounds,
    _notes,
    _project,
    _require_notes_clear,
    _view_geometry,
    _view_object,
    _view_record,
)
from .holes import _measure_holes
from .recognition import _recognize_features
from .validation import _check, _recompute_check, _report


def _marks_of_view(source, view_rec, geom):
    """Center marks of a plain view: ``(marks, skipped)``, placed from ``_measure_holes``.

    A hole counts when the view shows it as a visible circle. One that the F22 recognizer does not report
    is listed as skipped and gets no mark (D-048 addendum 4).
    """
    import FreeCAD as App

    shape, direction = source.Shape, view_rec["direction"]
    dv, _, _ = _basis(direction)
    mx0, my0, mx1, my1 = _model_view_bounds(shape, direction)
    known = _recognized_holes(shape)
    marks, skipped = [], []
    for k, hole in enumerate(_measure_holes(shape)):
        axis = App.Vector(*hole["axis"])
        if abs(abs(dv.dot(axis)) - 1.0) > 1e-6:
            continue
        center = App.Vector(*hole["center_mm"])
        px, py = _project(direction, center)
        u, v, r = px - (mx0 + mx1) / 2, py - (my0 + my1) / 2, hole["diameter_mm"] / 2
        if not any(
            math.hypot(cx - u, cy - v) <= _CIRCLE_MATCH_MM
            and abs(cr - r) <= _CIRCLE_MATCH_MM
            for _, cx, cy, cr in geom["circles"]
        ):
            continue
        if any(
            math.hypot(m["center"][0] - u, m["center"][1] - v) <= _CIRCLE_MATCH_MM
            and abs(m["radius_mm"] - r) <= _CIRCLE_MATCH_MM
            for m in marks
        ):
            continue  # another bore on the same axis: one circle, one mark (D-089)
        confirmed = any(
            abs(h["diameter_mm"] - hole["diameter_mm"]) <= 0.01
            and App.Vector(*h["center_mm"]).distanceToLine(center, axis) <= 0.01
            for h in known
        )
        if confirmed:
            marks.append(
                {
                    "center": (round(u, 4), round(v, 4)),
                    "radius_mm": r,
                    "hole_index": k,
                }
            )
        else:
            skipped.append(
                {
                    "id": "%s_hole_%d_center_mark" % (view_rec["id"], k),
                    "reason": "no center mark: the feature recognizer does not confirm this hole "
                    "(for example a counterbore)",
                }
            )
    return marks, skipped


def _recognized_holes(shape):
    keys = ("center_mm", "axis", "diameter_mm")
    return [
        {key: f[key] for key in keys}
        for f in _recognize_features(shape)["features"]
        if f["type"] == "hole"
    ]


def _op_add_annotation(App, doc, params, ctx):
    _techdraw()
    page, source = _drawing_parts(doc)
    if params["kind"] == "note":
        notes = _notes(doc)
        if len(notes) >= _MAX_NOTES:
            raise _Failure(
                "INVALID_OPERATION",
                "A drawing has at most %d notes." % _MAX_NOTES,
                {"reason": "too_many_notes"},
            )
        notes.append(params["text"])
        _require_notes_clear(doc, len(notes))
        _meta_put_json(doc, "cadstudio_notes", notes)
        # Also on the FreeCAD page, so that TechDraw's DXF carries the note.
        note = doc.addObject("TechDraw::DrawViewAnnotation", "note_%d" % len(notes))
        page.addView(note)
        note.Text = ["%d. %s" % (len(notes), params["text"])]
        note.X = 60
        note.Y = (
            _SHEET_HEIGHT_MM[_meta_get(doc, "cadstudio_sheet")]
            - 19.0
            - 4.0 * (len(notes) - 1)
        )
        doc.recompute()
        return {
            "validation": _report([_recompute_check(doc)]),
            "annotation": {
                "kind": "note",
                "number": len(notes),
                "text": params["text"],
            },
        }
    vid = params["view_id"]
    view, rec = _view_object(doc, vid), _view_record(doc, vid)
    if rec.get("kind") in ("section", "detail") or rec["direction"] == "isometric":
        raise _Failure(
            "INVALID_PARAMETERS",
            "Center marks go on a plain view.",
            {"reason": "view_not_plain", "view_id": vid},
        )
    if rec.get("center_marks"):
        raise _Failure(
            "INVALID_OPERATION",
            "View %r already has center marks." % vid,
            {"reason": "already_marked", "view_id": vid},
        )
    geom = _view_geometry(view, float(view.Scale))
    marks, skipped = _marks_of_view(source, rec, geom)
    if not marks:
        raise _Failure(
            "INVALID_OPERATION",
            "View %r shows no hole that can be marked." % vid,
            {"reason": "no_holes_to_mark", "view_id": vid, "skipped": skipped},
        )
    views = _meta_json(doc, "cadstudio_views")
    for item in views:
        if item["id"] == vid:
            item["center_marks"] = True
    _meta_put_json(doc, "cadstudio_views", views)
    return {
        "validation": _report([_recompute_check(doc)]),
        "annotation": {
            "kind": "center_marks",
            "view": vid,
            "holes": [m["hole_index"] for m in marks],
            "skipped": skipped,
        },
    }


def _op_set_title_block(App, doc, params, ctx):
    """Keep the validated fields in the document and show them in its title block. The app builds and draws the
    title block of the PDF and SVG at export."""
    _techdraw()
    _drawing_parts(doc)
    _meta_put_json(doc, "cadstudio_title_fields", params["fields"])
    _fill_template(doc, params["fields"])
    stored = _meta_json(doc, "cadstudio_title_fields")
    same = stored == params["fields"]
    names = sorted(params["fields"])
    return {
        "validation": _report(
            [
                _recompute_check(doc),
                _check(
                    "titleblock_fields",
                    "drawing",
                    names,
                    sorted(stored),
                    None,
                    "",
                    same,
                ),
            ]
        ),
        "title_block": {"fields": names},
    }
