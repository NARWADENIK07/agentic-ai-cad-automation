"""Drawing model shared by the planner, the verifier and the SVG and PDF writers (F24, ADR D-035).

Pure Python: no CAD library, no database, no FreeCAD process. Units: lengths in mm, scale as a
ratio (0.5 means 1:2, 2.0 means 2:1), angles in degrees. The CAD runtime hands the app a plain
dict of this shape (``DrawingModel.model_validate``); the app renders and verifies it itself.

Coordinates: a view holds its edges in **view units** (model mm, unscaled, Y up, centered on the
view's bounding box). The sheet position of a view (``center_mm``) is in sheet mm, origin at the
lower-left corner of the sheet, Y up. A drawn length is ``model length * scale``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)

SheetName = Literal["A4", "A3", "A2", "A1", "A0"]
Standard = Literal["ISO", "ASME"]
# "left" added by the D-046 amendment (F33). Older readers reject unknown values; see the ADR.
ViewDirection = Literal["front", "top", "right", "left", "isometric"]
# F33 (ADR D-046). A projection is stated on the sheet; F24 output was third-angle for both standards.
Projection = Literal["first_angle", "third_angle"]
ViewKind = Literal["orthographic", "isometric", "section", "detail"]
# "depth" (F33, ADR D-047): the length of a hole's bore, only on a section view.
DimensionKind = Literal["length", "diameter", "position", "depth"]
DimensionSource = Literal["feature_parameter", "measured", "derived"]

# Declared scale of a detail view (F33, ADR D-047), relative to the real part.
DetailRatio = Literal[2, 5, 10]

# Landscape sheet sizes in mm (width, height).
SHEET_SIZES_MM: dict[str, tuple[float, float]] = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}
FRAME_MARGIN_MM = 10.0  # border between the sheet edge and the drawing frame
TITLE_BLOCK_HEIGHT_MM = 20.0  # reserved strip inside the frame, bottom
# Notes block, top left inside the frame (F33): the heading's baseline sits NOTES_HEAD_MM below the frame top,
# the first note NOTES_FIRST_MM below it, then one line every NOTES_STEP_MM.
NOTES_HEAD_MM = 5.0
NOTES_FIRST_MM = 9.0
NOTES_STEP_MM = 4.0
NOTES_CLEAR_MM = 2.0  # below the last baseline
CAPTION_MM = 6.0  # a view's own caption reaches this far above its box
# Standard drawing scales (ISO 5455), largest first. Only these are ever chosen automatically.
STANDARD_SCALES: tuple[float, ...] = (
    10.0,
    5.0,
    2.0,
    1.0,
    1 / 2,
    1 / 5,
    1 / 10,
    1 / 20,
    1 / 50,
    1 / 100,
    1 / 200,
)
MAX_HOLES_DIMENSIONED = 32  # of a new drawing (D-059)
# A drawing without a stored limit was made with this one. It is planned, checked and exported with it for ever.
HOLE_LIMIT_NOT_STORED = 16
# How the app draws a sheet (D-060). 1: as before D-060, also for a drawing that stores none. 2: hole callouts stand
# outside the part, and the label check also looks at the part's edges. 3: in the DXF every dimension and note stands
# where the sheet has it (D-061). A new look gets the next number.
LAYOUT_RULES = 3
LAYOUT_RULES_NOT_STORED = 1
SCALE_TOLERANCE = 1e-6
# F33 D-S7 naming guard. Every TechDraw object is named ``view_<id>``; the id part must match this
# pattern, so the full object name matches ``^view_[a-z][a-z0-9_]{0,31}$``. Uppercase letters are
# refused because a saved TechDraw object named ``detA`` or ``dA`` crashed FreeCAD on reopen (Open issue F33-S7).
VIEW_ID_PATTERN = r"^[a-z][a-z0-9_]{0,31}$"


def scale_label(scale: float) -> str:
    """``0.5`` -> ``"1:2"``, ``2.0`` -> ``"2:1"``, ``1.0`` -> ``"1:1"``."""
    if scale >= 1:
        return f"{scale:g}:1"
    return f"1:{1 / scale:g}"


def scale_from_label(label: str) -> float:
    """The ratio of a ``scale_label``: ``"1:2"`` -> ``0.5``."""
    drawn, real = label.split(":")
    return float(drawn) / float(real)


def frame_rect(sheet: str) -> tuple[float, float, float, float]:
    """Drawing frame ``(x0, y0, x1, y1)`` in sheet mm."""
    w, h = SHEET_SIZES_MM[sheet]
    return (FRAME_MARGIN_MM, FRAME_MARGIN_MM, w - FRAME_MARGIN_MM, h - FRAME_MARGIN_MM)


def notes_height(note_count: int) -> float:
    """Height in mm of the strip the notes block takes at the top of the frame; 0 without notes."""
    if note_count <= 0:
        return 0.0
    return NOTES_FIRST_MM + (note_count - 1) * NOTES_STEP_MM + NOTES_CLEAR_MM


def usable_rect(sheet: str, note_count: int = 0) -> tuple[float, float, float, float]:
    """Area for views, ``(x0, y0, x1, y1)`` in sheet mm: above the title block and below the notes."""
    x0, y0, x1, y1 = frame_rect(sheet)
    return (x0, y0 + TITLE_BLOCK_HEIGHT_MM, x1, y1 - notes_height(note_count))


class Box2D(BaseModel):
    model_config = _STRICT
    min: tuple[float, float]
    max: tuple[float, float]

    @property
    def width(self) -> float:
        return self.max[0] - self.min[0]

    @property
    def height(self) -> float:
        return self.max[1] - self.min[1]


class CutLine(BaseModel):
    """Where a section cuts its base view (ADR D-047): ends in base view units, a capital letter, and the
    viewing direction as a unit vector in the base view."""

    model_config = _STRICT
    p1: tuple[float, float]
    p2: tuple[float, float]
    label: str = Field(pattern=r"^[A-Z]$")
    arrows: tuple[float, float]


class DetailCircle(BaseModel):
    """Which part of a base view a detail view enlarges (ADR D-047): center and radius in base view units, the
    detail view's label, and the declared ratio. The ratio is relative to the real part (ISO 5455), not to the
    base view."""

    model_config = _STRICT
    center: tuple[float, float]
    radius_mm: float = Field(gt=0)
    label: str = Field(pattern=r"^[A-Z]$")
    ratio: DetailRatio


class CenterMark(BaseModel):
    """A cross at the center of a hole seen as a circle (D-048 addendum 4), in view units."""

    model_config = _STRICT
    center: tuple[float, float]
    radius_mm: float = Field(gt=0)
    hole_index: int = Field(ge=0)


class ViewModel(BaseModel):
    """One projected view. ``edges`` are polylines of visible edges (view units, discretized)."""

    model_config = _STRICT
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    direction: ViewDirection
    scale: float = Field(gt=0)
    center_mm: tuple[float, float]
    bounds: Box2D
    edges: list[list[tuple[float, float]]] = Field(default_factory=list)
    # F33 (ADR D-046). Optional on read: F24-era data has none of these and loads unchanged.
    kind: ViewKind = "orthographic"
    label: str | None = None
    hidden_edges: list[list[tuple[float, float]]] = Field(default_factory=list)
    # F33 stage b (ADR D-047 and addendum 1). Only on kind ``section``; optional on read.
    base_view: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    cut_line: CutLine | None = None
    # Closed loops of the cut face: outer loops counter-clockwise, holes clockwise. From the ``Part`` slice.
    hatch: list[list[tuple[float, float]]] = Field(default_factory=list)
    expected_cut_area_mm2: float | None = Field(default=None, gt=0)
    # Points between the drawn edges where the solid has material on the cut plane (``isInside``).
    cut_material_points: list[tuple[float, float]] = Field(default_factory=list)
    # F33 stage c (ADR D-047). Carried by the base view, not by the detail view; optional on read.
    detail_circle: DetailCircle | None = None
    # F33 stage d (D-048 addendum 4). Drawn by the app; optional on read.
    center_marks: list[CenterMark] = Field(default_factory=list)

    @model_validator(mode="after")
    def _section_fields(self) -> ViewModel:
        if (self.cut_line is None) != (self.base_view is None):
            raise ValueError("cut_line and base_view come together")
        used = (
            self.base_view is not None
            or self.hatch
            or self.expected_cut_area_mm2 is not None
            or self.cut_material_points
        )
        if used and self.kind != "section":
            raise ValueError("only a section view has cut data")
        if self.detail_circle is not None and self.kind != "orthographic":
            raise ValueError("only an orthographic view carries a detail circle")
        if self.center_marks and self.kind != "orthographic":
            raise ValueError("only an orthographic view carries center marks")
        return self

    def caption(self, ratio: float | None = None) -> str:
        """The text above the view: ``A-A`` (section), ``A (5:1)`` (detail, declared ``ratio``) or the direction."""
        if self.kind == "section" and self.label:
            return f"{self.label}-{self.label}"
        if self.kind == "detail" and self.label:
            return f"{self.label} ({scale_label(ratio)})" if ratio else self.label
        return self.direction.upper()

    def sheet_bounds(self) -> Box2D:
        """Bounding box of the drawn view in sheet mm (scaled, at its sheet position)."""
        w, h = self.bounds.width * self.scale, self.bounds.height * self.scale
        cx, cy = self.center_mm
        return Box2D(min=(cx - w / 2, cy - h / 2), max=(cx + w / 2, cy + h / 2))


class DimensionModel(BaseModel):
    """One dimension. ``value_mm`` is what the drawing shows; the app compares it with the model.

    ``p1``/``p2`` are the measured points in view units: the two ends of a ``length`` or
    ``position`` dimension, and for a ``diameter`` the circle center (``p1``) and a rim point (``p2``).
    ``axis`` is ``x`` or ``y`` in the view for length, position and depth dimensions.
    """

    model_config = _STRICT
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    view: str
    kind: DimensionKind
    axis: Literal["x", "y"] | None = None
    value_mm: float
    source: DimensionSource
    p1: tuple[float, float]
    p2: tuple[float, float]
    # D-056, optional on read: the holes this one dimension stands for, and how many were measured.
    hole_indexes: list[int] | None = None
    count: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _axis_rule(self) -> DimensionModel:
        if self.kind != "diameter" and self.axis is None:
            raise ValueError("a length, position or depth dimension needs an axis")
        if (self.hole_indexes is None) != (self.count is None):
            raise ValueError("hole_indexes and count belong together")
        if self.hole_indexes is not None and (
            self.kind not in ("diameter", "position")
            or self.count != len(set(self.hole_indexes))
            or self.count != len(self.hole_indexes)
        ):
            raise ValueError(
                "hole_indexes needs a diameter or a position, and a count of its different holes"
            )
        return self

    def text_for(self, standard: Standard) -> str:
        """The text on a sheet of ``standard``: ``4× Ø8`` for a grouped callout, else ``text``."""
        if self.kind == "diameter" and self.count is not None:
            from engineering.drawing_engine.standards import hole_callout

            return hole_callout(standard, self.count, self.value_mm)
        return self.text

    @property
    def text(self) -> str:
        """The text of a dimension that stands for one feature: ``120.00``, or ``Ø6.00`` for a diameter."""
        return (
            f"Ø{self.value_mm:.2f}"
            if self.kind == "diameter"
            else f"{self.value_mm:.2f}"
        )


def detail_bases(views: list[ViewModel]) -> dict[str, ViewModel]:
    """Detail view id -> the view that carries its detail circle (matched by label)."""
    carriers = {v.detail_circle.label: v for v in views if v.detail_circle}
    return {
        v.id: carriers[v.label]
        for v in views
        if v.kind == "detail" and v.label in carriers
    }


class SkippedItem(BaseModel):
    """A dimension that was not made, with the reason. Never silent."""

    model_config = _STRICT
    id: str
    reason: str


class DrawingModel(BaseModel):
    model_config = _STRICT
    title: str = Field(max_length=120)
    source_document: str
    source_sha256: str
    sheet: SheetName
    standard: Standard
    scale: float = Field(gt=0)
    units: Literal["mm"] = "mm"
    views: list[ViewModel] = Field(default_factory=list)
    dimensions: list[DimensionModel] = Field(default_factory=list)
    skipped: list[SkippedItem] = Field(default_factory=list)
    # F33 (ADR D-046). Optional on read. ``projection`` defaults to third-angle because that is what
    # F24 always drew (audit K-2), not a value invented for a new drawing.
    projection: Projection = "third_angle"
    # D-057. True when the document records its projection. Without a record the default above is only what F24
    # drew: the sheet then states nothing and its arrangement is not judged, as before.
    projection_stated: bool = False
    title_block: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    spec_hash: str | None = None
    # D-059: how many holes this drawing dimensions, as stored in it.
    hole_limit: int = Field(
        default=HOLE_LIMIT_NOT_STORED, ge=1, le=MAX_HOLES_DIMENSIONED
    )
    layout_rules: int = Field(default=LAYOUT_RULES_NOT_STORED, ge=1, le=LAYOUT_RULES)

    @property
    def grouped(self) -> bool:
        """True for a drawing made with grouped hole callouts (D-056); an older one has no ``hole_indexes``."""
        return any(d.hole_indexes is not None for d in self.dimensions)

    @model_validator(mode="after")
    def _view_references(self) -> DrawingModel:
        views = {v.id: v for v in self.views}
        for v in self.views:
            if v.base_view is None:
                continue
            base = views.get(v.base_view)
            if base is None or base is v or base.kind != "orthographic":
                raise ValueError(
                    f"view {v.id!r}: base_view must name another orthographic view"
                )
        labels = [v.label for v in self.views if v.kind == "detail"]
        for v in self.views:
            if v.detail_circle and labels.count(v.detail_circle.label) != 1:
                raise ValueError(
                    f"view {v.id!r}: detail_circle must name one detail view by its label"
                )
        for d in self.dimensions:
            if d.kind == "depth" and (
                d.view not in views or views[d.view].kind != "section"
            ):
                raise ValueError(f"dimension {d.id!r}: a depth needs a section view")
        return self
