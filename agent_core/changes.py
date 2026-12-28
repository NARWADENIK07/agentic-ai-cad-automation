"""Modify an existing document through a change request (F21, ADR D-032).

The agent never touches a stored revision itself. It talks to a ``ChangeGateway`` (the backend's
change service, injected) that resolves parameters, runs the dry run and applies an approved report.
Approval is always required (risk ``modify``, C12): the policy is not configurable here.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol

from agent_core.planning.plan import ExecutionPlan, PlanParameter, PlanStep, plan_hash
from common.config import Tolerances
from common.ids import IdPrefix, new_id


class ChangeGateway(Protocol):
    """What the graph needs from the change workflow. Every method may raise ``CADError``."""

    def resolve(self, document: str, parameter_name: str) -> dict[str, Any]:
        """``{"matches": [{feature_id, parameter, value_mm, label}], "available": [label], "feature_history": "none"|"full"|None, "part": "box"|"plate"|None,
        "values": {label: mm}}`` (the last two are optional)
        for the head revision. ``"none"`` (F22, imported geometry) means there is nothing to change by parameter."""
        ...

    def documents(self, conversation_id: str | None) -> dict[str, list[str]]:
        """``{"chat": names made or changed in this conversation, newest first, "all": every name of the project}``."""
        ...

    def analyze(
        self, document: str, feature_id: str, parameter: str, new_value_mm: float
    ) -> dict[str, Any]:
        """Dry run. Returns the change view: ``id``, ``status``, ``report``, ``report_hash``, ``approvable``, ``error``."""
        ...

    def analyze_many(
        self, document: str, changes: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """``analyze`` for several ``{feature_id, parameter, new_value_mm}`` as one change (CH-8, D-072)."""
        ...

    def decide(
        self,
        change_id: str,
        decision: Literal["approve", "reject"],
        report_hash: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Approve (and apply) or reject. Returns the change view, with ``result_revision`` when applied.

        An applied change may add ``artifacts`` (records with paths) and ``artifact_notes`` for the user (D-075).
        """
        ...


def _mm(value: Any) -> str:
    return f"{float(value):g}"


def warning_line(warning: dict[str, Any]) -> str:
    """A warning of the report in words the user can act on."""
    message = str(warning.get("message") or warning.get("code") or "Warning")
    if warning.get("code") == "SKETCH_PLANE_NOT_FOLLOWING":
        return (
            "Holes and cuts stay where they were. They may no longer go through the part, "
            "or may end up inside it as a closed cavity: check the result. " + message
        )
    return message


def _sentence(change: dict[str, Any]) -> str:
    where, old = f"{change['feature_id']}.{change['parameter']}", change.get("old_mm")
    if old is None:
        return f"Set {where} to {_mm(change['new_mm'])} mm."
    if abs(float(change["new_mm"]) - float(old)) <= Tolerances().linear_mm:
        return f"{where} stays {_mm(old)} mm."
    return f"Change {where} from {_mm(old)} mm to {_mm(change['new_mm'])} mm."


def build_change_plan(request_id: str, view: dict[str, Any]) -> dict[str, Any]:
    """The plan a human approves for a change: an ``ExecutionPlan`` shape plus the whole impact report.

    The report (with its ``report_hash``) is inside the plan, so the plan hash covers exactly what was reviewed.
    """
    report = view["report"]
    changes = report.get("changes") or [report["change"]]
    sentence = " ".join(_sentence(c) for c in changes)
    geometry = report.get("geometry") or {}
    volume = geometry.get("volume_mm3") or {}
    outputs = [
        "A new revision of the document, saved only after you approve and validation passes."
    ]
    if volume.get("delta") is not None:
        outputs.append(
            f"Volume changes by {volume['delta']:+.1f} mm³ (from {volume['before']:.1f} to {volume['after']:.1f})."
        )
    skipped = [
        d["kind"] for d in report.get("downstream", []) if d["status"] == "not_analyzed"
    ]
    plan = ExecutionPlan(
        plan_id=new_id(IdPrefix.PLAN),
        request_id=request_id,
        intent="modify_parameter",
        document_name=view["document"],
        risk="modify",
        summary=f"{sentence} Impact analysis on a copy: {len(report.get('affected_features', []))} features affected.",
        parameters=[
            PlanParameter(
                id=change["parameter"]
                if len(changes) == 1
                else f"{change['feature_id']}.{change['parameter']}",
                name=change["parameter"]
                if len(changes) == 1
                else f"{change['feature_id']}.{change['parameter']}",
                value=change["new_mm"],
                unit="mm",
                source="user",
                confirmed=True,
            )
            for change in changes
        ],
        steps=[
            PlanStep(
                step=number,
                feature_id=change["feature_id"],
                operation="modify_parameter",
                operation_id=new_id(IdPrefix.OPERATION),
                description=_sentence(change),
                translation="native",
                params={
                    "feature_id": change["feature_id"],
                    "parameter": change["parameter"],
                    "value": {"value": change["new_mm"], "unit": "mm"},
                },
            )
            for number, change in enumerate(changes)
        ],
        expectations=[],
        expected_outputs=outputs,
        assumptions=[],
        limitations=[
            *(warning_line(w) for w in report.get("warnings", [])),
            *([f"Not analyzed: {', '.join(skipped)}."] if skipped else []),
        ],
    ).model_dump(mode="json")
    plan["change"] = {
        "change_id": view["id"],
        "report_hash": view["report_hash"],
        "report": report,
    }
    return plan


__all__ = ["ChangeGateway", "build_change_plan", "plan_hash", "warning_line"]
