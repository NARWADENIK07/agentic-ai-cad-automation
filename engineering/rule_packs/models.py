"""Rule pack format, version 1. Every model refuses unknown keys. Lengths are C3 quantities (unit required) or a factor."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from common.units import Quantity

CHECKS = (
    "min_hole_edge_distance",
    "min_hole_spacing",
    "hole_diameter_range",
    "thickness_range",
    "bbox_max",
    "hole_count_max",
)
NOTE = "Configured checks from the rule pack(s) named here. Not a compliance result."


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FactorLimit(_Strict):
    """A limit that scales with the measured hole diameter (for example 1.5 times the diameter)."""

    factor_of_hole_diameter: float = Field(gt=0, le=1000)


def _positive(q: Quantity) -> Quantity:
    if q.to_mm() <= 0:
        raise ValueError("limits must be greater than zero")
    return q


class PackHeader(_Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_]{0,59}$")
    version: int = Field(ge=1, le=10_000)
    title: str = Field(min_length=1, max_length=200)
    owner_note: str = Field(default="", max_length=500)


class Citation(_Strict):
    """Where the owners say this limit comes from. Free text, shown as written, never checked or searched."""

    document: str = Field(default="", max_length=200)
    locator: str = Field(default="", max_length=200)


class AppliesTo(_Strict):
    intent: str | None = Field(default=None, max_length=80)


class _RuleBase(_Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_]{0,59}$")
    title: str = Field(min_length=1, max_length=200)
    severity: Literal["fail", "warn"] = "warn"
    applies_to: AppliesTo = AppliesTo()
    citation: Citation = Citation()


class MinParams(_Strict):
    min: Quantity | FactorLimit

    @field_validator("min")
    @classmethod
    def _check(cls, v: Quantity | FactorLimit) -> Quantity | FactorLimit:
        return _positive(v) if isinstance(v, Quantity) else v


class RangeParams(_Strict):
    min: Quantity | None = None
    max: Quantity | None = None

    @model_validator(mode="after")
    def _one_side(self) -> RangeParams:
        if self.min is None and self.max is None:
            raise ValueError("a range needs min, max or both")
        lo, hi = (
            (self.min.to_mm() if self.min else None),
            (self.max.to_mm() if self.max else None),
        )
        if (lo is not None and lo <= 0) or (hi is not None and hi <= 0):
            raise ValueError("limits must be greater than zero")
        if lo is not None and hi is not None and lo > hi:
            raise ValueError("min is larger than max")
        return self


class BBoxParams(_Strict):
    x: Quantity | None = None
    y: Quantity | None = None
    z: Quantity | None = None

    @model_validator(mode="after")
    def _some(self) -> BBoxParams:
        given = [q for q in (self.x, self.y, self.z) if q is not None]
        if not given:
            raise ValueError("bbox_max needs at least one of x, y, z")
        for q in given:
            _positive(q)
        return self


class CountParams(_Strict):
    max: int = Field(ge=0, le=100_000)


class EdgeRule(_RuleBase):
    check: Literal["min_hole_edge_distance"]
    params: MinParams


class SpacingRule(_RuleBase):
    check: Literal["min_hole_spacing"]
    params: MinParams


class DiameterRule(_RuleBase):
    check: Literal["hole_diameter_range"]
    params: RangeParams


class ThicknessRule(_RuleBase):
    check: Literal["thickness_range"]
    params: RangeParams


class BBoxRule(_RuleBase):
    check: Literal["bbox_max"]
    params: BBoxParams


class CountRule(_RuleBase):
    check: Literal["hole_count_max"]
    params: CountParams


Rule = Annotated[
    EdgeRule | SpacingRule | DiameterRule | ThicknessRule | BBoxRule | CountRule,
    Field(discriminator="check"),
]


class RulePack(_Strict):
    pack: PackHeader
    rules: list[Rule] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _unique_ids(self) -> RulePack:
        ids = [r.id for r in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("rule ids must be unique inside a pack")
        return self
