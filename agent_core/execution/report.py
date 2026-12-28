"""The final report (F10): requested, understood, planned, executed, validated, limits.

Built from the state by code, no model. It states geometric facts only and never
claims safety, compliance or manufacturability.
"""

from __future__ import annotations

from typing import Any

from agent_core.changes import warning_line
from engineering.conversion import limitation_lines

DISCLAIMER = (
    "Checks are geometric (size, solid validity, hole diameter and position). "
    "This report makes no statement about strength, safety, compliance or manufacturability."
)
OUTCOMES = {
    "completed": "Completed and validated.",
    "rejected": "You rejected the plan. Nothing was executed.",
    "cancelled": "The request was cancelled. Nothing was executed.",
    "failed": "Failed.",
}
CHANGE_OUTCOMES = {"completed": "Change applied as a new revision and validated."}


def _change_summary(change: dict[str, Any] | None) -> dict[str, Any] | None:
    """The impact of a modify_parameter run in a few facts; the full report lives with the change request."""
    if not change:
        return None
    report = change.get("report") or {}
    volume = (report.get("geometry") or {}).get("volume_mm3") or {}
    return {
        "change_id": change.get("id"),
        "status": change.get("status"),
        "document": change.get("document"),
        "change": report.get("change"),
        "changes": report.get("changes") or [report.get("change")],
        "affected_features": [f["id"] for f in report.get("affected_features", [])],
        "volume_delta_mm3": volume.get("delta"),
        "warnings": [w.get("code") for w in report.get("warnings", [])],
        "warning_lines": [warning_line(w) for w in report.get("warnings", [])],
        "not_analyzed": [
            d["kind"]
            for d in report.get("downstream", [])
            if d.get("status") == "not_analyzed"
        ],
    }


def _requirement_line(req: dict[str, Any]) -> str:
    value = req["value"]
    unit = f" {req['unit']}" if req.get("unit") else ""
    return f'{req["field"]} = {value}{unit} ({req["provenance"]}: "{req["span"]}")'


def _inspection_summary(inspection: dict[str, Any] | None) -> dict[str, Any] | None:
    """The body facts and feature order of the final re-inspection (C15), for the feature tree (F17)."""
    if not isinstance(inspection, dict):
        return None
    return {
        key: inspection[key]
        for key in ("body", "features", "provenance", "recognized")
        if inspection.get(key) is not None
    } or None


def _rules_summary(validations: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The rule pack source of the validation results, with each check's rule id, pack, limit and measured value (F26)."""
    source = next((v for v in validations if v.get("source") == "rule_packs"), None)
    if source is None:
        return None
    rep = source["report"]
    keys = (
        "id",
        "rule_id",
        "pack_id",
        "pack_version",
        "severity",
        "expected",
        "measured",
        "unit",
        "status",
        "message",
        "citation",
    )
    return {
        "status": rep["status"],
        "note": rep.get("note"),
        "packs": rep.get("packs", []),
        "checks": [{k: c.get(k) for k in keys} for c in rep["checks"]],
    }


def build_report(
    state: dict[str, Any], extra_limitations: list[str] | None = None
) -> dict[str, Any]:
    """A JSON-safe report dict from the agent state."""
    plan = state.get("execution_plan") or {}
    results = state.get("operation_results") or []
    validations = state.get("validation_results") or []
    status = state.get("status", "failed")
    error = state.get("error")
    executed = [r for r in results if r.get("ok")]
    limitations = list(plan.get("limitations") or []) + list(extra_limitations or [])
    limitations += [
        n for n in (state.get("artifact_notes") or []) if n not in limitations
    ]
    for line in limitation_lines(
        state.get("inspection")
    ):  # F22: never imply that imported geometry is parametric
        if line not in limitations:
            limitations.append(line)
    if any(
        c.get("status") == "unmeasured"
        for v in validations
        for c in v.get("report", {}).get("checks", [])
    ):
        limitations.append(
            "Some expectations could not be measured by this adapter; they are not reported as passed."
        )
    if any(v.get("source") == "operation_report" for v in validations):
        limitations.append(
            "The saved document could not be re-inspected independently; the operation's own validation report was used."
        )
    rules = _rules_summary(validations)
    if rules:
        limitations.append(
            "Rule pack results are configured checks against limits your project chose. They are not a compliance result."
        )
    change = state.get("change") or {}
    unchanged = change.get("message") if change.get("status") == "unchanged" else None
    return {
        "outcome": unchanged
        or (CHANGE_OUTCOMES if state.get("change") else OUTCOMES).get(
            status, OUTCOMES.get(status, status)
        ),
        "status": status,
        "requested": state.get("user_request", ""),
        "understood": {
            "intent": (state.get("intent") or {}).get("name"),
            "requirements": [
                _requirement_line(r) for r in (state.get("requirements") or {}).values()
            ],
        },
        "plan": {
            "plan_id": plan.get("plan_id"),
            "summary": plan.get("summary"),
            "steps": [s["description"] for s in plan.get("steps", [])],
        },
        "approval": state.get("approval_status"),
        "executed": [
            {
                "step": r["step"],
                "operation": r["operation"],
                "operation_id": r["operation_id"],
                "attempt": r["attempt"],
            }
            for r in executed
        ],
        "attempts": len(results),
        "validated": [
            {
                "source": v["source"],
                "status": v["report"]["status"],
                "checks": [
                    {k: c.get(k) for k in ("id", "expected", "measured", "status")}
                    for c in v["report"]["checks"]
                ],
            }
            for v in validations
        ],
        "artifacts": [
            {k: a[k] for k in ("kind", "path", "sha256")}
            for a in state.get("artifacts") or []
        ],
        "rules": rules,
        "inspection": _inspection_summary(state.get("inspection")),
        "change": _change_summary(state.get("change")),
        "revision": state.get("revision"),
        "limitations": limitations,
        "error": None
        if not error
        else {"code": error.get("code"), "message": error.get("message")},
        "disclaimer": DISCLAIMER,
    }


def render_report(report: dict[str, Any]) -> str:
    """Plain text for the CLI."""
    lines = [f"Outcome: {report['outcome']}", f"Requested: {report['requested']}"]
    if report["understood"]["requirements"]:
        lines += ["Understood:"] + [
            f"  - {r}" for r in report["understood"]["requirements"]
        ]
    if report["plan"]["steps"]:
        lines += ["Plan:"] + [
            f"  {i}. {s}" for i, s in enumerate(report["plan"]["steps"], 1)
        ]
    if report["executed"]:
        lines.append(
            f"Executed: {len(report['executed'])} operations in {report['attempts']} attempts."
        )
    for v in report["validated"]:
        passed = sum(c["status"] == "pass" for c in v["checks"])
        lines.append(
            f"Validation ({v['source']}): {v['status']} - {passed}/{len(v['checks'])} checks passed."
        )
    if report.get("rules"):
        lines += [
            f"  Configured check ({c['pack_id']} v{c['pack_version']}, rule {c['rule_id']}): {c['status']}"
            for c in report["rules"]["checks"]
            if c["status"] != "pass"
        ]
    if report["revision"]:
        lines.append(
            f"Saved revision {report['revision']['number']} ({report['revision']['revision_id']})."
        )
    lines += [f"Artifact: {a['kind']} {a['path']}" for a in report["artifacts"]]
    if report["error"]:
        lines.append(f"Error: {report['error']['code']}: {report['error']['message']}")
    if report["limitations"]:
        lines += ["Limitations:"] + [f"  - {x}" for x in report["limitations"]]
    lines.append(report["disclaimer"])
    return "\n".join(lines)
