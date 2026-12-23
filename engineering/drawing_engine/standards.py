"""Drawing standards: projection arrangement, callout text, and which projection a standard allows (F33 2b).

Pure Python. Units: mm. The arrangement is the position of the plan (top) view and the right-side view
relative to the front view on the sheet:

* first-angle (ISO 5456-2): the top view is **below** the front view; the right-side view is **left** of
  the front view. (TechDraw ``DrawProjGroup`` places views the same way in the F33 spike: Top at -60 mm
  below Front, Right at -115 mm to the left.)
* third-angle: the top view is **above** the front view; the right-side view is **right** of the front view.

The projection symbol (ISO 5456-2 figure 4) is **not** drawn here. Its orientation is not confirmed
from the standard text available to the project; it waits for the owner's check (Open issues F33-SYMBOL).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from engineering.drawing_engine.models import Projection, Standard

TopSide = Literal["below_front", "above_front"]
SideSide = Literal["left_of_front", "right_of_front"]


@dataclass(frozen=True)
class Arrangement:
    """Where the plan (top) and right-side views go relative to the front view."""

    projection: Projection
    top: TopSide
    right_side: SideSide
    left_side: SideSide


ARRANGEMENTS: dict[Projection, Arrangement] = {
    "first_angle": Arrangement(
        "first_angle",
        top="below_front",
        right_side="left_of_front",
        left_side="right_of_front",
    ),
    "third_angle": Arrangement(
        "third_angle",
        top="above_front",
        right_side="right_of_front",
        left_side="left_of_front",
    ),
}


def arrangement(projection: Projection) -> Arrangement:
    """The sheet arrangement for ``projection``. Raises ``KeyError`` for any other value."""
    return ARRANGEMENTS[projection]


def default_projection(standard: Standard) -> Projection:
    """The projection to suggest for ``standard``: ISO first-angle, ASME third-angle (D-057).

    A suggestion only. Every request states its projection; nothing fills it in (CLAUDE.md rule 5).
    """
    return "third_angle" if standard == "ASME" else "first_angle"


def projection_allowed(standard: Standard, projection: Projection) -> bool:
    """ISO offers both methods; ASME is third-angle only (ASME Y14.3)."""
    if standard == "ASME":
        return projection == "third_angle"
    return projection in ("first_angle", "third_angle")


def hole_callout(standard: Standard, count: int, diameter_mm: float) -> str:
    """Callout text for holes of one diameter: ``4× Ø8`` (ISO) or ``4X Ø8`` (ASME).

    A single hole carries no multiplier. The diameter has at most 2 decimals and no trailing zeros (``8``,
    ``6.5``, ``3.33``) and never a decimal comma. Raises ``ValueError`` for a count below 1 or a diameter at or below 0.
    """
    if count < 1:
        raise ValueError("a hole callout needs a count of at least 1")
    if not diameter_mm > 0:
        raise ValueError("a hole callout needs a diameter greater than 0")
    diameter = "Ø" + f"{diameter_mm:.2f}".rstrip("0").rstrip(".")
    if count == 1:
        return diameter
    times = "×" if standard == "ISO" else "X"
    return f"{count}{times} {diameter}"


PROJECTION_LABELS: dict[Projection, str] = {
    "first_angle": "FIRST ANGLE PROJECTION",
    "third_angle": "THIRD ANGLE PROJECTION",
}


def projection_label(projection: Projection) -> str:
    """The text label for the title block (F33 2e draws it). The graphic symbol is not drawn yet (F33-SYMBOL)."""
    return PROJECTION_LABELS[projection]
