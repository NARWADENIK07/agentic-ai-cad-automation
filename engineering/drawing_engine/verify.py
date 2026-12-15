"""Independent checks of a drawing (C14 style, F24, ADR D-035).

The runtime measures; this module decides. A dimension is compared three ways: against the value the
**source model** gives (``expected_mm`` from the plan), against its own drawn points (so a label
that disagrees with its geometry is caught), and, after export, against the text in the file.
All functions return C14 check dicts and never state compliance, fit or manufacturability.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from typing import Any

from engineering.drawing_engine.models import SCALE_TOLERANCE, DrawingModel, usable_rect
from engineering.drawing_engine.pdf import pdf_text, read_pdf
from engineering.drawing_engine.plan import PlannedDimension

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
