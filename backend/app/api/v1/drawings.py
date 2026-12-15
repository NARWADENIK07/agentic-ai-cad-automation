"""Drawings for drawing-to-CAD (F25): upload, read back, show the source. Nothing here plans or runs anything."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from backend.app.api.deps import Drawings
from backend.app.services.drawings import read_body

router = APIRouter(prefix="/projects/{project_id}/drawings", tags=["Drawings"])


@router.post("", status_code=201)
async def upload_drawing(
    project_id: str,
    request: Request,
    drawings: Drawings,
    filename: Annotated[
        str,
        Query(
            max_length=200,
            description="A label only; the file type comes from its bytes.",
        ),
    ] = "drawing",
) -> dict[str, Any]:
    """Upload a drawing as the raw body (PDF, PNG or JPEG, up to 20 MiB). It is read by code (PDF text, or OCR for
    images and scanned PDFs): the response lists every value found with its place on the sheet, its confidence
    and what needs confirmation (`pending`). Pass the returned `id` as `drawing_id` of a request. Nothing is
    planned or executed by this call. A file that cannot be read is `INVALID_PARAMETERS` with `details.reason`."""
    length = request.headers.get("content-length")
    data = await read_body(
        request.stream(), int(length) if length and length.isdigit() else None
    )
    return await run_in_threadpool(drawings.intake, project_id, filename, data)


@router.get("/{drawing_id}")
def get_drawing(project_id: str, drawing_id: str, drawings: Drawings) -> dict[str, Any]:
    return drawings.get(project_id, drawing_id)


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
