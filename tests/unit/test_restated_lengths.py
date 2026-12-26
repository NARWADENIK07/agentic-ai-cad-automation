"""F36, CH-6-CONFLICT: the text gives one length twice, the model reports one of them. Code has to see the other."""

from __future__ import annotations

import pytest

from agent_core.requirements import ExtractedField, ExtractionResult
from agent_core.requirements.verify import build_requirements

HOLES = ", 8 mm thick, four 7 mm holes 12 mm from the edges."


def build(intent: str, request: str, *fields: tuple, attachments=None):
    items = [
        ExtractedField(field=f, value=v, unit=u, source_span=s) for f, v, u, s in fields
    ]
    return build_requirements(
        intent,
        ExtractionResult(fields=items),
        request=request,
        attachments=attachments,
    )


def conflicts(issues) -> list[str]:
    return [i.field for i in issues if i.reason == "conflict"]


@pytest.mark.parametrize(
    "request_text,field",
    [
        ("Box 10 cm long (120 mm).", ("length", 10, "cm", "10 cm long")),
        ("Box 10 cm long (120 mm).", ("length", 10, "cm", "10 cm long (120 mm)")),
        ("Box 10 cm long (120 mm).", ("length", 120, "mm", "120 mm")),
        ("Box 120 mm long (that is 6 in).", ("length", 120, "mm", "120 mm long")),
        ("Box 120 mm (= 6 in) long.", ("length", 120, "mm", "120 mm")),
        ("Box 120 mm long, i.e. 6 in.", ("length", 120, "mm", "120 mm long")),
        ("Box 10 cm long (104 mm).", ("length", 10, "cm", "10 cm long")),
    ],
)
def test_a_second_length_that_differs_is_asked(request_text, field):
    found, issues = build("create_box", request_text, field)
    assert "length" not in found and conflicts(issues) == ["length"]
    question = issues[0].question
    assert "stated twice" in question


@pytest.mark.parametrize(
    "request_text,field",
    [
        ("Box 10 cm long (100 mm).", ("length", 10, "cm", "10 cm long")),
        ("Box 4 in long (101.6 mm).", ("length", 4, "in", "4 in long")),
        ("Box 4 in long (102 mm).", ("length", 4, "in", "4 in long")),
        ("Box 120 mm long (4.72 in).", ("length", 120, "mm", "120 mm long")),
        ("Box 100 mm long (±0.5 mm).", ("length", 100, "mm", "100 mm long")),
        ("Box 100 mm long (40 mm wide).", ("length", 100, "mm", "100 mm long")),
        ("Box 100 mm long (see note 3).", ("length", 100, "mm", "100 mm long")),
    ],
)
def test_the_same_length_or_another_dimension_is_not_asked(request_text, field):
    found, issues = build("create_box", request_text, field)
    assert "length" in found and issues == []


def test_only_the_field_that_the_words_name_is_asked():
    text = "Box 50 mm long, 50 mm wide (60 mm), 20 mm high."
    found, issues = build(
        "create_box",
        text,
        ("length", 50, "mm", text),
        ("width", 50, "mm", text),
        ("height", 20, "mm", "20 mm high"),
    )
    assert conflicts(issues) == ["width"] and set(found) == {"length", "height"}


def test_a_later_sentence_that_changes_the_length_is_asked():
    text = (
        f"Mounting plate 120 mm long, 60 mm wide{HOLES} The plate must be 150 mm long."
    )
    for value in (120, 150):
        found, issues = build(
            "create_mounting_plate",
            text,
            ("plate_length", value, "mm", f"{value} mm long"),
            ("plate_width", 60, "mm", "60 mm wide"),
        )
        assert conflicts(issues) == ["plate_length"] and "plate_width" in found


def test_a_length_of_a_hole_or_slot_is_not_the_length_of_the_plate():
    text = "Mounting plate 120 mm long with a slot 30 mm long."
    found, issues = build(
        "create_mounting_plate", text, ("plate_length", 120, "mm", "120 mm long")
    )
    assert "plate_length" in found and issues == []


def test_texts_are_not_mixed():
    """A note cannot make a value of the request doubtful by naming another."""
    found, issues = build(
        "create_box",
        "Box 50 mm long.",
        ("length", 50, "mm", "50 mm long"),
        attachments=[("note.txt", "Box 70 mm long.")],
    )
    assert "length" in found and issues == []


def test_a_new_value_is_covered_too():
    text = "In document plate change plate_width to 10 cm (95 mm)."
    found, issues = build("modify_parameter", text, ("new_value", 10, "cm", "10 cm"))
    assert conflicts(issues) == ["new_value"]


def test_a_hostile_text_is_quick():
    text = "Box 10 cm " + "long " * 20_000 + "(" * 5_000
    found, _ = build("create_box", text, ("length", 10, "cm", "10 cm"))
    assert "length" in found


@pytest.mark.parametrize(
    "span,expected",
    [
        ("from the lower-left corner", "plate_corner"),
        ("from the edges", "plate_edges"),
        ("from the edges at the corner", "plate_edges"),
    ],
)
def test_the_reference_is_what_the_quoted_words_say(span, expected):
    """Measured on llama3.1:8b: it quotes "from the lower-left corner" and answers plate_edges."""
    found, _ = build(
        "create_mounting_plate",
        f"Two holes at (10, 10) and (90, 50) mm {span}.",
        ("hole_reference", "plate_edges", None, span),
    )
    assert found["hole_reference"].value == expected
