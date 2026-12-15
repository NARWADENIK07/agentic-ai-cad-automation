"""Text to candidate items (F25). Whole-text grammar only: a box either is a dimension or is ignored.

Anything else on the sheet (titles, notes, text that tries to give instructions) never becomes an item.
Units are millimetres; inches are converted with 25.4. Without a unit in the text or a unit note on the sheet
the value stays null (nothing is assumed).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from engineering.drawing_intake.models import (
    CONFIDENCE_FLOOR,
    DrawingInterpretation,
    InterpretedItem,
    TextBox,
)

_GLYPHS = "↑↓←→↗↘↖↙^▲▼△▽个"
_DIA = "ØøΦφ⌀"
_NUM = r"\d+(?:[.,]\d+)?"
_DIM = re.compile(
    rf"^(?:(?P<count>\d{{1,3}})\s*[x×]\s*)?(?P<sym>[{_DIA}]|R|THK\.?|T=)?\s*(?P<num>{_NUM})\s*(?P<unit>mm|in|\")?$",
    re.IGNORECASE,
)
_MERGED = re.compile(r"^\d+\.\d+\.\d")
_SCALE = re.compile(
    r"^scale\s*:?\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)$", re.IGNORECASE
)
_UNIT_NOTE = re.compile(
    r"\bunits?\s*[:=]?\s*(mm|millimet(?:er|re)s?|in|inch(?:es)?)\b", re.IGNORECASE
)
_LEADING_ZERO = re.compile(r"^0\d")
_TO_MM = {"mm": 1.0, "in": 25.4, '"': 25.4}


def _unit_name(raw: str) -> str:
    low = raw.lower()
    return "in" if low.startswith(("in", '"')) else "mm"


def find_unit_note(texts: Sequence[str]) -> str | None:
    """The sheet's unit (``mm`` or ``in``) from a ``units mm`` style note, else None. Conflicting notes give None."""
    found = {_unit_name(m.group(1)) for t in texts if (m := _UNIT_NOTE.search(t))}
    return found.pop() if len(found) == 1 else None


def _mm(value: float, unit: str) -> float:
    return round(value * _TO_MM[unit], 4)


def classify_text(
    box: TextBox, *, unit_note: str | None, item_id: str
) -> InterpretedItem | None:
    """One item for a dimension, scale or unit-note text; None for everything else."""
    text = " ".join(box.text.split())
    geo = {
        "page": box.page,
        "x": box.x,
        "y": box.y,
        "w": box.w,
        "h": box.h,
        "confidence": box.confidence,
        "source": box.source,
        "raw_text": box.text,
        "id": item_id,
    }
    if _UNIT_NOTE.search(text):
        return InterpretedItem(kind="unit_note", **geo)
    if _SCALE.match(text):
        return InterpretedItem(kind="scale", **geo)

    reasons: list[str] = []
    body = text
    if body and body[-1] in _GLYPHS and any(c.isdigit() for c in body):
        body = body[:-1].rstrip()
        reasons.append("stray_glyph")
    if not any(c.isdigit() for c in body):
        return None  # lone glyphs, titles and words
    if _MERGED.match(body):
        return InterpretedItem(
            kind="length", status="conflict", reasons=["merged_labels"], **geo
        )
    m = _DIM.match(body)
    if m is None:
        return None
    sym = (m.group("sym") or "").upper().rstrip(".=")
    kind = (
        "diameter"
        if sym and sym in _DIA.upper()
        else "radius"
        if sym == "R"
        else "length"
    )
    num_text = m.group("num").replace(",", ".")
    count = int(m.group("count")) if m.group("count") else None
    candidates: list[dict] = []

    if box.source == "ocr":
        if box.confidence < CONFIDENCE_FLOOR:
            reasons.append("low_confidence")
        if kind == "length" and _LEADING_ZERO.match(num_text):
            # "06.00": the engine most likely read the diameter sign as a zero. Both readings stay open.
            reasons.append("diameter_symbol_suspected")
            value = float(num_text)
            unit = m.group("unit") and _unit_name(m.group("unit")) or unit_note
            if unit:
                candidates = [
                    {"kind": "diameter", "value_mm": _mm(value, unit)},
                    {"kind": "length", "value_mm": _mm(value, unit)},
                ]
    unit = _unit_name(m.group("unit")) if m.group("unit") else unit_note
    value_mm: float | None = None
    if unit is None:
        reasons.append("unit_unknown")
    else:
        value_mm = _mm(float(num_text), unit)
    if "diameter_symbol_suspected" in reasons and value_mm is not None:
        kind = (
            "diameter"  # the likelier reading; the candidates list keeps the other open
        )
    status = "uncertain" if reasons else "ok"
    return InterpretedItem(
        kind=kind,
        value_mm=value_mm,
        count=count,
        status=status,
        reasons=reasons,
        candidates=candidates,
        **geo,
    )


def interpret_boxes(
    boxes: Sequence[TextBox],
    *,
    source_name: str,
    source_sha256: str,
    pages: int = 1,
    engine: dict[str, str] | None = None,
) -> DrawingInterpretation:
    """Classify every box. Boxes are taken in the order given; ids are ``it_1``, ``it_2`` ... (deterministic)."""
    unit_note = find_unit_note([b.text for b in boxes])
    items: list[InterpretedItem] = []
    ignored = 0
    for b in boxes:
        item = classify_text(b, unit_note=unit_note, item_id=f"it_{len(items) + 1}")
        if item is None:
            ignored += 1
        else:
            items.append(item)
    notes = (
        []
        if unit_note
        else ["No unit note on the sheet; values without a unit stay unknown."]
    )
    if pages > 1:
        notes.append(f"Only page 1 of {pages} was read.")
    return DrawingInterpretation(
        source_name=source_name,
        source_sha256=source_sha256,
        pages=pages,
        unit=unit_note,
        items=items,
        ignored_text_count=ignored,
        notes=notes,
        engine=engine or {},
    )
