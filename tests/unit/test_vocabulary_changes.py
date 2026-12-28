"""F38: who owns a parameter of a revolve, a groove, a datum plane or a length up to a face (C18). No FreeCAD."""

from __future__ import annotations

import pytest

from common.errors import CADError
from engineering.change_intelligence.graph import (
    addressable_parameters,
    affected_by,
    owner_of,
    parameter_names,
)


def feature(fid, kind, upstream=(), **parameters):
    return {
        "id": fid,
        "type": kind,
        "upstream": list(upstream),
        "parameters": parameters,
    }


SHAFT = {
    "features": [
        feature("profile", "sketch", dimensions={"radius": 15.0}),
        feature("body", "revolve", ["profile"], angle_deg=360.0),
        feature("plane", "datum_plane", offset_mm=15.0),
        feature("slot", "sketch", ["plane"], dimensions={"width": 6.0}),
        feature("key", "pocket", ["slot", "body"], up_to={"normal": "-Z", "at": "max"}),
        feature("ring", "groove", ["slot", "key"], angle_deg=360.0),
    ]
}


@pytest.mark.parametrize(
    "fid, parameter, owner",
    [
        ("body", "radius", ("profile", 15.0)),
        ("ring", "width", ("slot", 6.0)),
        ("plane", "offset", ("plane", 15.0)),
        ("key", "length", ("key", None)),
    ],
)
def test_the_owner_of_a_parameter(fid, parameter, owner) -> None:
    assert owner_of(SHAFT, fid, parameter) == owner


def test_an_angle_is_no_parameter_yet() -> None:
    with pytest.raises(CADError):
        owner_of(SHAFT, "body", "angle")


def test_a_length_that_a_face_gives_is_not_offered() -> None:
    offered = {(p["feature_id"], p["parameter"]) for p in addressable_parameters(SHAFT)}
    assert offered == {("profile", "radius"), ("plane", "offset"), ("slot", "width")}


def test_what_depends_on_a_datum_plane() -> None:
    assert affected_by(SHAFT, "plane") == ["plane", "slot", "key", "ring"]


FLANGE = {
    "features": [
        feature("hub_sketch", "sketch", dimensions={"diameter": 50.0, "x0": 0.0}),
        feature("hub", "boss", ["hub_sketch"], height_mm=20.0),
        feature("tap_sketch", "sketch", dimensions={"x0": 45.0}),
        feature("tap", "hole", ["tap_sketch", "hub"], drill_mm=6.8, depth_mm=12.0),
        feature("row", "linear_pattern", ["tap"], spacing_mm=20.0, count=3),
        feature("seat", "hole", ["tap_sketch", "row"], diameter_mm=6.0,
                counterbore_diameter_mm=11.0, counterbore_depth_mm=5.0),
    ]
}  # fmt: skip


@pytest.mark.parametrize(
    "fid, parameter, owner",
    [
        ("hub", "height", ("hub", 20.0)),
        ("hub", "diameter", ("hub_sketch", 50.0)),
        ("tap", "depth", ("tap", 12.0)),
        ("tap", "x0", ("tap_sketch", 45.0)),
        ("row", "spacing", ("row", 20.0)),
        ("seat", "counterbore_depth", ("seat", 5.0)),
    ],
)
def test_the_owner_in_holes_bosses_and_patterns(fid, parameter, owner) -> None:
    assert owner_of(FLANGE, fid, parameter) == owner


@pytest.mark.parametrize(
    "fid, parameter",
    [
        ("tap", "diameter"),  # given by the thread
        ("seat", "depth"),  # goes through
        ("seat", "countersink_diameter"),
        ("row", "spacing_2"),
        ("row", "count"),
    ],
)
def test_a_length_that_is_not_there_is_not_found(fid, parameter) -> None:
    with pytest.raises(CADError):
        owner_of(FLANGE, fid, parameter)
    assert parameter not in parameter_names(FLANGE)[fid]


def test_only_real_lengths_are_offered() -> None:
    offered = {(p["feature_id"], p["parameter"]) for p in addressable_parameters(FLANGE)}  # fmt: skip
    assert {("hub", "height"), ("row", "spacing"), ("seat", "diameter")} <= offered
    assert ("tap", "diameter") not in offered and ("row", "count") not in offered
