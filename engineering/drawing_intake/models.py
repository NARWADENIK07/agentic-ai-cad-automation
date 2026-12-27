"""Drawing intake records (F25, ADR D-036). Pure data; lengths in millimetres, locations in page fractions."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ItemKind = Literal["length", "diameter", "radius", "scale", "unit_note"]
ItemStatus = Literal["ok", "uncertain", "conflict", "rejected"]
BoxSource = Literal["pdf_text", "ocr"]

CONFIDENCE_FLOOR = 0.85  # OCR text below this is uncertain (ADR D-036)


class TextBox(BaseModel):
    """One piece of text found on a page.

    ``x``, ``y`` (top-left, y measured from the top), ``w``, ``h`` are fractions of the page (0..1). For vector
    PDF text the box is an estimate from the text origin and font size. ``confidence`` is the engine's belief
    that the *characters* are right (1.0 for vector text); it says nothing about what the number means.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    page: int = Field(ge=1)
    x: float
    y: float
    w: float
    h: float
    confidence: float = Field(ge=0.0, le=1.0)
    source: BoxSource


class InterpretedItem(BaseModel):
    """A candidate value read from the drawing. Uncertain items are marked, never resolved silently.

    ``value_mm`` is null when the reading is not trustworthy (merged labels, unknown unit). ``candidates`` lists
    the readings that fit when the text is ambiguous. ``field`` and ``critical`` are set by role assignment.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: ItemKind
    raw_text: str
    value_mm: float | None = None
    count: int | None = None
    page: int = 1
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    confidence: float = 1.0
    source: BoxSource = "pdf_text"
    status: ItemStatus = "ok"
    reasons: list[str] = Field(default_factory=list)
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    field: str | None = None
    critical: bool = False
    confirmed: bool = False


class DrawingInterpretation(BaseModel):
    """Everything read from one drawing, with the source it came from."""

    model_config = ConfigDict(extra="forbid")

    source_name: str
    source_sha256: str
    pages: int = 1
    unit: str | None = None
    items: list[InterpretedItem] = Field(default_factory=list)
    ignored_text_count: int = 0
    notes: list[str] = Field(default_factory=list)
    engine: dict[str, str] = Field(default_factory=dict)
    places_shown: bool = Field(
        default=True,
        description="False when the places cannot be marked on the page as a viewer shows it (F34).",
    )

    @property
    def pending_ids(self) -> list[str]:
        """Items that block building: every dimension item that is not ok or is critical, until confirmed.

        A critical item (one that feeds a requirement) stays pending even when it reads clean, so an unflagged
        misread (a diameter whose sign was lost) is still seen by a person. Rejected items never block.
        """
        return [
            i.id
            for i in self.items
            if i.kind in ("length", "diameter", "radius")
            and i.status != "rejected"
            and not i.confirmed
            and (i.status != "ok" or i.critical)
        ]

    @property
    def ready(self) -> bool:
        """True only when nothing is pending."""
        return not self.pending_ids
