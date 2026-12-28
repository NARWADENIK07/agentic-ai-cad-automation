"""CAD-IR v0.1 models (CONTRACTS C6).

All numbers are stored in canonical units (mm, deg; ADR D-017) after validation, so
an IR read back from JSON equals the IR that was written.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from cad_ir.feature_graph.graph import FeatureGraphError, ancestors, topological_order
from cad_ir.models.base import SCHEMA_VERSION, Ident, IRModel
from cad_ir.models.feature_types import FEATURE_SPECS, POSITION_KEYS, FeatureSpec
from cad_ir.models.values import collect_refs, contains_null
from common.units import ANGLE_TO_DEG, LENGTH_TO_MM

Source = Literal["user", "extracted", "derived", "default"]
FeatureStatus = Literal[
    "ready", "blocked_missing_parameters", "unsupported", "executed", "failed"
]
EXTRA_UNITS = frozenset({"count", "mm2", "mm3", "kg"})


def to_canonical(value: float | None, unit: str) -> tuple[float | None, str, float]:
    """Return ``(value, canonical unit, factor)``; a unit that is not accepted raises ``ValueError``."""
    if unit in LENGTH_TO_MM:
        factor, canonical = LENGTH_TO_MM[unit], "mm"
    elif unit in ANGLE_TO_DEG:
        factor, canonical = ANGLE_TO_DEG[unit], "deg"
    elif unit in EXTRA_UNITS:
        factor, canonical = 1.0, unit
    else:
        raise ValueError(f"unit {unit!r} is not accepted")
    return (None if value is None else value * factor), canonical, factor


class Document(IRModel):
    document_type: Literal["part"]
    name: str = Field(min_length=1, max_length=120)
    units: Literal["mm", "cm", "m", "in", "ft"]


class CoordinateSystem(IRModel):
    id: Ident
    origin: str = Field(min_length=1, max_length=200)
    axes: str = Field(min_length=1, max_length=200)
    handedness: Literal["right", "left"]


class Parameter(IRModel):
    """One named design value. ``value`` null means unknown (never guessed)."""

    id: Ident
    name: str = Field(min_length=1, max_length=120)
    value: float | None
    unit: str
    tolerance: float | None = Field(default=None, ge=0)
    source: Source
    confirmed: bool
    critical: bool = False

    @model_validator(mode="after")
    def _rules(self) -> Parameter:
        if self.critical and self.source == "default":
            raise ValueError(
                f"critical parameter {self.id!r} may not have source 'default'"
            )
        if self.value is None and self.confirmed:
            raise ValueError(
                f"parameter {self.id!r} has no value and cannot be confirmed"
            )
        value, unit, factor = to_canonical(self.value, self.unit)
        self.value, self.unit = value, unit
        if self.tolerance is not None:
            self.tolerance = self.tolerance * factor
        return self


class Feature(IRModel):
    id: Ident
    type: str = Field(min_length=1, max_length=64)
    inputs: list[Ident] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[Ident] = Field(default_factory=list)
    status: FeatureStatus = "ready"
    coordinate_system: Ident | None = None
    blocked_by: list[str] = Field(
        default_factory=list, description="Computed: 'param:<id>' or 'field:<name>'."
    )


class Constraint(IRModel):
    """A design relation between features or parameters. Recorded, not translated, in v0.1."""

    id: Ident
    type: str = Field(min_length=1, max_length=64)
    targets: list[Ident] = Field(default_factory=list)
    description: str = ""


class ValidationExpectation(IRModel):
    """What the finished model should measure like. Checked by F10, not by the translator."""

    id: Ident
    type: str = Field(min_length=1, max_length=64)
    feature_id: Ident | None = None
    expected: float | None = None
    unit: str | None = None
    tolerance: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _unit(self) -> ValidationExpectation:
        if self.expected is not None and self.unit is None:
            raise ValueError("an expected value needs an explicit unit")
        if self.unit is not None:
            self.expected, self.unit, factor = to_canonical(self.expected, self.unit)
            if self.tolerance is not None:
                self.tolerance *= factor
        return self


def _missing(
    feature: Feature, params: dict[str, Parameter], specs: dict[str, FeatureSpec]
) -> list[str]:
    spec = specs.get(feature.type)
    if spec is None:
        return []
    given = feature.parameters
    out = [f"field:{k}" for k in sorted(spec.required) if contains_null(given.get(k))]
    for group in spec.one_of:
        present = [k for k in group if given.get(k) is not None]
        if not present:
            out.append("field:" + "|".join(group))
    for key in sorted(collect_refs(given)):
        if key in params and params[key].value is None:
            out.append(f"param:{key}")
    return out


class CADIR(IRModel):
    """The whole design. Validation enforces C6: a DAG, no dangling references, no implicit units."""

    feature_specs: ClassVar[dict[str, FeatureSpec]] = FEATURE_SPECS
    positional_types: ClassVar[frozenset[str]] = frozenset({"hole_pattern"})
    version: ClassVar[str] = SCHEMA_VERSION

    schema_version: Literal["0.1"]
    document: Document
    coordinate_systems: list[CoordinateSystem] = Field(default_factory=list)
    parameters: list[Parameter] = Field(default_factory=list)
    features: list[Feature] = Field(default_factory=list)
    constraints: list[Constraint] = Field(default_factory=list)
    validation_expectations: list[ValidationExpectation] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("schema_version", mode="before")
    @classmethod
    def _version(cls, v: Any) -> Any:
        if v != cls.version:
            raise ValueError(
                f"unsupported schema_version {v!r}; this reader handles {cls.version!r}"
            )
        return v

    @model_validator(mode="after")
    def _check(self) -> CADIR:
        groups = {
            "coordinate system": self.coordinate_systems,
            "parameter": self.parameters,
            "feature": self.features,
            "constraint": self.constraints,
            "validation expectation": self.validation_expectations,
        }
        seen: set[str] = set()
        for label, items in groups.items():
            for item in items:
                if item.id in seen:
                    raise ValueError(
                        f"duplicate id {item.id!r} ({label}); ids are unique across the document"
                    )
                seen.add(item.id)
        params = self.parameters_by_id()
        cs_ids = {c.id for c in self.coordinate_systems}
        feature_ids = {f.id for f in self.features}

        for f in self.features:
            for key in f.inputs:
                if key not in f.depends_on:
                    raise ValueError(
                        f"feature {f.id!r}: input {key!r} must also be in depends_on"
                    )
            for key in sorted(collect_refs(f.parameters)):
                if key not in params:
                    raise ValueError(
                        f"feature {f.id!r} references unknown parameter {key!r}"
                    )
            if f.coordinate_system is not None and f.coordinate_system not in cs_ids:
                raise ValueError(
                    f"feature {f.id!r} uses unknown coordinate system {f.coordinate_system!r}"
                )
            positional = f.type in self.positional_types or bool(
                POSITION_KEYS & set(f.parameters)
            )
            if positional and f.coordinate_system is None:
                raise ValueError(
                    f"feature {f.id!r} has positions; it needs a coordinate_system"
                )
            spec = self.feature_specs.get(f.type)
            if spec is not None:
                extra = sorted(set(f.parameters) - spec.allowed)
                if extra:
                    raise ValueError(
                        f"feature {f.id!r} ({f.type}): unknown parameter(s) {extra}"
                    )
                for group in spec.one_of:
                    if sum(f.parameters.get(k) is not None for k in group) > 1:
                        raise ValueError(
                            f"feature {f.id!r}: give only one of {list(group)}"
                        )
        for c in self.constraints:
            for t in c.targets:
                if t not in seen:
                    raise ValueError(f"constraint {c.id!r} targets unknown id {t!r}")
        for e in self.validation_expectations:
            if e.feature_id is not None and e.feature_id not in feature_ids:
                raise ValueError(
                    f"expectation {e.id!r} targets unknown feature {e.feature_id!r}"
                )

        try:
            topological_order(self.dependency_map())
        except FeatureGraphError as exc:
            raise ValueError(str(exc)) from exc

        for f in self.features:  # status is derived, never trusted from the input
            f.blocked_by = _missing(f, params, self.feature_specs)
            if f.status in ("ready", "blocked_missing_parameters"):
                if f.type not in self.feature_specs:
                    f.status = "unsupported"
                else:
                    f.status = "blocked_missing_parameters" if f.blocked_by else "ready"
        return self

    # ------------------------------------------------------------- queries
    def parameters_by_id(self) -> dict[str, Parameter]:
        return {p.id: p for p in self.parameters}

    def dependency_map(self) -> dict[str, list[str]]:
        return {f.id: list(f.depends_on) for f in self.features}

    def ordered_features(self) -> list[Feature]:
        """Features in dependency order (ties keep the declared order)."""
        by_id = {f.id: f for f in self.features}
        return [by_id[i] for i in topological_order(self.dependency_map())]

    def ancestors_of(self, feature_id: str) -> set[str]:
        return ancestors(self.dependency_map(), feature_id)

    def approval_blockers(self) -> list[str]:
        """Ids of parameters that are not confirmed. Approval downstream must wait for them."""
        return [p.id for p in self.parameters if not p.confirmed]
