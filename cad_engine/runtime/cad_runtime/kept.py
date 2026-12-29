"""One change of a size changes only that size (F38, D-092 point 13).

FreeCAD can alter other sizes by itself, for example through an expression that ties one size to another. So every
stored size, count and angle is read before and after a change and compared.
"""

import math

from .common import _Failure
from .drilled import _HOLE, _hole_summary, _is_boss
from .patterns import _PATTERN_TYPES, _TURNED_TYPES, _pattern_summary
from .planes import _datum_summary
from .shelled import _SHELL, _shell_summary
from .turned import _turn_summary
from .validation import _check, _report


_SIZE_CONSTRAINTS = ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter", "Angle")  # fmt: skip


def _sketch_values(sk):
    out = {}
    for i, c in enumerate(sk.Constraints):
        if c.Type in _SIZE_CONSTRAINTS and sk.getDriving(i):
            name = c.Name or "#%d %s" % (i, c.Type)
            out[name] = math.degrees(c.Value) if c.Type == "Angle" else c.Value
    return out


def _feature_values(body, obj):
    """The stored sizes of one feature, named as in ``modify_parameter`` where a parameter has that name."""
    if obj.TypeId == "Sketcher::SketchObject":
        return _sketch_values(obj)
    if obj.TypeId in ("PartDesign::Pad", "PartDesign::Pocket"):
        out = {"type": str(obj.Type), "midplane": bool(obj.Midplane)}
        if (
            obj.Type == "Length"
        ):  # up to a face or through all, FreeCAD may keep any number there
            out["height" if _is_boss(obj) else "length"] = obj.Length.Value
            out["reversed"] = bool(obj.Reversed)
        return out
    if obj.TypeId == _HOLE:
        out = _hole_summary(obj)
        out.pop("thread", None)  # compared as a pair, with its own reason
        return out
    if obj.TypeId in _PATTERN_TYPES:
        return _pattern_summary(body, obj) or {"form": "other"}
    if obj.TypeId == _SHELL:
        return _shell_summary(obj)
    if obj.TypeId in _TURNED_TYPES:
        return _turn_summary(obj)
    if obj.TypeId == "PartDesign::Plane":
        out = _datum_summary(obj)
        tilt = out.pop("tilt", None)
        if tilt is not None:
            out["tilt_deg"] = tilt["angle_deg"]
        return out
    for type_id, name, prop in (
        ("PartDesign::Fillet", "radius", "Radius"),
        ("PartDesign::Chamfer", "size", "Size"),
    ):
        if obj.TypeId == type_id:
            value = getattr(obj, prop)
            return {name: float(getattr(value, "Value", value))}
    return {}


def _stored_values(body):
    """``{(feature, parameter): value}`` of the whole body; lengths in mm, angles in degrees."""
    return {
        (obj.Name, name[:-3] if name.endswith("_mm") else name): value
        for obj in body.Group
        for name, value in _feature_values(body, obj).items()
    }


def _same_value(a, b):
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in (a, b)):
        return a == b
    return abs(a - b) <= 1e-6 * (1.0 + abs(a))


def _kept_checks(before, after, edited):
    """Raises when a stored value other than those in ``edited`` is not what it was before the change."""
    altered = [
        {"feature_id": key[0], "parameter": key[1], "from": before.get(key), "to": after.get(key)}
        for key in sorted(set(before) | set(after))
        if key not in edited and not _same_value(before.get(key), after.get(key))
    ]  # fmt: skip
    names = ["%s.%s" % (a["feature_id"], a["parameter"]) for a in altered]
    checks = [_check("other_values_kept", "state", [], names, None, "", not altered,
                     "stored sizes, counts and angles that the change altered besides the one asked for")]  # fmt: skip
    if altered:
        first = altered[0]
        shown = "%s of %r" % (first["parameter"], first["feature_id"])
        if all(isinstance(first[k], (int, float)) for k in ("from", "to")):
            shown += " from %g to %g" % (first["from"], first["to"])
        if len(altered) > 1:  # one is named, so that the message is not cut off
            shown += " and %d more" % (len(altered) - 1)
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "The change is refused: FreeCAD would also alter %s." % shown,
            {"validation": _report(checks), "reason": "stored_value_altered", "altered": altered[:20]},
        )  # fmt: skip
    return checks
