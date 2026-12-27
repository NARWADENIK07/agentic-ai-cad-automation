"""Indexing one uploaded knowledge document as a job (F35): read by code, cut into passages, embed, save. No chat model.

The upload was set aside by ``KnowledgeService.start_add``. It is removed when the job ends, whatever the outcome; the
document itself is stored whole or not at all by ``KnowledgeService.add``. A cancel or a timeout takes effect between the
stages.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.base import Scope
from backend.app.services.knowledge import KnowledgeService, staged_upload

STAGES = ("read", "index", "save")


def drive_ingest(
    runtime: ApiRuntime,
    job: Any,
    command: dict[str, Any],
    check_stop: Callable[[], None],
    progress: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Index and store the document; returns the job's result. ``check_stop`` raises on cancel and timeout."""
    document_id: str = command["document_id"]
    staged = staged_upload(runtime, Scope(job.created_by, job.project_id), document_id)

    def on_stage(name: str) -> None:
        check_stop()
        progress({"node": name, "status": "running", "step": STAGES.index(name) + 1, "steps": len(STAGES)})  # fmt: skip

    try:
        view = KnowledgeService(runtime, job.created_by).add(
            job.project_id,
            command["name"],
            staged.read_bytes(),
            document_id=document_id,
            on_stage=on_stage,
        )
    finally:
        staged.unlink(missing_ok=True)
    return {"document_id": document_id, "chunk_count": view["chunk_count"]}
