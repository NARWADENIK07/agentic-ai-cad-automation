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

F38 adds (D-091): ``polyline`` (closed, lines and arcs), ``slot``, ``rounded_rectangle``,
``construction`` on any item, and the constraints ``tangent``, ``perpendicular``,
``parallel``, ``angle`` (named, degrees) and ``point_on_object``. A part of a polyline is
named by ``segment``. A sketch may stand on a face chosen by a rule (``on``,
``FaceSelector``) instead of a plane with a fixed offset.

Frame of a sketch: on XY local x, y are global X, Y; on XZ they are X, Z; on YZ they are
Y, Z. A sketch ``on`` a face has the frame of the origin plane that is parallel to it, also
on a face that looks the other way. A pad then goes out of the part and a pocket into it.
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
MAX_SEGMENTS = 200
Direction = Literal["+X", "-X", "+Y", "-Y", "+Z", "-Z"]


# ---------------------------------------------------------- faces by rule
class FaceOffset(BaseModel):
    """The global coordinate (mm) of a face on the axis of its normal."""

    model_config = _STRICT
    offset: Length


class FaceSelector(BaseModel):
    """A planar face by a rule, never by a CAD name (D-090, D-091).

    ``normal`` is the outward direction. ``at`` is ``max`` (the face that lies furthest in
    that direction; the top face for ``+Z``), ``min`` (the one furthest back) or a fixed
    coordinate. The rule must match exactly one face.
    """

    model_config = _STRICT
    normal: Direction
    at: Literal["max", "min"] | FaceOffset


# --------------------------------------------------------------- geometry
class Point2D(BaseModel):
    model_config = _STRICT
    x: Length
    y: Length


class LineGeometry(BaseModel):
    model_config = _STRICT
    type: Literal["line"]
    construction: bool | None = None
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
    construction: bool | None = None
    origin: Point2D
    width: PositiveLength
    height: PositiveLength


class CircleGeometry(BaseModel):
    model_config = _STRICT
    type: Literal["circle"]
    construction: bool | None = None
    center: Point2D
    radius: PositiveLength


class ArcGeometry(BaseModel):
    """Counter-clockwise arc from ``start_angle`` to ``end_angle`` (degrees)."""

    model_config = _STRICT
    type: Literal["arc"]
    construction: bool | None = None
    center: Point2D
    radius: PositiveLength
    start_angle: Angle
    end_angle: Angle

    @model_validator(mode="after")
    def _has_extent(self) -> ArcGeometry:
        if abs((self.end_angle - self.start_angle) % 360.0) < 1e-6:
            raise ValueError("arc start and end angles are equal; use a circle")
        return self


def _gap(a: Point2D, b: Point2D) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


class LineTo(BaseModel):
    model_config = _STRICT
    type: Literal["line"]
    end: Point2D


class ArcTo(BaseModel):
    """An arc from the last point over ``via`` to ``end``."""

    model_config = _STRICT
    type: Literal["arc"]
    via: Point2D
    end: Point2D


class PolylineGeometry(BaseModel):
    """A closed outline. The last segment must end at ``start``; neighbours are joined."""

    model_config = _STRICT
    type: Literal["polyline"]
    construction: bool | None = None
    start: Point2D
    segments: list[Annotated[LineTo | ArcTo, Field(discriminator="type")]] = Field(
        min_length=2, max_length=MAX_SEGMENTS
    )

    @model_validator(mode="after")
    def _closed(self) -> PolylineGeometry:
        at = self.start
        for i, piece in enumerate(self.segments):
            if _gap(at, piece.end) < 1e-6:
                raise ValueError(f"segments[{i}] starts and ends at the same point")
            if isinstance(piece, ArcTo):
                cross = (piece.via.x - at.x) * (piece.end.y - at.y) - (
                    piece.via.y - at.y
                ) * (piece.end.x - at.x)
                if abs(cross) < 1e-6 * _gap(at, piece.end):
                    raise ValueError(f"segments[{i}]: the arc's points lie on one line")
            at = piece.end
        if _gap(at, self.start) > 1e-6:
            raise ValueError("the outline is not closed: it must end at its start")
        if len(self.segments) == 2 and all(p.type == "line" for p in self.segments):
            raise ValueError("two lines enclose nothing")
        return self


class SlotGeometry(BaseModel):
    """A slot with round ends. ``start`` and ``end`` are the centers of the ends."""

    model_config = _STRICT
    type: Literal["slot"]
    construction: bool | None = None
    start: Point2D
    end: Point2D
    width: PositiveLength

    @model_validator(mode="after")
    def _has_length(self) -> SlotGeometry:
        if _gap(self.start, self.end) < 1e-6:
            raise ValueError("slot start and end are the same point; use a circle")
        return self


class RoundedRectangleGeometry(BaseModel):
    """``origin`` is where the lower-left corner would be without the rounding."""

    model_config = _STRICT
    type: Literal["rounded_rectangle"]
    construction: bool | None = None
    origin: Point2D
    width: PositiveLength
    height: PositiveLength
    corner_radius: PositiveLength

    @model_validator(mode="after")
    def _corners_fit(self) -> RoundedRectangleGeometry:
        if 2 * self.corner_radius >= min(self.width, self.height) - 1e-6:
            raise ValueError("the corners do not fit: the radius is too large")
        return self


Geometry = Annotated[
    LineGeometry
    | RectangleGeometry
    | CircleGeometry
    | ArcGeometry
    | PolylineGeometry
    | SlotGeometry
    | RoundedRectangleGeometry,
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
    "slot": {"start": "point", "end": "point", "side": "line", "arc": "curve"},
    "rounded_rectangle": {
        "bottom": "line", "right": "line", "top": "line", "left": "line",
        "south": "point", "east": "point", "north": "point", "west": "point",
        "corner": "curve",
    },
}  # fmt: skip


class Ref(BaseModel):
    """Reference to a point or edge of one geometry item.

    ``segment`` is required for a polyline and refused for anything else. The points
    ``south``, ``east``, ``north`` and ``west`` of a rounded rectangle lie on its sides.
    """

    model_config = _STRICT
    geometry: int = Field(ge=0, le=999)
    segment: int | None = Field(default=None, ge=0, lt=MAX_SEGMENTS)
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
        "side",
        "arc",
        "corner",
        "south",
        "east",
        "north",
        "west",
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


class TangentConstraint(BaseModel):
    """Two edges touch, or two end points meet without a corner (which also joins them)."""

    model_config = _STRICT
    type: Literal["tangent"]
    a: Ref
    b: Ref


class LinePairConstraint(BaseModel):
    model_config = _STRICT
    type: Literal["perpendicular", "parallel"]
    a: Ref
    b: Ref


class AngleConstraint(BaseModel):
    """Direction of line ``b`` against line ``a``, or of ``a`` against local x; counter-clockwise."""

    model_config = _STRICT
    type: Literal["angle"]
    name: Ident
    value: Angle
    a: Ref
    b: Ref | None = None

    @model_validator(mode="after")
    def _turns(self) -> AngleConstraint:
        if not 1e-6 < abs(self.value) < 360:
            raise ValueError("an angle must be between 0 and 360 degrees; use parallel")
        return self


class PointOnObjectConstraint(BaseModel):
    """Point ``a`` lies on edge ``b`` (or on its extension)."""

    model_config = _STRICT
    type: Literal["point_on_object"]
    a: Ref
    b: Ref


Constraint = Annotated[
    CoincidentConstraint
    | OrientationConstraint
    | EqualConstraint
    | DistanceConstraint
    | RadiusConstraint
    | SymmetricConstraint
    | FixConstraint
    | TangentConstraint
    | LinePairConstraint
    | AngleConstraint
    | PointOnObjectConstraint,
    Field(discriminator="type"),
]


# ----------------------------------------------------------------- sketch
class CreateSketchParams(BaseModel):
    """``create_sketch``: a sketch in the document's PartDesign Body.

    It stands on ``plane`` (with ``plane_offset``) or on the face that ``on`` chooses.
    """

    model_config = _STRICT
    sketch_id: Ident
    plane: PlaneName = "XY"
    plane_offset: Length = 0.0
    on: FaceSelector | None = None
    geometry: list[Geometry] = Field(min_length=1, max_length=500)
    constraints: list[Constraint] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def _one_place(self) -> CreateSketchParams:
        if self.on is not None and (self.plane != "XY" or self.plane_offset != 0.0):
            raise ValueError("give plane or on, not both")
        return self

    @model_validator(mode="after")
    def _check_references(self) -> CreateSketchParams:
        def kind(ref: Ref, label: str) -> str:
            if ref.geometry >= len(self.geometry):
                raise ValueError(f"{label}: geometry {ref.geometry} does not exist")
            item = self.geometry[ref.geometry]
            g_type = item.type
            if isinstance(item, PolylineGeometry):
                if ref.segment is None or ref.segment >= len(item.segments):
                    raise ValueError(f"{label}: name an existing segment of a polyline")
                g_type = item.segments[ref.segment].type
            elif ref.segment is not None:
                raise ValueError(f"{label}: only a polyline has segments")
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
            elif isinstance(c, TangentConstraint):
                ka, kb = kind(c.a, label), kind(c.b, label)
                if (ka == "point") != (kb == "point") or (ka == kb == "line"):
                    raise ValueError(
                        f"{label}: give two end points, or two edges of which one is a curve"
                    )
            elif isinstance(c, LinePairConstraint):
                need(c.a, ("line",), label)
                need(c.b, ("line",), label)
            elif isinstance(c, AngleConstraint):
                need(c.a, ("line",), label)
                if c.b is not None:
                    need(c.b, ("line",), label)
            elif isinstance(c, PointOnObjectConstraint):
                need(c.a, ("point",), label)
                need(c.b, ("line", "curve"), label)
            if isinstance(c, (DistanceConstraint, RadiusConstraint, AngleConstraint)):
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
    up_to: FaceSelector | None = None
    reversed: bool = False
    midplane: bool = False

    @model_validator(mode="after")
    def _length_or_through_all(self) -> _ExtrudeBase:
        if self.up_to is not None:
            if self.through_all or self.length is not None:
                raise ValueError("give exactly one of length, through_all or up_to")
            if self.reversed or self.midplane:
                raise ValueError("the face of up_to sets the direction")
        elif self.through_all == (self.length is not None):
            raise ValueError("give exactly one of length or through_all")
        return self


class AddPadParams(_ExtrudeBase):
    """``add_pad``: extrude a sketch along its normal (``reversed`` flips it), or ``up_to`` a parallel face."""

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
