"""CAD-IR v0.2: assemblies (CONTRACTS C6, ADR D-034).

A separate top-level model beside the part model ``CADIR`` (0.1), which is unchanged. An
assembly IR names existing part documents and the joints between them; it never embeds
geometry and never claims to be lossless. Numbers are canonical (mm, deg) and the field
names say so. Null means unknown and is never defaulted: a component or joint with a null
required value is ``blocked_missing_parameters`` and translation asks for it.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from cad_engine.schemas.assembly import DocName, FaceSelector, JointType
from cad_ir.models.base import Ident, IRModel

ASSEMBLY_SCHEMA_VERSION = "0.2"


class AssemblyDocument(IRModel):
    document_type: Literal["assembly"]
    name: str = Field(min_length=1, max_length=120)
    units: Literal["mm", "cm", "m", "in", "ft"]


class Placement(IRModel):
    """Pose in the assembly frame: position in mm, rotation in degrees about fixed X, Y, Z (that order)."""

    position_mm: list[float] | None = Field(default=None, min_length=3, max_length=3)
    rotation_deg: list[float] | None = Field(default=None, min_length=3, max_length=3)


class Component(IRModel):
    id: Ident
    source_document: DocName
    source_revision_id: str | None = Field(default=None, max_length=64)
    source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    placement: Placement = Field(default_factory=Placement)
    grounded: bool = False
    suppressed: bool = False
    blocked_by: list[str] = Field(
        default_factory=list, description="Computed: 'field:<name>'."
    )


class Joint(IRModel):
    id: Ident
    type: JointType
    component_a: Ident
    component_b: Ident
    reference_a: FaceSelector | None = None
    reference_b: FaceSelector | None = None
    suppressed: bool = False
    blocked_by: list[str] = Field(
        default_factory=list, description="Computed: 'field:<name>'."
    )


class AssemblyIR(IRModel):
    """The whole assembly. Validation rejects duplicate ids, dangling joint endpoints and self-joints."""

    schema_version: Literal["0.2"]
    document: AssemblyDocument
    components: list[Component] = Field(min_length=1)
    joints: list[Joint] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> AssemblyIR:
        seen: set[str] = set()
        for item in [*self.components, *self.joints]:
            if item.id in seen:
                raise ValueError(
                    f"duplicate id {item.id!r}; ids are unique across components and joints"
                )
            seen.add(item.id)
        ids = {c.id for c in self.components}
        for j in self.joints:
            for end in (j.component_a, j.component_b):
                if end not in ids:
                    raise ValueError(
                        f"joint {j.id!r} connects unknown component {end!r}"
                    )
            if j.component_a == j.component_b:
                raise ValueError(
                    f"joint {j.id!r} connects component {j.component_a!r} to itself"
                )
        for c in self.components:  # derived, never trusted from the input
            c.blocked_by = []
            p = c.placement
            if (p.position_mm is None) != (p.rotation_deg is None):
                c.blocked_by.append("field:placement")
            elif c.grounded and p.position_mm is None:
                c.blocked_by.append("field:placement")
        for j in self.joints:
            j.blocked_by = [
                f"field:{k}"
                for k in ("reference_a", "reference_b")
                if getattr(j, k) is None
            ]
        return self

    def components_by_id(self) -> dict[str, Component]:
        return {c.id: c for c in self.components}

    def blockers(self) -> dict[str, list[str]]:
        """Items (not suppressed) that still lack a required value: ``{id: ['field:...']}``."""
        out = {
            c.id: c.blocked_by
            for c in self.components
            if c.blocked_by and not c.suppressed
        }
        out.update(
            {
                j.id: j.blocked_by
                for j in self.joints
                if j.blocked_by and not j.suppressed
            }
        )
        return out
