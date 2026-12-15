"""Units and quantities (CONTRACTS C3).

Canonical internal units: length mm, angle deg. A quantity always carries its
unit; a missing unit is an error, never a default. Unknown units are rejected.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, field_validator

from common.errors import CADError, ErrorCode

# Multiplier from each accepted length unit to millimetres.
LENGTH_TO_MM: Final[dict[str, float]] = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
    "ft": 304.8,
}

# Multiplier from each accepted angle unit to degrees.
ANGLE_TO_DEG: Final[dict[str, float]] = {
    "deg": 1.0,
    "rad": 180.0 / math.pi,
}

ACCEPTED_UNITS: Final[frozenset[str]] = frozenset(LENGTH_TO_MM) | frozenset(
    ANGLE_TO_DEG
)


def _check_finite(value: float) -> float:
    if not math.isfinite(value):
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "A quantity must be a finite number.",
        )
    return value


class Quantity(BaseModel):
    """A number with an explicit unit, ``{"value": number, "unit": "mm"}``.

    ``unit`` has no default: constructing a Quantity without one raises
    ``pydantic.ValidationError``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: float
    unit: str

    @field_validator("value", mode="before")
    @classmethod
    def _value_is_a_number(cls, value: Any) -> Any:
        """F30-09: ``true`` is not 1 and ``"10"`` is not 10. A quantity is a JSON number (rule 5: never invent a value)."""
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError("value must be a number")
        return value

    @field_validator("value")
    @classmethod
    def _value_is_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("value must be finite")
        return value

    @field_validator("unit")
    @classmethod
    def _unit_is_accepted(cls, unit: str) -> str:
        if unit not in ACCEPTED_UNITS:
            raise ValueError(f"unit {unit!r} is not accepted")
        return unit

    def to_mm(self, *, allow_negative: bool = True) -> float:
        """Return the length in millimetres.

        Args:
            allow_negative: When False, a negative length raises
                ``INVALID_PARAMETERS``. Coordinates may be negative; sizes may not.

        Raises:
            CADError: ``INVALID_PARAMETERS`` if the unit is not a length unit or
                the value is negative while ``allow_negative`` is False.
        """
        if self.unit not in LENGTH_TO_MM:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                f"Expected a length unit, got {self.unit!r}.",
            )
        if not allow_negative and self.value < 0:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "A length must not be negative.",
            )
        return _check_finite(self.value * LENGTH_TO_MM[self.unit])

    def to_deg(self) -> float:
        """Return the angle in degrees.

        Raises:
            CADError: ``INVALID_PARAMETERS`` if the unit is not an angle unit.
        """
        if self.unit not in ANGLE_TO_DEG:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                f"Expected an angle unit, got {self.unit!r}.",
            )
        return _check_finite(self.value * ANGLE_TO_DEG[self.unit])


def parse_quantity(raw: Any, *, name: str = "value") -> Quantity:
    """Parse a raw ``{"value", "unit"}`` mapping or a Quantity into a Quantity.

    Raises:
        CADError: ``MISSING_REQUIRED_PARAMETER`` when ``unit`` is absent (or a
            bare number is given), ``INVALID_PARAMETERS`` for any other problem.
    """
    if isinstance(raw, Quantity):
        return raw
    if isinstance(raw, Mapping):
        if "unit" not in raw or raw["unit"] is None:
            raise CADError(
                ErrorCode.MISSING_REQUIRED_PARAMETER,
                f"{name} needs an explicit unit.",
                details={"parameter": name},
            )
        try:
            return Quantity.model_validate(dict(raw))
        except ValueError as exc:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                f"{name} is not a valid quantity.",
                details={"parameter": name, "reason": str(exc).splitlines()[0]},
            ) from exc
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        raise CADError(
            ErrorCode.MISSING_REQUIRED_PARAMETER,
            f"{name} needs an explicit unit.",
            details={"parameter": name},
        )
    raise CADError(
        ErrorCode.INVALID_PARAMETERS,
        f"{name} is not a valid quantity.",
        details={"parameter": name},
    )
