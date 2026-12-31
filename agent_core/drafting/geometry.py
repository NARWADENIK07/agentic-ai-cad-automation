"""Where everything lies, in mm, from the known values; and check 10: what does not fit into the part.

The part stands on the XY plane. A round part has its axis on Z, a block its left front bottom corner at the origin (its
hollow, when the sizes of a hollow part are inside sizes). A bracket is described in ``to_part_ir``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from agent_core.drafting.vocabulary import HOLES, ROUND
from cad_engine.schemas.threads import COARSE_THREADS, nominal_diameter

KEYWAY_ANGLE = 270.0  # degrees: the negative Y axis, where the XZ plane looks
# On these faces of a hollow part "from the edges" may mean the outside or the inside edges.
EDGES_UNCLEAR = ("inside_floor", "front", "back", "left", "right")
_EPS = 1e-6
Point = tuple[float, float]


@dataclass
class Part:
    """The features of a draft with what is known about them. Values in mm, degrees or a count."""

    types: dict[str, str]
    values: dict[str, float]
    choices: dict[str, str]
    issues: dict[str, str] = field(default_factory=dict)  # field: what does not fit
    gaps: list[float] = field(default_factory=list)

    # ---- reading
    def get(self, feature: str, key: str) -> float | None:
        return self.values.get(f"{feature}.{key}")

    def choice(self, feature: str, key: str) -> str | None:
        return self.choices.get(f"{feature}.{key}")

    def of(self, *types: str) -> list[str]:
        return [f for f, t in self.types.items() if t in types]

    @property
    def base(self) -> str:
        return next(iter(self.types))

    @property
    def round(self) -> bool:
        return self.types[self.base] in ROUND

    @property
    def shell(self) -> str | None:
        return next(iter(self.of("shell")), None)

    def diameter(self, feature: str) -> float | None:
        if (d := self.get(feature, "diameter")) is not None:
            return d
        r = self.get(feature, "radius")
        return None if r is None else 2 * r

    def bore(self, feature: str) -> float | None:
        """The diameter of the hole; of a tapped one the outer diameter of the thread."""
        size = self.choice(feature, "thread")
        if self.choice(feature, "use") == "tapped":
            return nominal_diameter(size) if size in COARSE_THREADS else None
        return self.diameter(feature)

    def widest(self, feature: str) -> float | None:
        sizes = [self.bore(feature), self.get(feature, "counterbore_diameter"), self.get(feature, "countersink_diameter")]  # fmt: skip
        known = [s for s in sizes if s is not None]
        return max(known) if sizes[0] is not None else None

    # ---- the base
    def sections(self) -> list[tuple[str, float, float, float]]:
        """(feature, radius, from Z, to Z) of a round part; empty while a size is missing."""
        out, z = [], 0.0
        for f in self.of("disc", "section"):
            d, h = self.diameter(f), self.get(f, "height" if self.types[f] == "disc" else "length")  # fmt: skip
            if d is None or h is None:
                return []
            out.append((f, d / 2, z, z + h))
            z += h
        return out

    def box(self) -> tuple[Point, Point, Point] | None:
        """The outer ((x0, x1), (y0, y1), (z0, z1)) of a block or a round part."""
        if self.round:
            steps = self.sections()
            if not steps:
                return None
            r = max(s[1] for s in steps)
            size = [(-r, r), (-r, r), (0.0, steps[-1][3])]
        else:
            sizes = [self.get(self.base, k) for k in ("length", "width", "height")]
            if None in sizes:
                return None
            size = [(0.0, s) for s in sizes if s is not None]
        if self.shell and self.choice(self.shell, "sizes") == "inside":
            t, open_ = self.get(self.shell, "thickness"), self.choice(self.shell, "open_side")  # fmt: skip
            if t is None or open_ is None:
                return None
            axis, low = _SIDE[open_]
            size = [
                (a if i == axis and low else a - t, b if i == axis and not low else b + t)
                for i, (a, b) in enumerate(size)
            ]  # fmt: skip
        return size[0], size[1], size[2]

    def face(self, side: str) -> tuple[Point, Point] | None:
        """The two directions of a face of the block, in the frame of a sketch on it."""
        box = self.box()
        if box is None:
            return None
        axis = 2 if side == "inside_floor" else _SIDE[side][0]
        a, b = [box[i] for i in range(3) if i != axis]
        return a, b

    # ---- places
    def off_axis(self, feature: str) -> bool:
        """True when the feature breaks the symmetry of a round part."""
        kind = self.types[feature]
        if kind in ("hole_circle", "corner_holes", "keyway"):
            return True
        return kind in ("hole", "boss") and self.choice(feature, "position") in ("from_center", "from_corner")  # fmt: skip

    def places(self, feature: str) -> list[Point] | None:
        """The centers of a hole or boss on its face; None while something is missing."""
        kind, how = self.types[feature], self.choice(feature, "position")
        side = self.choice(feature, "on") or ("top" if self.round else None)
        if self.types[self.base] == "angle":
            return self._on_leg(feature)
        area = self.face(side) if side else None
        if area is None:
            return None
        (x0, x1), (y0, y1) = area
        if kind == "corner_holes":
            e = self.get(feature, "edge_distance")
            ends = self._walls(feature, side)
            if e is None or ends is None:
                return None
            (left, right), (low, high) = ends
            return [(x, y) for y in (y0 + low + e, y1 - high - e) for x in (x0 + left + e, x1 - right - e)]  # fmt: skip
        if self.round and kind == "hole_circle":
            how = "center"
        x, y, angle = (self.get(feature, k) for k in ("x", "y", "angle"))
        middle = ((x0 + x1) / 2, (y0 + y1) / 2)
        if how == "center":
            center = middle
        elif how == "from_corner" and x is not None and y is not None:
            walls = self._walls(feature, side)
            if walls is None:
                return None
            center = (x0 + walls[0][0] + x, y0 + walls[1][0] + y)
        elif how == "from_center" and x is not None and y is not None:
            center = (middle[0] + x, middle[1] + y)
        elif how == "from_center" and x is not None and angle is not None:
            center = _turned(middle, x, angle)
        else:
            return None
        if kind != "hole_circle":
            return [center]
        d, n, start = self.circle(feature), self.get(feature, "count"), self.get(feature, "start_angle")  # fmt: skip
        if d is None or n is None:
            return None
        if start is None:
            if f"{feature}.start_angle" not in self.choices:  # set by the convention
                return None
            start = 0.0
        return [_turned(center, d / 2, start + 360 * i / n) for i in range(int(n))]

    def _walls(self, feature: str, side: str | None) -> tuple[Point, Point] | None:
        """How far the edges that are meant lie inside the outer ones, at both ends of both directions of the face.

        None while that is not known. An open side has no wall.
        """
        if self.shell is None:
            return (0.0, 0.0), (0.0, 0.0)
        which = self.choice(feature, "corner")
        if self.types[feature] == "corner_holes" and which is None and side not in EDGES_UNCLEAR:  # fmt: skip
            which = "outside"
        t, open_ = self.get(self.shell, "thickness"), self.choice(self.shell, "open_side")  # fmt: skip
        if which is None or t is None or open_ is None or side is None:
            return None
        across = 2 if side == "inside_floor" else _SIDE[side][0]

        def wall(axis: int, low: bool) -> float:
            return 0.0 if which == "outside" or _SIDE[open_] == (axis, low) else t

        a, b = [(wall(i, True), wall(i, False)) for i in range(3) if i != across]
        return a, b

    def circle(self, feature: str) -> float | None:
        d, r = self.get(feature, "circle_diameter"), self.get(feature, "circle_radius")
        return d if d is not None else None if r is None else 2 * r

    def legs(self) -> tuple[float, float, float, float] | None:
        """(flat leg outside, upright leg outside, thickness, width) of a bracket."""
        sizes = [self.get(self.base, k) for k in ("leg_flat", "leg_upright", "thickness", "width")]  # fmt: skip
        how = self.choice(self.base, "legs_measured")
        if None in sizes or how is None:
            return None
        a, b, t, w = (s for s in sizes if s is not None)
        more = t if how == "inside" else 0.0
        return a + more, b + more, t, w

    def _on_leg(self, feature: str) -> list[Point] | None:
        legs, x, y = self.legs(), self.get(feature, "x"), self.get(feature, "y")
        on = self.choice(feature, "on")
        if legs is None or x is None or y is None or on is None:
            return None
        return [(legs[0] - x, y)] if on == "flat_leg" else [(y, legs[1] - x)]

    def keyway(self, feature: str) -> tuple[float, float, float] | None:
        """(first center, second center, radius of the shaft) of a keyway along Z."""
        w, n, d = (self.get(feature, k) for k in ("width", "length", "end_distance"))
        how, end, to = (self.choice(feature, k) for k in ("length_measured", "from_end", "distance_to"))  # fmt: skip
        steps = self.sections()
        if None in (w, n, d, how, end, to) or not steps:
            return None
        assert w is not None and n is not None and d is not None
        first = d + (w / 2 if to == "edge" else 0.0)
        second = first + (n - w if how == "overall" else n)
        if end == "last":
            first, second = steps[-1][3] - second, steps[-1][3] - first
        for _, r, low, high in steps:
            if low - _EPS <= first - w / 2 and second + w / 2 <= high + _EPS:
                return first, second, r
        self.blame(feature, "end_distance", "the keyway does not lie in one step")
        return None

    # ---- check 10
    def blame(self, feature: str, key: str, why: str) -> None:
        self.issues.setdefault(f"{feature}.{key}", why)

    def _size_key(self, feature: str) -> str:
        if self.choice(feature, "use") == "tapped":
            return "thread"
        return "radius" if self.get(feature, "radius") is not None else "diameter"

    def _place_key(self, feature: str) -> str:
        kind = self.types[feature]
        if kind == "hole_circle":
            return "circle_diameter" if self.get(feature, "circle_diameter") is not None else "circle_radius"  # fmt: skip
        if kind == "corner_holes":
            return "edge_distance"
        if self.choice(feature, "position") in (None, "center"):
            return self._size_key(feature)
        return "x"

    def check(self) -> None:
        """Fill ``issues`` and ``gaps``. A shape with a missing size is not judged."""
        for name, value in self.values.items():
            feature, key = name.split(".")
            if value <= 0 and key not in ("x", "y", "angle", "start_angle"):
                self.blame(feature, key, "it has to be more than zero")
            if key == "count" and (value != int(value) or value < 2):
                self.blame(feature, key, "it has to be a whole number of at least 2")
        if self.issues:
            return
        self._check_shell()
        self._check_bracket()
        for f in self.of(*HOLES):
            self._check_bore(f)
        for f in self.of("keyway"):
            self._check_keyway(f)
        for f in self.of("fillet", "chamfer"):
            self._check_edges(f)
        for f in self.of("corner_holes"):
            if self.get(f, "count") not in (None, 4):
                self.blame(f, "count", "a block has four corners")
        if not self.issues:
            self._check_places()

    def _check_shell(self) -> None:
        if (s := self.shell) is None:
            return
        t, side, box = self.get(s, "thickness"), self.choice(s, "open_side"), self.box()
        if t is None or side is None or box is None:
            return
        for i, (low, high) in enumerate(box):
            walls = 1 if i == _SIDE[side][0] else 2
            if walls * t >= high - low - _EPS:
                self.blame(s, "thickness", "the walls would fill the part")
        if self.choice(s, "sizes") == "inside" and any(self.choice(f, "edges") == "upright" for f in self.of("fillet", "chamfer")):  # fmt: skip
            self.blame(s, "sizes", "upright edges can only be rounded when the sizes are outside sizes")  # fmt: skip

    def _check_bracket(self) -> None:
        if self.types[self.base] != "angle" or (legs := self.legs()) is None:
            return
        if legs[2] >= min(legs[0], legs[1]) - _EPS:
            self.blame(self.base, "thickness", "the bracket would be a solid block")

    def _check_bore(self, f: str) -> None:
        bore = self.bore(f)
        entry = 0.0
        for kind in ("counterbore", "countersink"):
            wide = self.get(f, f"{kind}_diameter")
            if bore is None or wide is None:
                continue
            if wide <= bore + _EPS:
                self.blame(f, f"{kind}_diameter", f"the {kind} has to be wider than the hole")  # fmt: skip
            angle = self.get(f, "countersink_angle")
            if kind == "counterbore":
                entry = self.get(f, "counterbore_depth") or 0.0
            elif angle is not None and not 0 < angle < 180:
                self.blame(f, "countersink_angle", "it has to be between 0 and 180 degrees")  # fmt: skip
            elif angle is not None:
                entry = (wide - bore) / 2 / math.tan(math.radians(angle / 2))
        material, depth = self._material(f), self.get(f, "depth")
        if depth is not None and entry >= depth - _EPS:
            self.blame(f, "depth", "the wider part of the hole is as deep as the hole")
        if material is None:
            return
        if depth is not None and depth >= material - _EPS:
            self.blame(f, "depth", "the hole would come out on the other side")
        if entry >= material - _EPS:
            key = "counterbore_depth" if self.get(f, "counterbore_depth") else "countersink_diameter"  # fmt: skip
            self.blame(f, key, "the wider part of the hole is as deep as the material")

    def _material(self, f: str) -> float | None:
        """How thick the part is behind the face of the hole."""
        if self.types[self.base] == "angle":
            legs = self.legs()
            return None if legs is None else legs[2]
        side = self.choice(f, "on") or "top"
        box = self.box()
        if box is None or (self.of("boss") and self.widest(f) is None):
            return None
        if self.shell and side != self.choice(self.shell, "open_side"):
            wall = self.get(self.shell, "thickness")
            return wall
        if side == "top" and (boss := self.boss_under(f)):
            h = self.get(boss, "height")
            return None if h is None else h + box[2][1] - box[2][0]
        axis = _SIDE[side][0] if side != "inside_floor" else 2
        if self.round and (hit := self.step_at(f, side)) is not None:
            return hit - box[2][0] if side == "top" else box[2][1] - hit
        return box[axis][1] - box[axis][0]

    def boss_under(self, f: str) -> str | None:
        """The boss on top of which the hole starts."""
        at, r = self.places(f), self.widest(f)
        for b in self.of("boss"):
            where, d = self.places(b), self.diameter(b)
            if at and where and r and d and self.choice(b, "on") in ("top", "inside_floor"):  # fmt: skip
                if len(at) == 1 and math.dist(at[0], where[0]) + r / 2 <= d / 2 + _EPS:
                    return b
        return None

    def step_at(self, f: str, side: str) -> float | None:
        """Z of the end face of a round part that the hole starts on."""
        at, steps = self.places(f), self.sections()
        if not at or not steps:
            return None
        far = math.hypot(*at[0])
        order = reversed(steps) if side == "top" else iter(steps)
        for _, r, low, high in order:
            if far < r:
                return high if side == "top" else low
        return None

    def _check_keyway(self, f: str) -> None:
        w, d, n = (self.get(f, k) for k in ("width", "depth", "length"))
        if w is not None and n is not None and self.choice(f, "length_measured") == "overall" and n <= w + _EPS:  # fmt: skip
            self.blame(f, "length", "the keyway has to be longer than it is wide")
        at = self.keyway(f) if self.round and not self.issues else None
        if at is None or w is None or d is None:
            return
        if w >= 2 * at[2] - _EPS:
            self.blame(f, "width", "the keyway is as wide as the shaft")
        elif d >= at[2] - _EPS:
            self.blame(f, "depth", "the keyway would reach the middle of the shaft")

    def _check_edges(self, f: str) -> None:
        size = self.get(f, "radius" if self.types[f] == "fillet" else "size")
        box = self.box()
        if size is None or box is None:
            return
        flat = min(box[0][1] - box[0][0], box[1][1] - box[1][0])
        upright = self.choice(f, "edges") == "upright"
        if 2 * size >= flat - _EPS or (not upright and size >= box[2][1] - box[2][0]):
            self.blame(f, "radius" if self.types[f] == "fillet" else "size", "it does not fit on the part")  # fmt: skip

    def _check_places(self) -> None:
        """Every hole and boss lies in the material and clear of the others."""
        seen: list[tuple[str, str, Point, float]] = []
        for f in self.of(*HOLES, "boss"):
            at = self.places(f)
            size = self.diameter(f) if self.types[f] == "boss" else self.widest(f)
            if at is None or size is None:
                continue
            side = self.choice(f, "on") or "top"
            for i, p in enumerate(at):
                self._inside(f, side, p, size / 2)
                for j, q in enumerate(at[:i]):
                    if math.dist(p, q) < size - _EPS:
                        self.blame(f, "count" if self.types[f] == "hole_circle" else self._place_key(f), f"holes {j + 1} and {i + 1} overlap")  # fmt: skip
                for other, face, q, r in seen:
                    self._apart(f, side, p, size / 2, other, face, q, r)
            seen += [(f, side, p, size / 2) for p in at]

    def _inside(self, f: str, side: str, p: Point, r: float) -> None:
        if self.types[self.base] == "angle":
            legs = self.legs()
            assert legs is not None
            a, b, t, w = legs
            areas = [((t, a), (0.0, w))] if side == "flat_leg" else [((0.0, w), (t, b))]
        elif self.round:
            self._inside_round(f, side, p, r)
            return
        else:
            area = self.face(side)
            assert area is not None
            if self.shell and side == self.choice(self.shell, "open_side"):
                self.blame(f, "on", "this side of the part is open")
                return
            if self.shell and (side == "inside_floor" or self.types[f] != "boss"):
                t = self.get(self.shell, "thickness") or 0.0
                if side == "inside_floor":
                    area = ((area[0][0] + t, area[0][1] - t), (area[1][0] + t, area[1][1] - t))  # fmt: skip
            areas = [area]
        (x0, x1), (y0, y1) = areas[0]
        gap = min(p[0] - x0, x1 - p[0], p[1] - y0, y1 - p[1]) - r
        self._gap(f, gap, "it runs over the edge of the part")

    def _inside_round(self, f: str, side: str, p: Point, r: float) -> None:
        far, steps = math.hypot(*p), self.sections()
        wall = self.get(self.shell, "thickness") if self.shell else None
        if self.shell and side == self.choice(self.shell, "open_side"):
            self.blame(f, "on", "this side of the part is open")
            return
        limit = max(s[1] for s in steps)
        if self.shell and wall and side == "inside_floor":
            limit -= wall
        self._gap(f, limit - far - r, "it runs over the edge of the part")
        for _, radius, _, _ in steps:
            if self.types[f] != "boss" and far - r < radius - _EPS < far + r - 2 * _EPS and radius < limit:  # fmt: skip
                self.blame(f, self._place_key(f), "it cuts into a step of the part")

    def _apart(self, f: str, side: str, p: Point, r: float, other: str, face: str, q: Point, s: float) -> None:  # fmt: skip
        up = {"top", "bottom", "inside_floor"}
        if side != face and not {side, face} <= up:
            return
        d = math.dist(p, q)
        boss = [self.types[x] == "boss" for x in (f, other)]
        if d < _EPS and (r != s or any(boss)):
            if any(boss) and not all(boss) and (r if boss[1] else s) >= (s if boss[1] else r) - _EPS:  # fmt: skip
                self.blame(f, self._size_key(f), "the hole is wider than what it goes through")  # fmt: skip
            return
        if any(boss) and not all(boss):
            hole, foot = (r, s) if boss[1] else (s, r)
            if d + hole <= foot + _EPS:
                self.gaps.append(foot - d - hole)
                return
        self._gap(f, d - r - s, f"it cuts into {'a boss' if boss[1] else 'another hole'}")  # fmt: skip

    def _gap(self, f: str, gap: float, why: str) -> None:
        if gap <= _EPS:
            self.blame(f, self._place_key(f), why)
        else:
            self.gaps.append(gap)


# side: (axis, True when it is the low end)
_SIDE = {
    "top": (2, False), "bottom": (2, True), "front": (1, True), "back": (1, False), "left": (0, True),
    "right": (0, False),
}  # fmt: skip


def _turned(center: Point, radius: float, angle: float) -> Point:
    a = math.radians(angle)
    return center[0] + radius * math.cos(a), center[1] + radius * math.sin(a)
