"""Where a hole callout goes when it stands outside the part (layout rules 2, F33 D-060).

Pure Python, sheet mm, Y up. The text stands right of the view, above it or left of it, never inside its box, and a
leader runs from the text to the rim of one hole. The place must be clear of every line and text of the sheet;
among the clear places the leader that crosses the fewest lines wins, then the shortest. The same input gives the
same place.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from engineering.drawing_engine.labels import (
    Box,
    Point,
    box_hits_line,
    boxes_meet,
    text_box,
)

GAP_MM = 2.0  # from the view's box to the end of the leader
TEXT_GAP_MM = 1.0  # from the end of the leader to the text
CLEAR_MM = 0.5  # around the text
ROOM_MM = (
    GAP_MM + TEXT_GAP_MM + 1.0
)  # what a callout needs right of the view besides its text
STEP_MM = 1.0
REACH_MM = 40.0  # how far from the hole's own row or column a place is searched
EXTRA_MM = (0.0, 5.0, 10.0)  # further out when the first column or row is taken
_FLAT = math.radians(
    15
)  # a leader closer to the hole's center lines than this is hard to tell from them


@dataclass(frozen=True)
class Place:
    """``leader`` runs from the hole's rim to the text; ``x``, ``y`` and ``anchor`` place the text's baseline."""

    leader: tuple[Point, Point]
    x: float
    y: float
    anchor: str


def text_width(text: str, size_mm: float) -> float:
    x0, _, x1, _ = text_box(0, 0, text, size_mm, "start")
    return x1 - x0


def _ends(center: Point, view: Box) -> Iterator[tuple[Point, str]]:
    """Ends of the leader outside the view, with the anchor of the text there."""
    steps = [
        k * STEP_MM * side
        for k in range(int(REACH_MM / STEP_MM) + 1)
        for side in (1, -1)
    ]
    for extra in EXTRA_MM:
        for d in steps:
            if view[1] <= center[1] + d <= view[3]:
                yield (view[2] + GAP_MM + extra, center[1] + d), "start"
                yield (view[0] - GAP_MM - extra, center[1] + d), "end"
            if view[0] <= center[0] + d <= view[2]:
                yield (center[0] + d, view[3] + GAP_MM + 2.0 + extra), "start"


def place_outside(
    text: str,
    size_mm: float,
    center: Point,
    radius: float,
    view: Box,
    *,
    area: Box,
    lines: Sequence[Sequence[Point]],
    crossable: Sequence[Sequence[Point]],
    texts: Sequence[Box],
    others: Sequence[Box],
) -> Place | None:
    """The best clear place for ``text``, or ``None``.

    ``view`` is the box of the hole's view, ``others`` those of the other views, ``area`` the part of the sheet that
    may be used. The text meets none of ``lines``, ``texts`` and ``others``. The leader meets no text; every line of
    ``crossable`` that it crosses counts against the place (one crossing, the outline, cannot be avoided).
    """
    best: tuple[tuple[int, float], Place] | None = None
    for end, anchor in _ends(center, view):
        length = math.dist(center, end)
        if length <= radius + 1.0:
            continue
        ux, uy = (end[0] - center[0]) / length, (end[1] - center[1]) / length
        slope = math.atan2(abs(uy), abs(ux))
        flat = slope < _FLAT or slope > math.pi / 2 - _FLAT
        cost = length + (REACH_MM if flat else 0.0)
        if best is not None and best[0] <= (1, cost):
            continue  # it crosses at least the outline
        x = end[0] + (TEXT_GAP_MM if anchor == "start" else -TEXT_GAP_MM)
        y = end[1] - size_mm / 3
        b = text_box(x, y, text, size_mm, anchor)
        box = (b[0] - CLEAR_MM, b[1] - CLEAR_MM, b[2] + CLEAR_MM, b[3] + CLEAR_MM)
        if (
            box[0] < area[0]
            or box[1] < area[1]
            or box[2] > area[2]
            or box[3] > area[3]
            or boxes_meet(box, view)
            or any(boxes_meet(box, o) for o in others)
            or any(boxes_meet(box, t) for t in texts)
            or any(box_hits_line(box, p) for p in lines)
        ):
            continue
        rim = (center[0] + ux * radius, center[1] + uy * radius)
        if any(box_hits_line(t, (rim, end)) for t in texts):
            continue
        start = (center[0] + ux * (radius + 0.05), center[1] + uy * (radius + 0.05))
        crossed = sum(_crosses(start, end, p) for p in crossable)
        found = ((crossed, cost), Place((rim, end), x, y, anchor))
        if best is None or found[0] < best[0]:
            best = found
    return None if best is None else best[1]


def _crosses(a: Point, b: Point, points: Sequence[Point]) -> bool:
    """True when the segment ``a``-``b`` meets the polyline."""

    def side(p: Point, q: Point, r: Point) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return any(
        side(a, b, p) * side(a, b, q) <= 0 and side(p, q, a) * side(p, q, b) <= 0
        for p, q in zip(points, points[1:])
        if p != q
    )
