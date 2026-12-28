"""F21: the ``modify_parameter`` intent through the agent graph, with a scripted change gateway (no CAD)."""

from __future__ import annotations

import dataclasses
import math
from typing import Any

import pytest
from exec_support import IDS, Env, _field
from langgraph.checkpoint.memory import InMemorySaver

from agent_core.execution.report import render_report
from agent_core.graph import build_graph, resume_approval, resume_request, start_request
from agent_core.graph.nodes.changes import make_apply_change
from common.errors import CADError, ErrorCode
from engineering.change_intelligence import ChangeRecord, build_report

REQUEST = "In document plate set the hole diameter to 10 mm."
LABEL = "holes_sketch.diameter (used by holes)"


def plate(d: float) -> dict[str, Any]:
    def feat(fid, ftype, up=(), **params):  # noqa: ANN001, ANN003
        return {
            "id": fid,
            "type": ftype,
            "upstream": list(up),
            "state": "valid",
            "parameters": params,
        }

    return {
        "body": {
            "volume_mm3": 96000 - 4 * math.pi * (d / 2) ** 2 * 10,
            "bounding_box_mm": {"size": [120, 80, 10]},
            "holes": [
                {"diameter_mm": d, "center_mm": [x, 10.0, 0.0]} for x in (10, 110)
            ],
        },
        "features": [
            feat("holes_sketch", "sketch", dimensions={"diameter": d}),
            feat("holes", "pocket", ["holes_sketch"], length_mm=10.0),
        ],
        "validation": {"status": "pass", "checks": []},
    }


class FakeGateway:
    """Records every call. ``matches`` scripts ``resolve``; ``fail`` makes ``analyze`` return a failed request."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.matches = [
            {
                "feature_id": "holes_sketch",
                "parameter": "diameter",
                "value_mm": 8.0,
                "label": LABEL,
            }
        ]
        self.available = [LABEL, "base_sketch.plate_length"]
        self.fail = False
        self.warnings: list[dict[str, Any]] = []
        self.resolve_error: CADError | None = None
        self.apply_error: CADError | None = None
        self.n = 0
        self.reports: dict[str, dict[str, Any]] = {}

    def resolve(self, document, parameter_name):  # noqa: ANN001, ANN201
        self.calls.append(("resolve", document, parameter_name))
        if self.resolve_error:
            raise self.resolve_error
        return {"matches": self.matches, "available": self.available}

    def analyze(self, document, feature_id, parameter, new_value_mm):  # noqa: ANN001, ANN201
        self.calls.append(("analyze", document, feature_id, parameter, new_value_mm))
        self.n += 1
        error = {
            "code": "GEOMETRY_VALIDATION_FAILED",
            "message": "Geometry validation failed.",
            "retryable": False,
            "details": {},
        }
        report = build_report(
            document=document,
            change=ChangeRecord(
                feature_id=feature_id,
                parameter=parameter,
                old_mm=8.0,
                new_mm=new_value_mm,
            ),
            edited_feature=feature_id,
            before=plate(8.0),
            after=None if self.fail else plate(new_value_mm),
            validation={"status": "pass", "checks": []},
            error=error if self.fail else None,
            warnings=self.warnings,
        )
        self.reports[f"chg_{self.n}"] = report.model_dump(mode="json")
        return {
            "id": f"chg_{self.n}",
            "document": document,
            "status": "failed" if self.fail else "analyzed",
            "report": self.reports[f"chg_{self.n}"],
            "report_hash": report.report_hash,
            "error": report.error,
        }

    def decide(self, change_id, decision, report_hash=None, reason=None):  # noqa: ANN001, ANN201
        self.calls.append(("decide", change_id, decision, report_hash, reason))
        if decision == "approve" and self.apply_error:
            raise self.apply_error
        return {
            "id": change_id,
            "document": "plate",
            "status": "applied" if decision == "approve" else "rejected",
            "report": self.reports.get(change_id),
            "report_hash": report_hash,
            "result_revision": {"revision_id": "rev_2", "number": 2}
            if decision == "approve"
            else None,
        }

    def names(self) -> list[str]:
        return [c[0] + ":" + (c[2] if c[0] == "decide" else "") for c in self.calls]


def script(parameter: str = "diameter") -> list[dict[str, Any]]:
    return [
        {"intent": "modify_parameter", "confidence": 0.9, "reason": "test"},
        {
            "fields": [
                _field("document_name", "plate", None, "plate"),
                _field("parameter_name", parameter, None, parameter),
                _field("new_value", 10, "mm", "10 mm"),
            ]
        },
    ]


def env_with(
    tmp_path, gateway: FakeGateway | None, **kw: Any
) -> tuple[Env, FakeGateway | None]:  # noqa: ANN003
    env = Env(tmp_path, script=kw.pop("script", script()))
    env.deps = dataclasses.replace(env.deps, changes=gateway)
    env.graph = build_graph(env.deps, InMemorySaver())
    return env, gateway


def to_approval(env: Env):
    result = start_request(env.graph, user_request=REQUEST, **IDS)
    assert result.status == "awaiting_approval", result
    return result


def test_the_plan_is_the_impact_report_and_nothing_is_applied_before_approval(tmp_path):
    env, gw = env_with(tmp_path, FakeGateway())
    result = to_approval(env)
    assert gw.calls == [
        ("resolve", "plate", "diameter"),
        ("analyze", "plate", "holes_sketch", "diameter", 10.0),
    ]
    plan = result.plan
    assert (
        plan["risk"] == "modify"
        and plan["intent"] == "modify_parameter"
        and result.approval["policy"]["approval_required"]
    )
    assert (
        plan["steps"][0]["description"]
        == "Change holes_sketch.diameter from 8 mm to 10 mm."
    )
    assert (
        plan["change"]["change_id"] == "chg_1"
        and plan["change"]["report"]["change"]["new_mm"] == 10.0
    )
    assert any(
        "Not analyzed" in x for x in plan["limitations"]
    )  # unknown downstream is said, not hidden
    assert result.approval["plan_hash"] and env.adapter.recorded == []


def test_auto_run_never_skips_approval_for_a_change(tmp_path):
    env, gw = env_with(tmp_path, FakeGateway())
    env.execution = dataclasses.replace(env.execution, auto_run_low_risk=True)
    assert to_approval(env).approval is not None and "decide:approve" not in gw.names()


def test_approve_applies_once_with_the_reviewed_hash_and_reports_the_revision(tmp_path):
    env, gw = env_with(tmp_path, FakeGateway())
    pending = to_approval(env)
    done = resume_approval(env.graph, pending.request_id, "approve")
    assert done.status == "completed" and done.revision == {
        "revision_id": "rev_2",
        "number": 2,
    }
    approve = [c for c in gw.calls if c[0] == "decide"]
    assert approve == [
        ("decide", "chg_1", "approve", pending.plan["change"]["report_hash"], None)
    ]
    report = done.report
    assert report["outcome"].startswith("Change applied") and report["change"][
        "affected_features"
    ] == ["holes_sketch", "holes"]
    assert report["change"]["not_analyzed"] and report["change"]["volume_delta_mm3"] < 0
    assert {"approval_requested", "approval_decided", "change_applied"} <= set(
        env.kinds(done.request_id)
    )


def test_the_result_of_a_change_says_that_a_cut_can_become_a_cavity(tmp_path):
    """D-091, the owner's condition: the warning is in the plan and in the result, not only in a log."""
    env, gw = env_with(tmp_path, FakeGateway())
    said = "Sketch key_sketch sits on a fixed plane offset and does not follow this change."
    gw.warnings = [{"code": "SKETCH_PLANE_NOT_FOLLOWING", "message": said}]
    line = (
        "Holes and cuts stay where they were. They may no longer go through the part, "
        "or may end up inside it as a closed cavity: check the result. " + said
    )
    pending = to_approval(env)
    assert line in pending.plan["limitations"]
    report = resume_approval(env.graph, pending.request_id, "approve").report
    assert report["change"]["status"] == "applied"
    assert report["change"]["warnings"] == ["SKETCH_PLANE_NOT_FOLLOWING"]
    assert report["change"]["warning_lines"] == [line]
    assert line in report["limitations"]  # what the assistants (MCP) and the CLI show
    assert line in render_report(report)


def test_reject_retires_the_change_and_applies_nothing(tmp_path):
    env, gw = env_with(tmp_path, FakeGateway())
    done = resume_approval(env.graph, to_approval(env).request_id, "reject")
    assert done.status == "rejected" and done.revision is None
    assert [c[2] for c in gw.calls if c[0] == "decide"] == ["reject"]


def test_edit_replaces_the_change_with_a_new_analysis(tmp_path):
    env, gw = env_with(tmp_path, FakeGateway())
    pending = to_approval(env)
    again = resume_approval(
        env.graph, pending.request_id, "edit", {"new_value": "12 mm"}
    )
    assert (
        again.status == "awaiting_approval"
        and again.plan["change"]["change_id"] == "chg_2"
    )
    assert gw.names() == [
        "resolve:",
        "analyze:",
        "decide:reject",
        "resolve:",
        "analyze:",
    ]
    assert gw.calls[-1][4] == 12.0


def test_several_matches_ask_which_one_and_the_answer_continues(tmp_path):
    gw = FakeGateway()
    gw.matches = [
        {
            "feature_id": "holes_sketch",
            "parameter": "diameter",
            "value_mm": 8.0,
            "label": "holes_sketch.diameter",
        },
        {
            "feature_id": "holes",
            "parameter": "length",
            "value_mm": 10.0,
            "label": "holes.length",
        },
    ]
    env, _ = env_with(tmp_path, gw)
    first = start_request(env.graph, user_request=REQUEST, **IDS)
    assert first.status == "needs_clarification" and not [
        c for c in gw.calls if c[0] == "analyze"
    ]
    question = first.questions[0]
    assert question["field"] == "parameter_name" and question["choices"] == [
        "holes_sketch.diameter",
        "holes.length",
    ]
    gw.matches = gw.matches[
        :1
    ]  # what the backend returns once the user named one exactly
    second = resume_request(
        env.graph, first.request_id, {"parameter_name": "holes_sketch.diameter"}
    )
    assert second.status == "awaiting_approval" and gw.calls[-1][2:4] == (
        "holes_sketch",
        "diameter",
    )


def test_no_match_lists_what_exists_instead_of_guessing(tmp_path):
    gw = FakeGateway()
    gw.matches = []
    env, _ = env_with(tmp_path, gw, script=script("flange_radius"))
    first = start_request(
        env.graph, user_request=REQUEST.replace("hole diameter", "flange_radius"), **IDS
    )
    assert first.status == "needs_clarification"
    assert (
        first.questions[0]["choices"] == [LABEL, "base_sketch.plate_length"]
        and "not a parameter" in first.questions[0]["question"]
    )
    assert [c[0] for c in gw.calls] == ["resolve"]


def test_a_failed_dry_run_ends_the_request_with_the_reason_and_never_asks_for_approval(
    tmp_path,
):
    gw = FakeGateway()
    gw.fail = True
    env, _ = env_with(tmp_path, gw)
    result = start_request(env.graph, user_request=REQUEST, **IDS)
    assert (
        result.status == "failed"
        and result.approval is None
        and result.error["code"] == "GEOMETRY_VALIDATION_FAILED"
    )
    assert (
        result.report["change"]["status"] == "failed"
        and "decide:approve" not in gw.names()
    )


def test_unknown_document_fails_with_its_code(tmp_path):
    gw = FakeGateway()
    gw.resolve_error = CADError(
        ErrorCode.DOCUMENT_NOT_FOUND,
        "There is no document named 'plate' in this project.",
    )
    env, _ = env_with(tmp_path, gw)
    result = start_request(env.graph, user_request=REQUEST, **IDS)
    assert result.status == "failed" and result.error["code"] == "DOCUMENT_NOT_FOUND"


def test_an_apply_error_is_reported_and_the_change_is_marked_failed(tmp_path):
    gw = FakeGateway()
    gw.apply_error = CADError(
        ErrorCode.CONFLICT, "The document changed after this report was made."
    )
    env, _ = env_with(tmp_path, gw)
    done = resume_approval(env.graph, to_approval(env).request_id, "approve")
    assert (
        done.status == "failed"
        and done.error["code"] == "CONFLICT"
        and done.revision is None
    )
    assert done.report["change"]["status"] == "failed"


def test_apply_refuses_a_plan_that_was_changed_after_approval(tmp_path):
    env, gw = env_with(tmp_path, FakeGateway())
    pending = to_approval(env)
    state = {
        "request_id": "req_x",
        "execution_plan": {**pending.plan, "summary": "tampered"},
        "approval_status": "approved",
        "approved_plan_hash": pending.approval["plan_hash"],
        "change": {"id": "chg_1"},
    }
    update = make_apply_change(env.deps)(state)
    assert (
        update["error"]["code"] == "APPROVAL_REQUIRED"
        and "decide:approve" not in gw.names()
    )


def test_without_a_gateway_modify_still_stops_as_unsupported(tmp_path):
    env, _ = env_with(tmp_path, None)
    result = start_request(env.graph, user_request=REQUEST, **IDS)
    assert (
        result.status == "failed" and result.error["code"] == "CAPABILITY_UNSUPPORTED"
    )


@pytest.mark.parametrize("intent_script", [None])
def test_other_intents_do_not_touch_the_gateway(tmp_path, intent_script):
    from exec_support import FLAGSHIP, flagship_script

    gw = FakeGateway()
    env, _ = env_with(tmp_path, gw, script=flagship_script())
    start_request(env.graph, user_request=FLAGSHIP, **IDS)
    assert gw.calls == []


def test_a_history_free_document_gets_a_clear_answer_not_a_parameter_question(tmp_path):
    """F22: an imported STEP has no parameters. The agent says so and never asks 'which parameter?'."""
    gw = FakeGateway()
    gw.resolve = lambda document, name: {
        "matches": [],
        "available": [],
        "feature_history": "none",
    }  # type: ignore[method-assign]
    env, _ = env_with(tmp_path, gw)
    result = start_request(env.graph, user_request=REQUEST, **IDS)
    assert result.status == "failed" and result.missing_information == []
    assert result.report["error"]["code"] == "CAPABILITY_UNSUPPORTED"
    assert (
        "geometry only" in result.report["error"]["message"]
        and "inferred" in result.report["error"]["message"]
    )
    assert (
        gw.calls == []
    )  # the stand-in resolve records nothing; analyze and decide were never called
