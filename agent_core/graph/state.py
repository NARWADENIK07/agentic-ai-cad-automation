"""Agent state (F09). One TypedDict, JSON-serialisable values only.

Pydantic records (requirements, missing items) are stored as plain dicts so the
SQLite checkpointer can save and restore them across processes. The state never
holds secrets; user text goes into prompts only through the nodes, ids never do.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

# CONTRACTS C9 lifecycle. F09 reaches received, classified, needs_clarification, failed, cancelled.
Lifecycle = Literal[
    "received", "classified", "needs_clarification", "planned", "awaiting_approval",
    "approved", "rejected", "executing", "validating", "recovering",
    "completed", "failed", "cancelled",
]  # fmt: skip


class AgentState(TypedDict, total=False):
    # identity (opaque ids, C4)
    request_id: str
    user_id: str
    project_id: str
    conversation_id: str
    # input
    user_request: str
    attachments: list[dict[str, str]]  # {"name", "text"}: untrusted data
    # lifecycle
    status: Lifecycle
    # F09 results
    intent: dict[str, Any]  # {"name", "confidence", "reason"}
    requirements: dict[str, dict[str, Any]]  # field -> Requirement dump
    extraction_issues: list[dict[str, Any]]  # MissingItem dumps from verification
    missing_information: list[dict[str, Any]]  # MissingItem dumps
    clarification_round: int
    # F39 a whole part: the draft of the model, and every round of answers as the person wrote them
    part_draft: dict[str, Any] | None
    part_answers: list[dict[str, str]]
    # declared in F09, used from F10
    cad_ir: dict[str, Any] | None
    execution_plan: dict[str, Any] | None
    adapter_id: str | None
    capabilities: dict[str, Any] | None
    approval_status: str | None
    operation_results: list[dict[str, Any]]
    validation_results: list[dict[str, Any]]
    retry_count: int
    artifacts: list[dict[str, Any]]
    # F10 additions (ADR D-021)
    document_name: str  # unique name of the new document in the project
    plan_hash: str  # sha256 of execution_plan when it was built
    policy: dict[str, Any]  # PolicyDecision dump
    approved_plan_hash: str | None  # what the human (or auto-run policy) approved
    approval_round: int  # number of edit rounds so far
    step_error: (
        dict[str, Any] | None
    )  # error of the last failed step, consumed by recover
    recovery: dict[str, Any]  # {"attempts": {step: count}} for every step
    inspection: dict[str, Any] | None  # data of the independent inspection
    revision: dict[str, Any] | None  # RevisionRecord dump of the saved revision
    artifact_notes: list[str]  # limitations found while exporting
    report: dict[str, Any]  # final report
    change: (
        dict[str, Any] | None
    )  # F21: the change request of a modify_parameter run (id, status, report, report_hash)
    change_targets: list[
        dict[str, Any]
    ]  # CH-8: ChangeTarget dumps, read from the user's words by prepare_change
    # F25 drawing intake (ADR D-036): read by code before the graph, never shown to a prompt
    drawing_interpretation: (
        dict[str, Any] | None
    )  # DrawingInterpretation dump (roles assigned)
    drawing_requirements: dict[
        str, dict[str, Any]
    ]  # set only when every item is confirmed
    drawing_round: int
    drawing_notice: str | None  # why the last confirmation reply was refused
    # failure and audit
    answer: dict[
        str, Any
    ]  # F35: {outcome, sentences, passages}; passages are references, never their text
    error: dict[str, Any] | None  # C1 error shape
    audit_context: dict[
        str, Any
    ]  # prompt versions, model id, token counts. No content.
