"""CAD-IR 0.3 (F38, D-091): routing, planes, nulls and translation. 0.1 and 0.2 do not change."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from cad_ir import CADIR, PartIR, dumps, loads, parse_cad_ir
from cad_ir.models.feature_types import FEATURE_SPECS_03
from cad_ir.serialization import schema
from cad_ir.translators.to_operations import build_report, translate_to_operations
from common.errors import CADError, ErrorCode

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir"
TOP = {"normal": "+Z", "at": "max"}


def shaft() -> dict:
    return json.loads((FIX / "shaft_with_keyway.json").read_text())


def flange() -> dict:
    return json.loads((FIX / "flange.json").read_text())


def feature(data: dict, fid: str) -> dict:
    return next(f for f in data["features"] if f["id"] == fid)


def code_of(call, *args) -> CADError:
    with pytest.raises(CADError) as info:
        call(*args)
    return info.value


def test_the_version_picks_the_model_and_the_round_trip_is_stable() -> None:
    ir = parse_cad_ir(shaft())
    assert type(ir) is PartIR and isinstance(ir, CADIR)
    assert dumps(loads(dumps(ir))) == dumps(ir)
    plate = json.loads((FIX / "mounting_plate.json").read_text())
    assert type(parse_cad_ir(plate)) is CADIR


def test_the_committed_schemas_are_current() -> None:
    assert schema.PART_SCHEMA_PATH_03.read_text(encoding="utf-8") == schema.render_part_03()  # fmt: skip
    assert schema.SCHEMA_PATH.read_text(encoding="utf-8") == schema.render()


def test_the_shaft_gives_the_golden_operations() -> None:
    report = translate_to_operations(parse_cad_ir(shaft()))
    golden = json.loads((FIX / "shaft_with_keyway.operations.json").read_text())
    assert report.model_dump(mode="json") == golden
    assert [o.operation for o in report.operations] == [
        "create_sketch",
        "add_revolve",
        "create_datum_plane",
        "create_sketch",
        "add_pocket",
    ]


def test_the_flange_gives_the_golden_operations() -> None:
    report = translate_to_operations(parse_cad_ir(flange()))
    golden = json.loads((FIX / "flange.operations.json").read_text())
    assert report.model_dump(mode="json") == golden
    assert [o.operation for o in report.operations][2:] == [
        "add_boss",
        "add_hole",
        "add_hole",
        "add_polar_pattern",
    ]


@pytest.mark.parametrize(
    "fid, change",
    [
        ("hub", {"height": None}),
        ("bore", {"counterbore": None}),  # given but unknown is not the same as absent
        ("bore", {"counterbore": {"diameter": None, "depth": {"value": 5, "unit": "mm"}}}),
        ("bolt_hole", {"thread": None}),
        ("bolt_hole", {"thread": {"size": None}}),
        ("bolt_hole", {"thread": {"size": "M8", "depth": None}}),
        ("bolt_circle", {"count": None}),
        ("bolt_circle", {"axis": None}),
        ("bolt_circle", {"features": None}),
    ],
)  # fmt: skip
def test_an_unknown_value_of_the_flange_stays_unknown(fid, change) -> None:
    data = flange()
    feature(data, fid)["parameters"].update(change)
    error = code_of(translate_to_operations, parse_cad_ir(data))
    assert error.code is ErrorCode.CLARIFICATION_REQUIRED
    assert fid in error.details["missing"]


OPTIONAL_03 = [
    (kind, key)
    for kind, spec in FEATURE_SPECS_03.items()
    for key in sorted(spec.optional)
]


@pytest.mark.parametrize("kind, key", OPTIONAL_03)
def test_every_optional_value_given_as_unknown_blocks_and_asks(kind, key) -> None:
    """Unknown is null in CAD-IR. Session 1 read it as "not given" and built the part without the value."""
    data = next((d for d in (flange(), shaft()) if any(f["type"] == kind for f in d["features"])), None)  # fmt: skip
    if (
        data is None
    ):  # no reference part has this type: add one feature of which nothing is known
        data, spec = flange(), FEATURE_SPECS_03[kind]
        profile = ["disc_sketch"] if kind == "groove" else []
        unknown = {k: None for k in (*spec.required, *(g[0] for g in spec.one_of))}
        data["features"].append({
            "id": "extra", "type": kind, "inputs": profile, "parameters": unknown,
            "depends_on": ["bolt_circle", *profile], "coordinate_system": "cs_flange",
        })  # fmt: skip
    found = next(f for f in data["features"] if f["type"] == kind)
    found["parameters"][key] = None
    ir = parse_cad_ir(data)
    assert next(f for f in ir.features if f.id == found["id"]).status == "blocked_missing_parameters"  # fmt: skip
    error = code_of(translate_to_operations, ir)
    assert error.code is ErrorCode.CLARIFICATION_REQUIRED
    assert f"field:{key}" in error.details["missing"][found["id"]]


def test_a_count_without_a_value_asks_for_it() -> None:
    data = flange()
    count = next(p for p in data["parameters"] if p["id"] == "bolt_count")
    count.update(value=None, confirmed=False)
    error = code_of(translate_to_operations, parse_cad_ir(data))
    assert error.details["missing"]["bolt_circle"] == ["param:bolt_count"]


def test_a_pattern_depends_on_what_it_repeats() -> None:
    data = flange()
    feature(data, "bolt_circle")["parameters"]["features"] = ["bolt_hole", "hub"]
    error = code_of(parse_cad_ir, data)
    assert error.code is ErrorCode.CAD_IR_INVALID
    data = flange()
    circle = feature(data, "bolt_circle")["parameters"]
    del circle["axis"]
    circle["axis_of"] = "disc"
    assert code_of(parse_cad_ir, data).code is ErrorCode.CAD_IR_INVALID


def test_a_dimension_is_named_by_its_parameter() -> None:
    report = translate_to_operations(parse_cad_ir(shaft()))
    names = [c["name"] for c in report.operations[0].params["constraints"] if "name" in c]  # fmt: skip
    assert names == ["small_radius", "small_length", "large_length", "large_radius"]


def test_the_new_types_are_unknown_to_0_1() -> None:
    data = shaft()
    data["schema_version"] = "0.1"
    report = build_report(parse_cad_ir(data))
    assert {"shaft_profile", "shaft_body", "key_plane", "key_sketch"} <= {
        f.feature_id for f in report.unsupported
    }


@pytest.mark.parametrize(
    "fid, change",
    [
        ("shaft_body", lambda p: p.update(angle=None)),
        ("key_plane", lambda p: p.update(offset=None)),
        ("key_sketch", lambda p: p["constraints"][3].update(value=None)),
        ("shaft_profile", lambda p: p["geometry"][0]["start"].update(x=None)),
    ],
)
def test_a_null_blocks_and_asks(fid, change) -> None:
    data = shaft()
    change(feature(data, fid)["parameters"])
    ir = parse_cad_ir(data)
    assert next(f for f in ir.features if f.id == fid).status == (
        "blocked_missing_parameters"
    )
    error = code_of(translate_to_operations, ir)
    assert error.code is ErrorCode.CLARIFICATION_REQUIRED
    assert fid in error.details["missing"]


@pytest.mark.parametrize(
    "fid, change",
    [
        ("key_sketch", lambda f: f["parameters"].update(plane="no_plane")),
        ("key_sketch", lambda f: f.update(depends_on=[], inputs=[])),
        ("key_sketch", lambda f: f.update(coordinate_system=None)),
        ("key_plane", lambda f: f["parameters"].update(on=TOP)),
        ("keyway", lambda f: f["parameters"].update(up_to=TOP)),
        ("shaft_body", lambda f: f["parameters"].update(speed=3)),
    ],
)
def test_wrong_documents_are_refused(fid, change) -> None:
    data = shaft()
    change(feature(data, fid))
    assert code_of(parse_cad_ir, data).code is ErrorCode.CAD_IR_INVALID


def test_a_face_needs_the_solid_before_it() -> None:
    data = shaft()
    plane = feature(data, "key_plane")
    plane["parameters"] = {"on": TOP, "offset": {"value": 1, "unit": "mm"}}
    error = code_of(translate_to_operations, parse_cad_ir(copy.deepcopy(data)))
    assert error.code is ErrorCode.CAPABILITY_UNSUPPORTED
    assert "shaft_body" in error.details["features"][0]["notes"][0]
    plane["depends_on"] = ["shaft_body"]
    report = translate_to_operations(parse_cad_ir(data))
    assert report.operations[2].params["on"] == TOP


def test_the_first_solid_is_an_extrude_or_a_revolve() -> None:
    data = shaft()
    feature(data, "shaft_body")["type"] = "groove"
    notes = build_report(parse_cad_ir(data)).unsupported[0].notes
    assert "an extrude or a revolve" in notes[0]
    data = shaft()
    first = feature(data, "shaft_body")
    first.update(type="extrude", parameters={"up_to": TOP})
    assert "no solid yet" in build_report(parse_cad_ir(data)).unsupported[0].notes[0]


def test_a_second_solid_must_follow_the_first() -> None:
    data = shaft()
    feature(data, "keyway")["depends_on"] = ["key_sketch"]
    assert "no branching" in build_report(parse_cad_ir(data)).unsupported[0].notes[0]
