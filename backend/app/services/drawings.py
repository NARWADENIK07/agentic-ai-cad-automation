"""Uploaded drawings (F25, ADR D-036): read by code, stored per project, used by a request by id.

The upload is the raw file (PDF, PNG or JPEG), checked by magic bytes and size, then read into a
``DrawingInterpretation`` (OCR and PDF text, no model call), at once or by a ``drawing_intake`` job (F34). The files lie
where ``drawing_files`` puts them; the client never picks a path. The drawing is untrusted data: it is parsed, never
executed, and its text is never sent to a model.
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_core.graph import read_result
from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.jobs.states import TERMINAL, JobStatus
from backend.app.jobs.store import JobStore
from backend.app.repositories.base import Scope, not_found
from backend.app.repositories.projects import ProjectRepository
from backend.app.repositories.runs import (
    AgentRequestRepository,
    AuditRepository,
    JobRepository,
    MessageRepository,
)
from backend.app.services import idempotency
from backend.app.services.agent_graph import build_request_graph
from backend.app.services.drawing_files import (
    EXT,  # noqa: F401  (moved in F34; still importable from here)
    JOB_KIND,
    MEDIA,
    DrawingFiles,
    DrawingMeta,
    load_interpretation,
    retain_until,
)
from backend.app.services.pagination import check_limit
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import redact
from engineering.drawing_intake import DrawingInterpretation, pending_confirmations
from engineering.drawing_intake.models import InterpretedItem
from engineering.drawing_intake.preprocess import MAX_BYTES
from engineering.drawing_intake.service import check_file, read_drawing, safe_label

__all__ = ["DrawingService", "load_interpretation", "read_body", "view"]

READ_TIMEOUT_SECONDS = 300.0  # checked when the reading ends: OCR cannot be interrupted


def dimension_items(interp: DrawingInterpretation) -> list[InterpretedItem]:
    return [i for i in interp.items if i.kind in ("length", "diameter", "radius")]


def source_url(project_id: str, drawing_id: str) -> str:
    return f"/api/v1/projects/{project_id}/drawings/{drawing_id}/source"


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
        "items": [i.model_dump(mode="json") for i in dimension_items(interp)],
        "pending": pending_confirmations(interp),
        "places_shown": interp.places_shown,
        "ignored_text_count": interp.ignored_text_count,
        "source_url": source_url(project_id, drawing_id),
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
        """Read the drawing now and answer with everything that was found."""
        scope = self.projects.scope(project_id, Action.REQUEST_CREATE)
        interp = read_drawing(
            data, name=filename
        )  # CADError with details.reason for a bad file
        kind = check_file(data)
        drawing_id = new_id(IdPrefix.ARTIFACT)
        files = DrawingFiles(self.runtime, scope)
        try:
            files.add_source(drawing_id, kind, data)
            files.write_meta(drawing_id, self._meta(scope, filename, kind, data))
            files.write_interpretation(drawing_id, interp.model_dump(mode="json"))
        except BaseException:
            files.remove(drawing_id)
            raise
        return view(drawing_id, interp, kind, project_id)

    def start_intake(
        self, project_id: str, filename: str, data: bytes, idempotency_key: str | None
    ) -> tuple[dict[str, Any], bool]:
        """Store the file and queue a ``drawing_intake`` job (F34). Type and size are checked here, the rest by the job.

        The key is saved after the work (``run_once``), so a crash in between can store the file twice (CH-4).
        """
        scope = self.projects.scope(project_id, Action.REQUEST_CREATE)
        kind = check_file(data)
        name = safe_label(filename)

        def create() -> tuple[str, dict[str, Any]]:
            drawing_id = new_id(IdPrefix.ARTIFACT)
            files = DrawingFiles(self.runtime, scope)
            try:
                files.add_source(drawing_id, kind, data)
                job = JobStore(self.runtime.session_factory).create(
                    scope,
                    request_id=None,
                    command={
                        "action": "start",
                        "drawing_id": drawing_id,
                        "name": name,
                    },
                    timeout_seconds=READ_TIMEOUT_SECONDS,
                    kind=JOB_KIND,
                )
                files.write_meta(
                    drawing_id, self._meta(scope, name, kind, data, job.id)
                )
            except BaseException:
                files.remove(drawing_id)
                raise
            self.runtime.job_queue().submit(job.id)
            return drawing_id, {
                "drawing_id": drawing_id,
                "job_id": job.id,
                "status": "reading",
                "events_url": f"/api/v1/projects/{project_id}/jobs/{job.id}/events",
                "stream_url": f"/api/v1/ws/jobs/{job.id}",
            }

        return idempotency.run_once(
            self.runtime.session_factory,
            project_id,
            "drawing_upload",
            idempotency_key,
            {"sha256": hashlib.sha256(data).hexdigest(), "name": name},
            create,
        )

    def _meta(
        self,
        scope: Scope,
        filename: str,
        kind: str,
        data: bytes,
        job_id: str | None = None,
    ) -> DrawingMeta:
        now = datetime.now(UTC)
        return DrawingMeta(
            name=safe_label(filename),
            kind=kind,
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
            uploaded_at=now.isoformat(),
            uploaded_by=self.actor,
            job_id=job_id,
            retain_until=retain_until(now, self._retention_days(scope)),
        )

    def _retention_days(self, scope: Scope) -> int | None:
        with self.runtime.session_factory() as session:
            return (
                ProjectRepository(session, self.actor)
                .get(scope.project_id)
                .retention_days
            )

    # ---- list and delete (F34) -------------------------------------------------------
    def list(self, project_id: str, limit: int, cursor: str | None) -> dict[str, Any]:
        """Uploaded drawings, newest first, with the project's ``retention_days``."""
        scope = self.projects.scope(project_id, Action.REQUEST_READ)
        check_limit(limit)
        files = DrawingFiles(self.runtime, scope)
        rows: list[tuple[str, str, DrawingMeta | None]] = []
        for drawing_id in files.ids():
            try:
                meta = files.meta(drawing_id)
                stored = meta.uploaded_at if meta else files.stored_at(drawing_id)
            except CADError:  # removed while we looked
                continue
            micros = int(datetime.fromisoformat(stored).timestamp() * 1_000_000)
            rows.append((f"{micros:020d}.{drawing_id}", stored, meta))
        rows.sort(key=lambda r: r[0], reverse=True)
        left = [r for r in rows if cursor is None or r[0] < cursor]
        window = left[:limit]
        views = [
            self._entry(scope, files, key.split(".", 1)[1], stored, meta)
            for key, stored, meta in window
        ]
        return {
            "items": [v for v in views if v is not None],
            "next_cursor": window[-1][0] if len(left) > limit else None,
            "retention_days": self._retention_days(scope),
        }

    def _entry(
        self,
        scope: Scope,
        files: DrawingFiles,
        drawing_id: str,
        stored: str,
        meta: DrawingMeta | None,
    ) -> dict[str, Any] | None:
        status = self._status(scope, files, drawing_id, meta)
        entry: dict[str, Any] = {
            "id": drawing_id,
            "project_id": scope.project_id,
            "status": status,
            "name": meta.name if meta else "drawing",
            "uploaded_at": stored,
            "uploaded_by": meta.uploaded_by if meta else None,
            "job_id": meta.job_id if meta else None,
            "retain_until": meta.retain_until if meta else None,
            "unit": None,
            "value_count": None,
            "source_url": None,
        }
        try:
            path, entry["kind"] = files.source(drawing_id)
            entry["size_bytes"] = path.stat().st_size
            if status == "ready":
                interp = DrawingInterpretation.model_validate(
                    files.interpretation(drawing_id)
                )
                entry |= {
                    "name": meta.name if meta else interp.source_name,
                    "unit": interp.unit,
                    "value_count": len(dimension_items(interp)),
                    "source_url": source_url(scope.project_id, drawing_id),
                }
        except (CADError, FileNotFoundError):  # removed while we looked
            return None
        return entry

    def _status(
        self,
        scope: Scope,
        files: DrawingFiles,
        drawing_id: str,
        meta: DrawingMeta | None,
    ) -> str:
        """``ready``, ``reading``, or ``failed`` (the server stopped before the reading was stored)."""
        if files.is_ready(drawing_id):
            return "ready"
        if meta is not None and meta.job_id is not None:
            with self.runtime.session_factory() as session:
                job = JobRepository(session, scope).get(meta.job_id)
                if JobStatus(job.status) not in TERMINAL:
                    return "reading"
        # the job may have finished between the two looks
        return "ready" if files.is_ready(drawing_id) else "failed"

    def delete(self, project_id: str, drawing_id: str) -> None:
        """Remove the original, what was read from it and its metadata. Requests that used it keep their values."""
        scope = self.projects.scope(project_id, Action.REQUEST_CREATE)
        files = DrawingFiles(self.runtime, scope)
        if not files.exists(drawing_id):
            raise not_found("drawing", id=drawing_id)
        meta = files.meta(drawing_id)
        if self._status(scope, files, drawing_id, meta) == "reading":
            raise CADError(
                ErrorCode.CONFLICT,
                "The drawing is still being read. Stop the reading or wait for it.",
                details={"reason": "reading"},
            )
        if (request_id := self._used_by(scope, drawing_id)) is not None:
            raise CADError(
                ErrorCode.CONFLICT,
                "A request still uses this drawing. Finish or cancel the request first.",
                details={"reason": "in_use", "request_id": request_id},
            )
        files.remove(drawing_id)
        with self.runtime.session_factory.begin() as session:
            AuditRepository(session, scope).add(
                new_id(IdPrefix.AUDIT),
                "",
                "drawing_upload.deleted",
                self.actor,
                redact(
                    {
                        "drawing_id": drawing_id,
                        "name": meta.name if meta else None,
                        "sha256": meta.sha256 if meta else None,
                    }
                ),
                utc_now(),
            )

    def _used_by(self, scope: Scope, drawing_id: str) -> str | None:
        """A request that is running with this drawing or waits for the decisions about its values."""
        with self.runtime.session_factory() as session:
            waiting = [
                (r.request_id, JobStatus(r.status))
                for r in JobRepository(session, scope).unfinished()
                if r.request_id is not None
                and MessageRepository(session, scope).drawing_of(r.request_id)
                == drawing_id
            ]
        for request_id, status in waiting:
            if status in (JobStatus.QUEUED, JobStatus.STARTED):
                return request_id
            if status is JobStatus.NEEDS_CLARIFICATION:
                with self.runtime.session_factory() as session:
                    row = AgentRequestRepository(session, scope).get(request_id)
                graph = build_request_graph(
                    self.runtime, scope, row.adapter_id, connect=False
                )
                if read_result(graph, request_id).drawing_confirmation is not None:
                    return request_id
        return None

    # ---- one drawing -----------------------------------------------------------------
    def get(self, project_id: str, drawing_id: str) -> dict[str, Any]:
        files = DrawingFiles(
            self.runtime, self.projects.scope(project_id, Action.REQUEST_READ)
        )
        interp = DrawingInterpretation.model_validate(files.interpretation(drawing_id))
        return view(drawing_id, interp, files.source(drawing_id)[1], project_id)

    def source(self, project_id: str, drawing_id: str) -> tuple[Path, str]:
        """The original file and its media type, for showing the source next to the interpretation."""
        files = DrawingFiles(
            self.runtime, self.projects.scope(project_id, Action.REQUEST_READ)
        )
        files.interpretation(drawing_id)
        path, kind = files.source(drawing_id)
        return path, MEDIA[kind]
