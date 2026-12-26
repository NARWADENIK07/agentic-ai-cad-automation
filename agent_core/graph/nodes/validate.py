"""validate_requirements: deterministic completeness check. No LLM."""

from __future__ import annotations

from typing import Any

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    dump_items,
    dump_requirements,
    load_items,
    load_requirements,
)
from agent_core.graph.nodes.naming import BASE_NAME, settle_name
from agent_core.graph.state import AgentState
from agent_core.requirements import find_missing


def make_validate_requirements(deps: AgentDeps):
    def validate_requirements(state: AgentState) -> dict[str, Any]:
        intent = state["intent"]["name"]
        requirements = load_requirements(state)
        missing = find_missing(
            intent,
            requirements,
            load_items(state.get("extraction_issues")),
        )
        if deps.changes is not None and intent == "modify_parameter":
            missing = []  # CH-8: prepare_change knows the parts and their dimensions and asks for the rest
        update: dict[str, Any] = {}
        if intent in BASE_NAME:  # D-081: the name that the request says, or a question
            requirements, question = settle_name(
                deps,
                state.get("project_id") or "",
                intent,
                state["user_request"],
                requirements,
            )
            update["requirements"] = dump_requirements(requirements)
            missing = [*missing, question] if question else missing
        return {
            **update,
            "missing_information": dump_items(missing),
            "status": "needs_clarification" if missing else "classified",
        }

    return validate_requirements
