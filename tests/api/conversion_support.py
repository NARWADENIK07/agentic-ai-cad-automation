"""A MockAdapter for conversion tests (F22): STEP/IGES import, real (tiny) exported files, scripted round trips."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

from cad_adapters.base import ExportRequest
from cad_adapters.mock import MockAdapter
from common.results import ResultEnvelope

HEADERS = {
    "STEP": b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n",
    "IGES": b" " * 72 + b"S0000001\n" + b" " * 72 + b"T0000001\n",
    "STL": b"solid x\n facet normal 0 0 1\nendsolid x\n",
}
STEP_BYTES = HEADERS["STEP"]
IGES_BYTES = HEADERS["IGES"]


def facts(volume: float = 94869.0, solids: int = 1) -> dict[str, Any]:
    return {
        "bbox_mm": {"size": [120.0, 80.0, 10.0]},
        "volume_mm3": volume,
        "solid_count": solids,
    }


class ConversionMock(MockAdapter):
    """Imports STEP and IGES, exports every format. ``drift`` changes the re-read volume; ``omit`` drops the round trip."""

    def __init__(self, folder: Path) -> None:
        super().__init__(
            export_formats=["FCStd", "STEP", "IGES", "STL"],
            import_formats=["STEP", "IGES"],
        )
        self.folder = folder
        self.drift = 0.0
        self.omit = False
        self.recognized = {
            "status": "ok",
            "method": "geometry_v0",
            "faces_total": 10,
            "note": "Recognized from the geometry only.",
            "features": [
                {
                    "id": "recognized_extrusion_1",
                    "type": "extrusion",
                    "origin": "recognized_not_original",
                    "confidence": "high",
                    "fit_residual_mm": 0.0,
                    "axis": [0, 0, 1],
                    "length_mm": 10.0,
                }
            ],
            "unrecognized": {"face_count": 0, "by_surface": {}, "reasons": []},
        }

    def import_geometry(
        self, name: str, file: Path, source_format: str
    ) -> ResultEnvelope[dict[str, Any]]:
        result = super().import_geometry(name, file, source_format)
        if result.ok:
            self.inspections[name]["recognized"] = self.recognized
        return result

    def import_document(self, name: str, file: Path) -> ResultEnvelope[dict[str, Any]]:
        result = super().import_document(name, file)
        if result.ok:
            import zipfile as _zip

            try:  # the fake native file says whether it came from geometry only, like the real ``doc.Meta``
                history = (
                    "none"
                    if b"history='none'" in _zip.ZipFile(file).read("Document.xml")
                    else "full"
                )
            except (OSError, KeyError, _zip.BadZipFile):
                history = "full"
            self.inspections[name] = {
                "body": {"id": "Body"},
                "features": [],
                "provenance": {"feature_history": history},
            }
        return result

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        name, fmt = request.document.name, request.target_format
        if name not in self.documents:
            return super().export_document(request)
        self.folder.mkdir(parents=True, exist_ok=True)
        if fmt == "FCStd":
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                none = (
                    self.inspections.get(name, {})
                    .get("provenance", {})
                    .get("feature_history")
                    == "none"
                )
                archive.writestr(
                    "Document.xml",
                    f"<Document name='{name}'"
                    + (" history='none'" if none else "")
                    + "/>",
                )
            path = self.folder / f"{name}.FCStd"
            path.write_bytes(buffer.getvalue())
            return ResultEnvelope.ok_result(
                {
                    "format": "FCStd",
                    "file": path.as_posix(),
                    "size_bytes": path.stat().st_size,
                }
            )
        if fmt not in HEADERS:
            return super().export_document(request)
        path = self.folder / f"{name}.{fmt.lower()}"
        path.write_bytes(HEADERS[fmt])
        data: dict[str, Any] = {
            "format": fmt,
            "file": path.as_posix(),
            "size_bytes": path.stat().st_size,
        }
        if not self.omit:
            data["round_trip"] = {
                "format": fmt,
                "mesh": fmt == "STL",
                "before": facts(),
                "after": facts(94869.0 + self.drift),
            }
        return ResultEnvelope.ok_result(data)
