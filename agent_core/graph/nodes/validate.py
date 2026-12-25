"""validate_requirements: deterministic completeness check. No LLM."""

from __future__ import annotations

from typing import Any

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import dump_items, load_items, load_requirements
from agent_core.graph.state import AgentState
from agent_core.requirements import find_missing


def make_validate_requirements(deps: AgentDeps):
    def validate_requirements(state: AgentState) -> dict[str, Any]:
        missing = find_missing(
            state["intent"]["name"],
            load_requirements(state),
            load_items(state.get("extraction_issues")),
        )
        if deps.changes is not None and state["intent"]["name"] == "modify_parameter":
            missing = []  # CH-8: prepare_change knows the parts and their dimensions and asks for the rest
        return {
            "missing_information": dump_items(missing),
            "status": "needs_clarification" if missing else "classified",
        }

    return validate_requirements
