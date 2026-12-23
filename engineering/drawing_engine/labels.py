"""Boxes of sheet texts and whether they meet lines or other boxes (F33, D-048 addendum 8).

Pure Python, sheet mm, Y up. A text's width is an **estimate** (``CHAR_WIDTH`` per character, a little wider
than a Helvetica digit): the viewer's font decides the real width.
"""

from __future__ import annotations

from collections.abc import Sequence

CHAR_WIDTH = 0.6  # of the font size
ASCENT = 0.75
DESCENT = 0.2
_EPS = 1e-9

Box = tuple[float, float, float, float]  # (x0, y0, x1, y1)
Point = tuple[float, float]


def text_box(x: float, y: float, text: str, size_mm: float, anchor: str) -> Box:
    """Estimated box of one line of text; ``y`` is its baseline."""
    width = len(text) * CHAR_WIDTH * size_mm
    left = x - {"start": 0.0, "middle": 0.5, "end": 1.0}[anchor] * width
    return (left, y - DESCENT * size_mm, left + width, y + ASCENT * size_mm)


def boxes_meet(a: Box, b: Box) -> bool:
    """True when the boxes share area (touching edges do not count)."""
    return (
        a[0] < b[2] - _EPS
        and b[0] < a[2] - _EPS
        and a[1] < b[3] - _EPS
        and b[1] < a[3] - _EPS
    )


def box_hits_line(box: Box, points: Sequence[Point]) -> bool:
    """True when any segment of the polyline passes through the inside of the box."""
    return any(_segment(box, p, q) for p, q in zip(points, points[1:]))


def _segment(box: Box, p: Point, q: Point) -> bool:
    """Clip the segment to the box (Liang-Barsky)."""
    t0, t1 = 0.0, 1.0
    for axis in (0, 1):
        lo, hi = box[axis] + _EPS, box[axis + 2] - _EPS
        d = q[axis] - p[axis]
        if abs(d) < _EPS:
            if not lo < p[axis] < hi:
                return False
            continue
        a, b = (lo - p[axis]) / d, (hi - p[axis]) / d
        t0, t1 = max(t0, min(a, b)), min(t1, max(a, b))
        if t0 >= t1:
            return False
    return True
