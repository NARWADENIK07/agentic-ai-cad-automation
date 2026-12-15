"""Read a GLB written by the runtime (F17) without any 3D library: used by the preview tests."""

from __future__ import annotations

import importlib.util
import json
import struct
from pathlib import Path
from typing import Any

RUNTIME = (
    Path(__file__).resolve().parents[2]
    / "cad_engine"
    / "runtime"
    / "freecad_runtime.py"
)


def load_runtime() -> Any:
    """The runtime module (pure Python at import; FreeCAD is imported only inside ``run``)."""
    spec = importlib.util.spec_from_file_location("freecad_runtime_under_test", RUNTIME)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_glb(data: bytes) -> dict[str, Any]:
    """Parse the container, check lengths, return ``document``, ``positions`` (list of xyz) and ``normals``."""
    magic, version, total = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF" and version == 2 and total == len(data)
    json_len, json_kind = struct.unpack_from("<I4s", data, 12)
    assert json_kind == b"JSON" and json_len % 4 == 0
    document = json.loads(data[20 : 20 + json_len])
    offset = 20 + json_len
    bin_len, bin_kind = struct.unpack_from("<I4s", data, offset)
    assert bin_kind == b"BIN\x00" and offset + 8 + bin_len == len(data)
    blob = data[offset + 8 :]
    out: dict[str, Any] = {"document": document}
    for name, accessor_index in (("positions", 0), ("normals", 1)):
        accessor = document["accessors"][accessor_index]
        view = document["bufferViews"][accessor["bufferView"]]
        values = struct.unpack_from(
            f"<{accessor['count'] * 3}f", blob, view["byteOffset"]
        )
        out[name] = [values[i : i + 3] for i in range(0, len(values), 3)]
    return out


def vertex_bounds(
    positions: list[tuple[float, float, float]],
) -> tuple[list[float], list[float]]:
    return [min(p[a] for p in positions) for a in range(3)], [
        max(p[a] for p in positions) for a in range(3)
    ]
