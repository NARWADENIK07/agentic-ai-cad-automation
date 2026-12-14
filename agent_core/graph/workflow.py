"""Graph builder and a small runner (F09).

```
START -> classify_intent --ok--> extract_requirements -> validate_requirements
              |                                              |
              +--unsupported/error--> END       complete --> END
                                                missing  --> clarify (interrupt)
                                                                |
                                                answers --------+--> validate_requirements
                                                cancel / too many rounds --> END
```

Run one request with ``start_request``; when it pauses (status
``needs_clarification``) answer it with ``resume_request``, even from a new
process, as long as it opens the same checkpoint database and ``thread_id``.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes import (
    make_clarify,
    make_classify_intent,
    make_extract_requirements,
    make_validate_requirements,
)
from agent_core.graph.state import AgentState
from common.ids import IdPrefix, new_id


def _after_classify(state: AgentState) -> Literal["extract_requirements", "__end__"]:
    return "extract_requirements" if state.get("status") == "classified" and not state.get("error") else END


def _after_extract(state: AgentState) -> Literal["validate_requirements", "__end__"]:
    return END if state.get("error") else "validate_requirements"


def _after_validate(state: AgentState) -> Literal["clarify", "__end__"]:
    return "clarify" if state.get("missing_information") else END


def _after_clarify(state: AgentState) -> Literal["validate_requirements", "__end__"]:
    return END if state.get("error") or state.get("status") == "cancelled" else "validate_requirements"


def build_graph(deps: AgentDeps, checkpointer: Any = None):
    """Compile the requirements graph.

    Without a checkpointer an in-memory one is used (a pause then lives only as long
    as the process); pass ``sqlite_checkpointer(path)`` to make pauses durable.
    """
    g = StateGraph(AgentState)
    g.add_node("classify_intent", make_classify_intent(deps))
    g.add_node("extract_requirements", make_extract_requirements(deps))
    g.add_node("validate_requirements", make_validate_requirements(deps))
    g.add_node("clarify", make_clarify(deps))
    g.add_edge(START, "classify_intent")
    g.add_conditional_edges("classify_intent", _after_classify)
    g.add_conditional_edges("extract_requirements", _after_extract)
    g.add_conditional_edges("validate_requirements", _after_validate)
    g.add_conditional_edges("clarify", _after_clarify)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


def sqlite_checkpointer(path: str | Path) -> SqliteSaver:
    """A SQLite checkpointer on ``path`` (created if needed). The caller owns the connection."""
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    return SqliteSaver(sqlite3.connect(str(file), check_same_thread=False))


class AgentResult(BaseModel):
    """What a caller needs after a run or a resume."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    status: str
    intent: str | None = None
    requirements: dict[str, dict[str, Any]] = Field(default_factory=dict)
    missing_information: list[dict[str, Any]] = Field(default_factory=list)
    questions: list[dict[str, Any]] = Field(default_factory=list)
    error: dict[str, Any] | None = None
    audit_context: dict[str, Any] = Field(default_factory=dict)

    @property
    def paused(self) -> bool:
        return bool(self.questions)


def _config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


def read_result(graph: Any, thread_id: str) -> AgentResult:
    """Build an ``AgentResult`` from the checkpoint of ``thread_id``."""
    snap = graph.get_state(_config(thread_id))
    values = snap.values
    questions: list[dict[str, Any]] = []
    for task in snap.tasks:
        for pending in task.interrupts:
            questions.extend((pending.value or {}).get("questions", []))
    return AgentResult(
        request_id=values.get("request_id", thread_id),
        status=values.get("status", "received"),
        intent=(values.get("intent") or {}).get("name"),
        requirements=values.get("requirements") or {},
        missing_information=values.get("missing_information") or [],
        questions=questions,
        error=values.get("error"),
        audit_context=values.get("audit_context") or {},
    )


def start_request(
    graph: Any,
    *,
    user_request: str,
    user_id: str,
    project_id: str,
    conversation_id: str,
    attachments: list[dict[str, str]] | None = None,
    request_id: str | None = None,
) -> AgentResult:
    """Run a new request until it completes, fails or asks for clarification.

    The ``request_id`` doubles as the checkpoint thread id.
    """
    rid = request_id or new_id(IdPrefix.REQUEST)
    initial: AgentState = {
        "request_id": rid,
        "user_id": user_id,
        "project_id": project_id,
        "conversation_id": conversation_id,
        "user_request": user_request,
        "attachments": attachments or [],
        "status": "received",
        "clarification_round": 0,
        "retry_count": 0,
        "operation_results": [],
        "validation_results": [],
        "artifacts": [],
        "error": None,
        "audit_context": {},
    }
    graph.invoke(initial, _config(rid))
    return read_result(graph, rid)


def resume_request(graph: Any, request_id: str, answers: dict[str, str] | None) -> AgentResult:
    """Answer the pending questions of ``request_id`` (``None`` cancels the request)."""
    reply: dict[str, Any] = {"cancel": True} if answers is None else {"answers": answers}
    graph.invoke(Command(resume=reply), _config(request_id))
    return read_result(graph, request_id)
