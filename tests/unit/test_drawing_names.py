"""F33 Step 3.6: naming guard (D-S7). Every TechDraw view object is named ``view_<id>``.

No FreeCAD: the guard runs in ``validate_params`` before any process. A launcher that fails the test
if it is ever called proves that no process starts for a refused name.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cad_engine.executor.primitives import PrimitiveExecutor, validate_params
from common.errors import CADError
from engineering.drawing_engine.models import VIEW_ID_PATTERN

OBJECT_PATTERN = r"^view_[a-z][a-z0-9_]{0,31}$"


def _m(value: float) -> dict[str, object]:
    return {"value": value, "unit": "mm"}


def _add_view(view_id: str) -> dict[str, object]:
    return {
        "view_id": view_id,
        "direction": "front",
        "show_hidden": False,
        "position": {"x": _m(100), "y": _m(100)},
    }


ACCEPTED = ["front", "top", "a", "iso_view_2", "x" * 32]
REFUSED = ["detA", "dA", "View", "1view", "view-x", "x y", "", "x" * 33, "_lead"]


@pytest.mark.parametrize("view_id", ACCEPTED)
def test_accepted_ids_give_a_matching_object_name(view_id: str) -> None:
    validate_params("add_view", _add_view(view_id))
    assert re.fullmatch(OBJECT_PATTERN, f"view_{view_id}")


@pytest.mark.parametrize("view_id", REFUSED)
def test_refused_ids_fail_with_the_bad_object_name_reason(view_id: str) -> None:
    with pytest.raises(CADError) as info:
        validate_params("add_view", _add_view(view_id))
    assert info.value.code.value == "INVALID_PARAMETERS"
    problems = info.value.details["problems"]
    assert problems == [{"parameter": "view_id", "reason": "bad_object_name"}]


def test_the_engine_pattern_is_the_documented_object_pattern() -> None:
    # The id rule and the object rule are one constant, not two.
    assert VIEW_ID_PATTERN == r"^[a-z][a-z0-9_]{0,31}$"
    for view_id in ACCEPTED:
        assert re.fullmatch(VIEW_ID_PATTERN, view_id)
        assert re.fullmatch(OBJECT_PATTERN, f"view_{view_id}")


class _NoProcess:
    """A launcher that fails the test if asked to start anything."""

    calls = 0

    def launch(self, *args, **kwargs):  # noqa: ANN002, ANN003
        self.calls += 1
        raise AssertionError("a FreeCAD process must not start for a refused name")


def test_execute_refuses_a_bad_name_before_any_process(tmp_path: Path) -> None:
    fake_cmd = tmp_path / "freecad"
    fake_cmd.write_text("", encoding="utf-8")
    launcher = _NoProcess()
    executor = PrimitiveExecutor(
        tmp_path / "ws", freecad_cmd=fake_cmd, launcher=launcher
    )
    result = executor.execute("add_view", _add_view("detA"))
    assert not result.ok
    assert result.error.code.value == "INVALID_PARAMETERS"
    assert result.error.details["problems"][0]["reason"] == "bad_object_name"
    assert launcher.calls == 0
