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
    # reserved for F10 and later (declared now so the shape is stable)
    cad_ir: dict[str, Any] | None
    execution_plan: dict[str, Any] | None
    adapter_id: str | None
    capabilities: dict[str, Any] | None
    approval_status: str | None
    operation_results: list[dict[str, Any]]
    validation_results: list[dict[str, Any]]
    retry_count: int
    artifacts: list[dict[str, Any]]
    # failure and audit
    error: dict[str, Any] | None  # C1 error shape
    audit_context: dict[str, Any]  # prompt versions, model id, token counts. No content.
