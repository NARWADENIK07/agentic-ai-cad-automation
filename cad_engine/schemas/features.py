"""Parameter schemas for ``add_hole``, ``create_fillet``, ``create_chamfer`` and
``modify_parameter`` (CONTRACTS C5, C13, C14, C15; ADR D-015).

Lengths are C3 quantities on input and plain mm floats after validation, exactly
like ``sketch.py``. No FreeCAD edge or face name (``Edge7``) appears here: geometry
is chosen by criteria (``EdgeSelector``) and resolved inside the CAD process.

Hole coordinates
----------------
``positions`` are required and explicit. They are 2D coordinates in the local
frame of the placement plane, measured from that plane's origin:

* ``face: "top"`` / ``"bottom"``: the XY plane at the highest / lowest planar
  face whose normal is +Z / -Z. x is global X, y is global Y. A plate modelled
  with its lower-left corner at the origin therefore has hole positions measured
  from the lower-left corner.
* ``plane``: ``XY``, ``XZ``, ``YZ`` or a datum-plane id, shifted by
  ``plane_offset`` along its normal. Local x and y follow the sketch axes of that
  plane (FreeCAD convention).

A hole is cut opposite to the plane normal unless ``reversed`` is true (``face:
"bottom"`` already cuts upward into the part).

EdgeSelector semantics (all against the solid the feature builds on)
--------------------------------------------------------------------
* ``parallel_to_axis``: every straight edge parallel to the global ``axis``. The
  seam line of a cylindrical face (a hole wall) is not a geometric edge and never matches.
* ``face_normal``: every edge of the planar faces whose outward normal is
  ``normal`` and which lie at the extreme position along that normal (the top
  face for ``+Z``). Rims of holes in that face are edges of the face and match.
* ``face``: every edge of the one planar face that the rule ``on`` matches (``FaceSelector``: ``max``, ``min`` or a
  coordinate). No face or more than one is an error; ``face_normal`` takes all faces at the extreme position together.
* ``loop``: a loop of that one face. ``outer`` is its outline. ``inner`` with a ``diameter`` is a round opening, such as
  the rim of a hole; more than one of them is an error unless ``expected_count`` gives the number of edges.
* ``bbox_corner``: every edge with an end vertex at the stated corner of the
  solid's bounding box (``min`` / ``max`` per axis).

``expected_count`` is optional. Zero matches is always an error; a different
count than ``expected_count`` is an error too.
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
    computed_field,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from cad_engine.schemas.patterns import PATTERN_PARAMS
from cad_engine.schemas.shelled import SHELL_PARAMS
from cad_engine.schemas.sketch import (
    MODELING_PARAMS,
    Direction,
    FaceSelector,
    Ident,
    Length,
    PlaneName,
    Point2D,
    PositiveLength,
    _angle_deg,
)
from cad_engine.schemas.sketch import (
    normalize_modeling_params as _normalize_sketch_params,
)
from cad_engine.schemas.threads import (
    COARSE_THREADS,
    DRILL_NOTE,
    ThreadSize,
    nominal_diameter,
)
from cad_engine.schemas.turned import TURNED_PARAMS

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
MAX_HOLES = 500
# A hole is a sketch named ``<id>_sketch`` plus a pocket named ``<id>``.
HoleIdent = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,55}$")]


# ------------------------------------------------------------------ holes
class HolePlacement(BaseModel):
    """Where holes start: a ±Z face of the part, an explicit plane, or the face a rule chooses (``on``)."""

    model_config = _STRICT
    face: Literal["top", "bottom"] | None = None
    plane: PlaneName | None = None
    plane_offset: Length = 0.0
    on: FaceSelector | None = None

    @model_validator(mode="after")
    def _one_target(self) -> HolePlacement:
        if sum(v is not None for v in (self.face, self.plane, self.on)) != 1:
            raise ValueError("give exactly one of face, plane or on")
        if self.plane is None and self.plane_offset != 0.0:
            raise ValueError("plane_offset is only valid with plane")
        return self


class RectangularHolePattern(BaseModel):
    """Sugar: ``count_x`` x ``count_y`` grid from ``origin``. Expanded to explicit positions."""

    model_config = _STRICT
    origin: Point2D
    count_x: int = Field(ge=1, le=MAX_HOLES)
    count_y: int = Field(default=1, ge=1, le=MAX_HOLES)
    spacing_x: Length = 0.0
    spacing_y: Length = 0.0

    @model_validator(mode="after")
    def _spacing_present(self) -> RectangularHolePattern:
        if self.count_x > 1 and self.spacing_x == 0.0:
            raise ValueError("spacing_x is required when count_x > 1")
        if self.count_y > 1 and self.spacing_y == 0.0:
            raise ValueError("spacing_y is required when count_y > 1")
        if self.count_x * self.count_y > MAX_HOLES:
            raise ValueError(f"a pattern may not exceed {MAX_HOLES} holes")
        return self


def expand_rectangular_pattern(pattern: RectangularHolePattern) -> list[dict[str, Any]]:
    """Return explicit positions as mm quantities, row by row (y outer, x inner)."""

    def mm(value: float) -> dict[str, Any]:
        return {"value": value, "unit": "mm"}

    return [
        {
            "x": mm(pattern.origin.x + i * pattern.spacing_x),
            "y": mm(pattern.origin.y + j * pattern.spacing_y),
        }
        for j in range(pattern.count_y)
        for i in range(pattern.count_x)
    ]


SinkAngle = Annotated[float, BeforeValidator(_angle_deg), Field(gt=0, lt=180)]


class Counterbore(BaseModel):
    """A wider, flat-bottomed entry: ``diameter`` and ``depth`` from the face (mm)."""

    model_config = _STRICT
    diameter: PositiveLength
    depth: PositiveLength


class Countersink(BaseModel):
    """A conical entry: ``diameter`` at the face (mm) and the full (included) ``angle`` (degrees)."""

    model_config = _STRICT
    diameter: PositiveLength
    angle: SinkAngle


class Thread(BaseModel):
    """An ISO metric coarse thread as data. ``depth`` is how far it goes; without it, as deep as the hole.

    The bore gets the tapping drill of ``threads.py``. No thread is modeled.
    """

    model_config = _STRICT
    size: ThreadSize = Field(
        description=f"The bore gets the tapping drill of this size; no thread is modeled. {DRILL_NOTE}"
    )
    depth: PositiveLength | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pitch(self) -> float:
        return COARSE_THREADS[self.size][0]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def tapping_drill(self) -> float:
        return COARSE_THREADS[self.size][1]


class AddHoleParams(BaseModel):
    """``add_hole``: circular holes of one diameter at explicit positions.

    Optional (F38, D-092): one of ``counterbore`` and ``countersink``, and ``thread``, which replaces ``diameter``.
    ``depth`` is measured from the face to the flat bottom of the bore, with or without a wider entry.

    ``positions`` is required. ``pattern`` is accepted instead as sugar and is
    expanded here, so everything downstream only ever sees explicit positions.
    """

    model_config = _STRICT
    feature_id: HoleIdent
    placement: HolePlacement
    thread: Thread | None = None
    diameter: PositiveLength | None = Field(default=None, validate_default=True)
    counterbore: Counterbore | None = None
    countersink: Countersink | None = None
    positions: list[Point2D] = Field(min_length=1, max_length=MAX_HOLES)
    depth: PositiveLength | None = None
    through_all: bool = False
    reversed: bool = False

    @model_validator(mode="before")
    @classmethod
    def _expand_pattern(cls, data: Any) -> Any:
        if isinstance(data, dict) and "pattern" in data:
            if "positions" in data:
                raise ValueError("give positions or pattern, not both")
            data = dict(data)
            pattern = RectangularHolePattern.model_validate(data.pop("pattern"))
            data["positions"] = expand_rectangular_pattern(pattern)
        return data

    @field_validator("diameter")
    @classmethod
    def _diameter_given(cls, value: float | None, info: ValidationInfo) -> float | None:
        if value is None and info.data.get("thread", cls) is None:
            raise PydanticCustomError("missing", "diameter or thread is required")
        return value

    @model_validator(mode="after")
    def _check(self) -> AddHoleParams:
        if self.through_all == (self.depth is not None):
            raise ValueError("give exactly one of depth or through_all")
        if (self.diameter is None) == (self.thread is None):
            raise ValueError("give exactly one of diameter or thread")
        if self.counterbore is not None and self.countersink is not None:
            raise ValueError("give at most one of counterbore or countersink")
        bore = self.thread.tapping_drill if self.thread else self.diameter
        assert bore is not None
        minimum = self._widest(bore)
        pts = self.positions
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                if math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y) < minimum:
                    raise ValueError(
                        f"holes {i} and {j} overlap (centres closer than one diameter)"
                    )
        return self

    def _widest(self, bore: float) -> float:
        """Check the sizes against each other; return the largest diameter of the hole (mm)."""
        widest, entry = bore, 0.0
        if self.counterbore is not None:
            widest, entry = self.counterbore.diameter, self.counterbore.depth
        elif self.countersink is not None:
            widest = self.countersink.diameter
            half = math.radians(self.countersink.angle / 2.0)
            entry = (widest - bore) / 2.0 / math.tan(half)
        wide = nominal_diameter(self.thread.size) if self.thread else bore
        if entry and widest <= wide:
            raise ValueError("the wider entry must be wider than the hole")
        if self.depth is not None and entry >= self.depth:
            raise ValueError("the wider entry is as deep as the hole")
        if self.thread is not None and self.thread.depth is not None:
            if self.depth is not None and self.thread.depth > self.depth:
                raise ValueError("the thread is deeper than the hole")
        return max(widest, wide)


# ------------------------------------------------------- edge selection
Axis = Literal["X", "Y", "Z"]
Extreme = Literal["min", "max"]


class _SelectorBase(BaseModel):
    model_config = _STRICT
    expected_count: int | None = Field(default=None, ge=1, le=10_000)


class ParallelToAxisSelector(_SelectorBase):
    kind: Literal["parallel_to_axis"]
    axis: Axis


class FaceNormalSelector(_SelectorBase):
    kind: Literal["face_normal"]
    normal: Direction


class BBoxCornerSelector(_SelectorBase):
    kind: Literal["bbox_corner"]
    x: Extreme
    y: Extreme
    z: Extreme


class FaceEdgesSelector(_SelectorBase):
    """Every edge of the one face that ``on`` matches."""

    kind: Literal["face"]
    on: FaceSelector


class LoopSelector(_SelectorBase):
    """The outline of the one face that ``on`` matches, or its round opening of ``diameter`` (mm)."""

    kind: Literal["loop"]
    on: FaceSelector
    loop: Literal["outer", "inner"]
    diameter: PositiveLength | None = Field(default=None, validate_default=True)

    @field_validator("diameter")
    @classmethod
    def _diameter_of_inner(cls, value: float | None, info: ValidationInfo) -> float | None:  # fmt: skip
        loop = info.data.get("loop")
        if loop == "inner" and value is None:
            raise PydanticCustomError("missing", "an inner loop needs its diameter")
        if loop == "outer" and value is not None:
            raise ValueError("the outer loop takes no diameter")
        return value


EdgeSelector = Annotated[
    ParallelToAxisSelector
    | FaceNormalSelector
    | BBoxCornerSelector
    | FaceEdgesSelector
    | LoopSelector,
    Field(discriminator="kind"),
]


class CreateFilletParams(BaseModel):
    """``create_fillet``: round the selected edges with ``radius``."""

    model_config = _STRICT
    feature_id: Ident
    selector: EdgeSelector
    radius: PositiveLength


class CreateChamferParams(BaseModel):
    """``create_chamfer``: equal-distance chamfer of ``size`` on the selected edges."""

    model_config = _STRICT
    feature_id: Ident
    selector: EdgeSelector
    size: PositiveLength


# -------------------------------------------------------- modify_parameter
class ModifyParameterParams(BaseModel):
    """``modify_parameter``: set one named parameter and recompute.

    Addressing is ``feature_id`` + ``parameter``:

    * a sketch: ``parameter`` is the name of a dimensional constraint
      (``plate_length``);
    * a pad or pocket (including a hole's pocket): ``length``, or the name of a
      dimensional constraint of its profile sketch (a hole's ``diameter``, ``x0``);
    * a boss: ``height``, or a dimension of its sketch (``diameter``, ``x0``);
    * a hole with a counterbore, countersink or thread: ``diameter`` (not with a thread), ``depth``,
      ``counterbore_diameter``, ``counterbore_depth``, ``countersink_diameter``, or ``x0``, ``y0`` and so on;
    * a linear pattern: ``spacing``, and ``spacing_2`` for the second direction;
    * a revolve or groove: the name of a dimensional constraint of its profile sketch;
    * a fillet: ``radius``; a chamfer: ``size``; a datum plane: ``offset``; a shell: ``thickness``.

    ``value`` is a C3 length (mm after validation). Radius, diameter, length and
    size must be positive; coordinate offsets may be negative. Sketches, datum planes and
    lengths up to a face that were made with a face rule follow the change (D-091). Every copy of a
    pattern is checked again (D-092).
    """

    model_config = _STRICT
    feature_id: Ident
    parameter: Ident
    value: Length


FEATURE_PARAMS: dict[str, type[BaseModel]] = {
    "add_hole": AddHoleParams,
    "create_fillet": CreateFilletParams,
    "create_chamfer": CreateChamferParams,
    "modify_parameter": ModifyParameterParams,
}

ALL_MODELING_PARAMS: dict[str, type[BaseModel]] = {
    **MODELING_PARAMS,
    **FEATURE_PARAMS,
    **TURNED_PARAMS,
    **PATTERN_PARAMS,
    **SHELL_PARAMS,
}


def normalize_params(operation: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate ``params`` of any modeling operation; return the runtime payload (mm, degrees).

    Raises:
        KeyError: ``operation`` is not a modeling operation.
        CADError: a quantity has no unit or a wrong unit kind.
        pydantic.ValidationError: any other schema violation.
    """
    if operation not in MODELING_PARAMS:
        return (
            ALL_MODELING_PARAMS[operation]
            .model_validate(params)
            .model_dump(mode="json", exclude_none=True)
        )
    return _normalize_sketch_params(operation, params)
