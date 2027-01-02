"""F39 step 5a without FreeCAD: the five reference parts, their sizes by hand, and the harness of the real run.

The drafts were hand-written, not made by a model. The real run is ``test_step5a_freecad.py``, started by the owner with
``scripts/f39_step5a.py``. Here the CAD system is simulated, so nothing below says that FreeCAD builds the parts.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from typing import Any

import pytest
from drafting_support import GOOD
from step5a_support import (
    CHECKSUMS,
    FILE,
    PARTS,
    body_of,
    differences,
    run_part,
    wrong_sizes,
)

from agent_core.execution.runner import final_document
from agent_core.graph import AgentDeps
from agent_core.planning import ExecutionPlan
from cad_adapters.mock import MockAdapter

PI = math.pi
NAMES = ["flange", "enclosure", "shaft", "bracket", "spacer"]


def hand(name: str) -> dict[str, Any]:
    return copy.deepcopy(PARTS[name]["by_hand"])


# ---- the data is fixed before any run ------------------------------------------------------------------
def test_the_five_parts_have_their_recorded_checksums():
    sums = json.loads(CHECKSUMS.read_text(encoding="utf-8"))
    assert list(PARTS) == NAMES == list(sums["parts"])
    assert hashlib.sha256(FILE.read_bytes()).hexdigest() == sums["parts.json"]
    for name, part in PARTS.items():
        text = json.dumps(part, sort_keys=True, separators=(",", ":"), ensure_ascii=False)  # fmt: skip
        assert hashlib.sha256(text.encode()).hexdigest() == sums["parts"][name]


def test_the_file_says_that_the_drafts_are_hand_written():
    about = json.loads(FILE.read_text(encoding="utf-8"))["about"]
    assert "The drafts were hand-written, not made by a model." in about


@pytest.mark.parametrize("name", NAMES)
def test_request_and_draft_are_those_of_step_1(name):
    assert (PARTS[name]["request"], PARTS[name]["draft"]) == tuple(GOOD[name])


def _cut(x: float) -> float:
    return math.sqrt(225 - x * x) - 11


def _keyway() -> float:
    """As strips along the shaft, a second way beside the one in the file."""
    n = 200_000
    xs = (-3 + (i + 0.5) * 6 / n for i in range(n))
    return sum(_cut(x) * (20 + 2 * math.sqrt(9 - x * x)) for x in xs) * 6 / n


def _enclosure() -> float:
    """Layer by layer: below 1.5 the outline is smaller by what the rounding takes at that height."""

    def outline(inset: float) -> float:
        r = 6 - inset
        return (100 - 2 * inset) * (70 - 2 * inset) - (4 - PI) * r * r

    n = 100_000
    zs = ((i + 0.5) * 1.5 / n for i in range(n))
    foot = sum(outline(1.5 - math.sqrt(1.5**2 - (1.5 - z) ** 2)) for z in zs) * 1.5 / n
    return foot + outline(0) * 38.5 - outline(2.5) * 37.5 + 4 * PI * (16 * 25 - 1.7**2 * 27.5)  # fmt: skip


VOLUMES = {
    "flange": lambda: PI * (3600 * 16 + 625 * 20 - 225 * 31 - 324 * 5 - 6 * 3.4**2 * 16),
    "enclosure": _enclosure,
    "shaft": lambda: PI * (100 * 30 + 225 * 40) - _keyway(),
    "bracket": lambda: 30 * (60 * 40 - 55 * 35) - PI * 5 * (4.5**2 + 3.5**2),
    "spacer": lambda: PI * 15 * (100 - 25),
}  # fmt: skip


@pytest.mark.parametrize("name", NAMES)
def test_a_second_calculation_gives_the_same_volume(name):
    assert VOLUMES[name]() == pytest.approx(hand(name)["volume"], abs=1e-4)


# ---- what the chat code expects is what was worked out by hand ------------------------------------------
def simulated(name: str, folder, change=None):  # noqa: ANN001
    """The whole run with a simulated CAD system that measures the sizes by hand, or ``change`` of them."""
    adapter = MockAdapter(export_formats=["FCStd"], writes_files=True)
    body = body_of(hand(name))
    if change:
        change(body)

    def before_approval(plan: dict[str, Any]) -> None:
        final = final_document(ExecutionPlan.model_validate(plan))
        adapter.inspections[final] = {"body": body, "features": []}

    return run_part(name, folder, adapter, lambda file, where: body, before_approval)


@pytest.mark.parametrize("name", NAMES)
def test_the_harness_goes_from_the_request_to_a_measured_file(tmp_path, name):
    found = simulated(name, tmp_path)
    assert found["ok"], found["problems"]
    assert found["drafts"] == "hand-written, not made by a model"
    assert found["plan_against_hand"] == [] and found["file_against_hand"] == []
    assert found["checks"] and set(found["checks"].values()) == {"pass"}
    assert json.loads((tmp_path / "result.json").read_text(encoding="utf-8")) == found
    assert len(found["saved_sha256"]) == 64


# ---- deliberately wrong sizes have to fail ----------------------------------------------------------------
WRONG = [(name, what) for name in NAMES for what in wrong_sizes(PARTS[name]["by_hand"])]


@pytest.mark.parametrize("name, what", WRONG)
def test_a_wrong_size_by_hand_is_found(name, what):
    body = body_of(hand(name))
    assert differences(body, hand(name)) == []
    found = differences(body, wrong_sizes(hand(name))[what])
    assert len(found) >= 1, what


def test_every_kind_of_size_is_made_wrong_once():
    kinds = {"length", "width", "height", "volume", "solids", "one hole more"}
    holes = {"one hole less", "hole diameter", "hole place", "hole depth", "hole axis"}
    for name in NAMES:
        assert set(wrong_sizes(hand(name))) == kinds | (holes if name != "shaft" else set())  # fmt: skip


@pytest.mark.parametrize("name, what", WRONG)
def test_a_wrong_size_by_hand_stops_the_run_before_the_approval(tmp_path, monkeypatch, name, what):  # fmt: skip
    wrong = {**PARTS[name], "by_hand": wrong_sizes(hand(name))[what]}
    monkeypatch.setitem(PARTS, name, wrong)
    found = simulated(name, tmp_path)
    assert not found["ok"] and found["saved_sha256"] is None and found["checks"] == {}
    assert "Stopped before the approval. Nothing was built." in found["problems"]


def test_a_part_that_measures_otherwise_is_not_saved_and_not_ok(tmp_path):
    def change(body: dict[str, Any]) -> None:
        body["volume_mm3"] *= 1.001

    found = simulated("spacer", tmp_path, change)
    assert not found["ok"] and found["saved_sha256"] is None
    assert any("VALIDATION_FAILED" in p for p in found["problems"])


def test_a_small_fault_that_the_plan_lets_pass_is_found_in_the_file(tmp_path):
    """The plan allows one in 10000 of the volume; the measurement of the saved file is stricter."""

    def change(body: dict[str, Any]) -> None:
        body["volume_mm3"] += 0.05

    found = simulated("spacer", tmp_path, change)
    assert found["saved_sha256"] and not found["ok"]
    assert [p for p in found["file_against_hand"] if p.startswith("volume")]


# ---- the switch is on inside the test only ------------------------------------------------------------------
def test_without_the_switch_the_part_is_refused(tmp_path):
    adapter = MockAdapter(export_formats=["FCStd"], writes_files=True)
    found = run_part("flange", tmp_path, adapter, lambda *a: {}, released=False)
    assert not found["ok"] and "CAPABILITY_UNSUPPORTED" in found["problems"][0]


def test_the_switch_of_the_agent_is_still_off_by_default():
    assert AgentDeps.__dataclass_fields__["whole_parts"].default is False
