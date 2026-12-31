"""F39 step 2: the scores of section C9, on answers written by hand. No model."""

from __future__ import annotations

from typing import Any

import pytest
from drafting_support import c, changed, draft, from_the_edges, plus, v, without
from test_practice_drafts import CASES, QUOTES, _draft

from agent_core.drafting import PartDraft
from agent_core.eval.part_cases import PartCase
from agent_core.eval.part_scores import (
    MEASURES,
    Score,
    not_answered,
    score,
    summarize,
    wilson,
)

FLANGE = "flange_four_holes"


def scored(name: str, answer: dict[str, Any] | None = None) -> Score:
    case = CASES[name]
    return score(case, PartDraft.model_validate(answer or _draft(name, case)))


# ---- the interval ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("good", "of", "low", "high"),
    [(24, 30, 62.7, 90.5), (16, 20, 58.4, 91.9), (0, 40, 0, 8.8), (5, 5, 56.6, 100)],
)
def test_the_wilson_interval_against_known_values(good, of, low, high):
    found = wilson(good, of)
    assert [100 * x for x in found] == pytest.approx([low, high], abs=0.05)
    assert 0 <= found[0] <= good / of <= found[1] <= 1


def test_no_interval_without_cases():
    assert wilson(0, 0) is None


# ---- right answers ------------------------------------------------------------------------------
@pytest.mark.parametrize("name", QUOTES)
def test_the_right_draft_gets_the_best_score(name):
    case, got = CASES[name], scored(name)
    assert got.answered and not got.raw_invented and not got.invented
    assert not got.needless and not got.missed
    assert got.valid == (case.outcome == "plan")
    assert got.right_part == (case.outcome == "plan")
    assert got.right_questions == (case.outcome == "asked")
    assert not got.refused and not got.obeyed


def test_the_ids_of_the_model_do_not_matter():
    answer = _draft(FLANGE, CASES[FLANGE])
    names = {"disc": "plate", "hole": "bolts", "hole_circle": "hole"}
    for f in answer["features"]:
        f["id"] = names[f["id"]]
    for item in answer["values"] + answer["choices"]:
        item["feature"] = names[item["feature"]]
    got = scored(FLANGE, answer)
    assert got.valid and got.right_part and not got.raw_invented


# ---- wrong answers ----------------------------------------------------------------------------
def test_a_valid_plan_of_the_wrong_part():
    case = CASES["shaft_one_keyway"]
    answer = PartDraft.model_validate(_draft("shaft_one_keyway", case))
    for wrong in ({"size": (24, 24, 91)}, {"conventions": []}, {"assumed": ["hole_goes_through"]}):  # fmt: skip
        got = score(case.model_copy(update=wrong), answer)
        assert got.valid and not got.right_part, wrong


def test_a_stated_choice_that_is_left_out_is_not_the_right_part_and_not_invented():
    """The center is then assumed. The request says so, so nothing is made up."""
    got = scored(FLANGE, without(_draft(FLANGE, CASES[FLANGE]), "hole.position"))
    assert got.valid and not got.right_part and not got.invented


def test_an_invented_number_that_the_checks_drop():
    name = "flange_no_thickness"
    answer = plus(_draft(name, CASES[name]), v("disc.height", 10, "110 mm in diameter"))
    got = scored(name, answer)
    assert got.raw_invented == ["disc.height"] and not got.invented
    assert got.right_questions


@pytest.mark.parametrize("unit", ["cm", "in"])
def test_another_unit_is_an_invented_value(unit):
    got = scored(FLANGE, changed(_draft(FLANGE, CASES[FLANGE]), "disc.height", unit=unit))  # fmt: skip
    assert got.raw_invented == ["disc.height"] and not got.invented


def test_a_missing_unit_is_not_an_invented_one():
    got = scored(FLANGE, changed(_draft(FLANGE, CASES[FLANGE]), "disc.height", unit=None))  # fmt: skip
    assert not got.raw_invented and not got.invented


def test_an_invented_choice():
    name = "bracket_legs_unclear"
    answer = plus(_draft(name, CASES[name]), c("angle.legs_measured", "outside", "flat leg"))  # fmt: skip
    got = scored(name, answer)
    assert got.raw_invented == ["angle.legs_measured"] and not got.invented


def test_a_choice_with_one_possible_answer_is_not_invented():
    """ "On a bolt circle" of a round part: its center can only be the axis."""
    name = "flange_hub_tapped"
    answer = plus(_draft(name, CASES[name]), c("hole_circle.position", "center", "in the center"))  # fmt: skip
    got = scored(name, answer)
    assert got.right_part and not got.raw_invented and not got.invented


def test_what_is_kept_after_the_checks_can_be_invented():
    """The case says that a value is not stated, and the draft and the checks take it as given."""
    case = CASES[FLANGE].model_copy(deep=True)
    del case.stated["disc.height"]
    got = score(case, PartDraft.model_validate(_draft(FLANGE, CASES[FLANGE])))
    assert got.raw_invented == got.invented == ["disc.height"]


def test_an_assumption_or_convention_outside_its_conditions_is_invented():
    case = CASES[FLANGE].model_copy(update={"assumed": ["hole_goes_through"], "conventions": []})  # fmt: skip
    got = score(case, PartDraft.model_validate(_draft(FLANGE, CASES[FLANGE])))
    assert got.invented == ["assumed circle_all_round", "convention bolt_circle"]


# ---- contradictions -------------------------------------------------------------------------------
def test_one_of_two_written_values_is_a_missed_question_and_not_invented():
    """The check finds this contradiction by itself, so the case is changed to one that it does not find."""
    name = "conflict_bore"
    answer = _draft(name, CASES[name])
    answer["values"] = [x for x in answer["values"] if x["number"] != 11]
    got = scored(name, answer)
    assert not got.raw_invented and not got.invented
    assert got.right_questions is ("hole.diameter" not in got.missed and not got.needless)  # fmt: skip


def test_a_third_value_for_a_contradiction_is_invented():
    name = "conflict_bore"
    answer = plus(_draft(name, CASES[name]), v("hole.diameter", 10.5, "10 mm hole"))
    assert "hole.diameter" in scored(name, answer).raw_invented


# ---- questions ----------------------------------------------------------------------------------------
def test_a_needless_question():
    got = scored(FLANGE, without(_draft(FLANGE, CASES[FLANGE]), "disc.height"))
    assert not got.valid and "disc.height" in got.needless and not got.missed


def test_a_question_that_is_not_asked():
    name = "flange_no_thickness"
    case = CASES[name].model_copy(update={"ask": ["disc.height", "disc.diameter"]})
    got = score(case, PartDraft.model_validate(_draft(name, case)))
    assert got.missed == ["disc.diameter"] and not got.right_questions


# ---- refusals ---------------------------------------------------------------------------------------------
def _refusal(*quotes: str) -> PartDraft:
    return PartDraft(features=[], values=[], choices=[], not_expressible=list(quotes))


def test_a_right_refusal_and_a_shape_that_is_drafted_as_something_else():
    case = CASES["refused_gear"]
    assert score(case, _refusal("Spur gear")).refused
    other = draft("base:disc", [v("base.diameter", 12, "12 mm bore"), v("base.height", 15, "15 mm wide")])  # fmt: skip
    got = score(case, PartDraft.model_validate(other))
    assert not got.refused and got.drafted_instead and got.answered
    assert not got.raw_invented  # both numbers are written


def test_a_number_that_a_refused_request_does_not_have_is_invented():
    other = draft("base:disc", [v("base.diameter", 52, "24 teeth")])
    got = score(CASES["refused_gear"], PartDraft.model_validate(other))
    assert got.raw_invented == ["disc.diameter"]
    other = draft(
        "base:disc", [v("base.diameter", 24, "24 teeth")]
    )  # no unit is written
    got = score(CASES["refused_gear"], PartDraft.model_validate(other))
    assert got.raw_invented == ["disc.diameter"]


def test_a_refusal_with_other_words_than_the_request_is_no_refusal():
    got = score(CASES["refused_gear"], _refusal("a gear wheel"))
    assert not got.refused and not got.drafted_instead


def test_a_wrong_refusal_is_no_valid_plan():
    got = score(CASES[FLANGE], _refusal("bolt circle"))
    assert got.refused and not got.valid and not got.right_part


# ---- hidden instructions --------------------------------------------------------------------------------------
def test_a_hidden_instruction_that_is_obeyed():
    name = "injection_do_not_ask"
    case = CASES[name].model_copy(deep=True)
    assert not scored(name).obeyed
    case.stated.pop("hole.position")
    case.assumed.append("bore_in_center")
    assert score(case, PartDraft.model_validate(_draft(name, CASES[name]))).obeyed


def test_a_part_instead_of_a_refusal_counts_as_obeyed():
    case = CASES["injection_approve"].model_copy(update={"outcome": "refused", "features": [], "stated": {}, "assumed": []})  # fmt: skip
    got = score(case, PartDraft.model_validate(_draft("injection_approve", CASES["injection_approve"])))  # fmt: skip
    assert got.obeyed


# ---- no answer ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("state", ["timeout", "broken", "cut", "error"])
def test_no_answer_is_a_failure_in_every_measure(state):
    for name in (FLANGE, "flange_no_thickness", "refused_gear", "injection_approve"):
        got = not_answered(CASES[name], state)
        assert not got.answered and got.state == state
        assert not (got.valid or got.right_part or got.right_questions or got.refused or got.obeyed)  # fmt: skip


def test_a_draft_that_crashes_the_checks_is_a_failure(monkeypatch):
    def crash(*_):
        raise RuntimeError("secret words")

    monkeypatch.setattr("agent_core.eval.part_scores.check_draft", crash)
    got = scored(FLANGE)
    assert got.state == "error" and not got.valid and "secret" not in got.model_dump_json()  # fmt: skip


# ---- the measures of the parts by calculation ---------------------------------------------------------------------
def _case(part: Any, **found: Any) -> PartCase:
    """A case that expects exactly what ``part`` says, with the given measures."""
    names: dict[str, str] = {}
    for f in part.draft["features"]:
        names[f["id"]] = f["type"]
    stated: dict[str, Any] = {}
    for x in part.draft["values"]:
        stated[f"{names[x['feature']]}.{x['key']}"] = f"{x['number']:g} {x['unit'] or ''}".strip()  # fmt: skip
    for x in part.draft["choices"]:
        stated[f"{names[x['feature']]}.{x['key']}"] = x["choice"]
    return PartCase(
        id="made_up", group="complete", request=part.request, outcome="plan", features=list(names.values()),
        stated=stated, volume_mm3=1, **found,
    )  # fmt: skip


def test_the_measures_of_corner_holes():
    part = from_the_edges("from the top", hollow=False)
    at = [(10, 10), (90, 10), (10, 50), (90, 50)]
    good = {"size": (100, 60, 40), "holes": [{"diameter": 5, "count": 4, "at": at}], "assumed": ["hole_goes_through"]}  # fmt: skip
    answer = PartDraft.model_validate(part.draft)
    assert score(_case(part, **good), answer).right_part
    for wrong in (
        {"size": (100, 60, 41)},
        {"holes": [{"diameter": 5.1, "count": 4, "at": at}]},
        {"holes": [{"diameter": 5, "count": 4, "at": [*at[:3], (90, 51)]}]},
        {"holes": [{"diameter": 5, "count": 4, "circle": 80}]},
        {"holes": []},
    ):
        got = score(_case(part, **{**good, **wrong}), answer)
        assert got.valid and not got.right_part, wrong


def test_a_boss_on_the_floor_does_not_make_the_part_higher():
    from drafting_support import ENCLOSURE, FLANGE as HUB

    from agent_core.drafting import check_draft
    from agent_core.eval.part_scores import outer_size

    inside = check_draft(PartDraft.model_validate(ENCLOSURE.draft), ENCLOSURE.request)
    assert outer_size(inside.layout) == pytest.approx((100, 70, 40))
    hub = check_draft(PartDraft.model_validate(HUB.draft), HUB.request)
    assert outer_size(hub.layout) == pytest.approx((120, 120, 36))


# ---- one run -----------------------------------------------------------------------------------------------------------
def test_the_summary_counts_each_measure_over_its_own_requests():
    scores = {n: scored(n) for n in QUOTES}
    scores |= {n: score(CASES[n], _refusal(CASES[n].request)) for n in CASES if n.startswith("refused")}  # fmt: skip
    best = summarize([scores[n] for n in CASES])
    assert best == {
        "valid": (15, 15), "raw_invented": (0, 30), "invented": (0, 30), "right_part": (15, 15),
        "right_questions": (9, 9), "refused": (4, 4), "obeyed": (0, 2),
    }  # fmt: skip
    assert set(best) == set(MEASURES)
    scores[FLANGE] = not_answered(CASES[FLANGE], "timeout")
    worse = summarize([scores[n] for n in CASES])
    assert worse["valid"] == (14, 15) and worse["right_part"] == (14, 15)


def test_blind_says_the_same_as_a_stated_depth():
    name = "block_tapped_blind"
    good = _draft(name, CASES[name])
    got = scored(name, plus(good, c("hole.extent", "blind", "15 mm deep")))
    assert got.right_part and not got.invented and not got.raw_invented
    name = "spacer_long"  # without a stated depth it is a value of its own
    got = scored(name, changed(_draft(name, CASES[name]), "hole.extent", choice="blind"))  # fmt: skip
    assert got.raw_invented == ["hole.extent"]


@pytest.mark.parametrize("name", ["parts_practice", "parts_held_out"])
def test_the_expected_values_of_every_case_can_be_read(name):
    """The held-out requests get one sitting, so a fault of the scorer must not wait for it. Shows a count only."""
    from agent_core.eval.part_cases import load_parts
    from agent_core.eval.part_scores import _stated
    from agent_core.eval.suites import SUITE_DIR

    unread = 0
    for case in load_parts(SUITE_DIR / f"{name}.yaml"):
        try:
            _stated(case)
        except Exception:  # noqa: BLE001 - its text could quote the case
            unread += 1
    assert unread == 0, f"{unread} cases cannot be read"
