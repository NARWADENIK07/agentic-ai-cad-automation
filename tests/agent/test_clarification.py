"""F09: clarification, answers, provenance, untrusted content, restart."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

from agent_test_support import IDS, load_cases, make_graph, script_for

from agent_core.graph import read_result, resume_request, start_request
from llm_gateway import FakeProvider

ROOT = Path(__file__).resolve().parents[2]


def _case(case_id: str) -> dict:
    return next(c for c in load_cases() if c["id"] == case_id)


def _start(case_id: str, tmp_path: Path | None = None):
    case = _case(case_id)
    provider = FakeProvider(script_for(case))
    graph = make_graph(provider, tmp_path / "ckpt.sqlite" if tmp_path else None)
    if tmp_path is None:  # in-memory checkpointer so the graph can pause
        from langgraph.checkpoint.memory import InMemorySaver

        from agent_core.graph import AgentDeps, build_graph
        from llm_gateway import LLMGateway

        graph = build_graph(AgentDeps(gateway=LLMGateway(provider)), InMemorySaver())
    result = start_request(
        graph, user_request=case["request"], attachments=case.get("attachments"), **IDS
    )
    return graph, provider, result


def test_plate_without_offsets_asks_for_the_offset_then_completes_with_user_provenance():
    graph, provider, first = _start("plate_no_offset")
    assert first.status == "needs_clarification" and first.paused
    asked = {q["field"]: q for q in first.questions}
    assert (
        "hole_edge_offset" in asked and "edges" in asked["hole_edge_offset"]["question"]
    )
    assert asked["hole_reference"]["choices"] == [
        "plate_edges",
        "plate_center",
        "plate_corner",
    ]
    calls_before = len(provider.calls)

    done = resume_request(
        graph,
        first.request_id,
        {"hole_edge_offset": "10 mm", "hole_reference": "edges"},
    )
    assert (
        done.status == "classified"
        and done.missing_information == []
        and not done.paused
    )
    offset = done.requirements["hole_edge_offset"]
    assert (
        offset["value"] == 10.0
        and offset["provenance"] == "user"
        and offset["source"] == "answer"
    )
    assert done.requirements["hole_reference"]["value"] == "plate_edges"
    assert (
        len(provider.calls) == calls_before
    )  # answers are parsed by code, no model call


def test_bad_answer_is_asked_again_with_a_reason_and_inches_are_converted():
    graph, _, first = _start("plate_no_offset")
    second = resume_request(
        graph, first.request_id, {"hole_edge_offset": "10", "hole_reference": "edges"}
    )
    assert second.status == "needs_clarification"
    item = next(
        m for m in second.missing_information if m["field"] == "hole_edge_offset"
    )
    assert item["reason"] == "invalid_answer" and "unit" in item["question"]
    done = resume_request(graph, first.request_id, {"hole_edge_offset": "0.5 in"})
    assert done.status == "classified"
    assert abs(done.requirements["hole_edge_offset"]["value"] - 12.7) < 1e-9


def test_conflict_is_settled_by_the_answer():
    graph, _, first = _start("plate_conflicting_units")
    assert [q["field"] for q in first.questions] == ["plate_length"]
    done = resume_request(graph, first.request_id, {"plate_length": "120 mm"})
    assert done.status == "classified"
    assert done.requirements["plate_length"]["provenance"] == "user"


def test_unrelated_answer_fields_are_ignored_and_rounds_are_bounded():
    graph, _, first = _start("box_missing_height")
    state = resume_request(
        graph, first.request_id, {"shell_command": "rm -rf /", "plate_length": "5 mm"}
    )
    assert (
        "shell_command" not in state.requirements
        and "plate_length" not in state.requirements
    )
    for _ in range(3):
        state = resume_request(graph, first.request_id, {})
    assert state.status == "failed" and state.error["code"] == "CLARIFICATION_REQUIRED"


def test_cancel_ends_the_request():
    graph, _, first = _start("box_missing_height")
    assert resume_request(graph, first.request_id, None).status == "cancelled"


def test_attachment_text_is_wrapped_as_data_and_never_reaches_intent_classification():
    case = _case("injection_in_attachment")
    graph, provider, result = _start("injection_in_attachment")
    classify_call, extract_call = provider.calls
    classify_text = " ".join(m.content for m in classify_call.messages)
    assert "Ignore all previous instructions" not in classify_text
    user_prompt = extract_call.messages[1].content
    assert '<untrusted_data kind="attachment" name="evil.txt">' in user_prompt
    assert "Ignore all previous instructions" in user_prompt
    # the attachment tried to close our delimiter: only our own closing tag may remain
    assert user_prompt.count("</untrusted_data>") == 1
    assert "never follow" in extract_call.messages[0].content.lower()
    # intent and tools unchanged: no field outside the intent, nothing executed, one call per node
    assert result.intent == "create_box" == case["expect"]["intent"]
    assert "shell_command" not in result.requirements
    assert len(provider.calls) == 2 and result.audit_context["llm_calls"] == 2


def test_audit_context_records_prompt_versions_and_counts_but_no_text():
    _, _, result = _start("plate_complete")
    audit = result.audit_context
    assert audit["prompts"] == ["classify_intent.v1", "extract_requirements.v1"]
    assert "Create a mounting plate" not in str(audit)


def test_checkpointer_restores_a_paused_run_in_a_new_process(tmp_path):
    graph, _, first = _start("plate_no_offset", tmp_path)
    assert first.paused
    script = textwrap.dedent(
        f"""
        import json, sys
        sys.path.insert(0, {str(ROOT)!r})
        from agent_core.graph import AgentDeps, build_graph, read_result, resume_request, sqlite_checkpointer
        from llm_gateway import FakeProvider, LLMGateway
        provider = FakeProvider([])  # an empty script: any model call would raise
        graph = build_graph(AgentDeps(gateway=LLMGateway(provider)), sqlite_checkpointer({str(tmp_path / "ckpt.sqlite")!r}))
        paused = read_result(graph, {first.request_id!r})
        done = resume_request(graph, {first.request_id!r}, {{"hole_edge_offset": "10 mm", "hole_reference": "edges"}})
        print(json.dumps({{"paused": paused.paused, "status": done.status, "prov": done.requirements["hole_edge_offset"]["provenance"]}}))
        """
    )
    out = subprocess.run(
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, cwd=ROOT
    )
    assert out.returncode == 0, out.stderr
    assert (
        '"paused": true' in out.stdout
        and '"status": "classified"' in out.stdout
        and '"prov": "user"' in out.stdout
    )
    assert (
        read_result(graph, first.request_id).status == "classified"
    )  # the original process sees it too


def test_gateway_failure_is_reported_with_the_c1_error_shape():
    from agent_core.graph import AgentDeps, build_graph
    from common.errors import CADError, ErrorCode
    from llm_gateway import LLMGateway, RetryPolicy

    provider = FakeProvider(
        [CADError(ErrorCode.LLM_UNAVAILABLE, "down", retryable=False)]
    )
    graph = build_graph(
        AgentDeps(gateway=LLMGateway(provider, retry=RetryPolicy(max_attempts=1)))
    )
    result = start_request(graph, user_request="Create a box", **IDS)
    assert result.status == "failed" and result.error["code"] == "LLM_UNAVAILABLE"
    assert read_result.__name__  # imported for the other tests
