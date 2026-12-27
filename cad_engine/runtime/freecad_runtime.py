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
            "recompute_ok",
            "state",
            True,
            recompute_ok,
            None,
            "",
            recompute_ok,
            "" if recompute_ok else "object state: %s" % ",".join(state),
        )
    )

    shape = obj.Shape
    has_shape = not shape.isNull()
    checks.append(
        _check("shape_present", "state", True, has_shape, None, "", has_shape)
    )
    if has_shape:
        valid = bool(shape.isValid())
        checks.append(_check("shape_valid", "state", True, valid, None, "", valid))
        solids = len(shape.Solids)
        checks.append(_check("solid_count", "count", 1, solids, 0, "", solids == 1))
        box = shape.BoundBox
        for axis, measured, want in zip(
            ("x", "y", "z"),
            (box.XLength, box.YLength, box.ZLength),
            expectation["bbox"],
        ):
            checks.append(
                _check(
                    "bbox_" + axis,
                    "dimension",
                    want,
                    measured,
                    linear_tol,
                    "mm",
                    abs(measured - want) <= linear_tol,
                )
            )
        want_v = expectation["volume"]
        vol_tol = abs(want_v) * volume_rel
        checks.append(
            _check(
                "volume",
                "volume",
                want_v,
                shape.Volume,
                vol_tol,
                "mm^3",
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

BODY_NAME = "Body"
ASSEMBLY_NAME = "Assembly"
_PLANE_ROLES = {"XY": "XY_Plane", "XZ": "XZ_Plane", "YZ": "YZ_Plane"}
_TYPE_NAMES = {
    "Sketcher::SketchObject": "sketch",
    "PartDesign::Pad": "pad",
    "PartDesign::Pocket": "pocket",
    "PartDesign::Plane": "datum_plane",
    "PartDesign::Fillet": "fillet",
    "PartDesign::Chamfer": "chamfer",
}


class _Failure(Exception):
    """A reportable failure with a CONTRACTS C2 code."""

    def __init__(self, code, message, details=None):
        Exception.__init__(self, message)
        self.code = code
        self.message = message
        self.details = details or {}


# ------------------------------------------- waiting for TechDraw (F33-DETAIL-CRASH)
# TechDraw cuts a detail view on a Qt worker thread. Closing the document while that worker runs crashes
# FreeCAD (D-048 addendum 6), so a document with a detail view is waited for after it is opened, before it is
# saved and before it is closed. The wait ends when Qt's thread pool has no running worker; it is not a sleep.

TECHDRAW_WAIT_MS = 10000
_techdraw_failure = (
    None  # set once the wait has failed; nothing may be closed after that
)
_written_files = []  # files this process wrote; removed if the wait fails


def _wait_for_techdraw(doc):
    """Return when TechDraw has no running worker, or raise ``_Failure``. Does nothing without a detail view."""
    global _techdraw_failure
    if _techdraw_failure is not None:
        raise _techdraw_failure
    if not any(o.TypeId == "TechDraw::DrawViewDetail" for o in doc.Objects):
        return
    try:
        from PySide6.QtCore import QThreadPool

        wait = QThreadPool.globalInstance().waitForDone
    except (ImportError, AttributeError) as exc:
        _techdraw_failure = _Failure(
            "CAPABILITY_UNSUPPORTED",
            "This FreeCAD cannot tell when TechDraw has finished a detail view, "
            "so a drawing with a detail view is refused.",
            {"reason": "techdraw_wait_unavailable", "missing": str(exc)[:200]},
        )
        raise _techdraw_failure
    if not wait(TECHDRAW_WAIT_MS):
        _techdraw_failure = _Failure(
            "EXECUTION_TIMEOUT",
            "TechDraw did not finish a detail view within the time limit of %g s."
            % (TECHDRAW_WAIT_MS / 1000.0),
            {"reason": "techdraw_wait_timeout", "timeout_ms": TECHDRAW_WAIT_MS},
        )
        raise _techdraw_failure


def _open_document(App, path):
    """Open a document. Opening one with a detail view starts a TechDraw worker, which is waited for."""
    doc = App.openDocument(path)
    _wait_for_techdraw(doc)
    return doc


def _close_document(App, name):
    """Close a document once TechDraw is done with it. After a failed wait it stays open on purpose."""
    if _techdraw_failure is None:
        _wait_for_techdraw(App.getDocument(name))
        App.closeDocument(name)


def _end_after_failed_wait(response_path):
    """Refuse, remove what this process wrote, and end the process with the document still open."""
    for path in _written_files:
        if os.path.exists(path):
            os.remove(path)
    failure = _techdraw_failure
    _write_response(
        response_path, _failure(failure.code, failure.message, failure.details)
    )
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(1)  # a normal exit would destroy the document under the running worker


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
            sk.addGeometry(
                Part.LineSegment(V(s["x"], s["y"], 0), V(e["x"], e["y"], 0)), False
            )
        elif kind == "circle":
            c = item["center"]
            sk.addGeometry(
                Part.Circle(V(c["x"], c["y"], 0), V(0, 0, 1), item["radius"]), False
            )
        elif kind == "arc":
            c = item["center"]
            circle = Part.Circle(V(c["x"], c["y"], 0), V(0, 0, 1), item["radius"])
            sk.addGeometry(
                Part.ArcOfCircle(
                    circle,
                    math.radians(item["start_angle"]),
                    math.radians(item["end_angle"]),
                ),
                False,
            )
        elif kind == "rectangle":
            o, w, h = item["origin"], item["width"], item["height"]
            p = [
                (o["x"], o["y"]),
                (o["x"] + w, o["y"]),
                (o["x"] + w, o["y"] + h),
                (o["x"], o["y"] + h),
            ]
            for i in range(4):
                a, b = p[i], p[(i + 1) % 4]
                sk.addGeometry(
                    Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0)), False
                )
            for i in range(4):
                sk.addConstraint(
                    Sketcher.Constraint(
                        "Coincident", base + i, 2, base + (i + 1) % 4, 1
                    )
                )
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
        raise _Failure(
            "INVALID_PARAMETERS", "A constraint references a missing geometry part."
        )
    return entry["base"] + offset, point


def _add_constraints(sk, mapping, constraints):
    """Apply request constraints. Returns a description per FreeCAD constraint index."""
    import Sketcher

    described = [
        {"source": "geometry", "type": "rectangle_builtin"}
        for _ in range(sk.ConstraintCount)
    ]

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
            add(
                C("Equal", _ref(mapping, c["a"])[0], _ref(mapping, c["b"])[0]),
                source,
                ctype,
            )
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
            add(
                C(ctype.capitalize(), _ref(mapping, c["a"])[0], c["value"]),
                source,
                ctype,
                c["name"],
            )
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
    redundant = named(
        list(sk.RedundantConstraints) + list(sk.PartiallyRedundantConstraints)
    )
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
        _check(
            "sketch_solved",
            "solver",
            True,
            solver["solved"],
            None,
            "",
            solver["solved"],
            "" if solver["solved"] else "solver code %d" % solver["solve_code"],
        ),
        _check(
            "sketch_no_conflicts",
            "solver",
            0,
            len(solver["conflicting"]),
            0,
            "",
            not solver["conflicting"],
        ),
        _check(
            "sketch_no_redundant",
            "solver",
            0,
            len(solver["redundant"]),
            0,
            "",
            not solver["redundant"],
        ),
        _check(
            "sketch_no_malformed",
            "solver",
            0,
            len(solver["malformed"]),
            0,
            "",
            not solver["malformed"],
        ),
        _check(
            "recompute_ok",
            "state",
            True,
            "Invalid" not in state,
            None,
            "",
            "Invalid" not in state,
        ),
    ]
    return checks


def _report(checks):
    return {
        "status": "pass" if all(c["status"] == "pass" for c in checks) else "fail",
        "checks": checks,
    }


def _dimensions(sk):
    out = {}
    for constraint in sk.Constraints:
        if constraint.Name and constraint.Type in (
            "Distance",
            "DistanceX",
            "DistanceY",
            "Radius",
            "Diameter",
        ):
            out[constraint.Name] = constraint.Value
    return out


def _sketch_summary(sk, solver):
    support = sk.AttachmentSupport[0][0] if sk.AttachmentSupport else None
    plane = None
    if support is not None:
        plane = {v: k for k, v in _PLANE_ROLES.items()}.get(
            getattr(support, "Role", ""), support.Name
        )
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
        sk.AttachmentOffset = App.Placement(
            App.Vector(0, 0, params["plane_offset"]), App.Rotation()
        )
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
            {
                "code": "SKETCH_UNDER_CONSTRAINED",
                "message": "Sketch has %d degrees of freedom left."
                % solver["degrees_of_freedom"],
            }
        )
    return {
        "feature_id": sketch_id,
        "feature_type": "sketch",
        "sketch": summary,
        "validation": report,
    }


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
            "VALIDATION_FAILED",
            "Sketch %r does not solve." % sketch_id,
            {"solve_code": int(code)},
        )
    return sk


def _extrude(App, doc, params, ctx, kind):
    body = _get_body(doc)
    if doc.getObject(params["feature_id"]) is not None:
        raise _Failure(
            "CONFLICT", "An object named %r already exists." % params["feature_id"]
        )
    sk = _require_solved_sketch(doc, body, params["sketch_id"])
    area = _profile_area(sk)
    before = _volume(body)
    if kind == "pocket" and before <= 0:
        raise _Failure(
            "INVALID_OPERATION", "A pocket needs an existing solid; add a pad first."
        )

    feature = body.newObject(
        "PartDesign::Pad" if kind == "pad" else "PartDesign::Pocket",
        params["feature_id"],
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
        _check(
            "recompute_ok",
            "state",
            True,
            ok_state,
            None,
            "",
            ok_state,
            "" if ok_state else "object state: %s" % ",".join(state),
        ),
        _check(
            "shape_present",
            "state",
            True,
            shape is not None,
            None,
            "",
            shape is not None,
        ),
    ]
    after = before
    if shape is not None:
        after = shape.Volume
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
        vol_tol = max(abs(area) * params.get("length", 0.0), 1.0) * ctx["volume_rel"]
        if kind == "pad":
            delta = after - before
            maximum = area * params["length"]
            exact = before <= 0
            passed = (
                (abs(delta - maximum) <= vol_tol)
                if exact
                else (vol_tol < delta <= maximum + vol_tol)
            )
            checks.append(
                _check(
                    "volume_added", "volume", maximum, delta, vol_tol, "mm^3", passed
                )
            )
        else:
            delta = before - after
            if params.get("through_all"):
                passed, maximum = delta > vol_tol, None
            else:
                maximum = area * params["length"]
                passed = vol_tol < delta <= maximum + vol_tol
            checks.append(
                _check(
                    "volume_removed",
                    "volume",
                    maximum,
                    delta,
                    vol_tol,
                    "mm^3",
                    passed,
                    "" if passed else "the cut removed no material or too much",
                )
            )
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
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
        if obj.Profile and obj.Profile[0] is not None:
            upstream.append(obj.Profile[0].Name)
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
    facts = _shape_facts(shape)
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
        box = shape.BoundBox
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


# ---------------------------------------------------- features (F04)
# Holes, fillets, chamfers and parameter modification. Geometry is chosen by
# criteria and measured from the resulting shape; CAD-internal edge or face names
# exist only inside this file and never leave it.

_DIMENSIONAL = ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter")
_POSITIVE_ONLY = ("Distance", "Radius", "Diameter")
_AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}


def _unit_axis(vec):
    """Normalise a direction and flip it so its first non-zero component is positive."""
    length = vec.Length
    out = vec * (1.0 / length)
    for c in (out.x, out.y, out.z):
        if abs(c) > 1e-9:
            return (out, False) if c > 0 else (out * -1.0, True)
    return out, False


def _measure_holes(shape):
    """Measure holes from geometry: concave, full-circle cylindrical faces.

    Returns a list of {"diameter_mm", "center_mm" (axis point at the lower end along
    "axis"), "axis" (unit, first non-zero component positive), "depth_mm"}.

    A cylinder's own parameter starts at its surface center, not at the model origin, so the position
    along the axis adds that center. Until 2026-12-23 it was left out (F33-HOLE-Z): the center was
    wrong along the axis only. The list keeps the order it had then, because saved drawings refer to
    holes by index.
    """
    groups = {}
    for face in shape.Faces:
        surface = face.Surface
        if type(surface).__name__ != "Cylinder":
            continue
        u0, u1, v0, v1 = face.ParameterRange
        axis, flipped = _unit_axis(surface.Axis)
        centre = surface.Center
        along = axis * (centre.dot(axis))
        perp = centre - along
        point = face.valueAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
        normal = face.normalAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
        foot = surface.Center + surface.Axis * (
            (point - surface.Center).dot(surface.Axis)
        )
        if (point - foot).dot(normal) >= 0:  # convex: an outer rounding, not a hole
            continue
        lo, hi = (-v1, -v0) if flipped else (v0, v1)
        start = centre.dot(axis) + lo  # model position of the lower end along the axis
        key = (
            round(axis.x, 6) + 0.0, round(axis.y, 6) + 0.0, round(axis.z, 6) + 0.0,
            round(perp.x, 3) + 0.0, round(perp.y, 3) + 0.0, round(perp.z, 3) + 0.0,
            round(surface.Radius, 4),
        )  # fmt: skip
        entry = groups.setdefault(
            key,
            {
                "axis": axis,
                "perp": perp,
                "radius": surface.Radius,
                "span": 0.0,
                "lo": lo,
                "hi": hi,
                "start": start,
            },
        )
        entry["span"] += u1 - u0
        entry["lo"], entry["hi"] = min(entry["lo"], lo), max(entry["hi"], hi)
        entry["start"] = min(entry["start"], start)
    holes = []
    for g in groups.values():
        if g["span"] < 2.0 * math.pi - 1e-6:
            continue  # a partial cylinder, such as a slot end
        # centre at the lower end: perpendicular offset plus axial position
        centre = g["perp"] + g["axis"] * g["start"]
        old = g["perp"] + g["axis"] * g["lo"]
        order = [round(old.x, 6), round(old.y, 6), round(old.z, 6)]
        holes.append(
            (order, {
                "diameter_mm": round(2.0 * g["radius"], 6),
                "center_mm": [round(centre.x, 6), round(centre.y, 6), round(centre.z, 6)],
                "axis": [round(g["axis"].x, 6) + 0.0, round(g["axis"].y, 6) + 0.0, round(g["axis"].z, 6) + 0.0],
                "depth_mm": round(g["hi"] - g["lo"], 6),
            })
        )  # fmt: skip
    holes.sort(key=lambda h: (h[1]["axis"], h[0]))
    return [h for _, h in holes]


_SIDES_MAX_HOLES = (
    32  # a new drawing dimensions at most this many (MAX_HOLES_DIMENSIONED, D-059)
)


def _holes_info(shape, limit=_SIDES_MAX_HOLES):
    """``holes`` of an inspection and, when their sides were not all measured, ``holes_truncated`` (D-056).

    Every hole is listed with its position, diameter and depth. Only ``visible_from`` stops at the limit.
    """
    holes = _holes_with_sides(shape, limit)
    info = {"holes": holes}
    if len(holes) > limit:
        info["holes_truncated"] = {
            "field": "visible_from",
            "measured": limit,
            "total": len(holes),
        }
    return info


def _holes_with_sides(shape, limit=_SIDES_MAX_HOLES):
    """``_measure_holes`` plus ``visible_from``: the sides (``+z``, ``-x``, ...) that see a hole as a full circle.

    Measured on the solid: from the rim of the hole's end, just inside the wall, 12 lines run outward past
    the part. The hole is seen from that side when none of them meets material. Only for holes along X, Y or
    Z, and for the first ``limit``; other holes have no such key (not measured).
    """
    import FreeCAD as App
    import Part

    holes = _measure_holes(shape)
    box = shape.BoundBox
    reach = box.DiagonalLength + 1.0
    for hole in holes[:limit]:
        axis = App.Vector(*hole["axis"])
        name = next(
            (n for n, c in zip("xyz", hole["axis"]) if abs(abs(c) - 1.0) <= 1e-6), None
        )
        if name is None:
            continue
        low = App.Vector(*hole["center_mm"])
        across = App.Vector(axis.y, axis.z, axis.x)  # square to an axis along X, Y or Z
        side = axis.cross(across)
        radius = hole["diameter_mm"] / 2.0 * 0.999
        seen = []
        for sign, end in ((1.0, low + axis * hole["depth_mm"]), (-1.0, low)):
            clear = True
            for k in range(12):
                turn = 2.0 * math.pi * k / 12
                start = (
                    end
                    + across * (radius * math.cos(turn))
                    + side * (radius * math.sin(turn))
                )
                line = Part.makeLine(
                    start + axis * (sign * 1e-3), start + axis * (sign * reach)
                )
                if line.distToShape(shape)[0] <= 1e-6:
                    clear = False
                    break
            if clear:
                seen.append(("+" if sign > 0 else "-") + name)
        hole["visible_from"] = seen
    return holes


# ------------------------------------------------ feature recognition v0 (F22)
# Geometry in, labelled guesses out. A recognizer that is wrong silently is worse than one that
# is unsure, so every recognized item carries a measured fit residual, confidence comes only from
# that residual, and anything ambiguous is reported as unrecognized with a reason.

RECOGNITION_MAX_FACES = 2000
HIGH_RESIDUAL_MM = 0.01  # at or below: "high"
LOW_RESIDUAL_MM = 0.1  # above: not recognized at all
AXIS_TOL_DEG = 0.5  # faces closer than this to parallel count as parallel; farther is a different feature
HIGH_ANGLE_DEG = 0.05
RECOGNITION_NOTE = (
    "Recognized from the geometry only. These are guesses about the shape, not the original design "
    "features, their order or their parameters."
)


def _confidence(residual_mm):
    """``high`` / ``low`` from a measured fit residual in mm; ``None`` means: do not recognize."""
    if residual_mm is None or residual_mm != residual_mm:  # missing or NaN
        return None
    if residual_mm <= HIGH_RESIDUAL_MM:
        return "high"
    if residual_mm <= LOW_RESIDUAL_MM:
        return "low"
    return None


def _surface_name(face):
    name = type(face.Surface).__name__
    return "BSplineSurface" if name.startswith("BSpline") else name


def _face_mid(face):
    u0, u1, v0, v1 = face.ParameterRange
    return (u0 + u1) / 2.0, (v0 + v1) / 2.0


def _angle_deg(a, b):
    """Angle between two unit vectors, in degrees, 0 to 180."""
    return math.degrees(math.acos(max(-1.0, min(1.0, a.dot(b)))))


def _line_angle_deg(a, b):
    """Angle between two directions treated as undirected lines, 0 to 90."""
    return min(_angle_deg(a, b), 180.0 - _angle_deg(a, b))


def _recognize_holes(shape, faces, explained, notes):
    cyl = []
    for index, face in enumerate(faces):
        if _surface_name(face) != "Cylinder":
            continue
        surface = face.Surface
        u0, u1, v0, v1 = face.ParameterRange
        um, vm = _face_mid(face)
        point = face.valueAt(um, vm)
        normal = face.normalAt(um, vm)
        foot = surface.Center + surface.Axis * (
            (point - surface.Center).dot(surface.Axis)
        )
        if (point - foot).dot(
            normal
        ) >= 0:  # convex: a boss or an outer rounding, not a hole
            continue
        axis, _ = _unit_axis(surface.Axis)
        ts = [v.Point.dot(axis) for v in face.Vertexes] or [0.0]
        center = surface.Center
        perp = center - axis * center.dot(axis)
        # distance of sample points from the axis line: the measured fit of this wall
        sample = 0.0
        for fu in (0.0, 0.25, 0.5, 0.75, 1.0):
            for fv in (0.0, 0.5, 1.0):
                p = face.valueAt(u0 + (u1 - u0) * fu, v0 + (v1 - v0) * fv)
                d = p - axis * p.dot(axis) - perp
                sample = max(sample, abs(d.Length - surface.Radius))
        cyl.append(
            {
                "i": index,
                "axis": axis,
                "perp": perp,
                "radius": surface.Radius,
                "lo": min(ts),
                "hi": max(ts),
                "wrap": (u1 - u0)
                * (v1 - v0),  # angle x axial length; a full wall is 2 pi x length
                "sample": sample,
            }
        )
    # merge coaxial walls of (almost) the same radius that touch along the axis
    parent = list(range(len(cyl)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def coaxial(a, b):
        return (
            _line_angle_deg(a["axis"], b["axis"]) <= AXIS_TOL_DEG
            and (a["perp"] - b["perp"]).Length <= LOW_RESIDUAL_MM
        )

    def touching(a, b):
        return a["lo"] <= b["hi"] + 0.05 and b["lo"] <= a["hi"] + 0.05

    for x in range(len(cyl)):
        for y in range(x + 1, len(cyl)):
            a, b = cyl[x], cyl[y]
            if (
                coaxial(a, b)
                and touching(a, b)
                and abs(a["radius"] - b["radius"]) <= LOW_RESIDUAL_MM
            ):
                parent[find(y)] = find(x)
    groups = {}
    for x, entry in enumerate(cyl):
        groups.setdefault(find(x), []).append(entry)
    stepped = set()
    keys = list(groups)
    for x in range(len(keys)):
        for y in range(x + 1, len(keys)):
            ga, gb = groups[keys[x]], groups[keys[y]]
            if any(coaxial(a, b) and touching(a, b) for a in ga for b in gb):
                stepped.add(keys[x])
                stepped.add(keys[y])
    wall_edges = []
    features = []
    for key, members in groups.items():
        indexes = [m["i"] for m in members]
        if key in stepped:
            notes.append(
                {
                    "surface": "Cylinder",
                    "faces": indexes,
                    "reason": "coaxial cylinders of different diameter (stepped or counterbored bore); not reported as a hole",
                }
            )
            continue
        lo = min(m["lo"] for m in members)
        hi = max(m["hi"] for m in members)
        length = max(hi - lo, 1e-9)
        full = sum(m["wrap"] for m in members) >= 2.0 * math.pi * length * (1.0 - 1e-6)
        if not full:
            notes.append(
                {
                    "surface": "Cylinder",
                    "faces": indexes,
                    "reason": "partial cylinder (slot end, arc or groove); not a full 360 degree hole",
                }
            )
            continue
        radius = sum(m["radius"] for m in members) / len(members)
        spread = max(m["radius"] for m in members) - min(m["radius"] for m in members)
        offset = max((a["perp"] - b["perp"]).Length for a in members for b in members)
        residual = max(max(m["sample"] for m in members), spread, offset)
        confidence = _confidence(residual)
        if confidence is None:
            notes.append(
                {
                    "surface": "Cylinder",
                    "faces": indexes,
                    "reason": "cylinder does not fit a single hole axis and radius",
                }
            )
            continue
        axis = members[0]["axis"]
        center = members[0]["perp"] + axis * lo
        item = {
            "type": "hole",
            "origin": "recognized_not_original",
            "confidence": confidence,
            "fit_residual_mm": round(residual, 6),
            "diameter_mm": round(2.0 * radius, 6),
            "center_mm": [round(center.x, 6), round(center.y, 6), round(center.z, 6)],
            "axis": [
                round(axis.x, 6) + 0.0,
                round(axis.y, 6) + 0.0,
                round(axis.z, 6) + 0.0,
            ],
            "depth_mm": round(hi - lo, 6),
            "axis_aligned": any(
                _line_angle_deg(axis, _vec(*ax)) <= 0.1
                for ax in ((1, 0, 0), (0, 1, 0), (0, 0, 1))
            ),
            "notes": [],
            "_faces": indexes,
        }
        wall_edges.append((item, _faces_edges(faces, indexes)))
        features.append(item)
    # neighbours of each wall: a plain disc closing the hole is its bottom (explained); a coaxial
    # cone is a countersink or drill point we do not recognize, so confidence is capped at low
    for item, edges in wall_edges:
        axis = _vec(*item["axis"])
        for index, face in enumerate(faces):
            if index in item["_faces"] or not any(
                e.isSame(w) for e in face.Edges for w in edges
            ):
                continue
            kind = _surface_name(face)
            if (
                kind == "Plane"
                and len(face.Wires) == 1
                and all(any(e.isSame(w) for w in edges) for e in face.Edges)
            ):
                item["_faces"].append(index)
                item["notes"].append("closed by a flat bottom (blind hole)")
            elif kind == "Cone":
                cone_axis, _ = _unit_axis(face.Surface.Axis)
                if _line_angle_deg(cone_axis, axis) <= AXIS_TOL_DEG:
                    item["confidence"] = "low"
                    item["notes"].append(
                        "a coaxial cone (countersink or drill point) touches the wall and is not recognized"
                    )
    for item in features:
        explained.update(item["_faces"])
    return features


def _faces_edges(faces, indexes):
    return [e for i in indexes for e in faces[i].Edges]


def _vec(x, y, z):
    import FreeCAD as App

    return App.Vector(x, y, z)


def _recognize_extrusion(shape, faces, explained, notes):
    """A prism: two planar end faces and lateral faces parallel to one axis (a profile with its holes)."""
    candidates = []
    seen = []
    for face in faces:
        if _surface_name(face) != "Plane":
            continue
        n = face.normalAt(*_face_mid(face))
        n, _ = _unit_axis(n)
        if not any(_line_angle_deg(n, s) <= 1e-3 for s in seen):
            seen.append(n)
    for d in seen:
        ends, worst, ok = [], 0.0, True
        for index, face in enumerate(faces):
            kind = _surface_name(face)
            if kind == "Plane":
                n = face.normalAt(*_face_mid(face))
                tilt = _line_angle_deg(n, d)
                if tilt <= AXIS_TOL_DEG:
                    ends.append(index)
                    worst = max(worst, tilt)
                elif abs(90.0 - tilt) <= AXIS_TOL_DEG:
                    worst = max(worst, abs(90.0 - tilt))
                else:
                    ok = False
                    break
            elif kind == "Cylinder":
                tilt = _line_angle_deg(face.Surface.Axis, d)
                if tilt > AXIS_TOL_DEG:
                    ok = False
                    break
                worst = max(worst, tilt)
            else:
                ok = False
                break
        if not ok or len(ends) != 2:
            continue
        n0 = faces[ends[0]].normalAt(*_face_mid(faces[ends[0]]))
        n1 = faces[ends[1]].normalAt(*_face_mid(faces[ends[1]]))
        if n0.dot(n1) >= 0:  # both facing the same way: not two opposite ends
            continue
        t0 = faces[ends[0]].Surface.Position.dot(d)
        t1 = faces[ends[1]].Surface.Position.dot(d)
        length = abs(t1 - t0)
        if length <= 1e-6:
            continue
        residual = 0.0
        for vertex in shape.Vertexes:
            t = vertex.Point.dot(d)
            residual = max(residual, min(abs(t - t0), abs(t - t1)))
        confidence = _confidence(residual)
        if confidence == "high" and worst > HIGH_ANGLE_DEG:
            confidence = "low"
        if confidence is None:
            continue
        candidates.append(
            {
                "d": d,
                "length": length,
                "residual": residual,
                "confidence": confidence,
                "ends": ends,
            }
        )
    if not candidates:
        return []
    candidates.sort(key=lambda c: c["length"])
    primary = candidates[0]
    ambiguous = len(candidates) > 1
    d = primary["d"]
    end_face = faces[primary["ends"][0]]
    item = {
        "type": "extrusion",
        "origin": "recognized_not_original",
        "confidence": "low" if ambiguous else primary["confidence"],
        "fit_residual_mm": round(primary["residual"], 6),
        "axis": [round(d.x, 6) + 0.0, round(d.y, 6) + 0.0, round(d.z, 6) + 0.0],
        "length_mm": round(primary["length"], 6),
        "profile_loops": len(end_face.Wires),
        "axis_ambiguous": ambiguous,
        "notes": [],
    }
    if ambiguous:
        item["alternative_axes"] = [
            [
                round(c["d"].x, 6) + 0.0,
                round(c["d"].y, 6) + 0.0,
                round(c["d"].z, 6) + 0.0,
            ]
            for c in candidates[1:]
        ]
        item["notes"].append(
            "the solid is a valid prism along more than one axis; the shortest is reported"
        )
    explained.update(range(len(faces)))
    return [item]


def _recognize_features(shape):
    """Recognition v0 for a history-free solid: cylindrical holes and simple extrusions.

    Returns ``{"status", "method", "features", "unrecognized", "faces_total", "note"}``. See the
    guard comments above: confidence is derived from the measured residual, ambiguity lowers it,
    and what is not understood is counted in ``unrecognized`` instead of being guessed.
    """
    faces = list(shape.Faces)
    result = {
        "status": "ok",
        "method": "geometry_v0",
        "faces_total": len(faces),
        "note": RECOGNITION_NOTE,
        "features": [],
        "unrecognized": {"face_count": 0, "by_surface": {}, "reasons": []},
    }
    if len(faces) > RECOGNITION_MAX_FACES:
        result["status"] = "skipped"
        result["unrecognized"] = {
            "face_count": len(faces),
            "by_surface": {},
            "reasons": [
                {
                    "surface": "any",
                    "faces": [],
                    "reason": "too many faces for recognition v0",
                }
            ],
        }
        return result
    explained = set()
    notes = []
    features = _recognize_holes(shape, faces, explained, notes) + _recognize_extrusion(
        shape, faces, explained, notes
    )
    for count, item in enumerate(features, start=1):
        item["id"] = "recognized_%s_%d" % (item["type"], count)
        item.pop("_faces", None)
        # invariant: every item has a numeric residual and a confidence that its residual supports
        derived = _confidence(item.get("fit_residual_mm"))
        if derived is None:
            item["confidence"] = "low"
            item["notes"].append("fit residual out of range; kept as low confidence")
        elif derived == "low":
            item["confidence"] = "low"
    by_surface = {}
    for index, face in enumerate(faces):
        if index not in explained:
            kind = _surface_name(face)
            by_surface[kind] = by_surface.get(kind, 0) + 1
    result["features"] = features
    result["unrecognized"] = {
        "face_count": sum(by_surface.values()),
        "by_surface": by_surface,
        "reasons": [dict(n, faces=len(n["faces"])) for n in notes],
    }
    if by_surface.get("BSplineSurface", 0) * 2 > len(faces):
        result["unrecognized"]["reasons"].append(
            {
                "surface": "BSplineSurface",
                "faces": by_surface["BSplineSurface"],
                "reason": "mostly free-form surfaces; nothing is inferred",
            }
        )
    return result


def _planar_face_extreme(shape, direction, tol):
    """Planar faces with outward normal ``direction`` at the extreme along it."""
    candidates = []
    for face in shape.Faces:
        if type(face.Surface).__name__ != "Plane":
            continue
        u0, u1, v0, v1 = face.ParameterRange
        normal = face.normalAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
        if normal.dot(direction) > 1.0 - 1e-6:
            candidates.append((face.CenterOfMass.dot(direction), face))
    if not candidates:
        return []
    best = max(c[0] for c in candidates)
    return [f for pos, f in candidates if best - pos <= tol]


def _op_add_hole(App, doc, params, ctx):
    V = App.Vector
    body = _get_body(doc)
    shape = _body_solid(body)
    if shape is None:
        raise _Failure(
            "INVALID_OPERATION", "A hole needs an existing solid; add a pad first."
        )
    fid = params["feature_id"]
    sketch_id = fid + "_sketch"
    for name in (fid, sketch_id):
        if doc.getObject(name) is not None:
            raise _Failure("CONFLICT", "An object named %r already exists." % name)

    placement = params["placement"]
    reverse = bool(params.get("reversed"))
    if placement.get("face"):
        top = placement["face"] == "top"
        faces = _planar_face_extreme(
            shape, V(0, 0, 1 if top else -1), ctx["linear_tol"]
        )
        if not faces:
            raise _Failure("INVALID_OPERATION", "The part has no planar %s face (normal %sZ)."
                           % (placement["face"], "+" if top else "-"))  # fmt: skip
        plane, offset = "XY", (shape.BoundBox.ZMax if top else shape.BoundBox.ZMin)
        reverse = reverse != (not top)
    else:
        plane, offset = placement["plane"], placement.get("plane_offset", 0.0)

    radius = params["diameter"] / 2.0
    positions = params["positions"]
    geometry, constraints = [], []
    for i, p in enumerate(positions):
        geometry.append(
            {"type": "circle", "center": {"x": p["x"], "y": p["y"]}, "radius": radius}
        )
        c = {"geometry": i, "part": "center"}
        constraints.append(
            {
                "type": "distance",
                "name": "x%d" % i,
                "value": p["x"],
                "a": c,
                "axis": "x",
            }
        )
        constraints.append(
            {
                "type": "distance",
                "name": "y%d" % i,
                "value": p["y"],
                "a": c,
                "axis": "y",
            }
        )
        if i == 0:
            constraints.append({"type": "diameter", "name": "diameter", "value": params["diameter"],
                                "a": {"geometry": 0, "part": "edge"}})  # fmt: skip
        else:
            constraints.append({"type": "equal", "a": {"geometry": 0, "part": "edge"},
                                "b": {"geometry": i, "part": "edge"}})  # fmt: skip
    _op_create_sketch(
        App, doc,
        {"sketch_id": sketch_id, "plane": plane, "plane_offset": offset,
         "geometry": geometry, "constraints": constraints},
        ctx,
    )  # fmt: skip
    sk = doc.getObject(sketch_id)

    before_holes = _measure_holes(shape)
    before_volume = shape.Volume
    pocket = {"feature_id": fid, "sketch_id": sketch_id, "reversed": reverse}
    if params.get("through_all"):
        pocket["through_all"] = True
    else:
        pocket["length"] = params["depth"]
    data = _extrude(App, doc, pocket, ctx, "pocket")

    after = _body_solid(body)
    tol = ctx["linear_tol"]
    after_holes = _measure_holes(after)
    checks = list(data["validation"]["checks"])
    checks.append(_check("hole_count", "count", len(before_holes) + len(positions), len(after_holes), 0, "",
                         len(after_holes) == len(before_holes) + len(positions)))  # fmt: skip
    normal = sk.Placement.Rotation.multVec(V(0, 0, 1))
    placed = []
    for i, p in enumerate(positions):
        want = sk.Placement.multVec(V(p["x"], p["y"], 0))
        best, best_d = None, None
        for h in after_holes:
            if abs(abs(V(*h["axis"]).dot(normal)) - 1.0) > 1e-6:
                continue
            delta = V(*h["center_mm"]) - want
            delta = delta - normal * delta.dot(normal)
            if best_d is None or delta.Length < best_d:
                best, best_d = h, delta.Length
        diameter = best["diameter_mm"] if best else None
        ok_d = best is not None and abs(diameter - params["diameter"]) <= tol
        ok_p = best is not None and best_d <= tol
        checks.append(
            _check(
                "hole_diameter_%d" % i,
                "dimension",
                params["diameter"],
                diameter,
                tol,
                "mm",
                ok_d,
            )
        )
        checks.append(_check("hole_position_%d" % i, "dimension", 0.0, best_d, tol, "mm", ok_p,
                             "distance from the requested centre to the nearest measured hole"))  # fmt: skip
        placed.append({"index": i, "requested_mm": [p["x"], p["y"]], "measured": best})
    if not params.get("through_all"):
        removed = before_volume - after.Volume
        want = len(positions) * math.pi * radius**2 * params["depth"]
        vol_tol = max(want, 1.0) * ctx["volume_rel"]
        checks.append(
            _check(
                "hole_volume",
                "volume",
                want,
                removed,
                vol_tol,
                "mm^3",
                abs(removed - want) <= vol_tol,
            )
        )
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    data.update(
        feature_type="hole",
        sketch_id=sketch_id,
        holes=after_holes,
        placed=placed,
        validation=report,
    )
    return data


def _all_edges_of(faces, shape):
    index = set()
    for face in faces:
        for edge in face.Edges:
            for i, e in enumerate(shape.Edges):
                if e.isSame(edge):
                    index.add(i)
    return index


def _select_edges(shape, selector, tol):
    """Resolve an EdgeSelector against ``shape``. Returns sorted 0-based edge indices."""
    import FreeCAD as App
    import Part

    V = App.Vector
    kind = selector["kind"]
    found = set()
    if kind == "parallel_to_axis":
        axis = V(*_AXES[selector["axis"]])
        for i, edge in enumerate(shape.Edges):
            if type(edge.Curve).__name__ != "Line" or len(edge.Vertexes) != 2:
                continue
            if any(edge.isSeam(f) for f in shape.ancestorsOfType(edge, Part.Face)):
                continue  # a cylinder's seam line is a parametrisation artefact, not an edge
            d = edge.Vertexes[1].Point - edge.Vertexes[0].Point
            if d.Length > 1e-9 and abs(d.dot(axis)) / d.Length > 1.0 - 1e-9:
                found.add(i)
    elif kind == "face_normal":
        sign = 1.0 if selector["normal"][0] == "+" else -1.0
        direction = V(*_AXES[selector["normal"][1]]) * sign
        found = _all_edges_of(_planar_face_extreme(shape, direction, tol), shape)
    elif kind == "bbox_corner":
        box = shape.BoundBox
        corner = V(
            box.XMin if selector["x"] == "min" else box.XMax,
            box.YMin if selector["y"] == "min" else box.YMax,
            box.ZMin if selector["z"] == "min" else box.ZMax,
        )
        for i, edge in enumerate(shape.Edges):
            if any((v.Point - corner).Length <= tol for v in edge.Vertexes):
                found.add(i)
    else:
        raise _Failure("INVALID_PARAMETERS", "Unsupported edge selector.")
    return sorted(found)


def _dress_up(App, doc, params, ctx, kind):
    body = _get_body(doc)
    fid = params["feature_id"]
    if doc.getObject(fid) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % fid)
    tip = body.Tip
    shape = _body_solid(body)
    if tip is None or shape is None:
        raise _Failure(
            "INVALID_OPERATION", "A %s needs an existing solid; add a pad first." % kind
        )
    selector = params["selector"]
    edges = _select_edges(tip.Shape, selector, ctx["linear_tol"])
    expected = selector.get("expected_count")
    if not edges:
        raise _Failure(
            "INVALID_OPERATION", "The edge selector matched no edges.", {"matched": 0}
        )
    if expected is not None and expected != len(edges):
        raise _Failure(
            "INVALID_OPERATION",
            "The edge selector matched %d edges, expected %d." % (len(edges), expected),
            {"matched": len(edges), "expected": expected},
        )
    before = shape.Volume
    feature = body.newObject(
        "PartDesign::Fillet" if kind == "fillet" else "PartDesign::Chamfer", fid
    )
    feature.Label = fid
    feature.Base = (tip, ["Edge%d" % (i + 1) for i in edges])
    if kind == "fillet":
        feature.Radius = params["radius"]
    else:
        feature.Size = params["size"]
    doc.recompute()

    state = list(feature.State)
    ok_state = "Invalid" not in state
    after = _body_solid(body)
    checks = [
        _check("recompute_ok", "state", True, ok_state, None, "", ok_state,
               "" if ok_state else "object state: %s" % ",".join(state)),
        _check("shape_present", "state", True, after is not None, None, "", after is not None),
        _check("edge_count", "count", expected if expected is not None else len(edges), len(edges), 0, "", True),
    ]  # fmt: skip
    if after is not None:
        valid = bool(after.isValid())
        checks.append(_check("shape_valid", "state", True, valid, None, "", valid))
        checks.append(
            _check(
                "solid_count",
                "count",
                1,
                len(after.Solids),
                0,
                "",
                len(after.Solids) == 1,
            )
        )
        vol_tol = max(before, 1.0) * ctx["volume_rel"]
        removed = before - after.Volume
        checks.append(_check("volume_removed", "volume", None, removed, vol_tol, "mm^3", removed > vol_tol,
                             "" if removed > vol_tol else "the %s removed no material" % kind))  # fmt: skip
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    box = after.BoundBox
    return {
        "feature_id": fid,
        "feature_type": kind,
        "matched_edge_count": len(edges),
        "geometry": {
            "valid": True,
            "solid_count": len(after.Solids),
            "volume_mm3": after.Volume,
            "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
        },
        "validation": report,
    }


def _op_create_fillet(App, doc, params, ctx):
    return _dress_up(App, doc, params, ctx, "fillet")


def _op_create_chamfer(App, doc, params, ctx):
    return _dress_up(App, doc, params, ctx, "chamfer")


def _fingerprints(body):
    out = {}
    for obj in body.Group:
        shape = getattr(obj, "Shape", None)
        if shape is None or shape.isNull():
            out[obj.Name] = None
            continue
        box = shape.BoundBox
        volume = shape.Volume if shape.Solids else 0.0
        out[obj.Name] = (
            volume,
            box.XLength,
            box.YLength,
            box.ZLength,
            box.XMin,
            box.YMin,
            box.ZMin,
        )
    return out


def _differs(a, b):
    if a is None or b is None:
        return a is not b
    return any(abs(x - y) > 1e-6 * (1.0 + abs(x)) for x, y in zip(a, b))


def _named_constraint(sk, name):
    for i, c in enumerate(sk.Constraints):
        if c.Name == name and c.Type in _DIMENSIONAL:
            return i, c
    raise _Failure(
        "NOT_FOUND", "Sketch %r has no dimensional parameter %r." % (sk.Name, name)
    )


def _profile_face(App, sk, z):
    """The closed profile of ``sk`` as a face at height ``z`` (mm), or None when it has no closed profile."""
    import Part

    wires = list(sk.Shape.Wires)
    if not wires or any(not w.isClosed() for w in wires):
        return None
    face = Part.makeFace(wires, "Part::FaceMakerBullseye")
    face.translate(App.Vector(0, 0, z - sk.Placement.Base.z))
    return face


def _upward_pad_base(App, pad):
    """Height (mm) of the bottom of a pad that only goes up (+Z) from its sketch, or None for any other pad."""
    if pad.TypeId != "PartDesign::Pad" or not pad.Profile or pad.Profile[0] is None:
        return None
    normal = pad.Profile[0].Placement.Rotation.multVec(App.Vector(0, 0, 1))
    if (
        pad.Reversed
        or pad.Midplane
        or getattr(pad, "SideType", "One side") != "One side"
        or getattr(pad, "UseCustomVector", False)
        or normal.z < 1.0 - 1e-9
    ):
        return None
    return pad.Profile[0].Placement.Base.z


def _cuts_over_pad(App, body, pad, base):
    """The cuts made after ``pad`` with a sketch parallel to XY whose profile lies over the pad (D-073)."""
    ground = _profile_face(App, pad.Profile[0], base)
    cuts = []
    for cut in body.Group:
        if (
            cut.TypeId != "PartDesign::Pocket"
            or not cut.Profile
            or pad not in cut.OutListRecursive
        ):
            continue
        sk = cut.Profile[0]
        if (
            ground is None
            or sk is None
            or sk.TypeId != "Sketcher::SketchObject"
            or sk.Placement.Rotation.Angle > 1e-9
        ):
            continue
        face = _profile_face(App, sk, base)
        if face is not None and face.common(ground).Area > 1e-6:
            cuts.append(cut)
    return cuts


def _sits_on(body, sk, z, tol):
    """True when ``sk`` is kept at height ``z`` by nothing but a plain offset from the XY plane, for cuts only."""
    support = sk.AttachmentSupport[0][0] if sk.AttachmentSupport else None
    return (
        getattr(support, "Role", None) == "XY_Plane"
        and sk.MapMode == "FlatFace"
        and sk.AttachmentOffset.Rotation.Angle <= 1e-9
        and abs(sk.AttachmentOffset.Base.z - z) <= tol
        and not any("AttachmentOffset" in path for path, _ in sk.ExpressionEngine)
        and all(o.TypeId == "PartDesign::Pocket" for o in sk.InList if o is not body)
    )


def _goes_through(App, body, cut, base, height, volume_rel):
    """True when no material is left above and below the profile of ``cut``, from ``base`` up by ``height`` (mm).

    Measured on the solid, so it does not depend on what the cut says about its own depth.
    """
    column = _profile_face(App, cut.Profile[0], base).extrude(App.Vector(0, 0, height))
    return column.common(body.Shape).Volume <= column.Volume * volume_rel


def _end_changed(cut, through):
    """The words for a cut that goes ``through`` the part now and did not before, or the other way round."""
    round_holes = all(
        len(w.Edges) == 1 and type(w.Edges[0].Curve).__name__ == "Circle"
        for w in cut.Profile[0].Shape.Wires
    )
    what, it, do = ("holes of", "they", "do") if round_holes else ("cut", "it", "does")
    return "The %s %s %s through the part before. After this change %s %s." % (
        what, cut.Name, "did not go" if through else "went", it, do if through else do + " not",
    )  # fmt: skip


def _op_modify_parameter(App, doc, params, ctx):
    body = _get_body(doc)
    obj = doc.getObject(params["feature_id"])
    if obj is None or obj not in body.Group:
        raise _Failure(
            "NOT_FOUND", "Feature %r does not exist in the body." % params["feature_id"]
        )
    name, value = params["parameter"], float(params["value"])
    sketch = None
    setter = None
    if obj.TypeId == "Sketcher::SketchObject":
        sketch = obj
    elif obj.TypeId in ("PartDesign::Pad", "PartDesign::Pocket") and name == "length":
        if obj.Type != "Length":
            raise _Failure(
                "INVALID_OPERATION",
                "Feature %r has no length (type %s)." % (obj.Name, obj.Type),
            )
        old = obj.Length.Value

        def setter(v):  # noqa: E306
            obj.Length = v

        positive, read = True, lambda: obj.Length.Value
    elif obj.TypeId in ("PartDesign::Pad", "PartDesign::Pocket"):
        if not obj.Profile or obj.Profile[0] is None:
            raise _Failure(
                "INVALID_OPERATION", "Feature %r has no profile sketch." % obj.Name
            )
        sketch = obj.Profile[0]
    elif obj.TypeId == "PartDesign::Fillet" and name == "radius":
        old, positive = (
            obj.Radius.Value if hasattr(obj.Radius, "Value") else float(obj.Radius),
            True,
        )

        def setter(v):  # noqa: E306
            obj.Radius = v

        read = lambda: float(getattr(obj.Radius, "Value", obj.Radius))  # noqa: E731
    elif obj.TypeId == "PartDesign::Chamfer" and name == "size":
        old, positive = (
            obj.Size.Value if hasattr(obj.Size, "Value") else float(obj.Size),
            True,
        )

        def setter(v):  # noqa: E306
            obj.Size = v

        read = lambda: float(getattr(obj.Size, "Value", obj.Size))  # noqa: E731
    else:
        raise _Failure(
            "NOT_FOUND", "Feature %r has no parameter %r." % (obj.Name, name)
        )
    if sketch is not None:
        index, constraint = _named_constraint(sketch, name)
        old = constraint.Value
        positive = constraint.Type in _POSITIVE_ONLY

        def setter(v):  # noqa: E306
            sketch.setDatum(index, App.Units.Quantity(v, "mm"))

        read = lambda: sketch.Constraints[index].Value  # noqa: E731
    if positive and value <= 0:
        raise _Failure("INVALID_PARAMETERS", "Parameter %r must be positive." % name)

    before = _fingerprints(body)
    before_volume = _volume(body)
    tol = ctx["linear_tol"]
    # D-073: cuts that start on the top face of a pad follow it when the pad gets thicker or thinner
    base = _upward_pad_base(App, obj) if sketch is None else None
    cuts = [] if base is None else _cuts_over_pad(App, body, obj, base)
    through = {
        c.Name: _goes_through(App, body, c, base, old, ctx["volume_rel"]) for c in cuts
    }
    follow = {
        c.Profile[0].Name: c.Profile[0]
        for c in cuts
        if _sits_on(body, c.Profile[0], base + old, tol)
    }
    setter(value)
    for sk in follow.values():
        offset = sk.AttachmentOffset
        sk.AttachmentOffset = App.Placement(
            App.Vector(offset.Base.x, offset.Base.y, base + value), offset.Rotation
        )
    doc.recompute()
    after = _fingerprints(body)

    edited = (
        sketch if sketch is not None else obj
    )  # the object that really holds the value
    downstream = set(o.Name for o in edited.InListRecursive) | {edited.Name}
    affected = [o.Name for o in body.Group if o.Name in downstream]
    changed = [n for n in after if _differs(before.get(n), after[n])]
    for o in (
        body.Group
    ):  # sketches on a fixed plane offset do not follow upstream size changes
        if (
            o.TypeId == "Sketcher::SketchObject"
            and o.Name not in downstream
            and o.Name not in follow
            and abs(o.AttachmentOffset.Base.z) > 1e-9
            and any(_differs(before.get(n), after[n]) for n in affected)
        ):
            ctx["warnings"].append(
                {"code": "SKETCH_PLANE_NOT_FOLLOWING",
                 "message": "Sketch %s sits on a fixed plane offset and does not follow this change." % o.Name}
            )  # fmt: skip
    states = {o.Name: list(o.State) for o in body.Group}
    bad = [n for n, s in states.items() if "Invalid" in s]
    shape = _body_solid(body)
    applied = read()
    checks = [
        _check("recompute_ok", "state", True, not bad, None, "", not bad,
               "" if not bad else "invalid features: %s" % ",".join(bad)),
        _check("parameter_applied", "dimension", value, applied, tol, "mm", abs(applied - value) <= tol),
        _check("shape_present", "state", True, shape is not None, None, "", shape is not None),
    ]  # fmt: skip
    for name_, sk in follow.items():
        height = sk.Placement.Base.z
        checks.append(_check("sketch_on_face_" + name_, "dimension", base + value, height, tol, "mm",
                             abs(height - (base + value)) <= tol))  # fmt: skip
    if sketch is not None:
        solver = _solver_status(sketch, [{} for _ in range(sketch.ConstraintCount)])
        checks.append(
            _check(
                "sketch_solved",
                "solver",
                True,
                solver["solved"],
                None,
                "",
                solver["solved"],
            )
        )
    if shape is not None:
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
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    for cut in cuts:
        now = _goes_through(App, body, cut, base, value, ctx["volume_rel"])
        if now != through[cut.Name]:
            ctx["warnings"].append(
                {"code": "HOLE_END_CHANGED", "message": _end_changed(cut, now)}
            )
    box = shape.BoundBox
    result = {
        "feature_id": obj.Name,
        "feature_type": "parameter_change",
        "parameter": name,
        "edited_feature": edited.Name,
        "old_value_mm": old,
        "new_value_mm": applied,
        "affected_features": affected,
        "changed_features": changed,
        "geometry": {
            "valid": True,
            "solid_count": len(shape.Solids),
            "volume_before_mm3": before_volume,
            "volume_mm3": shape.Volume,
            "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
        },
        "validation": report,
    }
    if follow:
        result["moved_sketches"] = [
            {"sketch_id": n, "from_mm": base + old, "to_mm": base + value}
            for n in follow
        ]
    return result


# ----------------------------------------------------------- assemblies (F23)
#
# Runs inside FreeCAD. Spike facts (docs/plan/features/F23_assemblies.md): a component is an
# ``App::Link`` to the root object of a saved part document; joints live in an
# ``Assembly::JointGroup``; a reference is ``[link, [face, face]]`` (a blank slot silently makes
# a joint that does nothing, so ``_reference_ok`` rejects it); ``asm.solve()`` returned 0 even for
# an impossible second fixed joint, so every joint is re-measured after the solve and a gap is a
# failed check. Degrees of freedom are not computed here (the app computes them from the joints).

ASSEMBLY_ANGULAR_TOL_DEG = 0.01
_NORMAL_AXIS = {
    "+X": (0, 1),
    "-X": (0, -1),
    "+Y": (1, 1),
    "-Y": (1, -1),
    "+Z": (2, 1),
    "-Z": (2, -1),
}
_JOINT_NAMES = {"fixed": "Fixed", "revolute": "Revolute", "slider": "Slider"}


def _assembly_modules():
    try:
        import Assembly  # noqa: F401
        import JointObject
    except Exception:
        raise _Failure(
            "CAPABILITY_UNSUPPORTED", "The FreeCAD Assembly workbench is not available."
        )
    return JointObject


def _assembly(doc):
    for obj in doc.Objects:
        if obj.TypeId == "Assembly::AssemblyObject":
            return obj
    raise _Failure("INVALID_OPERATION", "The document is not an assembly.")


def _links(asm):
    return [o for o in asm.Group if o.TypeId == "App::Link"]


def _joint_group(asm):
    for o in asm.Group:
        if o.TypeId == "Assembly::JointGroup":
            return o
    raise _Failure("INVALID_OPERATION", "The assembly has no joint group.")


def _joints(asm):
    group = _joint_group(asm)
    return [
        o for o in group.Group if hasattr(o, "JointType") and hasattr(o, "Reference1")
    ]


def _grounded_names(asm):
    names = set()
    for o in _joint_group(asm).Group:
        target = getattr(o, "ObjectToGround", None)
        if target is not None:
            names.add(target.Name)
    return names


def _component(asm, cid):
    for link in _links(asm):
        if link.Name == cid:
            return link
    raise _Failure(
        "NOT_FOUND", "Component %r is not in the assembly." % cid, {"component_id": cid}
    )


def _sha256_file(path):
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _part_path(ctx, name):
    path = os.path.join(ctx["workspace"], "documents", name + ".FCStd")
    if not (_within(ctx["workspace"], path) and os.path.isfile(path)):
        raise _Failure(
            "DOCUMENT_NOT_FOUND",
            "The part document %r does not exist in the workspace." % name,
        )
    return path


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


def _set_cad_props(link, source, sha, placement_stated):
    for name, kind, value in (
        ("CadSource", "App::PropertyString", source),
        ("CadSourceSha256", "App::PropertyString", sha),
        ("CadPlacementStated", "App::PropertyBool", placement_stated),
    ):
        if not hasattr(link, name):
            link.addProperty(kind, name, "CadStudio", "")
        setattr(link, name, value)


def _pose(link):
    yaw, pitch, roll = link.Placement.Rotation.getYawPitchRoll()
    base = link.Placement.Base
    return [base.x, base.y, base.z], [roll, pitch, yaw]


def _rotation(rot):
    import FreeCAD

    return FreeCAD.Rotation(rot["z"], rot["y"], rot["x"])


def _reference_ok(ref):
    """A joint reference is ``[object, [element, vertex]]`` with a real object and two non-empty names."""
    try:
        obj, subs = ref[0], ref[1]
        return (
            obj is not None
            and len(subs) == 2
            and all(isinstance(s, str) and s.strip() for s in subs)
        )
    except Exception:
        return False


def _select_face(link, selector, linear_tol):
    """The one planar face with this outward normal at this extreme position (component frame)."""
    import FreeCAD

    axis, sign = _NORMAL_AXIS[selector["normal"]]
    want = FreeCAD.Vector(*[sign if i == axis else 0 for i in range(3)])
    shape = link.getLinkedObject(True).Shape
    found = []
    for i, face in enumerate(shape.Faces):
        if face.Surface.TypeId != "Part::GeomPlane":
            continue
        u, v = face.Surface.parameter(face.CenterOfMass)
        if face.normalAt(u, v).dot(want) > 1 - 1e-6:
            found.append((face.CenterOfMass[axis], i))
    if not found:
        raise _Failure(
            "INVALID_OPERATION",
            "No planar face has that normal.",
            {"matched": 0, "component_id": link.Name, "selector": selector},
        )
    extreme = (max if selector["extreme"] == "max" else min)(p for p, _ in found)
    hits = [i for p, i in found if abs(p - extreme) <= linear_tol]
    if len(hits) != 1:
        raise _Failure(
            "INVALID_OPERATION",
            "The face selector must match exactly one face.",
            {
                "matched": len(hits),
                "expected": 1,
                "component_id": link.Name,
                "selector": selector,
            },
        )
    return "Face%d" % (hits[0] + 1)


def _joint_reference(App, asm, link, face):
    """The reference FreeCAD solves. 1.1 wants it rooted at the link; 1.0 only at the assembly (F32)."""
    if list(App.Version()[:2]) == ["1", "0"]:
        sub = "%s.%s" % (link.Name, face)
        return [asm, [sub, sub]]
    return [link, [face, face]]


def _reference_link(ref):
    """The component link a stored joint reference points at, in either form."""
    obj = ref[0]
    if obj.TypeId == "Assembly::AssemblyObject":
        return obj.Document.getObject(ref[1][0].split(".")[0])
    return obj


def _joint_measure(joint):
    """Connector gap (mm) and axis dot product of one joint in the current pose."""
    import FreeCAD

    a = _reference_link(joint.Reference1).Placement * joint.Placement1
    b = _reference_link(joint.Reference2).Placement * joint.Placement2
    z = FreeCAD.Vector(0, 0, 1)
    return (a.Base - b.Base).Length, a.Rotation.multVec(z).dot(b.Rotation.multVec(z))


def _joint_checks(joint_id, joint_type, gap, axis_dot, tol):
    # Same rule as engineering/assembly_engine/verify.joint_checks (a unit test keeps them equal).
    out = []
    aligned = abs(abs(axis_dot) - 1.0) <= 1e-6
    if joint_type in ("fixed", "revolute"):
        ok = gap <= tol
        msg = (
            ""
            if ok
            else (
                "Joint %r is not satisfied after solving: its connectors are %.3f mm apart. "
                "The joints of this component conflict or cannot all hold."
                % (joint_id, gap)
            )
        )
        out.append(
            _check(
                "joint_satisfied_%s" % joint_id,
                "joint",
                0.0,
                round(gap, 6),
                tol,
                "mm",
                ok,
                msg,
            )
        )
    msg = (
        ""
        if aligned
        else "Joint %r: the connector axes are not parallel after solving." % joint_id
    )
    out.append(
        _check(
            "joint_axes_%s" % joint_id,
            "joint",
            1.0,
            round(abs(axis_dot), 9),
            1e-6,
            "",
            aligned,
            msg,
        )
    )
    return out


def _joint_face_check(
    joint_id, joint_type, centre_a, normal_a, centre_b, normal_b, tol
):
    # Same rule as engineering/assembly_engine/verify.face_check (a unit test keeps them equal).
    import math

    check_id = "joint_faces_%s" % joint_id
    values = [centre_a, normal_a, centre_b, normal_b]
    if any(v is None or not all(math.isfinite(x) for x in v) for v in values):
        msg = "Joint %r: its faces could not be measured." % joint_id
        return _check(check_id, "joint", 0.0, None, tol, "mm", False, msg)
    delta = [b - a for a, b in zip(centre_a, centre_b)]
    if joint_type == "slider":
        along = sum(d * n for d, n in zip(delta, normal_a))
        delta = [d - along * n for d, n in zip(delta, normal_a)]
    gap = math.sqrt(sum(d * d for d in delta))
    facing = abs(sum(a * b for a, b in zip(normal_a, normal_b)) + 1.0) <= 1e-6
    msg = ""
    if not facing:
        msg = (
            "Joint %r: the selected faces do not face each other after solving."
            % joint_id
        )
    elif gap > tol:
        msg = "Joint %r: the selected faces are %.3f mm apart after solving." % (
            joint_id,
            gap,
        )
    return _check(check_id, "joint", 0.0, round(gap, 6), tol, "mm", not msg, msg)


def _face_in_world(asm, component_id, selector, tol):
    """(centre, outward normal) of the selected face in the current pose; (None, None) if unmeasurable."""
    try:
        link = _component(asm, component_id)
        name = _select_face(link, selector, tol)
        face = link.getLinkedObject(True).Shape.Faces[int(name[len("Face") :]) - 1]
        centre = face.CenterOfMass
        normal = face.normalAt(*face.Surface.parameter(centre))
        return (
            tuple(link.Placement.multVec(centre)),
            tuple(link.Placement.Rotation.multVec(normal)),
        )
    except Exception:  # noqa: BLE001 - an unmeasurable face is a failed check
        return None, None


def _solver_check(code):
    # Same rule as engineering/assembly_engine/verify.solver_check.
    if code == 0:
        return _check("solver_ok", "solver", 0, 0, 0, "", True)
    if code is None:
        return _check(
            "solver_ok", "solver", 0, None, 0, "", False, "The assembly was not solved."
        )
    return _check(
        "solver_ok",
        "solver",
        0,
        code,
        0,
        "",
        False,
        "The assembly solver reported a failure or conflict (code %s); the poses are not reliable."
        % code,
    )


def _solve(doc, asm):
    try:
        code = asm.solve()
    except Exception as exc:  # noqa: BLE001
        raise _Failure(
            "EXECUTION_FAILED",
            "The assembly solver raised an error: %s" % type(exc).__name__,
        )
    doc.recompute()
    return code


def _recompute_check(doc):
    doc.recompute()
    bad = [o.Name for o in doc.Objects if "Invalid" in o.State]
    return _check(
        "recompute_ok",
        "recompute",
        0,
        len(bad),
        0,
        "",
        not bad,
        "Invalid objects: %s" % bad[:5] if bad else "",
    )


def _joint_report(asm, ctx):
    """Measured state of every joint, plus its C14 checks."""
    rows, checks = [], []
    for j in _joints(asm):
        gap, dot = _joint_measure(j)
        jtype = str(j.JointType).lower()
        sel = (
            json.loads(j.CadSelectors)
            if hasattr(j, "CadSelectors") and j.CadSelectors
            else {}
        )
        tol = ctx["linear_tol"]
        jc = _joint_checks(j.Name, jtype, gap, dot, tol)
        # What was asked for, not what was stored: the component ids and face selectors.
        ids = (
            sel.pop("component_a", None) or _reference_link(j.Reference1).Name,
            sel.pop("component_b", None) or _reference_link(j.Reference2).Name,
        )
        fa = _face_in_world(asm, ids[0], sel.get("a"), tol)
        fb = _face_in_world(asm, ids[1], sel.get("b"), tol)
        jc.append(_joint_face_check(j.Name, jtype, *fa, *fb, tol))
        checks.extend(jc)
        rows.append(
            {
                "id": j.Name,
                "type": jtype,
                "component_a": ids[0],
                "component_b": ids[1],
                "selectors": sel,
                "gap_mm": round(gap, 6),
                "axis_dot": round(dot, 9),
                "satisfied": all(c["status"] == "pass" for c in jc),
            }
        )
    return rows, checks


def _component_rows(asm, ctx):
    grounded = _grounded_names(asm)
    rows = []
    for link in _links(asm):
        pos, rot = _pose(link)
        shape = link.Shape
        solid = (not shape.isNull()) and bool(shape.Solids)
        source = getattr(link, "CadSource", "")
        recorded = getattr(link, "CadSourceSha256", "")
        path = os.path.join(ctx["workspace"], "documents", source + ".FCStd")
        changed = (
            bool(recorded) and os.path.isfile(path) and _sha256_file(path) != recorded
        )
        row = {
            "id": link.Name,
            "source_document": source,
            "source_sha256": recorded,
            "source_changed": changed,
            "grounded": link.Name in grounded,
            "placement_stated": bool(getattr(link, "CadPlacementStated", False)),
            "position_mm": pos,
            "rotation_deg": rot,
            "has_solid": solid,
            "volume_mm3": shape.Volume if solid else 0.0,
            "solid_count": len(shape.Solids) if not shape.isNull() else 0,
            "bounding_box_mm": None,
        }
        if solid:
            bb = shape.BoundBox
            row["bounding_box_mm"] = {
                "min": [bb.XMin, bb.YMin, bb.ZMin],
                "max": [bb.XMax, bb.YMax, bb.ZMax],
                "size": [bb.XLength, bb.YLength, bb.ZLength],
            }
        rows.append(row)
    return rows


def _op_create_assembly(App, doc, params, ctx):
    _assembly_modules()
    asm = doc.addObject("Assembly::AssemblyObject", ASSEMBLY_NAME)
    asm.newObject("Assembly::JointGroup", "Joints")
    if params.get("label"):
        asm.Label2 = params["label"]
    checks = [
        _recompute_check(doc),
        _check(
            "assembly_present",
            "assembly",
            1,
            len([o for o in doc.Objects if o.TypeId == "Assembly::AssemblyObject"]),
            0,
            "",
            True,
        ),
        _check(
            "component_count",
            "assembly",
            0,
            len(_links(asm)),
            0,
            "",
            len(_links(asm)) == 0,
        ),
    ]
    return {"validation": _report(checks), "assembly": ASSEMBLY_NAME}


def _op_insert_component(App, doc, params, ctx):
    JointObject = _assembly_modules()
    asm = _assembly(doc)
    cid = params["component_id"]
    if any(link.Name == cid for link in _links(asm)):
        raise _Failure(
            "INVALID_OPERATION",
            "Component id %r is already used." % cid,
            {"component_id": cid},
        )
    path = _part_path(ctx, params["source_document"])
    source = _open_document(App, path)
    if any(o.TypeId == "Assembly::AssemblyObject" for o in source.Objects):
        raise _Failure(
            "INVALID_OPERATION",
            "Nested assemblies are not supported.",
            {"reason": "nested_assembly"},
        )
    root = _component_root(source)
    p = root.Placement
    if p.Base.Length > 1e-9 or abs(p.Rotation.Angle) > 1e-9:
        raise _Failure(
            "INVALID_OPERATION",
            "The part's root object is displaced from its origin; it cannot be linked safely.",
            {"reason": "component_root_displaced"},
        )
    before = len(_links(asm))
    link = asm.newObject("App::Link", cid)
    link.LinkedObject = root
    link.Label = cid
    _set_cad_props(link, params["source_document"], _sha256_file(path), False)
    if params.get("grounded"):
        ground = _joint_group(asm).newObject("App::FeaturePython", "ground_" + cid)
        JointObject.GroundedJoint(ground, link)
    checks = [
        _recompute_check(doc),
        _check(
            "component_count",
            "assembly",
            before + 1,
            len(_links(asm)),
            0,
            "",
            len(_links(asm)) == before + 1,
        ),
        _check(
            "component_linked_%s" % cid,
            "assembly",
            params["source_document"],
            link.getLinkedObject(True).Document.Name and params["source_document"],
            0,
            "",
            link.LinkedObject is not None,
        ),
    ]
    if params.get("grounded"):
        checks.append(
            _check(
                "component_grounded_%s" % cid,
                "assembly",
                True,
                cid in _grounded_names(asm),
                0,
                "",
                cid in _grounded_names(asm),
            )
        )
    data = {"validation": _report(checks), "component_id": cid}
    if link.Shape.isNull() or not link.Shape.Solids:
        ctx["warnings"].append(
            {
                "code": "COMPONENT_HAS_NO_SOLID",
                "message": "Component %r has no solid; it is skipped by the interference check."
                % cid,
            }
        )
    return data


def _op_place_component(App, doc, params, ctx):
    asm = _assembly(doc)
    cid = params["component_id"]
    link = _component(asm, cid)
    grounded = _grounded_names(asm)
    jointed = [
        j
        for j in _joints(asm)
        if cid
        in (_reference_link(j.Reference1).Name, _reference_link(j.Reference2).Name)
    ]
    if jointed and cid not in grounded:
        raise _Failure(
            "INVALID_OPERATION",
            "A component with joints is positioned by the solver; its pose cannot be set.",
            {"component_id": cid, "joints": [j.Name for j in jointed]},
        )
    pos = params["position"]
    link.Placement = App.Placement(
        App.Vector(pos["x"], pos["y"], pos["z"]), _rotation(params["rotation"])
    )
    link.CadPlacementStated = True
    code = _solve(doc, asm) if jointed else None
    mpos, _ = _pose(link)
    want = [pos["x"], pos["y"], pos["z"]]
    dist = sum((a - b) ** 2 for a, b in zip(mpos, want)) ** 0.5
    turned = (_rotation(params["rotation"]).inverted() * link.Placement.Rotation).Angle
    import math

    checks = [
        _recompute_check(doc),
        _check(
            "component_placed_%s" % cid,
            "placement",
            want,
            [round(v, 6) for v in mpos],
            ctx["linear_tol"],
            "mm",
            dist <= ctx["linear_tol"],
        ),
        _check(
            "component_rotated_%s" % cid,
            "placement",
            0.0,
            round(math.degrees(turned), 6),
            ASSEMBLY_ANGULAR_TOL_DEG,
            "deg",
            math.degrees(turned) <= ASSEMBLY_ANGULAR_TOL_DEG,
        ),
    ]
    if jointed:
        checks.append(_solver_check(code))
        rows, jc = _joint_report(asm, ctx)
        checks.extend(jc)
    return {"validation": _report(checks), "component_id": cid}


def _op_add_joint(App, doc, params, ctx):
    JointObject = _assembly_modules()
    asm = _assembly(doc)
    jid = params["joint_id"]
    if any(j.Name == jid for j in _joints(asm)):
        raise _Failure(
            "INVALID_OPERATION", "Joint id %r is already used." % jid, {"joint_id": jid}
        )
    link_a = _component(asm, params["component_a"])
    link_b = _component(asm, params["component_b"])
    face_a = _select_face(link_a, params["reference_a"], ctx["linear_tol"])
    face_b = _select_face(link_b, params["reference_b"], ctx["linear_tol"])
    before = len(_joints(asm))
    joint = _joint_group(asm).newObject("App::FeaturePython", jid)
    JointObject.Joint(joint, JointObject.JointTypes.index(_JOINT_NAMES[params["type"]]))
    joint.addProperty("App::PropertyString", "CadSelectors", "CadStudio", "")
    joint.CadSelectors = json.dumps(
        {
            "a": params["reference_a"],
            "b": params["reference_b"],
            "component_a": params["component_a"],
            "component_b": params["component_b"],
        }
    )
    joint.Reference1 = _joint_reference(App, asm, link_a, face_a)
    joint.Reference2 = _joint_reference(App, asm, link_b, face_b)
    refs_ok = _reference_ok(joint.Reference1) and _reference_ok(joint.Reference2)
    if not refs_ok:  # never keep a joint that FreeCAD would silently ignore
        raise _Failure(
            "INVALID_PARAMETERS", "A joint reference is empty.", {"joint_id": jid}
        )
    joint.Placement1 = joint.Proxy.findPlacement(joint, joint.Reference1, 0)
    joint.Placement2 = joint.Proxy.findPlacement(joint, joint.Reference2, 1)
    code = _solve(doc, asm)
    rows, jc = _joint_report(asm, ctx)
    checks = [
        _recompute_check(doc),
        _check(
            "joint_count",
            "assembly",
            before + 1,
            len(_joints(asm)),
            0,
            "",
            len(_joints(asm)) == before + 1,
        ),
        _check("joint_references_set_%s" % jid, "joint", True, refs_ok, 0, "", refs_ok),
        _solver_check(code),
        *jc,
    ]
    return {
        "validation": _report(checks),
        "joint_id": jid,
        "solver": {"code": code},
        "joints": rows,
    }


def _op_inspect_assembly(App, doc, params, ctx):
    asm = _assembly(doc)
    code = _solve(doc, asm)  # re-solved in memory only; the file is not written
    components = _component_rows(asm, ctx)
    joints, jc = _joint_report(asm, ctx)
    checks = [_recompute_check(doc), _solver_check(code), *jc]
    for row in components:
        if row["grounded"] and not row["placement_stated"]:
            checks.append(
                _check(
                    "grounded_placed_%s" % row["id"],
                    "placement",
                    True,
                    False,
                    0,
                    "",
                    False,
                    "Component %r is grounded but no placement was ever stated."
                    % row["id"],
                )
            )
        if row["source_changed"]:
            ctx["warnings"].append(
                {
                    "code": "SOURCE_CHANGED",
                    "message": "The part document of %r changed after it was inserted."
                    % row["id"],
                }
            )
        if not row["has_solid"]:
            ctx["warnings"].append(
                {
                    "code": "COMPONENT_HAS_NO_SOLID",
                    "message": "Component %r has no solid." % row["id"],
                }
            )
    in_joint = {j["component_a"] for j in joints} | {j["component_b"] for j in joints}
    for row in components:
        if not row["grounded"] and row["id"] not in in_joint:
            ctx["warnings"].append(
                {
                    "code": "COMPONENT_UNCONSTRAINED",
                    "message": "Component %r has no joint; it is free." % row["id"],
                }
            )
    return {
        "assembly": {
            "id": asm.Name,
            "component_count": len(components),
            "joint_count": len(joints),
        },
        "components": components,
        "joints": joints,
        "solver": {"code": code, "ok": code == 0},
        "validation": _report(checks),
    }


def _op_check_interference(App, doc, params, ctx):
    asm = _assembly(doc)
    tol = ctx["linear_tol"]
    solids, not_checked = [], []
    for link in _links(asm):
        shape = link.Shape
        if shape.isNull() or not shape.Solids:
            not_checked.append(
                {"id": link.Name, "reason": "the component has no solid"}
            )
        else:
            solids.append((link.Name, shape))
    pairs, skipped = [], []
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            (na, sa), (nb, sb) = solids[i], solids[j]
            a, b = sa.BoundBox, sb.BoundBox
            overlap = [
                min(a.XMax, b.XMax) - max(a.XMin, b.XMin),
                min(a.YMax, b.YMax) - max(a.YMin, b.YMin),
                min(a.ZMax, b.ZMax) - max(a.ZMin, b.ZMin),
            ]
            if min(overlap) <= tol:
                skipped.append(
                    {"a": na, "b": nb, "reason": "bounding boxes do not overlap"}
                )
                continue
            try:
                common = sa.common(sb)
                volume = common.Volume if not common.isNull() else 0.0
            except Exception:  # noqa: BLE001
                not_checked.append(
                    {
                        "id": "%s|%s" % (na, nb),
                        "reason": "the boolean intersection failed",
                    }
                )
                continue
            pairs.append(
                {
                    "a": na,
                    "b": nb,
                    "common_volume_mm3": volume,
                    "volume_a_mm3": sa.Volume,
                    "volume_b_mm3": sb.Volume,
                    "bbox_overlap_mm": [round(v, 6) for v in overlap],
                }
            )
    return {
        "pairs": pairs,
        "skipped_pairs": skipped,
        "not_checked": not_checked,
        "checked_pairs": len(pairs),
        "exact": True,
        "components": [n for n, _ in solids],
    }


# ----------------------------------------------------------- drawings (F24)
#
# Runs inside FreeCAD. Spike facts (ADR D-035, FreeCAD 1.1.4 headless): TechDraw views, DistanceX,
# DistanceY and Diameter dimensions recompute without a GUI, but TechDrawGui does not load, so there
# is no TechDraw PDF or SVG export: the app writes both from the data ``export_drawing`` returns.
# * A view honours ``Scale`` only with ``ScaleType = "Custom"``; its geometry is then scaled.
# * View geometry (edges and vertices) has Y pointing down; this section converts to Y up.
# * ``getRawValue()`` of a dimension is the true model value, not the scaled drawn length.
# The drawing document holds a snapshot ``Source`` of the part's shape (the part file is never
# modified); its name and sha256 are stored in ``doc.Meta``. Views and dimensions are also recorded
# in ``doc.Meta`` as JSON so the app-owned drawing model can be rebuilt on export. A ``position``
# dimension exists only in that model (TechDraw cannot dimension a circle center headless); length
# and diameter dimensions are real TechDraw objects whose values are read back.

DRAWING_PAGE = "Page"
DRAWING_SOURCE = "Source"
# direction -> (vector toward the viewer, view X axis). View Y = direction x X (right handed), checked by the F24 tests.
_VIEW_BASIS = {
    "top": ((0, 0, 1), (1, 0, 0)),
    "front": ((0, -1, 0), (1, 0, 0)),
    "right": ((1, 0, 0), (0, 1, 0)),
    "left": ((-1, 0, 0), (0, -1, 0)),
    "isometric": ((1, -1, 1), (1, 1, 0)),
}
_CIRCLE_MATCH_MM = 0.05
_SCALE_MEASURED_REL_TOL = 1e-3


def _techdraw():
    try:
        import TechDraw  # noqa: F401
        import Part  # noqa: F401
    except Exception:
        raise _Failure(
            "CAPABILITY_UNSUPPORTED",
            "The TechDraw workbench is not available.",
            {"reason": "techdraw_missing"},
        )
    return TechDraw


def _meta_get(doc, key, default=None):
    value = dict(getattr(doc, "Meta", {}) or {}).get(key)
    return default if value is None else value


def _meta_set(doc, **values):
    meta = dict(getattr(doc, "Meta", {}) or {})
    meta.update({k: v for k, v in values.items()})
    doc.Meta = meta


def _meta_json(doc, key):
    import json

    raw = _meta_get(doc, key)
    return json.loads(raw) if raw else []


def _meta_put_json(doc, key, value):
    import json

    _meta_set(doc, **{key: json.dumps(value, sort_keys=True)})


def _drawing_parts(doc):
    page = doc.getObject(DRAWING_PAGE)
    source = doc.getObject(DRAWING_SOURCE)
    if page is None or source is None or _meta_get(doc, "cadstudio_drawing") != "1":
        raise _Failure(
            "INVALID_OPERATION",
            "The document is not a drawing made by this application.",
        )
    return page, source


# The sheet template of the FreeCAD document (D-066). FreeCAD's own templates carry sample values, a drawn
# first-angle symbol, or no title block at all, so the app makes its own: the same cells as the PDF and SVG
# (copies of engineering/drawing_engine: FIELD_LABELS, TB_COLUMNS, TB_ROWS, FOOTER; a test keeps them equal).
_TEMPLATE_NAME = "cadstudio_sheet.svg"
_SHEET_MM = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}
_TITLE_CELLS = (
    ("title", "Title"),
    ("drawing_number", "Drawing no"),
    ("revision", "Revision"),
    ("legal_owner", "Owner"),
    ("creator", "Created by"),
    ("document_type", "Document"),
    ("approved_by", "Approved by"),
    ("date_of_issue", "Date"),
    ("scale", "Scale"),
    ("sheet", "Sheet"),
    ("projection", "Projection"),
    ("standard", "Standard"),
    ("units", "Units"),
    ("general_tolerance", "General tol"),
    ("material", "Material"),
    ("source_part", "Source part"),
    ("source_revision", "Source rev"),
    ("source_sha256_short", "SHA-256"),
)
_TITLE_FOOTER = "Generated by Agentic CAD Studio. Check before release."
_LABEL_MM = 18.0  # room for the label in front of its value


def _sheet_template(sheet):
    """The SVG template of ``sheet``: frame, title block cells and labels. Every value is empty."""
    w, h = _SHEET_MM[sheet]
    style = 'fill="none" stroke="#000"'
    font = 'font-family="Helvetica, Arial, sans-serif"'
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" version="1.1"'
        ' xmlns:freecad="https://www.freecad.org/wiki/index.php?title=Svg_Namespace"'
        ' width="%gmm" height="%gmm" viewBox="0 0 %g %g">' % (w, h, w, h),
        '<rect x="10" y="10" width="%g" height="%g" %s stroke-width="0.5"/>'
        % (w - 20, h - 20, style),
        '<path d="M 10,%g H %g" %s stroke-width="0.35"/>' % (h - 30, w - 10, style),
    ]
    for index, (name, label) in enumerate(_TITLE_CELLS):
        x = 13.0 + (index // 5) * (w - 26.0) / 4
        y = h - 27.0 + (index % 5) * 3.4
        out.append(
            '<text x="%g" y="%g" font-size="2.5" %s><tspan>%s:</tspan></text>'
            % (x, y, font, label)
        )
        out.append(
            '<text freecad:editable="%s" x="%g" y="%g" font-size="2.5" %s><tspan></tspan></text>'
            % (name, x + _LABEL_MM, y, font)
        )
    out.append(
        '<text x="%g" y="%g" font-size="2.2" text-anchor="end" %s><tspan>%s</tspan></text>'
        % (w - 13, h - 11.5, font, _TITLE_FOOTER)
    )
    return "\n".join([*out, "</svg>"]) + "\n"


def _title_values(doc, fields):
    """The text of every cell. What the person did not give stays empty or says so; nothing is made up."""
    scale = float(_meta_get(doc, "cadstudio_scale"))
    values = {
        "title": _meta_get(doc, "cadstudio_title", ""),
        "scale": "%g:1" % scale if scale >= 1 else "1:%g" % (1 / scale),
        "sheet": "1/1",
        "projection": _PROJECTION_TEXT[_meta_get(doc, "cadstudio_projection")],
        "standard": _meta_get(doc, "cadstudio_standard"),
        "units": "mm",
        "general_tolerance": "Not specified",
        "material": "Not specified",
        "source_part": _meta_get(doc, "cadstudio_source_document"),
        "source_sha256_short": _meta_get(doc, "cadstudio_source_sha256")[:12],
    }
    values.update({k: v.strip() for k, v in fields.items() if v.strip()})
    return {name: values.get(name, "") for name, _ in _TITLE_CELLS}


_PROJECTION_TEXT = {
    "first_angle": "FIRST ANGLE PROJECTION",
    "third_angle": "THIRD ANGLE PROJECTION",
}


def _add_template(doc, page, sheet):
    """Give the page the app's template. FreeCAD copies the file into the document and keeps its name only,
    so it is written in this run's folder and named without a path."""
    folder = os.path.dirname(os.path.abspath(os.environ["CADSTUDIO_REQUEST_FILE"]))
    with open(os.path.join(folder, _TEMPLATE_NAME), "w", encoding="utf-8") as f:
        f.write(_sheet_template(sheet))
    template = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
    before = os.getcwd()
    os.chdir(folder)
    try:
        template.Template = _TEMPLATE_NAME
    finally:
        os.chdir(before)
    page.Template = template


def _fill_template(doc, fields):
    """Write the title block into the template and read it back; a difference is a failure, never a warning."""
    page = doc.getObject(DRAWING_PAGE)
    wanted = _title_values(doc, fields)
    page.Template.EditableTexts = wanted
    if dict(page.Template.EditableTexts) != wanted:
        raise _Failure(
            "EXECUTION_FAILED",
            "FreeCAD did not keep the title block of the drawing.",
            {"reason": "native_title_block"},
        )


def _basis(direction):
    import FreeCAD as App

    d, x = _VIEW_BASIS[direction]
    dv, xv = App.Vector(*d), App.Vector(*x)
    dv.normalize()
    xv.normalize()
    yv = dv.cross(xv)
    yv.normalize()
    return dv, xv, yv


def _project(direction, vec):
    """View coordinates (mm, Y up, unscaled, origin at the model origin) of a model point."""
    _, xv, yv = _basis(direction)
    return (vec.dot(xv), vec.dot(yv))


def _model_view_bounds(shape, direction):
    """Projected bounding box of the shape's bounding box in view coordinates: (xmin, ymin, xmax, ymax)."""
    import FreeCAD as App

    b = shape.BoundBox
    pts = [
        _project(direction, App.Vector(x, y, z))
        for x in (b.XMin, b.XMax)
        for y in (b.YMin, b.YMax)
        for z in (b.ZMin, b.ZMax)
    ]
    return (
        min(p[0] for p in pts),
        min(p[1] for p in pts),
        max(p[0] for p in pts),
        max(p[1] for p in pts),
    )


def _hidden_polylines(view, scale, geom):
    """Hidden edges of a TechDraw view in the frame of ``geom`` (unscaled view units, Y up, centered).

    Same transform as ``_view_geometry``; the visible-edge center is subtracted so the hidden lines
    line up with the drawn views. Returns polylines (possibly empty).
    """
    cx, cy = geom.get("center", (0.0, 0.0))
    out = []
    for edge in view.getHiddenEdges():
        pts = edge.discretize(Deflection=0.02)
        out.append([(p.x / scale - cx, -p.y / scale - cy) for p in pts])
    return out


def _view_geometry(view, scale):
    """Visible edges of a TechDraw view as polylines in unscaled view units, Y up, centered on their bounds.

    Returns ``{"edges", "bounds", "circles", "measured_width", "raw_edges"}``; ``circles`` are
    ``(edge_index, cx, cy, r)`` in the same units. ``measured_width`` is the drawn width divided by
    the scale, i.e. the model width the view really shows.
    """
    raw = view.getVisibleEdges()
    polylines, circles = [], []
    for k, edge in enumerate(raw):
        pts = edge.discretize(Deflection=0.02)
        polylines.append([(p.x / scale, -p.y / scale) for p in pts])
        if type(edge.Curve).__name__ == "Circle" and edge.isClosed():
            c = edge.Curve.Center
            circles.append((k, c.x / scale, -c.y / scale, edge.Curve.Radius / scale))
    xs = [p[0] for poly in polylines for p in poly]
    ys = [p[1] for poly in polylines for p in poly]
    if not xs:
        return {
            "edges": [],
            "bounds": (0.0, 0.0, 0.0, 0.0),
            "circles": [],
            "measured_width": 0.0,
            "measured_height": 0.0,
            "raw_edges": raw,
        }
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    shifted = [[(x - cx, y - cy) for x, y in poly] for poly in polylines]
    circles = [(k, x - cx, y - cy, r) for k, x, y, r in circles]
    b = (min(xs) - cx, min(ys) - cy, max(xs) - cx, max(ys) - cy)
    return {
        "edges": shifted,
        "bounds": b,
        "circles": circles,
        "raw_edges": raw,
        "center": (cx, cy),
        "measured_width": max(xs) - min(xs),
        "measured_height": max(ys) - min(ys),
    }


def _detail_geometry(view):
    """Edges of a ``DrawViewDetail`` in part mm, Y up, with the anchor at the origin.

    TechDraw closes the view with its own arcs at 1.01 x ``Radius``. They are a border, not part geometry,
    and are left out; the app draws the border.
    """
    scale, radius = float(view.Scale), float(view.Radius)
    edges = []
    for edge in view.getVisibleEdges():
        curve = edge.Curve
        if (
            type(curve).__name__ == "Circle"
            and math.hypot(curve.Center.x, curve.Center.y) <= 1e-4 * scale
            and abs(curve.Radius / scale - 1.01 * radius) <= 1e-4 * radius
        ):
            continue
        pts = edge.discretize(Deflection=0.02)
        edges.append([(p.x / scale, -p.y / scale) for p in pts])
    return {"edges": edges, "bounds": (-radius, -radius, radius, radius)}


def _round_edges(edges):
    return [[(round(x, 4), round(y, 4)) for x, y in poly] for poly in edges]


def _view_object(doc, view_id):
    view = doc.getObject("view_" + view_id)
    if view is None:
        raise _Failure(
            "NOT_FOUND",
            "View %r is not in the drawing." % view_id,
            {"view_id": view_id},
        )
    return view


def _view_record(doc, view_id):
    for rec in _meta_json(doc, "cadstudio_views"):
        if rec["id"] == view_id:
            return rec
    raise _Failure(
        "NOT_FOUND", "View %r is not in the drawing." % view_id, {"view_id": view_id}
    )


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
    box = shape.BoundBox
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


def _op_create_drawing(App, doc, params, ctx):
    _techdraw()
    if params["scale"] == "auto":
        raise _Failure(
            "INVALID_PARAMETERS",
            "Scale 'auto' must be resolved by the adapter before the runtime runs.",
            {"parameter": "scale"},
        )
    scale = float(params["scale"])
    path = _part_path(ctx, params["source_document"])
    sha = _sha256_file(path)
    part = _open_document(App, path)
    try:
        root = _component_root(part)
        shape = root.Shape.copy()
    finally:
        try:
            _close_document(App, part.Name)
        except Exception:
            pass
    if shape.isNull() or not shape.Solids:
        raise _Failure(
            "INVALID_OPERATION",
            "The part has no solid to draw.",
            {"reason": "no_solid"},
        )
    source = doc.addObject("Part::Feature", DRAWING_SOURCE)
    source.Shape = shape
    source.Label = params["source_document"]
    page = doc.addObject("TechDraw::DrawPage", DRAWING_PAGE)
    _add_template(doc, page, params["sheet"])
    page.Scale = scale
    page.ProjectionType = (
        "First angle" if params["projection"] == "first_angle" else "Third angle"
    )
    _meta_set(
        doc,
        cadstudio_drawing="1",
        cadstudio_source_document=params["source_document"],
        cadstudio_source_sha256=sha,
        cadstudio_sheet=params["sheet"],
        cadstudio_standard=params["standard"],
        cadstudio_projection=params["projection"],
        cadstudio_scale=repr(scale),
        cadstudio_title=params.get("title") or params["source_document"],
    )
    if params.get("hole_limit"):
        _meta_set(doc, cadstudio_hole_limit=str(int(params["hole_limit"])))
    if params.get("layout_rules"):
        _meta_set(doc, cadstudio_layout_rules=str(int(params["layout_rules"])))
    _meta_put_json(doc, "cadstudio_views", [])
    _meta_put_json(doc, "cadstudio_dimensions", [])
    _fill_template(doc, {})
    checks = [
        _recompute_check(doc),
        _check(
            "drawing_present",
            "drawing",
            1,
            len([o for o in doc.Objects if o.TypeId == "TechDraw::DrawPage"]),
            0,
            "",
            page is not None,
        ),
        _check("source_linked", "drawing", sha, _sha256_file(path), 0, "", True),
        _check(
            "source_solid_count",
            "drawing",
            1,
            len(shape.Solids),
            0,
            "",
            len(shape.Solids) >= 1,
        ),
    ]
    return {
        "validation": _report(checks),
        "drawing": {
            "sheet": params["sheet"],
            "standard": params["standard"],
            "scale": scale,
            "source_document": params["source_document"],
            "source_sha256": sha,
        },
    }


# Copies of the app's notes strip (engineering/drawing_engine/models.py); a test keeps them equal.
_SHEET_HEIGHT_MM = {"A4": 210.0, "A3": 297.0, "A2": 420.0, "A1": 594.0, "A0": 841.0}
_CAPTION_MM = 6.0
_MAX_NOTES = 10


def _notes_floor(sheet, count):
    """Lower edge, in sheet mm, of the strip kept for ``count`` notes; the frame's top without notes."""
    top = _SHEET_HEIGHT_MM[sheet] - 10.0
    return top - (9.0 + (count - 1) * 4.0 + 2.0) if count > 0 else top


def _view_top(doc, rec):
    """Upper edge in sheet mm of a view with its caption."""
    view = _view_object(doc, rec["id"])
    if rec.get("kind") == "detail":
        half = float(view.Radius) * float(view.Scale)
    else:
        scale = float(view.Scale)
        half = _view_geometry(view, scale)["bounds"][3] * scale
    return rec["y"] + half + _CAPTION_MM


def _require_notes_clear(doc, count):
    """Refuse when a view, with its caption, reaches into the strip kept for ``count`` notes."""
    if count == 0:
        return
    floor = _notes_floor(_meta_get(doc, "cadstudio_sheet"), count)
    blocked = [
        rec["id"]
        for rec in _meta_json(doc, "cadstudio_views")
        if _view_top(doc, rec) > floor + 0.001  # the layout rounds centers to 0.001 mm
    ]
    if blocked:
        raise _Failure(
            "INVALID_OPERATION",
            "The notes need the top of the sheet; move these views down: %s."
            % ", ".join(blocked),
            {"reason": "note_overlaps_view", "views": blocked},
        )


def _notes(doc):
    return json.loads(_meta_get(doc, "cadstudio_notes", "[]"))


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


def _op_add_view(App, doc, params, ctx):
    _techdraw()
    page, source = _drawing_parts(doc)
    scale = float(_meta_get(doc, "cadstudio_scale"))
    vid, direction = params["view_id"], params["direction"]
    if doc.getObject("view_" + vid) is not None:
        raise _Failure(
            "INVALID_OPERATION", "View id %r is already used." % vid, {"view_id": vid}
        )
    d, x = _VIEW_BASIS[direction]
    view = doc.addObject("TechDraw::DrawViewPart", "view_" + vid)
    page.addView(view)
    view.Source = [source]
    view.Direction = App.Vector(*d)
    view.XDirection = App.Vector(*x)
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X = params["position"]["x"]
    view.Y = params["position"]["y"]
    view.Label = vid
    view.HardHidden = bool(params["show_hidden"])
    doc.recompute()
    geom = _view_geometry(view, scale)
    views = _meta_json(doc, "cadstudio_views")
    views.append(
        {
            "id": vid,
            "direction": direction,
            "x": params["position"]["x"],
            "y": params["position"]["y"],
            "show_hidden": bool(params["show_hidden"]),
        }
    )
    _meta_put_json(doc, "cadstudio_views", views)
    _require_notes_clear(doc, len(_notes(doc)))
    checks = [
        _recompute_check(doc),
        _check(
            "view_%s_scale" % vid,
            "scale",
            scale,
            float(view.Scale),
            1e-6,
            "",
            abs(float(view.Scale) - scale) <= 1e-6,
        ),
        _check(
            "view_%s_visible_edges" % vid,
            "edges",
            ">0",
            len(geom["edges"]),
            None,
            "",
            len(geom["edges"]) > 0,
        ),
    ]
    if direction != "isometric" and geom["edges"]:
        mx0, my0, mx1, my1 = _model_view_bounds(source.Shape, direction)
        expected_w = mx1 - mx0
        rel = (
            abs(geom["measured_width"] - expected_w) / expected_w if expected_w else 1.0
        )
        checks.append(
            _check(
                "view_%s_scale_measured" % vid,
                "scale",
                round(expected_w * scale, 6),
                round(geom["measured_width"] * scale, 6),
                _SCALE_MEASURED_REL_TOL,
                "mm",
                rel <= _SCALE_MEASURED_REL_TOL,
                ""
                if rel <= _SCALE_MEASURED_REL_TOL
                else "The drawn width does not match the model width at the sheet scale.",
            )
        )
    return {
        "validation": _report(checks),
        "view": {
            "id": vid,
            "direction": direction,
            "edge_count": len(geom["edges"]),
            "bounds": [round(v, 4) for v in geom["bounds"]],
        },
    }


# ---- section views (F33 stage b, ADR D-047 addendum 1)
# Normal axis of the cut -> the view direction that looks straight at it.
_SECTION_DIRECTION = {"x": "right", "y": "front", "z": "top"}


def _source_hole(source, hole_index):
    holes = _measure_holes(source.Shape)
    if hole_index >= len(holes):
        raise _Failure(
            "INVALID_PARAMETERS",
            "The part has %d holes; hole_index %d does not exist."
            % (len(holes), hole_index),
            {"holes": len(holes), "hole_index": hole_index},
        )
    return holes[hole_index]


def _section_plane(source, hole_index, axis):
    """``(normal toward the viewer, point on the plane)``: the plane through the hole's measured axis."""
    import FreeCAD as App

    hole = _source_hole(source, hole_index)
    normal, _, _ = _basis(_SECTION_DIRECTION[axis])
    if abs(normal.dot(App.Vector(*hole["axis"]))) > 1e-6:
        raise _Failure(
            "INVALID_PARAMETERS",
            "The cut normal must be perpendicular to the hole axis.",
            {"reason": "cut_not_along_hole", "hole_index": hole_index, "axis": axis},
        )
    return normal, App.Vector(*hole["center_mm"])


def _kept_half_center(shape, direction, normal, origin):
    """Projected center of the half behind the plane, which TechDraw centers a section view on; with its size."""
    import FreeCAD as App
    import Part

    size = 4.0 * (
        shape.BoundBox.DiagonalLength + (origin - shape.BoundBox.Center).Length
    )
    block = Part.makeBox(size, size, size, App.Vector(-size / 2, -size / 2, 0))
    block.Placement = App.Placement(
        origin, App.Rotation(App.Vector(0, 0, 1), normal * -1.0)
    )
    x0, y0, x1, y1 = _model_view_bounds(shape.common(block), direction)
    return (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0


def _cell_points(polylines):
    """One interior point per cell between the edges. Copy of ``regions.cell_points`` (equal by test):

    this file cannot import the app package.
    """
    segments = []
    for poly in polylines:
        for a, b in zip(poly, poly[1:]):
            if math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-9:
                segments.append((a, b) if a[1] <= b[1] else (b, a))
    levels = sorted({p[1] for s in segments for p in s})
    out = []
    for v0, v1 in zip(levels, levels[1:]):
        ends = []
        for (au, av), (bu, bv) in segments:
            if av <= v0 and bv >= v1:
                slope = (bu - au) / (bv - av)
                ends.append((au + slope * (v0 - av), au + slope * (v1 - av)))
        ends.sort(key=lambda e: e[0] + e[1])
        for a, b in zip(ends, ends[1:]):
            left, right = (a[0] + a[1]) / 2, (b[0] + b[1]) / 2
            if right - left > 1e-3 and v1 - v0 > 1e-3:
                out.append(((left + right) / 2, (v0 + v1) / 2))
    return out


def _wire_loop(wire, to_view, ccw):
    """A closed wire as view points without the repeated last point, turned counter-clockwise or clockwise."""
    pts = []
    for edge in wire.OrderedEdges:
        run = [to_view(p) for p in edge.discretize(Deflection=0.02)]
        if pts and math.dist(pts[-1], run[0]) > math.dist(pts[-1], run[-1]):
            run.reverse()
        elif not pts and len(wire.OrderedEdges) > 1:
            nxt = wire.OrderedEdges[1]
            ends = [to_view(v.Point) for v in nxt.Vertexes]
            if min(math.dist(run[0], e) for e in ends) < min(
                math.dist(run[-1], e) for e in ends
            ):
                run.reverse()
        pts.extend(run if not pts else run[1:])
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-6:
        pts.pop()
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    if (area > 0) != ccw:
        pts.reverse()
    return [(round(x, 4), round(y, 4)) for x, y in pts]


def _section_data(doc, view, rec, source, geom):
    """Cut data of a saved section view.

    Expected area and hatch: a ``Part`` slice of the solid. Material points: ``isInside`` at one point in
    each cell between TechDraw's own edges. The app compares the slice with the area those edges enclose.
    """
    import FreeCAD as App
    import Part

    shape, direction = source.Shape, rec["direction"]
    normal, origin = _section_plane(source, rec["hole_index"], rec["axis"])
    # The plane TechDraw really used, read from the saved view.
    drawn_n, drawn_o = App.Vector(view.SectionNormal), view.SectionOrigin
    if (drawn_n - normal).Length > 1e-6 or abs((drawn_o - origin).dot(normal)) > 1e-4:
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Section %r is not cut through its hole." % rec["id"],
            {"reason": "section_plane_moved", "view_id": rec["id"]},
        )
    _, xv, yv = _basis(direction)
    cx, cy, _, _ = _kept_half_center(shape, direction, normal, origin)
    depth = origin.dot(normal)

    def to_view(p):
        return (p.dot(xv) - cx, p.dot(yv) - cy)

    faces = []
    wires = shape.slice(normal, depth)
    if wires:
        faces = Part.makeFace(wires, "Part::FaceMakerBullseye").Faces
    if not faces:
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "The cut plane of section %r meets no material." % rec["id"],
            {"reason": "empty_cut", "view_id": rec["id"]},
        )
    hatch = []
    for face in faces:
        outer = face.OuterWire
        hatch.append(_wire_loop(outer, to_view, True))
        hatch.extend(
            _wire_loop(w, to_view, False) for w in face.Wires if not w.isSame(outer)
        )
    points = [
        (round(u, 4), round(v, 4))
        for u, v in _cell_points(_round_edges(geom["edges"]))
        if shape.isInside(xv * (u + cx) + yv * (v + cy) + normal * depth, 1e-6, False)
    ]
    base = _view_record(doc, rec["base_view"])
    bdir = base["direction"]
    bx0, by0, bx1, by1 = _model_view_bounds(shape, bdir)
    px, py = _project(bdir, origin)
    px, py = px - (bx0 + bx1) / 2, py - (by0 + by1) / 2
    ax, ay = _project(bdir, normal * -1.0)
    hw, hh = (bx1 - bx0) / 2, (by1 - by0) / 2
    ends = ((-hw, py), (hw, py)) if abs(ay) > abs(ax) else ((px, -hh), (px, hh))
    return {
        "kind": "section",
        "label": rec["label"],
        "base_view": rec["base_view"],
        "cut_line": {
            "p1": tuple(round(c, 4) for c in ends[0]),
            "p2": tuple(round(c, 4) for c in ends[1]),
            "label": rec["label"],
            "arrows": (round(ax, 6) + 0.0, round(ay, 6) + 0.0),
        },
        "hatch": hatch,
        "expected_cut_area_mm2": sum(f.Area for f in faces),
        "cut_material_points": points,
    }


def _op_add_section_view(App, doc, params, ctx):
    _techdraw()
    page, source = _drawing_parts(doc)
    scale = float(_meta_get(doc, "cadstudio_scale"))
    vid, label = params["view_id"], params["label"]
    views = _meta_json(doc, "cadstudio_views")
    if doc.getObject("view_" + vid) is not None:
        raise _Failure(
            "INVALID_OPERATION", "View id %r is already used." % vid, {"view_id": vid}
        )
    if any(v.get("label") == label for v in views):
        raise _Failure(
            "INVALID_OPERATION",
            "Section label %r is already used." % label,
            {"reason": "label_used", "label": label},
        )
    base, base_rec = (
        _view_object(doc, params["base_view"]),
        _view_record(doc, params["base_view"]),
    )
    hole_index, axis = params["cut"]["hole_index"], params["cut"]["axis"]
    normal, origin = _section_plane(source, hole_index, axis)
    base_normal, _, _ = _basis(base_rec["direction"])
    if (
        base_rec.get("kind") in ("section", "detail")
        or base_rec["direction"] == "isometric"
        or abs(base_normal.dot(normal)) > 1e-6
    ):
        raise _Failure(
            "INVALID_PARAMETERS",
            "The base view must be a plain view that shows the cut plane edge-on.",
            {"reason": "base_view_not_edge_on", "base_view": params["base_view"]},
        )
    direction = _SECTION_DIRECTION[axis]
    _, xv, _ = _basis(direction)
    view = doc.addObject("TechDraw::DrawViewSection", "view_" + vid)
    page.addView(view)
    view.BaseView = base
    view.Source = [source]
    view.SectionNormal = normal
    view.SectionOrigin = origin
    view.Direction = normal
    view.XDirection = xv
    view.SectionDirection = "Aligned"
    view.SectionSymbol = label
    view.ScaleType = "Custom"
    view.Scale = scale
    view.X = params["position"]["x"]
    view.Y = params["position"]["y"]
    view.Label = vid
    doc.recompute()
    geom = _view_geometry(view, scale)
    rec = {
        "id": vid,
        "kind": "section",
        "direction": direction,
        "x": params["position"]["x"],
        "y": params["position"]["y"],
        "show_hidden": False,
        "base_view": params["base_view"],
        "label": label,
        "hole_index": hole_index,
        "axis": axis,
    }
    views.append(rec)
    _meta_put_json(doc, "cadstudio_views", views)
    _require_notes_clear(doc, len(_notes(doc)))
    data = _section_data(doc, view, rec, source, geom)
    _, _, half_w, half_h = _kept_half_center(source.Shape, direction, normal, origin)
    expected = (round(half_w * scale, 4), round(half_h * scale, 4))
    measured = (
        round(geom["measured_width"] * scale, 4),
        round(geom["measured_height"] * scale, 4),
    )
    same = all(
        abs(e - m) <= max(_SCALE_MEASURED_REL_TOL * e, 1e-3)
        for e, m in zip(expected, measured)
    )
    count = len(geom["edges"])
    checks = [
        _recompute_check(doc),
        _check(
            "view_%s_scale" % vid,
            "scale",
            scale,
            float(view.Scale),
            1e-6,
            "",
            abs(float(view.Scale) - scale) <= 1e-6,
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
        _check(
            "view_%s_scale_measured" % vid,
            "scale",
            expected,
            measured,
            _SCALE_MEASURED_REL_TOL,
            "mm",
            same,
            "" if same else "The section does not show the half behind the cut plane.",
        ),
    ]
    return {
        "validation": _report(checks),
        "view": {
            "id": vid,
            "kind": "section",
            "direction": direction,
            "label": label,
            "base_view": params["base_view"],
            "edge_count": count,
            "bounds": [round(v, 4) for v in geom["bounds"]],
            "cut_area_mm2": round(data["expected_cut_area_mm2"], 6),
        },
    }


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
        dim = doc.addObject("TechDraw::DrawViewDimension", "dim_" + did)
        if kind == "length":
            verts = view.getVisibleVertexes()
            if len(verts) < 2:
                raise _Failure(
                    "INVALID_OPERATION",
                    "View %r has too few vertices to dimension." % vid,
                    {"view_id": vid},
                )
            sel = 0 if params["axis"] == "x" else 1
            pts = [(k, (q.x, q.y)[sel]) for k, q in enumerate(verts)]
            lo, hi = min(pts, key=lambda p: p[1]), max(pts, key=lambda p: p[1])
            dim.Type = "DistanceX" if params["axis"] == "x" else "DistanceY"
            dim.References2D = [(view, "Vertex%d" % lo[0]), (view, "Vertex%d" % hi[0])]
        elif kind == "depth":
            _, rec["axis"], ends = _bore_wall(
                view, view_rec, source, params["hole_index"], scale, geom
            )
            dim.Type = "DistanceX" if rec["axis"] == "x" else "DistanceY"
            dim.References2D = [(view, "Vertex%d" % e[0]) for e in ends]
        else:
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
    box = shape.BoundBox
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


MODEL_HANDLERS = {
    "create_sketch": _op_create_sketch,
    "add_pad": _op_add_pad,
    "add_pocket": _op_add_pocket,
    "inspect_document": _op_inspect_document,
    "add_hole": _op_add_hole,
    "create_fillet": _op_create_fillet,
    "create_chamfer": _op_create_chamfer,
    "modify_parameter": _op_modify_parameter,
    "create_assembly": _op_create_assembly,
    "insert_component": _op_insert_component,
    "place_component": _op_place_component,
    "add_joint": _op_add_joint,
    "inspect_assembly": _op_inspect_assembly,
    "check_interference": _op_check_interference,
    "create_drawing": _op_create_drawing,
    "add_view": _op_add_view,
    "add_section_view": _op_add_section_view,
    "add_detail_view": _op_add_detail_view,
    "add_annotation": _op_add_annotation,
    "set_title_block": _op_set_title_block,
    "add_dimension": _op_add_dimension,
    "export_drawing": _op_export_drawing,
    "inspect_shape": _op_inspect_shape,
}

_READ_ONLY_MODEL_OPERATIONS = (
    "inspect_document",
    "inspect_assembly",
    "check_interference",
    "export_drawing",
    "inspect_shape",
)
_NEW_DOCUMENT_OPERATIONS = ("create_sketch", "create_assembly", "create_drawing")


def _run_modeling(App, request, response_path):
    operation = request["operation"]
    workspace = request["workspace_root"]
    read_only = operation in _READ_ONLY_MODEL_OPERATIONS
    source = request.get("source_document_path")
    document_path = request["document_path"]
    if read_only:
        source = source or document_path
    if source is not None and not (
        _within(workspace, source) and os.path.isfile(source)
    ):
        raise _Failure(
            "DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace."
        )
    if operation not in _NEW_DOCUMENT_OPERATIONS and source is None:
        raise _Failure(
            "MISSING_REQUIRED_PARAMETER", "This operation needs a source document."
        )
    if not read_only:
        if not _within(workspace, document_path):
            raise _Failure(
                "INVALID_PARAMETERS", "Document path is outside the workspace."
            )
        if os.path.exists(document_path):
            raise _Failure(
                "CONFLICT", "Document already exists; it is never overwritten."
            )
    tol = request.get("tolerances") or {}
    ctx = {
        "warnings": [],
        "workspace": workspace,
        "linear_tol": float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM)),
        "volume_rel": float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL)),
    }
    doc = _open_document(App, source) if source else App.newDocument("Part")
    try:
        data = MODEL_HANDLERS[operation](App, doc, request["params"], ctx)
        _wait_for_techdraw(doc)
        if not read_only:
            os.makedirs(os.path.dirname(document_path), exist_ok=True)
            _written_files.append(document_path)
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
            _close_document(App, doc.Name)
        except Exception:
            pass


# -------------------------------------------------------------------- main


def _within(root, path):
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return os.path.commonpath([root, path]) == root


def _probe_runtime(App, request, response_path):
    """Report the FreeCAD version and which workbench modules import (F07, C8).

    Reads and writes no document. A module that fails to import is reported
    ``false``; nothing is assumed.
    """
    import importlib

    modules = {
        "part": "Part",
        "sketcher": "Sketcher",
        "partdesign": "PartDesign",
        "techdraw": "TechDraw",
        "assembly": "Assembly",
    }
    available = {}
    for key, name in modules.items():
        try:
            importlib.import_module(name)
            available[key] = True
        except Exception:
            available[key] = False
    _write_response(
        response_path,
        {
            "protocol_version": PROTOCOL_VERSION,
            "ok": True,
            "data": {
                "freecad_version": ".".join(App.Version()[:3]),
                "modules": available,
            },
            "error": None,
            "warnings": [],
            "diagnostics": {},
        },
    )


_EXPORT_FORMATS = {
    "STEP": (".step", ".stp"),
    "IGES": (".iges", ".igs"),
    "STL": (".stl",),
}
MESH_VOLUME_REL_TOL = (
    0.005  # STL is a tessellation: volume is only approximately preserved
)
MAX_IMPORT_FACES = 200000


def _shape_facts(shape):
    box = shape.BoundBox
    return {
        "bbox_mm": {
            "min": [box.XMin, box.YMin, box.ZMin],
            "max": [box.XMax, box.YMax, box.ZMax],
            "size": [box.XLength, box.YLength, box.ZLength],
        },
        "volume_mm3": abs(shape.Volume),
        "solid_count": len(shape.Solids),
    }


def _compare_facts(before, after, linear_tol, volume_rel):
    """Round-trip checks: bounding box, volume and solid count, before and after."""
    checks = []
    for axis, b, a in zip("xyz", before["bbox_mm"]["size"], after["bbox_mm"]["size"]):
        checks.append(
            _check(
                "bbox_" + axis,
                "dimension",
                b,
                a,
                linear_tol,
                "mm",
                abs(a - b) <= linear_tol,
            )
        )
    allowed = max(before["volume_mm3"] * volume_rel, 1e-6)
    checks.append(
        _check(
            "volume",
            "volume",
            before["volume_mm3"],
            after["volume_mm3"],
            allowed,
            "mm3",
            abs(after["volume_mm3"] - before["volume_mm3"]) <= allowed,
        )
    )
    checks.append(
        _check(
            "solid_count",
            "count",
            before["solid_count"],
            after["solid_count"],
            0,
            "",
            before["solid_count"] == after["solid_count"],
        )
    )
    return checks


def _recover_solid(shape):
    """IGES carries faces, not solids: close them into a solid when they form one watertight shell.

    Returns (shape_with_solid_or_None, recovered: bool). Never invents geometry: an open shell fails.
    """
    import Part

    if shape.Solids:
        return shape, False
    faces = shape.Faces
    if not faces or len(faces) > MAX_IMPORT_FACES:
        return None, False
    try:
        shell = Part.Shell(faces)
        if shell.isNull() or not shell.isClosed():
            sewn = Part.Shape(shape)
            sewn.sewShape()
            shells = sewn.Shells
            shell = shells[0] if len(shells) == 1 else None
        if shell is None or not shell.isClosed():
            return None, False
        solid = Part.Solid(shell)
        if solid.Volume < 0:
            solid.reverse()
        if solid.isNull() or not solid.isValid() or solid.Volume <= 0:
            return None, False
        return solid, True
    except Exception:
        return None, False


def _check_export_file(fmt, target):
    """Header and size checks on the written file; raises ``_Failure(EXPORT_FAILED)``."""
    if not os.path.isfile(target) or os.path.getsize(target) == 0:
        raise _Failure("EXPORT_FAILED", "FreeCAD wrote no %s file." % fmt)
    with open(target, "rb") as handle:
        head = handle.read(120)
    if fmt == "STEP":
        ok = head.lstrip().startswith(b"ISO-10303-21")
    elif fmt == "IGES":
        with open(target, "r", encoding="latin-1") as handle:
            lines = [ln for ln in handle.read().splitlines() if ln.strip()]
        ok = (
            bool(lines)
            and len(lines[0]) >= 73
            and lines[0][72] == "S"
            and len(lines[-1]) >= 73
            and lines[-1][72] == "T"
        )
    else:  # STL: ascii or binary with a consistent triangle count
        import struct

        size = os.path.getsize(target)
        if head.lstrip().startswith(b"solid") and b"facet" in open(target, "rb").read(
            2000
        ):
            ok = True
        else:
            ok = size >= 84 and size == 84 + 50 * struct.unpack("<I", head[80:84])[0]
    if not ok:
        raise _Failure(
            "EXPORT_FAILED", "The exported file is not a valid %s file." % fmt
        )


def _export_geometry(App, request, response_path):
    """Export the model of the source document to STEP, IGES or STL and read it back (F10, F22).

    The source is opened and never saved. The Body (or the last solid object of a Part or
    imported document) is written to ``document_path``. The file is checked (header, size)
    and re-read; bounding box, volume and solid count are compared with the original within
    the tolerances. STL is a mesh: its volume tolerance is looser and the result says
    ``mesh: true, exact: false``. A failed check removes the file and is ``EXPORT_FAILED``.
    """
    import Part

    fmt = str((request.get("params") or {}).get("format", "STEP")).upper()
    if fmt not in _EXPORT_FORMATS:
        raise _Failure(
            "EXPORT_UNSUPPORTED",
            "Export format %s is not supported." % fmt,
            {"supported": sorted(_EXPORT_FORMATS)},
        )
    source = request.get("source_document_path")
    target = request["document_path"]
    workspace = request["workspace_root"]
    if source is None or not (_within(workspace, source) and os.path.isfile(source)):
        raise _Failure(
            "DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace."
        )
    if not _within(workspace, target) or not target.lower().endswith(
        _EXPORT_FORMATS[fmt]
    ):
        raise _Failure(
            "INVALID_PARAMETERS",
            "Export path is outside the workspace or has the wrong extension.",
        )
    if os.path.exists(target):
        raise _Failure(
            "CONFLICT", "Export file already exists; it is never overwritten."
        )
    tol = request.get("tolerances") or {}
    linear_tol = float(tol.get("linear_mm", DEFAULT_LINEAR_TOL_MM))
    volume_rel = float(tol.get("volume_relative", DEFAULT_VOLUME_REL_TOL))
    mesh = fmt == "STL"
    if mesh:
        volume_rel = max(
            volume_rel,
            float(
                (request.get("params") or {}).get(
                    "mesh_volume_relative", MESH_VOLUME_REL_TOL
                )
            ),
        )
    doc = _open_document(App, source)
    written = False
    try:
        body = doc.getObject(BODY_NAME)
        if body is not None:
            obj = body
        else:
            shaped = [
                o
                for o in doc.Objects
                if hasattr(o, "Shape") and not o.Shape.isNull() and o.Shape.Solids
            ]
            if not shaped:
                raise _Failure(
                    "EXPORT_FAILED", "The document holds no solid to export."
                )
            obj = shaped[-1]
        shape = obj.Shape
        if shape.isNull() or not shape.Solids:
            raise _Failure("EXPORT_FAILED", "The document holds no solid to export.")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        written = True
        _written_files.append(target)
        warnings = []
        if mesh:
            import Mesh

            box = shape.BoundBox
            deflection = max(box.DiagonalLength * 0.001, 0.005)
            Mesh.Mesh(shape.tessellate(deflection)).write(target)
            _check_export_file(fmt, target)
            back = Mesh.Mesh(target)
            after = {
                "bbox_mm": {
                    "min": [back.BoundBox.XMin, back.BoundBox.YMin, back.BoundBox.ZMin],
                    "max": [back.BoundBox.XMax, back.BoundBox.YMax, back.BoundBox.ZMax],
                    "size": [
                        back.BoundBox.XLength,
                        back.BoundBox.YLength,
                        back.BoundBox.ZLength,
                    ],
                },
                "volume_mm3": abs(back.Volume),
                "solid_count": len(back.getSeparateComponents()),
            }
            if not back.isSolid():
                warnings.append(
                    {
                        "code": "MESH_NOT_WATERTIGHT",
                        "message": "The STL mesh is not a closed solid.",
                    }
                )
        else:
            Part.export([obj], target)
            _check_export_file(fmt, target)
            reread = Part.read(target)
            recovered = False
            if fmt == "IGES":
                reread, recovered = _recover_solid(reread)
                if reread is None:
                    raise _Failure(
                        "EXPORT_FAILED",
                        "The exported IGES faces do not close into a solid.",
                    )
            after = _shape_facts(reread)
            if recovered:
                warnings.append(
                    {
                        "code": "IGES_SOLID_RECOVERED",
                        "message": "IGES stores faces; the solid was closed from them on re-read.",
                    }
                )
        before = _shape_facts(shape)
        checks = _compare_facts(before, after, linear_tol, volume_rel)
        status = "pass" if all(c["status"] == "pass" for c in checks) else "fail"
        round_trip = {
            "format": fmt,
            "before": before,
            "after": after,
            "checks": checks,
            "status": status,
            "mesh": mesh,
            "exact": not mesh,
        }
        if status != "pass":
            raise _Failure(
                "EXPORT_FAILED",
                "The exported %s does not reproduce the model." % fmt,
                {
                    "round_trip": round_trip,
                    "volume_mm3": before["volume_mm3"],
                    "reimported_volume_mm3": after["volume_mm3"],
                },
            )
        data = {
            "operation": request.get("operation"),
            "format": fmt,
            "file": target,
            "size_bytes": os.path.getsize(target),
            "round_trip": round_trip,
            # kept from F10 (export_step callers)
            "volume_mm3": before["volume_mm3"],
            "reimported_volume_mm3": after["volume_mm3"],
            "solid_count": after["solid_count"],
        }
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": warnings,
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    except BaseException:
        if written and os.path.exists(target):
            try:
                os.remove(
                    target
                )  # a file that failed verification is never left behind
            except OSError:
                pass
        raise
    finally:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass


def _import_geometry(App, request, response_path):
    """Read a STEP or IGES file into a new history-free document (F22).

    ``source_document_path`` is the geometry file (inside the workspace); ``document_path`` is the
    new ``.FCStd``: one ``Part::Feature`` named ``ImportedShape``, no Body, and ``doc.Meta`` keys
    that say ``cadstudio_feature_history=none``. IGES faces are closed into a solid only when they
    form one watertight shell. Unreadable, empty or solid-less files are ``IMPORT_FAILED`` and
    write no document.
    """
    import hashlib

    import Part

    params = request.get("params") or {}
    fmt = str(params.get("format", "")).upper()
    if fmt not in ("STEP", "IGES"):
        raise _Failure(
            "IMPORT_FAILED",
            "Import format %s is not supported." % fmt,
            {"reason": "unsupported_format"},
        )
    source = request.get("source_document_path")
    target = request["document_path"]
    workspace = request["workspace_root"]
    if source is None or not (_within(workspace, source) and os.path.isfile(source)):
        raise _Failure(
            "IMPORT_FAILED",
            "The file to import does not exist in the workspace.",
            {"reason": "unreadable"},
        )
    if not _within(workspace, target):
        raise _Failure("INVALID_PARAMETERS", "Document path is outside the workspace.")
    if os.path.exists(target):
        raise _Failure("CONFLICT", "Document already exists; it is never overwritten.")
    if os.path.getsize(source) == 0:
        raise _Failure("IMPORT_FAILED", "The file is empty.", {"reason": "empty"})
    tol = request.get("tolerances") or {}
    with open(source, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()
    try:
        shape = Part.read(source)
    except Exception as exc:
        raise _Failure(
            "IMPORT_FAILED",
            "FreeCAD could not read the %s file." % fmt,
            {"reason": "unreadable", "detail": str(exc)[:200]},
        )
    if shape is None or shape.isNull() or not shape.Faces:
        raise _Failure(
            "IMPORT_FAILED", "The file holds no geometry.", {"reason": "no_solid"}
        )
    if len(shape.Faces) > MAX_IMPORT_FACES:
        raise _Failure(
            "IMPORT_FAILED",
            "The file has too many faces.",
            {"reason": "too_large", "faces": len(shape.Faces)},
        )
    warnings = []
    shape, recovered = _recover_solid(shape)
    if shape is None:
        raise _Failure(
            "IMPORT_FAILED",
            "The file holds no closed solid (surfaces or an open shell only).",
            {"reason": "no_solid"},
        )
    if recovered:
        warnings.append(
            {
                "code": "IGES_SOLID_RECOVERED",
                "message": "The solid was closed from imported faces.",
            }
        )
    if len(shape.Solids) > 1:
        warnings.append(
            {
                "code": "MULTIPLE_SOLIDS",
                "message": "The file holds %d solids; they are kept as one shape."
                % len(shape.Solids),
            }
        )
    doc = App.newDocument("Imported")
    try:
        obj = doc.addObject("Part::Feature", "ImportedShape")
        obj.Shape = shape
        doc.recompute()
        shape = obj.Shape
        facts = _shape_facts(shape)
        checks = [
            _check("object_exists", "state", True, True, None, "", True),
            _check(
                "shape_present",
                "state",
                True,
                not shape.isNull(),
                None,
                "",
                not shape.isNull(),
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
                "volume_positive",
                "volume",
                ">0",
                facts["volume_mm3"],
                0,
                "mm3",
                facts["volume_mm3"] > 0,
            ),
        ]
        report = _report(checks)
        if report["status"] != "pass":
            raise _Failure(
                "IMPORT_FAILED",
                "The imported shape is not a valid solid.",
                {"reason": "invalid_shape", "validation": report},
            )
        doc.Meta = {
            "cadstudio_feature_history": "none",
            "cadstudio_source_format": fmt,
            "cadstudio_source_sha256": digest,
        }
        os.makedirs(os.path.dirname(target), exist_ok=True)
        doc.saveAs(target)
        data = {
            "operation": "import_geometry",
            "file": target,
            "object_name": obj.Name,
            "object_count": len(doc.Objects),
            "feature_history": "none",
            "source_format": fmt,
            "source_sha256": digest,
            "units": "mm",
            "geometry": dict(facts, valid=True),
            "validation": report,
        }
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": warnings,
                "diagnostics": {
                    "freecad_version": ".".join(App.Version()[:3]),
                    "tolerances": tol,
                },
            },
        )
    finally:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass


PREVIEW_MAX_TRIANGLES = 200000


def _glb_bytes(triangles, bounds_min, bounds_max):
    """Binary glTF 2.0 for one triangle soup: flat normals, millimetres, Z up (F17).

    glTF itself defines Y up and metres; the asset says otherwise in ``extras`` and the
    viewer follows it, so vertex values equal the CAD bounding box exactly.
    """
    import struct

    positions = bytearray()
    normals = bytearray()
    for a, b, c in triangles:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        n = struct.pack("<3f", nx / length, ny / length, nz / length)
        for point in (a, b, c):
            positions += struct.pack("<3f", point[0], point[1], point[2])
            normals += n
    count = len(triangles) * 3
    document = {
        "asset": {
            "version": "2.0",
            "generator": "cadstudio-preview",
            "extras": {
                "units": "mm",
                "up": "Z",
                "purpose": "preview mesh, not the editable model",
            },
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [
            {"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "mode": 4}]}
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": count,
                "type": "VEC3",
                "min": list(bounds_min),
                "max": list(bounds_max),
            },
            {"bufferView": 1, "componentType": 5126, "count": count, "type": "VEC3"},
        ],
        "bufferViews": [
            {
                "buffer": 0,
                "byteOffset": 0,
                "byteLength": len(positions),
                "target": 34962,
            },
            {
                "buffer": 0,
                "byteOffset": len(positions),
                "byteLength": len(normals),
                "target": 34962,
            },
        ],
        "buffers": [{"byteLength": len(positions) + len(normals)}],
    }
    text = json.dumps(document, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    binary = bytes(positions) + bytes(normals)  # both parts are multiples of 4 bytes
    total = 12 + 8 + len(text) + 8 + len(binary)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(text), b"JSON")
        + text
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )


def _export_preview(App, request, response_path):
    """Tessellate the model of the source document into a GLB preview mesh (F17).

    The source is opened and never saved. The mesh is a derived view for display; the
    document stays the source of truth. A model above ``max_triangles`` is refused with
    ``EXPORT_FAILED`` and ``details.reason == "preview_too_large"`` (nothing is written).
    """
    source = request.get("source_document_path")
    target = request["document_path"]
    workspace = request["workspace_root"]
    params = request.get("params") or {}
    limit = int(params.get("max_triangles", PREVIEW_MAX_TRIANGLES))
    if source is None or not (_within(workspace, source) and os.path.isfile(source)):
        raise _Failure(
            "DOCUMENT_NOT_FOUND", "The source document does not exist in the workspace."
        )
    if not _within(workspace, target) or not target.lower().endswith(".glb"):
        raise _Failure("INVALID_PARAMETERS", "Export path is outside the workspace.")
    if os.path.exists(target):
        raise _Failure(
            "CONFLICT", "Export file already exists; it is never overwritten."
        )
    doc = _open_document(App, source)
    try:
        body = doc.getObject(BODY_NAME)
        if body is not None:
            shape = body.Shape
        else:
            shaped = [
                o
                for o in doc.Objects
                if hasattr(o, "Shape") and not o.Shape.isNull() and o.Shape.Solids
            ]
            shape = shaped[-1].Shape if shaped else None
        if shape is None or shape.isNull() or not shape.Solids:
            raise _Failure("EXPORT_FAILED", "The document holds no solid to preview.")
        box = shape.BoundBox
        deflection = max(box.DiagonalLength * 0.002, 0.01)
        points, facets = shape.tessellate(deflection)
        if len(facets) > limit:
            raise _Failure(
                "EXPORT_FAILED",
                "The model is too detailed for a preview mesh.",
                {
                    "reason": "preview_too_large",
                    "triangles": len(facets),
                    "limit": limit,
                },
            )
        if not facets:
            raise _Failure("EXPORT_FAILED", "Tessellation produced no triangles.")
        xyz = [(p.x, p.y, p.z) for p in points]
        triangles = [(xyz[i], xyz[j], xyz[k]) for i, j, k in facets]
        lows = [min(p[axis] for p in xyz) for axis in range(3)]
        highs = [max(p[axis] for p in xyz) for axis in range(3)]
        blob = _glb_bytes(triangles, lows, highs)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        _written_files.append(target)
        with open(target, "wb") as handle:
            handle.write(blob)
        data = {
            "operation": "export_preview",
            "file": target,
            "size_bytes": len(blob),
            "triangle_count": len(facets),
            "deflection_mm": deflection,
            "bounds_mm": {"min": lows, "max": highs},
            "bounding_box_mm": {
                "min": [box.XMin, box.YMin, box.ZMin],
                "max": [box.XMax, box.YMax, box.ZMax],
            },
        }
        _write_response(
            response_path,
            {
                "protocol_version": PROTOCOL_VERSION,
                "ok": True,
                "data": data,
                "error": None,
                "warnings": [],
                "diagnostics": {"freecad_version": ".".join(App.Version()[:3])},
            },
        )
    finally:
        try:
            _close_document(App, doc.Name)
        except Exception:
            pass


def run(request_path):
    response_path = os.path.join(os.path.dirname(request_path), "response.json")
    doc = None
    try:
        import FreeCAD as App  # available only inside FreeCAD

        with open(request_path, "r", encoding="utf-8") as handle:
            request = json.load(handle)
        if request.get("protocol_version") != PROTOCOL_VERSION:
            _write_response(
                response_path,
                _failure("INVALID_OPERATION", "Unsupported protocol version."),
            )
            return
        if request.get("operation") == "probe_runtime":
            _probe_runtime(App, request, response_path)
            return
        if request.get("operation") in ("export_step", "export_geometry"):
            if request.get("operation") == "export_step":
                request = dict(request, params={"format": "STEP"})
            _export_geometry(App, request, response_path)
            return
        if request.get("operation") == "import_geometry":
            _import_geometry(App, request, response_path)
            return
        if request.get("operation") == "export_preview":
            _export_preview(App, request, response_path)
            return
        if request.get("operation") in MODEL_HANDLERS:
            _run_modeling(App, request, response_path)
            return
        handler = HANDLERS.get(request.get("operation"))
        if handler is None:
            _write_response(
                response_path,
                _failure("UNKNOWN_OPERATION", "Operation is not registered."),
            )
            return
        document_path = request["document_path"]
        if not _within(request["workspace_root"], document_path):
            _write_response(
                response_path,
                _failure(
                    "INVALID_PARAMETERS", "Document path is outside the workspace."
                ),
            )
            return
        if os.path.exists(document_path):
            _write_response(
                response_path,
                _failure(
                    "CONFLICT", "Document already exists; it is never overwritten."
                ),
            )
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
                    _failure(
                        "GEOMETRY_VALIDATION_FAILED", "Geometry validation failed."
                    ),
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
                        "bounding_box_mm": {
                            "x": box.XLength,
                            "y": box.YLength,
                            "z": box.ZLength,
                        },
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
            response_path,
            _failure(failure.code, failure.message[:300], failure.details),
        )
    except Exception as exc:  # reported to the app; traceback stays in stderr
        sys.stderr.write(traceback.format_exc())
        _write_response(response_path, _failure("EXECUTION_FAILED", str(exc)[:300]))
    finally:
        if doc is not None:
            try:
                import FreeCAD as App

                _close_document(App, doc.Name)
            except Exception:
                pass


# The request path arrives in an environment variable, not argv: FreeCAD tries
# to open every command-line argument as a document. A plain import (unit
# tests) has no variable set and therefore runs nothing.
if os.environ.get("CADSTUDIO_REQUEST_FILE"):
    _request_file = os.path.abspath(os.environ["CADSTUDIO_REQUEST_FILE"])
    run(_request_file)
    if _techdraw_failure is not None:
        _end_after_failed_wait(
            os.path.join(os.path.dirname(_request_file), "response.json")
        )
