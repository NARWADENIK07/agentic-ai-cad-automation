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
from engineering.drawing_intake.pdf_scan import embedded_page
from engineering.drawing_intake.preprocess import MAX_BYTES, image_kind

Proposer = Callable[[bytes, DrawingInterpretation], Sequence[RoleProposal]]


def detect_kind(data: bytes) -> str | None:
    """``pdf``, ``png``, ``jpeg`` or None, from the first bytes."""
    if data.lstrip()[:5] == b"%PDF-":
        return "pdf"
    return image_kind(data)


def check_file(data: bytes) -> str:
    """``pdf``, ``png`` or ``jpeg``; ``INVALID_PARAMETERS`` for an empty, too large or other file. Reads no content."""
    if not data:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The file is empty.",
            details={"reason": "unreadable"},
        )
    if len(data) > MAX_BYTES:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The file is larger than 20 MiB.",
            details={"reason": "too_large"},
        )
    kind = detect_kind(data)
    if kind is None:
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "Only PDF, PNG and JPEG drawings are read.",
            details={"reason": "unsupported_format"},
        )
    return kind


def read_drawing(
    data: bytes,
    *,
    name: str,
    pdf: TextExtractor | None = None,
    ocr: TextExtractor | None = None,
    proposer: Proposer | None = None,
) -> DrawingInterpretation:
    """Read a drawing. Raises ``CADError`` (``INVALID_PARAMETERS`` or ``CAPABILITY_UNSUPPORTED``) with ``details.reason``."""
    kind = check_file(data)
    if kind == "pdf":
        return _read_pdf(data, name=name, pdf=pdf, ocr=ocr, proposer=proposer)
    return _read_image(data, name=name, ocr=ocr, proposer=proposer, kind=kind)


def _ocr(ocr: TextExtractor | None) -> TextExtractor:
    if ocr is not None:
        return ocr
    from engineering.drawing_intake.ocr import OcrTextExtractor

    return OcrTextExtractor()


def _read_image(
    data: bytes,
    *,
    name: str,
    ocr: TextExtractor | None,
    proposer: Proposer | None,
    kind: str,
) -> DrawingInterpretation:
    extractor = _ocr(ocr)
    interp = interpret_boxes(
        extractor.extract(data),
        source_name=safe_label(name),
        source_sha256=hashlib.sha256(data).hexdigest(),
        engine={"text": getattr(extractor, "name", "unknown"), "kind": kind},
    )
    return assign_roles(interp, list(proposer(data, interp)) if proposer else [])


def _has_dimensions(interp: DrawingInterpretation) -> bool:
    return any(i.kind in ("length", "diameter", "radius") for i in interp.items)


def _read_pdf(
    data: bytes,
    *,
    name: str,
    pdf: TextExtractor | None,
    ocr: TextExtractor | None,
    proposer: Proposer | None,
) -> DrawingInterpretation:
    """Text layer first. Only when it gives no dimensions at all is a page-sized embedded image read by OCR."""
    extractor = pdf or PdfTextExtractor()
    sha = hashlib.sha256(data).hexdigest()
    no_text: CADError | None = None
    interp: DrawingInterpretation | None = None
    try:
        boxes = extractor.extract(data)
    except CADError as exc:
        if exc.details.get("reason") != "no_text":
            raise
        no_text = exc
    else:
        pages = 1
        if isinstance(extractor, PdfTextExtractor):
            try:
                pages = extractor.page_count(data)
            except Exception:  # the text was read already; a page count is only a note
                pages = 1
        interp = interpret_boxes(
            boxes,
            source_name=safe_label(name),
            source_sha256=sha,
            pages=pages,
            engine={"text": getattr(extractor, "name", "unknown"), "kind": "pdf"},
        )
        if _has_dimensions(interp):
            if proposer is not None:
                interp.notes.append(
                    "No vision proposals for a PDF with a text layer; roles are guessed conservatively."
                )
            return assign_roles(interp)
    # no usable text layer: a scan?
    found = embedded_page(data)
    if found is None:
        if no_text is not None:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "The PDF has no text layer and no page-sized image; upload a PNG or JPEG of the drawing.",
                details={"reason": "no_text"},
            ) from no_text
        assert interp is not None
        return assign_roles(
            interp
        )  # text without dimensions and no scan: nothing to read, nothing invented
    image, fills_page = found
    scan = _ocr(ocr)
    scanned = interpret_boxes(
        scan.extract(image),
        source_name=safe_label(name),
        source_sha256=sha,
        pages=interp.pages if interp else 1,
        engine={"text": getattr(scan, "name", "unknown"), "kind": "pdf_scan"},
    )
    scanned.notes.append(
        "Read by OCR from the page image embedded in the PDF (a scan); every value is OCR output."
    )
    if not fills_page:
        scanned.places_shown = False
        scanned.notes.append(
            "The places of the values cannot be marked on this page: its image is turned or does not fill the page."
        )
    return assign_roles(scanned, list(proposer(image, scanned)) if proposer else [])


def safe_label(name: str) -> str:
    """A safe display name: last path part, printable, at most 80 characters."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(c for c in base if c.isprintable() and c not in '<>"')[
        :80
    ].strip()
    return cleaned or "drawing"
