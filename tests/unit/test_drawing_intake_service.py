"""F25 intake service, gateway images and the vision proposer (no network, no model)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx
import pytest

from agent_core.drawing_vision import make_vision_proposer
from common.errors import CADError, ErrorCode
from engineering.drawing_intake import FakeTextExtractor, TextBox
from engineering.drawing_intake.service import detect_kind, read_drawing
from llm_gateway import (
    AnthropicProvider,
    FakeProvider,
    ImagePart,
    LLMGateway,
    Message,
    OllamaProvider,
    PrivacyPolicy,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drawing_intake"
PNG = (FIX / "flagship_plate_100dpi.png").read_bytes()
PDF = (FIX / "flagship_plate.pdf").read_bytes()


def boxes(*texts: str) -> list[TextBox]:
    return [
        TextBox(
            text=t,
            page=1,
            x=0.1,
            y=0.05 * i,
            w=0.05,
            h=0.02,
            confidence=0.99,
            source="ocr",
        )
        for i, t in enumerate(texts)
    ]


# --- service -------------------------------------------------------------------------------------


def test_kinds_come_from_the_bytes_not_the_name():
    assert (
        detect_kind(PDF) == "pdf"
        and detect_kind(PNG) == "png"
        and detect_kind(b"\xff\xd8\xff\xe0abc") == "jpeg"
    )
    assert detect_kind(b"GIF89a") is None and detect_kind(b"<svg/>") is None


def test_a_pdf_is_read_as_text_and_roles_are_assigned_and_critical():
    pytest.importorskip("pypdf")
    interp = read_drawing(PDF, name="../../etc/passwd/plate<x>.png")
    assert (
        interp.source_name == "platex.png"
    )  # last path part, markup characters removed: a label only
    assert (
        interp.engine["kind"] == "pdf"
        and len(interp.source_sha256) == 64
        and interp.unit == "mm"
    )
    roles = {i.field: i for i in interp.items if i.field}
    assert set(roles) == {"plate_length", "hole_diameter"} and all(
        i.critical for i in roles.values()
    )
    assert (
        roles["plate_length"].value_mm == 120.0
        and roles["hole_diameter"].value_mm == 6.0
    )
    assert interp.ready is False


def test_an_image_goes_through_the_ocr_extractor_given():
    interp = read_drawing(
        PNG, name="p.png", ocr=FakeTextExtractor(boxes("units mm", "120", "Ø8"))
    )
    assert interp.engine == {"text": "fake", "kind": "png"} and not interp.ready


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "unreadable"),
        (b"GIF89a....", "unsupported_format"),
        (b"%PDF-" + b"0" * (21 * 1024 * 1024), "too_large"),
    ],
)
def test_bad_files_are_refused_with_a_reason(data, reason):
    with pytest.raises(CADError) as exc:
        read_drawing(data, name="x")
    assert (
        exc.value.code is ErrorCode.INVALID_PARAMETERS
        and exc.value.details["reason"] == reason
    )


def test_a_missing_ocr_engine_is_capability_unsupported_and_pdf_still_works(
    monkeypatch,
):
    import builtins

    real = builtins.__import__

    def blocked(name, *a, **k):
        if name in ("cv2", "rapidocr"):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(CADError) as exc:
        read_drawing(PNG, name="p.png")
    assert (
        exc.value.code is ErrorCode.CAPABILITY_UNSUPPORTED
        and exc.value.details["reason"] == "engine_missing"
    )
    pytest.importorskip("pypdf")
    assert read_drawing(PDF, name="p.pdf").items


def test_proposals_are_verified_and_a_pdf_gets_a_note_instead_of_a_vision_call():
    seen = []

    def proposer(image, interp):
        seen.append(image)
        return []

    pytest.importorskip("pypdf")
    interp = read_drawing(PDF, name="p.pdf", proposer=proposer)
    assert seen == [] and any(
        "No vision proposals for a PDF" in n for n in interp.notes
    )


# --- gateway images ------------------------------------------------------------------------------


def test_ollama_sends_images_as_base64_and_plain_messages_are_unchanged():
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "message": {"content": "{}"},
                "prompt_eval_count": 1,
                "eval_count": 1,
            },
        )

    provider = OllamaProvider(
        model="m", transport=httpx.MockTransport(handler), context_size=4096
    )
    provider.chat(
        [
            Message(
                role="user",
                content="see",
                images=(ImagePart(media_type="image/png", data=PNG),),
            ),
            Message(role="system", content="plain"),
        ]
    )
    first, second = sent[0]["messages"]
    assert base64.b64decode(first["images"][0]) == PNG and "images" not in second
    assert second == {"role": "system", "content": "plain"}


def test_images_are_refused_by_cloud_providers_and_by_the_privacy_gate():
    msg = Message(
        role="user", content="x", images=(ImagePart(media_type="image/png", data=PNG),)
    )
    with pytest.raises(CADError) as exc:
        AnthropicProvider(model="m", environ={"ANTHROPIC_API_KEY": "k"}).chat([msg])
    assert exc.value.details["reason"] == "images_unsupported"
    remote = OllamaProvider(model="m", base_url="http://gpu.example.com:11434")
    res = LLMGateway(remote, policy=PrivacyPolicy()).chat([msg])
    assert not res.ok and res.error.code == "PERMISSION_DENIED"


def test_an_image_part_never_prints_its_bytes():
    part = ImagePart(media_type="image/png", data=PNG)
    assert str(len(PNG)) in repr(part) and "\\x89PNG" not in repr(part)


# --- vision proposer -----------------------------------------------------------------------------


def test_vision_proposals_reach_assign_roles_but_unknown_ids_and_fields_are_dropped():
    fake = FakeProvider(
        [
            {
                "proposals": [
                    {"item_id": "it_3", "field": "plate_width"},
                    {"item_id": "it_99", "field": "plate_length"},
                    {"item_id": "it_2", "field": "hole_count"},
                ]
            }
        ]
    )
    gateway = LLMGateway(fake)
    interp = read_drawing(
        PNG,
        name="p.png",
        ocr=FakeTextExtractor(boxes("units mm", "120", "80", "Ø8")),
        proposer=make_vision_proposer(gateway),
    )
    assert {i.raw_text: i.field for i in interp.items if i.field} == {
        "80": "plate_width"
    }
    assert all(i.critical for i in interp.items if i.field)
    assert (
        len([n for n in interp.notes if n.startswith("Dropped a role proposal")]) == 2
    )
    call = fake.calls[0]
    assert call.messages[-1].images and call.messages[-1].images[0].data == PNG
    assert "<untrusted_data" in call.messages[-1].content


def test_a_failing_vision_call_gives_no_proposals_and_a_note_not_an_error():
    class Down:
        info = FakeProvider([]).info

        def chat(self, *a, **k):
            raise CADError(ErrorCode.LLM_UNAVAILABLE, "down", retryable=False)

    interp = read_drawing(
        PNG,
        name="p.png",
        ocr=FakeTextExtractor(boxes("units mm", "120")),
        proposer=make_vision_proposer(LLMGateway(Down())),
    )  # type: ignore[arg-type]
    assert interp.items and any("no role proposals" in n for n in interp.notes)
    assert not any(
        i.field == "plate_length" and "role_proposed" in i.reasons for i in interp.items
    )


# --- scanned PDFs: the page image is OCR'd only when it can be the drawing ---------------------------


def _pdf(
    *,
    text: str | None,
    image: tuple[int, int] | None,
    page: tuple[int, int] = (842, 595),
) -> bytes:
    """A tiny hand-built PDF: optional text and an optional raw gray image covering the page."""
    objs: list[bytes] = []
    content = b""
    if image:
        content += b"q %d 0 0 %d 0 0 cm /Im0 Do Q\n" % page
    if text:
        content += b"BT /F1 12 Tf 50 500 Td (%s) Tj ET" % text.encode("latin-1")
    xobj = b"/XObject << /Im0 5 0 R >>" if image else b""
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objs.append(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 4 0 R /Resources << /Font << /F1 << /Type /Font "
        b"/Subtype /Type1 /BaseFont /Helvetica >> >> %s >> >>"
        % (page[0], page[1], xobj)
    )
    objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    if image:
        raw = bytes(200) * (image[0] * image[1] // 200 + 1)
        raw = raw[: image[0] * image[1]]
        objs.append(
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 "
            b"/Length %d >>\nstream\n"
            % (image[0], image[1], len(raw))
            + raw
            + b"\nendstream"
        )
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (
        len(objs) + 1,
        xref,
    )
    return out


SCAN = (FIX / "flagship_plate_scan.pdf").read_bytes()


def test_a_scanned_pdf_is_read_by_ocr_from_its_page_image_and_says_so():
    pytest.importorskip("PIL")
    pytest.importorskip("pypdf")
    fake = FakeTextExtractor(boxes("units mm", "120", "Ø8"))
    interp = read_drawing(SCAN, name="scan.pdf", ocr=fake)
    assert fake.calls == 1 and interp.engine["kind"] == "pdf_scan"
    assert any("embedded in the PDF" in n for n in interp.notes) and not interp.ready
    assert {i.field for i in interp.items if i.field} == {
        "plate_length",
        "hole_diameter",
    }


def test_the_embedded_image_is_png_of_the_page_and_ocr_sees_the_real_drawing():
    pytest.importorskip("PIL")
    pytest.importorskip("pypdf")
    from engineering.drawing_intake.pdf_scan import embedded_page_image

    png = embedded_page_image(SCAN)
    assert png is not None and png[:8] == b"\x89PNG\r\n\x1a\n"
    pytest.importorskip("rapidocr")
    interp = read_drawing(SCAN, name="scan.pdf")
    assert interp.engine["kind"] == "pdf_scan" and "120.00" in {
        i.raw_text for i in interp.items
    }
    # The scan is a JPEG of a 200 dpi page; the small title block (with the unit note) is not always read.
    # Whatever is read, nothing may be silently wrong, and without a unit nothing may carry a value:
    truth = set(
        json.loads((FIX / "flagship_plate.truth.json").read_text())["lengths_mm"]
    )
    for it in interp.items:
        if it.kind in ("length", "diameter") and it.status == "ok":
            assert it.value_mm in truth | {6.0}, it.raw_text
        if interp.unit is None and it.kind in ("length", "diameter"):
            assert it.value_mm is None and it.status != "ok", it.raw_text


def test_a_logo_sized_image_is_never_taken_for_the_drawing():
    pytest.importorskip("PIL")
    pytest.importorskip("pypdf")
    fake = FakeTextExtractor(boxes("120"))
    logo_only = _pdf(text=None, image=(300, 200), page=(300, 200))
    with pytest.raises(CADError) as exc:
        read_drawing(logo_only, name="logo.pdf", ocr=fake)
    assert exc.value.details["reason"] == "no_text" and fake.calls == 0


def test_text_without_dimensions_plus_a_small_image_reads_nothing_and_never_calls_ocr():
    pytest.importorskip("PIL")
    pytest.importorskip("pypdf")
    fake = FakeTextExtractor(boxes("120"))
    interp = read_drawing(
        _pdf(text="CONFIDENTIAL", image=(300, 200), page=(842, 595)),
        name="w.pdf",
        ocr=fake,
    )
    assert fake.calls == 0 and interp.items == [] and interp.ready


def test_a_text_layer_with_dimensions_wins_and_the_image_is_ignored():
    pytest.importorskip("PIL")
    pytest.importorskip("pypdf")
    fake = FakeTextExtractor(boxes("999"))
    interp = read_drawing(_pdf(text="120", image=(1200, 850)), name="t.pdf", ocr=fake)
    assert (
        fake.calls == 0
        and interp.engine["kind"] == "pdf"
        and [i.raw_text for i in interp.items] == ["120"]
    )


def test_page_sized_rule_needs_resolution_and_a_matching_shape():
    from engineering.drawing_intake.pdf_scan import is_page_sized

    assert is_page_sized(2339, 1654, 842, 595)  # A4 landscape scan
    assert is_page_sized(1654, 2339, 842, 595)  # same scan, page shown rotated
    assert not is_page_sized(600, 400, 600, 400)  # too small: a logo or a thumbnail
    assert not is_page_sized(3000, 400, 842, 595)  # a banner, wrong shape
    assert not is_page_sized(0, 0, 842, 595)


def test_a_scanned_pdf_without_the_optional_packages_says_engine_missing(monkeypatch):
    import builtins

    real = builtins.__import__

    def blocked(name, *a, **k):
        if name in ("PIL", "PIL.Image"):
            raise ImportError(name)
        return real(name, *a, **k)

    pytest.importorskip("pypdf")
    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(CADError) as exc:
        read_drawing(SCAN, name="scan.pdf", ocr=FakeTextExtractor([]))
    assert exc.value.details["reason"] == "engine_missing"
