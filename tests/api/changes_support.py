"""A MockAdapter for change-request tests: scripted C15 plate inspections and real (tiny) FCStd exports."""

from __future__ import annotations

import io
import math
import zipfile
from pathlib import Path
from typing import Any

from cad_adapters.base import ExportRequest
from cad_adapters.mock import MockAdapter
from common.errors import CADError
from common.results import ResultEnvelope


def feat(
    fid: str, ftype: str, upstream: tuple[str, ...] = (), **params: Any
) -> dict[str, Any]:
    return {
        "id": fid,
        "name": fid,
        "type": ftype,
        "upstream": list(upstream),
        "state": "valid",
        "message": "",
        "parameters": params,
    }


def plate(hole_d: float = 8.0) -> dict[str, Any]:
    """120 x 80 x 10 plate with four holes of ``hole_d`` (a stand-in for a real C15 inspection)."""
    volume = 96000.0 - 4 * math.pi * (hole_d / 2) ** 2 * 10
    centers = [(10, 10), (110, 10), (10, 70), (110, 70)]
    return {
        "body": {
            "id": "Body",
            "tip": "holes",
            "solid_count": 1,
            "volume_mm3": volume,
            "bounding_box_mm": {
                "min": [0, 0, 0],
                "max": [120, 80, 10],
                "size": [120, 80, 10],
            },
            "holes": [
                {
                    "diameter_mm": hole_d,
                    "center_mm": [x, y, 0.0],
                    "axis": [0, 0, 1],
                    "depth_mm": 10.0,
                }
                for x, y in centers
            ],
        },
        "features": [
            feat("base_sketch", "sketch", dimensions={"plate_length": 120.0}),
            feat("base_pad", "pad", ("base_sketch",), length_mm=10.0),
            feat("holes_sketch", "sketch", dimensions={"diameter": hole_d, "x0": 10.0}),
            feat("holes", "pocket", ("holes_sketch", "base_pad"), length_mm=10.0),
        ],
    }


class ChangeMock(MockAdapter):
    """Imported documents get a plate inspection; ``modify_parameter`` on ``diameter`` resizes the holes.

    ``fail_with`` makes the next modification raise that error; ``drift`` adds that many mm to every
    later diameter result (to simulate a second run that disagrees with the first).
    """

    def __init__(self, folder: Path) -> None:
        super().__init__(export_formats=["FCStd"])
        self.folder = folder
        self.fail_with: CADError | None = None
        self.drift = 0.0
        self.modifications = 0
        self.modify_effect = self._effect

    def _effect(self, source: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
        if self.fail_with is not None:
            error, self.fail_with = self.fail_with, None
            raise error
        self.modifications += 1
        if params["parameter"] == "diameter":
            return plate(
                params["value"]["value"]
                + (self.drift if self.modifications > 1 else 0.0)
            )
        return plate()

    def import_document(self, name: str, file: Path) -> ResultEnvelope[dict[str, Any]]:
        result = super().import_document(name, file)
        if result.ok:
            self.inspections[name] = plate()
        return result

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        name = request.document.name
        if name not in self.documents or request.target_format != "FCStd":
            return super().export_document(request)
        self.folder.mkdir(parents=True, exist_ok=True)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "Document.xml",
                f"<Document name='{name}' d='{self.inspections.get(name, {}).get('body', {}).get('volume_mm3')}'/>",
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
