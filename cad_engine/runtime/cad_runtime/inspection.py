"""Read-only: what a document or a shape contains."""

from .common import BODY_NAME, _Failure
from .drilled import _HOLE, _hole_summary, _is_boss
from .holes import _holes_info, _holes_with_sides
from .patterns import _PATTERN_TYPES, _pattern_summary
from .placement import _rule_of
from .planes import _datum_summary
from .recognition import _recognize_features
from .shelled import _SHELL, _shell_summary
from .sketch import (
    _PLANE_ROLES,
    _body_solid,
    _get_body,
    _sketch_summary,
    _solver_status,
)
from .turned import _turn_summary
from .validation import _check, _exact_box, _report


_TYPE_NAMES = {
    "Sketcher::SketchObject": "sketch",
    "PartDesign::Pad": "pad",
    "PartDesign::Pocket": "pocket",
    "PartDesign::Plane": "datum_plane",
    "PartDesign::Revolution": "revolve",
    "PartDesign::Groove": "groove",
    **_PATTERN_TYPES,
    _HOLE: "hole",
    _SHELL: "shell",
    "PartDesign::Fillet": "fillet",
    "PartDesign::Chamfer": "chamfer",
}


def _inspect_feature(obj):
    kind = _TYPE_NAMES.get(obj.TypeId, obj.TypeId.lower().replace("::", "_"))
    state = list(obj.State)
    message = "object state: %s" % ",".join(state) if "Invalid" in state else ""
    upstream = []
    parameters = {}
    if obj.TypeId == "Sketcher::SketchObject":
        solver = _solver_status(obj, [{} for _ in range(obj.ConstraintCount)])
        parameters = _sketch_summary(obj, solver)
        if not solver["solved"]:
            message = (
                message or "sketch does not solve (code %d)" % solver["solve_code"]
            )
        support = obj.AttachmentSupport[0][0] if obj.AttachmentSupport else None
        if support is not None and support.TypeId == "PartDesign::Plane":
            upstream.append(support.Name)
    elif obj.TypeId in ("PartDesign::Pad", "PartDesign::Pocket"):
        parameters = {
            "type": obj.Type,
            "length_mm": obj.Length.Value
            if hasattr(obj.Length, "Value")
            else float(obj.Length),
            "reversed": bool(obj.Reversed),
            "midplane": bool(obj.Midplane),
        }
        rule = _rule_of(obj)
        if (
            rule is not None
        ):  # the length is what the face gives, not a number of the feature
            del parameters["length_mm"]
            parameters["up_to"] = rule["up_to"]
        if _is_boss(obj):
            kind = "boss"
            parameters["height_mm"] = parameters.pop("length_mm")
        if obj.Profile and obj.Profile[0] is not None:
            upstream.append(obj.Profile[0].Name)
        if obj.BaseFeature is not None:
            upstream.append(obj.BaseFeature.Name)
    elif obj.TypeId == _HOLE:
        parameters = _hole_summary(obj)
        if obj.Profile and obj.Profile[0] is not None:
            upstream.append(obj.Profile[0].Name)
        if obj.BaseFeature is not None:
            upstream.append(obj.BaseFeature.Name)
    elif obj.TypeId in _PATTERN_TYPES:
        body = obj.getParentGeoFeatureGroup()
        summary = _pattern_summary(body, obj)
        parameters = summary or {"form": "other"}
        upstream += [o.Name for o in obj.Originals]
        for name in ((summary or {}).get("axis_of"), (summary or {}).get("plane")):
            if name and name not in _PLANE_ROLES and name not in upstream:
                upstream.append(name)
        if obj.BaseFeature is not None and obj.BaseFeature.Name not in upstream:
            upstream.append(obj.BaseFeature.Name)
    elif obj.TypeId in ("PartDesign::Revolution", "PartDesign::Groove"):
        parameters = _turn_summary(obj)
        if obj.Profile and obj.Profile[0] is not None:
            upstream.append(obj.Profile[0].Name)
        if obj.BaseFeature is not None:
            upstream.append(obj.BaseFeature.Name)
    elif obj.TypeId == "PartDesign::Plane":
        parameters = _datum_summary(obj)
        support = obj.AttachmentSupport[0][0] if obj.AttachmentSupport else None
        if support is not None and support.TypeId == "PartDesign::Plane":
            upstream.append(support.Name)
    elif obj.TypeId == _SHELL:
        parameters = _shell_summary(obj)
        if obj.BaseFeature is not None:
            upstream.append(obj.BaseFeature.Name)
    elif obj.TypeId in ("PartDesign::Fillet", "PartDesign::Chamfer"):
        key, prop = (
            ("radius_mm", "Radius")
            if obj.TypeId.endswith("Fillet")
            else ("size_mm", "Size")
        )
        value = getattr(obj, prop)
        parameters = {key: value.Value if hasattr(value, "Value") else float(value)}
        if obj.BaseFeature is not None:
            upstream.append(obj.BaseFeature.Name)
    return {
        "id": obj.Name,
        "name": obj.Label,
        "type": kind,
        "parameters": parameters,
        "upstream": upstream,
        "state": "error" if message else "valid",
        "message": message,
    }


IMPORTED_NAME = "ImportedShape"


def _imported_provenance(doc):
    """Provenance of a history-free document (F22), or ``None`` for a native one."""
    meta = dict(getattr(doc, "Meta", {}) or {})
    if meta.get("cadstudio_feature_history") != "none":
        return None
    return {
        "feature_history": "none",
        "imported": True,
        "source_format": meta.get("cadstudio_source_format", "unknown"),
        "source_sha256": meta.get("cadstudio_source_sha256", ""),
    }


def _inspect_imported(doc, provenance):
    """C15 for a document with no feature history: the solid, its facts, and recognized guesses."""
    obj = doc.getObject(IMPORTED_NAME)
    shape = obj.Shape if obj is not None else None
    if shape is None or shape.isNull() or not shape.Solids:
        raise _Failure("NOT_FOUND", "The imported document holds no solid.")
    facts = _shape_facts(shape, _exact_box(shape))
    checks = [
        _check(
            "solid_count",
            "count",
            ">=1",
            facts["solid_count"],
            0,
            "",
            facts["solid_count"] >= 1,
        ),
        _check(
            "shape_valid",
            "state",
            True,
            bool(shape.isValid()),
            None,
            "",
            bool(shape.isValid()),
        ),
    ]
    return {
        "body": {
            "id": IMPORTED_NAME,
            "tip": None,
            "solid_count": facts["solid_count"],
            "volume_mm3": facts["volume_mm3"],
            "bounding_box_mm": facts["bbox_mm"],
            "holes": _holes_with_sides(shape),
        },
        "features": [],
        "validation": _report(checks),
        "provenance": provenance,
        "recognized": _recognize_features(shape),
    }


def _op_inspect_document(App, doc, params, ctx):
    provenance = _imported_provenance(doc)
    if provenance is not None and doc.getObject(BODY_NAME) is None:
        return _inspect_imported(doc, provenance)
    body = _get_body(doc)
    features = [_inspect_feature(o) for o in body.Group]
    shape = _body_solid(body)
    checks = [
        _check(
            "feature_state_" + f["id"],
            "state",
            "valid",
            f["state"],
            None,
            "",
            f["state"] == "valid",
            f["message"],
        )
        for f in features
    ]
    body_info = {
        "id": body.Name,
        "tip": body.Tip.Name if body.Tip is not None else None,
        "solid_count": 0,
        "volume_mm3": 0.0,
        "bounding_box_mm": None,
        "holes": [],
    }
    if shape is not None:
        box = _exact_box(shape)
        body_info.update(
            solid_count=len(shape.Solids),
            volume_mm3=shape.Volume,
            bounding_box_mm={
                "min": [box.XMin, box.YMin, box.ZMin],
                "max": [box.XMax, box.YMax, box.ZMax],
                "size": [box.XLength, box.YLength, box.ZLength],
            },
            **_holes_info(shape),
        )
        checks.append(
            _check(
                "solid_count",
                "count",
                1,
                len(shape.Solids),
                0,
                "",
                len(shape.Solids) == 1,
            )
        )
        checks.append(
            _check(
                "shape_valid",
                "state",
                True,
                bool(shape.isValid()),
                None,
                "",
                bool(shape.isValid()),
            )
        )
    return {
        "body": body_info,
        "features": features,
        "validation": _report(checks),
        "provenance": {"feature_history": "full", "imported": False},
    }


def _component_root(doc):
    body = doc.getObject(BODY_NAME)
    if body is not None:
        return body
    found = [
        o
        for o in doc.Objects
        if o.TypeId.startswith("Part::")
        and hasattr(o, "Shape")
        and not o.Shape.isNull()
        and o.Shape.Solids
        and not o.InList
    ]
    if len(found) != 1:
        raise _Failure(
            "INVALID_OPERATION",
            "A component document must hold exactly one solid.",
            {"reason": "no_single_solid", "solids_found": len(found)},
        )
    return found[0]


def _op_inspect_shape(App, doc, params, ctx):
    """Read-only measurements (mm, mm3) of a document that holds one solid, with or without a Body (D-048).

    Holes come from ``_measure_holes``, the same function ``inspect_document`` uses: one hole rule.
    """
    body = doc.getObject(BODY_NAME)
    if body is not None:
        roots = [body]
    else:
        roots = [
            o
            for o in doc.Objects
            if o.TypeId.startswith("Part::") and hasattr(o, "Shape") and not o.InList
        ]
    roots = [o for o in roots if not o.Shape.isNull() and o.Shape.Solids]
    count = sum(len(o.Shape.Solids) for o in roots)
    if count == 0:
        raise _Failure(
            "INVALID_OPERATION",
            "The document holds no solid.",
            {"reason": "no_solid"},
        )
    if count > 1:
        raise _Failure(
            "INVALID_PARAMETERS",
            "The document holds more than one solid; they are not merged.",
            {"reason": "multi_solid", "solids_found": count},
        )
    shape = roots[0].Shape
    box = _exact_box(shape)
    valid = bool(shape.isValid())
    return {
        "body": {
            "id": roots[0].Name,
            "solid_count": count,
            "volume_mm3": shape.Volume,
            "bounding_box_mm": {
                "min": [box.XMin, box.YMin, box.ZMin],
                "max": [box.XMax, box.YMax, box.ZMax],
                "size": [box.XLength, box.YLength, box.ZLength],
            },
            **_holes_info(shape),
        },
        "validation": _report(
            [
                _check("solid_count", "count", 1, count, 0, "", True),
                _check("shape_valid", "state", True, valid, None, "", valid),
            ]
        ),
    }


def _shape_facts(shape, box=None):
    """Size, volume and solids of ``shape``; without ``box``, file conversion still reads the plain one (D-096)."""
    box = box or shape.BoundBox
    return {
        "bbox_mm": {
            "min": [box.XMin, box.YMin, box.ZMin],
            "max": [box.XMax, box.YMax, box.ZMax],
            "size": [box.XLength, box.YLength, box.ZLength],
        },
        "volume_mm3": abs(shape.Volume),
        "solid_count": len(shape.Solids),
    }
