"""clarify: ask one batch of questions, pause, resume with the answers.

``interrupt`` stops the graph; with a checkpointer the pause survives a restart.
The resume value is ``{"answers": {field: text}}`` or ``{"cancel": true}``.
Answers are parsed by code. A bounded number of rounds prevents endless loops.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes._util import (
    answer_targets,
    dump_items,
    dump_requirements,
    error_dict,
    failure_update,
    load_items,
    load_requirements,
)
from agent_core.graph.state import AgentState
from agent_core.knowledge_hints import add_hints
from agent_core.requirements import apply_answers
from common.errors import ErrorCode


def make_clarify(deps: AgentDeps):
    def clarify(state: AgentState) -> dict[str, Any]:
        round_no = int(state.get("clarification_round") or 0)
        if round_no >= deps.max_clarification_rounds:
            return failure_update(
                error_dict(
                    ErrorCode.CLARIFICATION_REQUIRED,
                    "Some required information is still missing after several questions.",
                    rounds=round_no,
                    missing=[
                        m["field"] for m in state.get("missing_information") or []
                    ],
                )
            )
        questions = [
            {
                "field": m["field"],
                "question": m["question"],
                "choices": m.get("choices", []),
            }
            for m in state.get("missing_information") or []
        ]
        questions = add_hints(
            questions, deps.knowledge, deps.hint_floor
        )  # display only, never read back
        reply = interrupt(
            {
                "type": "clarification",
                "request_id": state.get("request_id"),
                "questions": questions,
            }
        )
        if not isinstance(reply, dict) or reply.get("cancel"):
            return {"status": "cancelled", "error": None}
        answers = reply.get("answers")
        if not isinstance(answers, dict):
            answers = {}
        requirements, issues = apply_answers(
            state["intent"]["name"],
            load_requirements(state),
            {str(k): v for k, v in answers.items()},
        )
        # Earlier issues are re-derived: answered fields now exist, others stay asked.
        old = [
            i
            for i in load_items(state.get("extraction_issues"))
            if i.field not in requirements
        ]
        kept = {i.field: i for i in old}
        kept.update({i.field: i for i in issues})
        targets = state.get(
            "change_targets"
        )  # CH-8: answers about one of several dimensions
        return {
            **(
                {}
                if targets is None
                else {"change_targets": answer_targets(targets, answers)}
            ),
            "requirements": dump_requirements(requirements),
            "extraction_issues": dump_items(list(kept.values())),
            "clarification_round": round_no + 1,
        }

    return clarify
