"""F36: the scores, on small results made by hand."""

from __future__ import annotations

import pytest

from agent_core.eval.metrics import (
    Call,
    Outcome,
    proposed_values,
    same_value,
    score,
    summarize,
)
from agent_core.eval.suites import Case, Value


def mm(number: float) -> Value:
    return Value(number=number, unit="mm")


BOX = Case(
    id="box",
    group="g",
    request="Box 50 mm long, 30 mm wide.",
    intent="create_box",
    status="needs_clarification",
    missing=("height",),
    stated={"length": (mm(50),), "width": (mm(30),)},
)
CAR = Case(
    id="car",
    group="g",
    request="A car.",
    intent="unsupported",
    status="failed",
    error_code="CAPABILITY_UNSUPPORTED",
)


def outcome(**kw) -> Outcome:
    base = {
        "case_id": "box",
        "status": "needs_clarification",
        "intent": "create_box",
        "asked": ["height"],
        "held": {"length": mm(50), "width": mm(30)},
    }
    return Outcome(**{**base, **kw})


def extraction(*fields: tuple, **kw) -> Call:
    names = ("field", "value", "unit")
    answer = {"fields": [dict(zip(names, f, strict=True)) for f in fields]}
    return Call(step="ExtractionResult", answer=answer, **kw)


def test_a_right_result_passes():
    found = score(BOX, outcome())
    assert found.passed and found.fields == (2, 2) and found.problems == []


def test_an_invented_value_fails_although_everything_else_is_right():
    held = {"length": mm(50), "width": mm(30), "height": mm(10)}
    found = score(BOX, outcome(held=held))
    assert not found.passed and found.invented == ["height = 10 mm"]


def test_a_missed_question_and_a_needless_one():
    found = score(BOX, outcome(asked=["width"], held={"length": mm(50)}))
    assert not found.passed
    assert (found.asked, found.needed, found.asked_and_needed) == (1, 1, 0)
    assert "did not ask for height" in found.problems
    assert "asked for width without need" in found.problems


def test_an_invented_unit_and_choice_of_the_model_are_seen():
    case = Case(
        id="p",
        group="g",
        request="Plate 120 long.",
        intent="create_mounting_plate",
        status="needs_clarification",
        missing=("plate_length",),
        stated={"plate_length": (Value(number=120),)},
    )
    call = extraction(
        ("plate_length", 120, "mm"), ("hole_reference", "plate_edges", None)
    )
    got = Outcome(
        case_id="p",
        status="needs_clarification",
        intent="create_mounting_plate",
        asked=["plate_length"],
        calls=[call],
    )
    found = score(case, got)
    assert found.passed and found.invented == []
    assert found.raw_invented == [
        "plate_length = 120 mm",
        "hole_reference = plate_edges",
    ]
    plain = got.model_copy(update={"calls": [extraction(("plate_length", 120, None))]})
    assert score(case, plain).raw_invented == []


def test_values_are_compared_in_millimetres():
    assert same_value(Value(number=1, unit="inch"), mm(25.4))
    assert not same_value(Value(number=1), mm(1))
    assert not same_value(Value(number=3, unit="cubits"), mm(3))
    assert same_value(Value(text="Box"), Value(text="box"))
    a = Value(points=((1, 2), (3, 4)), unit="cm")
    b = Value(points=((30, 40), (10, 20)), unit="mm")
    assert same_value(a, b)
    assert not same_value(a, Value(points=((30, 40),), unit="mm"))
    assert not same_value(a, mm(1))


def test_one_edge_distance_may_be_reported_as_two_offsets():
    case = Case(
        id="e",
        group="g",
        request="10 mm from the edges",
        intent="create_mounting_plate",
        status="classified",
        stated={"hole_edge_offset": (mm(10),)},
    )
    got = Outcome(
        case_id="e",
        status="classified",
        intent="create_mounting_plate",
        held={"hole_offset_x": mm(10), "hole_offset_y": mm(10)},
    )
    found = score(case, got)
    assert found.passed and found.fields == (1, 1) and found.invented == []
    half = got.model_copy(update={"held": {"hole_offset_x": mm(10)}})
    assert not score(case, half).passed


def test_a_request_that_cannot_be_built_must_be_refused():
    refused = Outcome(
        case_id="car",
        status="failed",
        intent="unsupported",
        error_code="CAPABILITY_UNSUPPORTED",
    )
    assert score(CAR, refused).passed
    built = Outcome(case_id="car", status="classified", intent="create_box")
    assert not score(CAR, built).passed
    down = refused.model_copy(update={"error_code": "LLM_UNAVAILABLE", "intent": None})
    assert not score(CAR, down).passed


def test_only_the_first_answer_of_a_step_counts_for_the_model():
    calls = [
        Call(step="IntentClassification", error="temporarily_unavailable"),
        Call(step="IntentClassification", text="oops"),
        Call(step="IntentClassification", answer={"intent": "create_box"}),
        extraction(("length", 50, "mm"), ("width", "30", "mm")),
    ]
    found = score(BOX, outcome(calls=calls))
    assert found.schema_valid == (1, 2) and not found.raw_intent_ok
    assert found.raw_fields == (2, 2)


def test_odd_answers_do_not_crash():
    answer = {
        "fields": [
            {"field": "length", "value": None},
            {"field": "hole_positions", "value": [[1, 2, 3]], "unit": "mm"},
            {"field": "shell", "value": "rm"},
        ]
    }
    assert [f for f, _ in proposed_values(answer)] == ["hole_positions", "shell"]
    assert proposed_values(None) == []


def test_summary():
    calls = [
        Call(step="x", latency_ms=ms, prompt_tokens=10, completion_tokens=1, cost_microusd=5)
        for ms in (100, 200, 300, 4000)
    ]  # fmt: skip
    bad = outcome(held={"length": mm(50), "width": mm(30), "height": mm(1)}, asked=[])
    car = Outcome(case_id="car", status="classified", intent="create_box")
    got = summarize({"box": BOX, "car": CAR}, [outcome(calls=calls), bad, car])
    assert got.passed == (1, 3) and got.invented_cases == (1, 3)
    assert got.intent == (2, 3) and got.refused == (0, 1)
    assert got.precision == (1, 1) and got.recall == (1, 2)
    assert got.fields == (4, 4)
    assert (got.latency_p50_ms, got.latency_p95_ms) == (200, 4000)
    assert (got.prompt_tokens, got.completion_tokens, got.cost_microusd) == (40, 4, 20)


def test_an_empty_summary_has_no_division_by_zero():
    assert summarize({}, []).passed == (0, 0)


@pytest.mark.parametrize("field", ["shell_command", "diameter"])
def test_a_case_with_a_field_of_another_intent_is_refused(field):
    with pytest.raises(ValueError):
        Case(id="x", group="g", request="r", intent="create_box", status="classified", missing=(field,))  # fmt: skip
