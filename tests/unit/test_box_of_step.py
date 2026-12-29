"""F38-PLAIN-BOX, D-097: a drawing step reads the exact box of a shape once and forgets it. Without FreeCAD."""

from __future__ import annotations

import sys
from types import SimpleNamespace as NS
from typing import Any

import pytest

from cad_engine.runtime import freecad_runtime  # noqa: F401  (loads the package)

App = NS(Version=lambda: ["1", "1", "4"])
DOC = NS(Objects=[])


class Solid:
    """A stand-in: every wrapper of one ``body`` is the same shape, as in FreeCAD. Counts its exact boxes."""

    BoundBox = NS(isValid=lambda: True)

    def __init__(self, body: dict[str, Any]) -> None:
        self.body = body

    def isSame(self, other: Solid) -> bool:  # noqa: N802
        return self.body is other.body

    def optimalBoundingBox(self, *_: bool) -> tuple[str, int]:  # noqa: N802
        self.body["read"] = self.body.get("read", 0) + 1
        return self.body["name"], self.body["read"]


@pytest.fixture
def step(monkeypatch):
    """Runs ``work(box)`` as one step of the runtime; ``box`` is what a drawing step asks for the box of a shape."""
    views, modeling = (sys.modules[f"cad_runtime.{m}"] for m in ("drawing_views", "modeling"))  # fmt: skip

    def run(work):
        def handler(App, doc, params, ctx):
            return {"found": work(views._box_of_step)}

        monkeypatch.setitem(modeling.MODEL_HANDLERS, "export_drawing", handler)
        request = {"operation": "export_drawing", "document_path": "", "params": {}}
        return modeling._apply_modeling(App, DOC, request, {"warnings": []})["data"]["found"]  # fmt: skip

    return run


def test_one_step_reads_the_box_of_the_same_shape_once(step) -> None:
    body = {"name": "a"}
    assert step(lambda box: [box(Solid(body)) for _ in range(5)]) == [("a", 1)] * 5
    assert body["read"] == 1


def test_another_shape_gets_its_own_box(step) -> None:
    a, b = {"name": "a"}, {"name": "b"}
    found = step(lambda box: [box(Solid(x)) for x in (a, b, a, b)])
    assert found == [("a", 1), ("b", 1)] * 2


def test_the_next_step_reads_the_box_again(step) -> None:
    body = {"name": "a"}
    assert step(lambda box: box(Solid(body))) == ("a", 1)
    assert step(lambda box: box(Solid(body))) == ("a", 2)


def test_a_failed_step_leaves_no_box_behind(step) -> None:
    body = {"name": "a"}

    def fails(box):
        box(Solid(body))
        raise ValueError("on purpose")

    with pytest.raises(ValueError, match="on purpose"):
        step(fails)
    views, sections = (sys.modules[f"cad_runtime.{m}"] for m in ("drawing_views", "drawing_sections"))  # fmt: skip
    assert views._step_boxes == [] and sections._step_halves == []
    assert step(lambda box: box(Solid(body))) == ("a", 2)
