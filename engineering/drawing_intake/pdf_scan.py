"""Scanned PDFs (F25): take the page image out of the PDF so the OCR path can read it. No rasterizer needed.

A scan usually holds one big raster per page. A logo, a stamp or a watermark is also a raster, so the image is
used only when it can be the drawing itself: its long side is at least ``MIN_LONG_SIDE_PX`` and its shape matches
the page (aspect ratio within ``ASPECT_TOLERANCE``). The caller only asks when the text layer gave no
dimensions, and says in the notes that the values came from OCR of an embedded image.
Needs the optional ``pypdf`` and ``Pillow``.
"""

from __future__ import annotations

import io

from common.errors import CADError, ErrorCode

MIN_LONG_SIDE_PX = 1000
ASPECT_TOLERANCE = 0.2  # relative difference between image and page aspect ratio
MAX_IMAGES_LOOKED_AT = 8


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


def embedded_page_image(data: bytes) -> bytes | None:
    """PNG bytes of the page-sized image on page 1, or None when there is none (a logo does not count)."""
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
        return out.getvalue()
    except CADError:
        raise
    except Exception as exc:  # damaged streams, unsupported filters
        raise CADError(
            ErrorCode.INVALID_PARAMETERS,
            "The page image in the PDF could not be read.",
            details={"reason": "unreadable"},
        ) from exc
