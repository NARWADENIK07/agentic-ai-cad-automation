"""F10 (unit, MockAdapter): plan, approval, execution, validation, recovery, report."""

from __future__ import annotations

from pathlib import Path

import pytest
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, Env

from agent_core.graph import resume_approval, resume_request, start_request
from agent_core.graph.nodes.running import is_approved, make_execute
from agent_core.planning import plan_hash
from cad_adapters.mock import MockAdapter
from common.errors import ErrorCode

CORNERS = [(10, 10), (110, 10), (10, 70), (110, 70)]


def to_approval(env: Env):
    first = start_request(env.graph, user_request=FLAGSHIP, **IDS)
    assert first.status == "needs_clarification"
    return first, resume_request(env.graph, first.request_id, FLAGSHIP_ANSWERS)


def positions(plan: dict) -> list[tuple[float, float]]:
    hole = next(s for s in plan["steps"] if s["operation"] == "add_hole")
    return [(p["x"]["value"], p["y"]["value"]) for p in hole["params"]["positions"]]


# ------------------------------------------------------------- flagship
def test_flagship_asks_for_the_offset_and_invents_no_position(tmp_path):
    env = Env(tmp_path)
    first = start_request(env.graph, user_request=FLAGSHIP, **IDS)
    assert first.status == "needs_clarification"
    assert "hole_edge_offset" in {q["field"] for q in first.questions}
    assert "hole_edge_offset" not in first.requirements and first.plan is None
    assert env.adapter.recorded == [] and env.kinds(first.request_id) == []


def test_after_the_answer_the_plan_has_the_expected_operations_and_waits_for_approval(
    tmp_path,
):
    env = Env(tmp_path)
    _, second = to_approval(env)
    assert (
        second.paused
        and second.approval is not None
        and second.status == "awaiting_approval"
    )
    plan = second.plan
    assert [s["operation"] for s in plan["steps"]] == [
        "create_sketch",
        "add_pad",
        "add_hole",
    ]
    assert positions(plan) == [(float(x), float(y)) for x, y in CORNERS]
    assert plan["risk"] == "low" and second.approval["plan_hash"] == plan_hash(plan)
    sources = {p["id"]: p["source"] for p in plan["parameters"]}
    assert sources["plate_length"] == "user" and sources["hole_edge_offset"] == "user"
    assert all(s["operation_id"].startswith("op_") for s in plan["steps"])
    assert env.adapter.recorded == []  # nothing runs before approval


def test_approve_runs_the_plan_and_reports_without_claiming_a_measured_pass(tmp_path):
    env = Env(tmp_path)
    _, second = to_approval(env)
    done = resume_approval(env.graph, second.request_id, "approve")
    assert done.status == "completed" and not done.paused
    assert [r.operation for r in env.adapter.recorded] == [
        "create_sketch",
        "add_pad",
        "add_hole",
    ]
    report = done.report
    assert report["status"] == "completed" and len(report["executed"]) == 3
    assert "no statement about strength, safety, compliance" in report["disclaimer"]
    assert any(
        "could not be measured" in x for x in report["limitations"]
    )  # simulated: never a measured pass
    assert done.revision is None and any(
        "no revision was saved" in x for x in report["limitations"]
    )
    kinds = env.kinds(done.request_id)
    for kind in (
        "plan_created",
        "policy_decided",
        "approval_requested",
        "approval_decided",
        "operation_attempt",
        "validation",
        "run_finished",
    ):
        assert kind in kinds
    assert kinds.count("operation_attempt") == 3


def test_every_attempt_uses_its_own_pre_assigned_operation_id(tmp_path):
    env = Env(tmp_path)
    _, second = to_approval(env)
    resume_approval(env.graph, second.request_id, "approve")
    assert [r.operation_id for r in env.adapter.recorded] == [
        s["operation_id"] for s in second.plan["steps"]
    ]


# -------------------------------------------------------- approval rules
def test_rejecting_the_plan_executes_nothing(tmp_path):
    env = Env(tmp_path)
    _, second = to_approval(env)
    done = resume_approval(env.graph, second.request_id, "reject")
    assert done.status == "rejected" and env.adapter.recorded == []
    assert "Nothing was executed" in done.report["outcome"]
    assert "operation_attempt" not in env.kinds(done.request_id)


def test_anything_but_approve_is_a_rejection(tmp_path):
    env = Env(tmp_path)
    _, second = to_approval(env)
    done = resume_approval(env.graph, second.request_id, "yes please")
    assert done.status == "rejected" and env.adapter.recorded == []


def _state(env: Env, **over):
    _, second = to_approval(env)
    state = {
        "request_id": second.request_id,
        "execution_plan": second.plan,
        "status": "awaiting_approval",
        "approval_status": "pending",
        "approved_plan_hash": None,
        "operation_results": [],
        "recovery": {},
    }
    state.update(over)
    return state


def test_an_unapproved_plan_cannot_execute_even_if_the_approval_node_is_bypassed(
    tmp_path,
):
    env = Env(tmp_path)
    execute = make_execute(env.deps)
    state = _state(env)
    update = execute(state)  # called directly, as a bypass attempt
    assert (
        update["error"]["code"] == ErrorCode.APPROVAL_REQUIRED.value
        and env.adapter.recorded == []
    )
    forged = execute(
        {**state, "approval_status": "approved"}
    )  # claims approval, no hash
    assert (
        forged["error"]["code"] == ErrorCode.APPROVAL_REQUIRED.value
        and env.adapter.recorded == []
    )


def test_a_plan_changed_after_approval_cannot_execute(tmp_path):
    env = Env(tmp_path)
    state = _state(env)
    state.update(
        approval_status="approved",
        approved_plan_hash=plan_hash(state["execution_plan"]),
    )
    assert is_approved(state)
    state["execution_plan"]["steps"][2]["params"]["diameter"]["value"] = 20
    assert not is_approved(state)
    update = make_execute(env.deps)(state)
    assert (
        update["error"]["code"] == ErrorCode.APPROVAL_REQUIRED.value
        and env.adapter.recorded == []
    )


def test_editing_at_approval_replans_and_only_the_new_plan_runs(tmp_path):
    env = Env(tmp_path)
    _, second = to_approval(env)
    edited = resume_approval(
        env.graph, second.request_id, "edit", {"hole_edge_offset": "15 mm"}
    )
    assert (
        edited.status == "awaiting_approval"
        and edited.plan["plan_id"] != second.plan["plan_id"]
    )
    assert (
        positions(edited.plan)[0] == (15.0, 15.0)
        and edited.approval["plan_hash"] != second.approval["plan_hash"]
    )
    assert env.adapter.recorded == []
    done = resume_approval(env.graph, second.request_id, "approve")
    assert done.status == "completed"
    assert [s["operation_id"] for s in edited.plan["steps"]] == [
        r.operation_id for r in env.adapter.recorded
    ]


def test_low_risk_auto_run_skips_the_pause_but_is_audited(tmp_path):
    env = Env(tmp_path, auto_run=True)
    first = start_request(env.graph, user_request=FLAGSHIP, **IDS)
    done = resume_request(env.graph, first.request_id, FLAGSHIP_ANSWERS)
    assert done.status == "completed" and len(env.adapter.recorded) == 3
    decided = [
        e for e in env.audit.events(done.request_id) if e.kind == "approval_decided"
    ]
    assert (
        decided[0].actor == "policy" and decided[0].data["decision"] == "auto_approved"
    )


# ------------------------------------------------------------ capability
def test_a_missing_capability_gives_a_clear_message_and_nothing_runs(tmp_path):
    ops = {**MockAdapter().get_capabilities.__self__._operations}  # type: ignore[attr-defined]
    ops["add_hole"] = "unsupported"
    env = Env(tmp_path, adapter=MockAdapter(operations=ops))
    _, second = to_approval(env)
    assert second.status == "failed" and not second.paused
    assert second.error["code"] == ErrorCode.CAPABILITY_UNSUPPORTED.value
    assert (
        "add_hole" in second.error["message"]
        and "Nothing was executed" in second.error["message"]
    )
    assert env.adapter.recorded == [] and "approval_requested" not in env.kinds(
        second.request_id
    )


def test_an_intent_the_agent_cannot_execute_fails_before_any_operation(tmp_path):
    script = [
        {"intent": "inspect_document", "confidence": 0.9, "reason": "t"},
        {
            "fields": [
                {
                    "field": "document_name",
                    "value": "plate",
                    "unit": None,
                    "source_span": "plate",
                }
            ]
        },
    ]
    env = Env(tmp_path, script=script)
    done = start_request(env.graph, user_request="Describe the plate document.", **IDS)
    assert (
        done.status == "failed"
        and done.error["code"] == ErrorCode.CAPABILITY_UNSUPPORTED.value
    )
    assert env.adapter.recorded == []


# -------------------------------------------------------------- recovery
def test_a_transient_failure_is_retried_and_every_attempt_is_recorded(tmp_path):
    env = Env(tmp_path)
    env.adapter.inject_timeout("add_pad", times=1)
    _, second = to_approval(env)
    done = resume_approval(env.graph, second.request_id, "approve")
    assert done.status == "completed"
    attempts = [(r.operation) for r in env.adapter.recorded]
    assert attempts == ["create_sketch", "add_pad", "add_pad", "add_hole"]
    audit = [
        e for e in env.audit.events(done.request_id) if e.kind == "operation_attempt"
    ]
    assert [e.data["ok"] for e in audit] == [True, False, True, True]
    assert any(
        e.kind == "recovery_decision" and e.data["retry"]
        for e in env.audit.events(done.request_id)
    )


def test_retries_stay_within_the_bound(tmp_path):
    env = Env(tmp_path)
    env.adapter.inject_timeout("add_pad")  # fails on every call
    _, second = to_approval(env)
    done = resume_approval(env.graph, second.request_id, "approve")
    pad_calls = [r for r in env.adapter.recorded if r.operation == "add_pad"]
    assert done.status == "failed" and len(pad_calls) == 3  # first run + 2 retries
    assert done.error["code"] == ErrorCode.EXECUTION_TIMEOUT.value
    assert "retry limit" in done.error["details"]["recovery"]
    assert "add_hole" not in [r.operation for r in env.adapter.recorded]


def test_invalid_dimensions_are_never_retried(tmp_path):
    env = Env(tmp_path)
    env.adapter.inject_failure("add_pad", ErrorCode.INVALID_PARAMETERS, "bad length")
    _, second = to_approval(env)
    done = resume_approval(env.graph, second.request_id, "approve")
    assert (
        done.status == "failed"
        and done.error["details"]["failure_class"] == "needs_user_input"
    )
    assert len([r for r in env.adapter.recorded if r.operation == "add_pad"]) == 1


def test_a_failed_run_leaves_every_existing_revision_untouched(tmp_path):
    env = Env(tmp_path)
    seed = tmp_path / "seed.FCStd"
    seed.write_bytes(b"PK-existing-document")
    env.store.init_document("proj_test", "other_part", seed, actor="usr_test")
    before = env.store.get_manifest("proj_test", "other_part").model_dump()
    env.adapter.inject_failure("add_hole", ErrorCode.EXECUTION_FAILED, "boom")
    _, second = to_approval(env)
    done = resume_approval(env.graph, second.request_id, "approve")
    assert done.status == "failed" and done.revision is None
    assert env.store.get_manifest("proj_test", "other_part").model_dump() == before
    with pytest.raises(Exception, match="does not exist"):
        env.store.get_manifest(
            "proj_test", "mounting_plate"
        )  # no half-made document either


def test_an_existing_document_name_is_never_reused(tmp_path):
    env = Env(tmp_path)
    seed = tmp_path / "seed.FCStd"
    seed.write_bytes(b"PK-existing-document")
    env.store.init_document("proj_test", "mounting_plate", seed, actor="usr_test")
    _, second = to_approval(env)
    assert second.plan["document_name"] == "mounting_plate_2"


# ------------------------------------------------------------------ audit
def test_the_file_audit_sink_round_trips_and_redacts(tmp_path):
    from agent_core.audit import FileAuditSink

    sink = FileAuditSink(tmp_path / "audit" / "events.jsonl")
    sink.record("req_1", "plan_created", "usr_a", {"api_key": "sk-secret", "n": 1})
    sink.record("req_2", "run_finished", "usr_a", {})
    (first,) = sink.events("req_1")
    assert "sk-secret" not in first.model_dump_json() and first.data["n"] == 1
    assert len(sink.events()) == 2 and Path(sink.path).read_text().count("\n") == 2
