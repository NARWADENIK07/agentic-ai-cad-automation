"""DrawingSpec v1: the strict request for a drawing built from a part revision (F33, C22, ADR D-046).

Pure Python: no CAD library, no database. Every field is validated when the spec is built. There is
no default projection: the caller must state ``first_angle`` or ``third_angle`` (rule 5). Units: lengths
in mm, ``scale`` a ratio (0.5 means 1:2) or ``"auto"``, ``radius_mm`` in mm.
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from engineering.drawing_engine.models import (
    HOLE_LIMIT_NOT_STORED,
    LAYOUT_RULES,
    LAYOUT_RULES_NOT_STORED,
    MAX_HOLES_DIMENSIONED,
    Projection,
    SheetName,
    Standard,
    ViewDirection,
    ViewKind,
)

DRAWING_SPEC_VERSION = "1"

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
_VIEW_ID = r"^[a-z][a-z0-9_]{0,63}$"
_SHA256 = r"^[0-9a-f]{64}$"
_LABEL = r"^[A-Z]$"

__all__ = [
    "DRAWING_SPEC_VERSION",
    "CutSpec",
    "DrawingSpec",
    "ViewSpec",
]


class CutSpec(BaseModel):
    """A section plane: its normal ``axis`` through the measured centre of ``feature``."""

    model_config = _STRICT

    axis: Literal["x", "y", "z"]
    feature: str = Field(min_length=1, max_length=128)


class ViewSpec(BaseModel):
    """One requested view. Which fields are needed depends on ``kind`` (checked below)."""

    model_config = _STRICT

    id: str = Field(pattern=_VIEW_ID)
    kind: ViewKind
    show_hidden: bool
    direction: ViewDirection | None = None
    base_view: str | None = Field(default=None, pattern=_VIEW_ID)
    cut: CutSpec | None = None
    anchor: str | None = Field(default=None, min_length=1, max_length=128)
    radius_mm: float | None = Field(default=None, gt=0)
    # Detail only: the ratio relative to the REAL PART (ISO 5455), not to the parent view.
    scale: float | None = Field(default=None, gt=0)
    label: str | None = Field(default=None, pattern=_LABEL)

    @model_validator(mode="after")
    def _fields_for_kind(self) -> Self:
        """Refuse a view that is missing what its kind needs, or carries what it must not have."""
        if self.kind in ("orthographic", "isometric"):
            if self.direction is None:
                raise ValueError(
                    f"view {self.id!r}: a {self.kind} view needs a direction"
                )
            if self.kind == "isometric" and self.direction != "isometric":
                raise ValueError(
                    f"view {self.id!r}: an isometric view has direction 'isometric'"
                )
            if self.kind == "orthographic" and self.direction == "isometric":
                raise ValueError(
                    f"view {self.id!r}: 'isometric' is a kind, not an orthographic direction"
                )
            extra = {
                "base_view": self.base_view,
                "cut": self.cut,
                "anchor": self.anchor,
                "radius_mm": self.radius_mm,
                "scale": self.scale,
                "label": self.label,
            }
            stray = sorted(k for k, v in extra.items() if v is not None)
            if stray:
                raise ValueError(
                    f"view {self.id!r}: {self.kind} view must not set {stray}"
                )
            return self
        if self.direction is not None:
            raise ValueError(
                f"view {self.id!r}: a {self.kind} view takes its direction from base_view"
            )
        if self.label is None:
            raise ValueError(
                f"view {self.id!r}: a {self.kind} view needs a label letter"
            )
        if self.base_view is None:
            raise ValueError(f"view {self.id!r}: a {self.kind} view needs base_view")
        if self.kind == "section":
            if self.cut is None:
                raise ValueError(f"view {self.id!r}: a section view needs cut")
            if (
                self.anchor is not None
                or self.radius_mm is not None
                or self.scale is not None
            ):
                raise ValueError(
                    f"view {self.id!r}: a section view must not set anchor, radius_mm or scale"
                )
        else:  # detail
            if self.anchor is None or self.radius_mm is None or self.scale is None:
                raise ValueError(
                    f"view {self.id!r}: a detail view needs anchor, radius_mm and scale"
                )
            if self.cut is not None:
                raise ValueError(f"view {self.id!r}: a detail view must not set cut")
        return self


class DrawingSpec(BaseModel):
    """The validated request. ``spec_hash`` identifies the spec exactly, whatever the input key order."""

    model_config = _STRICT

    drawing_spec_version: Literal["1"]
    source_document: str = Field(min_length=1, max_length=256)
    source_revision_id: str = Field(min_length=1, max_length=128)
    source_sha256: str = Field(pattern=_SHA256)
    standard: Standard
    projection: Projection
    sheet: SheetName
    scale: Literal["auto"] | float
    views: list[ViewSpec] = Field(min_length=1)
    title_block: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    layout: dict[str, tuple[float, float]] = Field(default_factory=dict)
    # D-059: how many holes the drawing dimensions. The server sets it for a new drawing; a spec stored without it
    # means 16, and keeps its hash.
    hole_limit: int = Field(
        default=HOLE_LIMIT_NOT_STORED, ge=1, le=MAX_HOLES_DIMENSIONED
    )
    # D-060: how the sheet is drawn. Set and kept like ``hole_limit``; without it 1, the look before D-060.
    layout_rules: int = Field(default=LAYOUT_RULES_NOT_STORED, ge=1, le=LAYOUT_RULES)

    @field_validator("scale")
    @classmethod
    def _scale_positive(cls, value: Literal["auto"] | float) -> Literal["auto"] | float:
        if isinstance(value, float) and not value > 0:
            raise ValueError("scale must be 'auto' or a ratio greater than 0")
        return value

    @model_validator(mode="after")
    def _cross_field_rules(self) -> Self:
        if self.standard == "ASME" and self.projection != "third_angle":
            raise ValueError("ASME drawings are third-angle only")
        ids = [v.id for v in self.views]
        if len(set(ids)) != len(ids):
            raise ValueError("view ids must be unique")
        by_id = {v.id: v for v in self.views}
        labels = [v.label for v in self.views if v.label is not None]
        if len(set(labels)) != len(labels):
            raise ValueError("section and detail labels must be unique")
        for view in self.views:
            if view.base_view is None:
                continue
            base = by_id.get(view.base_view)
            if base is None:
                raise ValueError(
                    f"view {view.id!r}: base_view {view.base_view!r} is not in the spec"
                )
            if base.kind not in ("orthographic", "isometric"):
                raise ValueError(
                    f"view {view.id!r}: base_view must be a plain view, not a {base.kind} view"
                )
            if base.id == view.id:
                raise ValueError(f"view {view.id!r}: a view cannot be its own base")
        return self

    def canonical_json(self) -> str:
        """The spec as canonical JSON: sorted keys, no whitespace, JSON-native values.

        ``hole_limit`` and ``layout_rules`` are left out when they are those of a spec that does not store them, so
        old hashes stay valid.
        """
        data = self.model_dump(mode="json")
        if self.hole_limit == HOLE_LIMIT_NOT_STORED:
            del data["hole_limit"]
        if self.layout_rules == LAYOUT_RULES_NOT_STORED:
            del data["layout_rules"]
        return json.dumps(data, sort_keys=True, separators=(",", ":"))

    @property
    def spec_hash(self) -> str:
        """SHA-256 (64 hex) of ``canonical_json()``."""
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()
