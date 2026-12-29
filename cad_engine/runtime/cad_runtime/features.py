"""Holes, fillets, chamfers and parameter changes (F04)."""

import math

from .common import _Failure
from .drilled import (
    _HOLE,
    _hole_checks_after_change,
    _hole_summary,
    _is_boss,
    _round_sketch,
    _shaped_hole,
)
from .holes import _bore_inside, _measure_holes
from .kept import _kept_checks, _stored_values
from .patterns import _bore_checks, _pattern_checks, _whole_bores
from .placement import _planar_face_extreme, _rule_of
from .planes import (
    _datum_summary,
    _fixed_offset,
    _follow_rules,
    _rule_checks,
    _set_datum_offset,
)
from .sketch import (
    _body_solid,
    _extrude,
    _get_body,
    _solver_status,
    _volume,
)
from .validation import _check, _report


# ---------------------------------------------------- features (F04)
# Holes, fillets, chamfers and parameter modification. Geometry is chosen by
# criteria and measured from the resulting shape; CAD-internal edge or face names
# exist only inside this file and never leave it.

_DIMENSIONAL = ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter")

_PROFILE_FEATURES = (
    "PartDesign::Pad",
    "PartDesign::Pocket",
    "PartDesign::Revolution",
    "PartDesign::Groove",
    _HOLE,
)

_CUTS = ("PartDesign::Pocket", _HOLE)

# length of a feature -> FreeCAD property
_HOLE_LENGTHS = {
    "diameter": "Diameter",
    "depth": "Depth",
    "counterbore_diameter": "HoleCutDiameter",
    "counterbore_depth": "HoleCutDepth",
    "countersink_diameter": "HoleCutDiameter",
}

_SPACINGS = {"spacing": "Offset", "spacing_2": "Offset2"}

_POSITIVE_ONLY = ("Distance", "Radius", "Diameter")

_AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}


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
    if placement.get("on"):
        where = {"on": placement["on"]}
    elif placement.get("face"):
        top = placement["face"] == "top"
        faces = _planar_face_extreme(
            shape, V(0, 0, 1 if top else -1), ctx["linear_tol"]
        )
        if not faces:
            raise _Failure("INVALID_OPERATION", "The part has no planar %s face (normal %sZ)."
                           % (placement["face"], "+" if top else "-"))  # fmt: skip
        plane, offset = "XY", (shape.BoundBox.ZMax if top else shape.BoundBox.ZMin)
        reverse = reverse != (not top)
        where = {"plane": plane, "plane_offset": offset}
    else:
        where = {"plane": placement["plane"], "plane_offset": placement.get("plane_offset", 0.0)}  # fmt: skip

    if any(params.get(k) for k in ("counterbore", "countersink", "thread")):
        return _shaped_hole(App, doc, params, ctx, where, reverse)
    radius = params["diameter"] / 2.0
    positions = params["positions"]
    sk = _round_sketch(
        App, doc, sketch_id, where, params["diameter"], positions, "diameter", ctx
    )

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
    # A position can give several bores (two flanges), and a hole across an older one cuts that in two, so
    # totals say nothing (D-089): bores that were there before, or are a piece of one, are not new.
    new = [h for h in after_holes if not any(_bore_inside(h, b, tol) for b in before_holes)]  # fmt: skip
    at_position = [0] * len(positions)
    normal = sk.Placement.Rotation.multVec(V(0, 0, 1))
    placed = []
    for i, p in enumerate(positions):
        want = sk.Placement.multVec(V(p["x"], p["y"], 0))
        best, best_d = None, None
        for h in new:
            if abs(abs(V(*h["axis"]).dot(normal)) - 1.0) > 1e-6:
                continue
            delta = V(*h["center_mm"]) - want
            delta = delta - normal * delta.dot(normal)
            if delta.Length <= tol and abs(h["diameter_mm"] - params["diameter"]) <= tol:  # fmt: skip
                at_position[i] += 1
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
    elsewhere = len(new) - sum(at_position)
    lost = sum(
        not any(_bore_inside(h, b, tol) or _bore_inside(b, h, tol) for h in after_holes)
        for b in before_holes
    )
    found = sum(n > 0 for n in at_position)
    ok_n = found == len(positions) and not elsewhere and not lost
    checks.append(_check("hole_count", "count", len(positions), found, 0, "", ok_n,
                         "" if ok_n else "positions with a new hole; new holes elsewhere: %d, earlier holes gone: %d"
                         % (elsewhere, lost)))  # fmt: skip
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
            cut.TypeId not in _CUTS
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
        and _rule_of(sk) is None  # one with a face rule follows that (D-091)
        and sk.MapMode == "FlatFace"
        and sk.AttachmentOffset.Rotation.Angle <= 1e-9
        and abs(sk.AttachmentOffset.Base.z - z) <= tol
        and not any("AttachmentOffset" in path for path, _ in sk.ExpressionEngine)
        and all(o.TypeId in _CUTS for o in sk.InList if o is not body)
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
    elif obj.TypeId in ("PartDesign::Pad", "PartDesign::Pocket") and name == (
        "height" if _is_boss(obj) else "length"
    ):
        if obj.Type != "Length":
            raise _Failure(
                "INVALID_OPERATION",
                "Feature %r has no length (type %s)." % (obj.Name, obj.Type),
            )
        old = obj.Length.Value

        def setter(v):  # noqa: E306
            obj.Length = v

        positive, read = True, lambda: obj.Length.Value
    elif obj.TypeId == _HOLE and name in _HOLE_LENGTHS:
        have = _hole_summary(obj)
        if name == "diameter" and "thread" in have:
            raise _Failure(
                "INVALID_OPERATION",
                "The bore of %r is given by its thread size." % obj.Name,
                {"reason": "set_by_thread", "feature_id": obj.Name},
            )
        if name + "_mm" not in have:
            raise _Failure(
                "NOT_FOUND", "Feature %r has no parameter %r." % (obj.Name, name)
            )
        old, positive = have[name + "_mm"], True

        def setter(v):  # noqa: E306
            setattr(obj, _HOLE_LENGTHS[name], v)
            if name == "diameter":  # the circles of the sketch only mark the places
                for i, c in enumerate(obj.Profile[0].Constraints):
                    if c.Type == "Diameter":
                        obj.Profile[0].setDatum(i, App.Units.Quantity(v, "mm"))

        read = lambda: getattr(obj, _HOLE_LENGTHS[name]).Value  # noqa: E731
    elif (
        obj.TypeId == "PartDesign::LinearPattern"
        and name in _SPACINGS
        and (name == "spacing" or obj.Occurrences2 > 1)
    ):
        old, positive = getattr(obj, _SPACINGS[name]).Value, True

        def setter(v):  # noqa: E306
            setattr(obj, _SPACINGS[name], v)

        read = lambda: getattr(obj, _SPACINGS[name]).Value  # noqa: E731
    elif obj.TypeId in _PROFILE_FEATURES:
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
    elif obj.TypeId == "PartDesign::Plane" and name == "offset":
        old, positive = _datum_summary(obj)["offset_mm"], False

        def setter(v):  # noqa: E306
            _set_datum_offset(App, obj, v)

        read = lambda: _datum_summary(obj)["offset_mm"]  # noqa: E731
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
    bores = _whole_bores(App, body, ctx["linear_tol"])
    stored = _stored_values(body)
    asked = {((sketch if sketch is not None else obj).Name, name)}
    if obj.TypeId == _HOLE and name == "diameter":
        # the circles that mark the places follow the bore; the setter above changes them
        asked |= {k for k in stored if k[0] == obj.Profile[0].Name and k[1].startswith("#") and k[1].endswith(" Diameter")}  # fmt: skip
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
    moved_planes = _follow_rules(App, doc, body, ctx)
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
            and _fixed_offset(o)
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
    checks += _rule_checks(App, body, ctx)
    checks += _hole_checks_after_change(App, body, ctx)
    checks += _kept_checks(stored, _stored_values(body), asked)
    checks += _bore_checks(bores, _whole_bores(App, body, tol))
    checks += _pattern_checks(App, doc, body, ctx)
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
    if moved_planes:
        result["moved_planes"] = moved_planes
    return result
