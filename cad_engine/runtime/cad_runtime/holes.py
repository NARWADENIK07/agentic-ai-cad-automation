"""Measuring the holes of a solid: position, size, depth and the sides they open to."""

import math


def _unit_axis(vec):
    """Normalise a direction and flip it so its first non-zero component is positive."""
    length = vec.Length
    out = vec * (1.0 / length)
    for c in (out.x, out.y, out.z):
        if abs(c) > 1e-9:
            return (out, False) if c > 0 else (out * -1.0, True)
    return out, False


_BORE_GAP_MM = 0.05  # walls on one axis closer than this are one bore, as in the F22 recognizer (D-089)


def _measure_holes(shape):
    """Measure holes from geometry: concave, full-circle cylindrical faces.

    Returns a list of {"diameter_mm", "center_mm" (axis point at the lower end along
    "axis"), "axis" (unit, first non-zero component positive), "depth_mm"}.

    Walls with one axis and one diameter are one hole only when they touch along the axis; bores with a gap
    between them are separate holes (D-089).

    Saved drawings refer to holes by index, so the order is fixed by history: the lowest bore of each axis comes
    first, sorted by a key that leaves out where its cylinder starts (until 2026-12-23 that was the reported
    position, F33-HOLE-Z). The other bores follow at the end of the list.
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
        base = centre.dot(axis)  # the cylinder's own parameter starts at its center
        key = (
            round(axis.x, 6) + 0.0, round(axis.y, 6) + 0.0, round(axis.z, 6) + 0.0,
            round(perp.x, 3) + 0.0, round(perp.y, 3) + 0.0, round(perp.z, 3) + 0.0,
            round(surface.Radius, 4),
        )  # fmt: skip
        entry = groups.setdefault(
            key, {"axis": axis, "perp": perp, "radius": surface.Radius, "lo": lo, "walls": []}
        )  # fmt: skip
        entry["lo"] = min(entry["lo"], lo)
        entry["walls"].append((base + lo, base + hi, u1 - u0))
    first, others = [], []
    for g in groups.values():
        axis, old = g["axis"], g["perp"] + g["axis"] * g["lo"]
        order = [round(old.x, 6), round(old.y, 6), round(old.z, 6)]
        for k, (start, end) in enumerate(_bores_of(g["walls"])):
            centre = g["perp"] + axis * start
            hole = {
                "diameter_mm": round(2.0 * g["radius"], 6),
                "center_mm": [round(centre.x, 6), round(centre.y, 6), round(centre.z, 6)],
                "axis": [round(axis.x, 6) + 0.0, round(axis.y, 6) + 0.0, round(axis.z, 6) + 0.0],
                "depth_mm": round(end - start, 6),
            }  # fmt: skip
            (others if k else first).append(((hole["axis"], order, start), hole))
    first.sort(key=lambda h: h[0][:2])
    others.sort(key=lambda h: h[0])
    return [h for _, h in first + others]


def _bores_of(walls):
    """``(start, end)`` along the axis of each full bore, lowest first. ``walls``: ``(start, end, angle)``.

    Walls that touch are one bore. It is full when the angles of its walls add up to a circle; less is a partial
    cylinder, such as a slot end.
    """
    bores = []
    for start, end, angle in sorted(walls):
        if bores and start <= bores[-1][1] + _BORE_GAP_MM:
            bores[-1][1] = max(bores[-1][1], end)
            bores[-1][2] += angle
        else:
            bores.append([start, end, angle])
    return [(s, e) for s, e, angle in bores if angle >= 2.0 * math.pi - 1e-6]


def _bore_inside(hole, other, tol):
    """True when ``hole`` is ``other`` or a piece of it: one axis, one diameter, and not longer at either end."""
    along = sum(p * q for p, q in zip(hole["axis"], other["axis"]))
    if abs(along - 1.0) > 1e-6 or abs(hole["diameter_mm"] - other["diameter_mm"]) > tol:
        return False
    delta = [p - q for p, q in zip(hole["center_mm"], other["center_mm"])]
    start = sum(d * a for d, a in zip(delta, other["axis"]))
    aside = math.sqrt(sum((d - a * start) ** 2 for d, a in zip(delta, other["axis"])))
    end = start + hole["depth_mm"]
    return aside <= tol and start >= -tol and end <= other["depth_mm"] + tol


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
