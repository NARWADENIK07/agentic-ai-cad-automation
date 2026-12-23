"""F24 pure drawing engine: planning, layout, verification, SVG and PDF writers (no CAD, no FreeCAD)."""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from typing import Any

import pytest

from engineering.drawing_engine import (
    STANDARD_SCALES,
    DrawingModel,
    auto_scale,
    drawing_checks,
    export_checks,
    layout_views,
    overall_status,
    plan_dimensions,
    read_pdf,
    render_pdf,
    render_svg,
    scale_label,
)
from engineering.drawing_engine.synth import synthesize_drawing

HOLES = [(10, 10), (110, 10), (10, 70), (110, 70)]


def plate(holes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """C15 inspection of the flagship plate: 120 x 80 x 10 mm, four 6 mm through holes."""
    if holes is None:
        holes = [
            {
                "diameter_mm": 6.0,
                "center_mm": [x, y, 0.0],
                "axis": [0, 0, 1],
                "depth_mm": 10.0,
            }
            for x, y in HOLES
        ]
    return {
        "body": {
            "id": "Body",
            "volume_mm3": 1.0,
            "holes": holes,
            "bounding_box_mm": {
                "min": [0, 0, 0],
                "max": [120, 80, 10],
                "size": [120, 80, 10],
            },
        }
    }


def drawn(
    views: tuple[str, ...] = ("front", "top"),
    scale: float = 1.0,
    inspection: dict[str, Any] | None = None,
):
    insp = inspection or plate()
    pos = layout_views(
        "A3", (120, 80, 10), list(views), scale, 5, projection="third_angle"
    )
    assert pos is not None
    return synthesize_drawing(
        insp,
        title="Mounting plate",
        source_document="plate",
        source_sha256="a" * 64,
        sheet="A3",
        standard="ISO",
        scale=scale,
        view_positions=pos,
    )


def by_id(plan):
    return {d.id: d for d in plan.dimensions}


# ---- planning ----


def test_plan_has_overall_and_every_hole_dimension_from_measurements():
    plan = plan_dimensions(plate(), ["front", "top"])
    d = by_id(plan)
    assert (
        d["overall_x"].expected_mm,
        d["overall_y"].expected_mm,
        d["overall_z"].expected_mm,
    ) == (120.0, 80.0, 10.0)
    assert d["overall_z"].view == "front" and d["overall_x"].view == "top"
    assert len(plan.dimensions) == 3 + 4 * 3 and not plan.skipped
    assert (
        d["hole_3_d"].expected_mm == 6.0
        and d["hole_3_x"].expected_mm == 110.0
        and d["hole_3_y"].expected_mm == 70.0
    )
    assert d["hole_0_x"].source == "derived" and d["hole_0_d"].source == "measured"


def test_hole_position_is_measured_from_the_bounding_box_corner_not_the_origin():
    insp = plate(
        [
            {
                "diameter_mm": 4.0,
                "center_mm": [-40.0, -30.0, 0.0],
                "axis": [0, 0, -1],
                "depth_mm": 5,
            }
        ]
    )
    insp["body"]["bounding_box_mm"] = {"min": [-50, -40, 0], "max": [50, 40, 5]}
    d = by_id(plan_dimensions(insp, ["top", "front"]))
    assert d["hole_0_x"].expected_mm == 10.0 and d["hole_0_y"].expected_mm == 10.0


def test_missing_views_skip_with_a_reason_and_nothing_is_invented():
    plan = plan_dimensions(plate(), ["top"])
    assert {s.id for s in plan.skipped} == {"overall_z"}
    assert "Z direction" in plan.skipped[0].reason
    plan = plan_dimensions(plate(), ["front"])
    ids = {s.id for s in plan.skipped}
    assert {"hole_0", "hole_1", "hole_2", "hole_3"} <= ids
    assert "overall_y" in ids


def test_holes_without_center_or_with_a_side_axis_are_skipped_with_reasons():
    holes = [
        {"diameter_mm": 6.0, "center_mm": None, "axis": [0, 0, 1], "depth_mm": 1},
        {"diameter_mm": 6.0, "center_mm": [5, 5, 5], "axis": [1, 0, 0], "depth_mm": 1},
        {
            "diameter_mm": 6.0,
            "center_mm": [20, 20, 0],
            "axis": [0, 0, 1],
            "depth_mm": 1,
        },
    ]
    plan = plan_dimensions(plate(holes), ["top", "front"])
    reasons = {s.id: s.reason for s in plan.skipped}
    assert (
        "no measured center" in reasons["hole_0"]
        and "not parallel to Z" in reasons["hole_1"]
    )
    assert {d.hole_index for d in plan.dimensions if d.hole_index is not None} == {2}


def test_holes_beyond_the_limit_are_listed_as_not_dimensioned():
    holes = [
        {
            "diameter_mm": 2.0,
            "center_mm": [5 + i, 5, 0],
            "axis": [0, 0, 1],
            "depth_mm": 1,
        }
        for i in range(18)
    ]
    plan = plan_dimensions(plate(holes), ["top", "front"], limit=16)
    assert sum(1 for d in plan.dimensions if d.kind == "diameter") == 16
    assert [s.id for s in plan.skipped] == [
        "hole_16",
        "hole_17",
    ] and "not_dimensioned" in plan.skipped[0].reason


def test_no_bounding_box_means_nothing_is_dimensioned():
    plan = plan_dimensions({"body": {"bounding_box_mm": None}}, ["top"])
    assert plan.dimensions == [] and plan.skipped[0].id == "overall"


# ---- scale and layout ----


def test_auto_scale_picks_the_largest_standard_scale_that_fits_and_never_guesses():
    assert (
        auto_scale("A3", (120, 80, 10), ["front", "top"], projection="third_angle")
        == 2.0
    )  # 2:1 fits, 5:1 does not
    assert (
        auto_scale("A4", (120, 80, 10), ["front", "top"], projection="third_angle")
        == 1.0
    )  # 2:1 is too tall for the A4 frame
    small = auto_scale("A4", (400, 300, 50), ["front", "top"], projection="third_angle")
    assert small in STANDARD_SCALES and small < 1.0
    assert (
        auto_scale("A4", (1e7, 1e7, 1e7), ["front", "top"], projection="third_angle")
        is None
    )
    assert (
        scale_label(0.5) == "1:2"
        and scale_label(2.0) == "2:1"
        and scale_label(1.0) == "1:1"
    )


def test_layout_leaves_room_for_stacked_dimensions_and_the_step_matches_the_renderer():
    from engineering.drawing_engine.plan import DIM_STEP_MM, x_levels
    from engineering.drawing_engine.primitives import DIM_STEP_MM as RENDER_STEP

    assert DIM_STEP_MM == RENDER_STEP and x_levels(plate(), ["front", "top"]) == 5
    tight = layout_views(
        "A3", (120, 80, 10), ["front", "top"], 1.0, 0, projection="third_angle"
    )
    roomy = layout_views(
        "A3", (120, 80, 10), ["front", "top"], 1.0, 5, projection="third_angle"
    )
    assert (
        roomy["top"][1] - roomy["front"][1]
        == tight["top"][1] - tight["front"][1] + 5 * DIM_STEP_MM
    )
    # 5 stacked lines of the top view end 8 + 4*7 = 36 mm below it: clear of the front view's top edge
    front_top = roomy["front"][1] + 5
    top_bottom = roomy["top"][1] - 40
    assert top_bottom - 36 > front_top


def test_layout_is_none_when_views_do_not_fit():
    assert (
        layout_views(
            "A4", (400, 300, 50), ["front", "top"], 1.0, projection="third_angle"
        )
        is None
    )
    assert set(
        layout_views(
            "A3",
            (120, 80, 10),
            ["front", "top", "right"],
            1.0,
            projection="third_angle",
        )
    ) == {
        "front",
        "top",
        "right",
    }


# ---- verification ----


def test_a_correct_drawing_passes_every_check():
    model, plan = drawn()
    checks = drawing_checks(model, ["front", "top"], plan)
    assert overall_status(checks) == "pass", [
        c for c in checks if c["status"] == "fail"
    ]
    ids = {c["id"] for c in checks}
    assert {
        "drawing_present",
        "view_count",
        "view_top_scale",
        "view_front_visible_edges",
        "sheet_fit_top",
        "dimension_present_overall_x",
        "dimension_value_hole_0_d",
        "dimension_geometry_hole_2_x",
    } <= ids


def test_a_wrong_dimension_value_is_flagged():
    model, plan = drawn()
    data = model.model_dump()
    next(d for d in data["dimensions"] if d["id"] == "overall_x")["value_mm"] = 121.0
    checks = drawing_checks(DrawingModel.model_validate(data), ["front", "top"], plan)
    failed = {c["id"] for c in checks if c["status"] == "fail"}
    assert (
        "dimension_value_overall_x" in failed
        and "dimension_geometry_overall_x" in failed
    )
    assert overall_status(checks) == "fail"


def test_label_that_disagrees_with_its_geometry_is_flagged_even_if_it_matches_the_model():
    model, plan = drawn()
    data = model.model_dump()
    next(d for d in data["dimensions"] if d["id"] == "hole_0_d")["p2"] = (99.0, 99.0)
    failed = {
        c["id"]
        for c in drawing_checks(
            DrawingModel.model_validate(data), ["front", "top"], plan
        )
        if c["status"] == "fail"
    }
    assert failed == {"dimension_geometry_hole_0_d"}


def test_missing_dimension_wrong_view_count_wrong_scale_empty_view_and_overflow_fail():
    model, plan = drawn()
    data = model.model_dump()
    data["dimensions"] = [d for d in data["dimensions"] if d["id"] != "overall_y"]
    data["views"][0]["scale"] = 0.5
    data["views"][1]["edges"] = []
    data["views"][1]["center_mm"] = (5.0, 5.0)
    failed = {
        c["id"]
        for c in drawing_checks(
            DrawingModel.model_validate(data), ["front", "top", "right"], plan
        )
        if c["status"] == "fail"
    }
    assert {
        "dimension_present_overall_y",
        "view_count",
        "view_front_scale",
        "view_top_visible_edges",
        "sheet_fit_top",
    } <= failed


def test_empty_drawing_is_not_present():
    model, plan = drawn()
    data = model.model_dump()
    data["views"], data["dimensions"] = [], []
    failed = {
        c["id"]
        for c in drawing_checks(DrawingModel.model_validate(data), ["front"], plan)
        if c["status"] == "fail"
    }
    assert "drawing_present" in failed


# ---- SVG ----


def test_svg_is_xml_with_every_dimension_text_and_group():
    model, plan = drawn()
    svg = render_svg(model)
    root = ET.fromstring(svg)
    ns = "{http://www.w3.org/2000/svg}"
    texts = {t.text for t in root.iter(ns + "text")}
    assert {"120.00", "80.00", "10.00", "Ø6.00", "110.00"} <= texts
    groups = {g.get("id"): g for g in root.iter(ns + "g")}
    assert {"frame", "titleblock", "view_front", "view_top", "dim_overall_x"} <= set(
        groups
    )
    assert groups["dim_overall_x"].get("data-value-mm") == "120"
    assert root.get("width") == "420mm" and root.get("height") == "297mm"
    assert "Not a compliance" in svg
    assert overall_status(export_checks("SVG", svg.encode(), model)) == "pass"


def test_svg_escapes_a_hostile_title():
    model, _ = drawn()
    data = model.model_dump()
    data["title"] = '<script>alert("x")</script> & co'
    svg = render_svg(DrawingModel.model_validate(data))
    assert "<script>" not in svg
    ET.fromstring(svg)


# ---- PDF ----


def test_pdf_has_header_eof_xref_one_page_and_the_dimension_texts():
    model, _ = drawn()
    data = render_pdf(model)
    facts = read_pdf(data)
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")
    assert (
        facts["pages"] == 1
        and facts["xref_ok"]
        and facts["size_bytes"] == len(data) > 500
    )
    assert "120.00" in facts["text"] and "\\3306.00" in facts["text"]
    assert b"/MediaBox [0 0 1190.551 841.89]" in data
    assert overall_status(export_checks("PDF", data, model)) == "pass"


def test_pdf_is_deterministic():
    model, _ = drawn()
    assert render_pdf(model) == render_pdf(model)


def test_pdf_escapes_parentheses_in_text():
    model, _ = drawn()
    data = model.model_dump()
    data["title"] = "Plate (rev) \\ A"
    pdf = render_pdf(DrawingModel.model_validate(data))
    assert b"(Plate \\(rev\\) \\\\ A)" in pdf


def test_export_checks_catch_broken_files():
    model, _ = drawn()
    pdf = render_pdf(model)
    assert {c["id"]: c["status"] for c in export_checks("PDF", b"", model)}[
        "export_nonempty"
    ] == "fail"
    truncated = pdf[:-40]
    assert overall_status(export_checks("PDF", truncated, model)) == "fail"
    no_text = pdf.replace(b"(120.00)", b"(999.00)")
    assert overall_status(export_checks("PDF", no_text, model)) == "fail"
    assert overall_status(export_checks("SVG", b"<svg", model)) == "fail"
    svg = render_svg(model).replace(">120.00<", ">999.00<").encode()
    assert overall_status(export_checks("SVG", svg, model)) == "fail"


# ---- model validation ----


def test_model_rejects_unknown_fields_and_a_length_without_an_axis():
    model, _ = drawn()
    data = copy.deepcopy(model.model_dump())
    data["surprise"] = 1
    with pytest.raises(ValueError):
        DrawingModel.model_validate(data)
    data = copy.deepcopy(model.model_dump())
    data["dimensions"][0]["axis"] = None
    with pytest.raises(ValueError):
        DrawingModel.model_validate(data)
