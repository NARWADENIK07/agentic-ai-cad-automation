"""A thin driver for the FreeCAD adapter (F31 examples). Public interface only: ``cad_adapters`` and its operations.

Used by the examples that work on documents directly (bracket, assembly, drawing round trip). Every document lives under
``workspace``; nothing outside it is touched. Lengths are millimetres.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cad_adapters.base.models import AdapterConfig, DocumentRef, OperationRequest
from cad_adapters.freecad import FreeCADAdapter
from examples.common import ExampleError


def mm(v: float) -> dict[str, Any]:
    return {"value": v, "unit": "mm"}


def deg(v: float) -> dict[str, Any]:
    return {"value": v, "unit": "deg"}


class Bench:
    """One connected FreeCAD adapter working in ``workspace``."""

    def __init__(self, workspace: Path, timeout_seconds: float = 180.0) -> None:
        workspace.mkdir(parents=True, exist_ok=True)
        self.workspace = workspace.resolve()
        self.adapter = FreeCADAdapter()
        connected = self.adapter.connect(
            AdapterConfig(
                workspace_root=str(self.workspace), timeout_seconds=timeout_seconds
            )
        )
        if not connected.ok:
            raise ExampleError(
                f"FreeCAD is not available: {connected.error.code.value if connected.error else 'unknown'}"
            )
        self.n = 0

    def op(
        self,
        operation: str,
        params: dict[str, Any],
        source: str | None = None,
        target: str | None = None,
    ) -> Any:
        """Run one registered operation; return its result object. Raises ``ExampleError`` on failure."""
        result = self.adapter.execute_operation(
            OperationRequest(
                operation=operation,
                params=params,
                target_name=target,
                source=DocumentRef(name=source) if source else None,
            )
        )
        if not result.ok:
            code = result.error.code.value if result.error else "unknown"
            raise ExampleError(f"{operation}: {code}")
        return result

    def step(
        self, operation: str, params: dict[str, Any], source: str | None, prefix: str
    ) -> str:
        """Run an operation into a new numbered document ``<prefix>_<n>``; return its name (the source is never modified)."""
        self.n += 1
        name = f"{prefix}_{self.n}"
        self.op(operation, params, source, name)
        return name

    def inspect(self, document: str) -> dict[str, Any]:
        return self.op("inspect_document", {}, document).data  # type: ignore[no-any-return]


def rectangle(
    sketch_id: str, x: float, y: float, w: float, h: float, plane_offset: float = 0.0
) -> dict[str, Any]:
    ref = lambda part: {"geometry": 0, "part": part}  # noqa: E731
    return {
        "sketch_id": sketch_id,
        "plane": "XY",
        "plane_offset": mm(plane_offset),
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(x), "y": mm(y)},
                "width": mm(w),
                "height": mm(h),
            }
        ],
        "constraints": [
            {"type": "fix", "a": ref("sw")},
            {
                "type": "distance",
                "name": f"{sketch_id}_length",
                "value": mm(w),
                "a": ref("bottom"),
            },
            {
                "type": "distance",
                "name": f"{sketch_id}_width",
                "value": mm(h),
                "a": ref("left"),
            },
        ],
    }
