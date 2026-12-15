"""F25 OCR path: runs only when the optional packages (requirements-vision.txt) are installed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("rapidocr")

from common.errors import CADError  # noqa: E402
from engineering.drawing_intake import interpret_boxes  # noqa: E402
from engineering.drawing_intake.ocr import OcrTextExtractor  # noqa: E402
from engineering.drawing_intake.preprocess import (
    decode_gray,
    deskew,
    estimate_skew_degrees,
    image_kind,
)  # noqa: E402

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drawing_intake"
TRUTH = json.loads((FIX / "flagship_plate.truth.json").read_text(encoding="utf-8"))
PNGS = ["flagship_plate_200dpi.png", "flagship_plate_100dpi.png"]


def assert_never_silently_wrong(result) -> None:
    """The same rules the recorded-output test applies; any engine must satisfy them (F25 regression rule)."""
    lengths, diameters = set(TRUTH["lengths_mm"]), set(TRUTH["diameters_mm"])
    for it in result.items:
        if it.kind in ("length", "radius") and it.status == "ok":
            assert it.value_mm in lengths, f"silent wrong length {it.raw_text!r}"
        if it.kind == "diameter" and it.status == "ok":
            assert it.value_mm in diameters, f"silent wrong diameter {it.raw_text!r}"
        if "merged_labels" in it.reasons:
            assert it.value_mm is None


@pytest.fixture(scope="module")
def extractor() -> OcrTextExtractor:
    return OcrTextExtractor()


@pytest.mark.parametrize("name", PNGS)
def test_live_ocr_of_the_recorded_pngs_is_never_silently_wrong(extractor, name):
    boxes = extractor.extract((FIX / name).read_bytes())
    assert boxes and all(
        b.source == "ocr" and 0 <= b.x <= 1 and 0 <= b.y <= 1 for b in boxes
    )
    result = interpret_boxes(boxes, source_name=name, source_sha256="0" * 64)
    assert_never_silently_wrong(result)
    assert result.unit == "mm"  # "A3 ISO units mm" is read
    ok_values = sorted(
        i.value_mm for i in result.items if i.status == "ok" and i.kind == "length"
    )
    assert (
        120.0 in ok_values and 80.0 in ok_values
    )  # the clean labels are still recovered


def test_ocr_still_reads_a_slightly_rotated_scan(extractor):
    cv2 = pytest.importorskip("cv2")
    gray = decode_gray((FIX / "flagship_plate_200dpi.png").read_bytes())
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), 2.0, 1.0)
    rotated = cv2.warpAffine(gray, m, (w, h), borderValue=255)
    assert abs(abs(estimate_skew_degrees(rotated)) - 2.0) < 0.6
    fixed, angle = deskew(rotated)
    assert angle != 0.0 and abs(estimate_skew_degrees(fixed)) < 0.6
    ok, png = cv2.imencode(".png", rotated)
    assert ok
    result = interpret_boxes(
        extractor.extract(png.tobytes()), source_name="rot.png", source_sha256="0" * 64
    )
    assert_never_silently_wrong(result)


def test_images_are_checked_by_magic_bytes_size_and_decodability(extractor):
    assert image_kind((FIX / "flagship_plate_100dpi.png").read_bytes()) == "png"
    for bad, reason in (
        (b"GIF89a....", "unsupported_format"),
        (b"\x89PNG\r\n\x1a\nbroken", "unreadable"),
        (b"\xff\xd8\xff" + b"0" * (21 * 1024 * 1024), "too_large"),
    ):
        with pytest.raises(CADError) as exc:
            extractor.extract(bad)
        assert exc.value.details["reason"] == reason
