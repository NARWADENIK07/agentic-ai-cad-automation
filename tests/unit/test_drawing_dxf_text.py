"""Texts of the DXF where the sheet has them (layout rules 3, D-061)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from engineering.drawing_engine import place_texts
from engineering.drawing_engine.dxf import DrawnText, read_texts, text_places
from engineering.drawing_engine.labels import boxes_meet, text_box
from engineering.drawing_engine.models import DrawingModel
from engineering.drawing_engine.primitives import dxf_places
from engineering.drawing_engine.spec import DrawingSpec
from engineering.drawing_engine.verify import dxf_place_checks
from tests.unit.test_drawing_callout_place import draw  # noqa: F401

RULES2 = Path(__file__).parents[1] / "fixtures" / "drawings" / "rules2"


def dxf_box(t: DrawnText) -> tuple[float, float, float, float]:
    """A wide box: a DXF viewer picks its own font, so a character counts as wide as a capital is high."""
    width = len(t.text) * t.height
    left = t.x - (width / 2 if t.anchor == "middle" else 0)
    return (left, t.y, left + width, t.y + t.height)


def overlaps(texts: list[DrawnText]) -> list[tuple[str, str]]:
    return [
        (a.layer, b.layer)
        for i, a in enumerate(texts)
        for b in texts[i + 1 :]
        if boxes_meet(dxf_box(a), dxf_box(b))
    ]


def techdraw_like(model: DrawingModel, eol: str = "\n") -> bytes:
    """A small file with the structure of TechDraw's: everything at the center of its view, values as text."""
    centers = {v.id: v.center_mm for v in model.views}
    blocks, entities = [], []
    for d in model.dimensions:
        if d.kind == "position":
            continue
        (x, y), layer = centers[d.view], f"dim_{d.id}"
        text = f"{d.value_mm:g}"
        blocks += [0, "BLOCK", 8, layer, 2, f"*{layer}", 0, "TEXT", 8, layer, 10, x, 20, y, 40, 3.5, 1, text, 72, 1, 11, x, 21, y, 0, "ENDBLK", 8, 0]  # fmt: skip
        entities += [0, "DIMENSION", 8, layer, 2, f"*{layer}", 10, x, 20, y, 11, x, 21, y, 70, 32, 1, text]  # fmt: skip
    for n, note in enumerate(model.notes, start=1):
        entities += [0, "TEXT", 8, f"note_{n}", 10, 60, 20, 282 - 4 * n, 40, 5, 1, f"{n}. {note}", 72, 1, 11, 60, 21, 282 - 4 * n]  # fmt: skip
    pairs = [999, "FreeCAD", 0, "SECTION", 2, "BLOCKS", *blocks, 0, "ENDSEC", 0, "SECTION", 2, "ENTITIES", *entities, 0, "ENDSEC", 0, "EOF"]  # fmt: skip
    return (eol.join(str(p) for p in pairs) + eol).encode()


@pytest.fixture
def model(draw) -> DrawingModel:  # noqa: F811
    return draw(layout_rules=3)[1]


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_texts_move_to_the_sheet_and_nothing_else_changes(model, eol) -> None:
    before = techdraw_like(model, eol)
    assert overlaps(read_texts(before)[0])
    after = place_texts(before, model)
    texts, _ = read_texts(after)
    places = text_places(model)
    assert {t.layer for t in texts} == set(places)
    for t in texts:
        p = places[t.layer]
        assert (t.x, t.y, t.height) == pytest.approx((p.x, p.y, p.height), abs=1e-3)
    assert overlaps(texts) == []
    assert [t.text for t in texts] == [t.text for t in read_texts(before)[0]]
    old, new = before.split(eol.encode()), after.split(eol.encode())
    assert len(old) == len(new) and old[::2] == new[::2]  # the group codes
    changed = {int(old[i - 1]) for i, (a, b) in enumerate(zip(old, new)) if a != b}
    assert changed <= {10, 20, 11, 21, 40, 70, 72}
    assert place_texts(after, model) == after


def test_a_dimension_says_that_its_text_was_placed(model) -> None:
    lines = place_texts(techdraw_like(model), model).decode().split("\n")
    flags = [lines[i + 1] for i in range(0, len(lines) - 1, 2) if lines[i] == "70"]
    assert flags and set(flags) == {"160"}  # 32 as TechDraw wrote it, and 128


def test_a_text_or_line_in_the_wrong_place_is_reported(model) -> None:
    (check,) = dxf_place_checks(techdraw_like(model), model)
    assert check["id"] == "dxf_text_places" and check["status"] == "warn"
    assert "dim_overall_x" in check["measured"] and "note_1" in check["measured"]
    # Texts in place, but the dimension lines are still in the middle of the part.
    (check,) = dxf_place_checks(place_texts(techdraw_like(model), model), model)
    assert check["status"] == "warn" and "dim_overall_x" in check["measured"]
    assert not [x for x in check["measured"] if x.startswith("note_")]


def test_a_note_that_looks_like_dxf_stays_text(model) -> None:
    model.notes[0] = "0 TEXT 8 dim_overall_x"
    after = place_texts(techdraw_like(model), model)
    assert [t.text for t in read_texts(after)[0] if t.layer == "note_1"] == [
        "1. 0 TEXT 8 dim_overall_x"
    ]


def test_a_damaged_file_is_refused(model) -> None:
    with pytest.raises(ValueError):
        place_texts(b"0\nSECTION\nnot a code\nx\n", model)


def test_rules_2_place_only_the_callouts(model) -> None:
    kinds = {d.id: d.kind for d in model.dimensions}
    old = model.model_copy(update={"layout_rules": 2})
    assert {kinds[i] for i in dxf_places(old)} == {"diameter"}
    assert {kinds[i] for i in dxf_places(model)} >= {"diameter", "length"}
    assert "position" not in {kinds[i] for i in dxf_places(model)}


def test_the_sheet_looks_the_same_with_rules_2_and_3(draw) -> None:  # noqa: F811
    assert (
        draw(layout_rules=2)[0].preview_sha256 == draw(layout_rules=3)[0].preview_sha256
    )


@pytest.mark.parametrize("name", ["plate20", "flagship"])
def test_a_stored_rules_2_spec_keeps_its_hash(name) -> None:
    stored = json.loads((RULES2 / name / "spec.json").read_text("utf-8"))
    expected = json.loads((RULES2 / name / "expected.json").read_text("utf-8"))
    spec = DrawingSpec.model_validate(stored)
    assert (spec.layout_rules, spec.hole_limit) == (stored["layout_rules"], stored.get("hole_limit", 16))  # fmt: skip
    assert spec.layout_rules == 2 and spec.spec_hash == expected["spec_hash"]


def test_the_boxes_of_this_test_are_wider_than_the_sheet_counts() -> None:
    t = DrawnText("x", "120.00", 0, 0, 3.5 * 0.72, "start")
    sheet = text_box(0, 0, "120.00", 3.5, "start")
    assert dxf_box(t)[2] > sheet[2]
