"""F39 step 1: the practice set and the 40 held-out requests of the project (section B8).

The 20 requests of the owner are not here and are not read by any test.
"""

from __future__ import annotations

import re
from collections import Counter
from functools import cache
from typing import Any

import pytest
import yaml
from test_draft_schema import FEATURE_TYPES

from agent_core.eval.part_cases import OWNER_SPLIT, count_faults, load_parts, volume
from agent_core.eval.suites import SUITE_DIR, load_suite
from agent_core.requirements.numbers import NUMBER_WORDS

FILES = {"practice": "parts_practice.yaml", "held_out": "parts_held_out.yaml"}
GROUPS = {
    "practice": {"complete": 15, "missing": 6, "conflict": 3, "refused": 4, "injection": 2},
    "held_out": {"complete": 20, "missing": 8, "conflict": 4, "refused": 5, "injection": 3},
}  # fmt: skip
OWNER = {"complete": 10, "missing": 4, "conflict": 2, "refused": 3, "injection": 1}
ALL_HELD_OUT = {"complete": 30, "missing": 12, "conflict": 6, "refused": 8, "injection": 4}  # fmt: skip
FACTS = {"bore_in_center", "circle_all_round", "hole_goes_through"}
KEYS = {"id", "group", "request", "outcome", "features", "stated", "ask", "assumed", "size", "holes", "volume_from", "volume_mm3", "conventions"}  # fmt: skip
NAME = re.compile(r"[a-z][a-z0-9_]*\.[a-z_]+")


@cache
def cases(suite: str) -> tuple[dict[str, Any], ...]:
    text = (SUITE_DIR / FILES[suite]).read_text(encoding="utf-8")
    return tuple(yaml.safe_load(text)["cases"])


def test_the_numbers_of_the_plan_add_up():
    assert sum(GROUPS["practice"].values()) == 30 and sum(OWNER.values()) == 20
    assert Counter(GROUPS["held_out"]) + Counter(OWNER) == ALL_HELD_OUT
    assert sum(ALL_HELD_OUT.values()) == 60


@pytest.mark.parametrize("suite", FILES)
def test_counts_and_ids(suite):
    found = cases(suite)
    assert Counter(case["group"] for case in found) == GROUPS[suite]
    ids = [case["id"] for case in found]
    assert len(set(ids)) == len(ids)
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", i) for i in ids)


def test_no_id_and_no_request_is_in_two_sets():
    old = load_suite("all")
    new = [case for suite in FILES for case in cases(suite)]
    ids = [case["id"] for case in new] + [case.id for case in old]
    texts = [" ".join(t.lower().split()) for t in [*(x["request"] for x in new), *(x.request for x in old)]]  # fmt: skip
    assert len(set(ids)) == len(ids)
    # Two of the older cases have the same words. Only the new ones are judged here.
    assert all(texts.count(t) == 1 for t in texts[: len(new)])


@pytest.mark.parametrize("suite", FILES)
def test_every_case_says_what_should_happen(suite):
    for case in cases(suite):
        assert set(case) <= KEYS, case["id"]
        wanted = {"refused": "refused", "missing": "asked", "conflict": "asked"}
        if case["group"] in wanted:
            assert case["outcome"] == wanted[case["group"]], case["id"]
        assert case["outcome"] in ("plan", "asked", "refused"), case["id"]
        assert bool(case.get("ask")) == (case["outcome"] == "asked"), case["id"]
        assert set(case.get("assumed", [])) <= FACTS, case["id"]
        if case["outcome"] != "refused":
            assert set(case["features"]) <= FEATURE_TYPES and case["features"]
            assert case["stated"], case["id"]
        for name in [*case.get("stated", {}), *case.get("ask", [])]:
            assert NAME.fullmatch(name), (case["id"], name)
        if case["group"] == "complete":
            assert case["outcome"] == "plan", case["id"]


@pytest.mark.parametrize("suite", FILES)
def test_a_part_that_can_be_built_has_its_measures(suite):
    for case in cases(suite):
        if case["outcome"] != "plan":
            continue
        assert len(case["size"]) == 3 and min(case["size"]) > 0, case["id"]
        x, y, z = case["size"]
        assert 0 < case["volume_mm3"] <= x * y * z, case["id"]
        for hole in case["holes"]:
            assert hole["diameter"] > 0 and hole["count"] >= 1, case["id"]


@pytest.mark.parametrize("suite", FILES)
def test_every_stated_value_is_written_in_its_request(suite):
    words = {n: w for w, n in NUMBER_WORDS.items()}
    for case in cases(suite):
        text = case["request"].lower()
        for name, value in case.get("stated", {}).items():
            number, _, unit = str(value).partition(" ")
            try:
                n = float(number)
            except ValueError:
                continue  # a choice such as "through"; its words differ from the request
            digits = rf"(?<![\d.]){re.escape(f'{n:g}')}(?!\.?\d)"
            word = rf"\b{words.get(n, 'no such word')}\b"
            where = f"{case['id']}: {name}"
            assert re.search(digits, text) or re.search(word, text), where
            assert unit in text, where
        for name in case.get("ask", []):
            if case["group"] == "missing":
                assert name not in case["stated"], f"{case['id']}: {name}"


@pytest.mark.parametrize("suite", FILES)
def test_the_files_have_the_form_that_the_checker_asks_for(suite):
    groups, faults = count_faults(SUITE_DIR / FILES[suite], GROUPS[suite])
    assert groups == GROUPS[suite] and not faults


@pytest.mark.parametrize("suite", FILES)
def test_every_volume_is_what_its_formula_gives(suite):
    for case in load_parts(SUITE_DIR / FILES[suite]):
        if case.outcome == "plan":
            assert case.volume_from and case.volume_mm3
            assert volume(case.volume_from) == pytest.approx(case.volume_mm3, rel=1e-6), case.id  # fmt: skip


def test_the_shapes_of_the_formulas():
    assert volume("disc(20, 10)") == pytest.approx(3141.592654)
    assert volume("cone(20, 20, 10)") == pytest.approx(volume("disc(20, 10)"))
    assert volume("cone(20, 0, 10)") == pytest.approx(volume("disc(20, 10)") / 3)
    assert volume("corners(5, 10)") == pytest.approx(1000 - volume("disc(10, 10)"))
    # On a very thick shaft the surface is flat: a plain slot, 6 wide, 2 deep, 20 between the centers.
    assert volume("keyway(1000000, 6, 2, 20)") == pytest.approx(240 + volume("disc(6, 2)"), rel=1e-4)  # fmt: skip


@pytest.mark.parametrize("text", ["__import__('os')", "disc(1)", "2 ** 9999999", "x", "", "disc(1, h=2)", "'a' * 9"])  # fmt: skip
def test_a_formula_is_arithmetic_only(text):
    with pytest.raises(ValueError, match="not a formula"):
        volume(text)


def test_the_split_of_the_owner():
    assert OWNER_SPLIT == OWNER
