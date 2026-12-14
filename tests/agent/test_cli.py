"""F10 CLI: a scripted session through ``run_session`` (mock adapter, fake model)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from exec_support import FLAGSHIP, flagship_script

from agent_core.cli import build_runtime, load_adapter, render_plan, run_session
from llm_gateway import FakeProvider, LLMGateway

ROOT = Path(__file__).resolve().parents[2]


def session(tmp_path, inputs: list[str]):
    graph, execution = build_runtime(
        adapter=load_adapter("mock"), workspace=tmp_path, gateway=LLMGateway(FakeProvider(flagship_script()))
    )
    feed, out = iter(inputs), []

    def ask(prompt: str) -> str:
        out.append(prompt)
        return next(feed)

    said: list[str] = []
    finished = run_session(graph, ask=ask, say=said.append)
    return finished, said, out, execution


def test_sample_session_asks_shows_the_plan_waits_for_approval_and_reports(tmp_path):
    finished, said, prompts, execution = session(
        tmp_path, [FLAGSHIP, "corner", "10 mm", "approve", ""]
    )
    (result,) = finished
    assert result.status == "completed"
    text = "\n".join(said)
    assert "PLAN plan_" in text and "(10, 10), (110, 10), (10, 70), (110, 70)" in text and "(user)" in text
    assert "Outcome: Completed and validated." in text and "no statement about strength" in text
    assert any("from the plate edges" in p or "How far" in p for p in prompts)
    assert (tmp_path / "audit" / "events.jsonl").read_text().count("operation_attempt") == 3
    assert [r.operation for r in execution.adapter.recorded] == ["create_sketch", "add_pad", "add_hole"]


def test_rejecting_in_the_cli_runs_nothing(tmp_path):
    finished, said, _, execution = session(tmp_path, [FLAGSHIP, "corner", "10 mm", "reject", ""])
    assert finished[0].status == "rejected" and execution.adapter.recorded == []
    assert "Nothing was executed" in "\n".join(said)


def test_cancelling_a_question_ends_the_request_without_running(tmp_path):
    finished, _, _, execution = session(tmp_path, [FLAGSHIP, "cancel", ""])
    assert finished[0].status == "cancelled" and execution.adapter.recorded == []


def test_edit_at_approval_changes_the_plan(tmp_path):
    finished, said, _, execution = session(
        tmp_path, [FLAGSHIP, "corner", "10 mm", "edit", "hole_edge_offset=15 mm", "approve", ""]
    )
    assert finished[0].status == "completed"
    assert "(15, 15), (105, 15), (15, 65), (105, 65)" in "\n".join(said)


def test_render_plan_marks_unconfirmed_parameters():
    plan = {"plan_id": "plan_x", "risk": "low", "summary": "s", "assumptions": ["a"], "limitations": [],
            "parameters": [{"name": "T", "value": None, "unit": "mm", "source": "default", "confirmed": False}],
            "steps": [{"step": 0, "description": "d"}], "expected_outputs": ["e"]}
    text = render_plan({"plan": plan, "plan_hash": "0" * 64, "policy": {"reasons": ["r"]}})
    assert "unknown (default, NOT confirmed)" in text and "Assumptions:" in text and "Policy: r" in text


def test_the_module_runs_as_a_command_and_prints_help():
    done = subprocess.run([sys.executable, "-m", "agent_core.cli", "--help"], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0 and "--adapter" in done.stdout
