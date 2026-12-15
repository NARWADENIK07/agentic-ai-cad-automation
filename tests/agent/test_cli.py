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
        adapter=load_adapter("mock"),
        workspace=tmp_path,
        gateway=LLMGateway(FakeProvider(flagship_script())),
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
    assert (
        "PLAN plan_" in text
        and "(10, 10), (110, 10), (10, 70), (110, 70)" in text
        and "(user)" in text
    )
    assert (
        "Outcome: Completed and validated." in text
        and "no statement about strength" in text
    )
    assert any("from the plate edges" in p or "How far" in p for p in prompts)
    assert (tmp_path / "audit" / "events.jsonl").read_text().count(
        "operation_attempt"
    ) == 3
    assert [r.operation for r in execution.adapter.recorded] == [
        "create_sketch",
        "add_pad",
        "add_hole",
    ]


def test_rejecting_in_the_cli_runs_nothing(tmp_path):
    finished, said, _, execution = session(
        tmp_path, [FLAGSHIP, "corner", "10 mm", "reject", ""]
    )
    assert finished[0].status == "rejected" and execution.adapter.recorded == []
    assert "Nothing was executed" in "\n".join(said)


def test_cancelling_a_question_ends_the_request_without_running(tmp_path):
    finished, _, _, execution = session(tmp_path, [FLAGSHIP, "cancel", ""])
    assert finished[0].status == "cancelled" and execution.adapter.recorded == []


def test_edit_at_approval_changes_the_plan(tmp_path):
    finished, said, _, execution = session(
        tmp_path,
        [FLAGSHIP, "corner", "10 mm", "edit", "hole_edge_offset=15 mm", "approve", ""],
    )
    assert finished[0].status == "completed"
    assert "(15, 15), (105, 15), (15, 65), (105, 65)" in "\n".join(said)


def test_render_plan_marks_unconfirmed_parameters():
    plan = {
        "plan_id": "plan_x",
        "risk": "low",
        "summary": "s",
        "assumptions": ["a"],
        "limitations": [],
        "parameters": [
            {
                "name": "T",
                "value": None,
                "unit": "mm",
                "source": "default",
                "confirmed": False,
            }
        ],
        "steps": [{"step": 0, "description": "d"}],
        "expected_outputs": ["e"],
    }
    text = render_plan(
        {"plan": plan, "plan_hash": "0" * 64, "policy": {"reasons": ["r"]}}
    )
    assert (
        "unknown (default, NOT confirmed)" in text
        and "Assumptions:" in text
        and "Policy: r" in text
    )


def test_the_module_runs_as_a_command_and_prints_help():
    done = subprocess.run(
        [sys.executable, "-m", "agent_core.cli", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0 and "--adapter" in done.stdout


# --- F25: --drawing -------------------------------------------------------------------------------
def test_a_drawing_session_shows_items_with_places_and_needs_confirmation_before_the_plan(
    tmp_path,
):
    from engineering.drawing_intake import TextBox, assign_roles, interpret_boxes

    boxes = [
        TextBox(
            text=t,
            page=1,
            x=0.2,
            y=0.1 * i,
            w=0.05,
            h=0.02,
            confidence=1.0,
            source="pdf_text",
        )
        for i, t in enumerate(["units mm", "120", "4x Ø8"])
    ]
    drawing = assign_roles(
        interpret_boxes(boxes, source_name="plate.pdf", source_sha256="b" * 64)
    ).model_dump(mode="json")
    script = [
        {"intent": "create_mounting_plate", "confidence": 0.9, "reason": "t"},
        {"fields": []},
    ]
    graph, execution = build_runtime(
        adapter=load_adapter("mock"),
        workspace=tmp_path,
        gateway=LLMGateway(FakeProvider(script)),
    )
    feed = iter(
        ["Build the attached drawing.", "huh", "c 125", "a", "approve", ""]
    )  # one unclear reply, then decisions
    answers = {
        "how far": "10 mm",
        "plate width": "80 mm",
        "thickness": "10 mm",
        "measured from what": "corner",
    }
    prompts: list[str] = []

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        if prompt.startswith("? "):  # a clarification question: answer by topic
            key = next(k for k in answers if k in prompt.lower())
            return answers[key]
        return next(feed)

    said: list[str] = []
    (result,) = run_session(graph, ask=ask, say=said.append, drawing=drawing)
    text = "\n".join(said)
    assert (
        "DRAWING plate.pdf" in text
        and "x 20%" in text
        and "'4x Ø8'" in text
        and "Not understood" in text
    )
    assert (
        result.status == "completed"
        and result.requirements["plate_length"]["value"] == 125.0
    )
    assert result.requirements["hole_count"]["value"] == 4
    assert "extracted" in text and "NOT confirmed" not in text
    first_plan = next(i for i, m in enumerate(said) if m.startswith("PLAN "))
    assert (
        any(m.startswith("DRAWING") for m in said[:first_plan])
        and execution.adapter.recorded
    )


def test_cancel_at_the_drawing_prompt_runs_nothing(tmp_path):
    from engineering.drawing_intake import TextBox, assign_roles, interpret_boxes

    boxes = [
        TextBox(
            text=t,
            page=1,
            x=0.2,
            y=0.1,
            w=0.05,
            h=0.02,
            confidence=1.0,
            source="pdf_text",
        )
        for t in ("units mm", "120")
    ]
    drawing = assign_roles(
        interpret_boxes(boxes, source_name="p.pdf", source_sha256="c" * 64)
    ).model_dump(mode="json")
    script = [{"intent": "create_mounting_plate", "confidence": 0.9, "reason": "t"}]
    graph, execution = build_runtime(
        adapter=load_adapter("mock"),
        workspace=tmp_path,
        gateway=LLMGateway(FakeProvider(script)),
    )
    feed = iter(["Build it.", "cancel", ""])
    (result,) = run_session(
        graph, ask=lambda _p: next(feed), say=lambda _m: None, drawing=drawing
    )
    assert result.status == "cancelled" and execution.adapter.recorded == []


def test_main_reports_a_bad_drawing_file_plainly(tmp_path):
    bad = tmp_path / "x.gif"
    bad.write_bytes(b"GIF89a....")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_core.cli",
            "--adapter",
            "mock",
            "--workspace",
            str(tmp_path / "w"),
            "--drawing",
            str(bad),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode != 0 and "unsupported_format" in proc.stderr


def test_the_cli_asks_for_the_sheet_unit_once_when_the_drawing_has_none(tmp_path):
    from engineering.drawing_intake import TextBox, assign_roles, interpret_boxes

    boxes = [
        TextBox(
            text=t,
            page=1,
            x=0.2,
            y=0.1 * i,
            w=0.05,
            h=0.02,
            confidence=1.0,
            source="pdf_text",
        )
        for i, t in enumerate(["120", "Ø8"])
    ]
    drawing = assign_roles(
        interpret_boxes(boxes, source_name="p.pdf", source_sha256="e" * 64)
    ).model_dump(mode="json")
    script = [{"intent": "create_mounting_plate", "confidence": 0.9, "reason": "t"}]
    graph, execution = build_runtime(
        adapter=load_adapter("mock"),
        workspace=tmp_path,
        gateway=LLMGateway(FakeProvider(script)),
    )
    feed = iter(
        ["Build it.", "mm", "cancel", ""]
    )  # unit, then cancel at the first item
    said: list[str] = []
    asked: list[str] = []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return next(feed)

    (result,) = run_session(graph, ask=ask, say=said.append, drawing=drawing)
    assert sum("does not state its unit" in p for p in asked) == 1
    assert any(
        "120 mm" in m for m in said
    )  # the items were shown again with their values
    assert result.status == "cancelled" and execution.adapter.recorded == []
