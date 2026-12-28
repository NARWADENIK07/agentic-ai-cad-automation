"""Parameter schemas for ``create_datum_plane``, ``add_revolve`` and ``add_groove`` (F38, D-091).

Lengths are C3 quantities on input and mm after validation, angles are degrees. Nothing here
has a default for a dimension or an angle: a missing value is an error, never a guess.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from cad_engine.schemas.sketch import (
    FaceSelector,
    Ident,
    Length,
    PlaneName,
    _angle_deg,
)

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
TurnAngle = Annotated[float, BeforeValidator(_angle_deg), Field(gt=0, le=360)]
TiltAngle = Annotated[float, BeforeValidator(_angle_deg), Field(gt=-180, le=180)]


class Tilt(BaseModel):
    """One right-handed turn about the local ``x`` or ``y`` axis of the shifted plane."""

    model_config = _STRICT
    axis: Literal["x", "y"]
    angle: TiltAngle


class CreateDatumPlaneParams(BaseModel):
    """``create_datum_plane``: first shifted by ``offset`` (mm), then turned by ``tilt``.

    From ``plane`` (an origin plane or another datum plane) ``offset`` goes along that plane's
    normal. From a face (``on``) it goes out of the part, and the plane has the frame of the
    parallel origin plane, as a sketch on that face has.
    """

    model_config = _STRICT
    feature_id: Ident
    plane: PlaneName | None = None
    on: FaceSelector | None = None
    offset: Length
    tilt: Tilt | None = None

    @model_validator(mode="after")
    def _one_base(self) -> CreateDatumPlaneParams:
        if (self.plane is None) == (self.on is None):
            raise ValueError("give exactly one of plane or on")
        return self


class _TurnBase(BaseModel):
    model_config = _STRICT
    feature_id: Ident
    sketch_id: Ident
    axis: Literal["sketch_x", "sketch_y", "construction_line"]
    angle: TurnAngle
    reversed: bool = False


class AddRevolveParams(_TurnBase):
    """``add_revolve``: turn a profile about an axis in its sketch plane and add the material.

    ``axis``: the sketch's own x or y axis, or its only construction line. The turn is
    right-handed about the axis (a line's direction is start to end); ``reversed`` flips it.
    """


class AddGrooveParams(_TurnBase):
    """``add_groove``: as ``add_revolve``, but the turned profile is cut from the solid."""


TURNED_PARAMS: dict[str, type[BaseModel]] = {
    "create_datum_plane": CreateDatumPlaneParams,
    "add_revolve": AddRevolveParams,
    "add_groove": AddGrooveParams,
}
