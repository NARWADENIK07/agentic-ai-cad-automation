"""F39 step 1: the hand-written drafts themselves are right. These tests need no drafting code and pass from the start.

Without them a slip in a draft would look like a fault of the drafting code later.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from drafting_support import (
    GOOD,
    PLAIN_FLANGE,
    bracket_by_hand,
    built,
    spacer_by_hand,
)

from agent_core.requirements.numbers import number_in_text, numbers_in
from cad_ir import loads
from cad_ir.models.part import PartIR
from common.errors import CADError
from llm_gateway.schema import strict_schema

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "cad_ir"
PARTS = {**GOOD, "plain_flange": PLAIN_FLANGE}


@pytest.mark.parametrize("name", PARTS)
def test_every_quote_is_in_the_request_and_holds_its_number(name):
    request, answer = PARTS[name]
    ids = [f["id"] for f in answer["features"]]
    assert len(set(ids)) == len(ids)
    for item in answer["values"] + answer["choices"]:
        assert item["feature"] in ids and item["quote"] in request, item
    for item in answer["values"]:
        assert number_in_text(item["number"], item["quote"]), item
        assert item["unit"] is None or item["unit"] in request
    names = Counter((i["feature"], i["key"]) for i in answer["values"] + answer["choices"])  # fmt: skip
    assert max(names.values()) == 1


@pytest.mark.parametrize("name", PARTS)
def test_no_written_number_is_left_over(name):
    """A number word may also count features: "two steps", "four bosses"."""
    request, answer = PARTS[name]
    used = {float(i["number"]) for i in answer["values"]}
    counts = {float(n) for n in Counter(f["type"] for f in answer["features"]).values()}
    assert set(numbers_in(request)) <= used | counts


@pytest.mark.parametrize("fixture", ["flange", "shaft_with_keyway", "enclosure"])
def test_the_fixtures_can_be_compared_by_what_is_built(fixture):
    raw = json.loads((FIXTURES / f"{fixture}.json").read_text(encoding="utf-8"))
    assert built(loads(json.dumps(raw)))


def test_bracket_and_spacer_need_no_new_operation():
    """Written by hand in CAD-IR 0.3, both translate with the operations of today. Not built in FreeCAD here."""
    assert [f[0] for f in built(spacer_by_hand())] == ["add_pad", "hole"]
    assert [f[0] for f in built(bracket_by_hand())] == ["add_pad", "hole", "hole"]


def test_the_model_cannot_answer_in_cad_ir_itself():
    """Why the draft format exists (B2): the open field of a feature has no strict form."""
    with pytest.raises(CADError):
        strict_schema(PartIR.model_json_schema())
