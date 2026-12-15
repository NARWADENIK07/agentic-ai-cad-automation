"""Bytes of an uploaded drawing to an interpretation with roles (F25). No model call happens here.

The file name is only a label; the type comes from the magic bytes. A PDF is read as vector text (a scanned
PDF has no text layer and is refused with a clear reason: upload it as an image). A PNG or JPEG goes through
OpenCV preprocessing and OCR. ``proposer`` is an optional callable (for example a vision model) that returns
``RoleProposal`` records; they are verified by ``assign_roles`` like any other.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence

from common.errors import CADError, ErrorCode
from engineering.drawing_intake.assign import RoleProposal, assign_roles
from engineering.drawing_intake.extract import PdfTextExtractor, TextExtractor
from engineering.drawing_intake.models import DrawingInterpretation
from engineering.drawing_intake.parse import interpret_boxes
from engineering.drawing_intake.preprocess import MAX_BYTES, image_kind

Proposer = Callable[[bytes, DrawingInterpretation], Sequence[RoleProposal]]


def detect_kind(data: bytes) -> str | None:
    """``pdf``, ``png``, ``jpeg`` or None, from the first bytes."""
    if data.lstrip()[:5] == b"%PDF-":
        return "pdf"
    return image_kind(data)


def read_drawing(
    data: bytes,
    *,
    name: str,
    pdf: TextExtractor | None = None,
    ocr: TextExtractor | None = None,
    proposer: Proposer | None = None,
) -> DrawingInterpretation:
    """Read a drawing. Raises ``CADError`` (``INVALID_PARAMETERS`` or ``CAPABILITY_UNSUPPORTED``) with ``details.reason``."""
    if not data:
        raise CADError(ErrorCode.INVALID_PARAMETERS, "The file is empty.", details={"reason": "unreadable"})
    if len(data) > MAX_BYTES:
        raise CADError(ErrorCode.INVALID_PARAMETERS, "The file is larger than 20 MiB.", details={"reason": "too_large"})
    kind = detect_kind(data)
    if kind is None:
        raise CADError(ErrorCode.INVALID_PARAMETERS, "Only PDF, PNG and JPEG drawings are read.",
                       details={"reason": "unsupported_format"})
    if kind == "pdf":
        extractor = pdf or PdfTextExtractor()
    else:
        if ocr is None:
            from engineering.drawing_intake.ocr import OcrTextExtractor

            ocr = OcrTextExtractor()
        extractor = ocr
    boxes = extractor.extract(data)
    pages = 1
    if isinstance(extractor, PdfTextExtractor):
        try:
            pages = extractor.page_count(data)
        except Exception:  # the text was read already; a page count is only a note
            pages = 1
    interp = interpret_boxes(
        boxes, source_name=_label(name), source_sha256=hashlib.sha256(data).hexdigest(), pages=pages,
        engine={"text": getattr(extractor, "name", "unknown"), "kind": kind},
    )
    proposals = list(proposer(data, interp)) if proposer is not None and kind != "pdf" else []
    if proposer is not None and kind == "pdf":
        interp.notes.append("No vision proposals for a PDF (pages are not rasterized); roles are guessed conservatively.")
    return assign_roles(interp, proposals)


def _label(name: str) -> str:
    """A safe display name: last path part, printable, at most 80 characters."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(c for c in base if c.isprintable() and c not in '<>"')[:80].strip()
    return cleaned or "drawing"
