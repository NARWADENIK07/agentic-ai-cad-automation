"""draft_ir, check_ir, clarify_ir: the conversation about a whole part (F39 step 3).

``draft_ir`` is the only one that calls a model, and it sends the request text only: no attachment, no answer, no name of
a project. The other two are code. A part that cannot be drafted is refused; no other shape is built instead.
"""

from __future__ import annotations

import re
from typing import Any

from langgraph.types import interrupt

from agent_core.drafting import PartDraft, check_draft, to_part_ir
from agent_core.drafting.ask_model import PROMPT
from agent_core.drafting.conversation import open_items, replay, stated_words
from agent_core.drafting.one_correction import draft_part
from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    audit_with,
    dump_items,
    dump_requirements,
    envelope_error,
    error_dict,
    failure_update,
)
from agent_core.graph.nodes.naming import NAME_FIELD, settle_name, unique_name
from agent_core.graph.state import AgentState
from agent_core.prompts import load_prompt
from agent_core.requirements import Requirement
from agent_core.requirements.part_name import shown
from agent_core.requirements.part_shapes import CREATE_PART, RELEASED
from common.errors import CADError, ErrorCode

BASE = "part"
MAX_NAME = 120
_NAMED_NOUN = re.compile(r"\b[a-z]+(?=\s+(?:named|called)\b)", re.I)


def naming_text(request: str) -> str:
    """ "Spacer named A12": the first word of the request is the part itself, so the name is surely its name."""
    first = _NAMED_NOUN.search(request)
    opening = request[: first.start()] if first else ""
    if first is None or re.search(r"[.,;:\d]|\b(?:for|of|to|from|by)\b", opening, re.I):
        return request
    return request[: first.start()] + "part" + request[first.end() :]


def _refused(words: list[str], *, answered: bool) -> dict[str, Any]:
    said = ", ".join(shown(w) for w in words[:3])
    if answered:
        message = f"With this answer the studio cannot build the part: {said}. Please write a new request. Nothing was built."  # fmt: skip
    else:
        message = f"The studio cannot build this shape yet: the request says {said}. It can build {RELEASED}. Nothing was built."  # fmt: skip
    return failure_update(
        error_dict(
            ErrorCode.CAPABILITY_UNSUPPORTED, message, reason="unsupported_shape"
        )  # fmt: skip
    )


def _faulty(checks: list[str]) -> dict[str, Any]:
    return failure_update(
        error_dict(
            ErrorCode.PLAN_INVALID,
            "The request could not be turned into a plan that passes the checks. Short sentences with one feature each "
            "help. Nothing was built.",
            checks=sorted(set(checks)),
        )
    )


def make_draft_ir(deps: AgentDeps):
    def draft_ir(state: AgentState) -> dict[str, Any]:
        request = state["user_request"]
        found, usage = draft_part(deps.gateway, request)
        audit = audit_with(
            state, load_prompt(PROMPT).ref, usage, deps.gateway.provider.info.model_id
        )
        if not found.ok or found.data is None:
            return {"audit_context": audit, **failure_update(envelope_error(found))}
        check = check_draft(found.data, request)
        if check.refused:
            return {"audit_context": audit, **_refused(check.refused, answered=False)}
        if check.problems:
            return {
                "audit_context": audit,
                **_faulty([p.check for p in check.problems]),
            }
        return {
            "audit_context": audit,
            "part_draft": found.data.model_dump(mode="json"),
            "part_answers": [],
        }

    return draft_ir


def _name(
    deps: AgentDeps, state: AgentState, rounds: list[dict[str, str]]
) -> tuple[dict[str, Requirement], Any]:
    """The name that the request or the last answer says, or the question for it (D-081)."""
    answers = [r[NAME_FIELD] for r in rounds if NAME_FIELD in r]
    given = {}
    if answers:
        said = answers[-1].strip()[:MAX_NAME]
        given[NAME_FIELD] = Requirement(
            field=NAME_FIELD, kind="text", value=said, provenance="user", source="answer", span=said
        )  # fmt: skip
    return settle_name(
        deps, state.get("project_id") or "", CREATE_PART, naming_text(state["user_request"]), given
    )  # fmt: skip


def make_check_ir(deps: AgentDeps):
    def check_ir(state: AgentState) -> dict[str, Any]:
        draft = PartDraft.model_validate(state["part_draft"])
        rounds = state.get("part_answers") or []
        check, unread = replay(draft, state["user_request"], rounds)
        if check.refused:
            return _refused(check.refused, answered=True)
        if check.problems:
            return _faulty([p.check for p in check.problems])
        missing = open_items(check, unread)
        try:
            requirements, question = _name(deps, state, rounds)
            missing += [question] if question else []
            update: dict[str, Any] = {
                "requirements": dump_requirements(requirements),
                "missing_information": dump_items(missing),
                "status": "needs_clarification" if missing else "classified",
            }
            if missing or deps.execution is None:
                return update
            said = requirements.get(NAME_FIELD)
            name = str(said.value) if said else unique_name(deps, state["project_id"], BASE)  # fmt: skip
            ir = to_part_ir(check, {}, name=name).model_dump(mode="json")
        except CADError as exc:
            return failure_update(error_dict(exc.code, exc.message, **exc.details))
        ir["metadata"]["stated"] = stated_words(check)
        return {**update, "cad_ir": ir, "document_name": name}

    return check_ir


def add_answers(state: AgentState, answers: Any) -> list[dict[str, str]]:
    """All rounds of answers with this one. Only texts count."""
    texts = {str(k): v for k, v in answers.items() if isinstance(v, str)} if isinstance(answers, dict) else {}  # fmt: skip
    return [*(state.get("part_answers") or []), texts]


def make_clarify_ir(deps: AgentDeps):
    def clarify_ir(state: AgentState) -> dict[str, Any]:
        round_no = int(state.get("clarification_round") or 0)
        missing = state.get("missing_information") or []
        if round_no >= deps.max_clarification_rounds:
            return failure_update(
                error_dict(
                    ErrorCode.CLARIFICATION_REQUIRED,
                    "Some required information is still missing after several questions.",
                    rounds=round_no,
                    missing=[m["field"] for m in missing],
                )
            )
        reply = interrupt(
            {
                "type": "clarification",
                "request_id": state.get("request_id"),
                "questions": [
                    {k: m.get(k, []) for k in ("field", "question", "choices")}
                    for m in missing
                ],
            }
        )
        if not isinstance(reply, dict) or reply.get("cancel"):
            return {"status": "cancelled", "error": None}
        return {
            "part_answers": add_answers(state, reply.get("answers")),
            "clarification_round": round_no + 1,
        }

    return clarify_ir
