"""CH-8: a MockAdapter that keeps the sizes of boxes and plates, through export, import and ``modify_parameter``.

The saved ``.FCStd`` holds the sizes, so a test can read from a revision what was really saved.
"""

from __future__ import annotations

import copy
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from cad_adapters.base import ExportRequest, OperationRequest
from cad_adapters.mock import MockAdapter
from common.errors import CADError, ErrorCode
from common.results import ResultEnvelope


def _feature(fid: str, ftype: str, upstream: list[str], **params: Any) -> dict:
    return {
        "id": fid,
        "name": fid,
        "type": ftype,
        "upstream": upstream,
        "state": "valid",
        "message": "",
        "parameters": params,
    }


def sizes(inspection: dict[str, Any]) -> list[float]:
    """``[length, width, height]`` in mm, from the features and not from the stored box."""
    feats = {f["id"]: f["parameters"] for f in inspection["features"]}
    length, width = list(feats["base_sketch"]["dimensions"].values())[:2]
    return [length, width, feats["base_pad"]["length_mm"]]


def saved_sizes(content: bytes) -> list[float]:
    """The sizes inside a downloaded revision file."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return sizes(json.loads(archive.read("part.json")))


class PartMock(MockAdapter):
    """``refuse`` names a parameter value (mm) at which ``modify_parameter`` fails."""

    def __init__(self, folder: Path) -> None:
        super().__init__(export_formats=["FCStd"])
        self.folder = folder
        self.refuse: float | None = None
        self.modify_effect = self._modify

    @staticmethod
    def _measure(part: dict[str, Any]) -> dict[str, Any]:
        x, y, z = sizes(part)
        part["body"].update(
            volume_mm3=x * y * z,
            bounding_box_mm={"min": [0, 0, 0], "max": [x, y, z], "size": [x, y, z]},
        )
        return part

    def _modify(self, source: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
        value = params["value"]["value"]
        if self.refuse is not None and abs(value - self.refuse) < 1e-9:
            raise CADError(
                ErrorCode.GEOMETRY_VALIDATION_FAILED, "The geometry did not pass."
            )
        part = copy.deepcopy(source)
        feature = next(f for f in part["features"] if f["id"] == params["feature_id"])
        dims = feature["parameters"].get("dimensions", {})
        if params["parameter"] in dims:
            dims[params["parameter"]] = value
        else:
            assert params["parameter"] == "length", params
            feature["parameters"]["length_mm"] = value
        return self._measure(part)

    def execute_operation(
        self, operation: OperationRequest
    ) -> ResultEnvelope[dict[str, Any]]:
        result = super().execute_operation(operation)
        name, params = operation.target_name, operation.params
        if not result.ok or name is None or name in self.inspections:
            return result
        if operation.operation == "create_sketch":
            dims = {
                c["name"]: float(c["value"]["value"])
                for c in params["constraints"]
                if c.get("name")
            }
            self.inspections[name] = {
                "body": {"id": "Body", "tip": "", "solid_count": 1, "holes": []},
                "features": [
                    _feature(params["sketch_id"], "sketch", [], dimensions=dims)
                ],
            }
        elif operation.operation == "add_pad" and operation.source is not None:
            part = copy.deepcopy(self.inspections[operation.source.name])
            part["features"].append(
                _feature(
                    params["feature_id"],
                    "pad",
                    [params["sketch_id"]],
                    length_mm=float(params["length"]["value"]),
                )
            )
            self.inspections[name] = self._measure(part)
        elif operation.operation == "add_hole" and operation.source is not None:
            part = copy.deepcopy(self.inspections[operation.source.name])
            diameter, depth = float(params["diameter"]["value"]), sizes(part)[2]
            sketch = f"{params['feature_id']}_sketch"
            part["features"] += [
                _feature(sketch, "sketch", [], dimensions={"diameter": diameter}),
                _feature(params["feature_id"], "pocket", [sketch], length_mm=depth),
            ]
            part["body"]["holes"] = [
                {
                    "diameter_mm": diameter,
                    "center_mm": [p["x"]["value"], p["y"]["value"], 0.0],
                    "axis": [0, 0, 1],
                    "depth_mm": depth,
                }
                for p in params["positions"]
            ]
            self.inspections[name] = part
        return result

    def import_document(self, name: str, file: Path) -> ResultEnvelope[dict[str, Any]]:
        result = super().import_document(name, file)
        if result.ok:
            with zipfile.ZipFile(file) as archive:
                self.inspections[name] = json.loads(archive.read("part.json"))
        return result

    def export_document(self, request: ExportRequest) -> ResultEnvelope[dict[str, Any]]:
        name = request.document.name
        if name not in self.inspections or request.target_format != "FCStd":
            return super().export_document(request)
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{name}.FCStd"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Document.xml", "<Document/>")
            archive.writestr("part.json", json.dumps(self.inspections[name]))
        return ResultEnvelope.ok_result(
            {
                "format": "FCStd",
                "file": path.as_posix(),
                "size_bytes": path.stat().st_size,
            }
        )
