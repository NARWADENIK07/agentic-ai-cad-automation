"""F33 2g verify: projection arrangement, symbol label, sheet fit, overlap, title block, notes, PDF vector.

Each check is shown passing on a correct sheet and failing on a deliberately broken one.
"""

from __future__ import annotations

from engineering.drawing_engine.models import DrawingModel
from engineering.drawing_engine.pdf import render_pdf
from engineering.drawing_engine.verify import (
    SHEET_CHECK_IDS,
    sheet_checks,
    vector_checks,
)
from tests.unit.test_drawing_render_v2 import _model, _title_block


def _by_id(checks: list[dict]) -> dict[str, dict]:
    return {c["id"]: c for c in checks}


def _status(model: DrawingModel, check_id: str) -> str:
    return _by_id(sheet_checks(model))[check_id]["status"]


def _move(
    model: DrawingModel, view_id: str, center: tuple[float, float]
) -> DrawingModel:
    views = [
        v.model_copy(update={"center_mm": center}) if v.id == view_id else v
        for v in model.views
    ]
    return model.model_copy(update={"views": views})


def test_a_correct_first_angle_sheet_passes_every_check() -> None:
    checks = sheet_checks(_model("first_angle"))
    assert [c["id"] for c in checks] == [
        i for i in SHEET_CHECK_IDS if i != "notes_clear_of_views"
    ]
    assert all(c["status"] == "pass" for c in checks), checks


def test_a_correct_third_angle_sheet_passes_every_check() -> None:
    checks = sheet_checks(_model("third_angle"))
    assert all(c["status"] == "pass" for c in checks), checks


def test_first_angle_with_top_above_the_front_fails_the_arrangement() -> None:
    model = _move(_model("first_angle"), "top", (150.0, 230.0))  # third-angle position
    check = _by_id(sheet_checks(model))["projection_arrangement"]
    assert check["status"] == "fail"
    assert check["measured"] == {"top": "above_front", "side": "right_of_front"}
    assert check["expected"] == {"top": "below_front", "side": "right_of_front"}


def test_third_angle_with_side_view_on_the_wrong_side_fails() -> None:
    model = _move(
        _model("third_angle"), "left", (240.0, 160.0)
    )  # first-angle position on a third-angle sheet
    check = _by_id(sheet_checks(model))["projection_arrangement"]
    assert check["status"] == "fail"
    assert check["measured"]["side"] == "right_of_front"
    assert (
        check["expected"]["side"] == "left_of_front"
    )  # third-angle left-side view sits left of front


def test_projection_label_must_match_the_method_and_the_drawn_text() -> None:
    model = _model("first_angle")
    wrong_label = dict(model.title_block, projection="THIRD ANGLE PROJECTION")
    assert (
        _status(
            model.model_copy(update={"title_block": wrong_label}),
            "projection_symbol_present",
        )
        == "fail"
    )
    # A correct field with the wrong method on the sheet: the model says third, the field says first.
    assert (
        _status(
            model.model_copy(update={"projection": "third_angle"}),
            "projection_symbol_present",
        )
        == "fail"
    )


def test_a_view_outside_the_sheet_fails_the_inside_check() -> None:
    model = _move(_model(), "left", (400.0, 160.0))
    check = _by_id(sheet_checks(model))["views_inside_sheet"]
    assert check["status"] == "fail"
    assert check["measured"] == ["left"]


def test_overlapping_views_fail_and_touching_views_do_not() -> None:
    overlapping = _move(
        _model(), "top", (150.0, 150.0)
    )  # top box now inside the front box
    check = _by_id(sheet_checks(overlapping))["views_no_overlap"]
    assert check["status"] == "fail"
    assert check["measured"] == [["front", "top"]]
    # The first-angle layout in _model places top and front with touching edges: not an overlap.
    assert _status(_model("first_angle"), "views_no_overlap") == "pass"


def test_title_block_must_hold_every_field_and_not_invent_one() -> None:
    model = _model()
    missing = {k: v for k, v in model.title_block.items() if k != "source_sha256_short"}
    check = _by_id(sheet_checks(model.model_copy(update={"title_block": missing})))[
        "titleblock_fields"
    ]
    assert check["status"] == "fail"
    assert check["measured"]["missing"] == ["source_sha256_short"]
    empty = dict(model.title_block, drawing_number="  ")
    check = _by_id(sheet_checks(model.model_copy(update={"title_block": empty})))[
        "titleblock_fields"
    ]
    assert check["measured"]["empty"] == ["drawing_number"]


def test_an_approved_by_field_may_be_empty() -> None:
    model = _model()
    assert model.title_block["approved_by"] == ""
    assert _status(model, "titleblock_fields") == "pass"


def test_f24_data_fails_the_title_block_check_with_a_reason() -> None:
    model = _model(title_block={})
    check = _by_id(sheet_checks(model))["titleblock_fields"]
    assert check["status"] == "fail"
    assert "F24" in check["message"]


def test_pdf_with_an_image_fails_the_vector_check() -> None:
    pdf = render_pdf(_model())
    assert vector_checks(pdf)[0]["status"] == "pass"
    raster = pdf.replace(b"/Type /Page", b"/Type /Page /Subtype /Image", 1)
    check = vector_checks(raster)[0]
    assert check["id"] == "pdf_vector_only"
    assert check["status"] == "fail"
    assert check["measured"] == ["/Subtype /Image"]


def test_checks_do_not_depend_on_title_block_values_except_the_projection() -> None:
    # Changing the creator changes the text, never the arrangement or fit results.
    base = sheet_checks(_model())
    other = sheet_checks(_model(title_block=_title_block(creator="Someone Else")))
    assert [c["status"] for c in base] == [c["status"] for c in other]
