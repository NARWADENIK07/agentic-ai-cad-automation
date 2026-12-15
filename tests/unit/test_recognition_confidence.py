"""Confidence thresholds of recognition v0 (F22). Pure Python, no FreeCAD."""

import math

import pytest

from cad_engine.runtime import freecad_runtime as rt


@pytest.mark.parametrize(
    ("residual", "expected"),
    [
        (0.0, "high"),
        (0.01, "high"),
        (0.0100001, "low"),
        (0.05, "low"),
        (0.1, "low"),
        (0.1000001, None),
        (5.0, None),
        (None, None),
        (math.nan, None),
    ],
)
def test_confidence_comes_only_from_the_residual(residual, expected):
    assert rt._confidence(residual) == expected


def test_limits_match_the_spec():
    assert rt.HIGH_RESIDUAL_MM == 0.01 and rt.LOW_RESIDUAL_MM == 0.1
    assert rt.AXIS_TOL_DEG >= rt.HIGH_ANGLE_DEG


def test_note_never_claims_design_intent():
    assert "not the original design" in rt.RECOGNITION_NOTE
