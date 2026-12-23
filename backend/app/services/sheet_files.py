"""Where the files of a drawing build live (F33): its CAD workspace and the stored previews."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from backend.app.core.runtime import ApiRuntime
from cad_adapters.base import CADAdapter
from common.ids import IdPrefix, parse_id
from storage.revisions.paths import check_name, ensure_inside


def sheets_dir(runtime: ApiRuntime, project_id: str) -> Path:
    check_name(project_id, "project")
    return runtime.workspace / "artifacts" / project_id / "sheets"


def preview_path(runtime: ApiRuntime, project_id: str, preview_id: str) -> Path:
    """Where the preview ``art_...`` of a drawing revision is stored."""
    parse_id(preview_id, IdPrefix.ARTIFACT)
    root = sheets_dir(runtime, project_id)
    return ensure_inside(root, root / f"{preview_id}.svg", "preview")


@contextmanager
def cad_workspace(
    runtime: ApiRuntime, adapter_id: str, name: str
) -> Iterator[tuple[CADAdapter, Path]]:
    """A connected adapter in an empty workspace of its own. The workspace is always removed afterwards."""
    folder = runtime.workspace / "cad" / "sheets" / name
    folder.mkdir(parents=True)
    try:
        yield runtime.isolated_adapter(adapter_id, folder), folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)
