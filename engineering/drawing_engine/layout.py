"""Sheet layout of views by projection arrangement, with overrides and collision checks (F33 2c).

Pure Python. Units: sheet mm (origin at the lower-left corner of the sheet, Y up) for every position.
A view's extent is its model size times the scale (``VIEW_AXES`` picks the two axes each view shows).

Rules:

* The **inside** check uses each view's box inflated by ``GAP_MM`` on every side. That reserves the room
  for dimension stacks, so the box is what must lie inside the usable area. The auto-placement fit is
  exactly this check, so a drawing that fits is one whose inflated boxes fit.
* The **overlap** check uses the raw boxes (no inflation). Two views overlap only if their interiors
  intersect; touching edges are allowed.
* Overrides (view id to sheet centre) are applied after auto placement and then checked by the same rules.
  A violation raises ``LayoutError`` with ``reason`` ``view_outside_sheet`` or ``views_overlap`` and the
  view ids involved (the API maps it to ``INVALID_PARAMETERS``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from engineering.drawing_engine.models import Projection, usable_rect
from engineering.drawing_engine.standards import arrangement

GAP_MM = 25.0  # space left between views and for dimension lines
DIM_STEP_MM = 7.0  # one stacked dimension line (same value as primitives.DIM_STEP_MM; a test keeps them equal)
VIEW_AXES: dict[str, tuple[str, str]] = {
    "top": ("x", "y"),
    "front": ("x", "z"),
    "right": ("y", "z"),
}
_EPS = 1e-9

LayoutReason = Literal[
    "views_do_not_fit", "view_outside_sheet", "views_overlap", "unknown_view"
]
Box = tuple[float, float, float, float]  # (x0, y0, x1, y1) in sheet mm


class LayoutError(ValueError):
    """A layout that cannot be made or that breaks a rule. ``reason`` is one of ``LayoutReason``."""

    def __init__(self, reason: LayoutReason, view_ids: Sequence[str]) -> None:
        super().__init__(f"{reason}: {', '.join(view_ids)}")
        self.reason = reason
        self.view_ids = list(view_ids)


def view_extent(size: Mapping[str, float], view: str) -> tuple[float, float]:
    """Width and height of a plain view in model mm (unscaled)."""
    a, b = VIEW_AXES[view]
    return size[a], size[b]


def _box(center: tuple[float, float], w: float, h: float) -> Box:
    cx, cy = center
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def _inflate(box: Box, margin: float) -> Box:
    return (box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin)


def _inside(box: Box, usable: Box) -> bool:
    return (
        box[0] >= usable[0] - _EPS
        and box[1] >= usable[1] - _EPS
        and box[2] <= usable[2] + _EPS
        and box[3] <= usable[3] + _EPS
    )


def _interiors_meet(a: Box, b: Box) -> bool:
    return (
        a[0] < b[2] - _EPS
        and b[0] < a[2] - _EPS
        and a[1] < b[3] - _EPS
        and b[1] < a[3] - _EPS
    )


def check_layout(sheet: str, boxes: Mapping[str, Box]) -> None:
    """Raise ``LayoutError`` if a box (with its dimension-stack room) leaves the sheet or two boxes overlap.

    ``boxes`` maps each view id to its raw box. The first view that breaks the inside rule is reported
    together with every view that is outside; overlaps are reported as a sorted id pair.
    """
    usable = usable_rect(sheet)
    outside = sorted(
        v for v, b in boxes.items() if not _inside(_inflate(b, GAP_MM), usable)
    )
    if outside:
        raise LayoutError("view_outside_sheet", outside)
    ids = sorted(boxes)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            if _interiors_meet(boxes[a], boxes[b]):
                raise LayoutError("views_overlap", [a, b])


def _ortho_centers(
    sheet: str,
    size: Mapping[str, float],
    ortho: list[str],
    scale: float,
    projection: Projection,
    levels: int,
) -> dict[str, tuple[float, float]] | None:
    """Auto centres of the orthographic views for ``projection``, or ``None`` if they do not fit."""
    arr = arrangement(projection)
    ux0, uy0, ux1, uy1 = usable_rect(sheet)
    ext = {
        v: (view_extent(size, v)[0] * scale, view_extent(size, v)[1] * scale)
        for v in ortho
    }
    col_w = max([ext[v][0] for v in ("front", "top") if v in ortho] or [0.0])
    right_w = ext["right"][0] if "right" in ortho else 0.0
    total_w = col_w + (GAP_MM + right_w if right_w else 0.0)
    vgap = GAP_MM + DIM_STEP_MM * levels
    stack_h = (ext["front"][1] if "front" in ortho else 0.0) + (
        (vgap if "front" in ortho else 0.0) + ext["top"][1] if "top" in ortho else 0.0
    )
    total_h = stack_h
    if "front" not in ortho and "right" in ortho:
        total_h = max(total_h, ext["right"][1])
    if total_w + 2 * GAP_MM > ux1 - ux0 or total_h + 2 * GAP_MM > uy1 - uy0:
        return None
    # Left-hand edge of the whole arrangement (the right-side view sits on one side of the column).
    x0 = ux0 + ((ux1 - ux0) - total_w) / 2
    y0 = uy0 + ((uy1 - uy0) - total_h) / 2
    col_x0 = x0 + (
        right_w + GAP_MM if (right_w and arr.right_side == "left_of_front") else 0.0
    )
    out: dict[str, tuple[float, float]] = {}
    # Rows, bottom to top. Third angle: front, then top above it. First angle: top, then front above it.
    if arr.top == "above_front":
        rows = [v for v in ("front", "top") if v in ortho]
    else:
        rows = [v for v in ("top", "front") if v in ortho]
    cursor_y = y0
    for name in rows:
        h = ext[name][1]
        out[name] = (col_x0 + col_w / 2, cursor_y + h / 2)
        cursor_y += h + vgap
    if "right" in ortho:
        w, h = ext["right"]
        base = out["front"][1] if "front" in out else y0 + h / 2
        if arr.right_side == "right_of_front":
            out["right"] = (col_x0 + col_w + GAP_MM + w / 2, base)
        else:
            out["right"] = (x0 + w / 2, base)
    return out


def _free_corner(
    sheet: str,
    iso_w: float,
    iso_h: float,
    taken: Mapping[str, Box],
) -> tuple[float, float]:
    """Centre of the first usable-area corner (top right, bottom right, top left, bottom left) that is free."""
    usable = usable_rect(sheet)
    # Each candidate is inset by GAP_MM so that its inflated box (with the dimension-stack room) fits.
    corners = [
        ("top_right", usable[2] - GAP_MM - iso_w / 2, usable[3] - GAP_MM - iso_h / 2),
        (
            "bottom_right",
            usable[2] - GAP_MM - iso_w / 2,
            usable[1] + GAP_MM + iso_h / 2,
        ),
        ("top_left", usable[0] + GAP_MM + iso_w / 2, usable[3] - GAP_MM - iso_h / 2),
        ("bottom_left", usable[0] + GAP_MM + iso_w / 2, usable[1] + GAP_MM + iso_h / 2),
    ]
    for _, cx, cy in corners:
        box = _box((cx, cy), iso_w, iso_h)
        if not _inside(_inflate(box, GAP_MM), usable):
            continue
        if all(not _interiors_meet(box, other) for other in taken.values()):
            return (cx, cy)
    raise LayoutError("views_do_not_fit", ["isometric"])


def place_views(
    sheet: str,
    size_mm: tuple[float, float, float],
    views: list[str],
    scale: float,
    *,
    projection: Projection,
    levels: int = 0,
    isometric_mm: tuple[float, float] | None = None,
    overrides: Mapping[str, tuple[float, float]] | None = None,
) -> dict[str, tuple[float, float]]:
    """Sheet centres (mm) of the requested views for ``projection``.

    ``views`` may contain ``front``, ``top``, ``right`` and ``isometric``. ``isometric_mm`` is the
    isometric view's size in model mm (its extent is not known to this module). Raises ``LayoutError``:
    ``views_do_not_fit`` when the automatic arrangement cannot fit, ``unknown_view`` for an override naming
    a view that is not placed, and ``view_outside_sheet`` or ``views_overlap`` when the final layout breaks a
    rule (overrides are the usual cause).
    """
    size = dict(zip("xyz", size_mm, strict=True))
    ortho = [v for v in ("front", "top", "right") if v in views]
    want_iso = "isometric" in views
    if want_iso and isometric_mm is None:
        raise LayoutError("views_do_not_fit", ["isometric"])
    centers = (
        _ortho_centers(sheet, size, ortho, scale, projection, levels) if ortho else {}
    )
    if centers is None:
        raise LayoutError("views_do_not_fit", ortho)

    boxes: dict[str, Box] = {}
    for name, center in centers.items():
        w, h = view_extent(size, name)
        boxes[name] = _box(center, w * scale, h * scale)
    if want_iso:
        assert isometric_mm is not None
        iw, ih = isometric_mm[0] * scale, isometric_mm[1] * scale
        centers["isometric"] = _free_corner(sheet, iw, ih, boxes)
        boxes["isometric"] = _box(centers["isometric"], iw, ih)

    for vid, point in (overrides or {}).items():
        if vid not in boxes:
            raise LayoutError("unknown_view", [vid])
        cx, cy = point
        w, h = boxes[vid][2] - boxes[vid][0], boxes[vid][3] - boxes[vid][1]
        centers[vid] = (cx, cy)
        boxes[vid] = _box((cx, cy), w, h)
    check_layout(sheet, boxes)
    return centers


def layout_views(
    sheet: str,
    size_mm: tuple[float, float, float],
    views: list[str],
    scale: float,
    levels: int = 0,
) -> dict[str, tuple[float, float]] | None:
    """F24 compatibility shim: third-angle placement, ``None`` when the views do not fit (ADR D-046).

    Keeps the F24 output: the F24 layout was third-angle for both standards, and changing the ISO default is
    an owner-approved visible change (Open issues F33-K2), so this shim never flips it.
    """
    try:
        return place_views(
            sheet, size_mm, views, scale, projection="third_angle", levels=levels
        )
    except LayoutError as exc:
        if exc.reason == "views_do_not_fit":
            return None
        raise
