
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BoxParameters(BaseModel):
    """Dimensions required to create a rectangular solid."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    length: float = Field(
        gt=0,
        le=100_000,
        allow_inf_nan=False,
        description="Box length in millimetres",
    )

    width: float = Field(
        gt=0,
        le=100_000,
        allow_inf_nan=False,
        description="Box width in millimetres",
    )

    height: float = Field(
        gt=0,
        le=100_000,
        allow_inf_nan=False,
        description="Box height in millimetres",
    )


class CreateBoxOperation(BaseModel):
    """Validated request to create a box in FreeCAD."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    operation: Literal["create_box"]
    parameters: BoxParameters



from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CylinderParameters(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    radius: float = Field(gt=0, le=100000)
    height: float = Field(gt=0, le=100000)


class CreateCylinderOperation(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    operation: Literal["create_cylinder"]
    parameters: CylinderParameters


class SphereParameters(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    radius: float = Field(gt=0, le=100000)


class CreateSphereOperation(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    operation: Literal["create_sphere"]
    parameters: SphereParameters



class ConeParameters(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    base_radius: float = Field(gt=0, le=100000)
    height: float = Field(gt=0, le=100000)


class CreateConeOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["create_cone"]
    parameters: ConeParameters
