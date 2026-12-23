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
from typing import Any

from engineering.drawing_engine.models import (
    SCALE_TOLERANCE,
    Box2D,
    DrawingModel,
    ViewModel,
    usable_rect,
)
from engineering.drawing_engine.pdf import pdf_text, read_pdf
from engineering.drawing_engine.plan import PlannedDimension
from engineering.drawing_engine.dxf import read_dxf
from engineering.drawing_engine.primitives import (
    FIELD_LABELS,
    build_primitives,
    is_v2,
)
from engineering.drawing_engine.standards import ARRANGEMENTS, projection_label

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
    """``fail`` when any check failed, else ``pass``."""
    return "fail" if any(c["status"] == "fail" for c in checks) else "pass"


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
    ux0, uy0, ux1, uy1 = usable_rect(model.sheet)
    for v in model.views:
        ok = abs(v.scale - model.scale) <= SCALE_TOLERANCE
        checks.append(
            _check(
                f"view_{v.id}_scale",
                "scale",
                model.scale,
                v.scale,
                SCALE_TOLERANCE,
                "",
                ok,
                ""
                if ok
                else f"View {v.id!r} has scale {v.scale:g}, the sheet scale is {model.scale:g}.",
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
    texts = [d.text for d in model.dimensions]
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


def sheet_checks(model: DrawingModel) -> list[dict[str, Any]]:
    """F33 2g checks of a sheet built with v2 data (generated title block). Measurements, never a verdict.

    ``projection_arrangement`` (the front, top and right or left views sit where the projection puts
    them), ``projection_symbol_present`` (the projection text label is drawn), ``views_inside_sheet`` and
    ``views_no_overlap`` (view boxes without their dimension stacks, against the usable sheet area),
    ``titleblock_fields`` (every field of the F33 2e set is present). The notes block is not checked against
    the views yet (Open issues F33-NOTES-LAYOUT: a new C14 id needs an ADR). A sheet without v2 data fails ``titleblock_fields``: F24 data
    has no generated title block.
    """
    checks: list[dict[str, Any]] = []
    arrangement = ARRANGEMENTS[model.projection]
    front = next(
        (v for v in model.views if v.id == "front" or v.direction == "front"), None
    )
    top = next((v for v in model.views if v.direction == "top"), None)
    side = next((v for v in model.views if v.direction in ("right", "left")), None)
    if front is not None and top is not None:
        expected = {"top": arrangement.top}
        measured = {
            "top": _arrangement_measured(front, top, 1, "below_front", "above_front")
        }
        if side is not None:
            expected["side"] = (
                arrangement.right_side
                if side.direction == "right"
                else arrangement.left_side
            )
            measured["side"] = _arrangement_measured(
                front, side, 0, "left_of_front", "right_of_front"
            )
        passed = all(expected[k] == measured[k] for k in expected)
        checks.append(
            _check(
                "projection_arrangement",
                "drawing",
                expected,
                measured,
                None,
                "",
                passed,
                f"{model.projection} arrangement",
            )
        )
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
    usable = usable_rect(model.sheet)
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
    for text in facts.texts:
        numbers += [float(m) for m in _NUMBER.findall(text)]
    declared = dxf_omissions(model)
    # Each number in the file can satisfy one dimension. Dimensions that are not declared omissions
    # are matched first, so a declared position cannot be "found" by another dimension's number.
    order = sorted(model.dimensions, key=lambda d: (d.kind == "position", d.id))
    missing_list: list[str] = []
    for d in order:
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


DXF_OMISSION_CODE = "DXF_OMITS_DIMENSIONS"


def dxf_omission_warning(omitted: list[str]) -> dict[str, str]:
    """The export warning for a DXF that leaves out hole position dimensions (D-048 addendum 1).

    The envelope's ``Warning`` allows only ``code`` and ``message``; the ids are also in
    ``report.dxf_omitted``.
    """
    return {
        "code": DXF_OMISSION_CODE,
        "message": (
            "The DXF omits hole position dimensions (TechDraw cannot write circle centres headless): "
            + ", ".join(omitted)
            + ". They are in the SVG and PDF."
        ),
    }
