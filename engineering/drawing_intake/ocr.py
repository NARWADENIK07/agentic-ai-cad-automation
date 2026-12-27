"""OCR text extractor (F25, ADR D-036): RapidOCR on a preprocessed image. Optional dependency, imported lazily.

The engine's confidence says how sure it is of the characters. It is not trusted alone: ``parse`` flags the
failure modes seen on real output (lost diameter sign, merged labels, stray glyphs).
"""

from __future__ import annotations

from typing import Any

from common.errors import CADError, ErrorCode
from engineering.drawing_intake.models import TextBox
from engineering.drawing_intake.preprocess import on_uploaded_image, prepare

MAX_BOXES = 2000


class OcrTextExtractor:
    """Image bytes (PNG or JPEG) to text boxes with page-fraction positions."""

    name = "rapidocr"

    def __init__(self) -> None:
        self._engine: Any = None
        self.last_info: dict[str, Any] = {}

    def _load(self) -> Any:
        if self._engine is None:
            try:
                import logging

                from rapidocr import RapidOCR
            except ImportError as exc:
                raise CADError(
                    ErrorCode.CAPABILITY_UNSUPPORTED,
                    "OCR needs the optional packages in requirements-vision.txt.",
                    details={"reason": "engine_missing"},
                ) from exc
            logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            self._engine = RapidOCR()
        return self._engine

    def extract(self, data: bytes) -> list[TextBox]:
        image, info = prepare(data)
        engine = self._load()
        height, width = image.shape[:2]
        try:
            result = engine(image)
        except Exception as exc:  # engine errors are many types
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "The image could not be read by the OCR engine.",
                details={"reason": "unreadable"},
            ) from exc
        self.last_info = info
        if result.txts is None or len(result.txts) == 0:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS,
                "No text was found in the image.",
                details={"reason": "no_text"},
            )
        boxes: list[TextBox] = []
        for quad, text, score in zip(
            result.boxes, result.txts, result.scores, strict=False
        ):
            # F34: a place is a fraction of the image as uploaded, not of the straightened one that was read
            points = [
                on_uploaded_image(
                    float(p[0]), float(p[1]), width, height, info["deskew_deg"]
                )
                for p in quad
            ]
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            if not text.strip() or len(boxes) >= MAX_BOXES:
                continue
            boxes.append(
                TextBox(
                    text=text.strip(),
                    page=1,
                    x=min(max(min(xs) / width, 0.0), 1.0),
                    y=min(max(min(ys) / height, 0.0), 1.0),
                    w=min((max(xs) - min(xs)) / width, 1.0),
                    h=min((max(ys) - min(ys)) / height, 1.0),
                    confidence=min(max(float(score), 0.0), 1.0),
                    source="ocr",
                )
            )
        return boxes
