"""Turn a ``DrawingModel`` into lines and texts in sheet mm (Y up). Shared by the SVG and PDF writers.

Dimension layout is a fixed offset layout, nothing clever: horizontal dimensions stack below the
view, vertical ones stack to its left, a diameter gets a short leader and its text beside the circle.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from engineering.drawing_engine.models import (
    SHEET_SIZES_MM,
    DimensionModel,
    DrawingModel,
    ViewModel,
    frame_rect,
    scale_label,
)

DIM_OFFSET_MM = 8.0  # first dimension line distance from the view
DIM_STEP_MM = 7.0  # distance between stacked dimension lines
TEXT_MM = 3.5
ARROW_MM = 2.5
NOTE = "Geometry only. Not a compliance, fit or manufacturability check."

Point = tuple[float, float]


@dataclass(frozen=True)
class Line:
    group: str
    points: tuple[Point, ...]
    width_mm: float = 0.25


@dataclass(frozen=True)
class Text:
    group: str
    x: float
    y: float
    text: str
    size_mm: float = TEXT_MM
    anchor: str = "start"  # start | middle | end


@dataclass
class Primitives:
    width_mm: float
    height_mm: float
    lines: list[Line] = field(default_factory=list)
    texts: list[Text] = field(default_factory=list)


def _to_sheet(view: ViewModel, p: Point) -> Point:
    return (
        view.center_mm[0] + p[0] * view.scale,
        view.center_mm[1] + p[1] * view.scale,
    )


def _arrow(group: str, tip: Point, direction: Point) -> Line:
    """Open arrowhead at ``tip`` pointing along ``direction`` (unit vector)."""
    dx, dy = direction
    bx, by = tip[0] - dx * ARROW_MM, tip[1] - dy * ARROW_MM
    nx, ny = -dy * ARROW_MM / 3, dx * ARROW_MM / 3
    return Line(group, ((bx + nx, by + ny), tip, (bx - nx, by - ny)), 0.2)


def _linear(
    group: str,
    a: Point,
    b: Point,
    axis: str,
    offset_from: float,
    label: str,
    out: Primitives,
) -> None:
    """Dimension line between sheet points ``a`` and ``b`` along ``axis`` at ``offset_from``."""
    if axis == "x":
        ya = offset_from
        p1, p2 = (a[0], ya), (b[0], ya)
        out.lines.append(
            Line(
                group, ((a[0], a[1]), (a[0], ya - math.copysign(1.5, ya - a[1]))), 0.15
            )
        )
        out.lines.append(
            Line(
                group, ((b[0], b[1]), (b[0], ya - math.copysign(1.5, ya - b[1]))), 0.15
            )
        )
        out.texts.append(
            Text(group, (p1[0] + p2[0]) / 2, ya + 1.2, label, anchor="middle")
        )
    else:
        xa = offset_from
        p1, p2 = (xa, a[1]), (xa, b[1])
        out.lines.append(
            Line(
                group, ((a[0], a[1]), (xa - math.copysign(1.5, xa - a[0]), a[1])), 0.15
            )
        )
        out.lines.append(
            Line(
                group, ((b[0], b[1]), (xa - math.copysign(1.5, xa - b[0]), b[1])), 0.15
            )
        )
        out.texts.append(
            Text(group, xa - 1.2, (p1[1] + p2[1]) / 2, label, anchor="end")
        )
    out.lines.append(Line(group, (p1, p2), 0.2))
    length = math.dist(p1, p2) or 1.0
    ux, uy = (p2[0] - p1[0]) / length, (p2[1] - p1[1]) / length
    out.lines.append(_arrow(group, p1, (-ux, -uy)))
    out.lines.append(_arrow(group, p2, (ux, uy)))


def build_primitives(model: DrawingModel) -> Primitives:
    """All lines and texts of the sheet: frame, title block, views, dimensions."""
    w, h = SHEET_SIZES_MM[model.sheet]
    out = Primitives(w, h)
    x0, y0, x1, y1 = frame_rect(model.sheet)
    out.lines.append(
        Line("frame", ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)), 0.5)
    )
    ty = y0 + 20.0
    out.lines.append(Line("titleblock", ((x0, ty), (x1, ty)), 0.35))
    out.texts.append(Text("titleblock", x0 + 3, y0 + 12, model.title, 5.0))
    out.texts.append(
        Text(
            "titleblock",
            x0 + 3,
            y0 + 6,
            f"Source: {model.source_document}  sha256 {model.source_sha256[:12]}",
            2.8,
        )
    )
    out.texts.append(Text("titleblock", x0 + 3, y0 + 2, NOTE, 2.4))
    out.texts.append(
        Text(
            "titleblock",
            x1 - 3,
            y0 + 12,
            f"Scale {scale_label(model.scale)}",
            3.5,
            "end",
        )
    )
    out.texts.append(
        Text(
            "titleblock",
            x1 - 3,
            y0 + 6,
            f"{model.sheet} {model.standard}  units mm",
            3.0,
            "end",
        )
    )
    views = {v.id: v for v in model.views}
    for v in model.views:
        for poly in v.edges:
            if len(poly) >= 2:
                out.lines.append(
                    Line(f"view_{v.id}", tuple(_to_sheet(v, p) for p in poly))
                )
        sb = v.sheet_bounds()
        out.texts.append(
            Text(
                f"view_{v.id}",
                v.center_mm[0],
                sb.max[1] + 3,
                v.direction.upper(),
                3.0,
                "middle",
            )
        )
    stack: dict[tuple[str, str], int] = {}
    for d in model.dimensions:
        v = views.get(d.view)
        if v is None:
            continue
        _dimension(d, v, stack, out)
    return out


def _dimension(
    d: DimensionModel, v: ViewModel, stack: dict[tuple[str, str], int], out: Primitives
) -> None:
    group = f"dim_{d.id}"
    a, b = _to_sheet(v, d.p1), _to_sheet(v, d.p2)
    sb = v.sheet_bounds()
    if d.kind == "diameter":
        # leader from the circle center through the rim point, extended, text at the end
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        end = (b[0] + dx / n * 6.0, b[1] + dy / n * 6.0)
        out.lines.append(Line(group, (a, end), 0.2))
        out.lines.append(_arrow(group, b, (dx / n, dy / n)))
        out.texts.append(Text(group, end[0] + 1.0, end[1], d.text))
        return
    key = (d.view, d.axis or "x")
    level = stack.get(key, 0)
    stack[key] = level + 1
    gap = DIM_OFFSET_MM + DIM_STEP_MM * level
    if d.axis == "x":
        _linear(group, a, b, "x", sb.min[1] - gap, d.text, out)
    else:
        _linear(group, a, b, "y", sb.min[0] - gap, d.text, out)
