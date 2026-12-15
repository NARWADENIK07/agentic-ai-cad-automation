"""Text extractors (F25, ADR D-036). A ``TextExtractor`` turns file bytes into ``TextBox`` records.

``PdfTextExtractor`` reads the text layer of a vector PDF (needs ``pypdf``, optional). OCR lives in ``ocr.py``
and is imported lazily. Extractors never execute anything found in the file.
"""

from __future__ import annotations

import io
from typing import Protocol

from common.errors import CADError, ErrorCode
from engineering.drawing_intake.models import TextBox

MAX_PAGES_READ = 1
MAX_BOXES = 2000


class TextExtractor(Protocol):
    """Bytes of a drawing to text boxes. Raises ``CADError`` with ``details.reason`` on failure."""

    name: str

    def extract(self, data: bytes) -> list[TextBox]: ...


def _fail(code: ErrorCode, reason: str, message: str) -> CADError:
    return CADError(code, message, details={"reason": reason})


class PdfTextExtractor:
    """Vector PDF text with estimated boxes (origin and font size). Page 1 only."""

    name = "pypdf"

    def extract(self, data: bytes) -> list[TextBox]:
        if not data.lstrip()[:5].startswith(b"%PDF-"):
            raise _fail(
                ErrorCode.INVALID_PARAMETERS,
                "unsupported_format",
                "The file is not a PDF.",
            )
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # optional extra (requirements-vision.txt)
            raise _fail(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                "engine_missing",
                "PDF reading needs the optional package pypdf.",
            ) from exc
        try:
            reader = PdfReader(io.BytesIO(data))
            page = reader.pages[0]
            width, height = float(page.mediabox.width), float(page.mediabox.height)
        except Exception as exc:  # pypdf raises many types on damaged files
            raise _fail(
                ErrorCode.INVALID_PARAMETERS, "unreadable", "The PDF could not be read."
            ) from exc
        if width <= 0 or height <= 0:
            raise _fail(
                ErrorCode.INVALID_PARAMETERS, "unreadable", "The PDF page has no size."
            )
        boxes: list[TextBox] = []

        def visit(
            text: str, cm: list[float], tm: list[float], _font: object, size: float
        ) -> None:
            stripped = text.strip()
            if not stripped or len(boxes) >= MAX_BOXES:
                return
            # user-space origin of the text: text matrix composed with the current matrix
            ox = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            oy = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            fs = abs(size * (tm[3] or 1.0) * (cm[3] or 1.0)) or 10.0
            bw = min(len(stripped) * fs * 0.55 / width, 1.0)
            x = min(max(ox / width, 0.0), 1.0)
            y = min(max(1.0 - (oy + fs) / height, 0.0), 1.0)
            boxes.append(
                TextBox(
                    text=stripped,
                    page=1,
                    x=x,
                    y=y,
                    w=bw,
                    h=min(fs / height, 1.0),
                    confidence=1.0,
                    source="pdf_text",
                )
            )

        try:
            page.extract_text(visitor_text=visit)
        except Exception as exc:
            raise _fail(
                ErrorCode.INVALID_PARAMETERS,
                "unreadable",
                "The PDF text could not be read.",
            ) from exc
        if not boxes:
            raise _fail(
                ErrorCode.INVALID_PARAMETERS,
                "no_text",
                "The PDF has no text layer; try an image of it for OCR.",
            )
        return boxes

    def page_count(self, data: bytes) -> int:
        from pypdf import PdfReader

        return len(PdfReader(io.BytesIO(data)).pages)


class FakeTextExtractor:
    """Returns the boxes it was given (tests)."""

    name = "fake"

    def __init__(self, boxes: list[TextBox]) -> None:
        self._boxes = list(boxes)
        self.calls = 0

    def extract(self, data: bytes) -> list[TextBox]:  # noqa: ARG002
        self.calls += 1
        return list(self._boxes)
