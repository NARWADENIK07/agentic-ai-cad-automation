"""F01: units and quantities (CONTRACTS C3)."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from common.errors import CADError, ErrorCode
from common.units import Quantity, parse_quantity

TOL = 1e-9


@pytest.mark.parametrize(
    ("value", "unit", "expected_mm"),
    [
        (1.0, "mm", 1.0),
        (2.0, "cm", 20.0),
        (0.5, "m", 500.0),
        (1.0, "in", 25.4),
        (1.0, "ft", 304.8),
        (120.0, "mm", 120.0),
    ],
)
def test_length_conversion_table_to_mm(
    value: float, unit: str, expected_mm: float
) -> None:
    assert math.isclose(
        Quantity(value=value, unit=unit).to_mm(), expected_mm, abs_tol=TOL
    )


@pytest.mark.parametrize(
    ("value", "unit", "expected_deg"),
    [(90.0, "deg", 90.0), (math.pi, "rad", 180.0), (math.pi / 2, "rad", 90.0)],
)
def test_angle_conversion_table_to_deg(
    value: float, unit: str, expected_deg: float
) -> None:
    assert math.isclose(
        Quantity(value=value, unit=unit).to_deg(), expected_deg, abs_tol=TOL
    )


def test_unknown_unit_is_rejected_by_model() -> None:
    with pytest.raises(ValidationError):
        Quantity(value=1.0, unit="furlong")


def test_missing_unit_is_rejected_by_model() -> None:
    with pytest.raises(ValidationError):
        Quantity(value=1.0)  # type: ignore[call-arg]


def test_missing_unit_in_mapping_raises_missing_parameter() -> None:
    with pytest.raises(CADError) as info:
        parse_quantity({"value": 10}, name="plate_length")
    assert info.value.code is ErrorCode.MISSING_REQUIRED_PARAMETER
    assert info.value.details == {"parameter": "plate_length"}


def test_bare_number_without_unit_raises_missing_parameter() -> None:
    with pytest.raises(CADError) as info:
        parse_quantity(10)
    assert info.value.code is ErrorCode.MISSING_REQUIRED_PARAMETER


def test_parse_quantity_rejects_unknown_unit_as_invalid_parameters() -> None:
    with pytest.raises(CADError) as info:
        parse_quantity({"value": 10, "unit": "parsec"})
    assert info.value.code is ErrorCode.INVALID_PARAMETERS


def test_parse_quantity_accepts_valid_mapping_and_quantity() -> None:
    assert parse_quantity({"value": 3, "unit": "cm"}).to_mm() == pytest.approx(30.0)
    existing = Quantity(value=2, unit="mm")
    assert parse_quantity(existing) is existing


def test_negative_length_rejected_when_not_allowed() -> None:
    with pytest.raises(CADError) as info:
        Quantity(value=-5, unit="mm").to_mm(allow_negative=False)
    assert info.value.code is ErrorCode.INVALID_PARAMETERS


def test_negative_coordinate_allowed_by_default() -> None:
    assert Quantity(value=-5, unit="mm").to_mm() == pytest.approx(-5.0)


def test_length_conversion_rejects_angle_unit() -> None:
    with pytest.raises(CADError) as info:
        Quantity(value=1, unit="deg").to_mm()
    assert info.value.code is ErrorCode.INVALID_PARAMETERS


def test_angle_conversion_rejects_length_unit() -> None:
    with pytest.raises(CADError) as info:
        Quantity(value=1, unit="mm").to_deg()
    assert info.value.code is ErrorCode.INVALID_PARAMETERS


def test_non_finite_value_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Quantity(value=math.inf, unit="mm")
    with pytest.raises(ValidationError):
        Quantity(value=math.nan, unit="mm")
