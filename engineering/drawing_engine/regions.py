"""Areas enclosed by drawn edges, and hatch lines (F33 stage b, ADR D-047 addendum 1). Pure Python.

``enclosed_area`` rebuilds the regions a set of polylines encloses and sums the ones that hold a given
point. It works on what was drawn, so it does not depend on the ``Part`` slice that gives the expected area.

Method: every vertex height splits the plane into horizontal slabs. Inside a slab the edges do not start or
end, so the space between two neighbouring edges is a trapezoid (a cell). Cells that touch across a slab
border with no edge between them belong to one region. A region that reaches the outside is not enclosed.
Units are those of the input (areas in the unit squared).
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

Point = tuple[float, float]
Polyline = Sequence[Point]
_MIN = 1e-9


@dataclass(frozen=True)
class _Cell:
    v0: float
    v1: float
    low: tuple[float, float]  # u interval at v0
    high: tuple[float, float]  # u interval at v1

    @property
    def area(self) -> float:
        width = (self.low[1] - self.low[0] + self.high[1] - self.high[0]) / 2
        return width * (self.v1 - self.v0)

    def holds(self, p: Point) -> bool:
        if not self.v0 <= p[1] <= self.v1:
            return False
        t = (p[1] - self.v0) / (self.v1 - self.v0)
        left = self.low[0] + t * (self.high[0] - self.low[0])
        right = self.low[1] + t * (self.high[1] - self.low[1])
        return left < p[0] < right


def _segments(polylines: Iterable[Polyline]) -> list[tuple[Point, Point]]:
    """Segments with the lower end first; zero-length ones dropped."""
    out = []
    for poly in polylines:
        for a, b in zip(poly, poly[1:]):
            if math.dist(a, b) > _MIN:
                out.append((a, b) if a[1] <= b[1] else (b, a))
    return out


def _slabs(
    segments: list[tuple[Point, Point]],
) -> tuple[list[float], list[list[_Cell]]]:
    levels = sorted({p[1] for s in segments for p in s})
    rising = sorted((s for s in segments if s[0][1] < s[1][1]), key=lambda s: s[0][1])
    slabs: list[list[_Cell]] = []
    active: list[tuple[Point, Point]] = []
    i = 0
    for v0, v1 in zip(levels, levels[1:]):
        active = [s for s in active if s[1][1] > v0]
        while i < len(rising) and rising[i][0][1] <= v0:
            active.append(rising[i])
            i += 1
        ends = []
        for (au, av), (bu, bv) in active:
            slope = (bu - au) / (bv - av)
            ends.append((au + slope * (v0 - av), au + slope * (v1 - av)))
        ends.sort(key=lambda e: e[0] + e[1])
        slabs.append(
            [_Cell(v0, v1, (a[0], b[0]), (a[1], b[1])) for a, b in zip(ends, ends[1:])]
        )
    return levels, slabs


def cell_points(polylines: Iterable[Polyline]) -> list[Point]:
    """One interior point per cell, so every enclosed region holds at least one of them.

    The FreeCAD runtime has the same function (it cannot import this package); a test keeps them equal.
    """
    out: list[Point] = []
    for slab in _slabs(_segments(polylines))[1]:
        for c in slab:
            left, right = (c.low[0] + c.high[0]) / 2, (c.low[1] + c.high[1]) / 2
            if right - left > 1e-3 and c.v1 - c.v0 > 1e-3:
                out.append(((left + right) / 2, (c.v0 + c.v1) / 2))
    return out


def _open_length(a: float, b: float, covers: list[tuple[float, float]]) -> float:
    """Length of ``[a, b]`` not covered by ``covers`` (sorted by start)."""
    if b <= a:
        return 0.0
    free, at = 0.0, a
    for lo, hi in covers:
        if hi <= at:
            continue
        if lo >= b:
            break
        free += max(0.0, lo - at)
        at = max(at, hi)
        if at >= b:
            return free
    return free + (b - at)


def enclosed_area(
    polylines: Iterable[Polyline], inside: Iterable[Point], gap: float
) -> tuple[float | None, list[float]]:
    """``(area of the regions that hold an inside point, areas of all enclosed regions)``.

    ``gap`` is the widest opening between two edges that still counts as closed (rounding in the file).
    The first value is ``None`` when no region holds a point, or when a point lies in space that the
    edges do not enclose: then there is nothing to measure.
    """
    segments = _segments(polylines)
    levels, slabs = _slabs(segments)
    cells = [c for slab in slabs for c in slab]
    outside = len(cells)
    parent = list(range(len(cells) + 1))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    flat: dict[float, list[tuple[float, float]]] = {}
    for a, b in segments:
        if a[1] == b[1]:
            flat.setdefault(a[1], []).append((min(a[0], b[0]), max(a[0], b[0])))
    for covers in flat.values():
        covers.sort()

    index, start = [], 0
    for slab in slabs:
        index.append(range(start, start + len(slab)))
        start += len(slab)

    def row(ids: range, side: str) -> list[tuple[int, float, float]]:
        """``(cell, from, to)`` along one border, with the outside at both ends."""
        spans = [(i, *getattr(cells[i], side)) for i in ids]
        if not spans:
            return [(outside, -math.inf, math.inf)]
        return [
            (outside, -math.inf, spans[0][1]),
            *spans,
            (outside, spans[-1][2], math.inf),
        ]

    empty = [(outside, -math.inf, math.inf)]
    for k, level in enumerate(levels):
        below = row(index[k - 1], "high") if k > 0 else empty
        above = row(index[k], "low") if k < len(slabs) else empty
        covers = flat.get(level, [])
        i = j = 0
        while i < len(below) and j < len(above):
            lo, hi = max(below[i][1], above[j][1]), min(below[i][2], above[j][2])
            if hi - lo > gap and _open_length(lo, hi, covers) > gap:
                parent[find(below[i][0])] = find(above[j][0])
            if below[i][2] <= above[j][2]:
                i += 1
            else:
                j += 1

    areas: dict[int, float] = {}
    for n, c in enumerate(cells):
        areas[find(n)] = areas.get(find(n), 0.0) + c.area
    out_root = find(outside)
    enclosed = sorted(
        (a for r, a in areas.items() if r != out_root and a > gap * gap), reverse=True
    )
    chosen: set[int] = set()
    for p in inside:
        k = bisect_right(levels, p[1]) - 1
        ids = index[k] if 0 <= k < len(index) else ()
        hit = next((n for n in ids if cells[n].holds(p)), None)
        if hit is None:
            return None, enclosed
        chosen.add(find(hit))
    if not chosen or out_root in chosen:
        return None, enclosed
    return sum(areas[r] for r in chosen), enclosed


def loops_area(loops: Iterable[Polyline]) -> float:
    """Net area of closed loops: outer loops run one way, holes the other (shoelace, absolute value)."""
    total = 0.0
    for loop in loops:
        for (x0, y0), (x1, y1) in zip(loop, [*loop[1:], loop[0]]):
            total += x0 * y1 - x1 * y0
    return abs(total) / 2


def hatch_lines(loops: Sequence[Polyline], spacing: float) -> list[tuple[Point, Point]]:
    """45 degree lines inside ``loops`` (even-odd rule), ``spacing`` apart, in the units of the loops."""
    r = math.sqrt(0.5)
    # Turn the loops by -45 degrees: the hatch lines become horizontal.
    turned = [[(r * (x + y), r * (y - x)) for x, y in loop] for loop in loops]
    vs = [p[1] for loop in turned for p in loop]
    if not vs or spacing <= 0:
        return []
    out = []
    # The half step keeps a line from running along a 45 degree edge or through a symmetric corner.
    k = math.floor(min(vs) / spacing)
    while (v := (k + 0.5) * spacing) < max(vs):
        k += 1
        cuts = []
        for loop in turned:
            for (x0, y0), (x1, y1) in zip(loop, [*loop[1:], loop[0]]):
                if (y0 <= v) != (y1 <= v):
                    cuts.append(x0 + (v - y0) * (x1 - x0) / (y1 - y0))
        cuts.sort()
        for a, b in zip(cuts[::2], cuts[1::2]):
            if b - a > 1e-6:
                out.append(((r * (a - v), r * (a + v)), (r * (b - v), r * (b + v))))
    return out
