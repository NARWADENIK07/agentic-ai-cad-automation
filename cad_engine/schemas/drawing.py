"""Parameter schemas for the drawing operations (CONTRACTS C5, C13, C15; ADR D-035).

``create_drawing`` · ``add_view`` · ``add_section_view`` · ``add_detail_view`` · ``add_annotation`` · ``set_title_block`` · ``add_dimension`` · ``export_drawing`` · ``inspect_shape``.

Nothing is defaulted: a missing sheet, standard, scale, view position or dimension kind is
rejected (CLAUDE.md rule 5). ``scale`` is a positive ratio (``0.5`` is 1:2) or the word ``auto``,
which the adapter resolves to the largest standard scale that fits **before** the runtime runs
(the runtime refuses ``auto``). A dimension names a feature by geometry (overall axis in a view,
hole index of the source inspection), never by a CAD object name.
"""

from __future__ import annotations

import re
from datetime import date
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
    LAYOUT_RULES,
    MAX_HOLES_DIMENSIONED,
    VIEW_ID_PATTERN,
    STANDARD_SCALES,
    DetailRatio,
    DimensionKind,
    SheetName,
    Standard,
)
from engineering.drawing_engine.titleblock import (
    MAX_FIELD_LENGTH,
    MAX_NOTE_LENGTH,
    UnsupportedCharacter,
    check_characters,
)

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
MAX_SCALE = 100.0
# C13 runtime protocol. ``left`` joined it in F33 stage d, when the FreeCAD runtime mapped it.
RuntimeViewDirection = Literal["front", "top", "right", "left", "isometric"]


def _object_name(value: str) -> str:
    """D-S7 naming guard: the TechDraw object of a view is ``view_<view_id>``."""
    if not re.fullmatch(VIEW_ID_PATTERN, value):
        raise PydanticCustomError(
            "bad_object_name",
            "view id must match ^[a-z][a-z0-9_]{0,31}$ (TechDraw object view_<id>)",
        )
    return value


ViewId = Annotated[str, AfterValidator(_object_name)]


def _sheet_text(value: str) -> str:
    """Text typed for the sheet: every character must be one the PDF can show (D-048 addendum 4)."""
    try:
        return check_characters(value)
    except UnsupportedCharacter as exc:
        raise PydanticCustomError(
            "unsupported_character", "{text}", {"text": str(exc)}
        ) from exc


def _typed_text(value: str, limit: int) -> str:
    """Stripped text: not empty, within ``limit``, no control characters, characters the PDF can show."""
    text = value.strip()
    if not text:
        raise PydanticCustomError("empty_text", "The text is empty.")
    if len(text) > limit:
        raise PydanticCustomError(
            "text_too_long", "Longer than {limit} characters.", {"limit": limit}
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise PydanticCustomError(
            "control_character", "Control characters are refused."
        )
    return _sheet_text(text)


def _field_text(value: str) -> str:
    return _typed_text(value, MAX_FIELD_LENGTH)


def _note_text(value: str) -> str:
    return _typed_text(value, MAX_NOTE_LENGTH)


def _iso_date(value: str) -> str:
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise PydanticCustomError("bad_date", "The date must be a real date, YYYY-MM-DD.")


FieldText = Annotated[str, AfterValidator(_field_text)]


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
    title: Annotated[str, AfterValidator(_sheet_text)] | None = Field(
        default=None, max_length=120
    )
    # D-059: stored in the drawing. Without it the drawing has no stored limit, which means 16.
    hole_limit: int | None = Field(default=None, ge=1, le=MAX_HOLES_DIMENSIONED)
    # D-060: stored the same way. Without it the sheet is drawn by rules 1.
    layout_rules: int | None = Field(default=None, ge=1, le=LAYOUT_RULES)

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

    ``hole_indexes`` (D-056) replaces ``hole_index`` for one ``diameter`` callout of several identical holes
    (``4× Ø8``) or one ``position`` that several holes share. The runtime measures every listed hole and refuses
    one that differs; the count is what it measured, never a number from the caller.

    ``expected_mm`` is optional: the value the plan says the model has. When given, the runtime
    also checks the drawn value against it (a deliberately wrong expectation fails the call).
    """

    model_config = _STRICT
    dimension_id: Ident
    view_id: Ident
    kind: DimensionKind
    axis: Literal["x", "y"] | None = None
    hole_index: int | None = Field(default=None, ge=0, le=10000)
    hole_indexes: list[Annotated[int, Field(ge=0, le=10000)]] | None = Field(
        default=None, min_length=1, max_length=MAX_HOLES_DIMENSIONED
    )
    expected_mm: float | None = Field(default=None, ge=0, le=1e6)

    @model_validator(mode="after")
    def _kind_rules(self) -> AddDimensionParams:
        if self.hole_indexes is not None:
            if self.hole_index is not None:
                raise ValueError("give hole_index or hole_indexes, not both")
            if self.kind not in ("diameter", "position"):
                raise ValueError("hole_indexes is for a diameter or a position")
            if len(set(self.hole_indexes)) != len(self.hole_indexes):
                raise ValueError("hole_indexes must not repeat a hole")
            if (self.kind == "position") != (self.axis is not None):
                raise ValueError(
                    "a position dimension needs an axis, a diameter dimension has none"
                )
            return self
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


class AddAnnotationParams(BaseModel):
    """``add_annotation`` (F33 stage d, D-048 addendum 4).

    * ``note``: one line of ``text`` for the notes block, typed by a person.
    * ``center_marks``: a mark on every hole that ``view_id`` shows as a circle.
    """

    model_config = _STRICT
    kind: Literal["note", "center_marks"]
    text: Annotated[str, AfterValidator(_note_text)] | None = None
    view_id: ViewId | None = None

    @model_validator(mode="after")
    def _kind_rules(self) -> AddAnnotationParams:
        if self.kind == "note" and (self.text is None or self.view_id is not None):
            raise ValueError("a note needs a text and no view_id")
        if self.kind == "center_marks" and (
            self.view_id is None or self.text is not None
        ):
            raise ValueError("center marks need a view_id and no text")
        return self


class TitleBlockFields(BaseModel):
    """The fields a person or the project gives. Nothing is defaulted here except by leaving it out.

    ``source_part`` and ``source_sha256`` are not accepted: they come from the drawing document. Scale, sheet,
    projection, standard and units are computed.
    """

    model_config = _STRICT
    title: FieldText
    drawing_number: FieldText
    revision: FieldText
    legal_owner: FieldText
    creator: FieldText
    document_type: FieldText
    date_of_issue: Annotated[str, AfterValidator(_iso_date)]
    source_revision: FieldText
    general_tolerance: (
        Literal["ISO 2768-f", "ISO 2768-m", "ISO 2768-c", "ISO 2768-v", "Not specified"]
        | None
    ) = None
    material: FieldText | None = None
    approved_by: FieldText | None = None


class SetTitleBlockParams(BaseModel):
    """``set_title_block`` (F33 stage d): the generated title block. A second call replaces the first."""

    model_config = _STRICT
    fields: TitleBlockFields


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
    "add_annotation": AddAnnotationParams,
    "set_title_block": SetTitleBlockParams,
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
    "AddAnnotationParams",
    "AddDetailViewParams",
    "AddDimensionParams",
    "AddSectionViewParams",
    "DetailAnchor",
    "SectionCut",
    "AddViewParams",
    "CreateDrawingParams",
    "ExportDrawingParams",
    "InspectShapeParams",
    "SetTitleBlockParams",
    "SheetPoint",
    "TitleBlockFields",
    "normalize_drawing_params",
]
