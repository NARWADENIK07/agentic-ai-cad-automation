"""F35: the check that decides whether a model's answer may be shown."""

from __future__ import annotations

import pytest

from agent_core.knowledge_answers import (
    ModelAnswer,
    is_plain_question,
    is_question_not_change,
    lacks_the_number,
    passage_text,
    quantities,
    reference,
    refusal,
    without_repeats,
)

PASSAGES = {
    "P1": "Keep M8 hole centers 12.5 mm from the edge. Parts return on Friday.",
    "P2": "Section: Offcuts\nPut offcuts in the yellow bin. Wait 4 days.",
}


def check(text: str, *cited: str, found: bool = True) -> str | None:
    answer = ModelAnswer.model_validate(
        {"found": found, "sentences": [{"text": text, "passages": list(cited)}]}
    )
    return refusal(answer, PASSAGES)


def test_a_sentence_with_a_sent_passage_is_accepted() -> None:
    assert check("Offcuts go in the yellow bin.", "P2") is None
    assert check("Offcuts go in the bin; parts return on Friday.", "P1", "P2") is None


@pytest.mark.parametrize(
    ("text", "cited", "why"),
    [
        ("Offcuts go in the yellow bin.", (), "no_citation"),
        ("Offcuts go in the yellow bin.", ("P3",), "unknown_passage"),
        ("Offcuts go in the yellow bin.", ("P2", "p1"), "unknown_passage"),
        ("  ", ("P2",), "empty_text"),
        ("Keep 15 mm from the edge.", ("P1",), "number_not_in_passage"),
        ("Keep 12.5 mm from the edge.", ("P2",), "number_not_in_passage"),
        ("Keep 12.5 cm from the edge.", ("P1",), "number_not_in_passage"),
        ("This holds for M10 holes.", ("P1",), "number_not_in_passage"),
        ("Wait 4 hours.", ("P2",), "number_not_in_passage"),
        ("Wait five days.", ("P2",), "number_not_in_passage"),
    ],
)
def test_what_is_refused(text: str, cited: tuple[str, ...], why: str) -> None:
    assert check(text, *cited) == why


@pytest.mark.parametrize(
    "text",
    [
        "Keep 12.5 mm from the edge.",
        "Keep 12,5 mm from the edge.",
        "Keep 12.50 millimetres from the edge.",
        "Keep 12.5 from the edge of M8 holes.",
        "One of the rules is about M8 holes.",
    ],
)
def test_the_same_number_written_in_another_way_is_accepted(text: str) -> None:
    assert check(text, "P1") is None


def test_a_number_word_and_a_digit_are_the_same_number() -> None:
    assert check("Wait four days.", "P2") is None


def test_found_without_sentences_and_one_bad_item_refuse_the_whole_answer() -> None:
    assert refusal(ModelAnswer(found=True), PASSAGES) == "no_sentences"
    mixed = ModelAnswer.model_validate(
        {
            "found": True,
            "sentences": [
                {"text": "Offcuts go in the yellow bin.", "passages": ["P2"]},
                {"text": "Always wear gloves.", "passages": []},
            ],
        }
    )
    assert refusal(mixed, PASSAGES) == "no_citation"


def test_a_number_with_a_thousands_comma_equals_only_itself() -> None:
    assert quantities("1,000 mm") == [("1,000", "mm")]
    assert refusal(
        ModelAnswer.model_validate(
            {"found": True, "sentences": [{"text": "1000 mm", "passages": ["P"]}]}
        ),
        {"P": "1,000 mm"},
    )


def test_in_before_an_article_is_no_unit() -> None:
    assert quantities("put 4 in the bin") == [(4.0, None)]
    assert quantities("4 in long") == [(4.0, "in")]


def test_the_reference_has_no_passage_text_and_the_model_reads_no_file_name() -> None:
    hit = {
        "text": "secret text",
        "score": 0.4,
        "citation": {
            "document_id": "art_1",
            "document_name": "rules.md",
            "document_sha256": "0",
            "chunk_id": "c1",
            "page": 2,
            "heading_path": ["A", "B"],
            "quote": "secret text",
        },
    }
    assert "secret" not in str(reference("P1", hit))
    assert passage_text(hit) == "Section: A > B\nsecret text"


@pytest.mark.parametrize(
    "text",
    [
        "what colour is the van",
        "Who cleans the hall?",
        "at which gate do visitors wait",
        "How is a ladder checked?",
        "What about visitors?",
    ],
)
def test_a_plain_question(text: str) -> None:
    assert is_plain_question(text)


@pytest.mark.parametrize(
    "text",
    [
        "Design an L-shaped bracket 100 mm long.",
        "How do I design a car?",
        "How about a sphere?",
        "What about another gear?",
        "Can you make a chair?",
        "Which of the plates can be 12 mm thick?",
        "a song about the sea",
        "what " * 200,
    ],
)
def test_what_could_be_a_build_request_is_no_plain_question(text: str) -> None:
    assert not is_plain_question(text)


def test_only_exact_repeats_are_left_out() -> None:
    texts = ["Wait 4 days.", "wait  4 days", "Wait 4 days in the hall.", "Wait."]
    items = [{"text": t, "passages": ["P2"]} for t in texts]
    answer = ModelAnswer.model_validate({"found": True, "sentences": items})
    assert [s["text"] for s in without_repeats(answer)] == [texts[0], *texts[2:]]


@pytest.mark.parametrize(
    ("text", "question"),
    [
        ("how far should a hole be from the edge of the plate", True),
        ("Which tool removes burrs?", True),
        ("What if the plate is 12 mm thick?", False),
        ("Why not change the thickness to 12?", False),
        ("How do I move the hole closer to the edge?", False),
        ("What is the plate thickness now?", False),
        ("Set the width to twelve", False),
        ("Design an L-shaped bracket 100 mm long.", False),
    ],
)
def test_a_question_is_told_from_a_change(text: str, question: bool) -> None:
    assert is_question_not_change(text) is question


@pytest.mark.parametrize(
    ("question", "answer", "lacks"),
    [
        ("how many cartons may be stacked", "Cartons are stacked by customer.", True),
        ("how many cartons may be stacked", "Stack four cartons.", False),
        ("how many cartons may be stacked", "One of the crew stacks them.", True),
        ("How many coats?", "A single coat is enough.", False),
        ("how many sheets arrive", "Sheets arrive in the T6 temper.", True),
        ("the smallest thickness in millimetres?", "Use calipers.", True),
        ("the smallest thickness in millimetres?", "At least 3 mm.", False),
        ("how far from the edge", "Well away from the edge.", False),  # not covered
        ("how long does it take", "Allow a full week.", False),  # not covered
        ("what do we do in the hall", "Sweep it.", False),
    ],
)
def test_a_number_that_was_asked_for_has_to_be_there(
    question: str, answer: str, lacks: bool
) -> None:
    assert lacks_the_number(question, [{"text": answer, "citations": ["P1"]}]) is lacks
