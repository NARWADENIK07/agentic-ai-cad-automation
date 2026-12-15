"""F27 macro export: deterministic text, whole vocabulary covered, never executed by the app."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from automation_engine.macro_export import render_macro, runtime_extract
from automation_engine.workflows import WORKFLOW_OPERATIONS
from common.errors import CADError, ErrorCode
from tests.unit.workflow_support import plate_workflow

VALUES = {
    "plate_length": 150,
    "plate_width": 90,
    "plate_thickness": 12,
    "hole_diameter": 8,
    "edge_offset": 12,
}
ROOT = Path(__file__).resolve().parents[2]


def test_the_same_input_gives_the_same_bytes() -> None:
    a = render_macro(plate_workflow(), VALUES, document_name="plate2")
    assert a == render_macro(plate_workflow(), VALUES, document_name="plate2")
    compile(
        a, "macro", "exec"
    )  # it is valid Python (compiled here only to check syntax; never run)


def test_the_macro_carries_the_resolved_numbers_and_its_provenance() -> None:
    text = render_macro(plate_workflow(), VALUES, document_name="plate2")
    steps = json.loads(
        ast.literal_eval(
            next(
                line
                for line in text.splitlines()
                if line.startswith("STEPS = json.loads(")
            )
            .removeprefix("STEPS = json.loads(")
            .removesuffix(")")
        )
    )
    assert steps[0]["params"]["geometry"][0]["width"] == 150.0
    assert [(p["x"], p["y"]) for p in steps[2]["params"]["positions"]] == [
        (12, 12),
        (138, 12),
        (12, 78),
        (138, 78),
    ]
    assert (
        "Workflow content hash:" in text
        and "never runs a macro" in text
        and "plate_length=150 (user)" in text
    )


@pytest.mark.parametrize("operation", WORKFLOW_OPERATIONS)
def test_every_registered_operation_has_a_macro_form(operation: str) -> None:
    code, digest = runtime_extract([operation])
    assert len(digest) == 64
    ast.parse(code)
    assert (
        "_op_create_assembly" not in code and "_op_create_drawing" not in code
    )  # only what the operations need


def test_an_operation_without_a_macro_form_is_refused() -> None:
    with pytest.raises(CADError) as exc:
        runtime_extract(["export_drawing_that_does_not_exist"])
    assert exc.value.code is ErrorCode.EXPORT_UNSUPPORTED


def test_missing_values_and_bad_names_are_refused() -> None:
    with pytest.raises(CADError) as exc:
        render_macro(plate_workflow(), {"plate_length": 100}, document_name="p")
    assert exc.value.code is ErrorCode.MISSING_REQUIRED_PARAMETER
    with pytest.raises(CADError):
        render_macro(plate_workflow(), VALUES, document_name="../evil")


def test_the_app_never_runs_a_macro_or_dynamic_code() -> None:
    """No exec, eval or compile call and no process launch anywhere in the automation package."""
    banned = {"exec", "eval", "compile", "__import__"}
    for path in (ROOT / "automation_engine").rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in banned, f"{path.name}: {node.func.id}"
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] + [
                    getattr(node, "module", None) or ""
                ]
                assert not any(
                    n.split(".")[0] in {"subprocess", "runpy", "importlib"}
                    for n in names
                ), path.name
