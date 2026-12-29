"""Revolve and groove: a profile turned about an axis in its sketch plane (F38, D-091)."""

import math

from .common import _Failure
from .sketch import (
    _body_solid,
    _exact_change,
    _get_body,
    _profile_of,
    _require_solved_sketch,
)
from .validation import _check, _exact_box, _report


_TURN_AXES = {"sketch_x": "H_Axis", "sketch_y": "V_Axis", "construction_line": "Axis0"}


def _turn_axis(App, sk, axis, owner):
    """``(point, unit direction)`` of the axis in the coordinates of the part."""
    V, place = App.Vector, sk.Placement
    if axis == "sketch_x":
        return place.Base, place.Rotation.multVec(V(1, 0, 0))
    if axis == "sketch_y":
        return place.Base, place.Rotation.multVec(V(0, 1, 0))
    lines = [
        g
        for i, g in enumerate(sk.Geometry)
        if sk.getConstruction(i) and type(g).__name__ == "LineSegment"
    ]
    if len(lines) != 1:
        raise _Failure(
            "INVALID_OPERATION",
            "The sketch of %r has %d construction lines; the axis needs exactly one."
            % (owner, len(lines)),
            {"reason": "axis_not_unique", "feature_id": owner, "matched": len(lines)},
        )
    start = place.multVec(lines[0].StartPoint)
    direction = place.multVec(lines[0].EndPoint) - start
    return start, direction * (1.0 / direction.Length)


def _distances_from_axis(App, sk, face, point, direction):
    """Lowest and highest distance of the profile from the axis, and that of its centroid (mm, signed)."""
    normal = sk.Placement.Rotation.multVec(App.Vector(0, 0, 1))
    aside = normal.cross(direction)
    frame = App.Placement(point, App.Rotation(direction, aside, normal, "XYZ"))
    copy = face.copy()
    copy.Placement = frame.inverse().multiply(copy.Placement)
    box = copy.optimalBoundingBox(False)
    return box.YMin, box.YMax, (face.CenterOfMass - point).dot(aside)


def _turn(App, doc, params, ctx, kind):
    body = _get_body(doc)
    fid, tol = params["feature_id"], ctx["linear_tol"]
    if doc.getObject(fid) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % fid)
    sk = _require_solved_sketch(doc, body, params["sketch_id"])
    face = _profile_of(sk)
    before = _body_solid(body)
    if kind == "groove" and before is None:
        raise _Failure(
            "INVALID_OPERATION", "A groove needs an existing solid; add one first."
        )
    point, direction = _turn_axis(App, sk, params["axis"], fid)
    low, high, middle = _distances_from_axis(App, sk, face, point, direction)
    if low < -tol and high > tol:
        raise _Failure(
            "INVALID_OPERATION",
            "The profile of %r crosses the axis it should turn about." % fid,
            {"reason": "profile_crosses_axis", "feature_id": fid},
        )
    before_volume = before.Volume if before is not None else 0.0
    reverse = bool(params.get("reversed"))
    tool = face.revolve(point, direction * (-1.0 if reverse else 1.0), params["angle"])
    # Pappus: area x the way of the centroid
    whole = face.Area * abs(middle) * math.radians(params["angle"])
    exact = _exact_change(before, tool, kind == "revolve")

    feature = body.newObject(
        "PartDesign::Revolution" if kind == "revolve" else "PartDesign::Groove", fid
    )
    feature.Label = fid
    feature.Profile = sk
    feature.ReferenceAxis = (sk, [_TURN_AXES[params["axis"]]])
    feature.Angle = params["angle"]
    feature.Reversed = reverse
    doc.recompute()

    ok_state = "Invalid" not in feature.State
    after = _body_solid(body) if ok_state else None
    checks = [
        _check("recompute_ok", "state", True, ok_state, None, "", ok_state,
               "" if ok_state else "object state: %s" % ",".join(feature.State)),
        _check("shape_present", "state", True, after is not None, None, "", after is not None),
    ]  # fmt: skip
    if after is not None:
        valid, solids = bool(after.isValid()), len(after.Solids)
        vol_tol = max(whole, 1.0) * ctx["volume_rel"]
        turned = feature.AddSubShape.Volume
        delta = (after.Volume - before_volume) * (1.0 if kind == "revolve" else -1.0)
        passed = delta > vol_tol and abs(delta - exact) <= vol_tol
        name = "volume_added" if kind == "revolve" else "volume_removed"
        checks += [
            _check("shape_valid", "state", True, valid, None, "", valid),
            _check("solid_count", "count", 1, solids, 0, "", solids == 1),
            _check("turned_volume", "volume", whole, turned, vol_tol, "mm^3",
                   abs(turned - whole) <= vol_tol),
            _check(name, "volume", exact, delta, vol_tol, "mm^3", passed),
        ]  # fmt: skip
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    box = _exact_box(after)
    return {
        "feature_id": fid,
        "feature_type": kind,
        "profile_area_mm2": face.Area,
        "geometry": {
            "valid": True,
            "solid_count": len(after.Solids),
            "volume_mm3": after.Volume,
            "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
        },
        "validation": report,
    }


def _op_add_revolve(App, doc, params, ctx):
    return _turn(App, doc, params, ctx, "revolve")


def _op_add_groove(App, doc, params, ctx):
    return _turn(App, doc, params, ctx, "groove")


def _turn_summary(obj):
    """C15 parameters of a revolve or groove."""
    sub = obj.ReferenceAxis[1][0] if obj.ReferenceAxis and obj.ReferenceAxis[1] else ""
    return {
        "axis": {v: k for k, v in _TURN_AXES.items()}.get(sub, "other"),
        "angle_deg": float(getattr(obj.Angle, "Value", obj.Angle)),
        "reversed": bool(obj.Reversed),
    }
