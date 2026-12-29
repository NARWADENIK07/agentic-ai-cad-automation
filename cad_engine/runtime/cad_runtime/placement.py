"""Faces chosen by a rule (F38, D-090, D-091): find the one face, and keep the rule with the feature it placed."""

import json

from .common import _Failure


_RULE_PROPERTY = "CADStudioRule"

# The origin plane square to each axis, and the direction of its normal along that axis.
_FRAMES = {"X": ("YZ", 1.0), "Y": ("XZ", -1.0), "Z": ("XY", 1.0)}


def _planar_faces(shape, direction):
    """``(position along direction, face)`` of the planar faces with outward normal ``direction``."""
    found = []
    for face in shape.Faces:
        if type(face.Surface).__name__ != "Plane":
            continue
        u0, u1, v0, v1 = face.ParameterRange
        normal = face.normalAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
        if normal.dot(direction) > 1.0 - 1e-6:
            found.append((face.CenterOfMass.dot(direction), face))
    return found


def _planar_face_extreme(shape, direction, tol):
    """Planar faces with outward normal ``direction`` at the extreme along it."""
    candidates = _planar_faces(shape, direction)
    if not candidates:
        return []
    best = max(c[0] for c in candidates)
    return [f for pos, f in candidates if best - pos <= tol]


def _axis_vector(App, name):
    return App.Vector(*[1.0 if name == n else 0.0 for n in "XYZ"])


def _rule_text(rule):
    at = rule["at"]
    return "%s, %s" % (
        rule["normal"],
        at if isinstance(at, str) else "%g mm" % at["offset"],
    )


def _one_face(App, shape, rule, tol, owner):
    """``(face, coordinate on the axis of its normal)`` of the only face ``rule`` matches.

    No face or more than one is refused: nothing is picked for the user (D-090).
    """
    sign = 1.0 if rule["normal"][0] == "+" else -1.0
    direction = _axis_vector(App, rule["normal"][1]) * sign
    found = _planar_faces(shape, direction) if shape is not None else []
    faces, want = [], None
    if found:
        positions = [p for p, _ in found]
        if rule["at"] == "max":
            want = max(positions)
        elif rule["at"] == "min":
            want = min(positions)
        else:
            want = sign * rule["at"]["offset"]
        faces = [f for p, f in found if abs(p - want) <= tol]
    if len(faces) == 1:
        return faces[0], sign * faces[0].CenterOfMass.dot(direction)
    if not faces:
        reason, text = "face_not_found", "matches no face of the part"
    else:
        reason, text = (
            "face_not_unique",
            ("matches %d faces of the part, so none is picked" % len(faces)),
        )
    raise _Failure(
        "INVALID_OPERATION",
        "The face rule of %r (%s) %s." % (owner, _rule_text(rule), text),
        {"reason": reason, "feature_id": owner, "matched": len(faces)},
    )


def _face_name(shape, face):
    """FreeCAD's name of ``face``; it is used at once and never stored as the rule."""
    for i, other in enumerate(shape.Faces):
        if other.isSame(face):
            return "Face%d" % (i + 1)
    raise _Failure("EXECUTION_FAILED", "The chosen face is not in the part.")


def _plane_of_face(rule, coordinate, outward=0.0):
    """``(origin plane, offset along its normal)`` for a plane ``outward`` mm in front of the face."""
    name, plane_sign = _FRAMES[rule["normal"][1]]
    face_sign = 1.0 if rule["normal"][0] == "+" else -1.0
    return name, plane_sign * (coordinate + face_sign * outward)


def _store_rule(obj, rule):
    if _RULE_PROPERTY not in obj.PropertiesList:
        obj.addProperty(
            "App::PropertyString",
            _RULE_PROPERTY,
            "CADStudio",
            "How the studio placed this feature",
        )
    setattr(obj, _RULE_PROPERTY, json.dumps(rule, sort_keys=True))


def _is_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and abs(value) <= 1e6
    )


def _face_rule_ok(rule):
    if not isinstance(rule, dict) or set(rule) != {"normal", "at"}:
        return False
    at = rule["at"]
    if isinstance(at, dict):
        place = set(at) == {"offset"} and _is_number(at["offset"])
    else:
        place = at in ("max", "min")
    return place and rule["normal"] in ("+X", "-X", "+Y", "-Y", "+Z", "-Z")


def _edge_rule_ok(rule):
    if not isinstance(rule, dict):
        return False
    kind = rule.get("kind")
    if kind == "face":
        return set(rule) == {"kind", "on"} and _face_rule_ok(rule["on"])
    if kind == "loop":
        if rule.get("loop") == "outer":
            keys = {"kind", "on", "loop"}
        else:
            keys = {"kind", "on", "loop", "diameter"}
            size = rule.get("diameter")
            if rule.get("loop") != "inner" or not _is_number(size) or size <= 0:
                return False
        return set(rule) == keys and _face_rule_ok(rule["on"])
    if not all(isinstance(v, str) for v in rule.values()):
        return False
    if kind == "parallel_to_axis":
        return set(rule) == {"kind", "axis"} and rule["axis"] in ("X", "Y", "Z")
    if kind == "face_normal":
        names = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")
        return set(rule) == {"kind", "normal"} and rule["normal"] in names
    if kind == "bbox_corner":
        ends = [rule.get(k) in ("min", "max") for k in "xyz"]
        return set(rule) == {"kind", "x", "y", "z"} and all(ends)
    return False


def _shell_rule_ok(rule):
    """Openings, and the thickness (mm) and direction that the studio gave the shell last."""
    if not isinstance(rule, dict) or set(rule) != {"open", "thickness", "direction"}:
        return False
    faces, thickness = rule["open"], rule["thickness"]
    return (
        isinstance(faces, list)
        and 1 <= len(faces) <= 6
        and all(map(_face_rule_ok, faces))
        and _is_number(thickness)
        and thickness > 0
        and rule["direction"] in ("inward", "outward")
    )


def _rule_of(obj):
    """The stored rule of ``obj`` or None. A document may come from anywhere, so its content is checked."""
    text = getattr(obj, _RULE_PROPERTY, "")
    if not text:
        return None
    try:
        rule = json.loads(text) if isinstance(text, str) and len(text) < 500 else None
    except ValueError:
        rule = None
    dressed = getattr(obj, "TypeId", "") in ("PartDesign::Fillet", "PartDesign::Chamfer")  # fmt: skip
    if getattr(obj, "TypeId", "") == "PartDesign::Thickness":
        if _shell_rule_ok(rule):
            return rule
    elif isinstance(rule, dict) and dressed:
        if set(rule) == {"edges", "count"} and _edge_rule_ok(rule["edges"]):
            if type(rule["count"]) is int and 1 <= rule["count"] <= 1_000_000:
                return rule
    elif isinstance(rule, dict):
        if set(rule) == {"on"} and _face_rule_ok(rule["on"]):
            return rule
        if set(rule) == {"on", "offset"}:
            if _face_rule_ok(rule["on"]) and _is_number(rule["offset"]):
                return rule
        if set(rule) == {"up_to", "side"}:
            if _face_rule_ok(rule["up_to"]) and rule["side"] in (1, -1):
                return rule
    raise _Failure(
        "INVALID_OPERATION",
        "The stored rule of %r cannot be read." % obj.Name,
        {"reason": "rule_unreadable", "feature_id": obj.Name},
    )


def _solid_before(body, obj):
    """The solid feature that ``obj`` was made on: the one a user of ``obj`` builds on, else the last one before it."""
    solids = [o for o in body.Group if o.isDerivedFrom("PartDesign::Feature")]
    if obj in solids:
        return obj.BaseFeature
    users = {o.Name for o in obj.InListRecursive}
    base = None
    for feature in solids:
        if feature.Name in users:
            break
        base = feature
    return base
