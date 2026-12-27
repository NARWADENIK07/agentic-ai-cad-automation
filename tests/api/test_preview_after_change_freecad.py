"""CH-8-NO-PREVIEW on real FreeCAD: the preview after a change is the changed solid."""

from __future__ import annotations

import math

import pytest
from changes_chat import PLATE, SENTENCE
from test_change_without_effect_freecad import world  # noqa: F401 - the fixture
from test_preview_after_change import TWELVE, mesh, shown_size

pytestmark = pytest.mark.freecad


def test_the_plate_is_shown_12_mm_thick_with_open_holes(world):  # noqa: F811
    chat, _ = world
    first = chat.approve(chat.say(PLATE))
    assert shown_size(chat, first) == pytest.approx([120, 80, 10], abs=0.01)
    done = chat.approve(chat.say(TWELVE))
    assert done["error"] is None
    assert shown_size(chat, done) == pytest.approx([120, 80, 12], abs=0.01)
    points = mesh(chat, done)["positions"]
    for x, y in ((10, 10), (110, 10), (10, 70), (110, 70)):
        rim = {
            round(p[2], 2)
            for p in points
            if math.dist(p[:2], (x, y)) == pytest.approx(4, abs=0.02)
        }
        assert {0.0, 12.0} <= rim, f"hole at {x}, {y} has its rim at {rim}"
    assert shown_size(chat, first) == pytest.approx([120, 80, 10], abs=0.01)


def test_the_box_is_shown_with_its_three_new_sizes(world):  # noqa: F811
    chat, _ = world
    chat.make()
    done = chat.approve(chat.say(SENTENCE))
    assert done["error"] is None
    assert shown_size(chat, done) == pytest.approx([120, 80, 40], abs=0.01)
