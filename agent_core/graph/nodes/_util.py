"""Small helpers shared by the nodes."""

from __future__ import annotations

from typing import Any

from agent_core.change_targets import ChangeTarget, apply_target_answers
from agent_core.graph.state import AgentState
from agent_core.requirements import MissingItem, Requirement
from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope
from llm_gateway.models import Usage


def failure_update(error: dict[str, Any]) -> dict[str, Any]:
    return {"status": "failed", "error": error}


def error_dict(code: ErrorCode, message: str, **details: Any) -> dict[str, Any]:
    """A C1 error as a plain dict."""
    err = CADError(code, message, retryable=False, details=details)
    return {
        "code": err.code.value,
        "message": err.message,
        "retryable": False,
        "details": details,
    }


def unsupported_error() -> dict[str, Any]:
    """The refusal of a request that is nothing the studio does."""
    return error_dict(
        ErrorCode.CAPABILITY_UNSUPPORTED,
        "This request is not something the studio can build yet.",
        reason="unsupported_intent",
    )


def envelope_error(res: ResultEnvelope[Any]) -> dict[str, Any]:
    assert res.error is not None
    return res.error.model_dump(mode="json")


def audit_with(
    state: AgentState, prompt_ref: str, usage: Usage, model_id: str
) -> dict[str, Any]:
    """The audit context plus one more model call. Holds ids and counts, never text."""
    audit = dict(state.get("audit_context") or {})
    audit["prompts"] = sorted({*audit.get("prompts", []), prompt_ref})
    audit["model_id"] = model_id
    audit["llm_calls"] = int(audit.get("llm_calls", 0)) + usage.calls
    audit["prompt_tokens"] = int(audit.get("prompt_tokens", 0)) + usage.prompt_tokens
    audit["completion_tokens"] = (
        int(audit.get("completion_tokens", 0)) + usage.completion_tokens
    )
    return audit


def load_requirements(state: AgentState) -> dict[str, Requirement]:
    return {
        k: Requirement.model_validate(v)
        for k, v in (state.get("requirements") or {}).items()
    }


def dump_requirements(reqs: dict[str, Requirement]) -> dict[str, dict[str, Any]]:
    return {k: v.model_dump(mode="json") for k, v in reqs.items()}


def load_items(raw: list[dict[str, Any]] | None) -> list[MissingItem]:
    return [MissingItem.model_validate(i) for i in raw or []]


def dump_items(items: list[MissingItem]) -> list[dict[str, Any]]:
    return [i.model_dump(mode="json") for i in items]


def load_targets(raw: list[dict[str, Any]] | None) -> list[ChangeTarget]:
    return [ChangeTarget.model_validate(t) for t in raw or []]


def answer_targets(
    raw: list[dict[str, Any]], answers: dict[str, Any]
) -> list[dict[str, Any]]:
    """The change targets (state form) with the user's answers applied."""
    texts = {str(k): v for k, v in answers.items() if isinstance(v, str)}
    return [
        t.model_dump(mode="json")
        for t in apply_target_answers(load_targets(raw), texts)
    ]
