"""F33 stage (b): ``inspect_shape`` (D-048 addendum 2) and the drawing export formats. No FreeCAD."""

from __future__ import annotations

import ast
from typing import get_args

import pytest

from cad_engine.executor.primitives import RUNTIME_SCRIPT
from cad_engine.schemas.drawing import (
    DRAWING_EXPORT_FORMATS,
    ExportDrawingParams,
    normalize_drawing_params,
)
from common.errors import ErrorCode
from engineering.drawing_engine import plan_dimensions
from tests.unit.test_adapters import connected_freecad, mock
from tests.unit.test_drawing_adapters import MODULES, call
from tests.unit.test_drawing_engine import plate


def _mock(inspection):
    m = mock(simulated=True)
    m.documents["part"] = {"operations": ["create_box"]}
    m.inspections["part"] = inspection
    return m


def test_it_takes_no_parameters() -> None:
    assert normalize_drawing_params("inspect_shape", {}) == {}
    with pytest.raises(ValueError):
        normalize_drawing_params("inspect_shape", {"source_document": "x"})


def test_the_planner_reads_its_body_block_like_an_inspection() -> None:
    m = _mock(plate())
    out = call(m, "inspect_shape", {}, "part")
    assert out.ok, out.error
    views = ["front", "top"]
    assert (
        plan_dimensions(out.data, views).dimensions
        == plan_dimensions(plate(), views).dimensions
    )
    assert set(m.documents) == {"part"}  # read-only: no new document


@pytest.mark.parametrize(
    ("count", "code", "reason"),
    [
        (0, ErrorCode.INVALID_OPERATION, "no_solid"),
        (2, ErrorCode.INVALID_PARAMETERS, "multi_solid"),
    ],
)
def test_anything_but_one_solid_is_refused(count, code, reason) -> None:
    insp = plate()
    insp["body"] = {**insp["body"], "solid_count": count}
    out = call(_mock(insp), "inspect_shape", {}, "part")
    assert not out.ok and out.error.code == code
    assert out.error.details["reason"] == reason


def test_a_missing_source_is_refused() -> None:
    out = call(_mock(plate()), "inspect_shape", {}, "nope")
    assert out.error.code == ErrorCode.DOCUMENT_NOT_FOUND


def _called_by(function: str) -> set[str]:
    """Names of the functions that a runtime function calls directly."""
    tree = ast.parse(RUNTIME_SCRIPT.read_text(encoding="utf-8"))
    (fn,) = [
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function
    ]
    return {
        n.func.id
        for n in ast.walk(fn)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }


def test_the_runtime_has_one_hole_rule() -> None:
    """Owner condition: ``inspect_shape`` uses ``_measure_holes`` and never the F22 recognizer.

    Since D-050 it does so through ``_holes_with_sides``, which only adds ``visible_from`` (and, since D-056, through
    ``_holes_info``, which says when that was cut short). Both inspections
    and the export use that one function, so the hole list is the same everywhere.
    """
    recognizer = {"_recognize_holes", "_recognize_features", "_recognized_holes"}
    assert "_measure_holes" in _called_by("_holes_with_sides")
    assert "_holes_with_sides" in _called_by("_holes_info")
    assert not _called_by("_holes_with_sides") & recognizer
    for operation in ("_op_inspect_shape", "_op_inspect_document"):
        assert "_holes_info" in _called_by(operation)
    assert "_holes_info" in _called_by("_op_export_drawing")
    assert not _called_by("_op_inspect_shape") & recognizer


def test_both_adapters_list_the_formats_the_schema_accepts() -> None:
    accepted = get_args(ExportDrawingParams.model_fields["format"].annotation)
    assert DRAWING_EXPORT_FORMATS == accepted
    on = connected_freecad(MODULES).get_capabilities().data
    off = connected_freecad({**MODULES, "techdraw": False}).get_capabilities().data
    fake = mock(simulated=True).get_capabilities().data
    assert on.formats["drawing_export"] == list(accepted)
    assert fake.formats["drawing_export"] == list(accepted)
    assert off.formats["drawing_export"] == []
