"""The enclosure in CAD-IR 0.3 (F38 session 3, D-096): golden operations, unknown values, a changed length. mm."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cad_ir import parse_cad_ir
from cad_ir.translators.to_operations import translate_to_operations
from common.errors import CADError, ErrorCode

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir"


def enclosure() -> dict:
    return json.loads((FIX / "enclosure.json").read_text())


def of(data: dict, fid: str) -> dict:
    return next(f for f in data["features"] if f["id"] == fid)


def asked_for(data: dict) -> dict:
    """The missing values the studio asks for; nothing is translated."""
    with pytest.raises(CADError) as info:
        translate_to_operations(parse_cad_ir(data))
    assert info.value.code is ErrorCode.CLARIFICATION_REQUIRED
    return info.value.details["missing"]


def test_the_enclosure_gives_the_golden_operations() -> None:
    report = translate_to_operations(parse_cad_ir(enclosure()))
    golden = json.loads((FIX / "enclosure.operations.json").read_text())
    assert report.model_dump(mode="json") == golden
    assert [o.operation for o in report.operations] == [
        "create_sketch",
        "add_pad",
        "create_fillet",
        "add_shell",
        "create_fillet",
        "add_boss",
        "add_hole",
    ]


@pytest.mark.parametrize(
    "fid, field",
    [
        ("corners", "radius"),
        ("case", "thickness"),
        ("case", "direction"),
        ("case", "open_faces"),
        ("foot", "radius"),
        ("bosses", "height"),
        ("screws", "diameter"),
    ],
)
def test_an_unknown_value_of_the_enclosure_stays_unknown(fid, field) -> None:
    data = enclosure()
    of(data, fid)["parameters"][field] = None
    assert fid in asked_for(data)


@pytest.mark.parametrize("name", ["length", "wall", "boss_height"])
def test_an_unknown_parameter_of_the_enclosure_stays_unknown(name) -> None:
    data = enclosure()
    entry = next(p for p in data["parameters"] if p["id"] == name)
    entry["value"] = None
    entry["confirmed"] = False
    where = {"length": "outline", "wall": "case", "boss_height": "bosses"}[name]
    assert where in asked_for(data)


def test_a_changed_length_reaches_every_operation_that_uses_it() -> None:
    data = enclosure()
    next(p for p in data["parameters"] if p["id"] == "length")["value"] = 120
    sketch = translate_to_operations(parse_cad_ir(data)).operations[0].params
    assert sketch["geometry"][0]["width"]["value"] == 120
    assert next(c for c in sketch["constraints"] if c.get("name") == "length")["value"]["value"] == 120  # fmt: skip
