
from pydantic import BaseModel, ConfigDict, Field, model_validator

from typing import Literal, Annotated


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



# ==========================================
# SKETCH GEOMETRY SCHEMAS
# ==========================================

class LineGeometry(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    type: Literal["line"]

    start_x: float = Field(ge=-100000, le=100000)
    start_y: float = Field(ge=-100000, le=100000)

    end_x: float = Field(ge=-100000, le=100000)
    end_y: float = Field(ge=-100000, le=100000)

    @model_validator(mode="after")
    def validate_line(self):
        if self.start_x == self.end_x and self.start_y == self.end_y:
            raise ValueError("Line start and end points cannot be identical.")
        return self


class CircleGeometry(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    type: Literal["circle"]

    center_x: float = Field(ge=-100000, le=100000)
    center_y: float = Field(ge=-100000, le=100000)

    radius: float = Field(gt=0, le=100000)


class RectangleGeometry(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    type: Literal["rectangle"]

    x: float = Field(ge=-100000, le=100000)
    y: float = Field(ge=-100000, le=100000)

    width: float = Field(gt=0, le=100000)
    height: float = Field(gt=0, le=100000)



# ==========================================
# SKETCH CONSTRAINT SCHEMAS
# ==========================================

class HorizontalConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["horizontal"]
    geometry_index: int = Field(ge=0, le=3999)


class VerticalConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["vertical"]
    geometry_index: int = Field(ge=0, le=3999)


class CoincidentConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["coincident"]

    geometry_index_1: int = Field(ge=0, le=3999)
    point_index_1: Literal[1, 2]

    geometry_index_2: int = Field(ge=0, le=3999)
    point_index_2: Literal[1, 2]


class DistanceConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["distance"]
    geometry_index: int = Field(ge=0, le=3999)
    value: float = Field(gt=0, le=100000)


class DistanceXConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["distance_x"]
    geometry_index: int = Field(ge=0, le=3999)
    point_index: Literal[1, 2]
    value: float = Field(ge=-100000, le=100000)


class DistanceYConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["distance_y"]
    geometry_index: int = Field(ge=0, le=3999)
    point_index: Literal[1, 2]
    value: float = Field(ge=-100000, le=100000)


SketchConstraint = Annotated[
    HorizontalConstraint
    | VerticalConstraint
    | CoincidentConstraint
    | DistanceConstraint
    | DistanceXConstraint
    | DistanceYConstraint,
    Field(discriminator="type"),
]



# ==========================================
# SKETCH OPERATION SCHEMA
# ==========================================


class SketchParameters(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    name: str = Field(
        default="MySketch",
        min_length=1,
        max_length=100,
    )

    plane: Literal["XY", "XZ", "YZ"] = "XY"

    geometries: list[
        LineGeometry | CircleGeometry | RectangleGeometry
    ] = Field(
        min_length=1,
        max_length=1000,
    )

    constraints: list[SketchConstraint] = Field(
        default_factory=list,
        max_length=1000,
    )



class CreateSketchOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["create_sketch"]

    parameters: SketchParameters
