"""Sketches, pads and pockets (F03)."""

import math

from .common import BODY_NAME, _Failure
from .validation import _check, _report


_PLANE_ROLES = {"XY": "XY_Plane", "XZ": "XZ_Plane", "YZ": "YZ_Plane"}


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
