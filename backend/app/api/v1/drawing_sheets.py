"""Drawing sheets made from a part (F33): options, create, read, preview, layout. ``/drawings`` is the F25 intake."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response

from backend.app.api.deps import DrawingSheets, IdempotencyKey
from backend.app.api.v1.schemas import DrawingSheetCreate
from backend.app.services.drawing_layout import apply_layout
from engineering.drawing_engine.layout_patch import LayoutPatch

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["Drawing sheets"])
Revision = Annotated[
    str | None, Query(max_length=48, description="A revision id; default: the head.")
]
# The SVG is the app's own file, but it shows text people typed: nothing in it may run or load anything.
PREVIEW_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-cache",
    "Content-Disposition": "inline",
}


@router.get("/{name}/drawing-options")
def drawing_options(
    project_id: str,
    name: str,
    sheets: DrawingSheets,
    revision: Revision = None,
    adapter_id: Annotated[str | None, Query(max_length=64)] = None,
    standard: Annotated[Literal["ISO", "ASME"], Query()] = "ISO",
    sheet: Annotated[Literal["A4", "A3", "A2", "A1", "A0"], Query()] = "A3",
) -> dict[str, Any]:
    """Standards, projections, sheets and scales, and the views the app proposes for this part, with reasons.
    The part is measured by the CAD adapter. `standard` and `sheet` only steer the proposal."""
    return sheets.options(project_id, name, revision, adapter_id, standard, sheet)


@router.post("/{name}/drawing-sheets", status_code=202)
def create_drawing_sheet(
    project_id: str,
    name: str,
    body: DrawingSheetCreate,
    sheets: DrawingSheets,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Queue the build of a drawing of part `name`. The drawing is a new document, saved only when all its checks
    passed; follow the job for its progress. The part is never changed. The server records the part's revision
    and checksum."""
    view, replayed = sheets.create(
        project_id,
        name,
        body.model_dump(mode="json"),
        idempotency_key,
    )
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return view


@router.get("/{name}/sheet")
def get_sheet(
    project_id: str, name: str, sheets: DrawingSheets, revision: Revision = None
) -> dict[str, Any]:
    """The drawing of a revision: views, dimensions with their sources, title block, notes, checks. `stale` is
    true when the part has changed since (`stale_reason`: `source_changed` or `source_missing`). `layout` has the
    center of each view; `layout_frames` its `size_mm` (width, height) and the `room_mm` its dimensions and labels
    need on each side; `layout_area` is where views may go (x0, y0, x1, y1). All in sheet mm, as stored with the
    revision; the last two are null for a drawing saved before they were recorded."""
    return sheets.sheet(project_id, name, revision)


@router.get(
    "/{name}/sheet/preview.svg",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def sheet_preview(
    project_id: str, name: str, sheets: DrawingSheets, revision: Revision = None
) -> Response:
    """The stored preview of a drawing revision (checksum verified first). Show it in an `<img>`."""
    data, sha256 = sheets.preview(project_id, name, revision)
    return Response(
        data,
        media_type="image/svg+xml",
        headers={**PREVIEW_HEADERS, "X-Preview-Sha256": sha256},
    )


@router.put("/{name}/layout", status_code=202)
def change_layout(
    project_id: str,
    name: str,
    body: LayoutPatch,
    sheets: DrawingSheets,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> dict[str, Any]:
    """Change a drawing: positions, scale, visible views, title block fields, notes. Queues the build of a new
    revision from the same part revision; no stored revision is changed. What the change does not name stays as
    drawn. A position that does not fit is refused (422), never moved. 409 when `base_revision_id` is not current."""
    view, replayed = apply_layout(sheets, project_id, name, body, idempotency_key)
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replay"] = "true"
    return view
