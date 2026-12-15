"""extract_requirements: LLM proposes values with source spans; code verifies them.

Attachments are wrapped as labelled untrusted data. Only fields of the chosen
intent are accepted, so injected text cannot add or redirect anything.
"""

from __future__ import annotations

from typing import Any

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    audit_with,
    dump_items,
    dump_requirements,
    envelope_error,
    failure_update,
)
from agent_core.graph.nodes.drawing import merge_drawing_requirements
from agent_core.graph.state import AgentState
from agent_core.prompts import load_prompt, wrap_request, wrap_untrusted
from agent_core.requirements import (
    FIELDS,
    INTENTS,
    ExtractionResult,
    Requirement,
    build_requirements,
)
from llm_gateway import Message


def _field_listing(intent: str) -> str:
    lines = []
    for name in INTENTS[intent].field_names:
        spec = FIELDS[name]
        extra = f" (choices: {', '.join(spec.choices)})" if spec.choices else ""
        lines.append(f"- {name}: {spec.label}, kind {spec.kind.value}{extra}")
    return "\n".join(lines)


def make_extract_requirements(deps: AgentDeps):
    def extract_requirements(state: AgentState) -> dict[str, Any]:
        intent = state["intent"]["name"]
        attachments = [(a["name"], a["text"]) for a in state.get("attachments") or []]
        prompt = load_prompt("extract_requirements")
        parts = [wrap_request(state["user_request"])]
        parts += [
            wrap_untrusted("attachment", name, text) for name, text in attachments
        ]
        messages = [
            Message(
                role="system",
                content=prompt.render(intent=intent, fields=_field_listing(intent)),
            ),
            Message(role="user", content="\n\n".join(parts)),
        ]
        res = deps.gateway.structured(messages, ExtractionResult)
        if not res.ok or res.data is None:
            return failure_update(envelope_error(res))
        requirements, issues = build_requirements(
            intent,
            res.data.value,
            request=state["user_request"],
            attachments=attachments,
        )
        if (
            "drawing_requirements" in state
        ):  # F25: confirmed drawing values, merged by code
            drawn = {
                k: Requirement.model_validate(v)
                for k, v in (state["drawing_requirements"] or {}).items()
            }
            requirements, issues = merge_drawing_requirements(
                requirements, issues, drawn
            )
        return {
            "requirements": dump_requirements(requirements),
            "extraction_issues": dump_items(issues),
            "audit_context": audit_with(
                state, prompt.ref, res.data.usage, deps.gateway.provider.info.model_id
            ),
        }

    return extract_requirements
