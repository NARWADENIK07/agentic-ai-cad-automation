"""Parameter schemas for the patterns, the mirror and ``add_boss`` (F38, D-092).

Lengths are C3 quantities on input and mm after validation, angles are degrees. Counts include the original.
Nothing here has a default for a dimension, a count or an angle: a missing value is an error, never a guess.
"""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from cad_engine.schemas.sketch import (
    FaceSelector,
    Ident,
    PlaneName,
    Point2D,
    PositiveLength,
)
from cad_engine.schemas.turned import TurnAngle

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
MAX_COPIES = 200
MAX_BOSSES = 500
Axis = Literal["X", "Y", "Z"]
Count = Annotated[int, Field(ge=2, le=MAX_COPIES)]
# A boss is a sketch named ``<id>_sketch`` plus a pad named ``<id>``.
BossIdent = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,55}$")]


class _RepeatBase(BaseModel):
    """``features``: pads, pockets, holes, bosses, revolves or grooves of the part. All of them are repeated together.

    Every copy must lie in the part with its full volume (a cut) or stand free on it (added material), and no two
    may overlap. The CAD process calculates each copy itself; a copy that breaks the rule refuses the operation.
    """

    model_config = _STRICT
    feature_id: Ident
    features: list[Ident] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _once(self) -> _RepeatBase:
        if len(set(self.features)) != len(self.features):
            raise ValueError("a feature is listed twice")
        return self


class PatternDirection(BaseModel):
    """``count`` places (the original is the first), ``spacing`` mm apart, along a global axis."""

    model_config = _STRICT
    axis: Axis
    spacing: PositiveLength
    count: Count
    reversed: bool = False


class AddLinearPatternParams(_RepeatBase):
    """``add_linear_pattern``: one direction, or two that make a grid."""

    directions: list[PatternDirection] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def _grid(self) -> AddLinearPatternParams:
        if len({d.axis for d in self.directions}) != len(self.directions):
            raise ValueError("the two directions need different axes")
        if math.prod(d.count for d in self.directions) > MAX_COPIES:
            raise ValueError(f"a pattern may not exceed {MAX_COPIES} places")
        return self


class AddPolarPatternParams(_RepeatBase):
    """``add_polar_pattern``: ``count`` places over ``angle`` about a line, right-handed.

    360 degrees gives even steps of ``angle / count``. A smaller angle runs from the original to the last copy:
    steps of ``angle / (count - 1)``. The line is a global axis through the origin (``axis``) or the axis of a
    revolve or groove (``axis_of``).
    """

    axis: Axis | None = None
    axis_of: Ident | None = None
    angle: TurnAngle
    count: Count
    reversed: bool = False

    @model_validator(mode="after")
    def _one_axis(self) -> AddPolarPatternParams:
        if (self.axis is None) == (self.axis_of is None):
            raise ValueError("give exactly one of axis or axis_of")
        return self


class AddMirrorParams(_RepeatBase):
    """``add_mirror``: one copy on the other side of an origin plane or a datum plane."""

    plane: PlaneName


class AddBossParams(BaseModel):
    """``add_boss``: round bosses of one diameter and height that stand on a face of the part.

    ``positions`` are in the frame of a sketch on that face (as in ``add_hole``). The foot of each boss must lie
    wholly on the face.
    """

    model_config = _STRICT
    feature_id: BossIdent
    on: FaceSelector
    diameter: PositiveLength
    height: PositiveLength
    positions: list[Point2D] = Field(min_length=1, max_length=MAX_BOSSES)

    @model_validator(mode="after")
    def _apart(self) -> AddBossParams:
        pts = self.positions
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                gap = math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y)
                if gap < self.diameter:
                    raise ValueError(
                        f"bosses {i} and {j} overlap (centres closer than one diameter)"
                    )
        return self


PATTERN_PARAMS: dict[str, type[BaseModel]] = {
    "add_linear_pattern": AddLinearPatternParams,
    "add_polar_pattern": AddPolarPatternParams,
    "add_mirror": AddMirrorParams,
    "add_boss": AddBossParams,
}
