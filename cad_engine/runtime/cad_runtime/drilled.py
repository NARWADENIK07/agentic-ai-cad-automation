"""Holes with a counterbore, a countersink or a thread, and round bosses (F38, D-092).

A thread is data on a bore of the tapping-drill size; no thread is modeled.
"""

import math

from .common import _Failure
from .holes import _bore_inside, _measure_holes
from .placement import _one_face
from .sketch import (
    _body_solid,
    _extrude,
    _get_body,
    _looks_away,
    _op_create_sketch,
)
from .validation import _check, _exact_box, _report


_KIND_PROPERTY = "CADStudioKind"

_HOLE = "PartDesign::Hole"


def _round_sketch(App, doc, sketch_id, where, diameter, positions, name, ctx):
    """A sketch of equal circles, each held by ``x<i>`` and ``y<i>``. Without ``name`` the size is no parameter."""
    geometry, constraints = [], []
    for i, p in enumerate(positions):
        geometry.append(
            {"type": "circle", "center": {"x": p["x"], "y": p["y"]}, "radius": diameter / 2.0}
        )  # fmt: skip
        center = {"geometry": i, "part": "center"}
        for axis in ("x", "y"):
            constraints.append(
                {"type": "distance", "name": axis + str(i), "value": p[axis], "a": center, "axis": axis}
            )  # fmt: skip
        first, edge = {"geometry": 0, "part": "edge"}, {"geometry": i, "part": "edge"}
        if i == 0:
            constraints.append({"type": "diameter", "name": name, "value": diameter, "a": first})  # fmt: skip
        else:
            constraints.append({"type": "equal", "a": first, "b": edge})
    _op_create_sketch(
        App,
        doc,
        {
            "sketch_id": sketch_id,
            **where,
            "geometry": geometry,
            "constraints": constraints,
        },
        ctx,
    )
    return doc.getObject(sketch_id)


def _centers(sk):
    """The circle centers of ``sk`` in the coordinates of the part."""
    return [
        sk.Placement.multVec(g.Center)
        for i, g in enumerate(sk.Geometry)
        if type(g).__name__ == "Circle" and not sk.getConstruction(i)
    ]


def _axis_offset(point, hole_point, normal):
    """Distance (mm) between two lines along ``normal``."""
    delta = hole_point - point
    return (delta - normal * delta.dot(normal)).Length


# ------------------------------------------------------------------ holes
def _hole_summary(obj):
    """C15 parameters of a hole feature. ``form`` is ``other`` for one the studio does not make."""
    cut, threaded = str(obj.HoleCutType), bool(obj.Threaded)
    through = obj.DepthType == "ThroughAll"
    out = {"form": "plain", "through_all": through}
    out["drill_mm" if threaded else "diameter_mm"] = obj.Diameter.Value
    if not through:
        out["depth_mm"] = obj.Depth.Value
    if threaded:
        out["thread"] = {"size": str(obj.ThreadSize).split("x")[0]}
        if obj.ThreadDepthType == "Dimension":
            out["thread"]["depth_mm"] = obj.ThreadDepth.Value
    known = (
        not obj.Tapered
        and not obj.ModelThread
        and (through or obj.DrillPoint == "Flat")
        and str(obj.ThreadType) == ("ISOMetricProfile" if threaded else "None")
    )
    if cut == "Counterbore":
        out.update(
            form="counterbore",
            counterbore_diameter_mm=obj.HoleCutDiameter.Value,
            counterbore_depth_mm=obj.HoleCutDepth.Value,
        )
    elif cut == "Countersink":
        out.update(
            form="countersink",
            countersink_diameter_mm=obj.HoleCutDiameter.Value,
            countersink_angle_deg=obj.HoleCutCountersinkAngle.Value,
        )
    elif cut != "None":
        known = False
    if not known:
        out["form"] = "other"
    out["reversed"] = bool(obj.Reversed)
    return out


def _cone_depth(spec, bore):
    half = math.radians(spec["countersink_angle_deg"] / 2.0)
    return (spec["countersink_diameter_mm"] - bore) / 2.0 / math.tan(half)


def _hole_sizes_problem(spec):
    """What is wrong with the sizes of a hole, or an empty text."""
    bore = spec.get("diameter_mm", spec.get("drill_mm"))
    depth, wide, down = spec.get("depth_mm"), None, 0.0
    if spec["form"] == "counterbore":
        wide, down = spec["counterbore_diameter_mm"], spec["counterbore_depth_mm"]
    elif spec["form"] == "countersink":
        wide = spec["countersink_diameter_mm"]
        down = _cone_depth(spec, bore)
    if wide is not None and wide <= bore:
        return "the %s is not wider than the bore" % spec["form"]
    if depth is not None and down >= depth:
        return "the %s is as deep as the hole" % spec["form"]
    thread_depth = spec.get("thread", {}).get("depth_mm")
    if depth is not None and thread_depth is not None and thread_depth > depth:
        return "the thread is deeper than the hole"
    return ""


def _hole_tool(sk, spec, into, reach):
    """The material the holes take, built apart from PartDesign, as one shape."""
    import Part

    bore = spec.get("diameter_mm", spec.get("drill_mm")) / 2.0
    pieces = []
    for point in _centers(sk):
        pieces.append(Part.makeCylinder(bore, spec.get("depth_mm", reach), point, into))
        if spec["form"] == "counterbore":
            pieces.append(
                Part.makeCylinder(
                    spec["counterbore_diameter_mm"] / 2.0,
                    spec["counterbore_depth_mm"],
                    point,
                    into,
                )
            )
        elif spec["form"] == "countersink":
            wide = spec["countersink_diameter_mm"] / 2.0
            pieces.append(
                Part.makeCone(wide, bore, _cone_depth(spec, 2.0 * bore), point, into)
            )
    return pieces[0].fuse(pieces[1:]) if len(pieces) > 1 else pieces[0]


def _hole_volumes(App, obj, spec):
    """``(volume of our own tool, what it shares with the solid before, what is really gone)`` in mm^3."""
    before, sk = obj.BaseFeature.Shape, obj.Profile[0]
    normal = sk.Placement.Rotation.multVec(App.Vector(0, 0, 1))
    into = normal * (1.0 if spec["reversed"] else -1.0)
    box = before.BoundBox
    reach = box.DiagonalLength + (sk.Placement.Base - box.Center).Length + 1.0
    reach += max((p - sk.Placement.Base).Length for p in _centers(sk))
    tool = _hole_tool(sk, spec, into, reach)
    return tool.Volume, tool.common(before).Volume, before.Volume - obj.Shape.Volume


def _rim_radius(spec):
    """Radius (mm) of the widest circle of a hole at its opening; for a thread at least its outer diameter."""
    wide = spec.get("counterbore_diameter_mm", spec.get("countersink_diameter_mm"))
    if wide is None and "thread" in spec:
        wide = float(spec["thread"]["size"][1:])
    return (wide or spec.get("diameter_mm", spec.get("drill_mm"))) / 2.0


def _rim_circle(point, normal, radius):
    import Part

    return Part.makeCircle(radius, point, normal)


def _rim_wall(shape, circle, tol):
    """Distance (mm) from ``circle`` to the nearest edge of the flat face of ``shape`` it lies on.

    0.0 when it crosses or touches an edge, or lies on no face. The rule of D-092 point 10: a rim is whole when
    this wall is larger than ``tol``.
    """
    curve = circle.Curve
    on_rim = circle.valueAt(circle.FirstParameter)
    for face in shape.Faces:
        surface = face.Surface
        if type(surface).__name__ != "Plane":
            continue
        if abs(abs(surface.Axis.dot(curve.Axis)) - 1.0) > 1e-6:
            continue
        if abs((curve.Center - surface.Position).dot(surface.Axis)) > tol:
            continue
        wall = min(circle.distToShape(edge)[0] for edge in face.Edges)
        # a circle that meets no edge is wholly on the face or wholly beside it
        if wall > tol and face.isInside(on_rim, tol, True):
            return wall
    return 0.0


def _rim_walls(App, obj, spec, tol):
    """The wall at the rim of each position of a hole feature, on the solid before it."""
    sk, radius = obj.Profile[0], _rim_radius(spec)
    normal = sk.Placement.Rotation.multVec(App.Vector(0, 0, 1))
    shape = obj.BaseFeature.Shape
    return [_rim_wall(shape, _rim_circle(p, normal, radius), tol) for p in _centers(sk)]


def _bore_end(holes, point, into, bore, tol):
    """How far (mm) from the opening the bore at ``point`` runs without a gap, or None."""
    ends = []
    for h in holes:
        start, axis = into * 0, into * 0
        start.x, start.y, start.z = h["center_mm"]
        axis.x, axis.y, axis.z = h["axis"]
        if abs(abs(axis.dot(into)) - 1.0) > 1e-6 or abs(h["diameter_mm"] - bore) > tol:
            continue
        if _axis_offset(point, start, into) > tol:
            continue
        pair = [(p - point).dot(into) for p in (start, start + axis * h["depth_mm"])]
        ends.append((min(pair), max(pair)))
    return min(ends)[1] if ends else None


def _closest(points):
    """Smallest distance (mm) between two of ``points``, or None."""
    gaps = [(a - b).Length for i, a in enumerate(points) for b in points[:i]]
    return min(gaps) if gaps else None


def _places_check(name, points, width, more):
    """Places of one feature lie at least ``width`` apart; for holes by more than ``more`` (D-092, rules 1 and 4)."""
    gap = _closest(points)
    if gap is None:
        return []
    apart = gap > width + more if more else gap >= width - 1e-6
    return [_check("places_apart_" + name, "dimension", width, gap, 1e-6, "mm", apart,
                   "" if apart else "two places of the feature overlap or have no wall between them")]  # fmt: skip


def _hole_checks_after_change(App, body, ctx):
    """The holes of the studio's own forms still take what their sizes say (after a parameter change)."""
    checks, tol = [], ctx["linear_tol"]
    for obj in body.Group:
        if _is_boss(obj) and "Invalid" not in obj.State and obj.Profile:
            radii = [g.Radius for g in obj.Profile[0].Geometry if type(g).__name__ == "Circle"]  # fmt: skip
            if radii:
                checks += _places_check(obj.Name, _centers(obj.Profile[0]), 2.0 * max(radii), 0.0)  # fmt: skip
            continue
        if obj.TypeId != _HOLE or "Invalid" in obj.State or obj.BaseFeature is None:
            continue
        spec = _hole_summary(obj)
        if spec["form"] == "other" or not obj.Profile or not _centers(obj.Profile[0]):
            continue
        problem = _hole_sizes_problem(spec)
        checks.append(_check("hole_sizes_" + obj.Name, "state", True, not problem, None, "", not problem, problem))  # fmt: skip
        if problem:
            continue
        points = _centers(obj.Profile[0])
        checks += _places_check(obj.Name, points, 2.0 * _rim_radius(spec), tol)
        thread_depth = spec.get("thread", {}).get("depth_mm")
        if thread_depth is not None:
            normal = obj.Profile[0].Placement.Rotation.multVec(App.Vector(0, 0, 1))
            into = normal * (1.0 if spec["reversed"] else -1.0)
            holes = _measure_holes(obj.Shape)
            ends = [_bore_end(holes, p, into, spec["drill_mm"], tol) for p in points]
            end = None if None in ends else min(ends)
            checks.append(_thread_check(obj.Name, thread_depth, end, tol))
        full, share, gone = _hole_volumes(App, obj, spec)
        vol_tol = max(full, 1.0) * ctx["volume_rel"]
        checks.append(_check("hole_volume_" + obj.Name, "volume", share, gone, vol_tol, "mm^3",
                             abs(gone - share) <= vol_tol))  # fmt: skip
    return checks


def _thread_settings(obj):
    """``[size, depth in mm or None]`` as FreeCAD holds it now, or None without a thread."""
    thread = _hole_summary(obj).get("thread")
    return None if thread is None else [thread["size"], thread.get("depth_mm")]


def _same_thread(a, b):
    """FreeCAD shortens a thread by itself when the bore gets shorter, so both parts are compared."""
    if a is None or b is None:
        return a is b
    if a[0] != b[0] or (a[1] is None) != (b[1] is None):
        return False
    return a[1] is None or abs(a[1] - b[1]) <= 1e-6


def _thread_check(name, depth, end, tol):
    fits = end is not None and depth <= end + tol
    return _check("thread_depth_%s" % name, "dimension", depth, end, tol, "mm", fits,
                  "" if fits else "the thread is deeper than its bore in the part")  # fmt: skip


def _thread_name(feature, thread):
    """FreeCAD's name of the coarse size, such as ``M8x1.25``."""
    for name in feature.getEnumerationsOfProperty("ThreadSize"):
        size, _, pitch = name.partition("x")
        if size == thread["size"] and abs(float(pitch) - thread["pitch"]) <= 1e-9:
            return name
    raise _Failure(
        "CAPABILITY_UNSUPPORTED", "FreeCAD has no thread size %s." % thread["size"]
    )


def _measured_cones(App, shape, point, normal, tol):
    """``[(diameter of the rim, included angle in degrees)]`` of the cones about ``point`` with a full round rim."""
    found = {}
    for face in shape.Faces:
        surface = face.Surface
        if type(surface).__name__ != "Cone":
            continue
        if abs(abs(surface.Axis.dot(normal)) - 1.0) > 1e-6:
            continue
        if _axis_offset(point, surface.Apex, normal) > tol:
            continue
        key = (
            round(2.0 * abs(math.degrees(surface.SemiAngle)), 6),
            round((surface.Apex - point).dot(normal), 4),
        )
        arcs = found.setdefault(key, {})
        for edge in face.Edges:
            if type(edge.Curve).__name__ == "Circle":
                radius = round(edge.Curve.Radius, 6)
                turn = edge.LastParameter - edge.FirstParameter
                arcs[radius] = arcs.get(radius, 0.0) + turn
    out = []
    for (angle, _), arcs in found.items():
        # only full circles count: a rim that is cut off by an edge of the part has the radius, but not the turn
        whole = [r for r, turn in arcs.items() if turn >= 2.0 * math.pi - 1e-6]
        if whole and max(whole) == max(arcs):
            out.append((2.0 * max(whole), angle))
    return out


def _nearest(values, want):
    return min(values, key=lambda v: abs(v - want)) if values else None


def _shaped_hole(App, doc, params, ctx, where, reverse):
    """``add_hole`` with a counterbore, a countersink or a thread: one ``PartDesign::Hole`` for all positions."""
    V, body, tol = App.Vector, _get_body(doc), ctx["linear_tol"]
    fid, positions = params["feature_id"], params["positions"]
    before = _body_solid(body)
    thread, depth = params.get("thread"), params.get("depth")
    bore = thread["tapping_drill"] if thread else params["diameter"]
    sk = _round_sketch(App, doc, fid + "_sketch", where, bore, positions, "", ctx)
    feature = body.newObject(_HOLE, fid)
    feature.Label = fid
    feature.Profile = sk
    if thread:
        feature.ThreadType = "ISOMetricProfile"
        feature.ThreadSize = _thread_name(feature, thread)
        feature.Threaded = True
        feature.ModelThread = False
    else:
        feature.ThreadType = "None"
        feature.Diameter = bore
    if params.get("counterbore"):
        feature.HoleCutType = "Counterbore"
        feature.HoleCutCustomValues = True
        feature.HoleCutDiameter = params["counterbore"]["diameter"]
        feature.HoleCutDepth = params["counterbore"]["depth"]
    elif params.get("countersink"):
        feature.HoleCutType = "Countersink"
        feature.HoleCutCustomValues = True
        feature.HoleCutDiameter = params["countersink"]["diameter"]
        feature.HoleCutDepth = 0
        feature.HoleCutCountersinkAngle = params["countersink"]["angle"]
    feature.DrillPoint = "Flat"
    if depth is None:
        feature.DepthType = "ThroughAll"
    else:
        feature.DepthType = "Dimension"
        feature.Depth = depth
    if thread and thread.get("depth") is not None:
        feature.ThreadDepthType = "Dimension"
        feature.ThreadDepth = thread["depth"]
    feature.Reversed = reverse != _looks_away(App, sk)
    doc.recompute()

    ok_state = "Invalid" not in feature.State
    after = _body_solid(body) if ok_state else None
    checks = [
        _check("recompute_ok", "state", True, ok_state, None, "", ok_state,
               "" if ok_state else "object state: %s" % ",".join(feature.State)),
        _check("shape_present", "state", True, after is not None, None, "", after is not None),
    ]  # fmt: skip
    placed, holes = [], []
    if after is not None:
        # the sizes that were asked for, not what FreeCAD says about its own feature
        spec = {
            "form": "plain",
            "reversed": bool(feature.Reversed),
            "diameter_mm": bore,
        }
        if depth is not None:
            spec["depth_mm"] = depth
        cut, sink = params.get("counterbore"), params.get("countersink")
        if cut:
            spec.update(form="counterbore", counterbore_diameter_mm=cut["diameter"], counterbore_depth_mm=cut["depth"])  # fmt: skip
        if sink:
            spec.update(form="countersink", countersink_diameter_mm=sink["diameter"], countersink_angle_deg=sink["angle"])  # fmt: skip
        rim = _rim_radius({**spec, "thread": thread} if thread else spec)
        full, share, gone = _hole_volumes(App, feature, spec)
        # a blind hole has to lie in the material with its whole volume, as in the plain form
        want = share if depth is None else full
        vol_tol = max(want, 1.0) * ctx["volume_rel"]
        valid, solids = bool(after.isValid()), len(after.Solids)
        checks += [
            _check("shape_valid", "state", True, valid, None, "", valid),
            _check("solid_count", "count", 1, solids, 0, "", solids == 1),
            _check("volume_removed", "volume", want, gone, vol_tol, "mm^3",
                   gone > vol_tol and abs(gone - want) <= vol_tol),
        ]  # fmt: skip
        checks += _places_check(fid, _centers(sk), 2.0 * rim, tol)
        if thread:
            asked, made = [thread["size"], thread.get("depth")], _thread_settings(feature)  # fmt: skip
            same = _same_thread(asked, made)
            checks.append(_check("thread_as_requested", "state", asked, made, None, "", same,
                                 "" if same else "FreeCAD changed the thread"))  # fmt: skip
        holes, old = _measure_holes(after), _measure_holes(before)
        new = [h for h in holes if not any(_bore_inside(h, b, tol) for b in old)]
        normal = sk.Placement.Rotation.multVec(V(0, 0, 1))
        found, used = 0, set()
        for i, p in enumerate(positions):
            point = sk.Placement.multVec(V(p["x"], p["y"], 0))

            def dimension(name, want, got):  # noqa: B023
                passed = got is not None and abs(got - want) <= tol
                checks.append(_check("%s_%d" % (name, i), "dimension", want, got, tol, "mm", passed))  # fmt: skip  # noqa: B023

            along = [
                h for h in new if abs(abs(V(*h["axis"]).dot(normal)) - 1.0) <= 1e-6
            ]
            aside = [_axis_offset(point, V(*h["center_mm"]), normal) for h in along]
            here = [h for h, d in zip(along, aside) if d <= tol]
            used.update(id(h) for h in here)
            size = _nearest([h["diameter_mm"] for h in here], bore)
            found += size is not None and abs(size - bore) <= tol
            dimension("hole_diameter", bore, size)
            dimension("hole_position", 0.0, min(aside) if aside else None)
            if cut:
                wide = _nearest([h["diameter_mm"] for h in here], cut["diameter"])
                dimension("counterbore_diameter", cut["diameter"], wide)
                deep = [h["depth_mm"] for h in here if abs(h["diameter_mm"] - cut["diameter"]) <= tol]  # fmt: skip
                dimension("counterbore_depth", cut["depth"], _nearest(deep, cut["depth"]))  # fmt: skip
            if sink:
                cones = _measured_cones(App, after, point, normal, tol)
                best = min(cones, key=lambda c: abs(c[0] - sink["diameter"])) if cones else (None, None)  # fmt: skip
                dimension("countersink_diameter", sink["diameter"], best[0])
                ok_angle = best[1] is not None and abs(best[1] - sink["angle"]) <= 0.01
                checks.append(_check("countersink_angle_%d" % i, "dimension", sink["angle"], best[1], 0.01, "deg", ok_angle))  # fmt: skip
            wall = _rim_wall(before, _rim_circle(point, normal, rim), tol)
            checks.append(_check("rim_whole_%d" % i, "dimension", tol, wall, None, "mm", wall > tol,
                                 "wall between the rim and the nearest edge; it must be larger than expected"))  # fmt: skip
            if thread and thread.get("depth") is not None:
                into = normal * (1.0 if spec["reversed"] else -1.0)
                end = _bore_end(here, point, into, bore, tol)
                checks.append(_thread_check(i, thread["depth"], end, tol))
            measured = [h for h in here if abs(h["diameter_mm"] - bore) <= tol]
            placed.append({"index": i, "requested_mm": [p["x"], p["y"]], "measured": measured[0] if measured else None})  # fmt: skip
        elsewhere = len(new) - len(used)
        lost = sum(
            not any(_bore_inside(h, b, tol) or _bore_inside(b, h, tol) for h in holes)
            for b in old
        )
        ok_n = found == len(positions) and not elsewhere and not lost
        checks.append(_check("hole_count", "count", len(positions), found, 0, "", ok_n,
                             "" if ok_n else "positions with a new hole; new holes elsewhere: %d, earlier holes gone: %d"
                             % (elsewhere, lost)))  # fmt: skip
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    box = _exact_box(after)
    result = {
        "feature_id": fid,
        "feature_type": "hole",
        "sketch_id": sk.Name,
        "hole": _hole_summary(feature),
        "geometry": {
            "valid": True,
            "solid_count": len(after.Solids),
            "volume_mm3": after.Volume,
            "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
        },
        "holes": holes,
        "placed": placed,
        "validation": report,
    }
    return result


# ----------------------------------------------------------------- bosses
def _is_boss(obj):
    """A pad the studio made as a boss. The mark comes from the document, so only the one known word counts."""
    return (
        obj.TypeId == "PartDesign::Pad" and getattr(obj, _KIND_PROPERTY, "") == "boss"
    )


def _measured_pins(point, out, shape):
    """``[(diameter, start, end, mm beside point)]`` of the full round outer walls along ``out``.

    ``start`` and ``end`` are lengths along ``out`` from ``point``.
    """
    walls = {}
    for face in shape.Faces:
        surface = face.Surface
        if type(surface).__name__ != "Cylinder":
            continue
        if abs(abs(surface.Axis.dot(out)) - 1.0) > 1e-6:
            continue
        aside = _axis_offset(point, surface.Center, out)
        u0, u1, v0, v1 = face.ParameterRange
        middle = face.valueAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
        normal = face.normalAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
        foot = surface.Center + out * (middle - surface.Center).dot(out)
        if (middle - foot).dot(normal) <= 0:  # the wall of a hole
            continue
        ends = [(face.valueAt(u0, v) - point).dot(out) for v in (v0, v1)]
        key = (round(surface.Radius, 4), round(min(ends), 3), round(max(ends), 3), round(aside, 6))  # fmt: skip
        walls[key] = walls.get(key, 0.0) + (u1 - u0)
    return [(2.0 * r, a, b, d) for (r, a, b, d), turn in walls.items() if turn >= 2.0 * math.pi - 1e-6]  # fmt: skip


def _op_add_boss(App, doc, params, ctx):
    import Part

    V, body, tol = App.Vector, _get_body(doc), ctx["linear_tol"]
    fid, positions = params["feature_id"], params["positions"]
    sketch_id, diameter, height = fid + "_sketch", params["diameter"], params["height"]
    before = _body_solid(body)
    if before is None:
        raise _Failure(
            "INVALID_OPERATION", "A boss needs an existing solid; add a pad first."
        )
    for name in (fid, sketch_id):
        if doc.getObject(name) is not None:
            raise _Failure("CONFLICT", "An object named %r already exists." % name)
    face, level = _one_face(App, before, params["on"], tol, fid)
    # the places from the request itself: x and y run along the positive axes of the face (D-091), not from the sketch
    k = "XYZ".index(params["on"]["normal"][1])
    wanted_places = []
    for p in positions:
        place = [p["x"], p["y"]]
        place.insert(k, level)
        wanted_places.append(V(*place))
    sk = _round_sketch(App, doc, sketch_id, {"on": params["on"]}, diameter, positions, "diameter", ctx)  # fmt: skip
    out = sk.Placement.Rotation.multVec(V(0, 0, 1))
    if _looks_away(App, sk):
        out = out * -1.0
    before_volume, area = before.Volume, math.pi * diameter**2 / 4.0
    footprints = [
        Part.Face(Part.Wire(Part.makeCircle(diameter / 2.0, p, out))).common(face).Area
        for p in _centers(sk)
    ]
    data = _extrude(App, doc, {"feature_id": fid, "sketch_id": sketch_id, "length": height}, ctx, "pad")  # fmt: skip
    after = _body_solid(body)
    checks = list(data["validation"]["checks"])
    want = len(positions) * area * height
    vol_tol, added = max(want, 1.0) * ctx["volume_rel"], after.Volume - before_volume
    checks.append(_check("boss_volume", "volume", want, added, vol_tol, "mm^3", abs(added - want) <= vol_tol))  # fmt: skip
    for i, point in enumerate(_centers(sk)):
        area_tol = max(area, 1.0) * ctx["volume_rel"]
        stands = footprints[i] >= area - area_tol
        checks.append(_check("boss_on_face_%d" % i, "area", area, footprints[i], area_tol, "mm^2", stands,
                             "" if stands else "the foot of the boss does not lie wholly on the face"))  # fmt: skip
        # a boss on a cylinder of its own size is one wall with it, so only the upper end is compared
        walls = [p for p in _measured_pins(point, out, after) if p[1] <= tol < p[2]]
        pins = [p for p in walls if p[3] <= tol]
        round_ones = [p for p in _measured_pins(wanted_places[i], out, after)
                      if p[1] <= tol < p[2] and abs(p[0] - diameter) <= tol]  # fmt: skip
        beside = min((p[3] for p in round_ones), default=None)
        at_place = beside is not None and beside <= tol
        checks.append(_check("boss_position_%d" % i, "dimension", 0.0, beside, tol, "mm", at_place,
                             "" if at_place else "the boss is not where it was asked for"))  # fmt: skip
        size = _nearest([p[0] for p in pins], diameter)
        top = _nearest([p[2] for p in pins if abs(p[0] - diameter) <= tol], height)
        for name, wanted, got in (
            ("diameter", diameter, size),
            ("height", height, top),
        ):
            passed = got is not None and abs(got - wanted) <= tol
            checks.append(_check("boss_%s_%d" % (name, i), "dimension", wanted, got, tol, "mm", passed))  # fmt: skip
    report = _report(checks)
    if report["status"] != "pass":
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": report},
        )
    pad = doc.getObject(fid)
    pad.addProperty("App::PropertyString", _KIND_PROPERTY, "CADStudio", "What the studio made here")  # fmt: skip
    setattr(pad, _KIND_PROPERTY, "boss")
    doc.recompute()
    data.update(feature_type="boss", sketch_id=sketch_id, validation=report)
    return data
