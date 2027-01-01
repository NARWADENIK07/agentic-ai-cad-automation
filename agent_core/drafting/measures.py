"""What the finished part has to measure: outer size, holes and volume, worked out from the checked draft. mm, mm^3.

Only arithmetic on values that are known. Whatever cannot be worked out with certainty is ``None`` and is later shown as
not measured: holes that cross, a hole in a rounded edge, a boss that stands on a step. It is never a guess.

A hole is described as an inspection reports it: each full round wall that looks inward, with its lower end along the
positive axis. A counterbore is such a wall, both walls of a box give one each, and so is the hollow of a round part.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TypeVar

from agent_core.drafting.geometry import KEYWAY_ANGLE, Part, Point
from agent_core.drafting.vocabulary import HOLES
from cad_engine.schemas.threads import COARSE_THREADS

T = TypeVar("T")
_EPS = 1e-6
_STEPS = 2000  # strips of a sum; far finer than the volume tolerance
Span = tuple[float, float]
# side: (axis, +1 when the hole runs to larger values)
_INTO = {
    "top": (2, -1), "inside_floor": (2, -1), "bottom": (2, 1), "front": (1, 1), "back": (1, -1),
    "left": (0, 1), "right": (0, -1),
}  # fmt: skip


@dataclass(frozen=True)
class Bore:
    """A full round wall that looks inward. ``at``: the point of its axis at the lower end."""

    diameter: float
    axis: str
    at: tuple[float, float, float]
    depth: float
    hollow: bool = False


@dataclass(frozen=True)
class Measures:
    """``None`` means: not worked out. An empty list of holes means that there must be none."""

    size: tuple[float, float, float] | None
    holes: list[Bore] | None
    volume: float | None


class _Unsure(Exception):
    """Something cannot be worked out with certainty."""


def measures(part: Part) -> Measures:
    """What the part has to measure. Needs no CAD and raises nothing for a value that is missing."""
    found: list[object] = []
    for work in (lambda: _Shape(part).size(), lambda: _Shape(part).holes(), lambda: _Shape(part).volume()):  # fmt: skip
        try:
            found.append(work())
        except _Unsure:
            found.append(None)
    return Measures(*found)  # type: ignore[arg-type]


def _known(value: T | None) -> T:
    if value is None:
        raise _Unsure
    return value


@dataclass(frozen=True)
class _Corner:
    """What the four upright edges of a block lost. ``cut``: a chamfer; otherwise a radius."""

    size: float
    cut: bool = False

    def area(self, inset: float = 0.0) -> float:
        """Missing in all four corners of an outline that lies ``inset`` further in."""
        left = self.left(inset)
        return 2 * left**2 if self.cut else (4 - math.pi) * left**2

    def left(self, inset: float) -> float:
        return max(self.size - inset * (2 - math.sqrt(2) if self.cut else 1), 0.0)

    def clear(self, p: Point, r: float, x: Span, y: Span, inset: float = 0.0) -> bool:
        """A circle inside the rectangle also stays out of the missing corners."""
        size = self.left(inset)
        u, w = min(p[0] - x[0], x[1] - p[0]), min(p[1] - y[0], y[1] - p[1])
        if self.cut:
            return (u + w - size) / math.sqrt(2) >= r - _EPS
        if u >= size or w >= size:
            return True
        return math.hypot(size - u, size - w) + r <= size + _EPS


@dataclass(frozen=True)
class _Boss:
    index: int
    side: str
    axis: int
    center: Point
    radius: float
    low: float
    high: float


@dataclass(frozen=True)
class _Cut:
    """A piece of a round tool in the material. A ``cone`` leaves no full round wall."""

    axis: int
    center: Point
    diameter: float
    low: float
    high: float
    cone: bool = False


class _Shape:
    def __init__(self, part: Part) -> None:
        self.part = part
        self.order = list(part.types)
        self.angled = part.types[part.base] == "angle"

    # ---- the plain body
    def _box(self) -> tuple[Span, Span, Span]:
        if self.angled:
            a, b, _, w = _known(self.part.legs())
            return (0.0, a), (0.0, w), (0.0, b)
        return _known(self.part.box())

    def _wall(self) -> float:
        return _known(self.part.get(_known(self.part.shell), "thickness"))

    def _steps(self) -> list[tuple[float, float, float]]:
        """(radius, from Z, to Z) outside. A hollow part has one step; neighbours of one size are one."""
        box = self._box()
        if self.part.shell:
            steps = [(box[0][1], *box[2])]
            if len({round(s[1], 6) for s in self.part.sections()}) != 1:
                raise _Unsure
            return steps
        out: list[tuple[float, float, float]] = []
        for _, r, low, high in self.part.sections():
            if out and abs(out[-1][0] - r) < _EPS:
                out[-1] = (r, out[-1][1], high)
            else:
                out.append((r, low, high))
        return out

    def _cavity(self) -> tuple[Span, Span, Span] | None:
        """The hollow as a box. Of a round part it is the box round the cylinder."""
        if self.part.shell is None:
            return None
        t = self._wall()
        axis, sign = _INTO[_known(self.part.choice(self.part.shell, "open_side"))]
        spans = [(a + t, b - t) for a, b in self._box()]
        low, high = self._box()[axis]
        spans[axis] = (low, high - t) if sign > 0 else (low + t, high)
        return spans[0], spans[1], spans[2]

    def _corner(self) -> _Corner:
        """Only one feature may have changed the upright edges."""
        found = [f for f in self.part.of("fillet", "chamfer") if _known(self.part.choice(f, "edges")) == "upright"]  # fmt: skip
        if not found:
            return _Corner(0.0)
        if len(found) > 1 or self.part.round or self.angled:
            raise _Unsure
        return _Corner(self._edge_size(found[0]), self.part.types[found[0]] == "chamfer")  # fmt: skip

    def _edge_size(self, f: str) -> float:
        return _known(self.part.get(f, "radius" if self.part.types[f] == "fillet" else "size"))  # fmt: skip

    def _outline(self, side: str) -> tuple[float, bool] | None:
        """(size, cut) of the rounded or cut outline of the top or the bottom."""
        found = [f for f in self.part.of("fillet", "chamfer") if _known(self.part.choice(f, "edges")) == f"{side}_outline"]  # fmt: skip
        if not found:
            return None
        if len(found) > 1 or self.angled:
            raise _Unsure
        if any(self.part.choice(b, "on") == side for b in self.part.of("boss")):
            raise _Unsure  # the outline of which face is meant: that of the part or that of the boss
        size = self._edge_size(found[0])
        box = self._box()
        ends = self._steps() if self.part.round else [(0.0, *box[2])]
        _, low, high = ends[-1 if side == "top" else 0]
        other = [f for f in self.part.of("fillet", "chamfer") if (self.part.choice(f, "edges") or "").endswith("outline")]  # fmt: skip
        if sum(self._edge_size(f) for f in other) >= high - low - _EPS:
            raise _Unsure
        if self.part.shell and size >= self._wall() - _EPS:
            raise _Unsure
        corner = self._corner()
        if corner.size and corner.left(size) <= _EPS:
            raise _Unsure
        return size, self.part.types[found[0]] == "chamfer"

    def _rim(self, side: str) -> float:
        """How far from the outline a face is no longer flat."""
        edge = self._outline(side)
        return edge[0] if edge else 0.0

    # ---- what a straight line meets
    def _body(self, axis: int, p: Point, r: float) -> list[Span]:
        """The material along a round rod, without bosses. Unsure when the rod leaves the body at its side."""
        if self.angled:
            return self._leg(axis, p, r)
        if self.part.round:
            if axis != 2:
                raise _Unsure
            spans = self._round(math.hypot(*p), r)
        else:
            spans = self._flat(axis, p, r)
        cavity = self._cavity()
        if cavity is None:
            return spans
        x, y = (cavity[i] for i in range(3) if i != axis)
        if self.part.round:
            far, limit = math.hypot(*p), x[1]
            inside, outside = far + r <= limit + _EPS, far - r >= limit - _EPS
        else:
            inside = _within(p, r, x, y)
            corner = self._corner()
            hollow = _Corner(corner.left(self._wall()), corner.cut)
            if inside and axis == 2 and not hollow.clear(p, r, x, y):
                raise _Unsure
            outside = p[0] + r <= x[0] + _EPS or p[0] - r >= x[1] - _EPS or p[1] + r <= y[0] + _EPS or p[1] - r >= y[1] - _EPS  # fmt: skip
        if inside:
            return _without(spans, cavity[axis])
        if outside:
            return spans
        raise _Unsure

    def _leg(self, axis: int, p: Point, r: float) -> list[Span]:
        if len(self.part.of(*HOLES)) + 1 != len(self.part.types):
            raise _Unsure
        a, b, t, w = _known(self.part.legs())
        if axis == 2 and _within(p, r, (t, a), (0.0, w)):
            return [(0.0, t)]
        if axis == 0 and _within(p, r, (0.0, w), (t, b)):
            return [(0.0, t)]
        raise _Unsure

    def _round(self, far: float, r: float) -> list[Span]:
        steps = self._steps()
        spans: list[Span] = []
        for i, (radius, low, high) in enumerate(steps):
            if far - r >= radius - _EPS:
                continue
            limit = radius
            if i == len(steps) - 1:
                limit = min(limit, radius - self._rim("top"))
            if i == 0:
                limit = min(limit, radius - self._rim("bottom"))
            if far + r > limit + _EPS:
                raise _Unsure
            spans = _merged([*spans, (low, high)])
        return spans

    def _flat(self, axis: int, p: Point, r: float) -> list[Span]:
        box, corner = self._box(), self._corner()
        x, y = (box[i] for i in range(3) if i != axis)
        rims = self._rim("bottom"), self._rim("top")
        if axis == 2:
            s = max(rims)
            inner = (x[0] + s, x[1] - s), (y[0] + s, y[1] - s)
            ok = _within(p, r, *inner) and corner.clear(p, r, *inner, inset=s)
        else:  # the upright edges at its sides, the outlines above and below
            ok = _within(p, r, (x[0] + corner.size, x[1] - corner.size), (y[0] + rims[0], y[1] - rims[1]))  # fmt: skip
        if not ok:
            raise _Unsure
        return [box[axis]]

    # ---- bosses
    def _bosses(self) -> list[_Boss]:
        out: list[_Boss] = []
        for f in self.part.of("boss"):
            side, h = _known(self.part.choice(f, "on")), _known(self.part.get(f, "height"))  # fmt: skip
            center, r = _known(self.part.places(f))[0], _known(self.part.diameter(f)) / 2  # fmt: skip
            if side not in _INTO or self.angled:
                raise _Unsure
            axis, sign = _INTO[side]
            at = self._start(side, self._body(axis, center, r))
            low, high = (at, at + h) if sign < 0 else (at - h, at)
            if side == "inside_floor":
                room = _known(self._cavity())[2]
                if self.part.choice(_known(self.part.shell), "open_side") != "top" and high > room[1] - _EPS:  # fmt: skip
                    raise _Unsure
            out.append(_Boss(self.order.index(f), side, axis, center, r, low, high))
        return out

    def _start(self, side: str, spans: list[Span]) -> float:
        """The height of the face on which something starts."""
        if not spans:
            raise _Unsure
        axis, sign = _INTO[side]
        if side == "inside_floor":
            floor = _known(self._cavity())[2][0]
            return _known(next((b for a, b in spans if a < floor - _EPS <= b), None))
        return spans[0][0] if sign > 0 else spans[-1][1]

    def _material(self, f: str, side: str, p: Point, r: float) -> list[Span]:
        axis = _INTO[side][0]
        spans = self._body(axis, p, r)
        for b in self._bosses():
            if b.side == side and side not in ("top", "inside_floor"):
                raise _Unsure  # the rule of the face would find the top of the boss
            if b.axis != axis:
                if self._meets(axis, p, r, b):
                    raise _Unsure
                continue
            d = math.dist(p, b.center)
            if d >= r + b.radius - _EPS:
                continue
            if d + r > b.radius + _EPS or b.index > self.order.index(f):
                raise _Unsure  # cut at its side, or the boss would close the hole again
            spans = _merged([*spans, (b.low, b.high)])
        return spans

    @staticmethod
    def _meets(axis: int, p: Point, r: float, b: _Boss) -> bool:
        """A rod without an end and a boss across it, as boxes."""
        rod, boss = _round_box(axis, p, r, -math.inf, math.inf), _round_box(b.axis, b.center, b.radius, b.low, b.high)  # fmt: skip
        return _overlap(rod, boss)

    # ---- holes
    def _cuts(self) -> list[_Cut]:
        out: list[_Cut] = []
        for f in self.part.of(*HOLES):
            d, wide = self._drill(f), _known(self.part.widest(f))
            for p in _known(self.part.places(f)):
                out += self._one_hole(f, p, d, wide)
        self._apart(out)
        return out

    def _drill(self, f: str) -> float:
        """The bore that is made: of a tapped hole the tapping drill."""
        if self.part.choice(f, "use") == "tapped":
            size = self.part.choice(f, "thread")
            return _known(COARSE_THREADS.get(size or ""))[1]
        return _known(self.part.diameter(f))

    def _one_hole(self, f: str, p: Point, d: float, wide: float) -> list[_Cut]:
        part = self.part
        if self.angled:
            flat = _known(part.choice(f, "on")) == "flat_leg"
            axis, spans = (2 if flat else 0), self._body(2 if flat else 0, p, wide / 2)
            sign = -1 if part.choice(f, "side") == "inside" else 1
            start = spans[0][1] if sign < 0 else spans[0][0]
        else:
            side = part.choice(f, "on") or "top"
            axis, sign = _INTO[side]
            spans = self._material(f, side, p, wide / 2)
            start = self._start(side, spans)
        extent, depth = part.choice(f, "extent"), part.get(f, "depth")
        if extent == "one_wall" and part.shell:
            depth = self._wall()
        elif depth is None and extent != "through":
            raise _Unsure

        def reach(far: float) -> Span:
            return (start, start + far) if sign > 0 else (start - far, start)

        entry, cuts = 0.0, []
        if (seat := part.get(f, "counterbore_diameter")) is not None:
            entry = _known(part.get(f, "counterbore_depth"))
            cuts.append(_Cut(axis, p, seat, *reach(entry)))
        elif (seat := part.get(f, "countersink_diameter")) is not None:
            angle = _known(part.get(f, "countersink_angle"))
            entry = (seat - d) / 2 / math.tan(math.radians(angle / 2))
            cuts.append(_Cut(axis, p, seat, *reach(entry), cone=True))
        full = _without([reach(math.inf if depth is None else depth)], reach(entry))
        cuts += [_Cut(axis, p, d, a, b) for a, b in _common(full, spans)]
        return cuts

    def _apart(self, cuts: list[_Cut]) -> None:
        """Holes may share an axis. Any other contact splits their walls, which nobody can foresee from the draft."""
        for i, a in enumerate(cuts):
            for b in cuts[:i]:
                if a.axis == b.axis and math.dist(a.center, b.center) < _EPS:
                    if (a.cone or b.cone) and min(a.high, b.high) - max(a.low, b.low) > _EPS:  # fmt: skip
                        raise _Unsure
                elif a.axis == b.axis:
                    if math.dist(a.center, b.center) < (a.diameter + b.diameter) / 2 - _EPS and _cross((a.low, a.high), (b.low, b.high)):  # fmt: skip
                        raise _Unsure
                elif _overlap(_cut_box(a), _cut_box(b)):
                    raise _Unsure
        for low, high, depth, radius, _, _ in self._keyways():
            for a in cuts:
                clear = math.hypot(*a.center) + a.diameter / 2 <= radius - depth - _EPS
                if not clear and _cross((a.low, a.high), (low, high)):
                    raise _Unsure

    def _bores(self) -> list[tuple[int, Point, float, float, float]]:
        """(axis, center, diameter, from, to): of holes on one axis only the widest wall is left at each height."""
        lines: dict[tuple, list[_Cut]] = {}
        for cut in self._cuts():
            key = (cut.axis, round(cut.center[0], 6), round(cut.center[1], 6))
            lines.setdefault(key, []).append(cut)
        out = []
        for (axis, *_), cuts in lines.items():
            ends = sorted({e for cut in cuts for e in (cut.low, cut.high)})
            walls: list[tuple[float, float, float]] = []
            for low, high in zip(ends, ends[1:], strict=False):
                if high - low < _EPS:
                    continue
                here = [cut for cut in cuts if cut.low < (low + high) / 2 < cut.high]
                if not here or any(cut.cone for cut in here):
                    continue
                d = max(cut.diameter for cut in here)
                if walls and abs(walls[-1][0] - d) < _EPS and low - walls[-1][2] < _EPS:
                    walls[-1] = (d, walls[-1][1], high)
                else:
                    walls.append((d, low, high))
            out += [(axis, cuts[0].center, d, low, high) for d, low, high in walls]
        return out

    # ---- keyways
    def _keyways(self) -> list[tuple[float, float, float, float, float, float]]:
        """(from Z, to Z, depth, radius of the shaft, width, angle)"""
        out = []
        for f in self.part.of("keyway"):
            first, second, radius = _known(self.part.keyway(f))
            w, depth = _known(self.part.get(f, "width")), _known(self.part.get(f, "depth"))  # fmt: skip
            angle = self.part.get(f, "angle")
            low, high = first - w / 2, second + w / 2
            end = self._box()[2][1]
            if self.part.shell or low < self._rim("bottom") - _EPS or high > end - self._rim("top") + _EPS:  # fmt: skip
                raise _Unsure
            for other in out:
                apart = abs(((KEYWAY_ANGLE if angle is None else angle) - other[5] + 180) % 360 - 180)  # fmt: skip
                half = math.degrees(math.atan2(w / 2, radius - depth) + math.atan2(other[4] / 2, other[3] - other[2]))  # fmt: skip
                if _cross((low, high), other[:2]) and apart < half:
                    raise _Unsure
            out.append((low, high, depth, radius, w, KEYWAY_ANGLE if angle is None else angle))  # fmt: skip
        return out

    # ---- the three results
    def size(self) -> tuple[float, float, float]:
        low, high = ([s[i] for s in self._box()] for i in (0, 1))
        for b in self._bosses():
            low[b.axis], high[b.axis] = min(low[b.axis], b.low), max(high[b.axis], b.high)  # fmt: skip
        return high[0] - low[0], high[1] - low[1], high[2] - low[2]

    def holes(self) -> list[Bore]:
        self._plain()
        out = []
        for axis, center, d, low, high in self._bores():
            at = list(center)
            at.insert(axis, low)
            out.append(Bore(d, "XYZ"[axis], (at[0], at[1], at[2]), high - low))
        cavity = self._cavity()
        if cavity and self.part.round:
            (a, b), (low, high) = cavity[0], cavity[2]
            out.append(Bore(b - a, "Z", (0.0, 0.0, low), high - low, hollow=True))
        return out

    def _plain(self) -> None:
        """Ask for every edge once, so that an unclear one also leaves the holes open."""
        corner = self._corner()
        if corner.size and self.part.shell and _INTO[_known(self.part.choice(self.part.shell, "open_side"))][0] != 2:  # fmt: skip
            raise _Unsure  # how the hollow ends at an open side between two changed edges
        for side in ("top", "bottom"):
            self._outline(side)
        if self.angled and len(self.part.of(*HOLES)) + 1 != len(self.part.types):
            raise _Unsure

    def volume(self) -> float:
        self._plain()
        corner, box = self._corner(), self._box()
        x, y, z = (b - a for a, b in box)
        if self.angled:
            a, b, t, w = _known(self.part.legs())
            total = (a * t + (b - t) * t) * w
        elif self.part.round:
            total = sum(math.pi * r * r * (high - low) for r, low, high in self._steps())  # fmt: skip
        else:
            total = (x * y - corner.area()) * z
        if cavity := self._cavity():
            u, v, h = (b - a for a, b in cavity)
            total -= math.pi * (u / 2) ** 2 * h if self.part.round else (u * v - corner.area(self._wall())) * h  # fmt: skip
        for side in ("top", "bottom"):
            if edge := self._outline(side):
                total -= self._edge_loss(side, *edge)
        total += sum(math.pi * b.radius**2 * (b.high - b.low) for b in self._bosses())
        for low, high, depth, radius, width, _ in self._keyways():
            total -= _slot_in_shaft(radius, width, depth, high - low - width)
        for _, _, d, low, high in self._bores():
            total -= math.pi / 4 * d * d * (high - low)
        for cut in self._cuts():
            if cut.cone:
                total -= self._cone(cut)
        return total

    def _cone(self, cut: _Cut) -> float:
        """Narrow end: the drill of the hole that the countersink belongs to."""
        for f in self.part.of(*HOLES):
            at = self.part.places(f) or []
            if self.part.get(f, "countersink_diameter") == cut.diameter and any(math.dist(p, cut.center) < _EPS for p in at):  # fmt: skip
                a, b = cut.diameter / 2, self._drill(f) / 2
                return math.pi * (cut.high - cut.low) / 3 * (a * a + a * b + b * b)
        raise _Unsure

    def _edge_loss(self, side: str, size: float, cut: bool) -> float:
        corner = self._corner()
        if self.part.round:
            r = self._steps()[-1 if side == "top" else 0][0]
            return _peeled(lambda d: math.pi * (r - d) ** 2, size, cut)
        x, y, _ = (b - a for a, b in self._box())
        return _peeled(lambda d: (x - 2 * d) * (y - 2 * d) - corner.area(d), size, cut)


# ---- sums ------------------------------------------------------------------------------------------------
def _peeled(area: Callable[[float], float], size: float, cut: bool) -> float:
    """What is lost when an outline is cut or rounded: layer by layer, each layer a little further in."""
    full, lost = area(0.0), 0.0
    for i in range(_STEPS):
        if cut:
            inset, thick = (i + 0.5) * size / _STEPS, size / _STEPS
        else:
            turn = (i + 0.5) * math.pi / 2 / _STEPS
            inset = size * (1 - math.sin(turn))
            thick = size * math.sin(turn) * math.pi / 2 / _STEPS
        lost += (full - area(inset)) * thick
    return lost


def _slot_in_shaft(radius: float, width: float, depth: float, centers: float) -> float:
    """A keyway with round ends: strips along the shaft. ``depth`` is measured from the highest line of the shaft."""
    total, a = 0.0, width / 2
    for i in range(_STEPS):
        turn = ((i + 0.5) / _STEPS - 0.5) * math.pi
        x, thick = a * math.sin(turn), a * math.cos(turn) * math.pi / _STEPS
        total += (centers + 2 * a * math.cos(turn)) * (math.sqrt(radius**2 - x * x) - radius + depth) * thick  # fmt: skip
    return total


# ---- spans and boxes ---------------------------------------------------------------------------------------
def _within(p: Point, r: float, x: Span, y: Span) -> bool:
    return p[0] - r >= x[0] - _EPS and p[0] + r <= x[1] + _EPS and p[1] - r >= y[0] - _EPS and p[1] + r <= y[1] + _EPS  # fmt: skip


def _merged(spans: Iterable[Span]) -> list[Span]:
    out: list[Span] = []
    for low, high in sorted(spans):
        if out and low <= out[-1][1] + _EPS:
            out[-1] = (out[-1][0], max(out[-1][1], high))
        else:
            out.append((low, high))
    return out


def _without(spans: list[Span], gone: Span) -> list[Span]:
    out = [piece for a, b in spans for piece in ((a, min(b, gone[0])), (max(a, gone[1]), b))]  # fmt: skip
    return [(a, b) for a, b in out if b - a > _EPS]


def _common(a: list[Span], b: list[Span]) -> list[Span]:
    out = [(max(p[0], q[0]), min(p[1], q[1])) for p in a for q in b]
    return [(low, high) for low, high in out if high - low > _EPS]


def _cross(a: Span, b: Span) -> bool:
    return min(a[1], b[1]) - max(a[0], b[0]) > _EPS


def _round_box(axis: int, p: Point, r: float, low: float, high: float) -> list[Span]:
    spans = [(c - r, c + r) for c in p]
    spans.insert(axis, (low, high))
    return spans


def _cut_box(cut: _Cut) -> list[Span]:
    return _round_box(cut.axis, cut.center, cut.diameter / 2, cut.low, cut.high)


def _overlap(a: list[Span], b: list[Span]) -> bool:
    return all(_cross(p, q) for p, q in zip(a, b, strict=True))
