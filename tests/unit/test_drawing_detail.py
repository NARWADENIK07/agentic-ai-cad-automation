"""F33 stage (c): detail views in the data model, the check, the renderers and the mock (D-047, D-048)."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from cad_engine.executor.primitives import validate_params
from common.errors import CADError, ErrorCode
from engineering.drawing_engine import (
    DetailTarget,
    DrawingModel,
    detail_checks,
    drawing_checks,
    render_pdf,
    render_svg,
)
from engineering.drawing_engine.models import ViewModel
from engineering.drawing_engine.primitives import build_primitives
from engineering.drawing_engine.synth import clip_to_circle
from tests.unit.test_adapters import mock
from tests.unit.test_drawing_adapters import call, make
from tests.unit.test_drawing_engine import plate


def _q(value):
    return {"value": value, "unit": "mm"}


def ring(x, y, r, n=72):
    pts = [
        (x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n))
        for k in range(n)
    ]
    return [*pts, pts[0]]


# A 1:2 sheet. Base view: plate 120 x 80 with three holes. H1 (1.5 wide) and H2 (the same) and H3 (6 wide).
H1, H2, H3 = (-30.0, -20.0), (-30.0, 20.0), (30.0, 0.0)
OUTLINE = [(-60.0, -40.0), (60.0, -40.0), (60.0, 40.0), (-60.0, 40.0), (-60.0, -40.0)]
CIRCLE = {"center": H1, "radius_mm": 5.0, "label": "A", "ratio": 5}
BASE = {
    "id": "top", "direction": "top", "scale": 0.5, "center_mm": (120.0, 200.0),
    "bounds": {"min": (-60.0, -40.0), "max": (60.0, 40.0)},
    "edges": [OUTLINE, ring(*H1, 0.75), ring(*H2, 0.75), ring(*H3, 3.0)],
}  # fmt: skip
DETAIL = {
    "id": "det_a", "kind": "detail", "direction": "top", "scale": 5.0, "center_mm": (320.0, 100.0),
    "bounds": {"min": (-5.0, -5.0), "max": (5.0, 5.0)}, "edges": [ring(0, 0, 0.75)], "label": "A",
}  # fmt: skip
TARGET = DetailTarget(0, H1, 1.5)


def _drawing(base=None, detail=None, **over) -> DrawingModel:
    views = [
        {**BASE, "detail_circle": CIRCLE, **(base or {})},
        {**DETAIL, **(detail or {})},
    ]
    data = {
        "title": "t",
        "source_document": "plate",
        "source_sha256": "a" * 64,
        "sheet": "A3",
        "standard": "ISO",
        "scale": 0.5,
        "views": views,
    }
    return DrawingModel.model_validate({**data, **over})


def _check(model=None, target=TARGET) -> dict:
    model = model or _drawing()
    (check,) = detail_checks(render_svg(model).encode(), model, {"det_a": target})
    assert check["id"] == "detail_det_a_scale_measured"
    return check


# ---- data model: compatibility and validation


def test_older_views_load_without_a_detail_circle() -> None:
    assert ViewModel.model_validate(BASE).detail_circle is None
    # A detail view saved by 2a to 2g had only its kind and label, and no circle on any view.
    old = _drawing(views=[BASE, DETAIL])
    assert old.views[1].kind == "detail"


@pytest.mark.parametrize(
    "change",
    [{"scale": 5}, {"ratio": 3}, {"ratio": None}, {"label": "AB"}, {"radius_mm": 0}],
)
def test_unknown_keys_and_bad_values_are_refused(change) -> None:
    with pytest.raises(ValidationError):
        ViewModel.model_validate({**BASE, "detail_circle": {**CIRCLE, **change}})


@pytest.mark.parametrize("kind", ["detail", "section", "isometric"])
def test_only_a_plain_view_carries_the_circle(kind) -> None:
    with pytest.raises(ValidationError, match="detail circle"):
        ViewModel.model_validate({**BASE, "kind": kind, "detail_circle": CIRCLE})


def test_the_circle_names_exactly_one_detail_view() -> None:
    with pytest.raises(ValidationError, match="by its label"):
        _drawing(detail={"label": "B"})


# ---- the check


def test_a_correct_detail_passes_with_both_ratios() -> None:
    check = _check()
    assert check["status"] == "pass", check
    assert check["expected"] == 5
    assert check["measured"]["ratio_from_part"] == pytest.approx(5, rel=5e-3)
    assert check["measured"]["ratio_from_base"] == pytest.approx(5, rel=1e-2)


@pytest.mark.parametrize("center", [H2, H3, (-29.0, -20.0)])
def test_a_circle_on_the_wrong_feature_fails(center) -> None:
    check = _check(_drawing(base={"detail_circle": {**CIRCLE, "center": center}}))
    assert check["status"] == "fail"
    assert "the detail circle is not on the feature" in check["message"]


@pytest.mark.parametrize("scale", [2.0, 2.5, 4.9, 10.0])
def test_a_wrong_ratio_fails(scale) -> None:
    """2.5 is 5 times the sheet scale: the ratio relative to the base view, not to the real part."""
    check = _check(_drawing(detail={"scale": scale}))
    assert check["status"] == "fail"
    assert "the drawn ratio is not the declared ratio" in check["message"]
    assert check["measured"]["ratio_from_part"] == pytest.approx(scale, rel=5e-3)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"edges": [ring(0, 0, 3.0)]}, "the drawn ratio is not the declared ratio"),
        ({"edges": []}, "does not show the circles of the base view"),
        ({"edges": [ring(1, 0, 0.75)]}, "does not show the circles of the base view"),
        (
            {"edges": [ring(0, 0, 0.75), [(-3.0, -4.0), (-3.0, 4.0)]]},
            "shows something the base view does not",
        ),
    ],
)
def test_a_detail_that_shows_something_else_fails(change, message) -> None:
    check = _check(_drawing(detail=change))
    assert check["status"] == "fail" and message in check["message"]


def test_missing_parts_fail() -> None:
    assert "no feature" in _check(target=None)["message"]
    assert "no detail circle" in _check(_drawing(views=[BASE, DETAIL]))["message"]
    svg = render_svg(_drawing()).replace("A (5:1)", "A (2:1)").encode()
    (check,) = detail_checks(svg, _drawing(), {"det_a": TARGET})
    assert check["status"] == "fail" and "not printed" in check["message"]


def test_the_scale_check_uses_the_declared_ratio_for_a_detail() -> None:
    def status(model):
        checks = {c["id"]: c for c in drawing_checks(model, ["top", "top"], [])}
        return checks["view_top_scale"]["status"], checks["view_det_a_scale"]["status"]

    assert status(_drawing()) == ("pass", "pass")
    assert status(_drawing(detail={"scale": 0.5})) == ("pass", "fail")


# ---- the sheet


def test_the_sheet_shows_circle_letter_border_and_ratio() -> None:
    model = _drawing()
    prim = build_primitives(model)
    (mark,) = [ln for ln in prim.lines if ln.group == "detailcircle_det_a"]
    xs = [p[0] for p in mark.points]
    # Center 120 - 30 / 2 = 105, radius 5 / 2 = 2.5.
    assert (min(xs), max(xs)) == pytest.approx((102.5, 107.5))
    (border,) = [ln for ln in prim.lines if ln.group == "view_det_a_border"]
    assert max(p[0] for p in border.points) == pytest.approx(345)
    texts = {t.group: t.text for t in prim.texts}
    assert texts["detailcircle_det_a"] == "A" and texts["view_det_a"] == "A (5:1)"
    assert len(render_pdf(model)) > len(render_pdf(_drawing(views=[BASE])))


def test_clip_to_circle() -> None:
    line = [[(-10.0, 3.0), (10.0, 3.0)]]
    (part,) = clip_to_circle(line, (0.0, 0.0), 5.0)
    assert part[0] == pytest.approx((-4, 3)) and part[1] == pytest.approx((4, 3))
    (moved,) = clip_to_circle(line, (1.0, 3.0), 2.0)
    assert moved[0] == pytest.approx((-2, 0)) and moved[1] == pytest.approx((2, 0))
    whole = ring(0, 0, 1.0)
    assert len(clip_to_circle([whole], (0.0, 0.0), 5.0)[0]) == len(whole)
    assert clip_to_circle(line, (0.0, 20.0), 5.0) == []


# ---- parameters


def _params(**over):
    return {
        "view_id": "det_a",
        "base_view": "top",
        "anchor": {"hole_index": 0},
        "radius_mm": 12.0,
        "ratio": 5,
        "label": "A",
        "position": {"x": _q(330), "y": _q(110)},
        **over,
    }


@pytest.mark.parametrize("key", list(_params()))
def test_every_detail_parameter_is_required(key) -> None:
    params = _params()
    del params[key]
    with pytest.raises(CADError) as err:
        validate_params("add_detail_view", params)
    assert err.value.code == ErrorCode.MISSING_REQUIRED_PARAMETER


@pytest.mark.parametrize(
    "change",
    [
        {"view_id": "detA"},
        {"ratio": 3},
        {"ratio": 1},
        {"radius_mm": 0},
        {"anchor": {"x": 1, "y": 2}},
        {"anchor": {"hole_index": -1}},
        {"label": "a"},
        {"scale": 5},
    ],
)
def test_bad_detail_parameters_are_refused(change) -> None:
    with pytest.raises(CADError) as err:
        validate_params("add_detail_view", _params(**change))
    assert err.value.code in (
        ErrorCode.INVALID_PARAMETERS,
        ErrorCode.MISSING_REQUIRED_PARAMETER,
    )


# ---- the mock


@pytest.fixture
def m():
    m = mock(simulated=True)
    m.documents["plate"] = {"operations": ["create_box"]}
    m.inspections["plate"] = plate()
    return m


def test_the_mock_draws_a_detail(m) -> None:
    doc = make(m)
    out = call(m, "add_detail_view", _params(), doc, "s1")
    assert out.ok, out.error
    assert out.data["view"]["ratio"] == 5
    for fmt in ("SVG", "PDF", "DXF"):
        out = call(m, "export_drawing", {"format": fmt, "name": "x"}, "s1")
        assert out.ok, out.error
        checks = {c["id"]: c for c in out.data["validation"]["checks"]}
        check = checks["detail_det_a_scale_measured"]
        assert check["status"] == "pass"
        assert check["measured"]["ratio_from_part"] == pytest.approx(5, rel=5e-3)
    report = {v["id"]: v for v in out.data["report"]["views"]}
    assert report["det_a"]["scale"] == 5 and "scale" not in report["top"]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"base_view": "front"}, "hole_not_circle_in_view"),
        ({"radius_mm": 1.0}, "radius_too_small"),
    ],
)
def test_the_mock_refuses_what_freecad_refuses(m, change, reason) -> None:
    out = call(m, "add_detail_view", _params(**change), make(m), "bad")
    assert not out.ok and out.error.details["reason"] == reason


def test_the_mock_refuses_a_second_use(m) -> None:
    assert call(m, "add_detail_view", _params(), make(m), "s1").ok
    second = {"view_id": "det_b", "label": "B"}
    for change, reason in (
        (second, "base_view_has_detail"),
        ({**second, "base_view": "det_a"}, "base_view_not_plain"),
        ({"view_id": "det_b", "base_view": "front"}, "label_used"),
    ):
        out = call(m, "add_detail_view", _params(**change), "s1", "bad")
        assert out.error.details["reason"] == reason
    dim = {"dimension_id": "d", "view_id": "det_a", "kind": "length", "axis": "x"}
    out = call(m, "add_dimension", dim, "s1", "bad")
    assert out.error.details["reason"] == "kind_not_on_this_view"


def test_a_ratio_not_larger_than_the_sheet_scale_is_refused(m) -> None:
    # One view: front and top together do not fit an A3 sheet at 2:1.
    doc = make(m, scale=2.0, views=("top",), all_dims=False)
    out = call(m, "add_detail_view", _params(ratio=2), doc, "bad")
    assert out.error.details["reason"] == "ratio_not_larger"
