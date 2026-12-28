"""Feature recognition v0 (F22)."""

import math

from .holes import _unit_axis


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
