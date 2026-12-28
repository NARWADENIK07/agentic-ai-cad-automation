"""CAD-IR 0.3: parts with the wider vocabulary (F38, CONTRACTS C6, ADR D-091).

The same document as 0.1 with more feature types; 0.1 itself does not change. ``parse_cad_ir``
picks the model by ``schema_version``.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import model_validator

from cad_ir.models.base import PART_SCHEMA_VERSION_03
from cad_ir.models.feature_types import (
    FEATURE_SPECS_03,
    PATTERN_TYPES,
    FeatureSpec,
)
from cad_ir.models.ir import CADIR
from cad_ir.models.values import contains_null

ORIGIN_PLANES = frozenset({"XY", "XZ", "YZ"})


class PartIR(CADIR):
    """A part in CAD-IR 0.3. A null at any depth blocks its feature, also in an optional field."""

    feature_specs: ClassVar[dict[str, FeatureSpec]] = FEATURE_SPECS_03
    positional_types: ClassVar[frozenset[str]] = frozenset(
        {"hole_pattern", "sketch", "hole", "boss"}
    )
    version: ClassVar[str] = PART_SCHEMA_VERSION_03

    schema_version: Literal["0.3"]  # type: ignore[assignment]

    @model_validator(mode="after")
    def _check_planes_and_nulls(self) -> PartIR:
        types = {f.id: f.type for f in self.features}
        for f in self.features:
            plane = f.parameters.get("plane")
            if isinstance(plane, str) and plane not in ORIGIN_PLANES:
                if types.get(plane) != "datum_plane":
                    raise ValueError(f"feature {f.id!r} names no plane {plane!r}")
                if plane not in f.depends_on:
                    raise ValueError(
                        f"feature {f.id!r}: plane {plane!r} must also be in depends_on"
                    )
            if f.type not in self.feature_specs:
                continue
            named = f.parameters.get("features") if f.type in PATTERN_TYPES else None
            for other in [
                *(named if isinstance(named, list) else []),
                f.parameters.get("axis_of"),
            ]:
                if isinstance(other, str) and other not in f.depends_on:
                    raise ValueError(
                        f"feature {f.id!r}: {other!r} must also be in depends_on"
                    )
            optional = self.feature_specs[f.type].optional
            for key, value in sorted(f.parameters.items()):
                name = f"field:{key}"
                if (
                    (value is not None or key in optional)
                    and contains_null(value)
                    and name not in f.blocked_by
                ):
                    f.blocked_by.append(name)
            if f.blocked_by and f.status == "ready":
                f.status = "blocked_missing_parameters"
        return self
