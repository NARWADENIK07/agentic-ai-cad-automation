"""F09: every golden case yields the expected intent, requirements and missing list."""

from __future__ import annotations

import pytest
from agent_test_support import IDS, load_cases, make_graph, script_for

from agent_core.graph import start_request
from llm_gateway import FakeProvider

CASES = load_cases()


def test_golden_set_is_big_enough_and_covers_the_required_kinds():
    ids = {c["id"] for c in CASES}
    assert len(CASES) >= 15 and len(ids) == len(CASES)
    for needed in (
        "plate_complete",
        "plate_no_offset",
        "plate_conflicting_units",
        "plate_equally_spaced_ambiguous",
        "unsupported_car",
        "injection_in_attachment",
    ):
        assert needed in ids


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_golden_case(case):
    provider = FakeProvider(script_for(case))
    result = start_request(
        make_graph(provider),
        user_request=case["request"],
        attachments=case.get("attachments"),
        **IDS,
    )
    exp = case["expect"]
    assert result.status == exp["status"]
    if "intent" in exp:
        assert result.intent == exp["intent"]
    missing = [m["field"] for m in result.missing_information]
    if "missing" in exp:
        assert sorted(missing) == sorted(exp["missing"])
    for field in exp.get("missing_includes", []):
        assert field in missing
    for field, reason in exp.get("reasons", {}).items():
        assert (
            next(m for m in result.missing_information if m["field"] == field)["reason"]
            == reason
        )
    for field, value in exp.get("requirements", {}).items():
        got = result.requirements[field]["value"]
        if isinstance(value, float):
            assert got == pytest.approx(value, abs=1e-6)
        else:
            assert got == value
    if "provenance" in exp:
        assert {r["provenance"] for r in result.requirements.values()} == {
            exp["provenance"]
        }
    for field, prov in exp.get("provenance_of", {}).items():
        assert result.requirements[field]["provenance"] == prov
    for field in exp.get("dropped_fields", []):
        assert field not in result.requirements
    if "error_code" in exp:
        assert result.error["code"] == exp["error_code"]
    # No requirement value ever exists without a source.
    for req in result.requirements.values():
        assert req["span"].strip() and req["source"]
    # The scripted model was called exactly as often as the script said.
    assert provider.remaining == 0
