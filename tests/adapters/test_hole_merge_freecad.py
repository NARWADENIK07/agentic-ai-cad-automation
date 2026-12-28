"""CH-2 (D-089), real FreeCAD: holes drilled through a part with a gap, and the drawing of such a part.

Part: 60 x 40 x 25 mm, open between z = 5 and z = 15 (flanges of 5 and 10 mm, joined by a 5 mm wall at x = 0).
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import pytest

from cad_adapters.base import AdapterConfig
from cad_adapters.freecad.adapter import FreeCADAdapter
from cad_engine.executor.primitives import PrimitiveExecutor
from common.errors import ErrorCode
from engineering.drawing_engine.build import build_drawing
from engineering.drawing_engine.spec import DrawingSpec
from scripts.flagship_drawing import FIELDS
from tests.adapters.test_features_freecad import (  # noqa: F401
    ex,
    inspect,
    mm,
    ref,
    run,
    workspace,
)

pytestmark = pytest.mark.freecad
VOLUME = 60 * 40 * 25 - 55 * 40 * 10


def _rect(sketch: str, x, y, w, h, plane="XY") -> dict:
    return {
        "sketch_id": sketch,
        "plane": plane,
        "geometry": [
            {
                "type": "rectangle",
                "origin": {"x": mm(x), "y": mm(y)},
                "width": mm(w),
                "height": mm(h),
            }
        ],
        "constraints": [
            {"type": "fix", "a": ref(0, "sw")},
            {"type": "distance", "name": f"{sketch}_w", "value": mm(w), "a": ref(0, "bottom")},
            {"type": "distance", "name": f"{sketch}_h", "value": mm(h), "a": ref(0, "left")},
        ],
    }  # fmt: skip


@pytest.fixture
def flanges(ex) -> str:  # noqa: F811
    run(ex, "create_sketch", _rect("s1", 0, 0, 60, 40), None, "a1")
    pad = {"feature_id": "block", "sketch_id": "s1", "length": mm(25)}
    run(ex, "add_pad", pad, "a1", "a2")
    run(ex, "create_sketch", _rect("s2", 5, 5, 60, 10, "XZ"), "a2", "a3")
    gap = {"feature_id": "gap", "sketch_id": "s2", "through_all": True}
    out = run(ex, "add_pocket", gap, "a3", "flanges")
    assert out.data["geometry"]["volume_mm3"] == pytest.approx(VOLUME, rel=1e-6)
    return "flanges"


def _drill(fid, at, diameter=6, face="top", depth=None) -> dict:
    size = {"through_all": True} if depth is None else {"depth": mm(depth)}
    return {
        "feature_id": fid,
        "placement": {"face": face},
        "diameter": mm(diameter),
        "positions": [{"x": mm(x), "y": mm(y)} for x, y in at],
        **size,
    }


def _bores(ex, name) -> list[tuple]:  # noqa: F811
    return [
        (h["diameter_mm"], *(round(c, 3) for c in h["center_mm"]), h["depth_mm"])
        for h in inspect(ex, name)["body"]["holes"]
    ]


def test_one_hole_through_two_flanges_is_accepted_as_two_bores(ex, flanges) -> None:  # noqa: F811
    out = run(ex, "add_hole", _drill("h", [(20, 20), (45, 20)]), flanges, "drilled")
    check = next(c for c in out.data["validation"]["checks"] if c["id"] == "hole_count")
    assert (check["expected"], check["measured"], check["status"]) == (2, 2, "pass")
    want = VOLUME - 2 * math.pi * 9 * 15
    assert out.data["geometry"]["volume_mm3"] == pytest.approx(want, rel=1e-6)
    assert _bores(ex, "drilled") == [
        (6, 20, 20, 0, 5), (6, 45, 20, 0, 5), (6, 20, 20, 15, 10), (6, 45, 20, 15, 10),
    ]  # fmt: skip


def test_a_second_bore_on_the_axis_of_the_first_is_accepted(ex, flanges) -> None:  # noqa: F811
    """Refused until CH-2: the total stayed at one hole."""
    run(ex, "add_hole", _drill("up", [(30, 20)], depth=10), flanges, "one")
    low = _drill("low", [(30, 20)], face="bottom", depth=5)
    out = run(ex, "add_hole", low, "one", "two")
    assert out.data["placed"][0]["measured"]["center_mm"] == pytest.approx([30, 20, 0])
    assert _bores(ex, "two") == [(6, 30, 20, 0, 5), (6, 30, 20, 15, 10)]


def test_a_wide_hole_across_an_older_one_is_still_accepted(ex) -> None:  # noqa: F811
    """The older bore along X is cut in two pieces; they are not new holes somewhere else."""
    run(ex, "create_sketch", _rect("s1", 0, 0, 60, 40), None, "a1")
    pad = {"feature_id": "block", "sketch_id": "s1", "length": mm(25)}
    run(ex, "add_pad", pad, "a1", "block")
    side = _drill("side", [(20, 12)], diameter=4)
    side.update(placement={"plane": "YZ"}, reversed=True)
    run(ex, "add_hole", side, "block", "s")
    run(ex, "add_hole", _drill("wide", [(30, 20)], diameter=12), "s", "crossed")
    bores = _bores(ex, "crossed")
    assert sorted(b[0] for b in bores) == [4, 4, 12]


def test_drilling_a_hole_that_is_already_there_is_refused(ex, flanges) -> None:  # noqa: F811
    run(ex, "add_hole", _drill("h", [(30, 20)]), flanges, "one")
    out = ex.execute(
        "add_hole", _drill("again", [(30, 20)]), document_name="b", source_document="one"
    )  # fmt: skip
    assert not out.ok
    assert out.error.code in (ErrorCode.GEOMETRY_VALIDATION_FAILED, ErrorCode.EXECUTION_FAILED)  # fmt: skip


def test_a_wide_hole_over_an_older_one_is_still_refused(ex, flanges) -> None:  # noqa: F811
    """The older hole would be gone. Refused before CH-2 too."""
    run(ex, "add_hole", _drill("h", [(30, 20)]), flanges, "one")
    wide = _drill("wide", [(30, 20)], diameter=12)
    out = ex.execute("add_hole", wide, document_name="b", source_document="one")
    assert not out.ok and out.error.code == ErrorCode.GEOMETRY_VALIDATION_FAILED


@pytest.mark.parametrize("blind", [False, True])
def test_the_drawing_shows_one_callout_and_one_mark_per_circle(
    ex,  # noqa: F811
    flanges,
    blind,
) -> None:
    """``blind``: bores from both sides that do not meet, so the lower one is hidden from above."""
    if blind:
        run(ex, "add_hole", _drill("up", [(30, 20)], depth=4), flanges, "one")
        low = _drill("low", [(30, 20)], face="bottom", depth=3)
        run(ex, "add_hole", low, "one", "part")
        skip = "hole_0"
    else:
        run(ex, "add_hole", _drill("h", [(30, 20)]), flanges, "part")
        skip = "hole_1"
    source = ex.workspace_root / "documents" / "part.FCStd"
    folder = ex.workspace_root / "drawing"
    folder.mkdir()
    cad = FreeCADAdapter(executor=PrimitiveExecutor(folder, timeout_seconds=60))
    assert cad.connect(AdapterConfig(workspace_root=str(folder))).ok
    top = {"id": "top", "kind": "orthographic", "direction": "top", "show_hidden": False}  # fmt: skip
    spec = DrawingSpec.model_validate(
        {
            "drawing_spec_version": "1",
            "source_document": "plate",
            "source_revision_id": "rev_sample",
            "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "standard": "ISO",
            "projection": "first_angle",
            "sheet": "A3",
            "scale": 1.0,
            "views": [top],
            "title_block": FIELDS,
        }
    )
    out = build_drawing(spec, cad, source)
    assert out.validation["status"] == "pass"
    checks = {c["id"]: c for c in out.validation["checks"]}
    assert checks["view_top_center_marks"]["measured"]["marks"] == 1
    assert checks["callout_count_hole_group_0_d"]["measured"] == 1
    assert skip in {s["id"] for s in out.report["skipped"]}
    assert Path(str(out.preview_file)).is_file()
