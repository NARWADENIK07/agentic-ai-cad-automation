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
    if kind != "Cylinder":
        raise _not_checkable(fid, "a face that is neither flat nor a cylinder")
    surface = face.Surface
    u0, u1, v0, v1 = face.ParameterRange
    p = face.valueAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
    radial = p - surface.Center
    radial = radial - surface.Axis * radial.dot(surface.Axis)
    out = 1.0 if _outward_at(face, p).dot(radial) > 0 else -1.0
    if surface.Radius + out * d <= 1e-6:
        return None  # smaller than the wall: nothing is left of the face
    want = face.Area * abs(d) * (1.0 + out * d / (2.0 * surface.Radius))
    for sign in (1.0, -1.0):  # which side is positive depends on the face
        piece = face.makeOffsetShape(sign * d, 1e-6, fill=True)
        if piece.Solids and abs(abs(piece.Volume) - want) <= 1e-6 * max(want, 1.0):
            return piece
    raise _not_checkable(fid, "a round face that cannot be offset by itself")


def _meeting_point(n1, d1, n2, d2):
    """Where two moved planes meet, seen from a point of their edge and square to the edge."""
    c = n1.dot(n2)
    s = 1.0 - c * c
    return n1 * ((d1 - c * d2) / s) + n2 * ((d2 - c * d1) / s)


def _edge_piece(App, Part, edge, pair, fid):
    """The part of the wall at an edge that no slab covers: its section is a quadrangle that runs along the edge."""
    (f1, d1), (f2, d2) = pair
    if d1 == 0 and d2 == 0:
        return None
    p = edge.valueAt(edge.FirstParameter)
    n1, n2 = _outward_at(f1, p), _outward_at(f2, p)
    if n1.cross(n2).Length < 1e-6:
        if d1 == d2 and n1.dot(n2) > 0:
            return None  # one face runs smoothly into the other
        raise _not_checkable(fid, "an opening that runs smoothly into a wall")
    section = _flat_piece(Part, [p, p + n1 * d1, p + _meeting_point(n1, d1, n2, d2), p + n2 * d2])  # fmt: skip
    if section is None:
        return None
    kind = type(edge.Curve).__name__
    if kind == "Line":
        return section.extrude(edge.valueAt(edge.LastParameter) - p)
    kinds = sorted(type(f.Surface).__name__ for f in (f1, f2))
    if kind == "Circle" and kinds == ["Cylinder", "Plane"]:
        flat, tube = (f1, f2) if type(f1.Surface).__name__ == "Plane" else (f2, f1)
        axis = edge.Curve.Axis
        square = abs(abs(_outward_at(flat, p).dot(axis)) - 1.0) < 1e-9
        if square and abs(abs(tube.Surface.Axis.dot(axis)) - 1.0) < 1e-9:
            turn = math.degrees(edge.LastParameter - edge.FirstParameter)
            return section.revolve(edge.Curve.Center, axis, turn)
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
    """All pieces of the wall, or None when a face is smaller than the wall. ``moves``: mm per face, 0 for an opening."""
    import Part

    faces = shape.Faces
    pieces = []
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
            pieces.append(_edge_piece(App, Part, edge, pair, fid))
        elif not edge.isSeam(pair[0][0]):
            raise _not_checkable(fid, "an edge that cannot be read")
    for vertex in shape.Vertexes:
        pieces.append(_corner_piece(App, Part, vertex.Point, around(vertex), fid))
    return [p for p in pieces if p is not None]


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
    if type(a).__name__ not in ("Plane", "Cylinder"):
        a = moved.findPlane(1e-6) or a  # a flat rim can be stored as a general surface
    kind = type(b).__name__
    if type(a).__name__ != kind:
        return False
    if kind == "Plane":
        normal = _outward_at(face, face.CenterOfMass)
        aside = (moved.CenterOfMass - face.CenterOfMass).dot(normal) - d
        return abs(abs(a.Axis.dot(normal)) - 1.0) < 1e-9 and abs(aside) < 1e-6
    u0, u1, v0, v1 = face.ParameterRange
    p = face.valueAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
    out = 1.0 if _outward_at(face, p).dot(p - b.Center) > 0 else -1.0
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
        return moves, pieces, (shape.cut(pieces) if inward else shape.fuse(pieces))

    # room: with a wall that is a little thicker, every kept face still has its wall and every opening is open
    moves, pieces, room = build(thickness + tol / 2.0)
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
    _, _, result = build(thickness)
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
    a, b = solid.BoundBox, (base if inward else base.fuse(wall)).BoundBox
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
    _store_rule(shell, {"open": params["open_faces"]})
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


def _check_shell_rules_apply(App, body, tol):
    """Before a change: the stored rules must still give the faces that a shell opens (see ``edges``)."""
    for obj in body.Group:
        rule = _rule_of(obj) if obj.TypeId == _SHELL else None
        if rule is None:
            continue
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
