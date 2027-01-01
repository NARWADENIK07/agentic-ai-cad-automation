"""classify_intent: LLM picks an intent; code decides what to do with it.

Only the user's request is sent. Attachments are never shown to this step, so
uploaded text cannot influence the intent. An unknown or low-confidence intent
becomes ``unsupported``, never an executable category. A shape the intent cannot build
is refused by code from the user's words (CH-7), whatever the model answered. A request that opens with a shape and
all its dimensions is a new part, also when the model calls it a change (F36). An order to build
something is refused, also when the model calls it a question; a plain question that the model refuses is looked up in
the project's documents, if it has any (F35, D-085). With a released model (``whole_parts``, F39) a new part that would be
refused becomes a draft; the model is not told of that intent and cannot choose it.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    audit_with,
    envelope_error,
    error_dict,
    failure_update,
    unsupported_error,
)
from agent_core.graph.state import AgentState
from agent_core.knowledge_answers import is_plain_question, is_question_not_change
from agent_core.prompts import load_prompt, wrap_request
from agent_core.requirements import INTENTS
from agent_core.requirements.part_shapes import (
    CREATE_PART,
    RELEASED,
    has_steps,
    read_new_part,
)
from agent_core.requirements.shapes import (
    ShapeProblem,
    new_part_intent,
    refused_build,
    refused_new_part,
    shape_problem,
)
from common.errors import ErrorCode
from common.logging import get_logger
from llm_gateway import Message

_log = get_logger("agent_core.classify")


class IntentClassification(BaseModel):
    """Model answer. ``intent`` is a free string on purpose: code maps unknown values."""

    model_config = ConfigDict(extra="forbid")

    intent: str
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(default="", max_length=300)


def _look_up(state: AgentState, deps: AgentDeps, said: str) -> bool:
    """D-085, 2B: a plain question that is nothing the studio builds. ``said`` is the model's intent."""
    of_the_documents = said in ("unsupported", "knowledge_question")
    return (
        (of_the_documents or said not in INTENTS)
        and deps.knowledge is not None
        and (deps.execution is None or deps.execution.proposed_by is None)
        and not state.get("drawing_interpretation")
        and is_plain_question(state["user_request"])
    )


def make_classify_intent(deps: AgentDeps):
    def classify_intent(state: AgentState) -> dict[str, Any]:
        prompt = load_prompt("classify_intent")
        listing = "\n".join(f"- {s.name}: {s.description}" for s in INTENTS.values())
        messages = [
            Message(role="system", content=prompt.render(intents=listing)),
            Message(role="user", content=wrap_request(state["user_request"])),
        ]
        res = deps.gateway.structured(messages, IntentClassification)
        if not res.ok or res.data is None:
            return failure_update(envelope_error(res))
        got: IntentClassification = res.data.value
        audit = audit_with(
            state, prompt.ref, res.data.usage, deps.gateway.provider.info.model_id
        )
        name = got.intent.strip().lower()
        if name == "modify_parameter":
            name = new_part_intent(state["user_request"]) or name
        if (
            name == "modify_parameter"
            and deps.knowledge is not None
            and not state.get("drawing_interpretation")
            and is_question_not_change(state["user_request"])
        ):
            name = "knowledge_question"  # D-086, 1A
        intent = {"confidence": got.confidence, "reason": got.reason}

        # F39: only with a released model, and never for a part that comes from a drawing
        whole = deps.whole_parts and not state.get("drawing_interpretation")

        def drafted() -> dict[str, Any]:
            return {
                "status": "classified",
                "intent": {"name": CREATE_PART, **intent},
                "audit_context": audit,
                "error": None,
            }

        def refused(problem: ShapeProblem) -> dict[str, Any]:
            if whole:
                new_part = read_new_part(
                    state["user_request"], existing=bool(problem.words)
                )
                if new_part is not None and not new_part.cannot:
                    return drafted()
                words = new_part.cannot if new_part else problem.words
                problem = replace(problem, words=words, can=RELEASED)
            _log.info(
                "request asks for a shape that cannot be built",
                extra={"fields": {"request_id": state.get("request_id")}},
            )
            return {
                "intent": {"name": "unsupported", **intent},
                "audit_context": audit,
                **failure_update(
                    error_dict(
                        ErrorCode.CAPABILITY_UNSUPPORTED,
                        problem.message,
                        reason=problem.reason,
                    )
                ),
            }

        build: ShapeProblem | None = None
        if (
            name not in INTENTS
            or not INTENTS[name].executable
            or got.confidence < deps.min_intent_confidence
        ):
            build = refused_build(state["user_request"])
        elif name in ("modify_parameter", "inspect_document"):  # D-086
            build = refused_new_part(state["user_request"])
        if build is not None and build.words:
            return refused(build)
        if (
            build is not None
            or name not in INTENTS
            or not (INTENTS[name].executable or INTENTS[name].question)
            or got.confidence < deps.min_intent_confidence
        ):
            _log.info(
                "request classified as unsupported",
                extra={"fields": {"request_id": state.get("request_id")}},
            )
            if whole and read_new_part(state["user_request"]) is not None:
                return refused(ShapeProblem(""))
            if _look_up(state, deps, name):
                return {
                    "status": "classified",
                    "intent": {"name": "unsupported", "look_up": True, **intent},
                    "audit_context": audit,
                    "error": None,
                }
            return {
                "intent": {"name": "unsupported", **intent},
                "audit_context": audit,
                **failure_update(unsupported_error()),
            }
        problem = shape_problem(
            name,
            state["user_request"],
            [a["text"] for a in state.get("attachments") or []],
            drawing=bool(state.get("drawing_interpretation")),
        )
        if problem is not None:
            return refused(problem)
        if (
            whole
            and name == "create_cylinder"
            and has_steps(state["user_request"])
            and read_new_part(state["user_request"]) is not None
        ):
            return refused(ShapeProblem(""))
        return {
            "status": "classified",
            "intent": {"name": name, **intent},
            "audit_context": audit,
            "error": None,
        }

    return classify_intent
