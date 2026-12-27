"""prepare_change, change_approval, apply_change (F21): the ``modify_parameter`` intent.

Flow: resolve the parameter name in the head revision (several or no match -> ask the user, never
guess) -> dry run -> impact report in the plan -> pause for approval (always) -> apply as a new revision.
"""

from __future__ import annotations

import re
from typing import Any

from langgraph.types import interrupt

from agent_core.change_targets import (
    ChangeTarget,
    lookup_name,
    merge_same,
    name_question,
    read_targets,
    spoken,
    sync_requirements,
    value_questions,
)
from agent_core.changes import ChangeGateway, build_change_plan
from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    answer_targets,
    dump_items,
    dump_requirements,
    error_dict,
    failure_update,
    load_items,
    load_requirements,
    load_targets,
)
from agent_core.graph.state import AgentState
from agent_core.planning.plan import plan_hash
from agent_core.requirements import FIELDS, MissingItem, Requirement, apply_answers
from agent_core.requirements.change_text import (
    PART_WORDS,
    said_part,
    written_document,
)
from common.errors import CADError, ErrorCode
from engineering.change_intelligence import nothing_to_change
from engineering.conversion import HISTORY_FREE_LIMITATION

POLICY = {
    "risk": "modify",
    "approval_required": True,
    "explicit_confirmation": False,
    "reasons": ["The plan edits an existing document; approval is always required."],
}


def _gateway(deps: AgentDeps) -> ChangeGateway:
    assert deps.changes is not None
    return deps.changes


def _error_update(exc: CADError) -> dict[str, Any]:
    return failure_update(
        {
            "code": exc.code.value,
            "message": exc.message,
            "retryable": False,
            "details": dict(exc.details or {}),
        }
    )


def _summary(view: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "id",
        "status",
        "document",
        "report_hash",
        "base_revision_id",
        "result_revision",
        "error",
    )
    out = {k: view.get(k) for k in keys}
    out["report"] = view.get("report")
    return out


MAX_COMPARED = 8  # documents of the chat that are opened to see which one fits


class _Ask(Exception):
    """Something only the user can decide."""

    def __init__(self, items: list[MissingItem]) -> None:
        super().__init__("a question for the user")
        self.items = items


def _document_question(why: str, names: list[str]) -> MissingItem:
    return MissingItem(
        field="document_name",
        reason="missing",
        question=f"{why}{FIELDS['document_name'].question}",
        choices=names[:20],
    )


def _choose_document(
    gateway: ChangeGateway,
    state: AgentState,
    reqs: dict[str, Requirement],
    targets: list[ChangeTarget],
) -> tuple[str, list[str]]:
    """The document to change and every document name of the project (D-072, point 4).

    A document the user names for sure is taken. Otherwise a part of this conversation that has the named
    dimensions; several are a question. Without one, the name that was read from the request.
    """
    text = state.get("user_request") or ""
    read = reqs.get("document_name")
    lister = getattr(gateway, "documents", None)
    listed = lister(state.get("conversation_id")) if lister else {}
    every, chat = list(listed.get("all") or []), list(listed.get("chat") or [])
    if read is not None and read.source == "answer":
        return str(read.value), every
    named = written_document(text, every)
    if named:
        return named, every
    name = None if read is None else str(read.value)
    if name and (name in every and name.lower() not in PART_WORDS or not lister):
        return name, every
    part = said_part(text)
    if chat:
        if len(chat) > MAX_COMPARED:
            raise _Ask([_document_question("This chat has several parts. ", chat)])
        found = {}
        for doc in chat:
            kind = (
                gateway.resolve(doc, "").get("part") if part or len(chat) > 1 else None
            )
            if part is None or kind in (None, part):
                found[doc] = all(
                    wanted is None
                    or len(gateway.resolve(doc, wanted).get("matches") or []) == 1
                    for wanted in (lookup_name(t, every) for t in targets)
                )
        fits = [d for d, ok in found.items() if ok] or list(found)
        if len(fits) == 1:
            return fits[0], every
        if fits:
            why = "Several parts of this chat have these dimensions. "
            raise _Ask([_document_question(why, fits)])
    if name and (name in every or re.fullmatch(r"[\w-]+", name)):
        return name, every  # an unknown name fails with DOCUMENT_NOT_FOUND
    raise _Ask([_document_question("", every)])


def _resolve_targets(
    gateway: ChangeGateway,
    document: str,
    targets: list[ChangeTarget],
    every: list[str],
) -> tuple[list[ChangeTarget], list[dict[str, Any]]]:
    """The targets (one per dimension) with the parameter each one means, or ``_Ask``."""
    matches: list[dict[str, Any] | None] = []
    problems: list[tuple[str, list[str]]] = []
    for target in targets:
        wanted = lookup_name(target, every)
        found = gateway.resolve(document, wanted or "")
        if found.get("feature_history") == "none":
            # F22: say what the document is instead of asking "which parameter?"
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                f"'{document}' was imported as geometry only, so it has no parameters to change. "
                + HISTORY_FREE_LIMITATION,
                details={"reason": "history_free"},
            )
        hits = (found.get("matches") or []) if wanted else []
        available = list(found.get("available") or [])
        if len(hits) == 1:
            matches.append(hits[0])
            continue
        matches.append(None)
        name = spoken(target)
        if hits:
            why = f"'{name}' matches several parameters in '{document}'. Which one do you mean?"
        elif wanted:
            why = f"'{name}' is not a parameter of '{document}'. Which one do you mean?"
        elif target.value_mm is not None:
            ask = f"Which parameter should become {target.value_mm:g} mm?"
            why = f"{target.note} {ask}".strip()
        else:
            why = FIELDS["parameter_name"].question
        choices = [m["label"] for m in hits] or available
        values = found.get("values") or {}
        present = [
            f"{c.split(' (', 1)[0]} {values[c]:g} mm"
            for c in choices[:20]
            if c in values
        ]
        if present:
            why += f" Present values: {', '.join(present)}."
        problems.append((why, choices))
    keys = [m and (m["feature_id"], m["parameter"]) for m in matches]
    merged = merge_same(targets, keys)
    if len(merged) != len(targets):
        kept = [k for i, k in enumerate(keys) if k is None or k not in keys[:i]]
        matches = [
            next(m for m, x in zip(matches, keys, strict=True) if x == k) for k in kept
        ]
    asks = value_questions(merged)
    open_at = [i for i, m in enumerate(matches) if m is None]
    for i, (why, choices) in zip(open_at, problems, strict=True):
        asks.append(name_question(merged, i, why, choices))
    if asks:
        error = _Ask(asks)
        error.targets = merged  # type: ignore[attr-defined]
        raise error
    return merged, [m for m in matches if m is not None]


def make_prepare_change(deps: AgentDeps):
    def prepare_change(state: AgentState) -> dict[str, Any]:
        reqs = load_requirements(state)
        gateway = _gateway(deps)
        stored = state.get("change_targets")
        targets = (
            read_targets(state.get("user_request") or "", reqs)
            if stored is None
            else load_targets(stored)
        )
        targets = targets or [ChangeTarget()]
        kept: dict[str, Any] = {}

        def keep() -> None:
            kept["change_targets"] = [t.model_dump(mode="json") for t in targets]
            kept["requirements"] = dump_requirements(sync_requirements(reqs, targets))

        try:
            document, every = _choose_document(gateway, state, reqs, targets)
            targets, matches = _resolve_targets(gateway, document, targets, every)
            keep()
            if len(targets) == 1:
                view = gateway.analyze(
                    document,
                    matches[0]["feature_id"],
                    matches[0]["parameter"],
                    float(targets[0].value_mm or 0),
                )
            else:
                view = gateway.analyze_many(
                    document,
                    [
                        {
                            "feature_id": m["feature_id"],
                            "parameter": m["parameter"],
                            "new_value_mm": t.value_mm,
                        }
                        for t, m in zip(targets, matches, strict=True)
                    ],
                )
        except _Ask as ask:
            targets = getattr(ask, "targets", targets)
            keep()
            return {
                **kept,
                "missing_information": dump_items(ask.items),
                "status": "needs_clarification",
                "change": None,
            }
        except CADError as exc:
            return {**kept, **_error_update(exc)}
        update: dict[str, Any] = {
            **kept,
            "change": _summary(view),
            "missing_information": [],
        }
        if (
            view["status"] == "unchanged"
        ):  # D-074: a finished answer, nothing to approve
            rows = (view.get("report") or {}).get("changes") or []
            said = [
                (spoken(t) or f"{r['feature_id']}.{r['parameter']}", float(r["old_mm"]))
                for t, r in zip(targets, rows, strict=True)
            ]
            update["change"]["message"] = nothing_to_change(document, said)
            update["status"] = "completed"
            return update
        if view["status"] != "analyzed":
            update.update(
                failure_update(
                    view.get("error")
                    or error_dict(
                        ErrorCode.GEOMETRY_VALIDATION_FAILED,
                        "The change cannot be applied.",
                    )
                )
            )
            return update
        plan = build_change_plan(state["request_id"], view)
        digest = plan_hash(plan)
        if deps.execution is not None:
            deps.execution.audit.record(
                state["request_id"],
                "plan_created",
                deps.execution.actor,
                {
                    "plan_id": plan["plan_id"],
                    "plan_hash": digest,
                    "change_id": view["id"],
                },
            )
            deps.execution.audit.record(
                state["request_id"],
                "policy_decided",
                deps.execution.actor,
                dict(POLICY),
            )
        update.update(
            execution_plan=plan,
            plan_hash=digest,
            document_name=document,
            policy=dict(POLICY),
            status="awaiting_approval",
            approval_status="pending",
            approved_plan_hash=None,
        )
        return update

    return prepare_change


def make_change_approval(deps: AgentDeps):
    def change_approval(state: AgentState) -> dict[str, Any]:
        """Pause for a human: ``approve``, ``reject`` or ``edit`` (answers, e.g. ``new_value``). Else rejection."""
        assert deps.execution is not None
        audit, actor, rid = (
            deps.execution.audit,
            deps.execution.actor,
            state["request_id"],
        )
        digest = plan_hash(state["execution_plan"] or {})
        change_id = (state.get("change") or {}).get("id", "")
        audit.record(
            rid,
            "approval_requested",
            actor,
            {"plan_hash": digest, "change_id": change_id},
        )
        reply = interrupt(
            {
                "type": "approval",
                "kind": "change",
                "request_id": rid,
                "plan": state["execution_plan"],
                "plan_hash": digest,
                "policy": state.get("policy"),
                "questions": [],
            }
        )
        decision = reply.get("decision") if isinstance(reply, dict) else None
        if decision == "approve":
            audit.record(
                rid,
                "approval_decided",
                actor,
                {"decision": "approved", "plan_hash": digest, "change_id": change_id},
            )
            return {
                "approval_status": "approved",
                "approved_plan_hash": digest,
                "status": "approved",
            }
        try:  # edit and reject both retire this change request
            _gateway(deps).decide(
                change_id,
                "reject",
                reason="edited" if decision == "edit" else "rejected by the user",
            )
        except CADError:
            pass  # already decided or gone; the new request or the report still tells the truth
        if decision == "edit" and isinstance(reply, dict):
            rounds = int(state.get("approval_round") or 0)
            audit.record(
                rid,
                "approval_decided",
                actor,
                {"decision": "edit", "plan_hash": digest, "change_id": change_id},
            )
            if rounds >= deps.max_edit_rounds:
                return failure_update(
                    error_dict(
                        ErrorCode.CLARIFICATION_REQUIRED,
                        "Too many plan edits; please start a new request.",
                        rounds=rounds,
                    )
                )
            answers = (
                reply.get("answers") if isinstance(reply.get("answers"), dict) else {}
            )
            requirements, issues = apply_answers(
                state["intent"]["name"],
                load_requirements(state),
                {str(k): v for k, v in answers.items()},
            )
            kept = {
                i.field: i
                for i in load_items(state.get("extraction_issues"))
                if i.field not in requirements
            }
            kept.update({i.field: i for i in issues})
            return {
                "change_targets": answer_targets(
                    state.get("change_targets") or [], answers
                ),
                "requirements": dump_requirements(requirements),
                "extraction_issues": dump_items(list(kept.values())),
                "approval_status": "edited",
                "approved_plan_hash": None,
                "approval_round": rounds + 1,
                "status": "classified",
                "execution_plan": None,
                "plan_hash": "",
                "change": None,
            }
        audit.record(
            rid,
            "approval_decided",
            actor,
            {"decision": "rejected", "plan_hash": digest, "change_id": change_id},
        )
        return {
            "approval_status": "rejected",
            "approved_plan_hash": None,
            "status": "rejected",
        }

    return change_approval


def make_apply_change(deps: AgentDeps):
    def apply_change(state: AgentState) -> dict[str, Any]:
        assert deps.execution is not None
        plan = state.get("execution_plan") or {}
        approved = state.get("approval_status") in (
            "approved",
            "auto_approved",
        ) and state.get("approved_plan_hash") == plan_hash(plan)
        if (
            not approved
        ):  # same rule as `execute`: only the plan that was approved can run
            return failure_update(
                error_dict(
                    ErrorCode.APPROVAL_REQUIRED,
                    "The plan has not been approved. Nothing was changed.",
                )
            )
        change = state.get("change") or {}
        try:
            view = _gateway(deps).decide(
                change["id"],
                "approve",
                report_hash=(plan.get("change") or {}).get("report_hash"),
            )
        except CADError as exc:
            return {**_error_update(exc), "change": {**change, "status": "failed"}}
        revision = view.get("result_revision")
        merged = _summary(view)
        merged["report"] = merged["report"] or change.get(
            "report"
        )  # keep the reviewed report if the view carries none
        report = merged["report"] or {}
        update: dict[str, Any] = {
            "change": merged,
            "status": "completed",
            "revision": revision,
            "artifacts": list(view.get("artifacts") or []),
            "artifact_notes": list(view.get("artifact_notes") or []),
            "validation_results": [
                {
                    "source": "impact_report",
                    "report": report.get("validation")
                    or {"status": "pass", "checks": []},
                }
            ],
        }
        for item in update["artifacts"]:
            deps.execution.audit.record(
                state["request_id"],
                "artifact",
                deps.execution.actor,
                {k: item[k] for k in ("artifact_id", "kind", "sha256")},
            )
        deps.execution.audit.record(
            state["request_id"],
            "change_applied",
            deps.execution.actor,
            {
                "change_id": change["id"],
                "revision_id": (revision or {}).get("revision_id"),
            },
        )
        return update

    return apply_change
