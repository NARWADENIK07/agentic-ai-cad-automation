"""Parameter schemas for the assembly operations (CONTRACTS C5, C13, C15; ADR D-034).

``create_assembly`` · ``insert_component`` · ``place_component`` · ``add_joint`` ·
``inspect_assembly`` · ``check_interference``.

Lengths are C3 quantities on input and plain mm floats after validation; angles are
degrees. No FreeCAD face or edge name appears here: a joint connector is chosen by
**geometry** (``FaceSelector``) and resolved inside the CAD process against the
component's own shape, in the component's own frame (before it is placed).

Rules that exist because of what the FreeCAD spike measured (F23 spec, "Spike result"):

* A joint reference must name a face. A missing, empty or malformed selector is rejected
  here (``MISSING_REQUIRED_PARAMETER`` / ``INVALID_PARAMETERS``), because an empty
  reference slot is silently accepted by FreeCAD as a joint that does nothing.
* A grounded component needs a stated placement before the assembly is solved; the
  placement is never defaulted to the origin (CLAUDE.md rule 5).
* A joint connects two different components.

Joint semantics (v1): the two selected planar faces get connector frames at the face
centers. ``fixed``: the frames coincide (the faces touch, centers aligned, in-plane
rotation taken from FreeCAD's own face frame, reported back as a measured pose).
``revolute``: the connector axes (the face normals) coincide, rotation about it is free.
``slider``: the axes coincide and translation along them is free. No offset, angle or
limit parameters exist in v1.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from cad_engine.schemas.features import Direction, Extreme
from cad_engine.schemas.sketch import Angle, Ident, Length

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
DocName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
JointType = Literal["fixed", "revolute", "slider"]
JOINT_TYPES: tuple[str, ...] = ("fixed", "revolute", "slider")
MAX_COMPONENTS = 200


class Point3D(BaseModel):
    model_config = _STRICT
    x: Length
    y: Length
    z: Length


class Rotation3D(BaseModel):
    """Rotation in degrees about the fixed global axes: X first, then Y, then Z (FreeCAD yaw-pitch-roll)."""

    model_config = _STRICT
    x: Angle
    y: Angle
    z: Angle


class PlanarFaceSelector(BaseModel):
    """The one planar face whose outward normal is ``normal`` and which lies at the ``extreme`` position along it.

    Evaluated in the component's own frame. Exactly one face must match: zero or several
    is ``INVALID_OPERATION`` with ``details.matched``.
    """

    model_config = _STRICT
    kind: Literal["planar_face"]
    normal: Direction
    extreme: Extreme


FaceSelector = PlanarFaceSelector


class CreateAssemblyParams(BaseModel):
    """``create_assembly``: a new, empty assembly document. ``label`` is display text only."""

    model_config = _STRICT
    label: str | None = Field(default=None, max_length=120)


class InsertComponentParams(BaseModel):
    """``insert_component``: link the part document ``source_document`` into the assembly as ``component_id``.

    The source is only read. Its sha256 is recorded so a later change of the part is noticed.
    Insertion states no pose; use ``place_component``. ``grounded`` fixes the component in space.
    """

    model_config = _STRICT
    component_id: Ident
    source_document: DocName
    grounded: bool = False


class PlaceComponentParams(BaseModel):
    """``place_component``: set the pose of a component. Both fields are required (never defaulted)."""

    model_config = _STRICT
    component_id: Ident
    position: Point3D
    rotation: Rotation3D


class AddJointParams(BaseModel):
    """``add_joint``: connect two components through one face of each."""

    model_config = _STRICT
    joint_id: Ident
    type: JointType
    component_a: Ident
    component_b: Ident
    reference_a: FaceSelector
    reference_b: FaceSelector

    @model_validator(mode="after")
    def _distinct(self) -> AddJointParams:
        if self.component_a == self.component_b:
            raise ValueError("a joint connects two different components")
        return self


class InspectAssemblyParams(BaseModel):
    model_config = _STRICT


class CheckInterferenceParams(BaseModel):
    """``check_interference``: pairwise overlap of the placed solids.

    ``volume_floor_mm3`` is the smallest common volume that counts (default 1 mm3); the
    relative tolerance comes from the C3 volume tolerance.
    """

    model_config = _STRICT
    volume_floor_mm3: float = Field(default=1.0, gt=0, le=1e9)


ASSEMBLY_PARAMS: dict[str, type[BaseModel]] = {
    "create_assembly": CreateAssemblyParams,
    "insert_component": InsertComponentParams,
    "place_component": PlaceComponentParams,
    "add_joint": AddJointParams,
    "inspect_assembly": InspectAssemblyParams,
    "check_interference": CheckInterferenceParams,
}
ASSEMBLY_OPERATIONS: tuple[str, ...] = tuple(ASSEMBLY_PARAMS)
# Read-only: nothing is written; the source assembly is only inspected.
ASSEMBLY_READ_ONLY: tuple[str, ...] = ("inspect_assembly", "check_interference")
# No source document: the operation starts a new one.
ASSEMBLY_NEW_DOCUMENT: tuple[str, ...] = ("create_assembly",)


def normalize_assembly_params(operation: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate ``params`` of an assembly operation; return the runtime payload (mm, degrees).

    Raises:
        KeyError: ``operation`` is not an assembly operation.
        CADError: a quantity has no unit or a wrong unit kind.
        pydantic.ValidationError: any other schema violation.
    """
    return (
        ASSEMBLY_PARAMS[operation]
        .model_validate(params)
        .model_dump(mode="json", exclude_none=True)
    )
