"""F34 step 1: the place of a value is a fraction of the page as a viewer shows it."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from engineering.drawing_intake import DrawingInterpretation, FakeTextExtractor, TextBox
from engineering.drawing_intake.service import read_drawing

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drawing_intake"
PNG = FIX / "flagship_plate_200dpi.png"
SCAN = FIX / "flagship_plate_scan.pdf"


def center(box) -> tuple[float, float]:
    return box.x + box.w / 2, box.y + box.h / 2


# --- PDF text ------------------------------------------------------------------------------------------


def text_pdf(
    *,
    at: tuple[float, float],
    media: tuple[int, int, int, int] = (0, 0, 800, 400),
    crop: tuple[int, int, int, int] | None = None,
    rotate: int = 0,
    matrix: str = "1 0 0 1",
) -> bytes:
    """One page with the text ``120`` in 10 pt whose origin is ``at`` (PDF points, y up)."""
    pytest.importorskip("pypdf")
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
    )

    writer = PdfWriter()
    page = writer.add_blank_page(width=10, height=10)

    def box(values):  # noqa: ANN001, ANN202
        return ArrayObject([NumberObject(v) for v in values])

    page[NameObject("/MediaBox")] = box(media)
    if crop:
        page[NameObject("/CropBox")] = box(crop)
    if rotate:
        page[NameObject("/Rotate")] = NumberObject(rotate)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        f"BT /F1 10 Tf {matrix} {at[0]} {at[1]} Tm (120) Tj ET".encode("ascii")
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    assert len(PdfReader(io.BytesIO(out.getvalue())).pages) == 1
    return out.getvalue()


def place(data: bytes):  # noqa: ANN201
    interp = read_drawing(data, name="p.pdf")
    (item,) = [i for i in interp.items if i.raw_text == "120"]
    assert interp.places_shown is True
    return item


# The text is 16.5 pt long (3 x 10 x 0.55, an estimate) and 10 pt high; its center is 8.25 pt right of and 5 pt above
# its origin. All expected numbers below are worked out by hand from that.
def test_a_plain_page_keeps_its_place():
    item = place(text_pdf(at=(200, 300)))
    assert (item.x, item.y) == pytest.approx((0.25, 90 / 400))
    assert (item.w, item.h) == pytest.approx((16.5 / 800, 10 / 400))


def test_a_page_whose_media_box_does_not_start_at_zero():
    item = place(text_pdf(at=(300, 350), media=(100, 50, 900, 450)))
    assert (item.x, item.y) == pytest.approx((0.25, 90 / 400))


def test_a_cropped_page_is_measured_in_the_part_that_is_shown():
    item = place(text_pdf(at=(200, 300), crop=(100, 200, 500, 400)))
    assert (item.x, item.y) == pytest.approx((100 / 400, 90 / 200))
    assert (item.w, item.h) == pytest.approx((16.5 / 400, 10 / 200))


@pytest.mark.parametrize(
    ("rotate", "x", "y"),
    [
        (90, 305 / 400, 208.25 / 800),
        (180, 591.75 / 800, 305 / 400),
        (270, 95 / 400, 591.75 / 800),
        (-90, 95 / 400, 591.75 / 800),
    ],
)
def test_a_rotated_page_gives_the_place_after_the_rotation(rotate, x, y):
    item = place(text_pdf(at=(200, 300), rotate=rotate))
    assert center(item) == pytest.approx((x, y))
    turned = rotate % 180 != 0
    size = (10 / 400, 16.5 / 800) if turned else (16.5 / 800, 10 / 400)
    assert (item.w, item.h) == pytest.approx(size)


def test_text_that_runs_upwards_has_an_upright_place():
    item = place(text_pdf(at=(200, 300), matrix="0 1 -1 0"))
    assert (item.x, item.y) == pytest.approx((190 / 800, 83.5 / 400))
    assert (item.w, item.h) == pytest.approx((10 / 800, 16.5 / 400))


def test_text_outside_the_shown_part_has_no_place():
    item = place(text_pdf(at=(700, 50), crop=(100, 200, 500, 400)))
    assert (item.w, item.h) == (0.0, 0.0)


# --- images --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("degrees", [3.0, -3.0])
def test_a_skewed_image_gives_places_on_the_image_as_uploaded(degrees):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    pytest.importorskip("rapidocr")
    from engineering.drawing_intake.ocr import OcrTextExtractor

    straight = cv2.imread(str(PNG), cv2.IMREAD_GRAYSCALE)
    h, w = straight.shape
    turn = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    ok, png = cv2.imencode(
        ".png", cv2.warpAffine(straight, turn, (w, h), borderValue=255)
    )
    assert ok
    engine = OcrTextExtractor()
    before = {b.text: b for b in engine.extract(PNG.read_bytes())}
    after = {b.text: b for b in engine.extract(png.tobytes())}
    assert abs(engine.last_info["deskew_deg"]) > 2.5  # it was straightened
    unique = [t for t in ("120.00", "80.00") if t in before and t in after]
    assert unique, "the test needs a label that is read in both images"
    for text in unique:
        x, y = center(before[text])
        expected = turn @ np.array([x * w, y * h, 1.0])
        got = np.array(center(after[text])) * (w, h)
        assert np.hypot(*(got - expected)) < 12, text  # pixels; a label is 37 high


def test_the_way_back_from_the_straightened_image_is_exact():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    from engineering.drawing_intake.preprocess import on_uploaded_image

    w, h, angle = 3000, 2000, 4.0
    forward = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1.0)  # as in ``deskew``
    for point in [(0.0, 0.0), (2500.0, 300.0), (1500.0, 1000.0)]:
        there = forward @ np.array([*point, 1.0])
        back = on_uploaded_image(float(there[0]), float(there[1]), w, h, angle)
        assert back == pytest.approx(point, abs=1e-6)


# --- scanned PDFs --------------------------------------------------------------------------------------


def fake_ocr() -> FakeTextExtractor:
    return FakeTextExtractor(
        [
            TextBox(
                text="120", page=1, x=0.1, y=0.1, w=0.1, h=0.1, confidence=1.0, source="ocr"
            )
        ]
    )  # fmt: skip


def scan(**change) -> bytes:  # noqa: ANN003
    """The scanned fixture with a changed page box, rotation or image placement."""
    pytest.importorskip("pypdf")
    pytest.importorskip("PIL")
    from pypdf import PdfWriter, Transformation
    from pypdf.generic import RectangleObject

    writer = PdfWriter(clone_from=io.BytesIO(SCAN.read_bytes()))
    page = writer.pages[0]
    if "rotate" in change:
        page.rotate(change["rotate"])
    if "scale" in change:
        page.add_transformation(Transformation().scale(change["scale"]))
    if "crop" in change:
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        page.cropbox = RectangleObject((0, 0, w * change["crop"], h * change["crop"]))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_a_scan_that_fills_its_page_shows_its_places():
    interp = read_drawing(scan(), name="s.pdf", ocr=fake_ocr())
    assert interp.engine["kind"] == "pdf_scan" and interp.places_shown is True


@pytest.mark.parametrize(
    "change", [{"rotate": 90}, {"rotate": 180}, {"scale": 0.8}, {"crop": 0.9}]
)
def test_a_scan_whose_image_is_not_the_page_as_shown_has_no_places(change):
    interp = read_drawing(scan(**change), name="s.pdf", ocr=fake_ocr())
    assert interp.engine["kind"] == "pdf_scan" and interp.places_shown is False
    assert [i.value_mm for i in interp.items] == [None]  # the values are read as before
    assert any("cannot be marked" in n for n in interp.notes)


def test_an_interpretation_stored_before_f34_still_loads():
    # A PDF with text: this needs none of the optional image packages, so it runs in CI too.
    interp = read_drawing(text_pdf(at=(100, 100)), name="s.pdf")
    assert interp.items
    stored = json.loads(interp.model_dump_json())
    del stored["places_shown"]
    assert DrawingInterpretation.model_validate(stored).places_shown is True
