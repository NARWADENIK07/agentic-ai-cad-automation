"""F33 stage (d): center marks, notes and the title block (D-048 addendum 4), without FreeCAD."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from cad_engine.executor.primitives import validate_params
from common.errors import CADError
from engineering.drawing_engine import (
    DrawingModel,
    center_mark_checks,
    read_pdf,
    render_pdf,
    render_svg,
)
from engineering.drawing_engine.models import ViewModel
from engineering.drawing_engine.pdf import pdf_text
from engineering.drawing_engine.primitives import FIELD_LABELS, build_primitives
from engineering.drawing_engine.titleblock import check_characters
from tests.unit.test_adapters import mock
from tests.unit.test_drawing_adapters import call, make, pos
from tests.unit.test_drawing_detail import ring
from tests.unit.test_drawing_engine import plate

# Part 120 x 80 x 10 at the origin; two holes along Z, diameter 8 and 6, at (30, 20) and (90, 50).
PART = {
    "body": {"bounding_box_mm": {"min": [0, 0, 0], "max": [120, 80, 10]}},
}
KNOWN = [
    {"center_mm": [30, 20, 0], "axis": [0, 0, 1], "diameter_mm": 8.0},
    {"center_mm": [90, 50, 0], "axis": [0, 0, 1], "diameter_mm": 6.0},
]
# By hand: the center of the part is (60, 40), so the holes are at (-30, -20) and (30, 10) in the view.
M1 = {"center": (-30.0, -20.0), "radius_mm": 4.0, "hole_index": 0}
M2 = {"center": (30.0, 10.0), "radius_mm": 3.0, "hole_index": 1}
OUTLINE = [(-60, -40), (60, -40), (60, 40), (-60, 40), (-60, -40)]
VIEW = {
    "id": "top",
    "direction": "top",
    "scale": 0.5,
    "center_mm": (200.0, 150.0),
    "bounds": {"min": (-60, -40), "max": (60, 40)},
    "edges": [OUTLINE, ring(-30, -20, 4), ring(30, 10, 3)],
}
FIELDS = {
    "title": "Mounting plate",
    "drawing_number": "DRW-001",
    "revision": "A",
    "legal_owner": "Example Works",
    "creator": "J. Doe",
    "document_type": "Part drawing",
    "date_of_issue": "2026-12-23",
    "source_revision": "rev_1",
}


def _drawing(marks=(M1, M2), **over) -> DrawingModel:
    data = {
        "title": "t",
        "source_document": "plate",
        "source_sha256": "a" * 64,
        "sheet": "A3",
        "standard": "ISO",
        "scale": 0.5,
        "views": [{**VIEW, "center_marks": list(marks)}],
    }
    return DrawingModel.model_validate({**data, **over})


def _check(marks=(M1, M2), known=KNOWN) -> dict:
    model = _drawing(marks)
    (check,) = center_mark_checks(
        render_svg(model).encode(), model, ["top"], PART, known
    )
    assert check["id"] == "view_top_center_marks"
    return check


# ---- data model


def test_older_views_load_without_center_marks() -> None:
    view = ViewModel.model_validate(VIEW)
    assert view.center_marks == []
    old = _drawing(())
    assert "centermark" not in render_svg(old)


@pytest.mark.parametrize(
    "mark",
    [{**M1, "color": "red"}, {**M1, "radius_mm": 0}, {**M1, "hole_index": -1}],
)
def test_unknown_keys_and_bad_values_are_refused(mark) -> None:
    with pytest.raises(ValidationError):
        _drawing((mark,))


@pytest.mark.parametrize("kind", ["isometric", "detail"])
def test_only_a_plain_view_carries_center_marks(kind) -> None:
    with pytest.raises(ValidationError):
        ViewModel.model_validate({**VIEW, "kind": kind, "center_marks": [M1]})


# ---- the check


def test_marks_on_every_recognized_hole_pass() -> None:
    check = _check()
    assert check["status"] == "pass"
    assert check["measured"]["marks"] == 2 and check["expected"] == {"marks": 2}


def test_a_mark_at_the_wrong_position_fails() -> None:
    # 0.2 part mm at 1:2 is 0.1 mm on the sheet; the limit is 0.05.
    check = _check(({**M1, "center": (-29.8, -20.0)}, M2))
    assert check["status"] == "fail"
    assert check["measured"]["misplaced"] == 1 and check["measured"]["missing"] == 1


def test_a_missing_mark_fails() -> None:
    check = _check((M1,))
    assert check["status"] == "fail" and check["measured"]["missing"] == 1
    assert "1 recognized holes have no center mark" in check["message"]
    assert _check(())["status"] == "fail"


def test_a_mark_the_recognizer_does_not_confirm_and_a_double_mark_fail() -> None:
    assert _check(known=KNOWN[:1])["measured"]["misplaced"] == 1
    assert _check((M1, M2, {**M1, "hole_index": 2}))["measured"]["misplaced"] == 1


def test_a_view_that_was_not_asked_to_have_marks_is_not_checked() -> None:
    model = _drawing(())
    assert center_mark_checks(render_svg(model).encode(), model, [], PART, KNOWN) == []


# ---- drawing


def test_a_mark_is_a_cross_past_the_rim_and_replaces_the_center_lines() -> None:
    block = {"title": "t"}
    dims = [
        {"id": "d", "view": "top", "kind": "diameter", "value_mm": 8.0,
         "source": "measured", "p1": (-30, -20), "p2": (-26, -20)}
    ]  # fmt: skip
    groups = {
        ln.group
        for ln in build_primitives(_drawing(title_block=block, dimensions=dims)).lines
    }
    assert "centermark_top-0" in groups
    without = {
        ln.group
        for ln in build_primitives(
            _drawing((), title_block=block, dimensions=dims)
        ).lines
    }
    # Center lines are drawn on the view without marks, and only there.
    extra = without - groups
    assert extra and all("center" in g for g in extra)
    lines = [
        ln.points
        for ln in build_primitives(_drawing()).lines
        if ln.group == "centermark_top-0"
    ]
    # Hole center on the sheet: 200 - 30 / 2 = 185, 150 - 20 / 2 = 140.
    for (x0, y0), (x1, y1) in lines:
        assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((185, 140))
        assert (x1 - x0) + (y1 - y0) > 4.0  # longer than the drawn hole
    assert len(lines) == 2


def test_notes_are_drawn_without_a_generated_title_block() -> None:
    model = _drawing((), notes=["Break sharp edges"])
    assert "1. Break sharp edges" in render_svg(model)
    assert "1. Break sharp edges" in read_pdf(render_pdf(model))["text"]


def test_a_title_block_saved_without_document_type_still_renders() -> None:
    block = {k: "x" for k in FIELD_LABELS if k != "document_type"}
    assert render_svg(_drawing((), title_block=block))


# ---- parameters


def _problem(op: str, params: dict) -> tuple[str, dict]:
    with pytest.raises(CADError) as info:
        validate_params(op, params)
    return info.value.message, info.value.details["problems"][0]


@pytest.mark.parametrize(
    ("char", "works"), [("\u2300", "Ø"), ("\u2264", "<="), ("\u0915", "Ø ± °")]
)
def test_a_character_the_pdf_cannot_show_is_refused_by_name(char, works) -> None:
    message, problem = _problem("add_annotation", {"kind": "note", "text": f"A {char}"})
    assert problem["reason"] == "unsupported_character"
    assert char in message and f"U+{ord(char):04X}" in message and works in message
    assert "position 3" in message
    for params, op in (
        ({"fields": {**FIELDS, "title": char}}, "set_title_block"),
        ({"source_document": "plate", "sheet": "A3", "standard": "ISO", "scale": 1.0,
          "projection": "third_angle", "title": char}, "create_drawing"),
    ):  # fmt: skip
        message, problem = _problem(op, params)
        assert char in message and problem["parameter"].endswith("title")


def test_every_suggested_character_works_in_the_pdf() -> None:
    text = "Ø ± ° × µ <= >= é"
    assert check_characters(text) == text
    model = _drawing((), notes=[text])
    drawn = read_pdf(render_pdf(model))["text"]
    assert pdf_text(f"1. {text}") in drawn and not any("?" in t for t in drawn)


@pytest.mark.parametrize(
    ("params", "reason"),
    [
        ({"kind": "note", "text": "  "}, "empty_text"),
        ({"kind": "note", "text": "x" * 201}, "text_too_long"),
        ({"kind": "note", "text": "a\nb"}, "control_character"),
        ({"kind": "note"}, "value_error"),
        ({"kind": "note", "text": "a", "view_id": "top"}, "value_error"),
        ({"kind": "center_marks"}, "value_error"),
        ({"kind": "center_marks", "view_id": "top", "text": "a"}, "value_error"),
        ({"kind": "center_marks", "view_id": "Top"}, "bad_object_name"),
        ({"kind": "balloon", "text": "a"}, "literal_error"),
        ({"kind": "note", "text": "a", "extra": 1}, "extra_forbidden"),
    ],
)
def test_bad_annotation_parameters_are_refused(params, reason) -> None:
    assert _problem("add_annotation", params)[1]["reason"] == reason


@pytest.mark.parametrize("name", list(FIELDS))
def test_a_missing_required_title_block_field_is_refused_by_name(name) -> None:
    fields = {k: v for k, v in FIELDS.items() if k != name}
    with pytest.raises(CADError) as info:
        validate_params("set_title_block", {"fields": fields})
    assert info.value.code.value == "MISSING_REQUIRED_PARAMETER"
    assert info.value.details["problems"] == [
        {"parameter": f"fields.{name}", "reason": "missing"}
    ]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"source_part": "x"}, "extra_forbidden"),
        ({"source_sha256": "a" * 64}, "extra_forbidden"),
        ({"scale": "1:1"}, "extra_forbidden"),
        ({"title": " "}, "empty_text"),
        ({"date_of_issue": "2026-02-30"}, "bad_date"),
        ({"date_of_issue": "23/12/2026"}, "bad_date"),
        ({"general_tolerance": "ISO 2768-x"}, "literal_error"),
    ],
)
def test_bad_title_block_fields_are_refused(change, reason) -> None:
    _, problem = _problem("set_title_block", {"fields": {**FIELDS, **change}})
    assert problem["reason"] == reason
    assert problem["parameter"] == f"fields.{next(iter(change))}"


# ---- the mock


@pytest.fixture
def m():
    m = mock(simulated=True)
    m.documents["plate"] = {"operations": ["create_box"]}
    m.inspections["plate"] = plate()
    return m


MARKS = {"kind": "center_marks", "view_id": "top"}


def test_the_mock_marks_every_hole_and_reports_the_dxf_limit(m) -> None:
    holes = len(plate()["body"]["holes"])
    out = call(m, "add_annotation", MARKS, make(m), "s1")
    assert out.ok, out.error
    assert out.data["annotation"]["holes"] == list(range(holes))
    for fmt in ("SVG", "PDF", "DXF"):
        out = call(m, "export_drawing", {"format": fmt, "name": "x"}, "s1")
        assert out.ok, out.error
        checks = {c["id"]: c for c in out.data["validation"]["checks"]}
        assert checks["view_top_center_marks"]["status"] == "pass"
        codes = [w.code for w in out.warnings]
        assert ("DXF_OMITS_CENTER_MARKS" in codes) == (fmt == "DXF")
    assert out.data["report"]["dxf_omitted_center_marks"] == [
        f"top:hole_{k}" for k in range(holes)
    ]
    again = call(m, "add_annotation", MARKS, "s1", "bad")
    assert again.error.details["reason"] == "already_marked"


def test_a_hole_the_recognizer_does_not_confirm_is_listed_not_marked(m) -> None:
    insp = copy.deepcopy(plate())
    known = [{**h, "type": "hole"} for h in insp["body"]["holes"][1:]]
    m.inspections["plate"] = {**insp, "recognized": {"features": known}}
    out = call(m, "add_annotation", MARKS, make(m), "s1")
    assert out.ok and 0 not in out.data["annotation"]["holes"]
    out = call(m, "export_drawing", {"format": "SVG", "name": "x"}, "s1")
    assert out.ok, out.error
    skipped = {s["id"]: s["reason"] for s in out.data["report"]["skipped"]}
    assert "recognizer does not confirm" in skipped["top_hole_0_center_mark"]


def test_center_marks_on_a_view_without_holes_are_refused(m) -> None:
    doc = make(m)
    out = call(m, "add_annotation", {**MARKS, "view_id": "front"}, doc, "bad")
    assert out.error.details["reason"] == "no_holes_to_mark"
    out = call(m, "add_annotation", {**MARKS, "view_id": "side"}, doc, "bad")
    assert out.error.code.value == "NOT_FOUND"


def _one_view(m, y: float, name: str = "n") -> str:
    sheet = {"sheet": "A3", "standard": "ISO", "projection": "third_angle"}
    assert call(
        m, "create_drawing", {"source_document": "plate", "scale": 1.0, **sheet}, None, f"{name}0"
    ).ok  # fmt: skip
    view = {"view_id": "top", "direction": "top", "show_hidden": False}
    assert call(
        m, "add_view", {**view, "position": pos(200, y)}, f"{name}0", f"{name}1"
    ).ok
    return f"{name}1"


NOTE = {"kind": "note", "text": "Break sharp edges"}


def test_a_note_overlapping_a_view_is_refused(m) -> None:
    # A3 is 297 high, frame top 287; one note takes 11 mm, so views end at 276. The plate is 80 high and
    # its caption takes 6 mm: a center at 230 reaches 276 and is allowed, 231 is not.
    assert call(m, "add_annotation", NOTE, _one_view(m, 230), "ok").ok
    out = call(m, "add_annotation", NOTE, _one_view(m, 231, "h"), "bad")
    assert not out.ok and out.error.details["reason"] == "note_overlaps_view"
    assert out.error.details["views"] == ["top"]


def test_a_view_added_after_a_note_may_not_reach_into_its_strip(m) -> None:
    doc = make(m, all_dims=False)
    assert call(m, "add_annotation", NOTE, doc, "s1").ok
    view = {"view_id": "late", "direction": "top", "show_hidden": False}
    out = call(m, "add_view", {**view, "position": pos(300, 245)}, "s1", "bad")
    assert out.error.details["reason"] == "note_overlaps_view"


def test_the_eleventh_note_is_refused(m) -> None:
    doc = _one_view(m, 120)
    for i in range(10):
        assert call(m, "add_annotation", NOTE, doc, f"k{i}").ok
        doc = f"k{i}"
    out = call(m, "add_annotation", NOTE, doc, "bad")
    assert out.error.details["reason"] == "too_many_notes"


def test_the_mock_title_block_uses_the_drawing_for_the_source_and_reports_the_approval(
    m,
) -> None:
    out = call(m, "set_title_block", {"fields": FIELDS}, make(m), "s1")
    assert out.ok, out.error
    out = call(m, "export_drawing", {"format": "SVG", "name": "x"}, "s1")
    assert out.ok, out.error
    assert out.data["report"]["titleblock_unfilled"] == ["approved_by"]
    checks = {c["id"]: c["status"] for c in out.data["validation"]["checks"]}
    assert checks["titleblock_fields"] == checks["views_inside_sheet"] == "pass"
    out = call(
        m,
        "set_title_block",
        {"fields": {**FIELDS, "approved_by": "R. Roe"}},
        "s1",
        "s2",
    )
    out = call(m, "export_drawing", {"format": "PDF", "name": "x"}, "s2")
    assert out.ok and out.data["report"]["titleblock_unfilled"] == []


def test_the_runtime_copies_of_the_notes_strip_agree_with_the_app() -> None:
    from cad_engine.runtime import freecad_runtime as runtime
    from engineering.drawing_engine import models, titleblock

    for sheet, height in runtime._SHEET_HEIGHT_MM.items():
        assert models.SHEET_SIZES_MM[sheet][1] == height
        for count in range(11):
            assert runtime._notes_floor(sheet, count) == pytest.approx(
                models.usable_rect(sheet, count)[3]
            )
    assert runtime._MAX_NOTES == titleblock.MAX_NOTES
    assert runtime._CAPTION_MM == models.CAPTION_MM
