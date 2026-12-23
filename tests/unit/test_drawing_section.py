"""F33 stage (b): section views in the data model, the check, the renderers and the mock (D-047 addendum 1)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cad_engine.executor.primitives import validate_params
from common.errors import CADError, ErrorCode
from engineering.drawing_engine import (
    DrawingModel,
    render_pdf,
    render_svg,
    section_checks,
)
from engineering.drawing_engine.models import DimensionModel, ViewModel
from engineering.drawing_engine.primitives import build_primitives
from tests.unit.test_adapters import mock
from tests.unit.test_drawing_adapters import call, make
from tests.unit.test_drawing_engine import plate


def _q(value):
    return {"value": value, "unit": "mm"}


BASE = {
    "id": "top", "direction": "top", "scale": 1.0, "center_mm": (200.0, 200.0),
    "bounds": {"min": (-60.0, -40.0), "max": (60.0, 40.0)},
    "edges": [[(-60.0, -40.0), (60.0, -40.0), (60.0, 40.0), (-60.0, 40.0), (-60.0, -40.0)]],
}  # fmt: skip
# Plate 120 x 10 with one opening 20 wide through it: cut face 100 x 10 = 1000 mm2.
LEFT = [(-60.0, -5.0), (-10.0, -5.0), (-10.0, 5.0), (-60.0, 5.0)]
RIGHT = [(10.0, -5.0), (60.0, -5.0), (60.0, 5.0), (10.0, 5.0)]
SECTION = {
    "id": "sec_a", "kind": "section", "direction": "front", "scale": 1.0, "center_mm": (200.0, 80.0),
    "bounds": {"min": (-60.0, -5.0), "max": (60.0, 5.0)},
    "edges": [
        [*LEFT, LEFT[0]], [*RIGHT, RIGHT[0]],
        [(-10.0, 5.0), (10.0, 5.0)], [(-10.0, -5.0), (10.0, -5.0)],
    ],
    "label": "A", "base_view": "top",
    "cut_line": {"p1": (-60.0, 0.0), "p2": (60.0, 0.0), "label": "A", "arrows": (0.0, 1.0)},
    "hatch": [LEFT, RIGHT], "expected_cut_area_mm2": 1000.0,
    "cut_material_points": [(-35.0, 0.0), (35.0, 0.0)],
}  # fmt: skip


def _drawing(section=None, **over) -> DrawingModel:
    data = {
        "title": "t",
        "source_document": "plate",
        "source_sha256": "a" * 64,
        "sheet": "A3",
        "standard": "ISO",
        "scale": 1.0,
        "views": [BASE, {**SECTION, **(section or {})}],
    }
    return DrawingModel.model_validate({**data, **over})


def _check(**section) -> dict:
    model = _drawing(section)
    (check,) = section_checks(render_svg(model).encode(), model)
    assert check["id"] == "section_sec_a_hatch_area"
    return check


# ---- data model: compatibility and validation


def test_older_views_load_without_the_new_fields() -> None:
    view = ViewModel.model_validate(BASE)
    assert view.base_view is None and view.cut_line is None and view.hatch == []
    assert view.expected_cut_area_mm2 is None and view.cut_material_points == []
    # A section view saved by 2a to 2g had only its kind and label.
    old = {k: BASE[k] for k in BASE} | {"kind": "section", "label": "A"}
    assert ViewModel.model_validate(old).base_view is None


def test_unknown_keys_are_still_refused() -> None:
    with pytest.raises(ValidationError):
        ViewModel.model_validate({**SECTION, "cut_plane": "y"})
    with pytest.raises(ValidationError):
        ViewModel.model_validate(
            {**SECTION, "cut_line": {**SECTION["cut_line"], "style": "bold"}}
        )


@pytest.mark.parametrize(
    "change",
    [
        {"base_view": None},
        {"cut_line": None},
        {"kind": "orthographic"},
        {"kind": "detail"},
        {"base_view": "Top"},
        {"expected_cut_area_mm2": 0},
        {"cut_line": {**SECTION["cut_line"], "label": "a"}},
    ],
)
def test_cut_data_that_does_not_fit_together_is_refused(change) -> None:
    with pytest.raises(ValidationError):
        ViewModel.model_validate({**SECTION, **change})


@pytest.mark.parametrize("base", ["sec_a", "nowhere", "iso"])
def test_the_base_view_is_another_orthographic_view(base) -> None:
    iso = {**BASE, "id": "iso", "kind": "isometric", "direction": "isometric"}
    with pytest.raises(ValidationError, match="base_view"):
        _drawing(views=[BASE, iso, {**SECTION, "base_view": base}])


def _depth(view="sec_a", **over):
    return {
        "id": "d1", "view": view, "kind": "depth", "axis": "y", "value_mm": 10.0,
        "source": "measured", "p1": (-10.0, -5.0), "p2": (-10.0, 5.0), **over,
    }  # fmt: skip


def test_a_depth_needs_a_section_view_and_an_axis() -> None:
    assert _drawing(dimensions=[_depth()]).dimensions[0].text == "10.00"
    with pytest.raises(ValidationError, match="depth needs a section"):
        _drawing(dimensions=[_depth(view="top")])
    with pytest.raises(ValidationError):
        DimensionModel.model_validate(_depth(axis=None))


# ---- the check


def test_three_agreeing_areas_pass() -> None:
    check = _check()
    assert check["status"] == "pass", check
    assert check["expected"] == 1000
    assert check["measured"]["hatch"] == pytest.approx(1000)
    assert check["measured"]["edges"] == pytest.approx(1000)


@pytest.mark.parametrize("scale", [0.5, 2.0])
def test_areas_are_in_model_units_at_any_scale(scale) -> None:
    assert _check(scale=scale)["measured"]["edges"] == pytest.approx(1000, rel=1e-3)


WHOLE = [(-60.0, -5.0), (60.0, -5.0), (60.0, 5.0), (-60.0, 5.0)]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"hatch": [LEFT]}, "the hatch does not match the slice"),
        ({"hatch": []}, "no hatch lines"),
        ({"expected_cut_area_mm2": 1200.0}, "the view's edges do not match the slice"),
        ({"expected_cut_area_mm2": None}, "no expected area"),
        ({"cut_material_points": []}, "enclose no cut face"),
        ({"edges": SECTION["edges"][1:]}, "enclose no cut face"),
        # The slice missed the opening, so hatch and expected area are wrong together.
        (
            {"hatch": [WHOLE], "expected_cut_area_mm2": 1200.0},
            "the hatch does not match the view's edges",
        ),
    ],
)
def test_each_wrong_area_fails(change, message) -> None:
    check = _check(**change)
    assert check["status"] == "fail" and message in check["message"]


def test_the_tolerance_is_one_percent() -> None:
    assert _check(expected_cut_area_mm2=1009.0)["status"] == "pass"
    assert _check(expected_cut_area_mm2=1011.0)["status"] == "fail"


def test_a_drawing_without_sections_has_no_section_check() -> None:
    model = _drawing(views=[BASE])
    assert section_checks(render_svg(model).encode(), model) == []


# ---- the sheet


def test_the_cut_line_is_on_the_base_view_with_arrows_and_labels() -> None:
    prim = build_primitives(_drawing())
    lines = [ln for ln in prim.lines if ln.group == "cutline_sec_a"]
    # Base view centre (200, 200), half width 60, 4 mm overrun on each side.
    assert lines[0].points == ((136.0, 200.0), (264.0, 200.0)) and lines[0].dash
    # Arrows look along +Y, 6 mm long.
    assert ((136.0, 200.0), (136.0, 206.0)) in [ln.points for ln in lines]
    assert [t.text for t in prim.texts if t.group == "cutline_sec_a"] == ["A", "A"]
    assert [t.text for t in prim.texts if t.group == "view_sec_a"] == ["A-A"]


def test_svg_and_pdf_draw_the_hatch() -> None:
    model = _drawing()
    svg = render_svg(model)
    assert 'id="hatch_sec_a"' in svg and 'id="hatch_sec_a_outline"' in svg
    assert len(render_pdf(model)) > len(render_pdf(_drawing(views=[BASE])))


# ---- parameters


def _params(**over):
    return {
        "view_id": "sec_a",
        "base_view": "top",
        "cut": {"hole_index": 0, "axis": "y"},
        "label": "A",
        "position": {"x": _q(210), "y": _q(80)},
        **over,
    }


@pytest.mark.parametrize("key", ["base_view", "cut", "label", "position", "view_id"])
def test_every_section_parameter_is_required(key) -> None:
    params = _params()
    del params[key]
    with pytest.raises(CADError) as err:
        validate_params("add_section_view", params)
    assert err.value.code == ErrorCode.MISSING_REQUIRED_PARAMETER


@pytest.mark.parametrize(
    "change",
    [
        {"view_id": "secA"},
        {"label": "AA"},
        {"cut": {"hole_index": -1, "axis": "y"}},
        {"cut": {"hole_index": 0, "axis": "w"}},
        {"offset": 1},
    ],
)
def test_bad_section_parameters_are_refused(change) -> None:
    with pytest.raises(CADError) as err:
        validate_params("add_section_view", _params(**change))
    assert err.value.code == ErrorCode.INVALID_PARAMETERS


def test_depth_parameters_take_a_hole_and_no_axis() -> None:
    ok = {"dimension_id": "d", "view_id": "sec_a", "kind": "depth", "hole_index": 0}
    assert validate_params("add_dimension", ok)["kind"] == "depth"
    for bad in (
        {**ok, "axis": "y"},
        {k: v for k, v in ok.items() if k != "hole_index"},
    ):
        with pytest.raises(CADError):
            validate_params("add_dimension", bad)


# ---- the mock


@pytest.fixture
def part():
    """The flagship plate with hole 0 made blind: 6 deep from the top (z 4 to 10)."""
    insp = plate()
    hole = insp["body"]["holes"][0]
    insp["body"]["holes"][0] = {
        **hole,
        "center_mm": [*hole["center_mm"][:2], 4.0],
        "depth_mm": 6.0,
    }
    return insp


@pytest.fixture
def m(part):
    m = mock(simulated=True)
    m.documents["plate"] = {"operations": ["create_box"]}
    m.inspections["plate"] = part
    return m


def test_the_mock_draws_a_section_with_a_depth(m, part) -> None:
    doc = make(m)
    params = _params(position={"x": _q(320), "y": _q(80)})
    sec = call(m, "add_section_view", params, doc, "s1")
    assert sec.ok, sec.error
    # Hand value: the plate section less each hole the plane y = hole 0 passes through.
    holes = part["body"]["holes"]
    y = holes[0]["center_mm"][1]
    on_plane = [h for h in holes if h["center_mm"][1] == y]
    want = 120 * 10 - sum(
        h["diameter_mm"] * (h.get("depth_mm") or 10) for h in on_plane
    )
    assert len(on_plane) == 2 and sec.data["view"]["cut_area_mm2"] == pytest.approx(
        want
    )
    depth = {
        "dimension_id": "deep",
        "view_id": "sec_a",
        "kind": "depth",
        "hole_index": 0,
    }
    assert call(m, "add_dimension", depth, "s1", "s2").ok
    for fmt in ("SVG", "PDF", "DXF"):
        out = call(m, "export_drawing", {"format": fmt, "name": "x"}, "s2")
        assert out.ok, out.error
        checks = {c["id"]: c for c in out.data["validation"]["checks"]}
        area = checks["section_sec_a_hatch_area"]
        assert area["status"] == "pass"
        assert area["measured"]["edges"] == pytest.approx(want, rel=1e-3)
        assert checks["dimension_value_deep"]["measured"] == 6.0
    report = {v["id"]: v for v in out.data["report"]["views"]}
    assert report["sec_a"]["base_view"] == "top" and "kind" not in report["top"]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"cut": {"hole_index": 0, "axis": "z"}}, "cut_not_along_hole"),
        ({"base_view": "front"}, "base_view_not_edge_on"),
        (
            {"base_view": "sec_a", "view_id": "sec_b", "label": "B"},
            "base_view_not_edge_on",
        ),
        ({"view_id": "sec_b"}, "label_used"),
    ],
)
def test_the_mock_refuses_what_freecad_refuses(m, change, reason) -> None:
    doc = make(m)
    if "view_id" in change:
        assert call(m, "add_section_view", _params(), doc, "s1").ok
        doc = "s1"
    out = call(m, "add_section_view", _params(**change), doc, "bad")
    assert not out.ok and out.error.details["reason"] == reason


def test_the_mock_keeps_depths_on_sections_only(m) -> None:
    doc = make(m)
    assert call(m, "add_section_view", _params(), doc, "s1").ok
    depth = {"dimension_id": "d", "view_id": "top", "kind": "depth", "hole_index": 0}
    length = {"dimension_id": "d", "view_id": "sec_a", "kind": "length", "axis": "x"}
    for params in (depth, length):
        out = call(m, "add_dimension", params, "s1", "bad")
        assert out.error.details["reason"] == "kind_not_on_this_view"
