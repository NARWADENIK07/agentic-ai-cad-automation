"""answer_question: a question about the project's documents, answered from passages with citations (F35, D-084).

The only node that puts passage text into a prompt, and only for a model on this computer. It asks twice: for the
answer, and, when code found nothing wrong with it, whether it gives what the question asks for (D-085). The second
prompt gets the question and the sentences. What it writes is text for
the screen; the run ends here, without requirements, a plan or CAD.
"""

from __future__ import annotations

from typing import Any

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    audit_with,
    envelope_error,
    error_dict,
    failure_update,
    unsupported_error,
)
from agent_core.graph.state import AgentState
from agent_core.knowledge_answers import (
    MAX_QUESTION_CHARS,
    PASSAGES_SENT,
    PASSAGES_SHOWN,
    AnswerCheck,
    ModelAnswer,
    Outcome,
    passage_text,
    reference,
    lacks_the_number,
    refusal,
    without_repeats,
)
from agent_core.prompts import load_prompt, wrap_request, wrap_untrusted
from common.errors import CADError, ErrorCode
from common.logging import get_logger
from llm_gateway import Message

_log = get_logger("agent_core.answer")


def _refused(state: AgentState, deps: AgentDeps) -> dict[str, Any] | None:
    """The error of a question that is not looked up at all."""
    if deps.execution is not None and deps.execution.proposed_by is not None:
        return error_dict(
            ErrorCode.PERMISSION_DENIED,
            "An assistant cannot ask questions about the project's documents.",
            reason="assistant",
        )
    if state.get("drawing_interpretation"):
        return error_dict(
            ErrorCode.INVALID_PARAMETERS,
            "This reads as a question about your documents, and a drawing is attached. "
            "Ask the question without the drawing, or describe the part to make from it.",
            reason="question_with_drawing",
        )
    if len(state["user_request"]) > MAX_QUESTION_CHARS:
        return error_dict(
            ErrorCode.INVALID_PARAMETERS,
            f"A question about your documents can have at most {MAX_QUESTION_CHARS} characters. Shorten it.",
            reason="question_too_long",
        )
    if deps.knowledge is None:
        return error_dict(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            "Questions about project documents are not available here.",
            reason="no_knowledge_source",
        )
    return None


def make_answer_question(deps: AgentDeps):
    def answer_question(state: AgentState) -> dict[str, Any]:
        error = _refused(state, deps)
        if error is not None:
            return failure_update(error)
        assert deps.knowledge is not None
        question = state["user_request"].strip()
        try:
            hits = deps.knowledge.search(question, PASSAGES_SENT)
        except CADError as exc:  # never reported as "not found"
            return failure_update(
                {
                    "code": exc.code.value,
                    "message": exc.message,
                    "retryable": exc.retryable,
                    "details": dict(exc.details or {}),
                }
            )

        def done(
            outcome: Outcome, items: list[dict[str, Any]] | None = None, **more: Any
        ) -> dict[str, Any]:
            sentences = items or []
            cited = {p for s in sentences for p in s["citations"]}
            shown = [
                reference(i, h)
                for i, h in passages.items()
                if not sentences or i in cited
            ]
            _log.info(
                "question answered",
                extra={
                    "fields": {
                        "request_id": state.get("request_id"),
                        "outcome": outcome,
                        "passages": len(passages),
                        **({"refusal": why} if why else {}),
                    }
                },
            )
            return {
                "status": "completed",
                "error": None,
                "answer": {
                    "outcome": outcome,
                    "sentences": sentences,
                    "passages": shown if sentences else shown[:PASSAGES_SHOWN],
                },
                **more,
            }

        why: str | None = None
        passages = {f"P{n}": h for n, h in enumerate(hits or [], start=1)}
        if hits is None:
            if state["intent"].get(
                "look_up"
            ):  # refused, and there is nothing to look in
                return failure_update(unsupported_error())
            return done("no_documents")
        if not deps.gateway.provider.info.is_local:
            # Owner's decision D-a: no setting opens this. Checked before any text goes into a prompt.
            return done("cloud_model")
        if not passages:
            return done("not_found")
        texts = {i: passage_text(h) for i, h in passages.items()}
        prompt = load_prompt("answer_question")
        res = deps.gateway.structured(
            [
                Message(role="system", content=prompt.render()),
                Message(
                    role="user",
                    content="\n".join(
                        wrap_untrusted("passage", i, t) for i, t in texts.items()
                    )
                    + "\n"
                    + wrap_request(question),
                ),
            ],
            ModelAnswer,
        )
        if not res.ok or res.data is None:
            failed = envelope_error(res)
            if failed["code"] != ErrorCode.LLM_OUTPUT_INVALID.value:
                return failure_update(failed)
            why = "unusable_answer"
            return done("passages_only")
        answer: ModelAnswer = res.data.value
        audit = audit_with(
            state, prompt.ref, res.data.usage, deps.gateway.provider.info.model_id
        )
        if not answer.found:
            return done("not_found", audit_context=audit)
        why = refusal(answer, texts)
        if why is not None:
            return done("passages_only", audit_context=audit)
        sentences = without_repeats(answer)
        if lacks_the_number(question, sentences):  # D-086, 2A: no model is asked
            why = "number_not_given"
            return done("not_found", audit_context=audit)
        look = load_prompt("check_answer")
        res = deps.gateway.structured(
            [
                Message(role="system", content=look.render()),
                Message(
                    role="user",
                    content=wrap_untrusted(
                        "answer", "sentences", "\n".join(s["text"] for s in sentences)
                    )
                    + "\n"
                    + wrap_request(question),
                ),
            ],
            AnswerCheck,
        )
        if not res.ok or res.data is None:
            failed = envelope_error(res)
            if failed["code"] != ErrorCode.LLM_OUTPUT_INVALID.value:
                return failure_update(failed)
            why = "unusable_check"
            return done("passages_only", audit_context=audit)
        audit = audit_with(
            {**state, "audit_context": audit},
            look.ref,
            res.data.usage,
            deps.gateway.provider.info.model_id,
        )
        if not res.data.value.answers:
            why = "question_not_answered"
            return done("not_found", audit_context=audit)
        return done("answered", sentences, audit_context=audit)

    return answer_question
