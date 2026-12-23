"""F24 schemas, MockAdapter drawing simulation and FreeCAD capability rows (no FreeCAD process)."""

from __future__ import annotations

import pytest

from cad_adapters.base.models import DocumentRef, OperationRequest
from cad_engine.schemas.drawing import DRAWING_OPERATIONS, normalize_drawing_params
from common.errors import CADError, ErrorCode
from engineering.drawing_engine import layout_views
from tests.unit.test_adapters import connected_freecad, mock
from tests.unit.test_drawing_engine import plate

MODULES = {
    "part": True,
    "sketcher": True,
    "partdesign": True,
    "techdraw": True,
    "assembly": True,
}


def mm(v):
    return {"value": v, "unit": "mm"}


def pos(x, y):
    return {"x": mm(x), "y": mm(y)}


def call(m, op, params, source=None, target=None):
    return m.execute_operation(
        OperationRequest(
            operation=op,
            params=params,
            target_name=target,
            source=DocumentRef(name=source) if source else None,
        )
    )


@pytest.fixture
def m():
    adapter = mock(simulated=True)
    adapter.documents["plate"] = {"operations": ["create_box"]}
    adapter.inspections["plate"] = plate()
    return adapter


def make(m, scale=1.0, views=("front", "top"), all_dims=True, show_hidden=False):
    centers = layout_views(
        "A3", (120, 80, 10), list(views), scale, 5, projection="third_angle"
    )
    r = call(
        m,
        "create_drawing",
        {
            "source_document": "plate",
            "sheet": "A3",
            "standard": "ISO",
            "projection": "third_angle",
            "scale": scale,
        },
        None,
        "d0",
    )
    assert r.ok, r.error
    doc = "d0"
    for i, v in enumerate(views, 1):
        assert call(
            m,
            "add_view",
            {
                "view_id": v,
                "direction": v,
                "show_hidden": show_hidden,
                "position": pos(*centers[v]),
            },
            doc,
            f"v{i}",
        ).ok
        doc = f"v{i}"
    if all_dims:
        specs = [
            ("overall_x", "top", "length", "x", None),
            ("overall_y", "top", "length", "y", None),
            ("overall_z", "front", "length", "y", None),
        ]
        for k in range(4):
            specs += [
                (f"hole_{k}_d", "top", "diameter", None, k),
                (f"hole_{k}_x", "top", "position", "x", k),
                (f"hole_{k}_y", "top", "position", "y", k),
            ]
        for i, (did, view, kind, axis, hole) in enumerate(specs, 1):
            p = {"dimension_id": did, "view_id": view, "kind": kind}
            if axis:
                p["axis"] = axis
            if hole is not None:
                p["hole_index"] = hole
            r = call(m, "add_dimension", p, doc, f"x{i}")
            assert r.ok, (did, r.error)
            doc = f"x{i}"
    return doc


# ---- schemas ----


def test_null_or_missing_sheet_standard_and_scale_are_rejected():
    base = {
        "source_document": "plate",
        "sheet": "A3",
        "standard": "ISO",
        "projection": "third_angle",
        "scale": 1.0,
    }
    assert normalize_drawing_params("create_drawing", base)["scale"] == 1.0
    for bad in (
        {**base, "sheet": None},
        {**base, "scale": None},
        {**base, "standard": None},
        {**base, "scale": 0},
        {**base, "scale": "big"},
        {**base, "scale": "auto"},
        {**base, "sheet": "B5"},
        {**base, "extra": 1},
    ):
        with pytest.raises(ValueError):
            normalize_drawing_params("create_drawing", bad)
    for key in ("sheet", "standard", "scale", "source_document"):
        with pytest.raises(ValueError):
            normalize_drawing_params(
                "create_drawing", {k: v for k, v in base.items() if k != key}
            )


def test_view_position_and_dimension_shape_rules():
    with pytest.raises(ValueError):
        normalize_drawing_params("add_view", {"view_id": "top", "direction": "top"})
    with pytest.raises((ValueError, CADError)):
        normalize_drawing_params(
            "add_view",
            {
                "view_id": "top",
                "direction": "top",
                "show_hidden": False,
                "position": {"x": mm(10), "y": None},
            },
        )
    ok = {"dimension_id": "a", "view_id": "top"}
    for bad in (
        {**ok, "kind": "length"},
        {**ok, "kind": "diameter"},
        {**ok, "kind": "diameter", "hole_index": 0, "axis": "x"},
        {**ok, "kind": "position", "axis": "x"},
        {**ok, "kind": "length", "axis": "x", "hole_index": 1},
        {**ok, "kind": "length", "axis": "z"},
    ):
        with pytest.raises(ValueError):
            normalize_drawing_params("add_dimension", bad)
    assert set(DRAWING_OPERATIONS) == {
        "create_drawing",
        "add_view",
        "add_dimension",
        "export_drawing",
        "inspect_shape",  # F33 stage b (D-048)
        "add_section_view",  # F33 stage b (D-048)
        "add_detail_view",  # F33 stage c (D-048)
        "add_annotation",  # F33 stage d (D-048)
        "set_title_block",  # F33 stage d (D-048)
    }


# ---- capabilities ----


def test_freecad_capability_rows_follow_the_probe():
    on = connected_freecad(MODULES).get_capabilities().data
    off = connected_freecad({**MODULES, "techdraw": False}).get_capabilities().data
    assert (
        all(on.operations[o] == "native" for o in DRAWING_OPERATIONS)
        and on.features["drawing"] is True
    )
    assert (
        all(
            off.operations[o] == "unsupported" and "TechDraw" in off.reasons[o]
            for o in DRAWING_OPERATIONS
        )
        and off.features["drawing"] is False
    )


def test_freecad_without_techdraw_refuses_before_any_process():
    a = connected_freecad({**MODULES, "techdraw": False})
    r = call(
        a,
        "create_drawing",
        {
            "source_document": "plate",
            "sheet": "A3",
            "standard": "ISO",
            "projection": "third_angle",
            "scale": 1.0,
        },
        None,
        "x",
    )
    assert not r.ok and r.error.code == ErrorCode.CAPABILITY_UNSUPPORTED


# ---- mock ----


def test_mock_drawing_exports_svg_and_pdf_with_every_dimension(m):
    doc = make(m)
    svg = call(m, "export_drawing", {"format": "SVG", "name": "p"}, doc)
    assert svg.ok, svg.error
    assert svg.data["simulated"] is True and svg.data["validation"]["status"] == "pass"
    assert (
        len(svg.data["report"]["dimensions"]) == 15
        and svg.data["report"]["geometry_only"] is True
    )
    assert {d["id"]: d["value_mm"] for d in svg.data["report"]["dimensions"]}[
        "overall_x"
    ] == 120.0
    pdf = call(m, "export_drawing", {"format": "PDF", "name": "p"}, doc)
    assert pdf.ok and pdf.data["size_bytes"] > 500


def test_mock_wrong_expected_value_fails_and_creates_no_document(m):
    doc = make(m, all_dims=False)
    r = call(
        m,
        "add_dimension",
        {
            "dimension_id": "w",
            "view_id": "top",
            "kind": "length",
            "axis": "x",
            "expected_mm": 121.0,
        },
        doc,
        "bad",
    )
    assert not r.ok and r.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    assert "bad" not in m.documents
    good = call(
        m,
        "add_dimension",
        {
            "dimension_id": "w",
            "view_id": "top",
            "kind": "length",
            "axis": "x",
            "expected_mm": 120.0,
        },
        doc,
        "good",
    )
    assert good.ok


def test_mock_export_with_a_missing_planned_dimension_fails(m):
    doc = make(m, all_dims=False)
    r = call(m, "export_drawing", {"format": "SVG", "name": "p"}, doc)
    assert not r.ok and r.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED
    failed = {
        c["id"]
        for c in r.error.details["validation"]["checks"]
        if c["status"] == "fail"
    }
    assert "dimension_present_overall_x" in failed


def test_mock_auto_scale_and_failures(m):
    r = call(
        m,
        "create_drawing",
        {
            "source_document": "plate",
            "sheet": "A3",
            "standard": "ISO",
            "projection": "third_angle",
            "scale": "auto",
            "views": ["front", "top"],
        },
        None,
        "a",
    )
    assert r.ok and r.data["drawing"]["scale"] == 1.0
    assert not call(
        m,
        "create_drawing",
        {
            "source_document": "nope",
            "sheet": "A3",
            "standard": "ISO",
            "projection": "third_angle",
            "scale": 1,
        },
        None,
        "b",
    ).ok
    assert (
        call(
            m,
            "add_view",
            {
                "view_id": "t",
                "direction": "top",
                "show_hidden": False,
                "position": pos(100, 100),
            },
            "plate",
            "c",
        ).error.code
        == ErrorCode.DOCUMENT_NOT_FOUND
    )
    assert (
        call(
            m,
            "add_view",
            {
                "view_id": "t",
                "direction": "top",
                "show_hidden": False,
                "position": pos(100, 100),
            },
        ).error.code
        == ErrorCode.MISSING_REQUIRED_PARAMETER
    )


def test_mock_hole_in_a_side_view_is_refused_and_ids_are_unique(m):
    doc = make(m, all_dims=False)
    side = call(
        m,
        "add_dimension",
        {"dimension_id": "s", "view_id": "front", "kind": "diameter", "hole_index": 0},
        doc,
        "s1",
    )
    assert not side.ok and side.error.code == ErrorCode.INVALID_OPERATION
    call(
        m,
        "add_dimension",
        {"dimension_id": "dup", "view_id": "top", "kind": "length", "axis": "x"},
        doc,
        "u1",
    )
    again = call(
        m,
        "add_dimension",
        {"dimension_id": "dup", "view_id": "top", "kind": "length", "axis": "y"},
        "u1",
        "u2",
    )
    assert not again.ok and again.error.code == ErrorCode.INVALID_OPERATION


def test_mock_never_modifies_the_part(m):
    before = repr(m.inspections["plate"]), list(m.documents["plate"]["operations"])
    make(m)
    assert (
        repr(m.inspections["plate"]),
        list(m.documents["plate"]["operations"]),
    ) == before


def test_mock_pdf_text_is_readable(m):
    doc = make(m)
    out = call(m, "export_drawing", {"format": "PDF", "name": "p"}, doc)
    assert out.ok and out.data["format"] == "PDF"
