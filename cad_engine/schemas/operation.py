
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


# ==========================================
# BOX OPERATION
# ==========================================

class BoxParameters(BaseModel):
    """Dimensions required to create a rectangular solid."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    length: float = Field(gt=0, le=100_000)
    width: float = Field(gt=0, le=100_000)
    height: float = Field(gt=0, le=100_000)


class CreateBoxOperation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["create_box"]
    parameters: BoxParameters


# ==========================================
# CYLINDER OPERATION
# ==========================================

class CylinderParameters(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    radius: float = Field(gt=0, le=100_000)
    height: float = Field(gt=0, le=100_000)


class CreateCylinderOperation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["create_cylinder"]
    parameters: CylinderParameters


# ==========================================
# SPHERE OPERATION
# ==========================================

class SphereParameters(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    radius: float = Field(gt=0, le=100_000)


class CreateSphereOperation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["create_sphere"]
    parameters: SphereParameters


# ==========================================
# CONE OPERATION
# ==========================================

class ConeParameters(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    base_radius: float = Field(gt=0, le=100_000)
    height: float = Field(gt=0, le=100_000)


class CreateConeOperation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["create_cone"]
    parameters: ConeParameters


# ==========================================
# SKETCH GEOMETRY SCHEMAS
# ==========================================

class LineGeometry(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    type: Literal["line"]

    start_x: float = Field(ge=-100_000, le=100_000)
    start_y: float = Field(ge=-100_000, le=100_000)

    end_x: float = Field(ge=-100_000, le=100_000)
    end_y: float = Field(ge=-100_000, le=100_000)

    @model_validator(mode="after")
    def validate_line(self):
        if (
            self.start_x == self.end_x
            and self.start_y == self.end_y
        ):
            raise ValueError(
                "Line start and end points cannot be identical."
            )
        return self


class CircleGeometry(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    type: Literal["circle"]

    center_x: float = Field(ge=-100_000, le=100_000)
    center_y: float = Field(ge=-100_000, le=100_000)

    radius: float = Field(gt=0, le=100_000)


class RectangleGeometry(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    type: Literal["rectangle"]

    x: float = Field(ge=-100_000, le=100_000)
    y: float = Field(ge=-100_000, le=100_000)

    width: float = Field(gt=0, le=100_000)
    height: float = Field(gt=0, le=100_000)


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
    value: float = Field(gt=0, le=100_000)


class DistanceXConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["distance_x"]
    geometry_index: int = Field(ge=0, le=3999)
    point_index: Literal[1, 2]
    value: float = Field(ge=-100_000, le=100_000)


class DistanceYConstraint(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    type: Literal["distance_y"]
    geometry_index: int = Field(ge=0, le=3999)
    point_index: Literal[1, 2]
    value: float = Field(ge=-100_000, le=100_000)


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
# SKETCH OPERATION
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


# ==========================================
# PAD OPERATION
# ==========================================

class PadParameters(BaseModel):
    """Parameters required to extrude a rectangular sketch."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    name: str = Field(
        default="RectangularPad",
        min_length=1,
        max_length=100,
    )

    plane: Literal["XY", "XZ", "YZ"] = "XY"

    # First Pad version supports one rectangular profile.
    geometries: list[RectangleGeometry] = Field(
        min_length=1,
        max_length=1,
    )

    constraints: list[SketchConstraint] = Field(
        default_factory=list,
        max_length=1000,
    )

    length: float = Field(
        gt=0,
        le=100_000,
        description="Pad extrusion length in millimetres",
    )

    reversed: bool = False


class CreatePadOperation(BaseModel):
    """Validated request to create a parametric Pad in FreeCAD."""

    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["create_pad"]
    parameters: PadParameters



# ==========================================
# POCKET OPERATION
# ==========================================

class PocketParameters(BaseModel):
    """Parameters required to cut a rectangular pocket into a Pad."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    name: str = Field(
        default="RectangularPocket",
        min_length=1,
        max_length=100,
    )

    # Base solid dimensions
    base_width: float = Field(
        gt=0,
        le=100_000,
        description="Base rectangle width in millimetres",
    )

    base_height: float = Field(
        gt=0,
        le=100_000,
        description="Base rectangle height in millimetres",
    )

    base_pad_length: float = Field(
        gt=0,
        le=100_000,
        description="Base Pad extrusion length in millimetres",
    )

    # Pocket profile position on the top face
    pocket_x: float = Field(
        ge=0,
        le=100_000,
    )

    pocket_y: float = Field(
        ge=0,
        le=100_000,
    )

    pocket_width: float = Field(
        gt=0,
        le=100_000,
    )

    pocket_height: float = Field(
        gt=0,
        le=100_000,
    )

    pocket_depth: float = Field(
        gt=0,
        le=100_000,
        description="Pocket cutting depth in millimetres",
    )

    @model_validator(mode="after")
    def validate_pocket_dimensions(self):
        if self.pocket_x + self.pocket_width > self.base_width:
            raise ValueError(
                "Pocket profile exceeds the base width."
            )

        if self.pocket_y + self.pocket_height > self.base_height:
            raise ValueError(
                "Pocket profile exceeds the base height."
            )

        if self.pocket_depth > self.base_pad_length:
            raise ValueError(
                "Pocket depth cannot exceed the base Pad length."
            )

        return self


class CreatePocketOperation(BaseModel):
    """Validated request to create a parametric Pocket in FreeCAD."""

    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["create_pocket"]
    parameters: PocketParameters



class AppendPadOperation(BaseModel):
    """Validated request to append a Pad to an existing FreeCAD document."""

    model_config = ConfigDict(extra="forbid", strict=True)

    operation: Literal["append_pad"]
    parameters: PadParameters

    @model_validator(mode="after")
    def validate_append_pad(self):
        if self.parameters.plane != "XY":
            raise ValueError(
                "Append Pad currently supports only the XY plane."
            )

        return self
