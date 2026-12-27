"""Image preprocessing for OCR (F25). Needs the optional ``opencv-python-headless`` and ``numpy``.

Steps: decode (PNG or JPEG only, size capped), grayscale, deskew when the sheet is rotated a few degrees,
and scale a small image up. The original bytes are never modified.
"""

from __future__ import annotations

import math
from typing import Any

from common.errors import CADError, ErrorCode

MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 40_000_000
MIN_SIDE_PX = 1400  # smaller images are scaled up to this on the long side
MAX_SKEW_DEG = 10.0
MIN_SKEW_DEG = 0.3


def _fail(code: ErrorCode, reason: str, message: str) -> CADError:
    return CADError(code, message, details={"reason": reason})


def image_kind(data: bytes) -> str | None:
    """``png`` or ``jpeg`` from the magic bytes (the file name is never trusted), else None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    return None


def declared_pixels(data: bytes, kind: str) -> int | None:
    """Width x height as the file header declares it, read without decoding (F30-08). ``None`` when no size is found."""
    if kind == "png":
        if len(data) >= 24 and data[12:16] == b"IHDR":
            return int.from_bytes(data[16:20], "big") * int.from_bytes(
                data[20:24], "big"
            )
        return None
    i, n = 2, len(data)  # JPEG: walk the marker segments to the first start-of-frame
    while i + 4 <= n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = int.from_bytes(data[i + 2 : i + 4], "big")
        if marker in (
            0xC0,
            0xC1,
            0xC2,
            0xC3,
            0xC5,
            0xC6,
            0xC7,
            0xC9,
            0xCA,
            0xCB,
            0xCD,
            0xCE,
            0xCF,
        ):
            if i + 9 > n:
                return None
            return int.from_bytes(data[i + 5 : i + 7], "big") * int.from_bytes(
                data[i + 7 : i + 9], "big"
            )
        if length < 2:
            return None
        i += 2 + length
    return None


def load_cv() -> tuple[Any, Any]:
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise _fail(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            "engine_missing",
            "Reading images needs the optional packages in requirements-vision.txt.",
        ) from exc
    return cv2, np


def decode_gray(data: bytes) -> Any:
    """Grayscale ``uint8`` array. ``INVALID_PARAMETERS`` for a wrong type, too large or unreadable image."""
    if len(data) > MAX_BYTES:
        raise _fail(
            ErrorCode.INVALID_PARAMETERS,
            "too_large",
            "The image is larger than 20 MiB.",
        )
    kind = image_kind(data)
    if kind is None:
        raise _fail(
            ErrorCode.INVALID_PARAMETERS,
            "unsupported_format",
            "Only PNG and JPEG images are read.",
        )
    declared = declared_pixels(
        data, kind
    )  # F30-08: refuse by the header, before any pixel is allocated
    if declared is None:
        raise _fail(
            ErrorCode.INVALID_PARAMETERS,
            "unreadable",
            "The image could not be decoded.",
        )
    if declared > MAX_PIXELS:
        raise _fail(
            ErrorCode.INVALID_PARAMETERS,
            "too_large",
            "The image has more than 40 million pixels.",
        )
    cv2, np = load_cv()
    img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise _fail(
            ErrorCode.INVALID_PARAMETERS,
            "unreadable",
            "The image could not be decoded.",
        )
    if img.shape[0] * img.shape[1] > MAX_PIXELS:
        raise _fail(
            ErrorCode.INVALID_PARAMETERS,
            "too_large",
            "The image has more than 40 million pixels.",
        )
    return img


def estimate_skew_degrees(gray: Any) -> float:
    """Rotation of the ink in degrees (positive = counter-clockwise), 0.0 when it cannot be told."""
    cv2, np = load_cv()
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    pts = cv2.findNonZero(ink)
    if pts is None or len(pts) < 200:
        return 0.0
    angle = float(cv2.minAreaRect(pts)[-1])
    if angle > 45:
        angle -= 90
    elif angle < -45:
        angle += 90
    return -angle if abs(angle) <= MAX_SKEW_DEG else 0.0


def deskew(gray: Any) -> tuple[Any, float]:
    """The image rotated back and the angle applied (0.0 when it was left alone)."""
    cv2, _ = load_cv()
    angle = estimate_skew_degrees(gray)
    if abs(angle) < MIN_SKEW_DEG:
        return gray, 0.0
    h, w = gray.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1.0)
    return cv2.warpAffine(
        gray, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=255
    ), angle


def on_uploaded_image(
    x: float, y: float, width: float, height: float, angle_deg: float
) -> tuple[float, float]:
    """A pixel of the straightened image as a pixel of the uploaded one: ``deskew`` undone (F34).

    ``angle_deg`` is the angle that ``deskew`` returned; ``width`` and ``height`` are the image size in pixels.
    """
    cx, cy = width / 2, height / 2
    cos, sin = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    dx, dy = x - cx, y - cy
    return cx + cos * dx + sin * dy, cy - sin * dx + cos * dy


def prepare(data: bytes) -> tuple[Any, dict[str, Any]]:
    """Decode, deskew, upscale if small. Returns the image and what was done (for the audit notes)."""
    cv2, _ = load_cv()
    gray = decode_gray(data)
    gray, angle = deskew(gray)
    scale = 1.0
    long_side = max(gray.shape[:2])
    if long_side < MIN_SIDE_PX:
        scale = MIN_SIDE_PX / long_side
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return gray, {"deskew_deg": round(angle, 2), "upscale": round(scale, 2)}
