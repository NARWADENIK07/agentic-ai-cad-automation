"""Graph builder and a small runner (F09, F10).

```
START -> classify_intent --ok--> extract_requirements -> validate_requirements
              |                                              |
              +--question--> answer_question --> END (F35)
              +--unsupported/error--> END       complete --> build_cad_ir (F10) or END (no execution deps)
                                                missing  --> clarify (interrupt)
                                                                |
                                                answers --------+--> validate_requirements
                                                cancel / too many rounds --> END

build_cad_ir -> plan -> capability_check -> policy_check --approval needed--> approval (interrupt)
     |             |            |                |  auto-approved                 | approve
     +-------------+------------+----------------+----> report                    | reject --> report
                                                  |                               | edit --> validate_requirements
                                                  +--> execute <------------------+
execute --step failed--> recover --retry--> execute        recover --stop--> report
execute --ok--> inspect -> validate_model --fail--> report ; --pass/warn--> artifacts -> report -> END
```

With a released model (F39, D-103) a new shape takes another way to ``plan``:

```
classify_intent -> draft_ir -> check_ir --missing--> clarify_ir (interrupt) -> check_ir
                                  |  complete --> plan ... approval --edit--> check_ir
```

Run one request with ``start_request``; when it pauses (status
``needs_clarification``) answer it with ``resume_request``, even from a new
process, as long as it opens the same checkpoint database and ``thread_id``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field

from agent_core.graph.deps import AgentDeps
from agent_core.graph.nodes import (
    make_answer_question,
    make_apply_change,
    make_approval,
    make_artifacts,
    make_build_cad_ir,
    make_capability_check,
    make_change_approval,
    make_check_ir,
    make_clarify,
    make_clarify_ir,
    make_classify_intent,
    make_confirm_drawing,
    make_draft_ir,
    make_execute,
    make_extract_requirements,
    make_inspect,
    make_plan,
    make_policy_check,
    make_prepare_change,
    make_recover,
    make_report,
    make_validate_model,
    make_validate_requirements,
)
from agent_core.graph.state import AgentState
from agent_core.requirements import INTENTS
from agent_core.requirements.part_shapes import CREATE_PART
from common.ids import IdPrefix, new_id


def _after_classify(
    state: AgentState,
) -> Literal[
    "extract_requirements", "confirm_drawing", "answer_question", "draft_ir", "__end__"
]:
    if state.get("status") != "classified" or state.get("error"):
        return END
    if state["intent"]["name"] == CREATE_PART:
        return "draft_ir"
    # F35: never planned or run. ``look_up``: refused, but a plain question (D-085).
    if INTENTS[state["intent"]["name"]].question or state["intent"].get("look_up"):
        return "answer_question"
    return (
        "confirm_drawing"
        if state.get("drawing_interpretation")
        else "extract_requirements"
    )


def _after_confirm_drawing(
    state: AgentState,
) -> Literal["confirm_drawing", "extract_requirements", "__end__"]:
    """F25: loop until every critical or uncertain item is confirmed; only then are requirements extracted."""
    if state.get("error") or state.get("status") in ("cancelled", "failed"):
        return END
    return (
        "extract_requirements" if "drawing_requirements" in state else "confirm_drawing"
    )


def _is_part(state: AgentState) -> bool:
    return (state.get("intent") or {}).get("name") == CREATE_PART


def _after_draft(state: AgentState) -> Literal["check_ir", "__end__"]:
    return END if state.get("error") else "check_ir"


def _after_check_plain(state: AgentState) -> Literal["clarify_ir", "__end__"]:
    missing = state.get("missing_information") and not state.get("error")
    return "clarify_ir" if missing else END


def _after_check_exec(state: AgentState) -> Literal["clarify_ir", "plan", "report"]:
    if state.get("error"):
        return "report"
    return "clarify_ir" if state.get("missing_information") else "plan"


def _after_clarify_ir(state: AgentState) -> Literal["check_ir", "__end__"]:
    return (
        END if state.get("error") or state.get("status") == "cancelled" else "check_ir"
    )


def _after_extract(state: AgentState) -> Literal["validate_requirements", "__end__"]:
    return END if state.get("error") else "validate_requirements"


def _after_validate_plain(state: AgentState) -> Literal["clarify", "__end__"]:
    return "clarify" if state.get("missing_information") else END


def _after_validate_exec(state: AgentState) -> Literal["clarify", "build_cad_ir"]:
    return "clarify" if state.get("missing_information") else "build_cad_ir"


def _after_validate_changes(
    state: AgentState,
) -> Literal["clarify", "build_cad_ir", "prepare_change"]:
    """F21: a complete ``modify_parameter`` request goes to the change workflow; everything else as before."""
    if state.get("missing_information"):
        return "clarify"
    return (
        "prepare_change"
        if (state.get("intent") or {}).get("name") == "modify_parameter"
        else "build_cad_ir"
    )


def _after_prepare_change(
    state: AgentState,
) -> Literal["clarify", "change_approval", "report"]:
    if state.get("error") or state.get("status") in ("failed", "completed"):
        return "report"  # completed: every size was already there (D-074)
    return "clarify" if state.get("missing_information") else "change_approval"


def _after_change_approval(
    state: AgentState,
) -> Literal["apply_change", "validate_requirements", "report"]:
    if state.get("error") or state.get("approval_status") == "rejected":
        return "report"
    return (
        "validate_requirements"
        if state.get("approval_status") == "edited"
        else "apply_change"
    )


def _or_report(next_node: str):
    """Continue to ``next_node`` unless the run failed, then write the report."""

    def route(state: AgentState) -> str:
        return (
            "report"
            if state.get("error") or state.get("status") == "failed"
            else next_node
        )

    return route


def _after_policy(state: AgentState) -> Literal["execute", "approval"]:
    return "execute" if state.get("approval_status") == "auto_approved" else "approval"


def _after_approval(
    state: AgentState,
) -> Literal["execute", "validate_requirements", "check_ir", "report"]:
    if state.get("error") or state.get("approval_status") == "rejected":
        return "report"
    if state.get("approval_status") == "edited":
        return "check_ir" if _is_part(state) else "validate_requirements"
    return "execute"


def _after_execute(state: AgentState) -> Literal["recover", "inspect", "report"]:
    if state.get("step_error"):
        return "recover"
    return "report" if state.get("error") else "inspect"


def _after_recover(state: AgentState) -> Literal["execute", "report"]:
    return "execute" if state.get("status") == "recovering" else "report"


def _after_clarify(state: AgentState) -> Literal["validate_requirements", "__end__"]:
    return (
        END
        if state.get("error") or state.get("status") == "cancelled"
        else "validate_requirements"
    )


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
    g.add_node("confirm_drawing", make_confirm_drawing(deps))
    g.add_conditional_edges("confirm_drawing", _after_confirm_drawing)
    g.add_node("answer_question", make_answer_question(deps))
    g.add_edge("answer_question", END)
    g.add_node("draft_ir", make_draft_ir(deps))
    g.add_node("check_ir", make_check_ir(deps))
    g.add_node("clarify_ir", make_clarify_ir(deps))
    g.add_conditional_edges("draft_ir", _after_draft)
    g.add_conditional_edges(
        "check_ir",
        _after_check_plain if deps.execution is None else _after_check_exec,
    )
    g.add_conditional_edges("clarify_ir", _after_clarify_ir)
    g.add_edge(START, "classify_intent")
    g.add_conditional_edges("classify_intent", _after_classify)
    g.add_conditional_edges("extract_requirements", _after_extract)
    if deps.execution is None:
        after_validate = _after_validate_plain
    else:
        after_validate = (
            _after_validate_changes
            if deps.changes is not None
            else _after_validate_exec
        )
    g.add_conditional_edges("validate_requirements", after_validate)
    g.add_conditional_edges("clarify", _after_clarify)
    if deps.execution is not None:
        g.add_node("build_cad_ir", make_build_cad_ir(deps))
        g.add_node("plan", make_plan(deps))
        g.add_node("capability_check", make_capability_check(deps))
        g.add_node("policy_check", make_policy_check(deps))
        g.add_node("approval", make_approval(deps))
        g.add_node("execute", make_execute(deps))
        g.add_node("recover", make_recover(deps))
        g.add_node("inspect", make_inspect(deps))
        g.add_node("validate_model", make_validate_model(deps))
        g.add_node("artifacts", make_artifacts(deps))
        g.add_node("report", make_report(deps))
        g.add_conditional_edges("build_cad_ir", _or_report("plan"))
        g.add_conditional_edges("plan", _or_report("capability_check"))
        g.add_conditional_edges("capability_check", _or_report("policy_check"))
        g.add_conditional_edges("policy_check", _after_policy)
        g.add_conditional_edges("approval", _after_approval)
        g.add_conditional_edges("execute", _after_execute)
        g.add_conditional_edges("recover", _after_recover)
        g.add_edge("inspect", "validate_model")
        g.add_conditional_edges("validate_model", _or_report("artifacts"))
        g.add_edge("artifacts", "report")
        if deps.changes is not None:
            g.add_node("prepare_change", make_prepare_change(deps))
            g.add_node("change_approval", make_change_approval(deps))
            g.add_node("apply_change", make_apply_change(deps))
            g.add_conditional_edges("prepare_change", _after_prepare_change)
            g.add_conditional_edges("change_approval", _after_change_approval)
            g.add_edge("apply_change", "report")
        g.add_edge("report", END)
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
    drawing_confirmation: dict[str, Any] | None = (
        None  # F25: pending drawing confirmation payload
    )
    approval: dict[str, Any] | None = None  # pending approval: plan, plan_hash, policy
    plan: dict[str, Any] | None = None
    report: dict[str, Any] | None = None
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    revision: dict[str, Any] | None = None
    answer: dict[str, Any] | None = (
        None  # F35: a question's answer, without passage text
    )
    error: dict[str, Any] | None = None
    audit_context: dict[str, Any] = Field(default_factory=dict)

    @property
    def paused(self) -> bool:
        return (
            bool(self.questions)
            or self.approval is not None
            or self.drawing_confirmation is not None
        )


def _config(thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread_id}}


NodeObserver = Callable[[str, dict[str, Any]], None]


def _run(
    graph: Any, graph_input: Any, thread_id: str, observer: NodeObserver | None
) -> None:
    """Run the graph until it ends or pauses. With an ``observer`` the run is streamed node by
    node: ``observer(node_name, state_update)`` is called after each node, and an exception it
    raises stops the run there (the checkpoint keeps the state of the last finished node)."""
    if observer is None:
        graph.invoke(graph_input, _config(thread_id))
        return
    for chunk in graph.stream(graph_input, _config(thread_id), stream_mode="updates"):
        for node, update in chunk.items():
            if node != "__interrupt__":
                observer(node, update if isinstance(update, dict) else {})


def read_result(graph: Any, thread_id: str) -> AgentResult:
    """Build an ``AgentResult`` from the checkpoint of ``thread_id``."""
    snap = graph.get_state(_config(thread_id))
    values = snap.values
    questions: list[dict[str, Any]] = []
    approval: dict[str, Any] | None = None
    drawing_confirmation: dict[str, Any] | None = None
    for task in snap.tasks:
        for pending in task.interrupts:
            payload = pending.value or {}
            if payload.get("type") == "approval":
                approval = payload
            if payload.get("type") == "drawing_confirmation":
                drawing_confirmation = payload
            questions.extend(payload.get("questions", []))
    return AgentResult(
        request_id=values.get("request_id", thread_id),
        status=values.get("status", "received"),
        intent=(values.get("intent") or {}).get("name"),
        requirements=values.get("requirements") or {},
        missing_information=values.get("missing_information") or [],
        questions=questions,
        drawing_confirmation=drawing_confirmation,
        approval=approval,
        plan=values.get("execution_plan"),
        report=values.get("report"),
        artifacts=values.get("artifacts") or [],
        revision=values.get("revision"),
        answer=values.get("answer"),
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
    drawing: dict[str, Any] | None = None,
    request_id: str | None = None,
    observer: NodeObserver | None = None,
) -> AgentResult:
    """Run a new request until it completes, fails or asks for clarification.

    ``drawing`` (F25) is a ``DrawingInterpretation`` dump made by code from the uploaded file; with it the run
    pauses for confirmation before anything is extracted or planned.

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
        "drawing_interpretation": drawing,
        "drawing_round": 0,
        "status": "received",
        "clarification_round": 0,
        "retry_count": 0,
        "approval_round": 0,
        "recovery": {},
        "operation_results": [],
        "validation_results": [],
        "artifacts": [],
        "error": None,
        "audit_context": {},
    }
    _run(graph, initial, rid, observer)
    return read_result(graph, rid)


def resume_request(
    graph: Any,
    request_id: str,
    answers: dict[str, str] | None,
    observer: NodeObserver | None = None,
    confirmations: list[dict[str, Any]] | None = None,
    drawing_unit: str | None = None,
) -> AgentResult:
    """Answer the pending questions of ``request_id`` (``None`` cancels the request).

    ``confirmations`` (F25) answers a pending drawing confirmation instead of questions; ``drawing_unit`` states the
    sheet unit when the drawing gave none.
    """
    reply: dict[str, Any] = (
        {"cancel": True}
        if answers is None and confirmations is None
        else {"answers": answers or {}}
    )
    if confirmations is not None:
        reply = {
            "confirmations": confirmations,
            **({"unit": drawing_unit} if drawing_unit else {}),
        }
    _run(graph, Command(resume=reply), request_id, observer)
    return read_result(graph, request_id)


def resume_approval(
    graph: Any,
    request_id: str,
    decision: str,
    answers: dict[str, str] | None = None,
    observer: NodeObserver | None = None,
) -> AgentResult:
    """Answer the pending approval: ``approve``, ``reject`` or ``edit`` (with ``answers``).

    Anything that is not exactly ``approve`` or ``edit`` is treated as a rejection.
    """
    reply: dict[str, Any] = {"decision": decision}
    if answers is not None:
        reply["answers"] = answers
    _run(graph, Command(resume=reply), request_id, observer)
    return read_result(graph, request_id)
