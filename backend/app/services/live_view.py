"""What may be opened in the person's FreeCAD window (F57, ADR D-077).

A full FreeCAD window opens a file with more rights than the background process, so only parts that the studio made
itself are opened there: never an upload, an imported geometry file or anything that was changed from one.
"""

from __future__ import annotations

from typing import Any

from agent_core.execution.artifacts import revision_title
from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.base import Scope
from backend.app.repositories.runs import DocumentRepository, RevisionRepository
from backend.app.services.documents import DocumentService
from common.errors import CADError, ErrorCode

LIVE_ADAPTER = "freecad_live"
ONLY_STUDIO_PARTS = "only parts made by the studio are opened there."


def made_here(
    runtime: ApiRuntime, scope: Scope, document: str, revision_id: str
) -> bool:
    """Did the studio make every revision of ``document`` up to this one?"""
    with runtime.session_factory() as session:
        doc = DocumentRepository(session, scope).find_by_name(document)
        if doc is None or doc.document_type in ("drawing", "assembly"):
            return False
        for row in RevisionRepository(session, scope).for_document(doc.id):
            came_in = (
                not row.operation_ids or "provenance" in (row.validation_report or {})
            ) and row.kind != "rollback"
            if came_in:
                return False
            if row.id == revision_id:
                return True
    return False


def open_revision(
    runtime: ApiRuntime, actor: str, project_id: str, document: str, revision_id: str
) -> dict[str, Any]:
    """Open a saved revision in the FreeCAD window. The project does not change; the window gets a copy.

    ``SESSION_UNAVAILABLE`` when the live view is off or FreeCAD cannot be reached.
    """
    service = DocumentService(runtime, actor)
    scope = service.projects.scope(project_id, Action.REQUEST_CREATE)
    path, view = service.revision_file(project_id, document, revision_id)
    if not made_here(runtime, scope, document, revision_id):
        raise CADError(
            ErrorCode.CAPABILITY_UNSUPPORTED,
            f"This version cannot be opened in FreeCAD from here: {ONLY_STUDIO_PARTS}",
            details={"reason": "not_made_here"},
        )
    adapter: Any = runtime.adapter(LIVE_ADAPTER)
    shown, _ = adapter.show_revision(
        path, revision=revision_id, title=revision_title(document, view["number"])
    )
    return {"document": document, "number": view["number"], "shown": shown}
