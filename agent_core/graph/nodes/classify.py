"""classify_intent: LLM picks an intent; code decides what to do with it.

Only the user's request is sent. Attachments are never shown to this step, so
uploaded text cannot influence the intent. An unknown or low-confidence intent
becomes ``unsupported``, never an executable category. A shape the intent cannot build
is refused by code from the user's words (CH-7), whatever the model answered. A request that opens with a shape and
all its dimensions is a new part, also when the model calls it a change (F36).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    audit_with,
    envelope_error,
    error_dict,
    failure_update,
)
from agent_core.graph.state import AgentState
from agent_core.prompts import load_prompt, wrap_request
from agent_core.requirements import INTENTS
from agent_core.requirements.shapes import new_part_intent, shape_problem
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
            name not in INTENTS
            or not (INTENTS[name].executable or INTENTS[name].question)
            or got.confidence < deps.min_intent_confidence
        ):
            _log.info(
                "request classified as unsupported",
                extra={"fields": {"request_id": state.get("request_id")}},
            )
            return {
                "intent": {
                    "name": "unsupported",
                    "confidence": got.confidence,
                    "reason": got.reason,
                },
                "audit_context": audit,
                **failure_update(
                    error_dict(
                        ErrorCode.CAPABILITY_UNSUPPORTED,
                        "This request is not something the studio can build yet.",
                        reason="unsupported_intent",
                    )
                ),
            }
        problem = shape_problem(
            name,
            state["user_request"],
            [a["text"] for a in state.get("attachments") or []],
            drawing=bool(state.get("drawing_interpretation")),
        )
        if problem is not None:
            _log.info(
                "request asks for a shape that cannot be built",
                extra={"fields": {"request_id": state.get("request_id")}},
            )
            return {
                "intent": {
                    "name": "unsupported",
                    "confidence": got.confidence,
                    "reason": got.reason,
                },
                "audit_context": audit,
                **failure_update(
                    error_dict(
                        ErrorCode.CAPABILITY_UNSUPPORTED,
                        problem.message,
                        reason=problem.reason,
                    )
                ),
            }
        return {
            "status": "classified",
            "intent": {
                "name": name,
                "confidence": got.confidence,
                "reason": got.reason,
            },
            "audit_context": audit,
            "error": None,
        }

    return classify_intent
