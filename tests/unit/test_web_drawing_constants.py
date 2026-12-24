"""The layout editor of the web app holds some sheet numbers a second time. They must be the ones of the engine."""

from __future__ import annotations

import re
from pathlib import Path

from engineering.drawing_engine.models import (
    SHEET_SIZES_MM,
    STANDARD_SCALES,
    scale_label,
)
from engineering.drawing_engine.titleblock import (
    GENERAL_TOLERANCES,
    MAX_FIELD_LENGTH,
    MAX_NOTE_LENGTH,
    MAX_NOTES,
)

WEB = Path(__file__).parents[2] / "apps/web/src/features/drawings/edit-model.ts"


def _constant(name: str) -> str:
    text = WEB.read_text(encoding="utf-8")
    found = re.search(rf"export const {name}(?:: [^=]+)? = (.+);\n", text)
    assert found, name
    return found[1]


def test_the_web_editor_has_the_same_sheets_scales_and_limits() -> None:
    sheets = re.findall(r"(A\d): \[(\d+), (\d+)\]", _constant("SHEET_MM"))
    assert {k: (float(w), float(h)) for k, w, h in sheets} == SHEET_SIZES_MM
    assert re.findall(r'"([^"]+)"', _constant("SCALE_LABELS")) == [scale_label(s) for s in STANDARD_SCALES]  # fmt: skip
    assert tuple(re.findall(r'"([^"]+)"', _constant("TOLERANCES"))) == GENERAL_TOLERANCES  # fmt: skip
    limits = {"MAX_NOTES": MAX_NOTES, "MAX_NOTE_LENGTH": MAX_NOTE_LENGTH, "MAX_FIELD_LENGTH": MAX_FIELD_LENGTH}  # fmt: skip
    assert {name: int(_constant(name)) for name in limits} == limits
