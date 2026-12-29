"""Datum planes, and the features that follow their face after a change (F38, D-091)."""

import math

from .common import _Failure
from .edges import _DRESSED, _choose_edges_again, _edge_names, _select_edges
from .placement import (
    _axis_vector,
    _face_name,
    _one_face,
    _plane_of_face,
    _rule_of,
    _solid_before,
    _store_rule,
)
from .shelled import _choose_openings_again
from .sketch import (
    _PLANE_ROLES,
    _aim_at_face,
    _body_solid,
    _get_body,
    _reach,
    _resolve_plane,
)
from .validation import _check, _report


def _op_create_datum_plane(App, doc, params, ctx):
    V = App.Vector
    fid = params["feature_id"]
    if doc.getObject(fid) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % fid)
    body = _get_body(doc)
    rule, tilt, tol = params.get("on"), params.get("tilt"), ctx["linear_tol"]
    if rule is None:
        name, offset = params["plane"], params["offset"]
    else:
        _, at = _one_face(App, _body_solid(body), rule, tol, fid)
        name, offset = _plane_of_face(rule, at, params["offset"])
    support = _resolve_plane(doc, body, name)
    base = support.Placement
    plane = body.newObject("PartDesign::Plane", fid)
    plane.Label = fid
    plane.AttachmentSupport = [(support, "")]
    plane.MapMode = "FlatFace"
    turn, normal = App.Rotation(), V(0, 0, 1)
    if tilt is not None:
        a = math.radians(tilt["angle"])
        turn = App.Rotation(V(1, 0, 0) if tilt["axis"] == "x" else V(0, 1, 0), tilt["angle"])  # fmt: skip
        normal = V(0, -math.sin(a), math.cos(a)) if tilt["axis"] == "x" else V(math.sin(a), 0, math.cos(a))  # fmt: skip
    plane.AttachmentOffset = App.Placement(V(0, 0, offset), turn)
    if rule is not None:
        _store_rule(plane, {"on": rule, "offset": params["offset"]})
    doc.recompute()

    ok_state = "Invalid" not in plane.State
    want = base.multVec(V(0, 0, offset))
    want_normal = base.Rotation.multVec(normal)
    aside = (plane.Placement.Base - want).Length
    got = plane.Placement.Rotation.multVec(V(0, 0, 1))
    angle = math.degrees(got.getAngle(want_normal))
    report = _report(
        [
            _check("recompute_ok", "state", True, ok_state, None, "", ok_state),
            _check("plane_position", "dimension", 0.0, aside, tol, "mm", aside <= tol),
            _check("plane_normal", "dimension", 0.0, angle, 0.01, "deg", angle <= 0.01),
        ]
    )
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    return {
        "feature_id": fid,
        "feature_type": "datum_plane",
        "plane": {
            "origin_mm": list(plane.Placement.Base),
            "normal": list(got),
            **_datum_summary(plane),
        },
        "validation": report,
    }


def _datum_summary(plane):
    """How a datum plane was made: base plane, offset (mm; out of the part for a face) and the turn."""
    support = plane.AttachmentSupport[0][0] if plane.AttachmentSupport else None
    name = None
    if support is not None:
        role = getattr(support, "Role", "")
        name = {v: k for k, v in _PLANE_ROLES.items()}.get(role, support.Name)
    rule = _rule_of(plane)
    out = {"plane": name, "offset_mm": plane.AttachmentOffset.Base.z}
    if rule is not None:
        out.update(on=rule["on"], offset_mm=rule["offset"])
    turn = plane.AttachmentOffset.Rotation
    if abs(turn.Angle) > 1e-9:
        out["tilt"] = {
            "axis": [round(c, 9) + 0.0 for c in turn.Axis],
            "angle_deg": math.degrees(turn.Angle),
        }
    return out


def _fixed_offset(obj):
    """True when a sketch stands at a fixed distance from an origin plane, by itself or through its datum planes."""
    while obj is not None and _rule_of(obj) is None:
        if abs(obj.AttachmentOffset.Base.z) > 1e-9:
            return True
        support = obj.AttachmentSupport[0][0] if obj.AttachmentSupport else None
        on_datum = support is not None and support.TypeId == "PartDesign::Plane"
        obj = support if on_datum else None
    return False


def _set_datum_offset(App, plane, value):
    """New offset of a datum plane. One on a face gets its place in ``_follow_rules``."""
    rule = _rule_of(plane)
    if rule is not None:
        _store_rule(plane, {"on": rule["on"], "offset": value})
        return
    at = plane.AttachmentOffset
    plane.AttachmentOffset = App.Placement(
        App.Vector(at.Base.x, at.Base.y, value), at.Rotation
    )


def _wanted_place(App, body, obj, rule, tol):
    """``(face, coordinate of the face, coordinate obj should have or reach)`` from the solid before ``obj``."""
    before = _solid_before(body, obj)
    shape = before.Shape if before is not None else None
    chosen = rule.get("on") or rule["up_to"]
    face, at = _one_face(App, shape, chosen, tol, obj.Name)
    sign = 1.0 if chosen["normal"][0] == "+" else -1.0
    return (before, face), at, at + sign * rule.get("offset", 0.0)


def _follow_rules(App, doc, body, ctx):
    """Apply every stored face or edge rule again, in the order of the body, after something changed (D-090 point 1).

    A rule that now matches no face or more than one raises ``_Failure``: nothing is picked and nothing is saved.
    Returns ``[{feature_id, normal, from_mm, to_mm}]`` of the planes that moved.
    """
    tol, moved = ctx["linear_tol"], []
    for obj in list(body.Group):
        rule = _rule_of(obj)
        dressed = obj.TypeId in _DRESSED
        shell = obj.TypeId == "PartDesign::Thickness"
        if rule is None and not dressed and not shell:
            continue
        before = _solid_before(body, obj)
        if before is not None and "Invalid" in before.State:
            break  # the feature before it failed: the state check reports that one
        if dressed:
            _choose_edges_again(doc, before, obj, rule, tol)
            continue
        if shell:
            _choose_openings_again(App, doc, before, obj, rule, tol)
            continue
        (base, face), at, want = _wanted_place(App, body, obj, rule, tol)
        if "up_to" in rule:
            distance, _ = _aim_at_face(
                App, obj.Profile[0], at, rule["up_to"], obj.Name, tol
            )
            if (distance > 0) != (rule["side"] > 0):
                raise _Failure(
                    "INVALID_OPERATION",
                    "The face that %r should reach is now on the other side of its sketch."
                    % obj.Name,
                    {"reason": "face_behind_sketch", "feature_id": obj.Name},
                )
            obj.UpToFace = (base, [_face_name(base.Shape, face)])
            doc.recompute()
            continue
        axis = _axis_vector(App, rule["on"]["normal"][1])
        was = obj.Placement.Base.dot(axis)
        if abs(was - want) <= 1e-9:
            continue
        _, offset = _plane_of_face(rule["on"], at, rule.get("offset", 0.0))
        obj.AttachmentOffset = App.Placement(
            App.Vector(0, 0, offset), obj.AttachmentOffset.Rotation
        )
        doc.recompute()
        moved.append(
            {
                "feature_id": obj.Name,
                "normal": rule["on"]["normal"],
                "from_mm": was,
                "to_mm": want,
            }
        )
    return moved


def _rule_checks(App, body, ctx):
    """One check for each feature with a stored rule: it is, or ends, where the rule says, or has its edges."""
    tol, checks = ctx["linear_tol"], []
    for obj in body.Group:
        rule = _rule_of(obj)
        if rule is None:
            continue
        before = _solid_before(body, obj)
        if any("Invalid" in o.State for o in (before, obj) if o is not None):
            continue
        if "open" in rule:
            continue  # ``shelled`` measures the shells itself
        if "edges" in rule:
            found = _edge_names(
                _select_edges(before.Shape, rule["edges"], tol, obj.Name)
            )
            right = len(set(found) & set(obj.Base[1]))
            ok = right == rule["count"] == len(obj.Base[1])
            checks.append(_check("edges_by_rule_" + obj.Name, "count", rule["count"], right, 0, "", ok))  # fmt: skip
            continue
        _, _, want = _wanted_place(App, body, obj, rule, tol)
        if "up_to" in rule:
            name, got = "end_on_face_", _reach(App, obj, rule)
        else:
            axis = _axis_vector(App, rule["on"]["normal"][1])
            name, got = "follows_face_", obj.Placement.Base.dot(axis)
        checks.append(
            _check(
                name + obj.Name,
                "dimension",
                want,
                got,
                tol,
                "mm",
                abs(got - want) <= tol,
            )  # fmt: skip
        )
    return checks
