"""F25 accuracy invariants on the flagship plate (the report `docs/plan/reports/F25_accuracy.md` has the full numbers)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from engineering.drawing_intake import (
    DrawingInterpretation,
    InterpretedItem,
    set_sheet_unit,
)
from engineering.drawing_intake.accuracy import score
from engineering.drawing_intake.service import read_drawing

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drawing_intake"
TRUTH = json.loads((FIX / "flagship_plate.truth.json").read_text(encoding="utf-8"))


def item(
    i: int, text: str, kind: str, value: float | None, status: str = "ok", **kw
) -> InterpretedItem:
    return InterpretedItem(
        id=f"it_{i}", kind=kind, raw_text=text, value_mm=value, status=status, **kw
    )  # type: ignore[arg-type]


def test_score_buckets_on_a_hand_made_interpretation():
    interp = DrawingInterpretation(
        source_name="x",
        source_sha256="0" * 64,
        items=[
            item(1, "120", "length", 120.0),  # clean correct
            item(2, "121", "length", 121.0),  # silent wrong
            item(
                3,
                "06.00",
                "diameter",
                6.0,
                "uncertain",
                reasons=["diameter_symbol_suspected"],
            ),  # recoverable
            item(
                4, "70.000.00", "length", None, "conflict", reasons=["merged_labels"]
            ),  # other
            item(
                5, "80", "length", None, "uncertain", reasons=["unit_unknown"]
            ),  # unit blocked
        ],
    )
    r = score(interp, {"diameters_mm": [6.0], "lengths_mm": [120.0, 80.0]})
    assert (
        r["clean_correct"],
        r["silent_wrong"],
        r["flagged_recoverable"],
        r["flagged_other"],
        r["unit_blocked"],
    ) == (1, 1, 1, 1, 1)
    assert (
        r["missing"] == 1
        and r["silent_wrong_items"] == ["121 -> length 121"]
        and r["recall_found"] == pytest.approx(0.667, abs=1e-3)
    )


def test_the_pdf_text_path_is_exact():
    pytest.importorskip("pypdf")
    r = score(
        read_drawing((FIX / "flagship_plate.pdf").read_bytes(), name="p.pdf"), TRUTH
    )
    assert (
        r["clean_correct"] == r["truth"] == 15
        and r["silent_wrong"] == 0
        and r["missing"] == 0
    )
    assert r["pending"] == 2  # the two critical roles still need a person


@pytest.mark.parametrize(
    "name",
    [
        "flagship_plate_200dpi.png",
        "flagship_plate_100dpi.png",
        "flagship_plate_scan.pdf",
    ],
)
def test_no_ocr_path_has_a_silent_wrong_value_even_after_the_unit_is_stated(name):
    pytest.importorskip("cv2")
    pytest.importorskip("rapidocr")
    pytest.importorskip("PIL")
    pytest.importorskip("pypdf")
    interp = read_drawing((FIX / name).read_bytes(), name=name)
    for variant in (
        interp,
        set_sheet_unit(interp, "mm") if interp.unit is None else interp,
    ):
        r = score(variant, TRUTH)
        assert r["silent_wrong"] == 0, r["silent_wrong_items"]
        assert r["clean_correct"] + r["flagged_recoverable"] + r["unit_blocked"] > 0
