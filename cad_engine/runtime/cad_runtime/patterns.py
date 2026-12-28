"""Linear and polar patterns and the mirror (F38, D-092).

FreeCAD calls a pattern good also when copies miss the part, overlap or hang loose. So each copy is calculated
here: the material that the original added or removed, moved to its place, and compared with the solid.
"""

from .common import _Failure
from .drilled import _HOLE, _axis_offset, _centers
from .holes import _measure_holes
from .sketch import _PLANE_ROLES, _get_body, _resolve_plane
from .turned import _turn_axis, _turn_summary
from .validation import _check, _report


_PATTERN_TYPES = {
    "PartDesign::LinearPattern": "linear_pattern",
    "PartDesign::PolarPattern": "polar_pattern",
    "PartDesign::Mirrored": "mirror",
}

_TURNED_TYPES = ("PartDesign::Revolution", "PartDesign::Groove")

_ADDING_TYPES = ("PartDesign::Pad", "PartDesign::Revolution")

_REPEATABLE = (*_ADDING_TYPES, "PartDesign::Pocket", "PartDesign::Groove", _HOLE)


def _origin_axis(body, name):
    for feature in body.Origin.OriginFeatures:
        if feature.Role == name + "_Axis":
            return feature
    raise _Failure("EXECUTION_FAILED", "The body has no %s axis." % name)


def _axis_name(link):
    role = getattr(link[0], "Role", "") if link else ""
    return role[0] if role in ("X_Axis", "Y_Axis", "Z_Axis") else None


def _pattern_summary(body, obj):
    """C15 parameters of a pattern or mirror, or None for one that the studio does not make."""
    kind = _PATTERN_TYPES[obj.TypeId]
    names = {o.Name for o in obj.Originals}
    out = {"features": [o.Name for o in body.Group if o.Name in names]}
    known = bool(names) and all(o.TypeId in _REPEATABLE for o in obj.Originals)
    if getattr(obj, "TransformMode", "Features") != "Features":
        return None
    if kind == "mirror":
        plane = obj.MirrorPlane[0] if obj.MirrorPlane else None
        roles = {v: k for k, v in _PLANE_ROLES.items()}
        name = roles.get(getattr(plane, "Role", ""))
        if name is None and getattr(plane, "TypeId", "") == "PartDesign::Plane":
            name = plane.Name
        out["plane"] = name
        return out if known and name else None
    if kind == "polar_pattern":
        axis = _axis_name(obj.Axis)
        if axis is not None:
            out["axis"] = axis
        else:
            turned = [
                o
                for o in body.Group
                if o.TypeId in _TURNED_TYPES
                and o.ReferenceAxis
                and obj.Axis
                and o.ReferenceAxis[0] is obj.Axis[0]
                and list(o.ReferenceAxis[1]) == list(obj.Axis[1])
            ]
            if not turned:
                return None
            out["axis_of"] = turned[0].Name
        out.update(
            angle_deg=obj.Angle.Value, count=obj.Occurrences, reversed=bool(obj.Reversed)
        )  # fmt: skip
        return out if known and obj.Mode == "Extent" else None
    for tail, end in (("", ""), ("2", "_2")):
        count = getattr(obj, "Occurrences" + tail)
        if tail and count < 2:
            break
        axis = _axis_name(getattr(obj, "Direction" + tail))
        if axis is None or getattr(obj, "Mode" + tail) != "Spacing":
            return None
        if any(s != -1.0 for s in getattr(obj, "Spacings" + tail)):
            return None  # single distances, set by hand in FreeCAD
        out["axis" + end] = axis
        out["spacing%s_mm" % end] = getattr(obj, "Offset" + tail).Value
        out["count" + end] = count
        out["reversed" + end] = bool(getattr(obj, "Reversed" + tail))
    return out if known else None


def _copy_moves(App, doc, body, spec):
    """One function for each copy (not the original) that puts a shape in its place."""
    if "plane" in spec:
        place = _resolve_plane(doc, body, spec["plane"]).Placement
        normal = place.Rotation.multVec(App.Vector(0, 0, 1))
        return [lambda s: s.mirror(place.Base, normal)]
    if "angle_deg" in spec:
        if "axis" in spec:
            point = App.Vector(0, 0, 0)
            direction = App.Vector(*[1.0 if spec["axis"] == n else 0.0 for n in "XYZ"])
        else:
            turned = doc.getObject(spec["axis_of"])
            axis = _turn_summary(turned)["axis"]
            point, direction = _turn_axis(App, turned.Profile[0], axis, turned.Name)
        full = abs(spec["angle_deg"] - 360.0) <= 1e-9
        step = spec["angle_deg"] / (spec["count"] if full else spec["count"] - 1)
        step = -step if spec.get("reversed") else step

        def turn(angle):
            def move(shape):
                copy = shape.copy()
                copy.rotate(point, direction, angle)
                return copy

            return move

        return [turn(step * i) for i in range(1, spec["count"])]

    def shift(vector):
        return lambda s: s.translated(vector)

    ways = []
    for end in ("", "_2"):
        if "axis" + end not in spec:
            ways.append([App.Vector(0, 0, 0)])
            continue
        step = spec["spacing%s_mm" % end] * (-1.0 if spec.get("reversed" + end) else 1.0)  # fmt: skip
        unit = App.Vector(*[1.0 if spec["axis" + end] == n else 0.0 for n in "XYZ"])
        ways.append([unit * (step * i) for i in range(spec["count" + end])])
    places = [a + b for b in ways[1] for a in ways[0]]
    return [shift(v) for v in places[1:]]


def _material_of(feature):
    """``(adds, shape)``: what ``feature`` itself added to the part or took from it."""
    adds, base = feature.TypeId in _ADDING_TYPES, feature.BaseFeature
    if base is None:
        return adds, feature.Shape
    if adds:
        return adds, feature.Shape.cut(base.Shape)
    return adds, base.Shape.cut(feature.Shape)


def _shared_volume(a, b):
    return a.common(b).Volume if a.BoundBox.intersect(b.BoundBox) else 0.0


def _list_of(copies):
    return ("copy %d" if len(copies) == 1 else "copies %s") % (
        copies[0] if len(copies) == 1 else ", ".join(str(c) for c in copies[:10])
    )


def _misses_text(past_edge, outside):
    """Say which copies are partly in the material and which are not in it at all."""
    parts = []
    if past_edge:
        verb = "runs" if len(past_edge) == 1 else "run"
        parts.append("%s %s past the edge of the part's material" % (_list_of(past_edge), verb))  # fmt: skip
    if outside:
        verb = "is" if len(outside) == 1 else "are"
        parts.append("%s %s completely outside the part's material" % (_list_of(outside), verb))  # fmt: skip
    return "; ".join(parts)


def _copy_checks(App, doc, body, obj, spec, ctx, suffix=""):
    """The C14 checks of all copies. Raises when a copy misses the part, overlaps, hangs loose or differs.

    Copies are numbered from 1; the original is not one of them.
    """
    start = solid = obj.BaseFeature.Shape
    moves = _copy_moves(App, doc, body, spec)
    misses, overlaps, loose, moved, added = set(), set(), set(), 0.0, []
    touching = set()  # copies of which at least a part cuts material
    for name in spec["features"]:
        adds, material = _material_of(doc.getObject(name))
        volume = material.Volume
        tol = max(volume, 1.0) * ctx["volume_rel"]
        copies = [move(material) for move in moves]
        moved += volume * len(copies)
        for k, copy in enumerate(copies, 1):
            if adds:
                if _shared_volume(copy, solid) > tol:
                    overlaps.add(k)
            else:
                shared = _shared_volume(copy, solid)
                if shared > tol:
                    touching.add(k)
                if shared < volume - tol:
                    on_original = _shared_volume(copy, material) > tol
                    (overlaps if on_original else misses).add(k)
            for other in copies[: k - 1]:
                if _shared_volume(copy, other) > tol:
                    overlaps.add(k)
                    break
        if adds:
            added += list(enumerate(copies, 1))
        solid = solid.fuse(copies) if adds else solid.cut(copies)
    parts = sorted(solid.Solids, key=lambda s: s.Volume, reverse=True)
    for k, copy in added:
        if any(_shared_volume(copy, part) > 1e-6 for part in parts[1:]):
            loose.add(k)

    result = obj.Shape
    valid, solids = bool(result.isValid()), len(result.Solids)
    vol_tol = max(moved, 1.0) * ctx["volume_rel"]
    want, got = solid.Volume - start.Volume, result.Volume - start.Volume
    aside = result.cut(solid).Volume + solid.cut(result).Volume
    checks = [
        _check("copies_in_part" + suffix, "state", [], sorted(misses), None, "", not misses,
               "copies that do not have their full volume in the part"),
        _check("copies_apart" + suffix, "state", [], sorted(overlaps), None, "", not overlaps,
               "copies that overlap the part or another copy"),
        _check("copies_attached" + suffix, "state", [], sorted(loose), None, "", not loose,
               "copies that hang loose"),
        _check("pattern_volume" + suffix, "volume", want, got, vol_tol, "mm^3", abs(got - want) <= vol_tol),
        _check("copies_like_original" + suffix, "volume", 0.0, aside, vol_tol, "mm^3", aside <= vol_tol,
               "difference between FreeCAD's result and the copies calculated apart from it"),
        _check("pattern_valid" + suffix, "state", True, valid, None, "", valid),
        _check("pattern_solids" + suffix, "count", 1, solids, 0, "", solids == 1),
    ]  # fmt: skip
    report = _report(checks)
    if report["status"] == "pass":
        return checks
    details = {"validation": report, "feature_id": obj.Name}
    if misses:
        past_edge, outside = sorted(misses & touching), sorted(misses - touching)
        details.update(
            reason="copy_misses_part",
            copies=sorted(misses),
            copies_past_edge=past_edge,
            copies_outside=outside,
        )
        message = "%r is refused: %s." % (obj.Name, _misses_text(past_edge, outside))
        raise _Failure("GEOMETRY_VALIDATION_FAILED", message, details)
    for found, reason, one, many in (
        (
            overlaps,
            "copy_overlaps",
            "overlaps the part or another copy",
            "overlap the part or another copy",
        ),
        (loose, "copy_loose", "hangs loose", "hang loose"),
    ):
        if found:
            details.update(reason=reason, copies=sorted(found))
            message = "%r is refused: %s %s." % (obj.Name, _list_of(sorted(found)), one if len(found) == 1 else many)  # fmt: skip
            break
    else:
        details["reason"] = "copy_differs"
        message = (
            "%r is refused: a copy would change the part in another way than its original does."
            % obj.Name
        )
    raise _Failure("GEOMETRY_VALIDATION_FAILED", message, details)


def _whole_bores(App, body, tol):
    """``{feature: [diameter of the whole round bore at each circle, or None]}``.

    For holes of our own forms, and for round cuts that a pattern repeats: copies that all run over the edge just as
    their original does look right when they are only compared with it.
    """
    repeated = {
        o.Name
        for p in body.Group
        if p.TypeId in _PATTERN_TYPES
        for o in p.Originals
        if o.TypeId == "PartDesign::Pocket"
    }
    out = {}
    for obj in body.Group:
        if obj.TypeId != _HOLE and obj.Name not in repeated:
            continue
        sk = obj.Profile[0] if obj.Profile else None
        if sk is None or "Invalid" in obj.State or not obj.Shape.Solids:
            continue
        normal = sk.Placement.Rotation.multVec(App.Vector(0, 0, 1))
        holes = [
            h
            for h in _measure_holes(obj.Shape)
            if abs(abs(App.Vector(*h["axis"]).dot(normal)) - 1.0) <= 1e-6
        ]
        circles = [g for i, g in enumerate(sk.Geometry)
                   if type(g).__name__ == "Circle" and not sk.getConstruction(i)]  # fmt: skip
        found = []
        for point, circle in zip(_centers(sk), circles):
            want = obj.Diameter.Value if obj.TypeId == _HOLE else 2.0 * circle.Radius
            whole = any(
                abs(h["diameter_mm"] - want) <= tol
                and _axis_offset(point, App.Vector(*h["center_mm"]), normal) <= tol
                for h in holes
            )
            found.append(want if whole else None)
        out[obj.Name] = found
    return out


def _bore_checks(before, after):
    """A bore that was whole before a change is whole after it. Raises when one now runs over an edge."""
    checks = []
    for name, bores in after.items():
        was = before.get(name, [])
        lost = [i for i, (a, b) in enumerate(zip(was, bores)) if a is not None and b is None]  # fmt: skip
        checks.append(_check("bores_whole_" + name, "state", [], lost, None, "", not lost))  # fmt: skip
        if lost:
            raise _Failure(
                "GEOMETRY_VALIDATION_FAILED",
                "The change is refused: %r would no longer lie wholly in the part." % name,
                {"validation": _report(checks), "reason": "hole_runs_off", "feature_id": name},
            )  # fmt: skip
    return checks


def _pattern_checks(App, doc, body, ctx):
    """Every copy of every pattern again, after something in the part changed."""
    checks = []
    for obj in body.Group:
        if obj.TypeId not in _PATTERN_TYPES or obj.BaseFeature is None:
            continue
        used = [obj, obj.BaseFeature, *obj.Originals]
        if any("Invalid" in o.State for o in used):
            continue  # reported by the state check
        spec = _pattern_summary(body, obj)
        if spec is not None:
            checks += _copy_checks(App, doc, body, obj, spec, ctx, "_" + obj.Name)
    return checks


def _repeat(App, doc, params, ctx, type_id, spec, setup):
    body, fid = _get_body(doc), params["feature_id"]
    if doc.getObject(fid) is not None:
        raise _Failure("CONFLICT", "An object named %r already exists." % fid)
    originals = []
    for name in params["features"]:
        obj = doc.getObject(name)
        if obj is None or obj not in body.Group:
            raise _Failure("NOT_FOUND", "Feature %r does not exist in the body." % name)
        if obj.TypeId not in _REPEATABLE:
            raise _Failure(
                "INVALID_OPERATION",
                "Feature %r cannot be repeated: only pads, pockets, holes, bosses, revolves and grooves can."
                % name,
                {"reason": "feature_not_repeatable", "feature_id": name},
            )
        originals.append(obj)
    order = [o.Name for o in body.Group]
    originals.sort(key=lambda o: order.index(o.Name))
    spec = {"features": [o.Name for o in originals], **spec}
    feature = body.newObject(type_id, fid)
    feature.Label = fid
    feature.Originals = originals
    setup(body, feature)
    # FreeCAD does not make a pattern the end of the body by itself: its copies would be missing from the part
    body.Tip = feature
    doc.recompute()
    ok_state = "Invalid" not in feature.State and bool(feature.Shape.Solids)
    checks = [
        _check("recompute_ok", "state", True, ok_state, None, "", ok_state,
               "" if ok_state else "object state: %s" % ",".join(feature.State))
    ]  # fmt: skip
    if not ok_state:
        raise _Failure(
            "GEOMETRY_VALIDATION_FAILED",
            "Geometry validation failed.",
            {"validation": _report(checks)},
        )
    checks += _copy_checks(App, doc, body, feature, spec, ctx)
    shape = body.Shape
    box = shape.BoundBox
    return {
        "feature_id": fid,
        "feature_type": _PATTERN_TYPES[type_id],
        "pattern": spec,
        "copies": len(_copy_moves(App, doc, body, spec)),
        "geometry": {
            "valid": True,
            "solid_count": len(shape.Solids),
            "volume_mm3": shape.Volume,
            "bounding_box_mm": {"x": box.XLength, "y": box.YLength, "z": box.ZLength},
        },
        "validation": _report(checks),
    }


def _op_add_linear_pattern(App, doc, params, ctx):
    ways, spec = params["directions"], {}
    for way, end in zip(ways, ("", "_2")):
        spec["axis" + end] = way["axis"]
        spec["spacing%s_mm" % end] = way["spacing"]
        spec["count" + end] = way["count"]
        spec["reversed" + end] = bool(way.get("reversed"))

    def setup(body, feature):
        for way, tail in zip(ways, ("", "2")):
            setattr(feature, "Direction" + tail, (_origin_axis(body, way["axis"]), [""]))  # fmt: skip
            setattr(feature, "Mode" + tail, "Spacing")
            setattr(feature, "Offset" + tail, way["spacing"])
            setattr(feature, "Occurrences" + tail, way["count"])
            # -1 means "as Offset"; FreeCAD puts 0 there for the second direction, which drops its copies
            setattr(feature, "Spacings" + tail, [-1.0] * (way["count"] - 1))
            setattr(feature, "Reversed" + tail, bool(way.get("reversed")))

    return _repeat(App, doc, params, ctx, "PartDesign::LinearPattern", spec, setup)


def _op_add_polar_pattern(App, doc, params, ctx):
    spec = {k: params[k] for k in ("axis", "axis_of") if params.get(k)}
    spec.update(angle_deg=params["angle"], count=params["count"], reversed=bool(params.get("reversed")))  # fmt: skip
    turned = None
    if "axis_of" in spec:
        turned = doc.getObject(spec["axis_of"])
        if turned is None or turned.TypeId not in _TURNED_TYPES:
            raise _Failure(
                "NOT_FOUND", "There is no revolve or groove %r." % spec["axis_of"]
            )

    def setup(body, feature):
        feature.Axis = (
            turned.ReferenceAxis if turned else (_origin_axis(body, spec["axis"]), [""])
        )
        feature.Mode = "Extent"
        feature.Angle = params["angle"]
        feature.Occurrences = params["count"]
        feature.Reversed = spec["reversed"]

    return _repeat(App, doc, params, ctx, "PartDesign::PolarPattern", spec, setup)


def _op_add_mirror(App, doc, params, ctx):
    def setup(body, feature):
        feature.MirrorPlane = (_resolve_plane(doc, body, params["plane"]), [""])

    spec = {"plane": params["plane"]}
    return _repeat(App, doc, params, ctx, "PartDesign::Mirrored", spec, setup)
