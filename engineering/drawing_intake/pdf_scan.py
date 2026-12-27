"""Scanned PDFs (F25): take the page image out of the PDF so the OCR path can read it. No rasterizer needed.

A scan usually holds one big raster per page. A logo, a stamp or a watermark is also a raster, so the image is
used only when it can be the drawing itself: its long side is at least ``MIN_LONG_SIDE_PX`` and its shape matches
the page (aspect ratio within ``ASPECT_TOLERANCE``). The caller only asks when the text layer gave no
dimensions, and says in the notes that the values came from OCR of an embedded image.
Needs the optional ``pypdf`` and ``Pillow``.
"""

from __future__ import annotations

import io
from typing import Any

from common.errors import CADError, ErrorCode
from engineering.drawing_intake.extract import shown_page

MIN_LONG_SIDE_PX = 1000
ASPECT_TOLERANCE = 0.2  # relative difference between image and page aspect ratio
MAX_IMAGES_LOOKED_AT = 8
FILL_TOLERANCE = (
    0.01  # how far an image edge may be from the page edge, as a fraction of the page
)


def _missing() -> CADError:
    return CADError(
        ErrorCode.CAPABILITY_UNSUPPORTED,
        "Reading a scanned PDF needs the optional packages in requirements-vision.txt.",
        details={"reason": "engine_missing"},
    )


def is_page_sized(px_w: int, px_h: int, page_w: float, page_h: float) -> bool:
    """True when an image of ``px_w`` x ``px_h`` pixels could be the whole drawing page."""
    if max(px_w, px_h) < MIN_LONG_SIDE_PX or min(px_w, px_h, page_w, page_h) <= 0:
        return False
    image_aspect, page_aspect = px_w / px_h, page_w / page_h
    if (image_aspect > 1) != (
        page_aspect > 1
    ):  # the page is shown rotated: compare the other way round
        image_aspect = 1 / image_aspect
    return abs(image_aspect - page_aspect) / page_aspect <= ASPECT_TOLERANCE


def _fills_page(page: Any, px_w: int, px_h: int) -> bool:
    """True when the ``px_w`` x ``px_h`` image is drawn once, upright, over the whole page as a viewer shows it (F34).

    Only then is a fraction of the image also a fraction of the page. Anything unclear is False.
    """
    shown = shown_page(page)
    if shown.rotation:
        return False
    drawn: list[list[float]] = []
    xobjects = (page.get("/Resources") or {}).get("/XObject") or {}
    xobjects = xobjects.get_object() if hasattr(xobjects, "get_object") else xobjects

    def visit(op: bytes, args: Any, cm: list[float], _tm: Any) -> None:
        if op != b"Do" or not args or args[0] not in xobjects:
            return
        image = xobjects[args[0]].get_object()
        if (image.get("/Width"), image.get("/Height")) == (px_w, px_h):
            drawn.append([float(v) for v in cm])

    page.extract_text(visitor_operand_before=visit)
    if len(drawn) != 1:
        return False
    a, b, c, d, e, f = drawn[0]
    if a <= 0 or d <= 0 or abs(b) > 1e-6 * a or abs(c) > 1e-6 * d:
        return False
    return (
        abs(e - shown.left) <= FILL_TOLERANCE * shown.width
        and abs(e + a - shown.left - shown.width) <= FILL_TOLERANCE * shown.width
        and abs(f - shown.bottom) <= FILL_TOLERANCE * shown.height
        and abs(f + d - shown.bottom - shown.height) <= FILL_TOLERANCE * shown.height
    )


def embedded_page_image(data: bytes) -> bytes | None:
    """PNG bytes of the page-sized image on page 1, or None when there is none (a logo does not count)."""
    found = embedded_page(data)
    return found[0] if found else None


def embedded_page(data: bytes) -> tuple[bytes, bool] | None:
    """The page-sized image of page 1 as PNG bytes, and whether it covers the page as shown; None without one."""
    try:
        from pypdf import PdfReader
        from PIL import Image  # noqa: F401  (pypdf decodes images through Pillow)
    except ImportError as exc:
        raise _missing() from exc
    try:
        page = PdfReader(io.BytesIO(data)).pages[0]
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        best = None
        for count, image in enumerate(page.images):
            if count >= MAX_IMAGES_LOOKED_AT:
                break
            pil = image.image
            if pil is None or not is_page_sized(pil.width, pil.height, width, height):
                continue
            if best is None or pil.width * pil.height > best.width * best.height:
                best = pil
        if best is None:
            return None
        out = io.BytesIO()
        best.convert("L").save(out, format="PNG")
        try:
            fills = _fills_page(page, best.width, best.height)
        except Exception:  # noqa: BLE001 - the values can still be read; only the marks are left out
            fills = False
        return out.getvalue(), fills
    except CADError:
        raise
    except Exception as exc:  # damaged streams, unsupported filters
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The page image in the PDF could not be read.",
            details={"reason": "unreadable"},
        ) from exc
