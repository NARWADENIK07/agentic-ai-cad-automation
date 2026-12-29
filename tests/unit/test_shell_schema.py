"""The shell: request, stored rule, plan text, CAD-IR and messages (F38, D-095). No FreeCAD."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from agent_core.planning.plan import describe
from cad_adapters.onshape.adapter import _OPERATIONS
from cad_engine.executor.primitives import validate_params
from cad_engine.runtime import freecad_runtime as rt
from cad_engine.schemas.features import normalize_params
from cad_ir import parse_cad_ir
from cad_ir.translators.to_operations import build_report, translate_to_operations
from common.errors import CADError, ErrorCode
from engineering.change_intelligence.graph import owner_of
from tests.unit.test_cad_ir_03 import flange

TOP = {"normal": "+Z", "at": "max"}
NAME = "n" * 64


def mm(value):
    return {"value": value, "unit": "mm"}


SHELL = {"feature_id": "case", "open_faces": [TOP], "thickness": mm(2), "direction": "inward"}  # fmt: skip


@pytest.mark.parametrize("key", ["open_faces", "thickness", "direction"])
def test_nothing_has_a_default(key) -> None:
    """Above all the direction: FreeCAD's own default grows the part."""
    params = {k: v for k, v in SHELL.items() if k != key}
    with pytest.raises(CADError) as info:
        validate_params("add_shell", params)
    assert info.value.code == ErrorCode.MISSING_REQUIRED_PARAMETER
    assert key in json.dumps(info.value.details)


@pytest.mark.parametrize(
    "over",
    [
        {"direction": "both"},
        {"direction": True},
        {"open_faces": []},
        {"open_faces": [TOP] * 7},
        {"open_faces": ["Face6"]},
        {"open_faces": [{"normal": "+Z"}]},
        {"thickness": mm(0)},
        {"thickness": mm(-2)},
        {"join": "Arc"},
    ],
)
def test_a_wrong_shell_is_refused(over) -> None:
    with pytest.raises(ValidationError):
        normalize_params("add_shell", {**SHELL, **over})


def test_the_plan_names_the_opening_the_wall_and_the_direction() -> None:
    assert describe("add_shell", SHELL) == (
        "Hollow the part out to a wall of 2 mm, open at the outermost +Z face; "
        "the wall goes inward, so the outer size stays."
    )
    side = {"normal": "-X", "at": {"offset": mm(5)}}
    params = {**SHELL, "open_faces": [TOP, side], "direction": "outward"}
    assert describe("add_shell", params) == (
        "Hollow the part out to a wall of 2 mm, open at the outermost +Z face and the -X face at 5 mm; "
        "the wall goes outward, so the part grows by 2 mm on every closed side."
    )


def stored(rule) -> SimpleNamespace:
    return SimpleNamespace(Name="case", TypeId="PartDesign::Thickness", CADStudioRule=json.dumps(rule))  # fmt: skip


def test_the_stored_rule_is_checked() -> None:
    far = {"normal": "-X", "at": {"offset": -99999.123456}}
    rule = {
        "open": [far] * 6,
        "thickness": 99999.123456789,
        "direction": "outward",
    }  # the longest one fits
    assert rt._rule_of(stored(rule)) == rule
    for strange in (
        {**rule, "open": []},
        {**rule, "open": [TOP] * 7},
        {**rule, "open": TOP},
        {**rule, "open": ["Face6"]},
        {**rule, "count": 1},
        {**rule, "thickness": 0},
        {**rule, "thickness": "2"},
        {**rule, "direction": "both"},
        {"open": [TOP]},
        {"on": TOP},
        [TOP],
    ):
        with pytest.raises(rt._Failure) as info:
            rt._rule_of(stored(strange))
        assert info.value.details["reason"] == "rule_unreadable"


@pytest.mark.parametrize("found", [0, 1_000_000])
def test_the_message_after_a_change_is_complete_with_the_longest_name(
    monkeypatch, found
) -> None:
    """The text about the face plus the way out."""
    placement = rt.sys.modules[rt._one_face.__module__]  # the one that the runtime uses
    faces = [(-99999.123456, None)] * found
    monkeypatch.setattr(placement, "_planar_faces", lambda *a: faces)
    monkeypatch.setattr(placement, "_axis_vector", lambda *a: 1.0)
    rule = {"normal": "+Z", "at": {"offset": -99999.123456}}
    feature = SimpleNamespace(Name=NAME, Base=(None, ["Face6"]))
    before = SimpleNamespace(Shape=object())
    with pytest.raises(rt._Failure) as info:
        rt._choose_openings_again(None, None, before, feature, {"open": [rule]}, 0.01)
    assert len(info.value.message) <= 300
    assert info.value.message.endswith("change the size there, and add the shell again.")  # fmt: skip


def test_an_opening_without_a_stored_rule_is_never_guessed() -> None:
    feature = SimpleNamespace(Name=NAME, Base=(None, ["?Face6"]))
    with pytest.raises(rt._Failure) as info:
        rt._choose_openings_again(None, None, None, feature, None, 0.01)
    assert info.value.details["reason"] == "face_rule_missing"
    assert len(info.value.message) <= 300


# ------------------------------------------------------------- CAD-IR 0.3
def shelled(**over) -> dict:
    data = flange()
    last = data["features"][-1]["id"]
    values = {k: v for k, v in SHELL.items() if k != "feature_id"}
    data["features"].append(
        {"id": "case", "type": "shell", "depends_on": [last], "parameters": {**values, **over}}
    )  # fmt: skip
    return data


def test_cad_ir_gives_the_operation() -> None:
    operation = translate_to_operations(parse_cad_ir(shelled())).operations[-1]
    assert (operation.operation, operation.params) == ("add_shell", SHELL)


@pytest.mark.parametrize("key", ["open_faces", "thickness", "direction"])
def test_an_unknown_value_blocks_the_shell(key) -> None:
    report = build_report(parse_cad_ir(shelled(**{key: None})))
    (feature,) = [f for f in report.features if f.feature_id == "case"]
    assert feature.blocked_by == [f"field:{key}"] and not feature.operations


def test_the_thickness_can_be_changed_and_the_direction_cannot() -> None:
    values = {"thickness_mm": 2.0, "direction": "inward", "open_faces": [TOP]}
    look = {"features": [{"id": "case", "type": "shell", "parameters": values, "upstream": []}]}  # fmt: skip
    assert owner_of(look, "case", "thickness") == ("case", 2.0)
    with pytest.raises(CADError):
        owner_of(look, "case", "direction")


def test_onshape_says_that_the_studio_did_not_build_it() -> None:
    assert _OPERATIONS["add_shell"] == (
        "unsupported",
        "not implemented for Onshape in this studio",
    )
