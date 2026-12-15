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
    return [TextBox(text=t, page=1, x=0.1, y=0.05 * i, w=0.05, h=0.02, confidence=0.99, source="ocr")
            for i, t in enumerate(texts)]


# --- service -------------------------------------------------------------------------------------

def test_kinds_come_from_the_bytes_not_the_name():
    assert detect_kind(PDF) == "pdf" and detect_kind(PNG) == "png" and detect_kind(b"\xff\xd8\xff\xe0abc") == "jpeg"
    assert detect_kind(b"GIF89a") is None and detect_kind(b"<svg/>") is None


def test_a_pdf_is_read_as_text_and_roles_are_assigned_and_critical():
    pytest.importorskip("pypdf")
    interp = read_drawing(PDF, name="../../etc/passwd/plate<x>.png")
    assert interp.source_name == "platex.png"  # last path part, markup characters removed: a label only
    assert interp.engine["kind"] == "pdf" and len(interp.source_sha256) == 64 and interp.unit == "mm"
    roles = {i.field: i for i in interp.items if i.field}
    assert set(roles) == {"plate_length", "hole_diameter"} and all(i.critical for i in roles.values())
    assert roles["plate_length"].value_mm == 120.0 and roles["hole_diameter"].value_mm == 6.0
    assert interp.ready is False


def test_an_image_goes_through_the_ocr_extractor_given():
    interp = read_drawing(PNG, name="p.png", ocr=FakeTextExtractor(boxes("units mm", "120", "Ø8")))
    assert interp.engine == {"text": "fake", "kind": "png"} and not interp.ready


@pytest.mark.parametrize(("data", "reason"), [
    (b"", "unreadable"), (b"GIF89a....", "unsupported_format"), (b"%PDF-" + b"0" * (21 * 1024 * 1024), "too_large"),
])
def test_bad_files_are_refused_with_a_reason(data, reason):
    with pytest.raises(CADError) as exc:
        read_drawing(data, name="x")
    assert exc.value.code is ErrorCode.INVALID_PARAMETERS and exc.value.details["reason"] == reason


def test_a_missing_ocr_engine_is_capability_unsupported_and_pdf_still_works(monkeypatch):
    import builtins

    real = builtins.__import__

    def blocked(name, *a, **k):
        if name in ("cv2", "rapidocr"):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", blocked)
    with pytest.raises(CADError) as exc:
        read_drawing(PNG, name="p.png")
    assert exc.value.code is ErrorCode.CAPABILITY_UNSUPPORTED and exc.value.details["reason"] == "engine_missing"
    pytest.importorskip("pypdf")
    assert read_drawing(PDF, name="p.pdf").items


def test_proposals_are_verified_and_a_pdf_gets_a_note_instead_of_a_vision_call():
    seen = []

    def proposer(image, interp):
        seen.append(image)
        return []

    pytest.importorskip("pypdf")
    interp = read_drawing(PDF, name="p.pdf", proposer=proposer)
    assert seen == [] and any("No vision proposals for a PDF" in n for n in interp.notes)


# --- gateway images ------------------------------------------------------------------------------

def test_ollama_sends_images_as_base64_and_plain_messages_are_unchanged():
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "{}"}, "prompt_eval_count": 1, "eval_count": 1})

    provider = OllamaProvider(model="m", transport=httpx.MockTransport(handler), context_size=4096)
    provider.chat([Message(role="user", content="see", images=(ImagePart(media_type="image/png", data=PNG),)),
                   Message(role="system", content="plain")])
    first, second = sent[0]["messages"]
    assert base64.b64decode(first["images"][0]) == PNG and "images" not in second
    assert second == {"role": "system", "content": "plain"}


def test_images_are_refused_by_cloud_providers_and_by_the_privacy_gate():
    msg = Message(role="user", content="x", images=(ImagePart(media_type="image/png", data=PNG),))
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
    fake = FakeProvider([{"proposals": [
        {"item_id": "it_3", "field": "plate_width"}, {"item_id": "it_99", "field": "plate_length"},
        {"item_id": "it_2", "field": "hole_count"},
    ]}])
    gateway = LLMGateway(fake)
    interp = read_drawing(PNG, name="p.png", ocr=FakeTextExtractor(boxes("units mm", "120", "80", "Ø8")),
                          proposer=make_vision_proposer(gateway))
    assert {i.raw_text: i.field for i in interp.items if i.field} == {"80": "plate_width"}
    assert all(i.critical for i in interp.items if i.field)
    assert len([n for n in interp.notes if n.startswith("Dropped a role proposal")]) == 2
    call = fake.calls[0]
    assert call.messages[-1].images and call.messages[-1].images[0].data == PNG
    assert "<untrusted_data" in call.messages[-1].content


def test_a_failing_vision_call_gives_no_proposals_and_a_note_not_an_error():
    class Down:
        info = FakeProvider([]).info

        def chat(self, *a, **k):
            raise CADError(ErrorCode.LLM_UNAVAILABLE, "down", retryable=False)

    interp = read_drawing(PNG, name="p.png", ocr=FakeTextExtractor(boxes("units mm", "120")),
                          proposer=make_vision_proposer(LLMGateway(Down())))  # type: ignore[arg-type]
    assert interp.items and any("no role proposals" in n for n in interp.notes)
    assert not any(i.field == "plate_length" and "role_proposed" in i.reasons for i in interp.items)
