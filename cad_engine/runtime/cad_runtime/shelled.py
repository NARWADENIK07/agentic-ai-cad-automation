"""Shells: a part hollowed out with one wall thickness (F38, D-095).

FreeCAD's thickness feature reports success for broken bodies, for example when the walls meet. So the walls are
calculated here a second time, apart from it: every kept face is offset by itself, corners are filled, and the finished
solid is compared with that. The wall is also measured on the finished solid, behind every kept face.
"""

import math

from .common import _Failure
from .placement import _face_name, _one_face, _rule_of, _solid_before, _store_rule
from .sketch import _body_solid, _get_body
from .validation import _check, _report


_SHELL = "PartDesign::Thickness"

_SHELL_WAY_OUT = "Nothing was saved. Go back to the revision before the shell, change the size there, and add the shell again."  # fmt: skip


def _not_checkable(fid, what):
    return _Failure(
        "CAPABILITY_UNSUPPORTED",
        "The wall of %r cannot be checked, because the part has %s. Add roundings after the shell. Nothing was saved."
        % (fid, what),
        {"reason": "shell_not_checkable", "feature_id": fid},
    )  # fmt: skip


def _walls_meet(fid, thickness):
    return _Failure(
        "GEOMETRY_VALIDATION_FAILED",
        "The walls of %r would meet or overlap: with a wall of %g mm there is no room left somewhere in the part. "
        "Nothing was saved." % (fid, thickness),
        {"reason": "walls_meet", "feature_id": fid},
    )  # fmt: skip


def _outward_at(face, point):
    u, v = face.Surface.parameter(point)
    return face.normalAt(u, v)


def _flat_piece(Part, points):
    """A face from the corner points without doubles; None when nothing is left of it."""
    kept = []
    for p in points:
        if all((p - q).Length > 1e-7 for q in kept):
            kept.append(p)
    if len(kept) < 3:
        return None
    face = Part.Face(Part.makePolygon(kept + [kept[0]]))
    return face if face.Area > 1e-9 else None


def _slab(face, d, fid):
    """What lies between a face and the same face moved by ``d`` along its outward normal."""
    kind = type(face.Surface).__name__
    if kind == "Plane":
        return face.extrude(_outward_at(face, face.CenterOfMass) * d)
    surface = face.Surface
    u0, u1, v0, v1 = face.ParameterRange
    p = face.valueAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
    normal = _outward_at(face, p)
    if kind == "Cylinder":
        radial = p - surface.Center
        radial = radial - surface.Axis * radial.dot(surface.Axis)
        out = 1.0 if normal.dot(radial) > 0 else -1.0
        if surface.Radius + out * d <= 1e-6:
            return None  # smaller than the wall: nothing is left of the face
        want = face.Area * abs(d) * (1.0 + out * d / (2.0 * surface.Radius))
    elif kind == "Sphere":
        if u1 - u0 < 2.0 * math.pi - 1e-9:
            raise _not_checkable(fid, "a face that is only a piece of a ball")
        radius = surface.Radius
        moved = radius + (1.0 if normal.dot(p - surface.Center) > 0 else -1.0) * d
        if moved <= 1e-6:
            return None
        want = face.Area * abs(moved**3 - radius**3) / (3.0 * radius**2)
    elif kind == "Cone":
        want = _cone_slab_volume(face, p, normal, d, fid)
    else:
        raise _not_checkable(fid, "a face that is not flat, a cylinder, a cone or a ball")  # fmt: skip
    for sign in (1.0, -1.0):  # which side is positive depends on the face
        piece = face.makeOffsetShape(sign * d, 1e-6, fill=True)
        if piece.Solids and abs(abs(piece.Volume) - want) <= 1e-6 * max(want, 1.0):
            return piece
    raise _not_checkable(fid, "a round face that cannot be offset by itself")


def _cone_slab_volume(face, p, normal, d, fid):
    """Volume between a cone and the same cone moved by ``d``; ``p`` is its middle point, ``normal`` the one there."""
    surface = face.Surface
    u0, u1, v0, v1 = face.ParameterRange
    ends = [face.valueAt((u0 + u1) / 2.0, v) for v in (v0, v1)]

    def off_axis(point):
        way = point - surface.Center
        return way - surface.Axis * way.dot(surface.Axis)

    length, middle = (ends[1] - ends[0]).Length, off_axis(p).Length
    if abs(face.Area - (u1 - u0) * length * middle) > 1e-6 * face.Area:
        raise _not_checkable(fid, "a cone that something else cuts into")
    lean = normal.dot(off_axis(p)) / middle
    radii = [off_axis(end).Length for end in ends]
    if min(radii) <= 1e-6 or min(radii) + lean * d <= 1e-6:
        raise _not_checkable(fid, "a cone with a tip, or with an end narrower than the wall")  # fmt: skip
    return (u1 - u0) * length * abs(d) * (middle + lean * d / 2.0)


def _meeting_point(n1, d1, n2, d2):
    """Where two moved planes meet, seen from a point of their edge and square to the edge."""
    c = n1.dot(n2)
    s = 1.0 - c * c
    return n1 * ((d1 - c * d2) / s) + n2 * ((d2 - c * d1) / s)


def _round_about(face, center, axis):
    """True when ``face`` stays the same when it is turned about the line through ``center`` along ``axis``."""
    surface = face.Surface
    kind = type(surface).__name__
    if kind == "Plane":
        return abs(abs(surface.Axis.dot(axis)) - 1.0) < 1e-9
    if kind not in ("Cylinder", "Cone", "Sphere"):
        return False
    if (surface.Center - center).cross(axis).Length > 1e-6:
        return False
    return kind == "Sphere" or abs(abs(surface.Axis.dot(axis)) - 1.0) < 1e-9


def _ball_section(Part, p, axis, flat, ball):
    """The section of the wall at the rim between a flat face and a ball; False when the moved faces do not meet."""
    (f1, d1), (f2, d2) = flat, ball
    n1, n2 = _outward_at(f1, p), _outward_at(f2, p)
    center = f2.Surface.Center
    a = p + n1 * d1
    b = p + n2 * d2
    radius, high = (b - center).Length, (a - center).dot(axis)
    if radius**2 - high**2 <= 1e-9:
        return False
    side = p - center
    side = side - axis * side.dot(axis)
    meet = center + axis * high + side * (math.sqrt(radius**2 - high**2) / side.Length)
    if (meet - b).Length < 1e-7:
        return None
    middle = (meet + b) * 0.5 - center
    middle = center + middle * (radius / middle.Length)
    lines = [Part.makeLine(x, y) for x, y in ((b, p), (p, a), (a, meet)) if (x - y).Length > 1e-7]  # fmt: skip
    face = Part.Face(Part.Wire([*lines, Part.Arc(meet, middle, b).toShape()]))
    return face if face.Area > 1e-9 else None


def _edge_piece(App, Part, edge, pair, fid):
    """The part of the wall at an edge that no slab covers: its section is a quadrangle that runs along the edge.

    Returns ``(piece, beyond)``. ``beyond`` is True at an opening beside a wall that leans over it: there the slab
    stands out past the opening, and the piece is what must go. False instead of a piece: the moved faces do not meet.
    """
    (f1, d1), (f2, d2) = pair
    if d1 == 0 and d2 == 0:
        return None, False
    p = edge.valueAt(edge.FirstParameter)
    n1, n2 = _outward_at(f1, p), _outward_at(f2, p)
    if n1.cross(n2).Length < 1e-6:
        if d1 == d2 and n1.dot(n2) > 0:
            return None, False  # one face runs smoothly into the other
        raise _not_checkable(fid, "an opening that runs smoothly into a wall")
    beyond = d1 * d2 == 0 and d1 + d2 > 0 and n1.dot(n2) > 1e-9
    kind = type(edge.Curve).__name__
    if kind == "Line":
        if beyond:
            raise _not_checkable(fid, "a flat wall that leans over an opening")
        section = _flat_piece(Part, [p, p + n1 * d1, p + _meeting_point(n1, d1, n2, d2), p + n2 * d2])  # fmt: skip
        way = edge.valueAt(edge.LastParameter) - p
        return (None if section is None else section.extrude(way)), False
    if kind == "Circle":
        center, axis = edge.Curve.Center, edge.Curve.Axis
        kinds = [type(f.Surface).__name__ for f in (f1, f2)]
        if _round_about(f1, center, axis) and _round_about(f2, center, axis):
            if "Sphere" not in kinds:
                section = _flat_piece(Part, [p, p + n1 * d1, p + _meeting_point(n1, d1, n2, d2), p + n2 * d2])  # fmt: skip
            elif "Plane" in kinds:
                flat, ball = pair if kinds[0] == "Plane" else (pair[1], pair[0])
                section = _ball_section(Part, p, axis, flat, ball)
            else:
                raise _not_checkable(fid, "a ball that meets another round face at an angle")  # fmt: skip
            if not section:
                return section, False
            turn = math.degrees(edge.LastParameter - edge.FirstParameter)
            return section.revolve(center, axis, turn), beyond
    raise _not_checkable(fid, "an edge that is neither straight nor a square rim")


def _corner_piece(App, Part, point, around, fid):
    """The part of the wall at a corner of three flat faces that neither slabs nor edges cover."""
    different = []
    for face, d in around:
        n = _outward_at(face, point)
        if all((n - m).Length > 1e-6 for m, _, _ in different):
            different.append((n, d, face))
    if len(different) < 3:
        return None
    if len(different) > 3 or any(type(f.Surface).__name__ != "Plane" for _, _, f in different):  # fmt: skip
        raise _not_checkable(fid, "a corner of more than three flat faces")
    normals, moves = [n for n, _, _ in different], [d for _, d, _ in different]
    det = normals[0].dot(normals[1].cross(normals[2]))
    if abs(det) < 1e-9:
        return None
    far = App.Vector()
    for i in range(3):
        far += normals[(i + 1) % 3].cross(normals[(i + 2) % 3]) * (moves[i] / det)
    far = point + far
    single = [point + n * d for n, d in zip(normals, moves)]
    double = {
        frozenset((i, j)): point + _meeting_point(normals[i], moves[i], normals[j], moves[j])
        for i, j in ((0, 1), (0, 2), (1, 2))
    }  # fmt: skip
    walls = []
    for i in range(3):
        j, k = (i + 1) % 3, (i + 2) % 3
        walls.append([single[i], double[frozenset((i, j))], far, double[frozenset((i, k))]])  # fmt: skip
        walls.append([point, single[i], double[frozenset((i, j))], single[j]])
    faces = [f for f in (_flat_piece(Part, w) for w in walls) if f is not None]
    if len(faces) < 4:
        return None  # flat: an opening square to two walls
    solid = Part.makeSolid(Part.makeShell(faces))
    return solid if abs(solid.Volume) > 1e-9 else None


def _wall_pieces(App, shape, moves, fid):
    """``(pieces, beyond)``: the wall is all pieces less what stands out past an opening (``_edge_piece``).

    None when a face is smaller than the wall. ``moves``: mm per face, 0 for an opening.
    """
    import Part

    faces = shape.Faces
    pieces, past = [], []
    for face, d in zip(faces, moves):
        if d:
            piece = _slab(face, d, fid)
            if piece is None:
                return None
            pieces.append(piece)

    def around(part):
        near = shape.ancestorsOfType(part, Part.Face)
        return [(f, d) for f, d in zip(faces, moves) if any(f.isSame(n) for n in near)]

    for edge in shape.Edges:
        pair = around(edge)
        if len(pair) == 2:  # one face on both sides is the seam of a cylinder
            piece, beyond = _edge_piece(App, Part, edge, pair, fid)
            if piece is False:
                return None
            if piece is not None:
                (past if beyond else pieces).append(piece)
        elif edge.Degenerated:
            continue  # the closed end of a ball
        elif not edge.isSeam(pair[0][0]):
            raise _not_checkable(fid, "an edge that cannot be read")
    for vertex in shape.Vertexes:
        pieces.append(_corner_piece(App, Part, vertex.Point, around(vertex), fid))
    return [p for p in pieces if p is not None], past


def _point_in(face):
    """A point inside a flat face: its centre, or the centre of its largest triangle that lies in the face."""
    center = face.CenterOfMass
    if face.isInside(center, 1e-6, False):
        return center
    points, triangles = face.tessellate(0.01)
    found = []
    for a, b, c in triangles:
        a, b, c = points[a], points[b], points[c]
        found.append(((b - a).cross(c - a).Length, (a + b + c) * (1.0 / 3.0)))
    for _, middle in sorted(found, key=lambda pair: -pair[0]):
        if face.isInside(middle, 1e-6, False):
            return middle
    return None


def _place_behind(Part, face, d, boundary):
    """``(point on the face, outward normal)`` where the moved wall is really there; None when it is nowhere."""
    if type(face.Surface).__name__ == "Plane":
        normal = _outward_at(face, face.CenterOfMass)
        moved = face.translated(normal * d)
        found = sorted(moved.common(boundary).Faces, key=lambda f: -f.Area)
        point = _point_in(found[0]) if found and found[0].Area > 1e-6 else None
        return None if point is None else (point - normal * d, normal)
    u0, u1, v0, v1 = face.ParameterRange
    for steps in (1, 5, 15):
        for i in range(steps):
            for j in range(steps):
                u = u0 + (u1 - u0) * (i + 0.5) / steps
                v = v0 + (v1 - v0) * (j + 0.5) / steps
                if not face.isPartOfDomain(u, v):
                    continue
                p, n = face.valueAt(u, v), face.normalAt(u, v)
                if boundary.distToShape(Part.Vertex(p + n * d))[0] <= 1e-6:
                    return p, n
    return None


def _same_surface(App, moved, face, d):
    """True when ``moved`` lies on the surface that ``face`` has after it was moved by ``d``."""
    a, b = moved.Surface, face.Surface
    if type(a).__name__ not in ("Plane", "Cylinder", "Cone", "Sphere"):
        a = moved.findPlane(1e-6) or a  # a flat rim can be stored as a general surface
    kind = type(b).__name__
    if type(a).__name__ != kind:
        return False
    if kind == "Plane":
        normal = _outward_at(face, face.CenterOfMass)
        aside = (moved.CenterOfMass - face.CenterOfMass).dot(normal) - d
        return abs(abs(a.Axis.dot(normal)) - 1.0) < 1e-9 and abs(aside) < 1e-6
    u0, u1, v0, v1 = face.ParameterRange
    if kind == "Cone":
        s0, s1, t0, t1 = moved.ParameterRange
        q = moved.valueAt((s0 + s1) / 2.0, (t0 + t1) / 2.0)
        foot = b.value(*b.parameter(q))
        same = (foot + _outward_at(face, foot) * d - q).Length < 1e-6
        return same and abs(abs(a.SemiAngle) - abs(b.SemiAngle)) < 1e-9 and _round_about(moved, b.Center, b.Axis)  # fmt: skip
    p = face.valueAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
    out = 1.0 if _outward_at(face, p).dot(p - b.Center) > 0 else -1.0
    if kind == "Sphere":
        return (a.Center - b.Center).Length < 1e-6 and abs(a.Radius - b.Radius - out * d) < 1e-6  # fmt: skip
    if abs(a.Radius - b.Radius - out * d) > 1e-6 or abs(abs(a.Axis.dot(b.Axis)) - 1.0) > 1e-9:  # fmt: skip
        return False
    return (a.Center - b.Center).cross(b.Axis).Length < 1e-6


def _strangers_meet(App, Part, shape, moves, room, fid):
    """True when two moved faces touch whose faces on the part do not: there two walls run into each other."""
    points = shape.Vertexes
    corners = [
        {next(i for i, p in enumerate(points) if p.isSame(v)) for v in f.Vertexes}
        for f in shape.Faces
    ]
    owners = []
    for moved in room.Faces:
        own = [i for i, f in enumerate(shape.Faces) if _same_surface(App, moved, f, moves[i])]  # fmt: skip
        if not own:
            raise _not_checkable(fid, "a wall that cannot be followed to its face")
        owners.append(own)
    for edge in room.Edges:
        near = room.ancestorsOfType(edge, Part.Face)
        sides = [own for f, own in zip(room.Faces, owners) if any(f.isSame(n) for n in near)]  # fmt: skip
        if len(sides) == 2 and not any(
            i == j or corners[i] & corners[j] for i in sides[0] for j in sides[1]
        ):
            return True
    return False


def _shell_by_hand(App, shape, opening, thickness, inward, tol, fid):
    """``(wall, cavity, places)`` calculated apart from FreeCAD's thickness feature. Raises when the walls meet.

    ``places``: a point on every kept face, with its normal, behind which the wall can be measured.
    """
    import Part

    side = -1.0 if inward else 1.0

    def build(t):
        moves = [0.0 if i in opening else side * t for i in range(len(shape.Faces))]
        pieces = _wall_pieces(App, shape, moves, fid)
        if pieces is None:
            raise _walls_meet(fid, thickness)
        pieces, past = pieces
        if inward:
            return moves, shape.cut(pieces)
        grown = shape.fuse(pieces)
        return moves, (grown.cut(past) if past else grown)

    # room: with a wall that is a little thicker, every kept face still has its wall and every opening is open
    moves, room = build(thickness + tol / 2.0)
    if len(room.Solids) != 1:
        raise _walls_meet(fid, thickness)
    if _strangers_meet(App, Part, shape, moves, room, fid):
        raise _walls_meet(fid, thickness)
    boundary = Part.makeCompound(room.Faces)
    places = []
    for i, face in enumerate(shape.Faces):
        if i in opening:
            if inward:
                free = face.common(boundary).Area > 1e-6
            else:
                normal = _outward_at(face, face.CenterOfMass)
                free = face.extrude(normal * tol).common(room).Volume <= 1e-6
            if not free:
                raise _walls_meet(fid, thickness)
            continue
        place = _place_behind(Part, face, moves[i], boundary)
        if place is None:
            raise _walls_meet(fid, thickness)
        places.append(place)
    _, result = build(thickness)
    wall = shape.cut(result) if inward else result.cut(shape)
    return wall, (result if inward else shape), places


def _wall_at(Part, solid, place, side, reach):
    """The length of the material behind a point of a kept face, along its normal, in the finished solid."""
    point, normal = place
    way = normal * side
    line = Part.makeLine(point - way * 1.0, point + way * reach)
    for edge in solid.common(line).Edges:
        ends = sorted((v.Point - point).dot(way) for v in edge.Vertexes)
        if ends[0] <= 1e-6 < ends[-1]:
            return ends[-1] - ends[0]
    return 0.0


def _shell_checks(base, solid, hand, thickness, inward, ctx, suffix=""):
    """The C14 checks of a shell against ``hand`` (from ``_shell_by_hand``): outer size, wall behind every kept face, cavity, and the whole solid."""
    import Part

    tol, rel = ctx["linear_tol"], ctx["volume_rel"]
    wall, cavity, places = hand
    side, reach = (-1.0 if inward else 1.0), base.BoundBox.DiagonalLength + thickness
    walls = [_wall_at(Part, solid, place, side, reach) for place in places]
    # the plain ``BoundBox`` can be many mm too large, for example with a flat rim stored as a general surface
    a, b = (s.optimalBoundingBox(False, False) for s in (solid, base if inward else base.fuse(wall)))  # fmt: skip
    aside = max(abs(getattr(a, k) - getattr(b, k)) for k in ("XMin", "XMax", "YMin", "YMax", "ZMin", "ZMax"))  # fmt: skip
    hollow = base.cut(solid).Volume  # what is empty inside the earlier part
    wrong = solid.cut(wall).Volume + wall.cut(solid).Volume
    cavity_tol, wall_tol = max(cavity.Volume, 1.0) * rel, max(wall.Volume, 1.0) * rel
    valid = bool(solid.isValid())
    return [
        _check("shell_valid" + suffix, "state", True, valid, None, "", valid),
        _check("shell_solids" + suffix, "count", 1, len(solid.Solids), 0, "", len(solid.Solids) == 1),
        _check("shell_outer_size" + suffix, "dimension", 0.0, aside, tol, "mm", aside <= tol,
               "largest difference of the outer size from the one that the request gives"),
        _check("wall_min" + suffix, "dimension", thickness, min(walls), tol, "mm", abs(min(walls) - thickness) <= tol),
        _check("wall_max" + suffix, "dimension", thickness, max(walls), tol, "mm", abs(max(walls) - thickness) <= tol),
        _check("cavity_volume" + suffix, "volume", cavity.Volume, hollow, cavity_tol, "mm^3",
               abs(hollow - cavity.Volume) <= cavity_tol),
        _check("shell_like_request" + suffix, "volume", 0.0, wrong, wall_tol, "mm^3", wrong <= wall_tol,
               "difference between FreeCAD's walls and walls calculated apart from it"),
    ]  # fmt: skip


def _opening_faces(App, shape, rules, tol, fid):
    """Indices of the faces to open; every rule finds exactly one, and no two the same."""
    found = []
    for rule in rules:
        face, _ = _one_face(App, shape, rule, tol, fid)
        index = int(_face_name(shape, face)[4:]) - 1
        if index in found:
            raise _Failure(
                "INVALID_OPERATION",
                "Two opening rules of %r find the same face." % fid,
                {"reason": "face_twice", "feature_id": fid},
            )
        found.append(index)
    return found


def _face_names(indices):
    return ["Face%d" % (i + 1) for i in indices]


def _op_add_shell(App, doc, params, ctx):
    body = _get_body(doc)
    fid, tol = params["feature_id"], ctx["linear_tol"]
    if doc.getObject(fid) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % fid)
    base = body.Tip
    before = _body_solid(body)
    if base is None or before is None:
        raise _Failure(
            "INVALID_OPERATION", "A shell needs an existing solid; add a pad first."
        )
    shape, thickness = base.Shape, params["thickness"]
    inward = params["direction"] == "inward"
    opening = _opening_faces(App, shape, params["open_faces"], tol, fid)
    # first without FreeCAD's feature: it reports success for walls that meet
    hand = _shell_by_hand(App, shape, opening, thickness, inward, tol, fid)
    shell = body.newObject(_SHELL, fid)
    shell.Label = fid
    shell.Base = (base, _face_names(opening))
    shell.Value = thickness
    shell.Mode, shell.Join, shell.Intersection = "Skin", "Intersection", False
    shell.Reversed = inward  # always set: FreeCAD's own default is never used
    _store_rule(shell, {"open": params["open_faces"], "thickness": thickness,
                        "direction": params["direction"]})  # fmt: skip
    doc.recompute()
    ok_state = "Invalid" not in shell.State and not shell.Shape.isNull()
    checks = [_check("recompute_ok", "state", True, ok_state, None, "", ok_state,
                     "" if ok_state else "object state: %s" % ",".join(shell.State))]  # fmt: skip
    if ok_state:
        checks += _shell_checks(shape, shell.Shape, hand, thickness, inward, ctx)
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    after = _body_solid(body)
    box = after.BoundBox
    return {
        "feature_id": fid,
        "feature_type": "shell",
        "geometry": {
            "valid": True,
            "solid_count": len(after.Solids),
            "volume_mm3": after.Volume,
            "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
        },
        "validation": report,
    }


def _shell_summary(shell):
    """How a shell was made; ``form`` is ``other`` for one that the studio cannot check."""
    rule = _rule_of(shell)
    out = {
        "thickness_mm": shell.Value.Value,
        "direction": "inward" if shell.Reversed else "outward",
    }
    if rule is None or (shell.Mode, shell.Join) != ("Skin", "Intersection"):
        out["form"] = "other"
    else:
        out["open_faces"] = rule["open"]
    return out


def _set_shell_thickness(shell, value):
    """New thickness (mm), also recorded as the one that the studio gave."""
    rule = _rule_of(shell)
    shell.Value = value
    if rule is not None:
        _store_rule(shell, {**rule, "thickness": value})


def _check_shell_rules_apply(App, body, tol):
    """Before a change: thickness, direction and openings are what the studio recorded last (see ``edges``)."""
    for obj in body.Group:
        rule = _rule_of(obj) if obj.TypeId == _SHELL else None
        if rule is None:
            continue
        direction = "inward" if obj.Reversed else "outward"
        for name, same in (
            ("thickness", abs(obj.Value.Value - rule["thickness"]) <= 1e-6),
            ("direction", direction == rule["direction"]),
        ):
            if not same:
                raise _Failure(
                    "INVALID_OPERATION",
                    "The %s of %r was changed outside the studio. %s"
                    % (name, obj.Name, _SHELL_WAY_OUT),
                    {"reason": "shell_changed_outside", "feature_id": obj.Name, "parameter": name},
                )  # fmt: skip
        before = _solid_before(body, obj)
        try:
            found = _opening_faces(App, before.Shape, rule["open"], tol, obj.Name)
        except _Failure:
            found = []
        if set(_face_names(found)) != set(obj.Base[1]):
            raise _Failure(
                "INVALID_OPERATION",
                "The openings of %r are not the ones its stored rule gives, so they were changed outside the studio. %s"
                % (obj.Name, _SHELL_WAY_OUT),
                {"reason": "faces_not_by_rule", "feature_id": obj.Name},
            )


def _choose_openings_again(App, doc, before, obj, rule, tol):
    """Give a shell the faces its rules find on the solid ``before`` it; other faces than now are refused."""
    names = list(obj.Base[1])
    if rule is None:
        if any(n.startswith("?") for n in names):
            raise _Failure(
                "INVALID_OPERATION",
                "The openings of %r must be chosen again, but the file does not say how they were chosen. %s"
                % (obj.Name, _SHELL_WAY_OUT),
                {"reason": "face_rule_missing", "feature_id": obj.Name},
            )
        return
    try:
        found = _face_names(
            _opening_faces(App, before.Shape, rule["open"], tol, obj.Name)
        )
    except _Failure as failure:
        raise _Failure(failure.code, "%s %s" % (failure.message, _SHELL_WAY_OUT), failure.details)  # fmt: skip
    if {n for n in names if not n.startswith("?")} - set(found):
        raise _Failure(
            "INVALID_OPERATION",
            "After this change the rule for the openings of %r finds another face than the one it has now. %s"
            % (obj.Name, _SHELL_WAY_OUT),
            {"reason": "faces_moved", "feature_id": obj.Name},
        )
    if names != found:
        obj.Base = (before, found)
        doc.recompute()


def _shells_after_change(App, body, ctx):
    """Every shell of the studio is measured again after a change. Raises when its walls would meet."""
    checks = []
    for obj in body.Group:
        if obj.TypeId != _SHELL:
            continue
        rule, before = _rule_of(obj), _solid_before(body, obj)
        if rule is None or before is None or "Invalid" in before.State:
            continue
        opening = [int(n[4:]) - 1 for n in obj.Base[1]]
        thickness, inward = obj.Value.Value, bool(obj.Reversed)
        hand = _shell_by_hand(App, before.Shape, opening, thickness, inward, ctx["linear_tol"], obj.Name)  # fmt: skip
        if "Invalid" in obj.State or obj.Shape.isNull():
            continue  # the state check reports it
        checks += _shell_checks(before.Shape, obj.Shape, hand, thickness, inward, ctx, "_" + obj.Name)  # fmt: skip
    return checks
