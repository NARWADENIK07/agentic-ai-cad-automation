"""F33 stage (a3): DXF rule (D-048 addendum 1). Strict: every planned dimension is in the file except the
derived omissions (hole position). Hand-built fixtures; no FreeCAD.
"""

from __future__ import annotations

from engineering.drawing_engine.dxf import read_dxf, render_dxf
from engineering.drawing_engine.models import DimensionModel
from engineering.drawing_engine.verify import (
    dxf_checks,
    dxf_omission_warning,
    dxf_omissions,
)
from tests.unit.test_drawing_render_v2 import _model


def _with_position(model):
    """The sheet model plus one hole position dimension (kind position, axis x) on the front view."""
    pos = DimensionModel(
        id="hole_1_x",
        view="front",
        kind="position",
        axis="x",
        value_mm=10.0,
        source="derived",
        p1=(-50.0, 0.0),
        p2=(-40.0, 0.0),
    )
    overall = DimensionModel(
        id="overall_x",
        view="front",
        kind="length",
        axis="x",
        value_mm=120.0,
        source="measured",
        p1=(-60.0, -40.0),
        p2=(60.0, -40.0),
    )
    return model.model_copy(update={"dimensions": [*model.dimensions, overall, pos]})


def _check(model, data: bytes) -> dict:
    (check,) = dxf_checks(data, model)
    assert check["id"] == "dxf_reread"
    return check


def test_the_omission_set_is_derived_from_the_kind_not_counted() -> None:
    model = _with_position(_model())
    assert dxf_omissions(model) == ["hole_1_x"]
    assert dxf_omissions(_model()) == []  # no position dimension, nothing declared


def test_a_clean_dxf_passes_and_omits_exactly_the_declared_positions() -> None:
    model = _with_position(_model())
    data = render_dxf(model)
    facts = read_dxf(data)
    assert facts.entities > 0 and facts.entity_counts["LINE"] > 0
    # The position dimension's text is not written.
    assert "10.00" not in facts.texts
    check = _check(model, data)
    assert check["status"] == "pass", check
    assert check["measured"]["missing"] == ["hole_1_x"]
    assert "120.00" in " ".join(read_dxf(data).texts)
    assert check["measured"]["undeclared_missing"] == []


def test_a_missing_non_position_dimension_fails_the_check() -> None:
    model = _with_position(_model())
    data = render_dxf(model).replace(
        b"120.00", b"999.00"
    )  # the overall length is gone from the file
    check = _check(model, data)
    assert check["status"] == "fail"
    assert "overall_x" in check["measured"]["undeclared_missing"]


def test_an_omission_that_is_not_declared_fails_the_check() -> None:
    # A dimension of kind length that the file does not carry is not an allowed omission.
    model = _with_position(_model())
    data = render_dxf(model).replace(b"120.00", b"999.00")
    check = _check(model, data)
    assert check["status"] == "fail"
    assert check["measured"]["undeclared_missing"] == ["overall_x"]


def test_an_empty_file_fails_even_with_no_dimensions_to_find() -> None:
    model = _model()
    data = b"0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n"
    check = _check(model, data)
    assert check["status"] == "fail"


def test_a_file_that_is_not_dxf_fails_with_a_reason() -> None:
    check = _check(_model(), b"")
    assert check["status"] == "fail"


def test_the_warning_names_the_omitted_dimensions_and_uses_the_envelope_shape() -> None:
    warning = dxf_omission_warning(["hole_1_x", "hole_2_y"])
    assert set(warning) == {"code", "message"}
    assert warning["code"] == "DXF_OMITS_DIMENSIONS"
    assert "hole_1_x, hole_2_y" in warning["message"]


def test_the_dxf_text_of_the_other_dimensions_is_written() -> None:
    model = _with_position(_model())
    facts = read_dxf(render_dxf(model))
    assert "%%C8.00" in facts.texts  # the diameter, written with the DXF %%C code


def test_mock_and_freecad_omit_the_same_dimensions() -> None:
    """Conformance (D-048 addendum 1, point 5): the mock's DXF report names the same omissions as the
    real FreeCAD DXF test asserts (``tests/adapters/test_drawing_stage_a_freecad.py``), both derived from
    the plan of the same part: every hole position, nothing else.
    """
    from engineering.drawing_engine import plan_dimensions
    from tests.unit.test_adapters import mock
    from tests.unit.test_drawing_adapters import call, make
    from tests.unit.test_drawing_engine import plate

    m = mock(simulated=True)
    m.documents["plate"] = {"operations": ["create_box"]}
    m.inspections["plate"] = plate()
    doc = make(m)
    out = call(m, "export_drawing", {"format": "DXF", "name": "conf"}, doc)
    assert out.ok, out.error
    expected = sorted(
        d.id
        for d in plan_dimensions(plate(), ["front", "top"]).dimensions
        if d.kind == "position"
    )
    assert out.data["report"]["dxf_omitted"] == expected
    assert out.data["report"]["dxf_title_block"] is False
    assert sorted(w.code for w in out.warnings) == [
        "DXF_OMITS_DIMENSIONS",
        "DXF_OMITS_PROJECTION",
        "DXF_OMITS_TITLE_BLOCK",
        "DXF_OMITS_VIEW_GRAPHICS",
    ]


def test_the_view_graphics_warning_names_only_what_this_drawing_has() -> None:
    """D-062: labels on every view; hatch, cut line and circle only where the model has them."""
    from engineering.drawing_engine import (
        dxf_view_graphics_omissions,
        dxf_view_graphics_warning,
    )

    model = _model()
    omitted = dxf_view_graphics_omissions(model)
    assert omitted == [f"{v.id}:label" for v in model.views]
    warning = dxf_view_graphics_warning(omitted)
    assert set(warning) == {"code", "message"}
    assert warning["code"] == "DXF_OMITS_VIEW_GRAPHICS"
    assert "view labels" in warning["message"]
    for absent in ("hatch", "cutting-plane", "detail circle"):
        assert absent not in warning["message"]

    full = dxf_view_graphics_warning(
        ["top:label", "top:detail_circle", "sec_a:hatch", "sec_a:cut_line"]
    )["message"]
    for words in ("hatch: sec_a", "cutting-plane line: sec_a", "detail circle: top"):
        assert words in full
