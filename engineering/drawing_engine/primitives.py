"""Turn a ``DrawingModel`` into lines and texts in sheet mm (Y up). Shared by the SVG and PDF writers.

Dimension layout is a fixed offset layout, nothing clever: horizontal dimensions stack below the
view, vertical ones stack to its left, a diameter gets a short leader and its text beside the circle.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from engineering.drawing_engine.models import (
    NOTES_FIRST_MM,
    NOTES_HEAD_MM,
    NOTES_STEP_MM,
    SHEET_SIZES_MM,
    TITLE_BLOCK_HEIGHT_MM,
    DetailCircle,
    DimensionModel,
    DrawingModel,
    ViewModel,
    detail_bases,
    frame_rect,
    scale_label,
)

from engineering.drawing_engine.callouts import place_outside
from engineering.drawing_engine.labels import box_hits_line, boxes_meet, text_box
from engineering.drawing_engine.regions import hatch_lines
from engineering.drawing_engine.standards import projection_label

DIM_OFFSET_MM = 8.0  # first dimension line distance from the view
DIM_STEP_MM = 7.0  # distance between stacked dimension lines
COLUMN_MM = 15.0  # the same for vertical dimensions with grouped callouts: wide enough for ``120.00`` (D-056)
TEXT_MM = 3.5
ARROW_MM = 2.5
NOTE = "Geometry only. Not a compliance, fit or manufacturability check."
HIDDEN_DASH_MM = (3.0, 1.0)  # ISO 128 line type 02 (hidden), drawn as a dash pattern
CENTER_DASH_MM = (6.0, 1.0, 1.0, 1.0)  # ISO 128 line type 04 (center line)
HATCH_MM = 3.0  # largest distance between hatch lines
CUT_OUTLINE_MM = 0.5  # the outline of a cut face is drawn thicker than other edges
CUT_OVERRUN_MM = 4.0  # the cutting-plane line runs this far past the part
CUT_ARROW_MM = 6.0  # length of the arrows that show the viewing direction
CENTER_OVERRUN_MM = 3.0  # a center line runs this far past the hole's rim
# Title block cells: label shown on the sheet for each field of ``DrawingModel.title_block``.
FIELD_LABELS: dict[str, str] = {
    "title": "Title",
    "drawing_number": "Drawing no",
    "revision": "Revision",
    "legal_owner": "Owner",
    "creator": "Created by",
    "document_type": "Document",
    "approved_by": "Approved by",
    "date_of_issue": "Date",
    "scale": "Scale",
    "sheet": "Sheet",
    "projection": "Projection",
    "standard": "Standard",
    "units": "Units",
    "general_tolerance": "General tol",
    "material": "Material",
    "source_part": "Source part",
    "source_revision": "Source rev",
    "source_sha256_short": "SHA-256",
    "footer": "",
}
TB_COLUMNS = 4
TB_ROWS = 5
TB_TEXT_MM = 2.5
PROJECTION_TEXT_MM = 2.5
WIDE_CHAR = 0.7  # width of a capital, of the font size (Helvetica 0.61)

Point = tuple[float, float]


@dataclass(frozen=True)
class Line:
    group: str
    points: tuple[Point, ...]
    width_mm: float = 0.25
    # Dash pattern in mm (on, off, on, ...). Empty means a continuous line. F33 2g: hidden edges
    # (ISO 128 line type 02) and center lines (line type 04).
    dash: tuple[float, ...] = ()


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
    beside: bool = False,
) -> None:
    """Dimension line between sheet points ``a`` and ``b`` along ``axis`` at ``offset_from``.

    ``beside`` puts the text next to the line's lower or left end, for a line too short to carry it. No other
    dimension passes there: all of them start at the part's lower left edges.
    """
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
            Text(group, min(a[0], b[0]) - 1.2, ya - TEXT_MM / 3, label, anchor="end")
            if beside
            else Text(group, (p1[0] + p2[0]) / 2, ya + 1.2, label, anchor="middle")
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
            Text(group, xa, min(a[1], b[1]) - 1.2 - TEXT_MM, label, anchor="middle")
            if beside
            else Text(group, xa - 1.2, (p1[1] + p2[1]) / 2, label, anchor="end")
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
    ty = y0 + TITLE_BLOCK_HEIGHT_MM
    out.lines.append(Line("titleblock", ((x0, ty), (x1, ty)), 0.35))
    if is_v2(model):
        _title_block_v2(model, out, x0, y0, x1)
    else:
        _title_block_f24(model, out, x0, y0, x1)
    views = {v.id: v for v in model.views}
    bases = detail_bases(model.views)
    for v in model.views:
        base = bases.get(v.id)
        circle = base.detail_circle if base else None
        for poly in v.edges:
            if len(poly) >= 2:
                out.lines.append(
                    Line(f"view_{v.id}", tuple(_to_sheet(v, p) for p in poly))
                )
        for poly in v.hidden_edges:
            if len(poly) >= 2:
                out.lines.append(
                    Line(
                        f"view_{v.id}_hidden",
                        tuple(_to_sheet(v, p) for p in poly),
                        0.18,
                        HIDDEN_DASH_MM,
                    )
                )
        sb = v.sheet_bounds()
        out.texts.append(
            Text(
                f"view_{v.id}",
                v.center_mm[0],
                sb.max[1] + 3,
                v.caption(circle.ratio if circle else None),
                3.0,
                "middle",
            )
        )
        _section(v, views, out)
        if base is not None and circle is not None:
            _detail(v, base, circle, out)
    stack: dict[tuple[str, str], int] = {}
    places = _places(model) if model.grouped else {}
    for d in model.dimensions:
        v = views.get(d.view)
        if v is None:
            continue
        label = d.text_for(model.standard)
        if d.id in places:
            a, b = _to_sheet(v, d.p1), _to_sheet(v, d.p2)
            axis, sb = d.axis or "x", v.sheet_bounds()
            edge = sb.min[1] if axis == "x" else sb.min[0]
            beside = not _fits(label, axis, math.dist(a, b))
            _linear(f"dim_{d.id}", a, b, axis, edge - places[d.id], label, out, beside)
            continue
        _dimension(d, v, stack, out, label)
    for v in model.views:
        _center_marks(v, out)
    if is_v2(model):
        _center_lines(model, views, out)
    _notes(model, out, x0, y1)
    if model.layout_rules >= 2:
        place_callouts_outside(model, views, out)
    elif is_f33(model):
        place_diameter_labels(model, views, out)
    return out


def is_v2(model: DrawingModel) -> bool:
    """True for a drawing with F33 v2 data (a generated title block). F24 data renders as before."""
    return bool(model.title_block)


def is_f33(model: DrawingModel) -> bool:
    """True when the drawing has anything F24 could not draw: a title block, a section or a detail."""
    return is_v2(model) or any(v.cut_line or v.detail_circle for v in model.views)


def _title_block_f24(
    model: DrawingModel, out: Primitives, x0: float, y0: float, x1: float
) -> None:
    """The F24 title block: title, source line, note, scale and sheet. Kept byte-for-byte (F24 tests).

    A drawing that states its projection prints it under the sheet size (D-057); older data does not.
    """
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
    if model.projection_stated:
        # Anchored at its start with room for wide fonts: capitals are wider than the PDF writer's average.
        label = projection_label(model.projection)
        x = x1 - 3 - len(label) * PROJECTION_TEXT_MM * WIDE_CHAR
        out.texts.append(Text("titleblock", x, y0 + 2, label, PROJECTION_TEXT_MM))


def column_mm(longest_mm: float) -> float:
    """Distance between vertical dimension lines whose texts are at most as long as ``longest_mm`` written out."""
    x0, _, x1, _ = text_box(0, 0, f"{longest_mm:.2f}", TEXT_MM, "start")
    return max(COLUMN_MM, x1 - x0 + 2.4)


def _places(model: DrawingModel) -> dict[str, float]:
    """Distance from the view to each linear dimension of a sheet with grouped callouts (D-056 point 6).

    The shortest lies next to the part and an overall size outside an equal position, so no dimension line
    crosses the text of another one.
    """
    stacks: dict[tuple[str, str], list[DimensionModel]] = {}
    for d in model.dimensions:
        if d.kind != "diameter":
            stacks.setdefault((d.view, d.axis or "x"), []).append(d)
    places: dict[str, float] = {}
    for (_, axis), dims in stacks.items():
        step = DIM_STEP_MM if axis == "x" else column_mm(max(d.value_mm for d in dims))
        dims.sort(key=lambda d: (round(d.value_mm, 2), d.kind != "position", d.id))
        for level, d in enumerate(dims):
            places[d.id] = DIM_OFFSET_MM + step * level
    return places


def _fits(label: str, axis: str, length: float) -> bool:
    """Whether a dimension line of ``length`` sheet mm can carry its text without touching its own ends."""
    x0, y0, x1, y1 = text_box(0, 0, label, TEXT_MM, "start")
    if axis == "x":
        return length >= x1 - x0 + 1.0
    return length >= 2 * max(y1, -y0) + 1.0  # the text stands on the middle of the line


def _dimension(
    d: DimensionModel,
    v: ViewModel,
    stack: dict[tuple[str, str], int],
    out: Primitives,
    label: str,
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
        out.texts.append(Text(group, end[0] + 1.0, end[1], label))
        return
    key = (d.view, d.axis or "x")
    level = stack.get(key, 0)
    stack[key] = level + 1
    gap = DIM_OFFSET_MM + DIM_STEP_MM * level
    if d.axis == "x":
        _linear(group, a, b, "x", sb.min[1] - gap, label, out)
    else:
        _linear(group, a, b, "y", sb.min[0] - gap, label, out)


# Where a diameter label may go when its first place is taken: turns from the first direction (degrees),
# then a longer leader (sheet mm past the rim).
LABEL_TURNS_DEG = (0, 45, -45, 30, -30, 60, -60, 90, -90, 120, -120, 135, -135, 150, -150, 180)  # fmt: skip
LABEL_LEADERS_MM = (6.0, 10.0, 15.0, 20.0)


def _box_of(t: Text) -> tuple[float, float, float, float]:
    return text_box(t.x, t.y, t.text, t.size_mm, t.anchor)


def _diameter_at(
    group: str, center: Point, radius: float, angle: float, leader: float, label: str
) -> tuple[list[Line], Text]:
    """Leader, arrow and text of a diameter label at ``angle`` (radians)."""
    ux, uy = math.cos(angle), math.sin(angle)
    rim = (center[0] + ux * radius, center[1] + uy * radius)
    end = (rim[0] + ux * leader, rim[1] + uy * leader)
    if abs(ux) < 0.3:  # steep: the text sits centered above or below the end
        y = end[1] + 1.0 if uy > 0 else end[1] - TEXT_MM
        text = Text(group, end[0], y, label, anchor="middle")
    else:
        side = 1.0 if ux > 0 else -1.0
        text = Text(
            group,
            end[0] + side,
            end[1] - TEXT_MM / 3,
            label,
            anchor="start" if ux > 0 else "end",
        )
    return [Line(group, (center, end), 0.2), _arrow(group, rim, (ux, uy))], text


def place_diameter_labels(
    model: DrawingModel, views: dict[str, ViewModel], out: Primitives
) -> None:
    """Move each diameter label that hits a cutting-plane line, a letter or another label (D-048 addendum 8).

    A label that is clear stays where it is. Otherwise the first place that is clear of every line and text is
    taken, else the first that is clear of the things named above. With no such place the label stays, and
    ``dimension_labels_clear`` reports it. F33 drawings only: F24 output does not change.
    """
    frame = frame_rect(model.sheet)
    floor = frame[1] + TITLE_BLOCK_HEIGHT_MM
    for d in model.dimensions:
        v = views.get(d.view)
        if v is None or d.kind != "diameter":
            continue
        group = f"dim_{d.id}"
        texts = [_box_of(t) for t in out.texts if t.group != group]
        hard_texts = [
            _box_of(t)
            for t in out.texts
            if t.group != group
            and t.group.startswith(("dim_", "cutline_", "detailcircle_"))
        ]
        cuts = [ln.points for ln in out.lines if ln.group.startswith("cutline_")]
        # This hole's own center lines and marks always meet its leader; they are not in the way of the text.
        others = [ln.points for ln in out.lines if ln.group != group]
        current = next(_box_of(t) for t in out.texts if t.group == group)
        if not any(boxes_meet(current, b) for b in hard_texts) and not any(
            box_hits_line(current, p) for p in cuts
        ):
            continue
        a, b = _to_sheet(v, d.p1), _to_sheet(v, d.p2)
        radius = math.dist(a, b)
        start = math.atan2(b[1] - a[1], b[0] - a[0])
        fallback = chosen = None
        for leader in LABEL_LEADERS_MM:
            for turn in LABEL_TURNS_DEG:
                lines, text = _diameter_at(
                    group,
                    a,
                    radius,
                    start + math.radians(turn),
                    leader,
                    d.text_for(model.standard),
                )
                box = _box_of(text)
                if (
                    box[0] < frame[0] + 1
                    or box[2] > frame[2] - 1
                    or box[1] < floor + 1
                    or box[3] > frame[3] - 1
                    or any(boxes_meet(box, t) for t in hard_texts)
                    or any(box_hits_line(box, p) for p in cuts)
                    or any(box_hits_line(t, lines[0].points) for t in hard_texts)
                ):
                    continue
                if not any(boxes_meet(box, t) for t in texts) and not any(
                    box_hits_line(box, p) for p in others
                ):
                    chosen = (lines, text)
                    break
                fallback = fallback or (lines, text)
            if chosen:
                break
        place = chosen or fallback
        if place is None:
            continue
        _replace(out.lines, group, place[0])
        _replace(out.texts, group, [place[1]])


def place_callouts_outside(
    model: DrawingModel, views: dict[str, ViewModel], out: Primitives
) -> None:
    """Put every hole callout outside its view, with a leader to its first hole (layout rules 2, D-060).

    A callout without a clear place stays beside its hole, and ``dimension_labels_clear`` reports what it hits.
    """
    x0, y0, x1, y1 = frame_rect(model.sheet)
    area = (x0 + 1, y0 + TITLE_BLOCK_HEIGHT_MM + 1, x1 - 1, y1 - 1)
    boxes = {}
    for i, v in views.items():
        b = v.sheet_bounds()
        boxes[i] = (b.min[0], b.min[1], b.max[0], b.max[1])
    waiting = [d for d in model.dimensions if d.kind == "diameter" and d.view in views]
    waiting.sort(key=lambda d: (-_to_sheet(views[d.view], d.p1)[1], d.id))
    while waiting:
        d = waiting[0]
        groups = {f"dim_{w.id}" for w in waiting}  # not placed yet, so not in the way
        lines = [ln for ln in out.lines if ln.group not in groups]
        center = _to_sheet(views[d.view], d.p1)
        found = place_outside(
            label := d.text_for(model.standard),
            TEXT_MM,
            center,
            math.dist(center, _to_sheet(views[d.view], d.p2)),
            boxes[d.view],
            area=area,
            lines=[ln.points for ln in lines],
            crossable=[ln.points for ln in lines if not ln.group.startswith("center")],
            texts=[_box_of(t) for t in out.texts if t.group not in groups],
            others=[b for i, b in boxes.items() if i != d.view],
        )
        waiting.pop(0)
        if found is None:
            continue
        group, (rim, end) = f"dim_{d.id}", found.leader
        n = math.dist(rim, end)
        inward = ((rim[0] - end[0]) / n, (rim[1] - end[1]) / n)
        _replace(out.lines, group, [Line(group, found.leader, 0.2), _arrow(group, rim, inward)])  # fmt: skip
        _replace(out.texts, group, [Text(group, found.x, found.y, label, anchor=found.anchor)])  # fmt: skip


def dxf_places(model: DrawingModel) -> dict[str, dict[str, Any]]:
    """Where the sheet has its dimensions, for the DXF that TechDraw writes (D-060, D-061).

    Sheet mm from the center of the dimension's view. ``text`` is the middle of the baseline. A hole callout has
    ``lines``, the segments of its leader. With layout rules 3 the sizes and depths are there too; each has ``line``,
    the Y (axis x) or X (axis y) of its dimension line. Position dimensions are not in a DXF (D-048 addendum 1).
    """
    out = build_primitives(model)
    views = {v.id: v for v in model.views}
    places: dict[str, dict[str, Any]] = {}
    for d in model.dimensions:
        if d.kind == "position" or d.view not in views:
            continue
        if d.kind != "diameter" and model.layout_rules < 3:
            continue
        cx, cy = views[d.view].center_mm
        text = next(t for t in out.texts if t.group == f"dim_{d.id}")
        box = _box_of(text)
        places[d.id] = {
            "text": [round((box[0] + box[2]) / 2 - cx, 4), round(text.y - cy, 4)],
        }
        if d.kind != "diameter":
            level = 1 if d.axis == "x" else 0
            places[d.id]["line"] = round(
                _dimension_line(out, f"dim_{d.id}")[0][level] - (cx, cy)[level], 4
            )
            continue
        places[d.id]["lines"] = [
            [[round(x - cx, 4), round(y - cy, 4)] for x, y in pair]
            for ln in out.lines
            if ln.group == f"dim_{d.id}"
            for pair in zip(ln.points, ln.points[1:])
        ]
    return places


def _dimension_line(out: Primitives, group: str) -> tuple[Point, ...]:
    """The dimension line of a size: ``_linear`` draws it third, after the two extension lines."""
    return [ln for ln in out.lines if ln.group == group][2].points


def _replace(items: list, group: str, new: list) -> None:
    """Put ``new`` where the items of ``group`` were, so the order of the groups in the file is kept."""
    at = next(i for i, x in enumerate(items) if x.group == group)
    kept = [x for x in items if x.group != group]
    items[:] = kept[:at] + new + kept[at:]


def _section(v: ViewModel, views: dict[str, ViewModel], out: Primitives) -> None:
    """Hatch and outline of the cut face, and the cutting-plane line on the base view (ADR D-047)."""
    if v.hatch:
        loops = [[_to_sheet(v, p) for p in loop] for loop in v.hatch]
        box = v.sheet_bounds()
        # Closer lines on a small view, so it still reads as hatched.
        spacing = min(HATCH_MM, max(1.0, min(box.width, box.height) / 4))
        for loop in loops:
            out.lines.append(
                Line(f"hatch_{v.id}_outline", (*loop, loop[0]), CUT_OUTLINE_MM)
            )
        for a, b in hatch_lines(loops, spacing):
            out.lines.append(Line(f"hatch_{v.id}", (a, b), 0.13))
    base = views.get(v.base_view or "")
    if v.cut_line is None or base is None:
        return
    group = f"cutline_{v.id}"
    p1, p2 = _to_sheet(base, v.cut_line.p1), _to_sheet(base, v.cut_line.p2)
    n = math.dist(p1, p2) or 1.0
    ux, uy = (p2[0] - p1[0]) / n, (p2[1] - p1[1]) / n
    p1 = (p1[0] - ux * CUT_OVERRUN_MM, p1[1] - uy * CUT_OVERRUN_MM)
    p2 = (p2[0] + ux * CUT_OVERRUN_MM, p2[1] + uy * CUT_OVERRUN_MM)
    out.lines.append(Line(group, (p1, p2), 0.18, CENTER_DASH_MM))
    dx, dy = v.cut_line.arrows
    for end in (p1, p2):
        tip = (end[0] + dx * CUT_ARROW_MM, end[1] + dy * CUT_ARROW_MM)
        out.lines.append(Line(group, (end, tip), 0.35))
        out.lines.append(_arrow(group, tip, (dx, dy)))
        out.texts.append(
            Text(
                group,
                tip[0] + dx * 2.5,
                tip[1] + dy * 2.5 - 1.2,
                v.cut_line.label,
                TEXT_MM,
                "middle",
            )
        )


def _circle_points(center: Point, radius: float) -> tuple[Point, ...]:
    """A closed circle as a polyline (72 chords), in sheet mm."""
    points = [
        (
            center[0] + radius * math.cos(k * math.pi / 36),
            center[1] + radius * math.sin(k * math.pi / 36),
        )
        for k in range(72)
    ]
    return (*points, points[0])


def _detail(
    v: ViewModel, base: ViewModel, circle: DetailCircle, out: Primitives
) -> None:
    """The detail circle with its letter on the base view, and the border of the detail view (ADR D-047)."""
    group = f"detailcircle_{v.id}"
    center, radius = _to_sheet(base, circle.center), circle.radius_mm * base.scale
    out.lines.append(Line(group, _circle_points(center, radius), 0.18))
    reach = (radius + 1.5) * math.sqrt(0.5)
    out.texts.append(
        Text(group, center[0] + reach, center[1] + reach, circle.label, TEXT_MM)
    )
    border = _circle_points(v.center_mm, circle.radius_mm * v.scale)
    out.lines.append(Line(f"view_{v.id}_border", border, 0.18))


def _title_block_v2(
    model: DrawingModel, out: Primitives, x0: float, y0: float, x1: float
) -> None:
    """The generated title block (F33 2e fields) in a grid of ``TB_COLUMNS`` x ``TB_ROWS`` cells.

    Each cell is ``label: value`` in one line of text. Values are drawn as given; markup is escaped by
    the writers, never here. A field outside ``FIELD_LABELS`` is drawn with its raw key as label.
    """
    cells = [
        (FIELD_LABELS.get(key, key), value)
        for key, value in model.title_block.items()
        if key != "footer"
    ]
    footer = model.title_block.get("footer", "")
    width = (x1 - x0 - 6.0) / TB_COLUMNS
    row_step = (TITLE_BLOCK_HEIGHT_MM - 3.0) / TB_ROWS
    for index, (label, value) in enumerate(cells):
        col, row = index // TB_ROWS, index % TB_ROWS
        if col >= TB_COLUMNS:
            break  # more fields than cells: the field list is fixed in titleblock.py
        x = x0 + 3 + col * width
        y = y0 + TITLE_BLOCK_HEIGHT_MM - 3.0 - row * row_step
        text = f"{label}: {value}" if label else value
        out.texts.append(Text("titleblock", x, y, text, TB_TEXT_MM))
    if footer:
        out.texts.append(Text("titleblock", x1 - 3, y0 + 1.5, footer, 2.2, "end"))


def center_mark_group(view_id: str, hole_index: int) -> str:
    """Group id of one mark. ``-`` cannot occur in a view id, so ids never run into each other."""
    return f"centermark_{view_id}-{hole_index}"


def _center_marks(v: ViewModel, out: Primitives) -> None:
    """A cross over each marked hole, reaching past its rim."""
    for mark in v.center_marks:
        x, y = _to_sheet(v, mark.center)
        reach = mark.radius_mm * v.scale + CENTER_OVERRUN_MM
        group = center_mark_group(v.id, mark.hole_index)
        out.lines.append(Line(group, ((x - reach, y), (x + reach, y)), 0.18))
        out.lines.append(Line(group, ((x, y - reach), (x, y + reach)), 0.18))


def _center_lines(
    model: DrawingModel, views: dict[str, ViewModel], out: Primitives
) -> None:
    """Center lines through the centers of the dimensioned holes (one per diameter dimension).

    A hole in a group of equal holes is dimensioned once, so only that hole gets center lines.
    """
    for d in model.dimensions:
        v = views.get(d.view)
        if v is None or d.kind != "diameter" or v.center_marks:
            continue  # a view with center marks draws no center lines (D-048 addendum 4)
        c = _to_sheet(v, d.p1)
        rim = _to_sheet(v, d.p2)
        reach = math.dist(c, rim) + CENTER_OVERRUN_MM
        group = f"center_{d.id}"
        out.lines.append(
            Line(
                group,
                ((c[0] - reach, c[1]), (c[0] + reach, c[1])),
                0.18,
                CENTER_DASH_MM,
            )
        )
        out.lines.append(
            Line(
                group,
                ((c[0], c[1] - reach), (c[0], c[1] + reach)),
                0.18,
                CENTER_DASH_MM,
            )
        )


def _notes(model: DrawingModel, out: Primitives, x0: float, y1: float) -> None:
    """The notes block, top left inside the frame. Lines are typed by the person (validated upstream)."""
    if not model.notes:
        return
    out.texts.append(Text("notes", x0 + 3, y1 - NOTES_HEAD_MM, "Notes", 3.0))
    for index, note in enumerate(model.notes):
        out.texts.append(
            Text(
                "notes",
                x0 + 3,
                y1 - NOTES_FIRST_MM - index * NOTES_STEP_MM,
                f"{index + 1}. {note}",
                2.6,
            )
        )
