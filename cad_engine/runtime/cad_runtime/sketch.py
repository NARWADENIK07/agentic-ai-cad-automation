"""Sketches, pads and pockets (F03)."""

import math

from .common import BODY_NAME, _Failure
from .placement import (
    _axis_vector,
    _face_name,
    _one_face,
    _plane_of_face,
    _rule_of,
    _store_rule,
)
from .validation import _check, _exact_box, _report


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


def _outline(item):
    """The pieces of a closed outline and the constraints that make it one shape.

    A piece is ``("line", start, end)`` or ``("arc", start, via, end)`` in sketch mm; every piece starts where the
    one before it ends.
    """
    kind = item["type"]
    if kind == "polyline":
        at = (item["start"]["x"], item["start"]["y"])
        pieces = []
        for piece in item["segments"]:
            end = (piece["end"]["x"], piece["end"]["y"])
            if piece["type"] == "line":
                pieces.append(("line", at, end))
            else:
                pieces.append(("arc", at, (piece["via"]["x"], piece["via"]["y"]), end))
            at = end
        return pieces, "Coincident", (), (), ()
    if kind == "slot":
        a, b = item["start"], item["end"]
        r = item["width"] / 2.0
        length = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
        ux, uy = (b["x"] - a["x"]) / length, (b["y"] - a["y"]) / length

        def at_end(c, along, side):
            return (
                c["x"] + r * (ux * along - uy * side),
                c["y"] + r * (uy * along + ux * side),
            )

        p = [at_end(a, 0, -1), at_end(b, 0, -1), at_end(b, 0, 1), at_end(a, 0, 1)]
        pieces = [
            ("line", p[0], p[1]),
            ("arc", p[1], at_end(b, 1, 0), p[2]),
            ("line", p[2], p[3]),
            ("arc", p[3], at_end(a, -1, 0), p[0]),
        ]
        return pieces, "Tangent", (1, 3), (), ()
    x, y = item["origin"]["x"], item["origin"]["y"]
    w, h, r = item["width"], item["height"], item["corner_radius"]
    d = r * math.sqrt(0.5)
    left, right, low, high = x + r, x + w - r, y + r, y + h - r
    pieces = [
        ("line", (left, y), (right, y)),
        ("arc", (right, y), (right + d, low - d), (x + w, low)),
        ("line", (x + w, low), (x + w, high)),
        ("arc", (x + w, high), (right + d, high + d), (right, y + h)),
        ("line", (right, y + h), (left, y + h)),
        ("arc", (left, y + h), (left - d, high + d), (x, high)),
        ("line", (x, high), (x, low)),
        ("arc", (x, low), (left - d, low - d), (left, y)),
    ]
    return pieces, "Tangent", (1, 3, 5, 7), (0, 4), (2, 6)


def _add_outline(sk, item, construction):
    """Add a polyline, slot or rounded rectangle; return ``(kind, turned round)`` of each piece.

    FreeCAD keeps every arc counter-clockwise: an arc drawn clockwise has its ends exchanged.
    """
    import Part
    import Sketcher
    import FreeCAD as App

    pieces, joint, equal, level, upright = _outline(item)
    base = sk.GeometryCount
    made = []
    for piece in pieces:
        points = [App.Vector(p[0], p[1], 0) for p in piece[1:]]
        turned = False
        if piece[0] == "line":
            sk.addGeometry(Part.LineSegment(*points), construction)
        else:
            turned = (points[1] - points[0]).cross(points[2] - points[0]).z < 0
            sk.addGeometry(Part.Arc(*points), construction)
        made.append((piece[0], turned))
    C = Sketcher.Constraint
    for i, (_, turned) in enumerate(made):
        j = (i + 1) % len(made)
        end, start = 1 if turned else 2, 2 if made[j][1] else 1
        sk.addConstraint(C(joint, base + i, end, base + j, start))
    for i in equal[1:]:
        sk.addConstraint(C("Equal", base + equal[0], base + i))
    for i in level:
        sk.addConstraint(C("Horizontal", base + i))
    for i in upright:
        sk.addConstraint(C("Vertical", base + i))
    return made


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
        construction = bool(item.get("construction"))
        entry = {"kind": kind, "base": base}
        if kind == "line":
            s, e = item["start"], item["end"]
            sk.addGeometry(
                Part.LineSegment(V(s["x"], s["y"], 0), V(e["x"], e["y"], 0)),
                construction,
            )
        elif kind == "circle":
            c = item["center"]
            sk.addGeometry(
                Part.Circle(V(c["x"], c["y"], 0), V(0, 0, 1), item["radius"]),
                construction,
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
                construction,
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
                    Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0)),
                    construction,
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
        elif kind in ("polyline", "slot", "rounded_rectangle"):
            entry["pieces"] = _add_outline(sk, item, construction)
        else:
            raise _Failure("INVALID_PARAMETERS", "Unsupported geometry type.")
        mapping.append(entry)
    return mapping


_REF_TABLE = {
    "line": {"start": (0, 1), "end": (0, 2), "edge": (0, None)},
    "circle": {"center": (0, 3), "edge": (0, None)},
    "arc": {"start": (0, 1), "end": (0, 2), "center": (0, 3), "edge": (0, None)},
    "rectangle": {
        "bottom": (0, None), "right": (1, None), "top": (2, None), "left": (3, None),
        "sw": (0, 1), "se": (0, 2), "ne": (2, 1), "nw": (3, 1),
    },
    "slot": {"start": (3, 3), "end": (1, 3), "side": (0, None), "arc": (1, None)},
    "rounded_rectangle": {
        "bottom": (0, None), "right": (2, None), "top": (4, None), "left": (6, None),
        "south": (0, 1), "east": (2, 1), "north": (4, 1), "west": (6, 2),
        "corner": (1, None),
    },
}  # fmt: skip


def _ref(mapping, ref):
    """Translate a request reference into (FreeCAD geometry index, point or None)."""
    try:
        entry = mapping[ref["geometry"]]
        if entry["kind"] == "polyline":
            segment = ref["segment"]
            kind, turned = entry["pieces"][segment]
            offset, point = _REF_TABLE[kind][ref["part"]]
            offset += segment
            if turned and point in (1, 2):
                point = 3 - point
        else:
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
        {
            "source": "geometry",
            "type": "outline_builtin"
            if any("pieces" in m for m in mapping)
            else "rectangle_builtin",
        }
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
        elif ctype in ("tangent", "perpendicular", "parallel"):
            (g1, p1), (g2, p2) = _ref(mapping, c["a"]), _ref(mapping, c["b"])
            word = ctype.capitalize()
            made = C(word, g1, g2) if p1 is None else C(word, g1, p1, g2, p2)
            add(made, source, ctype)
        elif ctype == "angle":
            g1, turn = _ref(mapping, c["a"])[0], math.radians(c["value"])
            if c.get("b") is None:
                made = C("Angle", g1, turn)
            else:
                made = C("Angle", g1, _ref(mapping, c["b"])[0], turn)
            add(made, source, ctype, c["name"])
        elif ctype == "point_on_object":
            (g1, p1), (g2, _) = _ref(mapping, c["a"]), _ref(mapping, c["b"])
            add(C("PointOnObject", g1, p1, g2), source, ctype)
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
    summary = {
        "plane": plane,
        "plane_offset_mm": sk.AttachmentOffset.Base.z,
        "geometry_count": sk.GeometryCount,
        "constraint_count": sk.ConstraintCount,
        "dimensions": _dimensions(sk),
        "solver": solver,
    }
    angles = {
        c.Name: math.degrees(c.Value)
        for c in sk.Constraints
        if c.Name and c.Type == "Angle"
    }
    if angles:
        summary["angles_deg"] = angles
    rule = _rule_of(sk)
    if rule is not None:
        summary["on"] = rule["on"]
    return summary


def _op_create_sketch(App, doc, params, ctx):
    import Sketcher  # noqa: F401  (loads the Sketcher module)

    sketch_id = params["sketch_id"]
    if doc.getObject(sketch_id) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % sketch_id)
    body = _get_body(doc, create=True)
    rule = params.get("on")
    if rule is None:
        plane, offset = params["plane"], params.get("plane_offset")
    else:
        _, at = _one_face(App, _body_solid(body), rule, ctx["linear_tol"], sketch_id)
        plane, offset = _plane_of_face(rule, at)
    plane = _resolve_plane(doc, body, plane)
    sk = body.newObject("Sketcher::SketchObject", sketch_id)
    sk.Label = sketch_id
    sk.AttachmentSupport = [(plane, "")]
    sk.MapMode = "FlatFace"
    if offset:
        sk.AttachmentOffset = App.Placement(App.Vector(0, 0, offset), App.Rotation())
    if rule is not None:
        _store_rule(sk, {"on": rule})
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


def _profile_of(sk):
    """The closed profile of ``sk`` as one face in the coordinates of the part."""
    import Part

    wires = [w for w in sk.Shape.Wires]
    if not wires:
        raise _Failure("VALIDATION_FAILED", "The sketch has no closed profile.")
    if any(not w.isClosed() for w in wires):
        raise _Failure("VALIDATION_FAILED", "The sketch profile is not closed.")
    return Part.makeFace(wires, "Part::FaceMakerBullseye")


def _profile_area(sk):
    return _profile_of(sk).Area


def _looks_away(App, sk):
    """True when ``sk`` stands on a face by a rule and its normal points into the part.

    The local axes of such a sketch stay along the positive global ones, so a pad has to go the other way.
    """
    rule = _rule_of(sk)
    if rule is None:
        return False
    sign = 1.0 if rule["on"]["normal"][0] == "+" else -1.0
    out = _axis_vector(App, rule["on"]["normal"][1]) * sign
    return sk.Placement.Rotation.multVec(App.Vector(0, 0, 1)).dot(out) < 0


def _aim_at_face(App, sk, coordinate, rule, owner, tol):
    """Signed distance (mm, along the global axis) from the plane of ``sk`` to a parallel face, and that axis."""
    axis = _axis_vector(App, rule["normal"][1])
    if abs(sk.Placement.Rotation.multVec(App.Vector(0, 0, 1)).dot(axis)) < 1.0 - 1e-9:
        raise _Failure(
            "INVALID_OPERATION",
            "The face that %r should reach is not parallel to its sketch." % owner,
            {"reason": "face_not_parallel", "feature_id": owner},
        )
    distance = coordinate - sk.Placement.Base.dot(axis)
    if abs(distance) <= tol:
        raise _Failure(
            "INVALID_OPERATION",
            "The sketch of %r lies on the face it should reach." % owner,
            {"reason": "face_on_sketch", "feature_id": owner},
        )
    return distance, axis


def _reach(App, feature, rule):
    """Where the material of ``feature`` ends (mm on the axis of ``rule``), measured on its own shape."""
    box = _exact_box(feature.AddSubShape)
    axis = rule["up_to"]["normal"][1]
    ends = {"X": (box.XMin, box.XMax), "Y": (box.YMin, box.YMax), "Z": (box.ZMin, box.ZMax)}  # fmt: skip
    return ends[axis][1 if rule["side"] > 0 else 0]


def _exact_change(before, tool, adds):
    """Volume (mm^3) that adding or cutting ``tool`` has to change, calculated apart from PartDesign."""
    shared = tool.common(before).Volume if before is not None else 0.0
    return tool.Volume - shared if adds else shared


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
    up_to, exact_volume = params.get("up_to"), None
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
    reverse = bool(params.get("reversed")) != _looks_away(App, sk)
    if up_to:
        base = feature.BaseFeature
        solid = base.Shape if base is not None else None
        face, at = _one_face(App, solid, up_to, ctx["linear_tol"], feature.Name)
        distance, axis = _aim_at_face(
            App, sk, at, up_to, feature.Name, ctx["linear_tol"]
        )
        ahead = sk.Placement.Rotation.multVec(App.Vector(0, 0, 1)).dot(axis) * distance
        reverse = (ahead < 0) == (kind == "pad")
        tool = _profile_of(sk).extrude(axis * distance)
        exact_volume = _exact_change(solid, tool, kind == "pad")
        feature.Type = "UpToFace"
        feature.UpToFace = (base, [_face_name(solid, face)])
        rule = {"up_to": up_to, "side": 1 if distance > 0 else -1}
        _store_rule(feature, rule)
    elif params.get("through_all"):
        feature.Type = "ThroughAll"
    else:
        feature.Type = "Length"
        feature.Length = params["length"]
    feature.Reversed = reverse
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
        if up_to:
            delta = after - before if kind == "pad" else before - after
            vol_tol = max(tool.Volume, 1.0) * ctx["volume_rel"]
            passed = delta > vol_tol and abs(delta - exact_volume) <= vol_tol
            name = "volume_added" if kind == "pad" else "volume_removed"
            checks.append(
                _check(name, "volume", exact_volume, delta, vol_tol, "mm^3", passed)
            )
            end = _reach(App, feature, rule)
            passed = abs(end - at) <= ctx["linear_tol"]
            checks.append(
                _check(
                    "end_on_face", "dimension", at, end, ctx["linear_tol"], "mm", passed
                )  # fmt: skip
            )
        elif kind == "pad":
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
    box = _exact_box(shape)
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
