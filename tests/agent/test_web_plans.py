"""F39 step 4a: the plans that the tests of the web plan card use are those of the real plan code."""

from __future__ import annotations

from web_plans import FILE, plans, text


def test_the_plans_of_the_web_tests_are_what_the_plan_code_makes(tmp_path):
    assert FILE.read_text(encoding="utf-8") == text(plans(tmp_path)), (
        "The plan code makes other plans now. Look at the difference, then run: python tests/agent/web_plans.py"
    )


def test_the_examples_show_what_the_card_has_to_show(tmp_path):
    found = {name: a["plan"] for name, a in plans(tmp_path).items()}
    parts = ("flange", "enclosure", "shaft", "bracket", "spacer")
    assert all(found[n]["intent"] == "create_part" and found[n]["assumptions"] == [] for n in parts)  # fmt: skip
    assert len(found["assumed_flange"]["assumptions"]) == 4
    assert sum(p["source"] == "default" for p in found["assumed_flange"]["parameters"]) == 1  # fmt: skip
    assert sum("could not be worked out" in o for o in found["crossing_holes"]["expected_outputs"]) == 2  # fmt: skip
    assert [p["id"] for p in found["plate_assumed"]["parameters"] if p["source"] == "default"] == ["hole_edge_offset"]  # fmt: skip
