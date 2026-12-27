"""Files of uploaded drawings (F25, F34): where they lie, what is stored beside them, and how they are removed.

``<workspace>/drawings/<project_id>/`` holds three files per drawing, all named by its generated id: the original
(``.pdf``, ``.png`` or ``.jpg``), the interpretation (``.json``, written last, so its presence means "ready") and the
metadata (``.meta.json``; drawings stored before F34 have none). No path here is ever built from a user's text.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from backend.app.core.runtime import ApiRuntime
from backend.app.repositories.base import Scope, not_found
from common.ids import IdPrefix, parse_id
from storage.revisions.paths import ensure_inside

MEDIA = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}
EXT = {"pdf": "pdf", "png": "png", "jpeg": "jpg"}
JOB_KIND = "drawing_intake"


@dataclass(frozen=True)
class DrawingMeta:
    """What is known about an uploaded file without reading it. Times are UTC ISO-8601."""

    name: str
    kind: str
    sha256: str
    size_bytes: int
    uploaded_at: str
    uploaded_by: str
    job_id: str | None = None
    retain_until: str | None = None


def retain_until(uploaded_at: datetime, retention_days: int | None) -> str | None:
    """When the file may be deleted (deleting is F55), or None when the project sets no retention."""
    if retention_days is None:
        return None
    return (uploaded_at + timedelta(days=retention_days)).isoformat()


class DrawingFiles:
    """The files of one project's uploaded drawings."""

    def __init__(self, runtime: ApiRuntime, scope: Scope) -> None:
        self.workspace = runtime.workspace
        self.root = runtime.workspace / "drawings" / scope.project_id

    def _path(self, drawing_id: str, suffix: str) -> Path:
        parse_id(drawing_id, IdPrefix.ARTIFACT)
        path = self.root / f"{drawing_id}{suffix}"
        return ensure_inside(self.workspace, path, "drawing")

    # ---- write ------------------------------------------------------------------------
    def add_source(self, drawing_id: str, kind: str, data: bytes) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._path(drawing_id, f".{EXT[kind]}").write_bytes(data)

    def write_meta(self, drawing_id: str, meta: DrawingMeta) -> None:
        self._replace(self._path(drawing_id, ".meta.json"), asdict(meta))

    def write_interpretation(self, drawing_id: str, data: dict[str, Any]) -> None:
        self._replace(self._path(drawing_id, ".json"), data)

    @staticmethod
    def _replace(path: Path, data: dict[str, Any]) -> None:
        """Whole or not at all: a reader never sees half a file."""
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        os.replace(temporary, path)

    def remove(self, drawing_id: str) -> None:
        """Every file of the drawing. The interpretation goes first, so a half-removed drawing is not "ready"."""
        for suffix in (".json", ".json.tmp", *(f".{e}" for e in EXT.values())):
            self._path(drawing_id, suffix).unlink(missing_ok=True)
        for suffix in (".meta.json", ".meta.json.tmp"):
            self._path(drawing_id, suffix).unlink(missing_ok=True)

    # ---- read -------------------------------------------------------------------------
    def ids(self) -> list[str]:
        """Every drawing with any of its files, in no particular order."""
        return sorted({p.name.split(".", 1)[0] for p in self.root.glob("art_*")})

    def exists(self, drawing_id: str) -> bool:
        parse_id(drawing_id, IdPrefix.ARTIFACT)
        return any(self.root.glob(f"{drawing_id}.*"))

    def is_ready(self, drawing_id: str) -> bool:
        return self._path(drawing_id, ".json").is_file()

    def interpretation(self, drawing_id: str) -> dict[str, Any]:
        """The stored ``DrawingInterpretation`` dump; ``NOT_FOUND`` when there is none in this project."""
        try:
            text = self._path(drawing_id, ".json").read_text(encoding="utf-8")
        except FileNotFoundError:
            raise not_found("drawing", id=drawing_id) from None
        return json.loads(text)

    def source(self, drawing_id: str) -> tuple[Path, str]:
        """The original file and its kind."""
        for kind, ext in EXT.items():
            path = self._path(drawing_id, f".{ext}")
            if path.is_file():
                return path, kind
        raise not_found("drawing", id=drawing_id)

    def meta(self, drawing_id: str) -> DrawingMeta | None:
        """The stored metadata, or None (stored before F34, or the server stopped in between)."""
        try:
            text = self._path(drawing_id, ".meta.json").read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        return DrawingMeta(**json.loads(text))

    def stored_at(self, drawing_id: str) -> str:
        """The date of the original file, for a drawing without metadata."""
        path, _ = self.source(drawing_id)
        return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()


def load_interpretation(
    runtime: ApiRuntime, scope: Scope, drawing_id: str
) -> dict[str, Any]:
    """The stored interpretation (a ``DrawingInterpretation`` dump) of a drawing of this project; ``NOT_FOUND`` otherwise."""
    return DrawingFiles(runtime, scope).interpretation(drawing_id)
