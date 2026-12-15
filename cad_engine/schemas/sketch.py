"""Parameter schemas for ``create_sketch``, ``add_pad`` and ``add_pocket`` (CONTRACTS C5, C13).

Every length is a C3 quantity (``{"value": 120, "unit": "mm"}``) on input and a
plain float in millimetres after validation; every angle is degrees. A bare
number is a missing unit and raises ``CADError(MISSING_REQUIRED_PARAMETER)``.
``model_dump(mode="json")`` of a validated model is exactly what the FreeCAD
runtime receives, so the runtime never converts units.

These models sit beside the legacy schemas in ``operation.py``; the legacy
``create_sketch`` / ``create_pad`` / ``create_pocket`` payloads are unchanged.

Sketch vocabulary
-----------------
Geometry (index = position in ``geometry``): ``line``, ``rectangle``,
``circle``, ``arc``. A rectangle expands to four lines (bottom, right, top,
left) with coincident, horizontal and vertical constraints built in, so it has
four degrees of freedom: x, y, width, height.

A reference is ``{"geometry": i, "part": p}``. Point parts: ``start``, ``end``,
``center`` (line/arc/circle) and ``sw``, ``se``, ``ne``, ``nw`` (rectangle).
Edge parts: ``edge`` (line/circle/arc) and ``bottom``, ``right``, ``top``,
``left`` (rectangle).

Constraints: ``coincident``, ``horizontal``, ``vertical``, ``equal``,
``distance``, ``radius``, ``diameter``, ``symmetric``, ``fix``. Dimensional
constraints (``distance``, ``radius``, ``diameter``) require ``name``, the id of
the CAD-IR parameter that drives them.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    model_validator,
)

from common.units import parse_quantity

MAX_COORD_MM = 100_000.0


def _length_mm(raw: Any, info: ValidationInfo) -> float:
    return parse_quantity(raw, name=info.field_name or "length").to_mm()


def _angle_deg(raw: Any, info: ValidationInfo) -> float:
    return parse_quantity(raw, name=info.field_name or "angle").to_deg()


# Length in mm, any sign (coordinates). Angle in degrees.
Length = Annotated[
    float, BeforeValidator(_length_mm), Field(ge=-MAX_COORD_MM, le=MAX_COORD_MM)
]
PositiveLength = Annotated[
    float, BeforeValidator(_length_mm), Field(gt=0, le=MAX_COORD_MM)
]
Angle = Annotated[float, BeforeValidator(_angle_deg), Field(ge=-3600, le=3600)]
Ident = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
PlaneName = Annotated[
    str, StringConstraints(pattern=r"^(XY|XZ|YZ|[a-z][a-z0-9_]{0,63})$")
]

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)


# --------------------------------------------------------------- geometry
class Point2D(BaseModel):
    model_config = _STRICT
    x: Length
    y: Length


class LineGeometry(BaseModel):
    model_config = _STRICT
    type: Literal["line"]
    start: Point2D
    end: Point2D

    @model_validator(mode="after")
    def _not_degenerate(self) -> LineGeometry:
        if math.hypot(self.start.x - self.end.x, self.start.y - self.end.y) < 1e-6:
            raise ValueError("line start and end are the same point")
        return self


class RectangleGeometry(BaseModel):
    model_config = _STRICT
    type: Literal["rectangle"]
    origin: Point2D
    width: PositiveLength
    height: PositiveLength


class CircleGeometry(BaseModel):
    model_config = _STRICT
    type: Literal["circle"]
    center: Point2D
    radius: PositiveLength


class ArcGeometry(BaseModel):
    """Counter-clockwise arc from ``start_angle`` to ``end_angle`` (degrees)."""

    model_config = _STRICT
    type: Literal["arc"]
    center: Point2D
    radius: PositiveLength
    start_angle: Angle
    end_angle: Angle

    @model_validator(mode="after")
    def _has_extent(self) -> ArcGeometry:
        if abs((self.end_angle - self.start_angle) % 360.0) < 1e-6:
            raise ValueError("arc start and end angles are equal; use a circle")
        return self


Geometry = Annotated[
    LineGeometry | RectangleGeometry | CircleGeometry | ArcGeometry,
    Field(discriminator="type"),
]

PART_KINDS: dict[str, dict[str, str]] = {
    "line": {"start": "point", "end": "point", "edge": "line"},
    "circle": {"center": "point", "edge": "curve"},
    "arc": {"start": "point", "end": "point", "center": "point", "edge": "curve"},
    "rectangle": {
        "sw": "point", "se": "point", "ne": "point", "nw": "point",
        "bottom": "line", "right": "line", "top": "line", "left": "line",
    },
}  # fmt: skip


class Ref(BaseModel):
    """Reference to a point or edge of one geometry item."""

    model_config = _STRICT
    geometry: int = Field(ge=0, le=999)
    part: Literal[
        "start",
        "end",
        "center",
        "edge",
        "sw",
        "se",
        "ne",
        "nw",
        "bottom",
        "right",
        "top",
        "left",
    ] = "edge"


# ------------------------------------------------------------ constraints
class CoincidentConstraint(BaseModel):
    model_config = _STRICT
    type: Literal["coincident"]
    a: Ref
    b: Ref


class OrientationConstraint(BaseModel):
    """``horizontal`` / ``vertical``: one line edge, or two points on one axis."""

    model_config = _STRICT
    type: Literal["horizontal", "vertical"]
    a: Ref
    b: Ref | None = None


class EqualConstraint(BaseModel):
    model_config = _STRICT
    type: Literal["equal"]
    a: Ref
    b: Ref


class DistanceConstraint(BaseModel):
    """Line length (``a`` an edge), point-to-point distance (``a``, ``b``) or, with
    ``axis``, the signed x or y offset from ``a`` to ``b`` (``b`` omitted: from the origin)."""

    model_config = _STRICT
    type: Literal["distance"]
    name: Ident
    value: Length
    a: Ref
    b: Ref | None = None
    axis: Literal["x", "y"] | None = None


class RadiusConstraint(BaseModel):
    model_config = _STRICT
    type: Literal["radius", "diameter"]
    name: Ident
    value: PositiveLength
    a: Ref


class SymmetricConstraint(BaseModel):
    """``a`` and ``b`` are mirror images about ``about`` (a line edge or a point)."""

    model_config = _STRICT
    type: Literal["symmetric"]
    a: Ref
    b: Ref
    about: Ref


class FixConstraint(BaseModel):
    """Pin a point at its current position, or block an edge."""

    model_config = _STRICT
    type: Literal["fix"]
    a: Ref


Constraint = Annotated[
    CoincidentConstraint
    | OrientationConstraint
    | EqualConstraint
    | DistanceConstraint
    | RadiusConstraint
    | SymmetricConstraint
    | FixConstraint,
    Field(discriminator="type"),
]


# ----------------------------------------------------------------- sketch
class CreateSketchParams(BaseModel):
    """``create_sketch``: a sketch in the document's PartDesign Body."""

    model_config = _STRICT
    sketch_id: Ident
    plane: PlaneName = "XY"
    plane_offset: Length = 0.0
    geometry: list[Geometry] = Field(min_length=1, max_length=500)
    constraints: list[Constraint] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def _check_references(self) -> CreateSketchParams:
        def kind(ref: Ref, label: str) -> str:
            if ref.geometry >= len(self.geometry):
                raise ValueError(f"{label}: geometry {ref.geometry} does not exist")
            g_type = self.geometry[ref.geometry].type
            try:
                return PART_KINDS[g_type][ref.part]
            except KeyError:
                raise ValueError(
                    f"{label}: a {g_type} has no part {ref.part!r}"
                ) from None

        def need(ref: Ref, allowed: tuple[str, ...], label: str) -> None:
            got = kind(ref, label)
            if got not in allowed:
                raise ValueError(f"{label}: expected {'/'.join(allowed)}, got {got}")

        names: set[str] = set()
        for i, c in enumerate(self.constraints):
            label = f"constraints[{i}] ({c.type})"
            if isinstance(c, CoincidentConstraint):
                need(c.a, ("point",), label)
                need(c.b, ("point",), label)
            elif isinstance(c, OrientationConstraint):
                if c.b is None:
                    need(c.a, ("line",), label)
                else:
                    need(c.a, ("point",), label)
                    need(c.b, ("point",), label)
            elif isinstance(c, EqualConstraint):
                ka, kb = kind(c.a, label), kind(c.b, label)
                if ka == "point" or kb == "point" or ka != kb:
                    raise ValueError(
                        f"{label}: both references must be line edges or both curve edges"
                    )
            elif isinstance(c, DistanceConstraint):
                if c.b is None and c.axis is None:
                    need(c.a, ("line",), label)
                    if c.value <= 0:
                        raise ValueError(f"{label}: a length must be positive")
                elif c.b is not None and c.axis is None:
                    need(c.a, ("point",), label)
                    need(c.b, ("point",), label)
                    if c.value <= 0:
                        raise ValueError(f"{label}: a distance must be positive")
                else:
                    need(c.a, ("point",), label)
                    if c.b is not None:
                        need(c.b, ("point",), label)
            elif isinstance(c, RadiusConstraint):
                need(c.a, ("curve",), label)
            elif isinstance(c, SymmetricConstraint):
                need(c.a, ("point",), label)
                need(c.b, ("point",), label)
                need(c.about, ("point", "line"), label)
            elif isinstance(c, FixConstraint):
                kind(c.a, label)
            if isinstance(c, (DistanceConstraint, RadiusConstraint)):
                if c.name in names:
                    raise ValueError(
                        f"{label}: constraint name {c.name!r} is used twice"
                    )
                names.add(c.name)
        return self


# ---------------------------------------------------------- pad / pocket
class _ExtrudeBase(BaseModel):
    model_config = _STRICT
    feature_id: Ident
    sketch_id: Ident
    length: PositiveLength | None = None
    through_all: bool = False
    reversed: bool = False
    midplane: bool = False

    @model_validator(mode="after")
    def _length_or_through_all(self) -> _ExtrudeBase:
        if self.through_all == (self.length is not None):
            raise ValueError("give exactly one of length or through_all")
        return self


class AddPadParams(_ExtrudeBase):
    """``add_pad``: extrude a sketch along its normal (``reversed`` flips it)."""

    @model_validator(mode="after")
    def _no_through_all(self) -> AddPadParams:
        if self.through_all:
            raise ValueError(
                "a pad needs a length; through_all is only valid for a pocket"
            )
        return self


class AddPocketParams(_ExtrudeBase):
    """``add_pocket``: cut a sketch into the solid, opposite to the sketch normal by default."""


class InspectDocumentParams(BaseModel):
    model_config = _STRICT


MODELING_PARAMS: dict[str, type[BaseModel]] = {
    "create_sketch": CreateSketchParams,
    "add_pad": AddPadParams,
    "add_pocket": AddPocketParams,
    "inspect_document": InspectDocumentParams,
}


def normalize_modeling_params(operation: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate ``params`` and return the runtime payload (mm, degrees).

    Raises:
        KeyError: ``operation`` is not a modeling operation.
        CADError: a quantity has no unit or a wrong unit kind.
        pydantic.ValidationError: any other schema violation.
    """
    return (
        MODELING_PARAMS[operation]
        .model_validate(params)
        .model_dump(mode="json", exclude_none=True)
    )
