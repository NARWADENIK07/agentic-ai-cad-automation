"""How long ``drawing-options`` takes on real FreeCAD for a part at the hole limit (D-059)."""

from __future__ import annotations

import time

import pytest
from api_support import Api

from cad_adapters.freecad.adapter import FreeCADAdapter
from tests.adapters.test_drawing_freecad import ex, workspace  # noqa: F401
from tests.adapters.test_drawing_hole_limit_freecad import _grid
from tests.adapters.test_hole_position_freecad import _solid

pytestmark = pytest.mark.freecad
LIMIT_SECONDS = (
    10.0  # the options may take 30 s (EXECUTION_TIMEOUT); this is well under
)


def test_the_options_of_a_part_with_thirty_two_holes_are_quick(ex) -> None:  # noqa: F811
    """The real route, with the FreeCAD start: far below the 30 s it may take."""
    assert len(_solid(ex, "part", _grid(8, 4))) == 32
    api = Api(ex.workspace_root / "api", default_adapter="freecad", max_upload_bytes=8 * 1024 * 1024)  # fmt: skip
    try:
        api.runtime.adapters.register("freecad", FreeCADAdapter)
        documents = f"/api/v1/projects/{api.project()}/documents"
        up = api.client.post(f"{documents}/plate/import?adapter_id=freecad", content=ex._document_path("part").read_bytes())  # fmt: skip
        assert up.status_code == 201, up.text
        began = time.monotonic()
        out = api.client.get(f"{documents}/plate/drawing-options")
        seconds = time.monotonic() - began
        assert out.status_code == 200, out.text
        part = out.json()["part"]
        assert (part["hole_count"], part["holes_dimensioned_max"]) == (32, 32)
        assert part["holes_truncated"] is None
        print(f"options for 32 holes: {seconds:.1f} s")
        assert seconds < LIMIT_SECONDS
    finally:
        api.runtime.close()
