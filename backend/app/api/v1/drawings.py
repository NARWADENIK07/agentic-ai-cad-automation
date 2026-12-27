"""Drawings for drawing-to-CAD (F25): upload, read back, show the source. Nothing here plans or runs anything."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from backend.app.api.deps import DEFAULT_PAGE, Cursor, Drawings, IdempotencyKey, Limit
from backend.app.services.drawings import read_body

router = APIRouter(prefix="/projects/{project_id}/drawings", tags=["Drawings"])


@router.post("", status_code=201)
async def upload_drawing(
    project_id: str,
    request: Request,
    drawings: Drawings,
    response: Response,
    filename: Annotated[
        str,
        Query(
            max_length=200,
            description="A label only; the file type comes from its bytes.",
        ),
    ] = "drawing",
    wait: Annotated[
        bool,
        Query(
            description="`false`: store the file, read it in a job and answer 202 at once."
        ),
    ] = True,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Upload a drawing as the raw body (PDF, PNG or JPEG, up to 20 MiB). It is read by code (PDF text, or OCR for
    images and scanned PDFs): the response lists every value found with its place on the sheet, its confidence
    and what needs confirmation (`pending`). Pass the returned `id` as `drawing_id` of a request. Nothing is
    planned or executed by this call. A file that cannot be read is `INVALID_PARAMETERS` with `details.reason`.

    With `wait=false` the answer is 202 `{drawing_id, job_id, status: "reading"}`: watch the job, then read the drawing.
    An empty, too large or other file is still refused at once; when the reading fails, the job says why and nothing
    is kept. `Idempotency-Key` counts only here."""
    length = request.headers.get("content-length")
    data = await read_body(
        request.stream(), int(length) if length and length.isdigit() else None
    )
    if wait:
        return await run_in_threadpool(drawings.intake, project_id, filename, data)
    view, replayed = await run_in_threadpool(
        drawings.start_intake, project_id, filename, data, idempotency_key
    )
    response.status_code = 200 if replayed else 202
    if replayed:
        response.headers["Idempotent-Replay"] = "true"
    return view


@router.get("")
def list_drawings(
    project_id: str,
    drawings: Drawings,
    limit: Limit = DEFAULT_PAGE,
    cursor: Cursor = None,
) -> dict[str, Any]:
    """Uploaded drawings, newest first. `status` is `reading`, `ready` or `failed` (interrupted; it can be deleted).
    `retention_days` is the project's setting or null; nothing is deleted automatically yet."""
    return drawings.list(project_id, limit, cursor)


@router.get("/{drawing_id}")
def get_drawing(project_id: str, drawing_id: str, drawings: Drawings) -> dict[str, Any]:
    return drawings.get(project_id, drawing_id)


@router.delete("/{drawing_id}", status_code=204)
def delete_drawing(project_id: str, drawing_id: str, drawings: Drawings) -> None:
    """Remove the file and what was read from it. `CONFLICT` while it is being read or a request still works with it or
    waits for its confirmation. A request that is past the confirmation keeps its values."""
    drawings.delete(project_id, drawing_id)


@router.get("/{drawing_id}/source")
def drawing_source(
    project_id: str, drawing_id: str, drawings: Drawings
) -> FileResponse:
    """The original file, to show next to the interpretation."""
    path, media_type = drawings.source(project_id, drawing_id)
    return FileResponse(
        path,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": "inline",
        },
    )
