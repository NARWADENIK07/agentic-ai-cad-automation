"""FreeCAD runtime script (CONTRACTS C13, C14). Runs INSIDE FreeCAD's own Python.

Launched as ``freecadcmd freecad_runtime.py`` with the environment variable
``CADSTUDIO_REQUEST_FILE`` set to the request path. Reads the
request file, runs one registered handler, validates the resulting geometry
and writes ``response.json`` next to the request. It never imports anything
from this repository (FreeCAD's Python is a different interpreter) and it
only runs handlers listed in ``HANDLERS``; request text is never executed.

Units: millimetres, mm^2, mm^3.

How to add an operation handler
-------------------------------
1. Write ``def _handle_xxx(doc, params) -> tuple[obj, Expectation]`` below.
   It adds one object to ``doc`` and returns it with the expected bounding
   box (mm) and volume (mm^3).
2. Register it in ``HANDLERS``.
3. Add the matching app-side schema in ``cad_engine/executor/primitives.py``.
"""

import json
import math
import os
import sys
import traceback

PROTOCOL_VERSION = 1
DEFAULT_LINEAR_TOL_MM = 0.01
DEFAULT_VOLUME_REL_TOL = 1e-4


def _write_response(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    os.replace(tmp, path)


def _failure(code, message, details=None):
    return {
        "protocol_version": PROTOCOL_VERSION,
        "ok": False,
        "data": None,
        "error": {"code": code, "message": message, "details": details or {}},
        "warnings": [],
        "diagnostics": {},
    }


# ---------------------------------------------------------------- handlers
# Each handler returns (object, expectation). expectation is a dict:
# {"bbox": (x, y, z), "volume": v}, all in mm / mm^3.


def _positive(params, key, upper=100000.0):
    value = float(params[key])
    if not (math.isfinite(value) and 0 < value <= upper):
        raise ValueError("%s must be in (0, %g]." % (key, upper))
    return value


def _handle_box(doc, params):
    length, width, height = (
        _positive(params, "length"),
        _positive(params, "width"),
        _positive(params, "height"),
    )
    obj = doc.addObject("Part::Box", "Box")
    obj.Length, obj.Width, obj.Height = length, width, height
    return obj, {"bbox": (length, width, height), "volume": length * width * height}


def _handle_cylinder(doc, params):
    radius, height = _positive(params, "radius"), _positive(params, "height")
    obj = doc.addObject("Part::Cylinder", "Cylinder")
    obj.Radius, obj.Height = radius, height
    return obj, {
        "bbox": (2 * radius, 2 * radius, height),
        "volume": math.pi * radius**2 * height,
    }


def _handle_sphere(doc, params):
    radius = _positive(params, "radius")
    obj = doc.addObject("Part::Sphere", "Sphere")
    obj.Radius = radius
    return obj, {
        "bbox": (2 * radius, 2 * radius, 2 * radius),
        "volume": 4.0 / 3.0 * math.pi * radius**3,
    }


def _handle_cone(doc, params):
    radius, height = _positive(params, "base_radius"), _positive(params, "height")
    obj = doc.addObject("Part::Cone", "Cone")
    obj.Radius1, obj.Radius2, obj.Height = radius, 0.0, height
    return obj, {
        "bbox": (2 * radius, 2 * radius, height),
        "volume": math.pi * radius**2 * height / 3.0,
    }


HANDLERS = {
    "create_box": _handle_box,
    "create_cylinder": _handle_cylinder,
    "create_sphere": _handle_sphere,
    "create_cone": _handle_cone,
}


# --------------------------------------------------------------- validator


def _check(check_id, kind, expected, measured, tolerance, unit, passed, message=""):
    return {
        "id": check_id,
        "type": kind,
        "expected": expected,
        "measured": measured,
        "tolerance": tolerance,
        "unit": unit,
        "status": "pass" if passed else "fail",
        "message": message,
    }


def validate_object(doc, obj, expectation, linear_tol, volume_rel):
    """Return a C14 report for one created object. Geometric checks only."""
    checks = []
    exists = doc.getObject(obj.Name) is not None
    checks.append(_check("object_exists", "state", True, exists, None, "", exists))

    state = list(obj.State)
    recompute_ok = "Invalid" not in state
    checks.append(
        _check(
            "recompute_ok", "state", True, recompute_ok, None, "", recompute_ok,
            "" if recompute_ok else "object state: %s" % ",".join(state),
        )
    )

    shape = obj.Shape
    has_shape = not shape.isNull()
    checks.append(_check("shape_present", "state", True, has_shape, None, "", has_shape))
    if has_shape:
        valid = bool(shape.isValid())
        checks.append(_check("shape_valid", "state", True, valid, None, "", valid))
        solids = len(shape.Solids)
        checks.append(
            _check("solid_count", "count", 1, solids, 0, "", solids == 1)
        )
        box = shape.BoundBox
        for axis, measured, want in zip(
            ("x", "y", "z"),
            (box.XLength, box.YLength, box.ZLength),
            expectation["bbox"],
        ):
            checks.append(
                _check(
                    "bbox_" + axis, "dimension", want, measured, linear_tol, "mm",
                    abs(measured - want) <= linear_tol,
                )
            )
        want_v = expectation["volume"]
        vol_tol = abs(want_v) * volume_rel
        checks.append(
            _check(
                "volume", "volume", want_v, shape.Volume, vol_tol, "mm^3",
                abs(shape.Volume - want_v) <= vol_tol,
            )
        )
    status = "pass" if all(c["status"] == "pass" for c in checks) else "fail"
    return {"status": status, "checks": checks}


# ---------------------------------------------------- modeling (F03)
# Sketch, Pad, Pocket and inspection inside one PartDesign Body named "Body".
# A modeling run loads ``source_document_path`` (never modified), applies one
# operation and saves a NEW document at ``document_path``. Request parameters
# arrive already validated and converted to mm / degrees by the app.

MODEL_OPERATIONS = ("create_sketch", "add_pad", "add_pocket", "inspect_document")
BODY_NAME = "Body"
_PLANE_ROLES = {"XY": "XY_Plane", "XZ": "XZ_Plane", "YZ": "YZ_Plane"}
_TYPE_NAMES = {
    "Sketcher::SketchObject": "sketch",
    "PartDesign::Pad": "pad",
    "PartDesign::Pocket": "pocket",
    "PartDesign::Plane": "datum_plane",
}


class _Failure(Exception):
    """A reportable failure with a CONTRACTS C2 code."""

    def __init__(self, code, message, details=None):
        Exception.__init__(self, message)
        self.code = code
        self.message = message
        self.details = details or {}


def _get_body(doc, create=False):
    body = doc.getObject(BODY_NAME)
    if body is None:
        if not create:
            raise _Failure("NOT_FOUND", "The document has no PartDesign Body.")
        body = doc.addObject("PartDesign::Body", BODY_NAME)
    return body


def _resolve_plane(doc, body, plane):
    role = _PLANE_ROLES.get(plane)
    if role is not None:
        for feature in body.Origin.OriginFeatures:
            if feature.Role == role:
                return feature
    else:
        obj = doc.getObject(plane)
        if obj is not None and obj.TypeId == "PartDesign::Plane":
            return obj
    raise _Failure("NOT_FOUND", "Sketch plane %r does not exist." % plane)


def _body_solid(body):
    """Return the body's current shape, or None when it holds no solid yet."""
    shape = body.Shape
    if shape.isNull() or not shape.Solids:
        return None
    return shape


def _volume(body):
    shape = _body_solid(body)
    return shape.Volume if shape is not None else 0.0


def _add_geometry(sk, items):
    """Add geometry; return one entry {"kind", "base"} per request item."""
    import Part
    import Sketcher
    import FreeCAD as App

    V = App.Vector
    mapping = []
    for item in items:
        kind = item["type"]
        base = sk.GeometryCount
        if kind == "line":
            s, e = item["start"], item["end"]
            sk.addGeometry(Part.LineSegment(V(s["x"], s["y"], 0), V(e["x"], e["y"], 0)), False)
        elif kind == "circle":
            c = item["center"]
            sk.addGeometry(Part.Circle(V(c["x"], c["y"], 0), V(0, 0, 1), item["radius"]), False)
        elif kind == "arc":
            c = item["center"]
            circle = Part.Circle(V(c["x"], c["y"], 0), V(0, 0, 1), item["radius"])
            sk.addGeometry(
                Part.ArcOfCircle(circle, math.radians(item["start_angle"]), math.radians(item["end_angle"])),
                False,
            )
        elif kind == "rectangle":
            o, w, h = item["origin"], item["width"], item["height"]
            p = [(o["x"], o["y"]), (o["x"] + w, o["y"]), (o["x"] + w, o["y"] + h), (o["x"], o["y"] + h)]
            for i in range(4):
                a, b = p[i], p[(i + 1) % 4]
                sk.addGeometry(Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0)), False)
            for i in range(4):
                sk.addConstraint(Sketcher.Constraint("Coincident", base + i, 2, base + (i + 1) % 4, 1))
            sk.addConstraint(Sketcher.Constraint("Horizontal", base))
            sk.addConstraint(Sketcher.Constraint("Horizontal", base + 2))
            sk.addConstraint(Sketcher.Constraint("Vertical", base + 1))
            sk.addConstraint(Sketcher.Constraint("Vertical", base + 3))
        else:
            raise _Failure("INVALID_PARAMETERS", "Unsupported geometry type.")
        mapping.append({"kind": kind, "base": base})
    return mapping


_REF_TABLE = {
    "line": {"start": (0, 1), "end": (0, 2), "edge": (0, None)},
    "circle": {"center": (0, 3), "edge": (0, None)},
    "arc": {"start": (0, 1), "end": (0, 2), "center": (0, 3), "edge": (0, None)},
    "rectangle": {
        "bottom": (0, None), "right": (1, None), "top": (2, None), "left": (3, None),
        "sw": (0, 1), "se": (0, 2), "ne": (2, 1), "nw": (3, 1),
    },
}  # fmt: skip


def _ref(mapping, ref):
    """Translate a request reference into (FreeCAD geometry index, point or None)."""
    try:
        entry = mapping[ref["geometry"]]
        offset, point = _REF_TABLE[entry["kind"]][ref["part"]]
    except (KeyError, IndexError):
        raise _Failure("INVALID_PARAMETERS", "A constraint references a missing geometry part.")
    return entry["base"] + offset, point


def _add_constraints(sk, mapping, constraints):
    """Apply request constraints. Returns a description per FreeCAD constraint index."""
    import Sketcher

    described = [{"source": "geometry", "type": "rectangle_builtin"} for _ in range(sk.ConstraintCount)]

    def add(constraint, source, ctype, name=None):
        index = sk.addConstraint(constraint)
        if name:
            sk.renameConstraint(index, name)
        while len(described) <= index:
            described.append({})
        described[index] = {"source": source, "type": ctype, "name": name}

    for n, c in enumerate(constraints):
        source = "constraints[%d]" % n
        ctype = c["type"]
        C = Sketcher.Constraint
        if ctype == "coincident":
            (g1, p1), (g2, p2) = _ref(mapping, c["a"]), _ref(mapping, c["b"])
            add(C("Coincident", g1, p1, g2, p2), source, ctype)
        elif ctype in ("horizontal", "vertical"):
            word = ctype.capitalize()
            if c.get("b") is None:
                add(C(word, _ref(mapping, c["a"])[0]), source, ctype)
            else:
                (g1, p1), (g2, p2) = _ref(mapping, c["a"]), _ref(mapping, c["b"])
                add(C(word, g1, p1, g2, p2), source, ctype)
        elif ctype == "equal":
            add(C("Equal", _ref(mapping, c["a"])[0], _ref(mapping, c["b"])[0]), source, ctype)
        elif ctype == "distance":
            g1, p1 = _ref(mapping, c["a"])
            axis, b, value = c.get("axis"), c.get("b"), c["value"]
            if b is None and axis is None:
                made = C("Distance", g1, value)
            elif axis is None:
                g2, p2 = _ref(mapping, b)
                made = C("Distance", g1, p1, g2, p2, value)
            else:
                word = "DistanceX" if axis == "x" else "DistanceY"
                if b is None:
                    made = C(word, -1, 1, g1, p1, value)
                else:
                    g2, p2 = _ref(mapping, b)
                    made = C(word, g1, p1, g2, p2, value)
            add(made, source, ctype, c["name"])
        elif ctype in ("radius", "diameter"):
            add(C(ctype.capitalize(), _ref(mapping, c["a"])[0], c["value"]), source, ctype, c["name"])
        elif ctype == "symmetric":
            (g1, p1), (g2, p2) = _ref(mapping, c["a"]), _ref(mapping, c["b"])
            g3, p3 = _ref(mapping, c["about"])
            if p3 is None:
                add(C("Symmetric", g1, p1, g2, p2, g3), source, ctype)
            else:
                add(C("Symmetric", g1, p1, g2, p2, g3, p3), source, ctype)
        elif ctype == "fix":
            g, p = _ref(mapping, c["a"])
            if p is None:
                add(C("Block", g), source, ctype)
            else:
                at = sk.getPoint(g, p)
                add(C("DistanceX", -1, 1, g, p, at.x), source, "fix_x")
                add(C("DistanceY", -1, 1, g, p, at.y), source, "fix_y")
        else:
            raise _Failure("INVALID_PARAMETERS", "Unsupported constraint type.")
    return described


def _solver_status(sk, described):
    """Solve and describe the result. Indices from FreeCAD are 1-based."""
    code = sk.solve()

    def named(indices):
        out = []
        for i in indices:
            info = dict(described[i - 1]) if 0 < i <= len(described) else {}
            info["index"] = i
            out.append(info)
        return out

    conflicting = named(list(sk.ConflictingConstraints))
    redundant = named(list(sk.RedundantConstraints) + list(sk.PartiallyRedundantConstraints))
    malformed = named(list(sk.MalformedConstraints))
    dof = int(sk.DoF)
    solved = code == 0 and not conflicting and not redundant and not malformed
    return {
        "solve_code": int(code),
        "degrees_of_freedom": dof,
        "fully_constrained": bool(solved and dof == 0),
        "conflicting": conflicting,
        "redundant": redundant,
        "malformed": malformed,
        "solved": bool(solved),
    }


def _sketch_checks(doc, sk, solver):
    state = list(sk.State)
    checks = [
        _check("sketch_solved", "solver", True, solver["solved"], None, "", solver["solved"],
               "" if solver["solved"] else "solver code %d" % solver["solve_code"]),
        _check("sketch_no_conflicts", "solver", 0, len(solver["conflicting"]), 0, "",
               not solver["conflicting"]),
        _check("sketch_no_redundant", "solver", 0, len(solver["redundant"]), 0, "",
               not solver["redundant"]),
        _check("sketch_no_malformed", "solver", 0, len(solver["malformed"]), 0, "",
               not solver["malformed"]),
        _check("recompute_ok", "state", True, "Invalid" not in state, None, "", "Invalid" not in state),
    ]
    return checks


def _report(checks):
    return {"status": "pass" if all(c["status"] == "pass" for c in checks) else "fail", "checks": checks}


def _dimensions(sk):
    out = {}
    for constraint in sk.Constraints:
        if constraint.Name and constraint.Type in ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter"):
            out[constraint.Name] = constraint.Value
    return out


def _sketch_summary(sk, solver):
    support = sk.AttachmentSupport[0][0] if sk.AttachmentSupport else None
    plane = None
    if support is not None:
        plane = {v: k for k, v in _PLANE_ROLES.items()}.get(getattr(support, "Role", ""), support.Name)
    return {
        "plane": plane,
        "plane_offset_mm": sk.AttachmentOffset.Base.z,
        "geometry_count": sk.GeometryCount,
        "constraint_count": sk.ConstraintCount,
        "dimensions": _dimensions(sk),
        "solver": solver,
    }


def _op_create_sketch(App, doc, params, ctx):
    import Sketcher  # noqa: F401  (loads the Sketcher module)

    sketch_id = params["sketch_id"]
    if doc.getObject(sketch_id) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % sketch_id)
    body = _get_body(doc, create=True)
    plane = _resolve_plane(doc, body, params["plane"])
    sk = body.newObject("Sketcher::SketchObject", sketch_id)
    sk.Label = sketch_id
    sk.AttachmentSupport = [(plane, "")]
    sk.MapMode = "FlatFace"
    if params.get("plane_offset"):
        sk.AttachmentOffset = App.Placement(App.Vector(0, 0, params["plane_offset"]), App.Rotation())
    mapping = _add_geometry(sk, params["geometry"])
    described = _add_constraints(sk, mapping, params.get("constraints", []))
    solver = _solver_status(sk, described)
    doc.recompute()
    checks = _sketch_checks(doc, sk, solver)
    report = _report(checks)
    summary = _sketch_summary(sk, solver)
    if report["status"] != "pass":
        raise _Failure(
            "VALIDATION_FAILED",
            "The sketch constraints could not be solved.",
            {"solver": solver, "validation": report},
        )
    if not solver["fully_constrained"]:
        ctx["warnings"].append(
            {"code": "SKETCH_UNDER_CONSTRAINED",
             "message": "Sketch has %d degrees of freedom left." % solver["degrees_of_freedom"]}
        )
    return {"feature_id": sketch_id, "feature_type": "sketch", "sketch": summary, "validation": report}


def _profile_area(sk):
    import Part

    wires = [w for w in sk.Shape.Wires]
    if not wires:
        raise _Failure("VALIDATION_FAILED", "The sketch has no closed profile.")
    if any(not w.isClosed() for w in wires):
        raise _Failure("VALIDATION_FAILED", "The sketch profile is not closed.")
    return Part.makeFace(wires, "Part::FaceMakerBullseye").Area


def _require_solved_sketch(doc, body, sketch_id):
    sk = doc.getObject(sketch_id)
    if sk is None or sk.TypeId != "Sketcher::SketchObject" or sk not in body.Group:
        raise _Failure("NOT_FOUND", "Sketch %r does not exist in the body." % sketch_id)
    code = sk.solve()
    if code != 0 or list(sk.ConflictingConstraints) or list(sk.RedundantConstraints):
        raise _Failure(
            "VALIDATION_FAILED", "Sketch %r does not solve." % sketch_id, {"solve_code": int(code)}
        )
    return sk


def _extrude(App, doc, params, ctx, kind):
    body = _get_body(doc)
    if doc.getObject(params["feature_id"]) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % params["feature_id"])
    sk = _require_solved_sketch(doc, body, params["sketch_id"])
    area = _profile_area(sk)
    before = _volume(body)
    if kind == "pocket" and before <= 0:
        raise _Failure("INVALID_OPERATION", "A pocket needs an existing solid; add a pad first.")

    feature = body.newObject(
        "PartDesign::Pad" if kind == "pad" else "PartDesign::Pocket", params["feature_id"]
    )
    feature.Label = params["feature_id"]
    feature.Profile = sk
    if params.get("through_all"):
        feature.Type = "ThroughAll"
    else:
        feature.Type = "Length"
        feature.Length = params["length"]
    feature.Reversed = bool(params.get("reversed"))
    feature.Midplane = bool(params.get("midplane"))
    doc.recompute()

    state = list(feature.State)
    ok_state = "Invalid" not in state
    shape = _body_solid(body)
    checks = [
        _check("recompute_ok", "state", True, ok_state, None, "", ok_state,
               "" if ok_state else "object state: %s" % ",".join(state)),
        _check("shape_present", "state", True, shape is not None, None, "", shape is not None),
    ]
    after = before
    if shape is not None:
        after = shape.Volume
        checks.append(_check("shape_valid", "state", True, bool(shape.isValid()), None, "", bool(shape.isValid())))
        checks.append(_check("solid_count", "count", 1, len(shape.Solids), 0, "", len(shape.Solids) == 1))
        vol_tol = max(abs(area) * params.get("length", 0.0), 1.0) * ctx["volume_rel"]
        if kind == "pad":
            delta = after - before
            maximum = area * params["length"]
            exact = before <= 0
            passed = (abs(delta - maximum) <= vol_tol) if exact else (vol_tol < delta <= maximum + vol_tol)
            checks.append(_check("volume_added", "volume", maximum, delta, vol_tol, "mm^3", passed))
        else:
            delta = before - after
            if params.get("through_all"):
                passed, maximum = delta > vol_tol, None
            else:
                maximum = area * params["length"]
                passed = vol_tol < delta <= maximum + vol_tol
            checks.append(_check("volume_removed", "volume", maximum, delta, vol_tol, "mm^3", passed,
                                 "" if passed else "the cut removed no material or too much"))
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED", "Geometry validation failed.", {"validation": report}
        )
    box = shape.BoundBox
    return {
        "feature_id": params["feature_id"],
        "feature_type": kind,
        "profile_area_mm2": area,
        "geometry": {
            "valid": True,
            "solid_count": len(shape.Solids),
            "volume_mm3": after,
            "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
        },
        "validation": report,
    }


def _op_add_pad(App, doc, params, ctx):
    return _extrude(App, doc, params, ctx, "pad")


def _op_add_pocket(App, doc, params, ctx):
    return _extrude(App, doc, params, ctx, "pocket")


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
            message = message or "sketch does not solve (code %d)" % solver["solve_code"]
        support = obj.AttachmentSupport[0][0] if obj.AttachmentSupport else None
        if support is not None and support.TypeId == "PartDesign::Plane":
            upstream.append(support.Name)
    elif obj.TypeId in ("PartDesign::Pad", "PartDesign::Pocket"):
        parameters = {
            "type": obj.Type,
            "length_mm": obj.Length.Value if hasattr(obj.Length, "Value") else float(obj.Length),
            "reversed": bool(obj.Reversed),
            "midplane": bool(obj.Midplane),
        }
        if obj.Profile and obj.Profile[0] is not None:
            upstream.append(obj.Profile[0].Name)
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


def _op_inspect_document(App, doc, params, ctx):
    body = _get_body(doc)
    features = [_inspect_feature(o) for o in body.Group]
    shape = _body_solid(body)
    checks = [
        _check("feature_state_" + f["id"], "state", "valid", f["state"], None, "", f["state"] == "valid",
               f["message"])
        for f in features
    ]
    body_info = {"id": body.Name, "tip": body.Tip.Name if body.Tip is not None else None,
                 "solid_count": 0, "volume_mm3": 0.0, "bounding_box_mm": None}
    if shape is not None:
        box = shape.BoundBox
        body_info.update(
            solid_count=len(shape.Solids),
            volume_mm3=shape.Volume,
            bounding_box_mm={
                "min": [box.XMin, box.YMin, box.ZMin],
                "max": [box.XMax, box.YMax, box.ZMax],
                "size": [box.XLength, box.YLength, box.ZLength],
            },
        )
        checks.append(_check("solid_count", "count", 1, len(shape.Solids), 0, "", len(shape.Solids) == 1))
        checks.append(_check("shape_valid", "state", True, bool(shape.isValid()), None, "", bool(shape.isValid())))
    return {"body": body_info, "features": features, "validation": _report(checks)}


MODEL_HANDLERS = {
    "create_sketch": _op_create_sketch,
    "add_pad": _op_add_pad,
    "add_pocket": _op_add_pocket,
    "inspect_document": _op_inspect_document,
}


def _run_modeling(App, request, response_path):
    operation = request["operation"]
    workspace = request["workspace_root"]
    read_only = operation == "inspect_document"
    source = request.get("source_document_path")
    document_path = request["document_path"]
    if read_only:
        source = source or document_path
    if source is not None and not (_within(workspace, source) and os.path.isfile(source)):
        raise _Failure("DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace.")
    if operation != "create_sketch" and source is None:
        raise _Failure("MISSING_REQUIRED_PARAMETER", "This operation needs a source document.")
    if not read_only:
        if not _within(workspace, document_path):
            raise _Failure("INVALID_PARAMETERS", "Document path is outside the workspace.")
        if os.path.exists(document_path):
            raise _Failure("CONFLICT", "Document already exists; it is never overwritten.")
    tol = request.get("tolerances") or {}
    ctx = {
        "warnings": [],
        "linear_tol": float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM)),
        "volume_rel": float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL)),
    }
    doc = App.openDocument(source) if source else App.newDocument("Part")
    try:
        data = MODEL_HANDLERS[operation](App, doc, request["params"], ctx)
        if not read_only:
            os.makedirs(os.path.dirname(document_path), exist_ok=True)
            doc.saveAs(document_path)
            data["file"] = document_path
            data["object_count"] = len(doc.Objects)
        data["operation"] = operation
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": ctx["warnings"],
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    finally:
        try:
            App.closeDocument(doc.Name)
        except Exception:
            pass


# -------------------------------------------------------------------- main


def _within(root, path):
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return os.path.commonpath([root, path]) == root


def run(request_path):
    response_path = os.path.join(os.path.dirname(request_path), "response.json")
    doc = None
    try:
        import FreeCAD as App  # available only inside FreeCAD

        with open(request_path, "r", encoding="utf-8") as handle:
            request = json.load(handle)
        if request.get("protocol_version") != PROTOCOL_VERSION:
            _write_response(response_path, _failure("INVALID_OPERATION", "Unsupported protocol version."))
            return
        if request.get("operation") in MODEL_HANDLERS:
            _run_modeling(App, request, response_path)
            return
        handler = HANDLERS.get(request.get("operation"))
        if handler is None:
            _write_response(response_path, _failure("UNKNOWN_OPERATION", "Operation is not registered."))
            return
        document_path = request["document_path"]
        if not _within(request["workspace_root"], document_path):
            _write_response(response_path, _failure("INVALID_PARAMETERS", "Document path is outside the workspace."))
            return
        if os.path.exists(document_path):
            _write_response(response_path, _failure("CONFLICT", "Document already exists; it is never overwritten."))
            return
        tol = request.get("tolerances") or {}
        linear_tol = float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM))
        volume_rel = float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL))

        doc = App.newDocument("Part")
        obj, expectation = handler(doc, request["params"])
        doc.recompute()
        report = validate_object(doc, obj, expectation, linear_tol, volume_rel)
        if report["status"] != "pass":
            _write_response(
                response_path,
                dict(
                    _failure("GEOMETRY_VALIDATION_FAILED", "Geometry validation failed."),
                    data=None,
                    diagnostics={"validation": report},
                ),
            )
            return
        os.makedirs(os.path.dirname(document_path), exist_ok=True)
        doc.saveAs(document_path)
        box = obj.Shape.BoundBox
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": {
                    "operation": request["operation"],
                    "file": document_path,
                    "object_name": obj.Name,
                    "object_count": len(doc.Objects),
                    "geometry": {
                        "valid": True,
                        "solid_count": len(obj.Shape.Solids),
                        "volume_mm3": obj.Shape.Volume,
                        "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
                    },
                    "validation": report,
                },
                "error": None,
                "warnings": [],
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    except _Failure as failure:
        _write_response(
            response_path, _failure(failure.code, failure.message[:300], failure.details)
        )
    except Exception as exc:  # reported to the app; traceback stays in stderr
        sys.stderr.write(traceback.format_exc())
        _write_response(response_path, _failure("EXECUTION_FAILED", str(exc)[:300]))
    finally:
        if doc is not None:
            try:
                import FreeCAD as App

                App.closeDocument(doc.Name)
            except Exception:
                pass


# The request path arrives in an environment variable, not argv: FreeCAD tries
# to open every command-line argument as a document. A plain import (unit
# tests) has no variable set and therefore runs nothing.
if os.environ.get("CADSTUDIO_REQUEST_FILE"):
    run(os.path.abspath(os.environ["CADSTUDIO_REQUEST_FILE"]))
