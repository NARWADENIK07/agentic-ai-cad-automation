"""Uploaded drawings (F25, ADR D-036): read by code, stored per project, used by a request by id.

The upload is the raw file (PDF, PNG or JPEG), checked by magic bytes and size, then read into a
``DrawingInterpretation`` (OCR and PDF text, no model call). The original and the interpretation are stored under
``<workspace>/drawings/<project_id>/`` with a generated id (``art_...``); the client never picks a path. The drawing is
untrusted data: it is parsed, never executed, and its text is never sent to a model.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.base import Scope, not_found
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from engineering.drawing_intake import DrawingInterpretation, pending_confirmations
from engineering.drawing_intake.preprocess import MAX_BYTES
from engineering.drawing_intake.service import detect_kind, read_drawing
from storage.revisions.paths import ensure_inside

MEDIA = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}
EXT = {"pdf": "pdf", "png": "png", "jpeg": "jpg"}


def _root(runtime: ApiRuntime, project_id: str) -> Path:
    root = runtime.workspace / "drawings" / project_id
    root.mkdir(parents=True, exist_ok=True)
    return root


def _json_path(runtime: ApiRuntime, scope: Scope, drawing_id: str) -> Path:
    parse_id(drawing_id, IdPrefix.ARTIFACT)
    return ensure_inside(
        runtime.workspace,
        _root(runtime, scope.project_id) / f"{drawing_id}.json",
        "drawing",
    )


def load_interpretation(
    runtime: ApiRuntime, scope: Scope, drawing_id: str
) -> dict[str, Any]:
    """The stored interpretation (a ``DrawingInterpretation`` dump) of a drawing of this project; ``NOT_FOUND`` otherwise."""
    path = _json_path(runtime, scope, drawing_id)
    if not path.is_file():
        raise not_found("drawing", id=drawing_id)
    return json.loads(path.read_text(encoding="utf-8"))


def view(
    drawing_id: str, interp: DrawingInterpretation, kind: str, project_id: str
) -> dict[str, Any]:
    return {
        "id": drawing_id,
        "project_id": project_id,
        "kind": kind,
        "source_name": interp.source_name,
        "source_sha256": interp.source_sha256,
        "pages": interp.pages,
        "unit": interp.unit,
        "notes": list(interp.notes),
        "items": [
            i.model_dump(mode="json")
            for i in interp.items
            if i.kind in ("length", "diameter", "radius")
        ],
        "pending": pending_confirmations(interp),
        "ignored_text_count": interp.ignored_text_count,
        "source_url": f"/api/v1/projects/{project_id}/drawings/{drawing_id}/source",
    }


async def read_body(
    chunks: AsyncIterator[bytes],
    declared_length: int | None,
    limit: int = MAX_BYTES,
    what: str = "drawing",
) -> bytes:
    """The request body in memory, aborting as soon as ``limit`` is passed."""
    too_big = CADError(
        ErrorCode.INVALID_PARAMETERS,
        f"The {what} is larger than {limit} bytes.",
        details={"reason": "too_large", "limit_bytes": limit},
    )
    if declared_length is not None and declared_length > limit:
        raise too_big
    out = bytearray()
    async for chunk in chunks:
        out += chunk
        if len(out) > limit:
            raise too_big
    return bytes(out)


class DrawingService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    def intake(self, project_id: str, filename: str, data: bytes) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.REQUEST_CREATE)
        interp = read_drawing(
            data, name=filename
        )  # CADError with details.reason for a bad file
        kind = detect_kind(data) or "pdf"
        drawing_id = new_id(IdPrefix.ARTIFACT)
        root = _root(self.runtime, scope.project_id)
        (root / f"{drawing_id}.{EXT[kind]}").write_bytes(data)
        (root / f"{drawing_id}.json").write_text(
            json.dumps(interp.model_dump(mode="json")), encoding="utf-8"
        )
        return view(drawing_id, interp, kind, project_id)

    def get(self, project_id: str, drawing_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.REQUEST_READ)
        interp = DrawingInterpretation.model_validate(
            load_interpretation(self.runtime, scope, drawing_id)
        )
        return view(drawing_id, interp, self._kind(scope, drawing_id), project_id)

    def source(self, project_id: str, drawing_id: str) -> tuple[Path, str]:
        """The original file and its media type, for showing the source next to the interpretation."""
        scope = self.projects.scope(project_id, Action.REQUEST_READ)
        load_interpretation(self.runtime, scope, drawing_id)
        path = self._source_path(scope, drawing_id)
        return path, MEDIA[self._kind(scope, drawing_id)]

    def _source_path(self, scope: Scope, drawing_id: str) -> Path:
        root = _root(self.runtime, scope.project_id)
        for ext in EXT.values():
            candidate = root / f"{drawing_id}.{ext}"
            if candidate.is_file():
                return ensure_inside(self.runtime.workspace, candidate, "drawing")
        raise not_found("drawing", id=drawing_id)

    def _kind(self, scope: Scope, drawing_id: str) -> str:
        suffix = self._source_path(scope, drawing_id).suffix.lstrip(".")
        return "jpeg" if suffix == "jpg" else suffix
