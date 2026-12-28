"""Independent checks of a drawing (C14 style, F24, ADR D-035).

The runtime measures; this module decides. A dimension is compared three ways: against the value the
**source model** gives (``expected_mm`` from the plan), against its own drawn points (so a label
that disagrees with its geometry is caught), and, after export, against the text in the file.
All functions return C14 check dicts and never state compliance, fit or manufacturability.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from engineering.drawing_engine.models import (
    Projection,
    SCALE_TOLERANCE,
    Box2D,
    DrawingModel,
    ViewModel,
    detail_bases,
    scale_label,
    usable_rect,
)
from engineering.drawing_engine.pdf import pdf_text, read_pdf
from engineering.drawing_engine.layout import view_point
from engineering.drawing_engine.plan import (
    same_circle,
    VIEW_AXES,
    PlannedDimension,
    over_limit_reason,
)
from engineering.drawing_engine.proposals import hidden_from
from engineering.drawing_engine.dxf import plain_text, read_dxf, read_texts, text_places
from engineering.drawing_engine.primitives import (
    FIELD_LABELS,
    build_primitives,
    dxf_places,
    is_f33,
    is_v2,
)
from engineering.drawing_engine.labels import box_hits_line, boxes_meet, text_box
from engineering.drawing_engine.regions import enclosed_area, loops_area
from engineering.drawing_engine.standards import (
    ARRANGEMENTS,
    projection_allowed,
    projection_label,
)

LINEAR_TOL_MM = 0.01


def _check(
    check_id: str,
    kind: str,
    expected: Any,
    measured: Any,
    tol: Any,
    unit: str,
    passed: bool,
    msg: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "type": kind,
        "expected": expected,
        "measured": measured,
        "tolerance": tol,
        "unit": unit,
        "status": "pass" if passed else "fail",
        "message": msg,
    }


def overall_status(checks: list[dict[str, Any]]) -> str:
    """``fail`` when any check failed, else ``warn`` when any check warns, else ``pass``."""
    found = {c["status"] for c in checks}
    return "fail" if "fail" in found else "warn" if "warn" in found else "pass"


def _drawn_value(model: DrawingModel, dim_id: str) -> float | None:
    for d in model.dimensions:
        if d.id == dim_id:
            if d.kind == "diameter":
                return 2 * math.dist(d.p1, d.p2)
            idx = 0 if d.axis == "x" else 1
            return abs(d.p2[idx] - d.p1[idx])
    return None


def drawing_checks(
    model: DrawingModel,
    expected_views: list[str],
    planned: list[PlannedDimension],
    tolerance_mm: float = LINEAR_TOL_MM,
) -> list[dict[str, Any]]:
    """Checks of the drawing model against the plan taken from the source document.

    ``drawing_present``, ``view_count``, per view ``view_<id>_scale``, ``view_<id>_visible_edges``,
    ``sheet_fit_<id>``; per planned dimension ``dimension_present_<id>``, ``dimension_value_<id>``
    (drawing vs model, tolerance C3) and ``dimension_geometry_<id>`` (label vs its own points).
    """
    checks: list[dict[str, Any]] = []
    present = bool(model.views)
    checks.append(
        _check(
            "drawing_present",
            "drawing",
            True,
            present,
            None,
            "",
            present,
            "" if present else "The drawing has no views.",
        )
    )
    n = len(model.views)
    checks.append(
        _check(
            "view_count",
            "drawing",
            len(expected_views),
            n,
            0,
            "",
            n == len(expected_views),
            ""
            if n == len(expected_views)
            else f"Expected views {expected_views}, found {[v.direction for v in model.views]}.",
        )
    )
    ux0, uy0, ux1, uy1 = usable_rect(model.sheet, len(model.notes))
    bases = detail_bases(model.views)
    for v in model.views:
        # A detail view has its own declared ratio; every other view is at the sheet scale.
        base = bases.get(v.id)
        circle = base.detail_circle if base else None
        scale = float(circle.ratio) if circle else model.scale
        ok = abs(v.scale - scale) <= SCALE_TOLERANCE
        checks.append(
            _check(
                f"view_{v.id}_scale",
                "scale",
                scale,
                v.scale,
                SCALE_TOLERANCE,
                "",
                ok,
                ""
                if ok
                else f"View {v.id!r} has scale {v.scale:g}, the {'declared ratio' if circle else 'sheet scale'} is {scale:g}.",
            )
        )
        e = len(v.edges)
        checks.append(
            _check(
                f"view_{v.id}_visible_edges",
                "edges",
                ">0",
                e,
                None,
                "",
                e > 0,
                "" if e > 0 else f"View {v.id!r} shows no visible edges.",
            )
        )
        sb = v.sheet_bounds()
        inside = (
            sb.min[0] >= ux0
            and sb.min[1] >= uy0
            and sb.max[0] <= ux1
            and sb.max[1] <= uy1
        )
        checks.append(
            _check(
                f"sheet_fit_{v.id}",
                "layout",
                "inside frame",
                "inside" if inside else "outside",
                None,
                "",
                inside,
                ""
                if inside
                else f"View {v.id!r} does not fit inside the drawing frame at scale {model.scale:g}.",
            )
        )
    by_id = {d.id: d for d in model.dimensions}
    for p in planned:
        d = by_id.get(p.id)
        checks.append(
            _check(
                f"dimension_present_{p.id}",
                "dimension",
                True,
                d is not None,
                None,
                "",
                d is not None,
                "" if d else f"Dimension {p.id!r} is missing from the drawing.",
            )
        )
        if d is None:
            continue
        if p.hole_indexes is not None:
            # The holes themselves, not only how many: a callout that leaves out two holes also counts right.
            same = sorted(d.hole_indexes or []) == sorted(p.hole_indexes)
            checks.append(
                _check(
                    f"dimension_holes_{p.id}",
                    "dimension",
                    sorted(p.hole_indexes),
                    sorted(d.hole_indexes or []),
                    None,
                    "",
                    same,
                    ""
                    if same
                    else f"Dimension {p.id!r} does not stand for the holes that are alike in the part.",
                )
            )
        ok = abs(d.value_mm - p.expected_mm) <= tolerance_mm
        checks.append(
            _check(
                f"dimension_value_{p.id}",
                "dimension",
                p.expected_mm,
                round(d.value_mm, 6),
                tolerance_mm,
                "mm",
                ok,
                ""
                if ok
                else f"Dimension {p.id!r} shows {d.value_mm:.3f} mm but the model measures {p.expected_mm:.3f} mm.",
            )
        )
        drawn = _drawn_value(model, p.id)
        gok = drawn is not None and abs(drawn - d.value_mm) <= tolerance_mm
        checks.append(
            _check(
                f"dimension_geometry_{p.id}",
                "dimension",
                round(d.value_mm, 6),
                None if drawn is None else round(drawn, 6),
                tolerance_mm,
                "mm",
                gok,
                ""
                if gok
                else f"Dimension {p.id!r} does not match the points it is drawn between.",
            )
        )
    return checks


def export_checks(fmt: str, data: bytes, model: DrawingModel) -> list[dict[str, Any]]:
    """``export_nonempty`` and ``export_reread`` for an SVG or PDF file's bytes.

    SVG must parse as XML and contain every dimension text. PDF must start with ``%PDF-``, end with
    ``%%EOF``, have a valid ``startxref``, read back one page and contain every dimension text.
    """
    checks = [
        _check(
            "export_nonempty",
            "export",
            ">0",
            len(data),
            None,
            "bytes",
            len(data) > 0,
            "" if data else "The exported file is empty.",
        )
    ]
    texts = [d.text_for(model.standard) for d in model.dimensions]
    if fmt == "SVG":
        try:
            root = ET.fromstring(data)
            found = {
                (t.text or "") for t in root.iter("{http://www.w3.org/2000/svg}text")
            }
            missing = [t for t in texts if t not in found]
            ok = not missing
            msg = (
                "" if ok else f"The SVG does not contain the dimension texts {missing}."
            )
            measured: Any = {
                "parsed": True,
                "dimension_texts": len(texts) - len(missing),
            }
        except ET.ParseError as exc:
            ok, msg, measured = (
                False,
                f"The SVG is not valid XML: {exc}",
                {"parsed": False},
            )
        checks.append(
            _check(
                "export_reread",
                "export",
                {"parsed": True, "dimension_texts": len(texts)},
                measured,
                None,
                "",
                ok,
                msg,
            )
        )
    else:
        facts = read_pdf(data)
        missing = [t for t in texts if pdf_text(t) not in facts["text"]]
        ok = (
            facts["header_ok"]
            and facts["eof_ok"]
            and facts["xref_ok"]
            and facts["pages"] == 1
            and not missing
        )
        msg = (
            ""
            if ok
            else f"The PDF failed its re-read: {{header {facts['header_ok']}, eof {facts['eof_ok']}, xref {facts['xref_ok']}, pages {facts['pages']}, missing texts {missing}}}."
        )
        checks.append(
            _check(
                "export_reread",
                "export",
                {"pages": 1, "dimension_texts": len(texts)},
                {
                    "pages": facts["pages"],
                    "dimension_texts": len(texts) - len(missing),
                    "header": facts["header_ok"],
                    "eof": facts["eof_ok"],
                    "xref": facts["xref_ok"],
                },
                None,
                "",
                ok,
                msg,
            )
        )
    return checks


SHEET_CHECK_IDS = (
    "projection_arrangement",
    "projection_symbol_present",
    "views_inside_sheet",
    "views_no_overlap",
    "titleblock_fields",
)


def _overlaps(a: Box2D, b: Box2D) -> bool:
    """True when two boxes share interior area (touching edges do not count)."""
    eps = 1e-9
    return (
        a.min[0] < b.max[0] - eps
        and b.min[0] < a.max[0] - eps
        and a.min[1] < b.max[1] - eps
        and b.min[1] < a.max[1] - eps
    )


def _inside(box: Box2D, usable: tuple[float, float, float, float]) -> bool:
    x0, y0, x1, y1 = usable
    eps = 1e-9
    return (
        box.min[0] >= x0 - eps
        and box.min[1] >= y0 - eps
        and box.max[0] <= x1 + eps
        and box.max[1] <= y1 + eps
    )


def _arrangement_measured(
    front: ViewModel, other: ViewModel, axis: int, low_name: str, high_name: str
) -> str:
    """``low_name`` when ``other`` is below/left of the front view, ``high_name`` above/right, else ``same``."""
    a, b = other.center_mm[axis], front.center_mm[axis]
    if a < b:
        return low_name
    if a > b:
        return high_name
    return "same"


_PLACES = {
    "below_front": "below the front view",
    "above_front": "above the front view",
    "left_of_front": "left of the front view",
    "right_of_front": "right of the front view",
}


def arrangement_checks(model: DrawingModel) -> list[dict[str, Any]]:
    """``projection_arrangement``: the views lie where the stated projection puts them. Empty without a front view
    or without another view to compare it with.

    The message of a failure names the stated and the drawn projection, the views, and what to do (D-057).
    """
    # A section shares its direction with a plain view but is not part of the projection arrangement.
    plain = [v for v in model.views if v.kind not in ("section", "detail")]
    front = next((v for v in plain if v.id == "front" or v.direction == "front"), None)
    top = next((v for v in plain if v.direction == "top"), None)
    sides = [
        v
        for d in ("right", "left")
        if (v := next((x for x in plain if x.direction == d), None))
    ]
    if front is None or (top is None and not sides):
        return []
    # ``side`` when there is one, as before; both are named by their direction.
    names = {"side" if len(sides) == 1 else v.direction: v for v in sides}
    if top is not None:
        names = {"top": top, **names}

    def wanted(projection: Projection) -> dict[str, str]:
        rule = ARRANGEMENTS[projection]
        by = {"top": rule.top, "right": rule.right_side, "left": rule.left_side}
        return {k: by[v.direction] for k, v in names.items()}

    expected = wanted(model.projection)
    measured = {
        k: _arrangement_measured(front, v, 1, "below_front", "above_front")
        if k == "top"
        else _arrangement_measured(front, v, 0, "left_of_front", "right_of_front")
        for k, v in names.items()
    }
    message = f"{model.projection} arrangement"
    wrong = [k for k in names if expected[k] != measured[k]]
    if wrong:
        other: Projection = (
            "first_angle" if model.projection == "third_angle" else "third_angle"
        )
        drawn = (
            projection_label(other)
            if measured == wanted(other)
            else "neither first nor third angle"
        )
        found = ", ".join(
            f"{names[k].id!r} is {_PLACES.get(measured[k], 'level with the front view')}"
            for k in wrong
        )
        places = ", ".join(f"{names[k].id!r} {_PLACES[expected[k]]}" for k in wrong)
        message = (
            f"The sheet states {projection_label(model.projection)}, but its views are drawn as {drawn}: {found}. "
            f"To fix it, place {places}"
        )
        if measured == wanted(other) and projection_allowed(model.standard, other):
            message += f", or make the drawing again with the projection {other}"
        elif model.standard == "ASME":
            message += "; ASME allows only third-angle"
        message += "."
    return [
        _check(
            "projection_arrangement",
            "drawing",
            expected,
            measured,
            None,
            "",
            not wrong,
            message,
        )
    ]


def export_refusal(checks: list[dict[str, Any]]) -> str:
    """The error text of a refused export. A wrong arrangement is explained; other checks are named by id."""
    failed = [c for c in checks if c["status"] == "fail"]
    told = [c for c in failed if c["id"] == "projection_arrangement"]
    ids = ", ".join(c["id"] for c in failed if c not in told)[:200]
    if not told:
        return f"The drawing does not match the part: {ids}"
    return told[0]["message"] + (f" Other failed checks: {ids}" if ids else "")


def sheet_checks(model: DrawingModel) -> list[dict[str, Any]]:
    """F33 2g checks of a sheet built with v2 data (generated title block). Measurements, never a verdict.

    ``projection_arrangement`` (the front, top and right or left views sit where the projection puts
    them), ``projection_symbol_present`` (the projection text label is drawn), ``views_inside_sheet`` and
    ``views_no_overlap`` (view boxes without their dimension stacks, against the usable sheet area),
    ``titleblock_fields`` (every field of the F33 2e set is present). The layout reserves the room for
    the notes block (D-046 addendum 5), and views may not reach into it. A sheet without v2 data fails ``titleblock_fields``: F24 data
    has no generated title block.
    """
    checks = arrangement_checks(model)
    label = projection_label(model.projection)
    drawn = f"Projection: {label}"
    texts = [t.text for t in build_primitives(model).texts]
    checks.append(
        _check(
            "projection_symbol_present",
            "drawing",
            drawn,
            model.title_block.get("projection"),
            None,
            "",
            drawn in texts and model.title_block.get("projection") == label,
            "text label only (F33-SYMBOL)",
        )
    )
    usable = usable_rect(model.sheet, len(model.notes))
    boxes = {v.id: v.sheet_bounds() for v in model.views}
    outside = sorted(v for v, b in boxes.items() if not _inside(b, usable))
    checks.append(
        _check(
            "views_inside_sheet",
            "drawing",
            [],
            outside,
            None,
            "",
            not outside,
            "view boxes without dimension stacks",
        )
    )
    ids = sorted(boxes)
    clashes = [
        [a, b]
        for i, a in enumerate(ids)
        for b in ids[i + 1 :]
        if _overlaps(boxes[a], boxes[b])
    ]
    checks.append(
        _check("views_no_overlap", "drawing", [], clashes, None, "", not clashes)
    )
    missing = sorted(set(FIELD_LABELS) - set(model.title_block))
    empty = sorted(
        k for k, v in model.title_block.items() if k != "approved_by" and not v.strip()
    )
    checks.append(
        _check(
            "titleblock_fields",
            "drawing",
            sorted(FIELD_LABELS),
            {"missing": missing, "empty": empty},
            None,
            "",
            is_v2(model) and not missing and not empty,
            "" if is_v2(model) else "no generated title block (F24 data)",
        )
    )
    return checks


CUT_AREA_REL_TOL = 0.01
_SVG = "{http://www.w3.org/2000/svg}"
_ROUNDING_GAP_MM = 0.01  # sheet mm; the SVG writes three decimals


def _svg_polylines(root: ET.Element, group: str) -> list[list[tuple[float, float]]]:
    """Points (sheet mm, Y down as in the file) of every polyline of one group."""
    out = []
    for g in root.iter(f"{_SVG}g"):
        if g.get("id") == group:
            for line in g.iter(f"{_SVG}polyline"):
                pairs = (p.split(",") for p in (line.get("points") or "").split())
                out.append([(float(x), float(y)) for x, y in pairs])
    return out


def section_checks(svg: bytes, model: DrawingModel) -> list[dict[str, Any]]:
    """``section_<id>_hatch_area`` for every section view, measured in the SVG file (D-047 addendum 1).

    Three areas must agree within 1 %:

    * expected: ``expected_cut_area_mm2``, the ``Part`` slice of the solid;
    * edges: the regions TechDraw's own section edges enclose in the file, where the solid has material.
      This is the independent check of the expected area;
    * hatch: the hatch outline in the file. It is built from the same slice as the expected area, so on its
      own it only proves that the hatch was drawn and saved as computed.
    """
    sections = [v for v in model.views if v.kind == "section"]
    if not sections:
        return []
    root = ET.fromstring(svg)
    height = float((root.get("viewBox") or "0 0 0 0").split()[3])
    checks = []
    for v in sections:
        unit = v.scale * v.scale
        hatch = loops_area(_svg_polylines(root, f"hatch_{v.id}_outline")) / unit
        lines = len(_svg_polylines(root, f"hatch_{v.id}"))
        points = [
            (
                v.center_mm[0] + x * v.scale,
                height - (v.center_mm[1] + y * v.scale),
            )
            for x, y in v.cut_material_points
        ]
        drawn, _ = enclosed_area(
            _svg_polylines(root, f"view_{v.id}"), points, _ROUNDING_GAP_MM
        )
        edges = None if drawn is None else drawn / unit
        expected = v.expected_cut_area_mm2
        why = []
        if not expected:
            why.append("no expected area")
        if edges is None:
            why.append("the view's edges enclose no cut face")
        if not lines:
            why.append("no hatch lines")
        if expected and abs(hatch - expected) > CUT_AREA_REL_TOL * expected:
            why.append("the hatch does not match the slice")
        if expected and edges is not None:
            if abs(edges - expected) > CUT_AREA_REL_TOL * expected:
                why.append("the view's edges do not match the slice")
            if abs(hatch - edges) > CUT_AREA_REL_TOL * expected:
                why.append("the hatch does not match the view's edges")
        checks.append(
            _check(
                f"section_{v.id}_hatch_area",
                "section",
                None if expected is None else round(expected, 4),
                {
                    "hatch": round(hatch, 4),
                    "edges": None if edges is None else round(edges, 4),
                    "hatch_lines": lines,
                },
                CUT_AREA_REL_TOL,
                "mm2",
                not why,
                "; ".join(why),
            )
        )
    return checks


DETAIL_RATIO_REL_TOL = 0.01
_DETAIL_POSITION_TOL_MM = 0.05  # sheet mm


@dataclass(frozen=True)
class DetailTarget:
    """The feature a detail view must show, from the part's own measurement (not from the drawing)."""

    hole_index: int
    center: tuple[float, float]  # base view units, origin at the view's center
    diameter_mm: float


def detail_target(
    source_model: dict[str, Any], hole_index: int, direction: str
) -> DetailTarget:
    """Where hole ``hole_index`` is in the ``direction`` view, from the part's bounding box and hole list."""
    body = source_model["body"]
    lo, hi = body["bounding_box_mm"]["min"], body["bounding_box_mm"]["max"]
    hole = body["holes"][hole_index]
    offset = [float(c) - (a + b) / 2 for c, a, b in zip(hole["center_mm"], lo, hi)]
    center = view_point(direction, offset)
    return DetailTarget(hole_index, center, float(hole["diameter_mm"]))


def _fit_circle(
    points: list[tuple[float, float]],
) -> tuple[tuple[float, float], float] | None:
    """Center and radius of a closed round polyline, else ``None``."""
    if len(points) < 9 or math.dist(points[0], points[-1]) > _ROUNDING_GAP_MM:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    radii = [math.dist(center, p) for p in points]
    mean = sum(radii) / len(radii)
    if max(abs(r - mean) for r in radii) > max(0.02 * mean, _ROUNDING_GAP_MM):
        return None
    return center, mean


def _rings(
    lines: list[list[tuple[float, float]]], center: tuple[float, float], limit: float
) -> list[float]:
    """Radii of the full circles drawn around ``center``, smaller than ``limit``, smallest first."""
    fits = [f for f in map(_fit_circle, lines) if f]
    return sorted(
        r
        for c, r in fits
        if math.dist(c, center) <= _DETAIL_POSITION_TOL_MM and r < limit
    )


def _off_lines(p: tuple[float, float], lines: list[list[tuple[float, float]]]) -> float:
    """Distance from ``p`` to the nearest drawn segment."""
    best = math.inf
    for line in lines:
        for a, b in zip(line, line[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = dx * dx + dy * dy
            t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n if n else 0.0
            t = min(1.0, max(0.0, t))
            best = min(best, math.dist(p, (a[0] + t * dx, a[1] + t * dy)))
    return best


def detail_checks(
    svg: bytes, model: DrawingModel, targets: dict[str, DetailTarget]
) -> list[dict[str, Any]]:
    """``detail_<id>_scale_measured`` for every detail view, measured in the SVG file (D-048 addendum 3).

    How the view was placed: TechDraw's ``Scale`` property is set to the declared ratio and ``AnchorPoint`` to
    the hole's position. How it is checked: neither property is read. The circles drawn in the saved file are
    measured, and

    * ``ratio_from_part``: the hole's drawn diameter in the detail / its diameter in the part;
    * ``ratio_from_base``: the same circle in the detail / in the base view, times the sheet scale;
    * the detail circle on the base view is centered on the hole's position in the part;
    * everything drawn in the detail is, at the measured ratio, also drawn there in the base view;
    * the printed text states the declared ratio.

    Shared input: the hole's position and diameter come from ``_measure_holes`` for both the placement and
    the check, so a wrong hole measurement is not caught here.
    """
    details = [v for v in model.views if v.kind == "detail"]
    if not details:
        return []
    root = ET.fromstring(svg)
    height = float((root.get("viewBox") or "0 0 0 0").split()[3])
    bases = detail_bases(model.views)
    checks = []
    for v in details:
        base, target = bases.get(v.id), targets.get(v.id)
        circle = base.detail_circle if base else None
        declared = circle.ratio if circle else None
        why: list[str] = []
        from_part = from_base = offset = None
        marks = _svg_polylines(root, f"detailcircle_{v.id}")
        borders = _svg_polylines(root, f"view_{v.id}_border")
        mark = _fit_circle(marks[0]) if marks else None
        border = _fit_circle(borders[0]) if borders else None
        if base is None or declared is None or mark is None or border is None:
            why.append("no detail circle on a base view")
        elif target is None:
            why.append("no feature to compare with")
        else:
            base_lines = _svg_polylines(root, f"view_{base.id}")
            lines = _svg_polylines(root, f"view_{v.id}")
            wanted = (
                base.center_mm[0] + target.center[0] * base.scale,
                height - (base.center_mm[1] + target.center[1] * base.scale),
            )
            offset = math.dist(mark[0], wanted)
            if offset > _DETAIL_POSITION_TOL_MM:
                why.append("the detail circle is not on the feature")
            in_base = _rings(base_lines, mark[0], mark[1])
            in_detail = _rings(lines, border[0], border[1])
            half = target.diameter_mm / 2
            hole = next(
                (
                    k
                    for k, r in enumerate(in_base)
                    if abs(r - half * base.scale)
                    <= max(DETAIL_RATIO_REL_TOL * r, _ROUNDING_GAP_MM)
                ),
                None,
            )
            if hole is None:
                why.append("the feature is not inside the detail circle")
            elif len(in_detail) != len(in_base):
                why.append("the detail does not show the circles of the base view")
            else:
                from_part = in_detail[hole] / half
                from_base = in_detail[hole] / in_base[hole] * model.scale
                if any(
                    abs(r - declared) > DETAIL_RATIO_REL_TOL * declared
                    for r in (from_part, from_base)
                ):
                    why.append("the drawn ratio is not the declared ratio")
                back = in_base[hole] / in_detail[hole]
                strays = max(
                    _off_lines(
                        (
                            mark[0][0] + (x - border[0][0]) * back,
                            mark[0][1] + (y - border[0][1]) * back,
                        ),
                        base_lines,
                    )
                    for line in lines
                    for x, y in line
                )
                if strays > _DETAIL_POSITION_TOL_MM:
                    why.append("the detail shows something the base view does not")
        texts = {
            (t.text or "")
            for g in root.iter(f"{_SVG}g")
            if g.get("id") == f"view_{v.id}"
            for t in g.iter(f"{_SVG}text")
        }
        if declared and f"{v.label} ({scale_label(declared)})" not in texts:
            why.append("the declared ratio is not printed at the view")
        checks.append(
            _check(
                f"detail_{v.id}_scale_measured",
                "detail",
                declared,
                {
                    "ratio_from_part": None
                    if from_part is None
                    else round(from_part, 4),
                    "ratio_from_base": None
                    if from_base is None
                    else round(from_base, 4),
                    "circle_offset_mm": None if offset is None else round(offset, 4),
                },
                DETAIL_RATIO_REL_TOL,
                "",
                not why,
                "; ".join(why),
            )
        )
    return checks


CENTER_MARK_TOL_MM = 0.05  # sheet mm


def center_mark_checks(
    svg: bytes,
    model: DrawingModel,
    marked_views: list[str],
    source_model: dict[str, Any],
    recognized: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """``view_<id>_center_marks`` for every view that was asked to have marks (D-048 addendum 4).

    Placed from: ``_measure_holes``, projected by the runtime. Checked against: ``recognized``, the hole
    centers of the F22 recognizer (a separate rule), projected here. The marks are read from the SVG file.
    Every recognized hole that the view shows as a circle needs one mark, and every mark needs such a hole.

    Both rules read the same solid. The check proves that the marks are drawn at the measured centers, not
    that the measurement is right.
    """
    if not marked_views:
        return []
    root = ET.fromstring(svg)
    height = float((root.get("viewBox") or "0 0 0 0").split()[3])
    box = source_model["body"]["bounding_box_mm"]
    mid = [(a + b) / 2 for a, b in zip(box["min"], box["max"])]
    views = {v.id: v for v in model.views}
    checks = []
    for vid in marked_views:
        v = views[vid]
        circles = [
            f for f in map(_fit_circle, _svg_polylines(root, f"view_{vid}")) if f
        ]
        wanted: list[tuple[float, float]] = []
        for hole in recognized:
            if any(
                abs(hole["axis"]["xyz".index(a)]) > 1e-6 for a in VIEW_AXES[v.direction]
            ):
                continue  # not seen as a circle in this view
            x, y = view_point(
                v.direction, [c - m for c, m in zip(hole["center_mm"], mid)]
            )
            at = (
                v.center_mm[0] + x * v.scale,
                height - (v.center_mm[1] + y * v.scale),
            )
            radius = hole["diameter_mm"] / 2 * v.scale
            shown = any(
                math.dist(c, at) <= CENTER_MARK_TOL_MM
                and abs(r - radius) <= max(0.01 * radius, _ROUNDING_GAP_MM)
                for c, r in circles
            )
            # Two bores on one axis are one circle in the view, and get one mark.
            if shown and not any(
                math.dist(at, w) <= CENTER_MARK_TOL_MM for w in wanted
            ):
                wanted.append(at)
        prefix = f"centermark_{vid}-"
        marks: list[list[tuple[float, float]]] = []
        for g in root.iter(f"{_SVG}g"):
            if (g.get("id") or "").startswith(prefix):
                lines = _svg_polylines(root, g.get("id") or "")
                marks.append(
                    [
                        ((p[0][0] + p[-1][0]) / 2, (p[0][1] + p[-1][1]) / 2)
                        for p in lines
                    ]
                )
        free = list(wanted)
        misplaced, worst = 0, 0.0
        for lines_at in marks:
            near = min(
                free,
                key=lambda w: max(
                    (math.dist(p, w) for p in lines_at), default=math.inf
                ),
                default=None,
            )
            off = (
                math.inf
                if near is None or len(lines_at) != 2
                else max(math.dist(p, near) for p in lines_at)
            )
            if off > CENTER_MARK_TOL_MM:
                misplaced += 1
            else:
                worst = max(worst, off)
                free.remove(near)
        why = []
        if misplaced:
            why.append(f"{misplaced} center marks are not on a recognized hole")
        if free:
            why.append(f"{len(free)} recognized holes have no center mark")
        if not wanted:
            why.append("the view shows no recognized hole")
        checks.append(
            _check(
                f"view_{vid}_center_marks",
                "drawing",
                {"marks": len(wanted)},
                {
                    "marks": len(marks),
                    "misplaced": misplaced,
                    "missing": len(free),
                    "largest_offset_mm": round(worst, 4),
                },
                CENTER_MARK_TOL_MM,
                "mm",
                not why,
                "; ".join(why),
            )
        )
    return checks


def view_report(v: ViewModel) -> dict[str, Any]:
    """One entry of ``report.views`` (C15). Section views add their own keys; others are as in F24."""
    out: dict[str, Any] = {
        "id": v.id,
        "direction": v.direction,
        "edge_count": len(v.edges),
        "hidden_edge_count": len(v.hidden_edges),
    }
    if v.kind == "section":
        out |= {
            "kind": v.kind,
            "label": v.label,
            "base_view": v.base_view,
            "cut_area_mm2": v.expected_cut_area_mm2,
        }
    if v.kind == "detail":
        out |= {"kind": v.kind, "label": v.label, "scale": v.scale}
    return out


def vector_checks(pdf: bytes) -> list[dict[str, Any]]:
    """``pdf_vector_only``: the file has no image XObject (the drawing is lines and text only)."""
    found = sorted(
        {
            m.group(0).decode("ascii")
            for m in re.finditer(
                rb"/Subtype\s*/Image|/DCTDecode|/JPXDecode|/Type\s*/XObject", pdf
            )
        }
    )
    return [
        _check(
            "pdf_vector_only",
            "export",
            [],
            found,
            None,
            "",
            not found,
            "no image XObject in the PDF",
        )
    ]


_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_CALLOUT = re.compile(r"(\d+)[×X] Ø(\d+(?:\.\d+)?)")


def dxf_omissions(model: DrawingModel) -> list[str]:
    """Planned dimensions the DXF omits by declared rule: every hole position (D-048 addendum 1).

    TechDraw cannot write a circle-centre dimension headless, so these are derived from the planned
    kind, not counted or listed by hand. Sorted ids.
    """
    return sorted(d.id for d in model.dimensions if d.kind == "position")


def dxf_checks(data: bytes, model: DrawingModel) -> list[dict[str, Any]]:
    """``dxf_reread`` (D-048 point 4, addendum 1): entities exist, and every planned dimension is in the file
    except the declared omissions.

    A dimension is present when a text or a DIMENSION measurement of the file holds its value within
    ``LINEAR_TOL_MM`` (C3). The check fails when a dimension of any other kind is missing, or a missing one
    is not on the declared list.
    """
    try:
        facts = read_dxf(data)
    except ValueError as exc:
        return [
            _check("dxf_reread", "export", "readable DXF", str(exc), None, "", False)
        ]
    numbers = list(facts.numbers)
    # A number inside a note must not stand in for a missing dimension.
    notes = {f"{i}. {note}" for i, note in enumerate(model.notes, start=1)}
    # A callout is found as a whole, count and diameter; its count never stands in for a dimension (D-056).
    callouts: list[tuple[int, float]] = []
    for text in map(plain_text, facts.texts):
        if text in notes:
            continue
        if found := _CALLOUT.fullmatch(text):
            callouts.append((int(found[1]), float(found[2])))
            continue
        numbers += [float(m) for m in _NUMBER.findall(text)]
    declared = dxf_omissions(model)
    # Each number in the file can satisfy one dimension. Dimensions that are not declared omissions
    # are matched first, so a declared position cannot be "found" by another dimension's number.
    order = sorted(model.dimensions, key=lambda d: (d.kind == "position", d.id))
    missing_list: list[str] = []
    for d in order:
        if d.kind == "diameter" and (d.count or 1) > 1:
            pair = next(
                (
                    c
                    for c in callouts
                    if c[0] == d.count and abs(c[1] - d.value_mm) <= LINEAR_TOL_MM
                ),
                None,
            )
            if pair is None:
                missing_list.append(d.id)
            else:
                callouts.remove(pair)
            continue
        hit = next(
            (i for i, n in enumerate(numbers) if abs(n - d.value_mm) <= LINEAR_TOL_MM),
            None,
        )
        if hit is None:
            missing_list.append(d.id)
        else:
            numbers.pop(hit)
    missing = sorted(missing_list)
    undeclared = sorted(set(missing) - set(declared))
    passed = facts.entities > 0 and not undeclared
    return [
        _check(
            "dxf_reread",
            "export",
            {"entities": "> 0", "omitted": declared},
            {
                "entities": facts.entities,
                "missing": missing,
                "undeclared_missing": undeclared,
            },
            LINEAR_TOL_MM,
            "mm",
            passed,
            "every planned dimension is in the file except the declared omissions (D-048 addendum 1)",
        )
    ]


def dxf_place_checks(data: bytes, model: DrawingModel) -> list[dict[str, Any]]:
    """``dxf_text_places`` (D-061): in the saved DXF every dimension text, dimension line and note stands where the
    sheet has it. For a file of TechDraw and layout rules 3. ``warn``: the values are right either way.
    """
    texts, points = read_texts(data)
    centers = {v.id: v.center_mm for v in model.views}
    lines = dxf_places(model)
    off = set()
    for layer, place in text_places(model).items():
        near = [
            t
            for t in texts
            if t.layer == layer
            and max(abs(t.x - place.x), abs(t.y - place.y)) <= LINEAR_TOL_MM
        ]
        if len(near) != 1 or len([t for t in texts if t.layer == layer]) != 1:
            off.add(layer)
    for d in model.dimensions:
        if "line" in lines.get(d.id, {}):
            level = 1 if d.axis == "x" else 0
            at = points.get(f"dim_{d.id}")
            want = centers[d.view][level] + lines[d.id]["line"]
            if at is None or abs(at[level] - want) > LINEAR_TOL_MM:
                off.add(f"dim_{d.id}")
    check = _check(
        "dxf_text_places",
        "export",
        [],
        sorted(off),
        LINEAR_TOL_MM,
        "mm",
        not off,
        "" if not off else "Some texts of the DXF are not where the sheet has them.",
    )
    if off:
        check["status"] = "warn"
    return [check]


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _ids(ids: Iterable[str]) -> str:
    """The end of a warning that names every id. A page may fold away what follows ``Ids:``."""
    return " Ids: " + ", ".join(ids) + "."


DXF_OMISSION_CODE = "DXF_OMITS_DIMENSIONS"


def dxf_omission_warning(omitted: list[str]) -> dict[str, str]:
    """The export warning for a DXF that leaves out hole position dimensions (D-048 addendum 1).

    The envelope's ``Warning`` allows only ``code`` and ``message``; the ids are also in
    ``report.dxf_omitted``.
    """
    return {
        "code": DXF_OMISSION_CODE,
        "message": (
            f"The DXF lacks {_count(len(omitted), 'hole position dimension')}, because FreeCAD cannot write "
            "dimensions to hole centers into a DXF. They are in the SVG and PDF."
            + _ids(omitted)
        ),
    }


DXF_CENTER_MARK_CODE = "DXF_OMITS_CENTER_MARKS"


def dxf_center_mark_omissions(model: DrawingModel) -> list[str]:
    """``<view>:hole_<k>`` of every center mark. The app draws them, TechDraw writes the DXF without them."""
    return [f"{v.id}:hole_{m.hole_index}" for v in model.views for m in v.center_marks]


def dxf_center_mark_warning(omitted: list[str]) -> dict[str, str]:
    """The export warning for a DXF of a drawing with center marks (D-048 addendum 4)."""
    per_view = Counter(o.split(":")[0] for o in omitted)
    where = " and ".join(
        ("the hole" if n == 1 else f"all {n} holes") + f" marked in the {view} view"
        for view, n in per_view.items()
    )
    return {
        "code": DXF_CENTER_MARK_CODE,
        "message": f"The DXF lacks the center marks of {where}. They are in the SVG and PDF."
        + _ids(omitted),
    }


DXF_VIEW_GRAPHICS_CODE = "DXF_OMITS_VIEW_GRAPHICS"
_VIEW_GRAPHICS = {
    "label": "view labels (with the scale of a detail view)",
    "hatch": "section hatch",
    "cut_line": "cutting-plane line",
    "detail_circle": "detail circle",
}


def dxf_view_graphics_omissions(model: DrawingModel) -> list[str]:
    """``<view>:<what>`` of everything the app draws around the views and TechDraw does not write in the DXF.

    ``what`` is a key of ``_VIEW_GRAPHICS``. A cutting-plane line belongs to its section view, a detail circle to
    the base view that carries it, as in the model.
    """
    found = []
    for v in model.views:
        drawn = {
            "label": True,
            "hatch": bool(v.hatch),
            "cut_line": v.cut_line is not None,
            "detail_circle": v.detail_circle is not None,
        }
        found += [f"{v.id}:{what}" for what, is_drawn in drawn.items() if is_drawn]
    return found


def dxf_view_graphics_warning(omitted: list[str]) -> dict[str, str]:
    """The export warning for the omissions of ``dxf_view_graphics_omissions`` (D-062)."""
    texts = []
    for what, name in _VIEW_GRAPHICS.items():
        views = [o.split(":")[0] for o in omitted if o.endswith(f":{what}")]
        if views:
            texts.append(f"{name}: {', '.join(views)}")
    return {
        "code": DXF_VIEW_GRAPHICS_CODE,
        "message": "The DXF has no "
        + "; no ".join(texts)
        + ". They are in the SVG and PDF.",
    }


DXF_HIDDEN_EDGES_CODE = "DXF_HIDDEN_EDGES_SOLID"


def dxf_solid_hidden_edges(model: DrawingModel) -> list[str]:
    """Ids of the views with hidden edges: TechDraw writes those edges in the DXF as solid lines."""
    return [v.id for v in model.views if v.hidden_edges]


def dxf_hidden_edges_warning(views: list[str]) -> dict[str, str]:
    """The export warning for hidden edges that look like visible ones in the DXF (D-063)."""
    message = (
        "The DXF draws hidden edges as solid lines in "
        + ("this view: " if len(views) == 1 else "these views: ")
        + ", ".join(views)
        + ". They look like visible edges there; in the SVG and PDF they are dashed."
    )
    if "top" in views:  # the id the app gives a top view
        message += (
            " In a top view the usual cause is the outline of the underside,"
            " which counts as hidden."
        )
    return {"code": DXF_HIDDEN_EDGES_CODE, "message": message}


_HOLE_SKIP = re.compile(r"hole_(?:group_)?\d+")
_HOLE_NUMBER = re.compile(r"hole_(\d+)")
HOLE_SKIP_CODE = "DRAWING_OMITS_HOLES"


def hole_skips(model: DrawingModel) -> list[str]:
    """Ids of the holes that the plan declares as skipped."""
    return [s.id for s in model.skipped if _HOLE_SKIP.fullmatch(s.id)]


def hole_skip_warning(model: DrawingModel) -> dict[str, str]:
    """The export warning for holes without dimensions (D-050). Each reason is one sentence; the ids follow."""
    ids = set(hole_skips(model))
    reasons: dict[str, list[str]] = {}
    for item in model.skipped:
        if item.id in ids:
            reasons.setdefault(item.reason, []).append(item.id)
    sentences = [_skip_sentence(why, names, model.hole_limit) for why, names in reasons.items()]  # fmt: skip
    return {
        "code": HOLE_SKIP_CODE,
        "message": " ".join(sentences)
        + _ids(name for names in reasons.values() for name in _ranges(names)),
    }


_GROUP_REASON = re.compile(r"no callout: (\d+) more hole\(s\) like these (\d+) are .*")


def _skip_sentence(reason: str, names: list[str], limit: int) -> str:
    """One stored reason in plain words. The stored text itself stays: it is part of saved drawings."""
    if group := _GROUP_REASON.fullmatch(reason):
        more, shown = int(group[1]), int(group[2])
        same = "1 hole" if shown == 1 else f"{shown} equal holes"
        like = "like it" if shown == 1 else "like them"
        return (
            f"The diameter of {same} is not shown, because {more} more {like} "
            f"{'has' if more == 1 else 'have'} no dimensions and the count would be wrong."
        )
    head = f"{_count(len(names), 'hole')} {'has' if len(names) == 1 else 'have'} no dimensions"
    if reason == over_limit_reason(limit):
        return f"{head}, because a drawing gives dimensions for at most {limit} holes."
    return f"{head} ({reason})."


def _ranges(ids: list[str]) -> list[str]:
    """``hole_16 to hole_19``: holes with following numbers are one entry."""
    runs: list[tuple[str, str]] = []  # first and last of each
    for name in ids:
        now = _HOLE_NUMBER.fullmatch(name)
        before = _HOLE_NUMBER.fullmatch(runs[-1][1]) if runs else None
        if now and before and int(now[1]) == int(before[1]) + 1:
            runs[-1] = (runs[-1][0], name)
        else:
            runs.append((name, name))
    return [first if first == last else f"{first} to {last}" for first, last in runs]


def _drawn_by_another(hole: dict[str, Any], holes: list[dict[str, Any]]) -> bool:
    """True when a separate bore on the same axis, visible from the top, draws this hole's circle (D-089)."""

    def ends(h: dict[str, Any]) -> tuple[float, float]:
        return h["center_mm"][2], h["center_mm"][2] + h["depth_mm"]

    lo, hi = ends(hole)
    return any(
        same_circle(hole, h)
        and not hidden_from(h, "top")
        and (ends(h)[0] > hi or ends(h)[1] < lo)
        for h in holes
    )


def hidden_hole_checks(
    svg: bytes, model: DrawingModel, source_model: dict[str, Any]
) -> list[dict[str, Any]]:
    """``hole_<k>_hidden``: a hole skipped as hidden is really not drawn as a circle (D-050).

    Declared from: rays on the solid (``visible_from``, the runtime). Checked against: the circles in the saved
    SVG, which come from TechDraw's own hidden-line removal. Shared input: the hole's position and diameter.
    A drawn circle with the hole's center and diameter fails the export, so a wrong skip is never accepted.
    A hole is left out when a visible bore of the same diameter lies on its axis with a gap between them: that one
    draws the circle (D-089).
    """
    holes = source_model["body"].get("holes") or []
    tops = [v for v in model.views if v.kind == "orthographic" and v.direction == "top"]
    declared = set(hole_skips(model))
    hidden = [
        (k, hole)
        for k, hole in enumerate(holes)
        if f"hole_{k}" in declared
        and abs(hole["axis"][2]) > 1 - 1e-6
        and hidden_from(hole, "top")
        and not _drawn_by_another(hole, holes)
    ]
    if not tops or not hidden:
        return []
    root = ET.fromstring(svg)
    height = float((root.get("viewBox") or "0 0 0 0").split()[3])
    box = source_model["body"]["bounding_box_mm"]
    mid = [(a + b) / 2 for a, b in zip(box["min"], box["max"])]
    checks = []
    for k, hole in hidden:
        shown = []
        for v in tops:
            x, y = view_point("top", [c - m for c, m in zip(hole["center_mm"], mid)])
            at = (
                v.center_mm[0] + x * v.scale,
                height - (v.center_mm[1] + y * v.scale),
            )
            radius = hole["diameter_mm"] / 2 * v.scale
            fits = (_fit_circle(p) for p in _svg_polylines(root, f"view_{v.id}"))
            if any(
                math.dist(f[0], at) <= CENTER_MARK_TOL_MM
                and abs(f[1] - radius) <= max(0.01 * radius, _ROUNDING_GAP_MM)
                for f in fits
                if f
            ):
                shown.append(v.id)
        checks.append(
            _check(
                f"hole_{k}_hidden",
                "drawing",
                [],
                shown,
                None,
                "",
                not shown,
                "" if not shown else "the hole is declared hidden, but a view shows it",
            )
        )
    return checks


def callout_checks(
    svg: bytes, model: DrawingModel, source_model: dict[str, Any]
) -> list[dict[str, Any]]:
    """``callout_count_<id>``: the count printed on the sheet is the number of circles the view shows (D-056).

    ``expected`` is read from the text in the saved SVG, ``measured`` counts the drawn circles of that diameter
    at the centers of the callout's holes. The holes come from the same inspection the planner used, so the
    check is **not fully independent**: it finds a wrong text or a missing circle, not a hole the inspection
    did not see.
    """
    callouts = [d for d in model.dimensions if d.kind == "diameter" and d.hole_indexes]
    if not callouts:
        return []
    root = ET.fromstring(svg)
    height = float((root.get("viewBox") or "0 0 0 0").split()[3])
    holes = source_model["body"].get("holes") or []
    box = source_model["body"]["bounding_box_mm"]
    mid = [(a + b) / 2 for a, b in zip(box["min"], box["max"])]
    views = {v.id: v for v in model.views}
    groups = {g.get("id"): g for g in root.iter(f"{_SVG}g")}
    checks = []
    for d in callouts:
        v, group = views[d.view], groups.get(f"dim_{d.id}")
        texts = [t.text or "" for t in group.iter(f"{_SVG}text")] if group is not None else []  # fmt: skip
        found = _CALLOUT.fullmatch(texts[0]) if len(texts) == 1 else None
        printed = int(found[1]) if found else 1 if texts else 0
        fits = [f for p in _svg_polylines(root, f"view_{v.id}") if (f := _fit_circle(p))]  # fmt: skip
        radius = d.value_mm / 2 * v.scale
        drawn = 0
        for k in d.hole_indexes or []:
            if k >= len(holes):
                continue
            center = [c - m for c, m in zip(holes[k]["center_mm"], mid)]
            x, y = view_point(v.direction, center)
            at = (
                v.center_mm[0] + x * v.scale,
                height - (v.center_mm[1] + y * v.scale),
            )
            drawn += any(
                math.dist(f[0], at) <= CENTER_MARK_TOL_MM
                and abs(f[1] - radius) <= max(0.01 * radius, _ROUNDING_GAP_MM)
                for f in fits
            )
        ok = printed == drawn > 0
        checks.append(
            _check(
                f"callout_count_{d.id}",
                "drawing",
                printed,
                drawn,
                None,
                "",
                ok,
                ""
                if ok
                else f"The sheet says {printed} hole(s), but the view shows {drawn} such circle(s).",
            )
        )
    return checks


LABELS_CHECK_ID = "dimension_labels_clear"


def label_checks(svg: bytes, model: DrawingModel) -> list[dict[str, Any]]:
    """``dimension_labels_clear`` for an F33 drawing, read from the saved SVG (D-048 addendum 8).

    ``measured`` lists ``[dimension group, other group]`` for each label box that meets a cutting-plane line, its
    arrows or letter, a detail circle's letter, or another dimension label. A clash is ``warn``, never
    ``fail``: the drawing is right but hard to read. With grouped callouts (D-056) it also lists a label that
    another dimension's line passes through, and with layout rules 2 (D-060) one that meets an edge of the part
    or a hole in any view. Text widths are estimates (``labels.text_box``).
    """
    if not is_f33(model):
        return []
    root = ET.fromstring(svg)
    labels, letters, lines = [], [], []
    for g in root.iter(f"{_SVG}g"):
        gid = g.get("id") or ""
        # Y is negated, so that the boxes are built in the same Y-up frame as the writer's.
        boxes = [
            text_box(
                float(t.get("x") or 0),
                -float(t.get("y") or 0),
                t.text or "",
                float(t.get("font-size") or 0),
                t.get("text-anchor") or "start",
            )
            for t in g.iter(f"{_SVG}text")
        ]
        if gid.startswith("dim_"):
            labels += [(gid, b) for b in boxes]
        elif gid.startswith(("cutline_", "detailcircle_")):
            letters += [(gid, b) for b in boxes]
        if (
            gid.startswith("cutline_")
            or (model.grouped and gid.startswith("dim_"))
            or (model.layout_rules >= 2 and gid.startswith("view_"))
        ):
            lines += [(gid, [(x, -y) for x, y in p]) for p in _svg_polylines(root, gid)]
    clashes = set()
    for i, (gid, box) in enumerate(labels):
        clashes |= {(gid, o) for o, b in labels[i + 1 :] if boxes_meet(box, b)}
        clashes |= {(gid, o) for o, b in letters if boxes_meet(box, b)}
        clashes |= {
            (gid, o) for o, pts in lines if o != gid and box_hits_line(box, pts)
        }
    check = _check(
        LABELS_CHECK_ID,
        "drawing",
        [],
        [list(c) for c in sorted(clashes)],
        None,
        "",
        not clashes,
        "" if not clashes else "Some dimension labels overlap and are hard to read.",
    )
    if clashes:
        check["status"] = "warn"
    return [check]


DXF_TITLE_BLOCK_CODE = "DXF_OMITS_TITLE_BLOCK"


def dxf_title_block_warning() -> dict[str, str]:
    """The export warning of every DXF: TechDraw writes it, the app draws the title block (D-048 addendum 5)."""
    return {
        "code": DXF_TITLE_BLOCK_CODE,
        "message": "The DXF has no title block. It is in the SVG and PDF.",
    }


DXF_PROJECTION_CODE = "DXF_OMITS_PROJECTION"


def dxf_omits_projection(model: DrawingModel) -> bool:
    """True for a plain sheet that prints its projection: the DXF does not have it. With a title block the
    warning ``DXF_OMITS_TITLE_BLOCK`` covers it, and older data states no projection anywhere."""
    return model.projection_stated and not model.title_block


def dxf_projection_warning(projection: Projection) -> dict[str, str]:
    """The export warning of the DXF of a plain sheet (D-057)."""
    return {
        "code": DXF_PROJECTION_CODE,
        "message": f"The DXF does not state its projection. It is {projection_label(projection)}, as printed on the "
        "SVG and PDF.",
    }
