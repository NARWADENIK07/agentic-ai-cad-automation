"""Drawing intake (F25, ADR D-036). Pure: no CAD library, no network, no required third-party package.

* ``models``: ``TextBox``, ``InterpretedItem``, ``DrawingInterpretation``.
* ``parse``: whole-text dimension grammar and the OCR failure rules (lost diameter sign, merged labels, stray glyphs).
* ``assign``, ``confirm``, ``to_requirements``: roles (always critical), human decisions, requirements.
* ``preprocess`` and ``ocr``: optional OpenCV and RapidOCR path (``OcrTextExtractor`` is imported from ``engineering.drawing_intake.ocr``).
* ``extract``: ``TextExtractor`` protocol, ``PdfTextExtractor`` (optional ``pypdf``), ``FakeTextExtractor``.
"""

from engineering.drawing_intake.assign import (
    CRITICAL_FIELDS,
    PLATE_FIELDS,
    RoleProposal,
    assign_roles,
)
from engineering.drawing_intake.confirm import (
    Confirmation,
    apply_confirmations,
    pending_confirmations,
    set_sheet_unit,
)
from engineering.drawing_intake.extract import (
    FakeTextExtractor,
    PdfTextExtractor,
    TextExtractor,
)
from engineering.drawing_intake.models import (
    CONFIDENCE_FLOOR,
    DrawingInterpretation,
    InterpretedItem,
    TextBox,
)
from engineering.drawing_intake.parse import (
    classify_text,
    find_unit_note,
    interpret_boxes,
)
from engineering.drawing_intake.to_requirements import to_requirements

__all__ = [
    "CONFIDENCE_FLOOR",
    "CRITICAL_FIELDS",
    "PLATE_FIELDS",
    "Confirmation",
    "RoleProposal",
    "apply_confirmations",
    "assign_roles",
    "pending_confirmations",
    "set_sheet_unit",
    "to_requirements",
    "DrawingInterpretation",
    "FakeTextExtractor",
    "InterpretedItem",
    "PdfTextExtractor",
    "TextBox",
    "TextExtractor",
    "classify_text",
    "find_unit_note",
    "interpret_boxes",
]
