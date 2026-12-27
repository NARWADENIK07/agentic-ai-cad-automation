"""Text extractors (F25, ADR D-036). A ``TextExtractor`` turns file bytes into ``TextBox`` records.

``PdfTextExtractor`` reads the text layer of a vector PDF (needs ``pypdf``, optional). OCR lives in ``ocr.py``
and is imported lazily. Extractors never execute anything found in the file.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any, Protocol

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


@dataclass(frozen=True)
class ShownPage:
    """The part of a PDF page that a viewer shows: crop box in points, then ``/Rotate`` (clockwise degrees)."""

    left: float
    bottom: float
    width: float
    height: float
    rotation: int = 0

    def place(self, points: list[tuple[float, float]]) -> tuple[float, float, float, float]:  # fmt: skip
        """``x y w h`` around the points, as fractions of the page as shown. ``w = h = 0``: outside of it."""
        shown = [self._turn(px, py) for px, py in points]
        x0, x1 = min(p[0] for p in shown), max(p[0] for p in shown)
        y0, y1 = min(p[1] for p in shown), max(p[1] for p in shown)
        cx0, cx1 = (min(max(v, 0.0), 1.0) for v in (x0, x1))
        cy0, cy1 = (min(max(v, 0.0), 1.0) for v in (y0, y1))
        if cx1 <= cx0 or cy1 <= cy0:
            return cx0, cy0, 0.0, 0.0
        return cx0, cy0, cx1 - cx0, cy1 - cy0

    def _turn(self, px: float, py: float) -> tuple[float, float]:
        u = (px - self.left) / self.width
        v = 1.0 - (py - self.bottom) / self.height
        match self.rotation:
            case 90:
                return 1.0 - v, u
            case 180:
                return 1.0 - u, 1.0 - v
            case 270:
                return v, 1.0 - u
        return u, v


def shown_page(page: Any) -> ShownPage:
    """The shown part of a ``pypdf`` page: the crop box inside the media box (F34)."""
    media, crop = page.mediabox, page.cropbox
    left, right = max(float(media.left), float(crop.left)), min(float(media.right), float(crop.right))  # fmt: skip
    bottom, top = max(float(media.bottom), float(crop.bottom)), min(float(media.top), float(crop.top))  # fmt: skip
    if (
        right <= left or top <= bottom
    ):  # a crop box outside the page is ignored by viewers
        left, right = float(media.left), float(media.right)
        bottom, top = float(media.bottom), float(media.top)
    return ShownPage(left, bottom, right - left, top - bottom, int(page.rotation) % 360)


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
            shown = shown_page(page)
        except Exception as exc:  # pypdf raises many types on damaged files
            raise _fail(
                ErrorCode.INVALID_PARAMETERS, "unreadable", "The PDF could not be read."
            ) from exc
        if shown.width <= 0 or shown.height <= 0:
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
            # text matrix composed with the current matrix: where the text starts, and which way it runs
            along = (tm[0] * cm[0] + tm[1] * cm[2], tm[0] * cm[1] + tm[1] * cm[3])
            up = (tm[2] * cm[0] + tm[3] * cm[2], tm[2] * cm[1] + tm[3] * cm[3])
            ox = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            oy = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            if not size or not any(along) or not any(up):
                size, along, up = 10.0, (1.0, 0.0), (0.0, 1.0)
            run = len(stripped) * size * 0.55
            corners = [
                (ox + a * along[0] + b * up[0], oy + a * along[1] + b * up[1])
                for a in (0.0, run)
                for b in (0.0, size)
            ]
            x, y, w, h = shown.place(corners)
            boxes.append(
                TextBox(
                    text=stripped,
                    page=1,
                    x=x,
                    y=y,
                    w=w,
                    h=h,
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
