"""F38: who owns a parameter of a revolve, a groove, a datum plane or a length up to a face (C18). No FreeCAD."""

from __future__ import annotations

import pytest

from common.errors import CADError
from engineering.change_intelligence.graph import (
    addressable_parameters,
    affected_by,
    owner_of,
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
