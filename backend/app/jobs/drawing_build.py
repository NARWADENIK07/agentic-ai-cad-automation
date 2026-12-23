"""One drawing build as a job (F33 Step 4 part 5): build in an empty workspace, check, then save.

``build_drawing`` saves nothing. Only a build whose checks passed reaches ``DbRevisionStore``, which writes the
revision, its spec and its link in one transaction. The workspace is removed whatever happens, and a preview
whose revision was not saved is removed too. Nothing is retried.

With ``base_revision_id`` in the command (a layout edit) the result is the next revision of that drawing, and only
if the base is still the current one when it is saved.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.repositories.base import Scope
from backend.app.repositories.revision_store import DbRevisionStore, DrawingSave
from backend.app.repositories.runs import AuditRepository
from backend.app.services.sheet_files import cad_workspace, preview_path
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id
from common.logging import redact
from engineering.drawing_engine.build import STAGES, DrawingResult, build_drawing
from engineering.drawing_engine.spec import DrawingSpec

SAVE_STAGE = "save"


def drive_drawing(
    runtime: ApiRuntime,
    job: Any,
    command: dict[str, Any],
    check_stop: Callable[[], None],
    progress: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Build and save the drawing; returns the job's result. ``check_stop`` raises on cancel and timeout."""
    scope = Scope(job.created_by, job.project_id)
    spec = DrawingSpec.model_validate(command["spec"])
    stages = (*STAGES, SAVE_STAGE)

    def on_stage(name: str) -> None:
        check_stop()
        progress({"node": name, "status": "running", "step": stages.index(name) + 1, "steps": len(stages)})  # fmt: skip

    store = DbRevisionStore(
        runtime.session_factory, runtime.workspace / "store", scope.actor
    )
    stored = store.revision_path(
        scope.project_id, spec.source_document, spec.source_revision_id
    )
    try:
        with cad_workspace(runtime, command["adapter_id"], job.id) as (adapter, folder):
            source = folder / "source.FCStd"
            shutil.copyfile(stored, source)
            result = build_drawing(spec, adapter, source, on_stage=on_stage)
            on_stage(SAVE_STAGE)
            record = _save(
                runtime,
                store,
                scope,
                command["document"],
                spec,
                result,
                adapter,
                command.get("base_revision_id"),
                command.get("placed", sorted(spec.layout)),
            )
    except CADError:
        # A CAD process killed by a cancel or a timeout ends here too, the connect probe included: say which it was.
        check_stop()
        raise
    with runtime.session_factory.begin() as session:
        AuditRepository(session, scope).add(
            new_id(IdPrefix.AUDIT),
            "",
            "drawing.layout_applied"
            if command.get("base_revision_id")
            else "drawing.created",
            scope.actor,
            redact(
                {
                    "document": command["document"],
                    "revision_id": record.revision_id,
                    "source_document": spec.source_document,
                    "source_revision_id": spec.source_revision_id,
                    "spec_hash": spec.spec_hash,
                    "job_id": job.id,
                }
            ),
            utc_now(),
        )
    return {
        "document": command["document"],
        "revision_id": record.revision_id,
        "validation_status": record.validation_status,
        "spec_hash": spec.spec_hash,
    }


def _save(
    runtime: ApiRuntime,
    store: DbRevisionStore,
    scope: Scope,
    document: str,
    spec: DrawingSpec,
    result: DrawingResult,
    adapter: Any,
    base_revision_id: str | None,
    placed: list[str],
) -> Any:
    native = Path(result.native_file)
    drawn = Path(result.preview_file) if result.preview_file else None
    if "://" in result.native_file or not native.is_file() or drawn is None or not drawn.is_file():  # fmt: skip
        raise CADError(
            ErrorCode.EXPORT_FAILED,
            "The adapter produced no drawing files, so nothing was saved.",
            details={"reason": "no_native_file"},
        )
    preview_id = new_id(IdPrefix.ARTIFACT)
    target = preview_path(runtime, scope.project_id, preview_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(drawn, target)
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest() != result.preview_sha256:
            raise CADError(
                ErrorCode.EXPORT_FAILED,
                "The preview file changed while it was stored.",
                details={"reason": "preview_integrity"},
            )
        layout = {k: [round(v, 6) for v in xy] for k, xy in result.layout.centers.items()}  # fmt: skip
        # D-058: what the positions were checked with, so a page can show and check them without the CAD system.
        frames = {
            k: {
                "size_mm": [round(v, 6) for v in size],
                "room_mm": {side: round(v, 6) for side, v in asdict(result.layout.rooms[k]).items()},
            }
            for k, size in result.layout.sizes.items()
        }  # fmt: skip
        area = [round(v, 6) for v in result.layout.area] if result.layout.area else None
        sheet = {**result.report, "layout": layout, "placed": placed, "layout_frames": frames, "layout_area": area}  # fmt: skip
        saved: dict[str, Any] = {
            "actor": scope.actor,
            "validation_report": {
                **result.validation,
                "sheet": sheet,
                "warnings": result.warnings,
                "preview": {
                    "id": preview_id,
                    "format": "SVG",
                    "sha256": result.preview_sha256,
                    "size_bytes": len(data),
                },
            },
            "adapter_id": adapter.adapter_id,
            "adapter_version": adapter.adapter_version,
            "operation_ids": result.operation_ids,
            "drawing": DrawingSave(spec, result.layout.scale),
        }
        if base_revision_id is None:
            return store.init_document(scope.project_id, document, native, **saved)
        area = store.stage(scope.project_id, document, base_revision_id)
        try:
            shutil.copyfile(native, area.working_path)
            return store.promote(area, **saved)  # CONFLICT when the base is not current
        except BaseException:
            store.discard(area, force=True)
            raise
    except BaseException:
        target.unlink(missing_ok=True)
        raise
