"""Automatic layout of a whole sheet: plain views, sections, details and the scale (F33 Step 4, F33-2D).

Pure Python, sheet mm, origin at the lower-left corner, Y up. ``layout.place_views`` (F33 2c, and the F24
output behind it) is not used or changed here.

Every view gets a **reserved box**: its own box plus the room its caption, dimension lines, labels and cut
arrows need (``Room``). Automatic positions keep reserved boxes ``CLEAR_MM`` apart and inside the usable area
(above the title block, below the notes). Order: the plain views as one block in the arrangement of the
projection, then sections, details, and the isometric view last. The same input gives the same layout.

* A section goes beside its base view, on the side the cut arrows point to; if that is taken, to the free spot
  nearest to it.
* A detail goes to the free spot nearest its anchor.
* The front, top and side views always line up: next to one with a given position the others have one place.
* A position given by the person wins. It is checked by the rules of the finished sheet: the reserved box inside
  the usable area (``view_outside_sheet``) and no two view boxes overlapping (``views_overlap``).
* Nothing is dropped: a view with no free spot is ``views_do_not_fit`` with its id.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from engineering.drawing_engine.callouts import ROOM_MM as CALLOUT_ROOM_MM
from engineering.drawing_engine.layout import (
    Box,
    LayoutError,
    view_extent,
)
from engineering.drawing_engine.models import (
    CAPTION_MM,
    STANDARD_SCALES,
    Projection,
    usable_rect,
)
from engineering.drawing_engine.primitives import (
    COLUMN_MM,
    CUT_ARROW_MM,
    CUT_OVERRUN_MM,
    DIM_OFFSET_MM,
    DIM_STEP_MM,
    TEXT_MM,
    column_mm,
)
from engineering.drawing_engine.standards import arrangement

CLEAR_MM = 8.0  # between two reserved boxes
GRID_MM = 5.0  # free spots are searched on this grid
EDGE_MM = 3.0  # smallest room on every side of a view
LABEL_MM = (
    15.0  # room for the text of a vertical dimension, or a diameter label past the edge
)
_EPS = 1e-6
Point = tuple[float, float]


@dataclass(frozen=True)
class Room:
    """What a view needs outside its own box, in sheet mm. It does not shrink with the scale."""

    left: float = EDGE_MM
    bottom: float = EDGE_MM
    right: float = EDGE_MM
    top: float = CAPTION_MM

    def around(self, center: Point, size: Point) -> Box:
        (cx, cy), (w, h) = center, size
        return (
            cx - w / 2 - self.left,
            cy - h / 2 - self.bottom,
            cx + w / 2 + self.right,
            cy + h / 2 + self.top,
        )


@dataclass(frozen=True)
class SheetView:
    """One view to place. ``direction`` is what the view shows (a section or detail has one as well).

    ``toward`` (section): the cut arrows as a unit vector on the base view. ``anchor_mm`` (detail): the
    anchor's place in the base view, in view units. ``detail_mm`` (detail): the drawn diameter on the sheet.
    """

    id: str
    kind: Literal["orthographic", "isometric", "section", "detail"]
    direction: str
    base_view: str | None = None
    toward: Point = (0.0, 0.0)
    anchor_mm: Point = (0.0, 0.0)
    detail_mm: float = 0.0


@dataclass(frozen=True)
class SheetLayout:
    """The chosen scale and the sheet center of every view, by view id.

    ``sizes`` (width, height) and ``rooms`` are what the positions were checked with, ``area`` the usable area
    ``(x0, y0, x1, y1)``; all sheet mm.
    """

    scale: float
    centers: dict[str, Point] = field(default_factory=dict)
    sizes: dict[str, Point] = field(default_factory=dict)
    rooms: dict[str, Room] = field(default_factory=dict)
    area: Box | None = None


def isometric_extent(size_mm: Sequence[float]) -> Point:
    """Width and height (model mm) of the box around the isometric view of a box-shaped extent."""
    x, y, z = size_mm
    return (x + y) / math.sqrt(2), (x + y) / math.sqrt(6) + z * math.sqrt(2 / 3)


def dimension_room(
    views: Sequence[SheetView],
    dimensions: Iterable[tuple[str, str, str | None]],
    column: float = COLUMN_MM,
    callouts: Mapping[str, float] | None = None,
) -> dict[str, Room]:
    """The room of each view. ``dimensions`` holds ``(view id, kind, axis)`` for every planned dimension.

    Horizontal dimensions stack below a view and vertical ones to its left, as ``primitives`` draws them;
    ``column`` is the distance between two vertical ones (``primitives.column_mm``). ``callouts`` is the width of the
    longest hole callout that stands right of a view (layout rules 2, D-060).
    """
    stacks = {v.id: {"x": 0, "y": 0, "diameter": 0} for v in views}
    for view_id, kind, axis in dimensions:
        if view_id in stacks:
            stacks[view_id]["diameter" if kind == "diameter" else axis or "x"] += 1
    rooms = {}
    for v in views:
        n = stacks[v.id]
        room = {"left": EDGE_MM, "bottom": EDGE_MM, "right": EDGE_MM, "top": CAPTION_MM}
        if n["y"]:
            room["left"] = DIM_OFFSET_MM + column * (n["y"] - 1) + LABEL_MM
        if n["x"]:
            room["bottom"] = DIM_OFFSET_MM + DIM_STEP_MM * (n["x"] - 1) + EDGE_MM
        if n["diameter"]:
            wide = (callouts or {}).get(v.id, 0.0)
            room["right"] = max(LABEL_MM, wide + CALLOUT_ROOM_MM if wide else 0.0)
        for cut in (s for s in views if s.kind == "section" and s.base_view == v.id):
            for side in room:
                room[side] = max(room[side], CUT_OVERRUN_MM + TEXT_MM)
            side = (
                ("right" if cut.toward[0] > 0 else "left")
                if abs(cut.toward[0]) > abs(cut.toward[1])
                else ("top" if cut.toward[1] > 0 else "bottom")
            )
            room[side] = max(room[side], CUT_ARROW_MM + 2 * TEXT_MM)
        rooms[v.id] = Room(**room)
    return rooms


def _size(view: SheetView, size_mm: Sequence[float], scale: float) -> Point:
    if view.kind == "detail":
        return (view.detail_mm, view.detail_mm)
    if view.kind == "isometric":
        w, h = isometric_extent(size_mm)
    else:
        w, h = view_extent(dict(zip("xyz", size_mm, strict=True)), view.direction)
    return (w * scale, h * scale)


def _union(boxes: Iterable[Box]) -> Box:
    x0, y0, x1, y1 = zip(*boxes, strict=True)
    return (min(x0), min(y0), max(x1), max(y1))


def _inside(box: Box, area: Box) -> bool:
    return (
        box[0] >= area[0] - _EPS
        and box[1] >= area[1] - _EPS
        and box[2] <= area[2] + _EPS
        and box[3] <= area[3] + _EPS
    )


def _closer_than(a: Box, b: Box, gap: float) -> bool:
    return (
        a[0] < b[2] + gap - _EPS
        and b[0] < a[2] + gap - _EPS
        and a[1] < b[3] + gap - _EPS
        and b[1] < a[3] + gap - _EPS
    )


def _block(
    plain: Sequence[SheetView],
    sizes: Mapping[str, Point],
    rooms: Mapping[str, Room],
    projection: Projection,
) -> dict[str, Point]:
    """Centers of the plain views relative to the front view (or the top view without one)."""
    arr = arrangement(projection)
    by_dir = {v.direction: v for v in plain}
    main = by_dir.get("front") or by_dir.get("top") or plain[0]
    centers = {main.id: (0.0, 0.0)}
    own = rooms[main.id].around((0.0, 0.0), sizes[main.id])
    for v in plain:
        if v.id == main.id:
            continue
        w, h = sizes[v.id]
        room = rooms[v.id]
        if v.direction == "top":
            above = arr.top == "above_front"
            y = (
                own[3] + CLEAR_MM + room.bottom + h / 2
                if above
                else own[1] - CLEAR_MM - room.top - h / 2
            )
            centers[v.id] = (0.0, y)
        else:
            side = arr.right_side if v.direction == "right" else arr.left_side
            x = (
                own[2] + CLEAR_MM + room.left + w / 2
                if side == "right_of_front"
                else own[0] - CLEAR_MM - room.right - w / 2
            )
            centers[v.id] = (x, 0.0)
    return centers


def _grid(low: float, high: float) -> list[float]:
    """The grid values from ``low`` to ``high``."""
    first, last = (
        math.ceil((low - _EPS) / GRID_MM),
        math.floor((high + _EPS) / GRID_MM),
    )
    return [n * GRID_MM for n in range(first, last + 1)]


def _free_spot(
    target: Point, size: Point, room: Room, taken: Sequence[Box], area: Box
) -> Point | None:
    """The free point nearest ``target``: on the grid, or in line with the target. ``None`` without one."""
    box = room.around(target, size)
    if _inside(box, area) and not any(_closer_than(box, t, CLEAR_MM) for t in taken):
        return target
    # Limits of the center, so that the reserved box stays inside.
    zero = room.around((0.0, 0.0), size)
    x_lo, x_hi = area[0] - zero[0], area[2] - zero[2]
    y_lo, y_hi = area[1] - zero[1], area[3] - zero[3]
    if x_lo > x_hi + _EPS or y_lo > y_hi + _EPS:
        return None
    rows = _grid(y_lo, y_hi)
    if y_lo <= target[1] <= y_hi:
        rows.append(target[1])  # in line with the preferred place, even off the grid
    best: tuple[float, float, float] | None = None
    for y in rows:
        # Centers x that would come too close to something, as open intervals.
        blocked = [
            (t[0] - CLEAR_MM - zero[2], t[2] + CLEAR_MM - zero[0])
            for t in taken
            if zero[1] + y < t[3] + CLEAR_MM - _EPS
            and t[1] < zero[3] + y + CLEAR_MM - _EPS
        ]
        # The nearest free x is the target's own, a limit, or the first grid point past a blocked interval.
        columns = {target[0], round(target[0] / GRID_MM) * GRID_MM}
        columns |= {
            math.ceil((x_lo - _EPS) / GRID_MM) * GRID_MM,
            math.floor((x_hi + _EPS) / GRID_MM) * GRID_MM,
        }
        for lo, hi in blocked:
            columns |= {
                math.floor((lo + _EPS) / GRID_MM) * GRID_MM,
                math.ceil((hi - _EPS) / GRID_MM) * GRID_MM,
            }
        for x in columns:
            if not x_lo - _EPS <= x <= x_hi + _EPS or any(
                lo + _EPS < x < hi - _EPS for lo, hi in blocked
            ):
                continue
            found = (math.hypot(x - target[0], y - target[1]), y, x)
            if best is None or found < best:
                best = found
    return None if best is None else (best[2], best[1])


def _target(
    view: SheetView,
    centers: Mapping[str, Point],
    sizes: Mapping[str, Point],
    rooms: Mapping[str, Room],
    scale: float,
    area: Box,
) -> Point:
    """Where the view would go on an empty sheet."""
    if view.kind == "isometric" or view.base_view not in centers:
        box = rooms[view.id].around((0.0, 0.0), sizes[view.id])
        return (area[2] - box[2], area[3] - box[3])  # the top right corner
    bx, by = centers[view.base_view]
    if view.kind == "detail":
        return (bx + view.anchor_mm[0] * scale, by + view.anchor_mm[1] * scale)
    base = rooms[view.base_view].around((bx, by), sizes[view.base_view])
    own = rooms[view.id].around((0.0, 0.0), sizes[view.id])
    dx, dy = view.toward
    if abs(dx) > abs(dy):
        x = base[2] + CLEAR_MM - own[0] if dx > 0 else base[0] - CLEAR_MM - own[2]
        return (x, by)
    y = base[3] + CLEAR_MM - own[1] if dy > 0 else base[1] - CLEAR_MM - own[3]
    return (bx, y)


# Where the block of plain views may sit in the free room (fractions of it): centered first.
_BLOCK_PLACES = (
    (0.5, 0.5), (0.0, 0.5), (1.0, 0.5), (0.5, 0.0), (0.5, 1.0),
    (0.0, 0.0), (0.0, 1.0), (1.0, 0.0), (1.0, 1.0),
)  # fmt: skip
_ORDER = {"section": 0, "detail": 1, "isometric": 2}


def _place(
    views: Sequence[SheetView],
    size_mm: Sequence[float],
    scale: float,
    rooms: Mapping[str, Room],
    projection: Projection,
    area: Box,
    fixed: Mapping[str, Point],
) -> dict[str, Point]:
    sizes = {v.id: _size(v, size_mm, scale) for v in views}
    plain = [v for v in views if v.kind == "orthographic"]
    others = sorted(
        (v for v in views if v.kind in _ORDER), key=lambda v: _ORDER[v.kind]
    )
    # When the person placed every plain view, there is no block to fit.
    placed = all(v.id in fixed for v in plain)
    block = {} if placed else _block(plain, sizes, rooms, projection)
    whole = (
        _union(rooms[i].around(c, sizes[i]) for i, c in block.items())
        if block
        else area
    )
    free = (
        (area[2] - area[0]) - (whole[2] - whole[0]),
        (area[3] - area[1]) - (whole[3] - whole[1]),
    )
    if min(free) < -_EPS:
        raise LayoutError("views_do_not_fit", [v.id for v in plain])
    _check_final(fixed, sizes, rooms, area)  # the person's own positions, first
    # Views of one projection line up. So next to a plain view with a given position the others have one place.
    offsets = _line_up(plain, block, fixed) or [
        (area[0] - whole[0] + fx * free[0], area[1] - whole[1] + fy * free[1])
        for fx, fy in _BLOCK_PLACES
    ]
    best: tuple[int, LayoutError] | None = None
    for dx, dy in offsets:
        centers = {i: (x + dx, y + dy) for i, (x, y) in block.items()}
        centers.update(fixed)
        missing = _wrong_side(plain, block, centers, fixed)
        try:
            _check_final(centers, sizes, rooms, area)
        except LayoutError as exc:  # a fixed view lies on an automatic one here
            missing = exc
        for v in others:
            if missing is not None:
                break
            if v.id in fixed:
                continue
            taken = [rooms[i].around(c, sizes[i]) for i, c in centers.items()]
            spot = _free_spot(
                _target(v, centers, sizes, rooms, scale, area),
                sizes[v.id],
                rooms[v.id],
                taken,
                area,
            )
            if spot is None:
                missing = LayoutError("views_do_not_fit", [v.id])
                break
            centers[v.id] = spot
        if missing is None:
            return {
                v.id: (round(centers[v.id][0], 3), round(centers[v.id][1], 3))
                for v in views
            }
        if best is None or len(centers) > best[0]:
            best = (len(centers), missing)
    assert best is not None
    error = best[1]
    if set(error.view_ids) & (set(block) - set(fixed)):
        given = [v for v in plain if v.id in fixed]
        front = [v.id for v in given if v.direction == "front"]
        raise LayoutError(error.reason, error.view_ids, front or [v.id for v in given])
    raise error


def _line_up(
    plain: Sequence[SheetView], block: Mapping[str, Point], fixed: Mapping[str, Point]
) -> list[Point]:
    """The offset of the block that lines it up with the plain views in ``fixed``; empty without one.

    The front view decides when its position is given. Else the top view gives the column and a side view the row.
    """
    given = {
        v.direction: (fixed[v.id][0] - block[v.id][0], fixed[v.id][1] - block[v.id][1])
        for v in plain
        if v.id in fixed and v.id in block
    }
    if not given:
        return []
    if "front" in given:
        return [given["front"]]
    side = given.get("left") or given.get("right")
    column, row = given.get("top") or side, side or given.get("top")
    assert column is not None and row is not None
    return [(column[0], row[1])]


def _wrong_side(
    plain: Sequence[SheetView],
    block: Mapping[str, Point],
    centers: Mapping[str, Point],
    fixed: Mapping[str, Point],
) -> LayoutError | None:
    """An error when a view the person placed would lie on the wrong side of an automatic one (or the reverse).

    ``block`` has every view on the side its projection asks for. Two views the person placed are not judged
    here: the check ``projection_arrangement`` of the finished sheet does that.
    """
    front = next((v for v in plain if v.direction == "front"), None)
    if front is None or not block:
        return None
    for v in plain:
        if v.id == front.id or (v.id in fixed) == (front.id in fixed):
            continue
        k = 1 if v.direction == "top" else 0
        wanted = block[v.id][k] - block[front.id][k]
        if (centers[v.id][k] - centers[front.id][k]) * wanted <= 0:
            return LayoutError(
                "views_do_not_fit", [v.id if v.id in fixed else front.id]
            )
    return None


def _check_final(
    centers: Mapping[str, Point],
    sizes: Mapping[str, Point],
    rooms: Mapping[str, Room],
    area: Box,
) -> None:
    outside = sorted(
        i for i, c in centers.items() if not _inside(rooms[i].around(c, sizes[i]), area)
    )
    if outside:
        raise LayoutError("view_outside_sheet", outside)
    bare = Room(0.0, 0.0, 0.0, 0.0)
    ids = sorted(centers)
    for n, a in enumerate(ids):
        for b in ids[n + 1 :]:
            if _closer_than(
                bare.around(centers[a], sizes[a]),
                bare.around(centers[b], sizes[b]),
                0.0,
            ):
                raise LayoutError("views_overlap", [a, b])


def layout_sheet(
    sheet: str,
    size_mm: Sequence[float],
    views: Sequence[SheetView],
    scale: Literal["auto"] | float,
    *,
    projection: Projection,
    dimensions: Iterable[tuple[str, str, str | None]] = (),
    note_count: int = 0,
    positions: Mapping[str, Point] | None = None,
    below: float | None = None,
    callouts: Mapping[str, float] | None = None,
) -> SheetLayout:
    """Scale and sheet centers for ``views``. ``auto`` is the largest standard scale at which everything fits.

    ``size_mm`` is the part's extent along X, Y and Z. ``positions`` are the person's own view centers.
    ``callouts``: see ``dimension_room``. ``below`` limits ``auto`` to scales smaller than it (a detail must be larger than the sheet scale). Raises
    ``LayoutError`` (module docstring); ``unknown_view`` for a position of a view that is not in ``views``.
    """
    fixed = dict(positions or {})
    ids = {v.id for v in views}
    unknown = sorted(set(fixed) - ids)
    if unknown:
        raise LayoutError("unknown_view", unknown)
    rooms = dimension_room(views, dimensions, column_mm(max(size_mm)), callouts)
    area = usable_rect(sheet, note_count)
    failure: LayoutError | None = None
    ratios = (
        [s for s in STANDARD_SCALES if below is None or s < below]
        if scale == "auto"
        else [float(scale)]
    )
    for ratio in ratios:
        try:
            centers = _place(views, size_mm, ratio, rooms, projection, area, fixed)
        except LayoutError as exc:
            failure = exc
            continue
        sizes = {v.id: _size(v, size_mm, ratio) for v in views}
        return SheetLayout(ratio, centers, sizes, rooms, area)
    assert failure is not None
    raise failure
