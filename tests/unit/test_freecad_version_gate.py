"""Version gates: drawings need FreeCAD 1.1 (F31, ADR D-042), assemblies need 1.0 (F32, ADR D-044)."""

from __future__ import annotations

import pytest

from cad_adapters.freecad.adapter import build_capabilities, parse_version
from cad_engine.schemas.assembly import ASSEMBLY_OPERATIONS
from cad_engine.schemas.drawing import DRAWING_OPERATIONS

FULL = {
    "part": True,
    "sketcher": True,
    "partdesign": True,
    "assembly": True,
    "techdraw": True,
}


@pytest.mark.parametrize(
    "text,want",
    [
        ("1.1.4", (1, 1)),
        ("1.0.0", (1, 0)),
        ("0.21.2", (0, 21)),
        (" 2.0", (2, 0)),
        ("x", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_version(text, want) -> None:
    assert parse_version(text) == want


UNTOUCHED = (
    "create_box",
    "create_sketch",
    "add_pad",
    "add_hole",
    "create_fillet",
    "inspect_document",
)


@pytest.mark.parametrize("version", ["1.0.0", "1.0.2"])
def test_freecad_1_0_keeps_assemblies_but_not_drawings(version: str) -> None:
    caps = build_capabilities({"freecad_version": version, "modules": FULL})
    for name in DRAWING_OPERATIONS:
        assert caps.operations[name] == "unsupported", name
        assert version in caps.reasons[name] and "1.1" in caps.reasons[name]
    for name in (*ASSEMBLY_OPERATIONS, *UNTOUCHED):
        assert caps.operations[name] == "native", name
    assert caps.features["assembly"] is True and caps.features["drawing"] is False


def test_freecad_older_than_1_0_reports_assembly_and_drawing_unsupported() -> None:
    caps = build_capabilities({"freecad_version": "0.21.2", "modules": FULL})
    for name in (*ASSEMBLY_OPERATIONS, *DRAWING_OPERATIONS):
        assert caps.operations[name] == "unsupported", name
        assert "0.21.2" in caps.reasons[name]
    assert caps.features["assembly"] is False and caps.features["drawing"] is False
    assert caps.features["assembly_joints"] == []
    for name in UNTOUCHED:
        assert caps.operations[name] == "native", name


@pytest.mark.parametrize("version", ["1.1.0", "1.1.4", "1.2.0", "2.0.0"])
def test_freecad_1_1_and_newer_keeps_everything(version: str) -> None:
    caps = build_capabilities({"freecad_version": version, "modules": FULL})
    for name in (*ASSEMBLY_OPERATIONS, *DRAWING_OPERATIONS):
        assert caps.operations[name] == "native", name
    assert caps.features["assembly"] and caps.features["drawing"]


def test_a_version_that_does_not_parse_blocks_nothing() -> None:
    caps = build_capabilities({"freecad_version": "unknown", "modules": FULL})
    assert all(
        caps.operations[n] == "native"
        for n in (*ASSEMBLY_OPERATIONS, *DRAWING_OPERATIONS)
    )
