"""Export of a stored drawing revision as PDF, SVG, DXF or FCStd (F33 Step 4 part 6).

PDF, SVG and DXF are made on demand: the stored native drawing is copied into an empty workspace, the adapter's
``export_drawing`` writes the file, reads it back and checks it, and only a file whose checks are ``pass`` or
``warn`` is kept. It is stored beside the other conversion exports and served by the same download route after a
checksum check. FCStd is the stored revision itself.

Every answer carries the warnings of the export, and says when the part has changed since the drawing was made.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

from backend.app.auth.permissions import Action
from backend.app.database.base import utc_now
from backend.app.repositories.runs import AuditRepository
from backend.app.services.conversion import ConversionService
from backend.app.services.documents import revision_view
from backend.app.services.drawing_sheets import DrawingSheetService, envelope_data
from backend.app.services.sheet_files import cad_workspace
from cad_adapters.base import DocumentImporter, DocumentRef, OperationRequest
from common.cancellation import use_call_timeout
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import redact
from storage.revisions.store import sha256_of

DRAWING_FORMATS = ("PDF", "SVG", "DXF", "FCStd")
SHEET_TEMPLATE = (
    "cadstudio_sheet.svg"  # in the .FCStd; ``_TEMPLATE_NAME`` of the runtime
)
SOURCE_CHANGED_CODE = "DRAWING_SOURCE_CHANGED"
_APP_DRAWN = ["title block", "center marks", "hole position dimensions"]
LIMITS: dict[str, dict[str, Any]] = {
    "PDF": {
        "loses": [],
        "summary": "The whole sheet as vector graphics; it cannot be edited as a drawing.",
    },
    "SVG": {
        "loses": [],
        "summary": "The whole sheet as vector graphics; it cannot be edited as a drawing.",
    },
    "DXF": {
        "loses": [
            *_APP_DRAWN,
            "view labels",
            "section hatch",
            "cutting-plane lines",
            "detail circles",
        ],
        "summary": "Written by FreeCAD TechDraw, without what the app draws itself.",
    },
    "FCStd": {
        "loses": ["center marks", "hole position dimensions"],
        "summary": "The FreeCAD document of this revision. The app draws the center marks and the hole positions "
        "only in the PDF and SVG.",
    },
}
# A revision saved before D-066. The stored file is never changed, so the person is told.
SAMPLE_TITLE_BLOCK_CODE = "FCSTD_SAMPLE_TITLE_BLOCK"
OLD_FCSTD = {
    "loses": _APP_DRAWN,
    "summary": "The FreeCAD document of this revision. The app draws the title block, the center marks and the hole "
    "positions only in the PDF and SVG.",
}
_SAMPLE_WARNING = {
    "code": SAMPLE_TITLE_BLOCK_CODE,
    "message": "The title block in this FreeCAD file does not show your values. The file was saved by an earlier "
    "version of the app: it shows sample texts of FreeCAD (for example a material or a tolerance), or no title block "
    "at all. Do not use them. The PDF and SVG are right. To get a FreeCAD file with your values, change the layout "
    "of the drawing: that makes a new revision.",
}

# F33-NATIVE-LOOK: the app places dimensions, notes, hatch and names itself, in the PDF and SVG only.
PAGE_NOT_READABLE_CODE = "FCSTD_PAGE_NOT_READABLE"
_PAGE_WARNING = {
    "code": PAGE_NOT_READABLE_CODE,
    "message": "The page that FreeCAD shows when you open this file is not a readable drawing: dimensions sit in the "
    "middle of the views and can cover each other, notes overlap, sections are filled with a solid colour, the "
    "cutting line of a section is out of place, and view names and the circle around a detail are missing. Use the "
    "PDF or SVG as the drawing; they are right.",
}


def _has_sample_title_block(stored: Path) -> bool:
    """Whether the drawing has a sheet template of FreeCAD's own instead of the app's (D-066).

    The name of our template decides: a drawing with a section also holds the ``.svg`` of a hatch pattern.
    """
    try:
        with zipfile.ZipFile(stored) as archive:
            names = archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return False
    return SHEET_TEMPLATE not in names and any(
        n.lower().endswith(".svg") for n in names
    )


def _stale_warning(why: str | None) -> dict[str, str]:
    what = "no longer exists" if why == "source_missing" else "has changed"
    return {
        "code": SOURCE_CHANGED_CODE,
        "message": f"The part {what} since this drawing was made. The drawing shows the earlier part revision.",
    }


def _exported(
    sheets: DrawingSheetService, adapter_id: str, stored: Path, fmt: str, target: Path
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Let the adapter write and check the file, and copy it to ``target``. Returns its report and warnings."""
    runtime = sheets.runtime
    with (
        cad_workspace(runtime, adapter_id, new_id(IdPrefix.OPERATION)) as (
            adapter,
            folder,
        ),
        use_call_timeout(runtime.change_call_timeout_seconds),
    ):
        if not isinstance(adapter, DocumentImporter):
            raise CADError(
                ErrorCode.CAPABILITY_UNSUPPORTED,
                "This CAD adapter cannot load a stored drawing for export.",
            )
        staged = folder / "drawing.FCStd"
        shutil.copyfile(stored, staged)
        envelope_data(adapter.import_document("sheet", staged))
        out = adapter.execute_operation(
            OperationRequest(
                operation="export_drawing",
                params={"format": fmt, "name": "sheet"},
                source=DocumentRef(name="sheet"),
            )
        )
        data = envelope_data(out)
        checks = (data.get("validation") or {}).get("checks") or []
        bad = [c.get("id") for c in checks if c.get("status") not in ("pass", "warn")]
        if bad or not checks:
            raise CADError(
                ErrorCode.EXPORT_FAILED,
                f"The exported {fmt} did not pass its checks.",
                details={"failed_checks": bad},
            )
        produced = Path(str(data.get("file") or ""))
        if not produced.is_file():
            raise CADError(ErrorCode.EXPORT_FAILED, "The adapter produced no file.")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(produced, target)
        if sha256_of(target) != data["sha256"]:
            target.unlink(missing_ok=True)
            raise CADError(
                ErrorCode.EXPORT_FAILED,
                "The exported file changed while it was stored.",
            )
    status = "warn" if any(c["status"] == "warn" for c in checks) else "pass"
    return (
        {"status": status, "checks": checks},
        [w.model_dump(mode="json") for w in out.warnings],
    )


def export_drawing(
    sheets: DrawingSheetService,
    project_id: str,
    name: str,
    fmt: str,
    revision_id: str | None,
) -> dict[str, Any]:
    runtime = sheets.runtime
    scope = sheets.projects.scope(project_id, Action.DOCUMENT_DOWNLOAD)
    if fmt not in DRAWING_FORMATS:
        raise CADError(
            ErrorCode.EXPORT_UNSUPPORTED,
            f"A drawing cannot be exported to {fmt}. Use {', '.join(DRAWING_FORMATS)}.",
            details={"supported": list(DRAWING_FORMATS)},
        )
    with runtime.session_factory() as session:
        doc, row, made = sheets._drawing(session, scope, name, revision_id)
        _, stale, why = sheets._staleness(session, scope, made)
        report = row.validation_report or {}
        revision = revision_view(row)
        adapter_id = doc.adapter_id or runtime.default_adapter
        name = doc.name
    stored = sheets._files().revision_path(scope.project_id, name, revision["id"])
    base = f"/api/v1/projects/{scope.project_id}/documents/{name}"
    common = {
        "document": name,
        "revision_id": revision["id"],
        "format": fmt,
        "limits": LIMITS[fmt],
        "stale": stale,
        "stale_reason": why,
    }
    changed = [_stale_warning(why)] if stale else []
    if fmt == "FCStd":
        old = _has_sample_title_block(stored)
        if old:
            common["limits"] = OLD_FCSTD
        found = {
            **common,
            "sha256": revision["sha256"],
            "size_bytes": revision["size_bytes"],
            "validation": {
                "status": revision["validation_status"],
                "checks": report.get("checks", []),
            },
            "warnings": [
                _PAGE_WARNING,
                *([_SAMPLE_WARNING] if old else []),
                *report.get("warnings", []),
                *changed,
            ],
            "download_url": f"{base}/revisions/{revision['id']}/download",
        }
        export_id = None
    else:
        export_id = new_id(IdPrefix.ARTIFACT)
        folder = ConversionService(runtime, sheets.actor)._folder(
            scope.project_id, name
        )
        target = folder / f"{export_id}.{fmt.lower()}"
        validation, warnings = _exported(sheets, adapter_id, stored, fmt, target)
        found = {
            **common,
            "export_id": export_id,
            "sha256": sha256_of(target),
            "size_bytes": target.stat().st_size,
            "validation": validation,
            "warnings": [*warnings, *changed],
            "download_url": f"{base}/exports/{export_id}/download",
        }
        try:
            (folder / f"{export_id}.json").write_text(
                json.dumps({**found, "file": target.name}), encoding="utf-8"
            )
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    with runtime.session_factory.begin() as session:
        AuditRepository(session, scope).add(
            new_id(IdPrefix.AUDIT),
            "",
            "drawing.exported",
            scope.actor,
            redact(
                {
                    "document": name,
                    "format": fmt,
                    "revision_id": revision["id"],
                    "export_id": export_id,
                    "stale": stale,
                }
            ),
            utc_now(),
        )
    return found
