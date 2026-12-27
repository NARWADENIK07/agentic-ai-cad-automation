"""Reading one uploaded drawing as a job (F34): read by code, then store the interpretation. No model, no CAD.

The original was stored by the upload. When the reading fails, is cancelled or runs out of time, no interpretation is
saved and the original is removed; the job keeps the reason. OCR runs in this thread and cannot be interrupted, so a
cancel or a timeout takes effect when the reading ends.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.base import Scope
from backend.app.services.drawing_files import DrawingFiles
from engineering.drawing_intake.service import read_drawing

STAGES = ("read", "save")


def drive_intake(
    runtime: ApiRuntime,
    job: Any,
    command: dict[str, Any],
    check_stop: Callable[[], None],
    progress: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Read and store the drawing; returns the job's result. ``check_stop`` raises on cancel and timeout."""
    drawing_id: str = command["drawing_id"]
    files = DrawingFiles(runtime, Scope(job.created_by, job.project_id))

    def on_stage(name: str) -> None:
        check_stop()
        progress({"node": name, "status": "running", "step": STAGES.index(name) + 1, "steps": len(STAGES)})  # fmt: skip

    try:
        on_stage("read")
        path, _ = files.source(drawing_id)
        interp = read_drawing(path.read_bytes(), name=command["name"])
        on_stage("save")
        files.write_interpretation(drawing_id, interp.model_dump(mode="json"))
    except BaseException:
        files.remove(drawing_id)
        raise
    values = [i for i in interp.items if i.kind in ("length", "diameter", "radius")]
    return {
        "drawing_id": drawing_id,
        "value_count": len(values),
        "pending_count": len(interp.pending_ids),
        "unit": interp.unit,
    }
