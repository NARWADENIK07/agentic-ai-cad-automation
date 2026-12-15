"""Drawing intake (F25, ADR D-036). Pure: no CAD library, no network, no required third-party package.

* ``models``: ``TextBox``, ``InterpretedItem``, ``DrawingInterpretation``.
* ``parse``: whole-text dimension grammar and the OCR failure rules (lost diameter sign, merged labels, stray glyphs).
* ``extract``: ``TextExtractor`` protocol, ``PdfTextExtractor`` (optional ``pypdf``), ``FakeTextExtractor``.
"""

from engineering.drawing_intake.extract import FakeTextExtractor, PdfTextExtractor, TextExtractor
from engineering.drawing_intake.models import (
    CONFIDENCE_FLOOR,
    DrawingInterpretation,
    InterpretedItem,
    TextBox,
)
from engineering.drawing_intake.parse import classify_text, find_unit_note, interpret_boxes

__all__ = [
    "CONFIDENCE_FLOOR", "DrawingInterpretation", "FakeTextExtractor", "InterpretedItem", "PdfTextExtractor",
    "TextBox", "TextExtractor", "classify_text", "find_unit_note", "interpret_boxes",
]
