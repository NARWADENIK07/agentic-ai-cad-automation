"""Parameter schemas for the drawing operations (CONTRACTS C5, C13, C15; ADR D-035).

``create_drawing`` · ``add_view`` · ``add_section_view`` · ``add_detail_view`` · ``add_dimension`` · ``export_drawing`` · ``inspect_shape``.

Nothing is defaulted: a missing sheet, standard, scale, view position or dimension kind is
rejected (CLAUDE.md rule 5). ``scale`` is a positive ratio (``0.5`` is 1:2) or the word ``auto``,
which the adapter resolves to the largest standard scale that fits **before** the runtime runs
(the runtime refuses ``auto``). A dimension names a feature by geometry (overall axis in a view,
hole index of the source inspection), never by a CAD object name.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)
from pydantic_core import PydanticCustomError

from cad_engine.schemas.assembly import DocName
from cad_engine.schemas.sketch import Ident, PositiveLength
from engineering.drawing_engine.models import (
    VIEW_ID_PATTERN,
    STANDARD_SCALES,
    DetailRatio,
    DimensionKind,
    SheetName,
    Standard,
)

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
MAX_SCALE = 100.0
# C13 runtime protocol. Kept at the F24 values: ``left`` joins it only when the FreeCAD runtime maps it
# (F33 Step 3 acceptance). Until then a request with ``left`` is refused here, not inside FreeCAD.
RuntimeViewDirection = Literal["front", "top", "right", "isometric"]


def _object_name(value: str) -> str:
    """D-S7 naming guard: the TechDraw object of a view is ``view_<view_id>``."""
    if not re.fullmatch(VIEW_ID_PATTERN, value):
        raise PydanticCustomError(
            "bad_object_name",
            "view id must match ^[a-z][a-z0-9_]{0,31}$ (TechDraw object view_<id>)",
        )
    return value


ViewId = Annotated[str, AfterValidator(_object_name)]


class SheetPoint(BaseModel):
    """A point on the sheet in mm from its lower-left corner. Both coordinates are required."""

    model_config = _STRICT
    x: PositiveLength
    y: PositiveLength


class CreateDrawingParams(BaseModel):
    """``create_drawing``: a new drawing document for the part document ``source_document``.

    The part is only read; its sha256 is stored in the drawing. ``scale`` is a ratio or ``auto``
    (then ``views`` lists the directions the sheet must hold, so the fit can be computed).
    """

    model_config = _STRICT
    source_document: DocName
    sheet: SheetName
    standard: Standard
    scale: float | Literal["auto"]
    # F33 D-048 (breaking, required): no default, so no engineering value is invented (rule 5).
    # ASME is third-angle only (D-046).
    projection: Literal["first_angle", "third_angle"]
    views: list[RuntimeViewDirection] | None = None
    title: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _projection_rules(self) -> CreateDrawingParams:
        if self.standard == "ASME" and self.projection != "third_angle":
            raise ValueError("ASME drawings are third-angle only")
        return self

    @model_validator(mode="after")
    def _scale_rules(self) -> CreateDrawingParams:
        if isinstance(self.scale, str):
            if not self.views:
                raise ValueError("scale 'auto' needs the list of views to fit")
        elif not (0 < self.scale <= MAX_SCALE) or self.scale != self.scale:
            raise ValueError(f"scale must be a ratio above 0 and at most {MAX_SCALE:g}")
        return self


class AddViewParams(BaseModel):
    """``add_view``: one orthographic or isometric view of the source part at the sheet scale."""

    model_config = _STRICT
    # D-S7 naming guard: the TechDraw object of this view is ``view_<view_id>``. Refused before any
    # FreeCAD process starts, with the reason ``bad_object_name``.
    view_id: ViewId
    direction: RuntimeViewDirection
    position: SheetPoint
    # F33 D-048 (breaking, required). False keeps the F24 output (no hidden lines drawn).
    show_hidden: StrictBool


class SectionCut(BaseModel):
    """A cut plane through the measured axis of source hole ``hole_index``; ``axis`` is its normal."""

    model_config = _STRICT
    hole_index: int = Field(ge=0, le=10000)
    axis: Literal["x", "y", "z"]


class AddSectionViewParams(BaseModel):
    """``add_section_view`` (F33 stage b, ADR D-048): a full section at the sheet scale.

    The cut line is drawn on ``base_view``, which must show the plane edge-on.
    """

    model_config = _STRICT
    view_id: ViewId
    base_view: ViewId
    cut: SectionCut
    label: str = Field(pattern=r"^[A-Z]$")
    position: SheetPoint


class DetailAnchor(BaseModel):
    """The measured source hole a detail view is centered on (order of ``inspect_document`` holes)."""

    model_config = _STRICT
    hole_index: int = Field(ge=0, le=10000)


class AddDetailViewParams(BaseModel):
    """``add_detail_view`` (F33 stage c, ADR D-048): a round piece of ``base_view``, enlarged.

    ``ratio`` is relative to the real part (ISO 5455): 5 draws a 1.5 mm hole 7.5 mm wide, whatever the
    sheet scale. ``radius_mm`` is the radius of the detail circle in part mm.
    """

    model_config = _STRICT
    view_id: ViewId
    base_view: ViewId
    anchor: DetailAnchor
    radius_mm: float = Field(gt=0, le=1e6)
    ratio: DetailRatio
    label: str = Field(pattern=r"^[A-Z]$")
    position: SheetPoint


class AddDimensionParams(BaseModel):
    """``add_dimension``: one dimension on a view, chosen by geometry.

    * ``length``: the overall extent of the view along ``axis`` (``x`` or ``y`` of the view).
    * ``diameter``: the circle of the source hole number ``hole_index`` (order of ``inspect_document`` holes).
    * ``position``: the distance of that hole's center from the lower-left corner of the view along ``axis``.
    * ``depth``: the bore length of that hole, only on a section view cut through its axis.

    ``expected_mm`` is optional: the value the plan says the model has. When given, the runtime
    also checks the drawn value against it (a deliberately wrong expectation fails the call).
    """

    model_config = _STRICT
    dimension_id: Ident
    view_id: Ident
    kind: DimensionKind
    axis: Literal["x", "y"] | None = None
    hole_index: int | None = Field(default=None, ge=0, le=10000)
    expected_mm: float | None = Field(default=None, ge=0, le=1e6)

    @model_validator(mode="after")
    def _kind_rules(self) -> AddDimensionParams:
        if self.kind == "length" and (self.axis is None or self.hole_index is not None):
            raise ValueError("a length dimension needs an axis and no hole_index")
        if self.kind == "diameter" and (
            self.hole_index is None or self.axis is not None
        ):
            raise ValueError("a diameter dimension needs a hole_index and no axis")
        if self.kind == "position" and (self.axis is None or self.hole_index is None):
            raise ValueError("a position dimension needs an axis and a hole_index")
        if self.kind == "depth" and (self.hole_index is None or self.axis is not None):
            raise ValueError("a depth dimension needs a hole_index and no axis")
        return self


class InspectShapeParams(BaseModel):
    """``inspect_shape``: read-only measurements of the source document's one solid. Takes no parameters."""

    model_config = _STRICT


class ExportDrawingParams(BaseModel):
    """``export_drawing``: write the drawing to ``<workspace>/exports/<name>.<svg|pdf>``; never overwrites."""

    model_config = _STRICT
    # F33 D-048: DXF is written by TechDraw in the runtime, copied and re-read by the app.
    format: Literal["SVG", "PDF", "DXF"]
    name: DocName


# C8 ``formats.drawing_export``: the values ``ExportDrawingParams.format`` accepts.
DRAWING_EXPORT_FORMATS: tuple[str, ...] = ("SVG", "PDF", "DXF")

DRAWING_PARAMS: dict[str, type[BaseModel]] = {
    "create_drawing": CreateDrawingParams,
    "add_view": AddViewParams,
    "add_section_view": AddSectionViewParams,
    "add_detail_view": AddDetailViewParams,
    "add_dimension": AddDimensionParams,
    "export_drawing": ExportDrawingParams,
    "inspect_shape": InspectShapeParams,
}
DRAWING_OPERATIONS: tuple[str, ...] = tuple(DRAWING_PARAMS)
# Read-only: ``export_drawing`` writes its file outside the document; ``inspect_shape`` only measures a part.
DRAWING_READ_ONLY: tuple[str, ...] = ("export_drawing", "inspect_shape")
# No source document: starts a new one (the part is named inside the parameters).
DRAWING_NEW_DOCUMENT: tuple[str, ...] = ("create_drawing",)


def normalize_drawing_params(operation: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate ``params`` of a drawing operation; return the runtime payload (mm).

    Raises:
        KeyError: ``operation`` is not a drawing operation.
        pydantic.ValidationError: any schema violation (missing sheet or scale, null position, ...).
    """
    return (
        DRAWING_PARAMS[operation]
        .model_validate(params)
        .model_dump(mode="json", exclude_none=True)
    )


__all__ = [
    "DRAWING_EXPORT_FORMATS",
    "DRAWING_NEW_DOCUMENT",
    "DRAWING_OPERATIONS",
    "DRAWING_PARAMS",
    "DRAWING_READ_ONLY",
    "STANDARD_SCALES",
    "AddDetailViewParams",
    "AddDimensionParams",
    "AddSectionViewParams",
    "DetailAnchor",
    "SectionCut",
    "AddViewParams",
    "CreateDrawingParams",
    "ExportDrawingParams",
    "InspectShapeParams",
    "SheetPoint",
    "normalize_drawing_params",
]
