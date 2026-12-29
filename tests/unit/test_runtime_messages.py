"""No message of the FreeCAD runtime is cut off (the answer file takes 300 characters). No FreeCAD.

Every message is calculated with the longest name that the schemas allow and the largest lists.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from cad_engine.runtime import freecad_runtime as rt
from cad_engine.schemas.patterns import MAX_COPIES

LIMIT = 300
FIELD = r"%(?:\.\d)?[rsdgf]"
NAME = "n" * 64  # Ident: at most 64 characters
FOLDER = Path(rt.__file__).parent / "cad_runtime"
COPIES = list(range(1, MAX_COPIES))  # the original is not a copy


def longest(call: ast.Call) -> str | None:
    """The message of ``_Failure(code, "text" % values)`` with long values; None when it is built elsewhere."""
    message = call.args[1]
    if isinstance(message, ast.Constant):
        return message.value
    if not (isinstance(message, ast.BinOp) and isinstance(message.left, ast.Constant)):
        return None
    right = message.right
    values = right.elts if isinstance(right, ast.Tuple) else [right]
    fields = re.findall(FIELD, message.left.value)
    assert len(fields) == len(values), message.left.value
    filled = []
    for field, value in zip(fields, values):
        if isinstance(value, ast.Name) and value.id.isupper():
            filled.append(getattr(rt, value.id))
        else:
            filled.append({"%r": repr(NAME), "%s": NAME, "%d": "1000000", "%g": "-1.23457e-05", "%f": "-100000.123"}["%" + field[-1]])  # fmt: skip
    return re.sub(FIELD, "%s", message.left.value) % tuple(filled)


def test_every_message_fits_with_the_longest_name() -> None:
    texts = []
    for file in sorted(FOLDER.glob("*.py")):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_Failure":  # fmt: skip
                texts.append((f"{file.name}:{node.lineno}", longest(node)))
    assert len(texts) > 100
    too_long = {where: len(t) for where, t in texts if t is not None and len(t) > LIMIT}
    assert too_long == {}


@pytest.mark.parametrize("past_edge", [[], COPIES[:99]])
def test_the_text_about_copies_that_miss_the_part_fits(past_edge) -> None:
    outside = COPIES[len(past_edge) :]
    text = f"{NAME!r} is refused: {rt._misses_text(past_edge, outside)}."
    assert len(text) <= LIMIT
    assert f"and {len(outside) - 5} more" in text


def test_a_list_of_copies_says_when_there_are_more() -> None:
    assert rt._list_of([7]) == "copy 7"
    assert rt._list_of([2, 6]) == "copies 2, 6"
    assert rt._list_of(COPIES[:6]) == "copies 1, 2, 3, 4, 5, 6"
    assert rt._list_of(COPIES) == "copies 1, 2, 3, 4, 5 and 194 more"


def test_the_text_about_altered_sizes_fits_and_says_how_many() -> None:
    """Also with values that are lists: the features of a pattern."""
    before = {(NAME[:60] + str(i), NAME): 123456.789 for i in range(20)}
    before[(NAME, "features")] = [NAME] * 64
    after = {k: [] if k[1] == "features" else -0.0000123456 for k in before}
    with pytest.raises(rt._Failure) as info:
        rt._kept_checks(before, after, set())
    assert len(info.value.message) <= LIMIT
    assert info.value.message.endswith(" and 20 more.")
    assert len(info.value.details["altered"]) == 20
    with pytest.raises(rt._Failure) as info:
        rt._kept_checks({("a", "features"): ["x"]}, {("a", "features"): ["y"]}, set())
    assert info.value.message == "The change is refused: FreeCAD would also alter features of 'a'."  # fmt: skip
    with pytest.raises(rt._Failure) as info:
        rt._kept_checks({("a", "count"): 4}, {("a", "count"): 5}, set())
    assert info.value.message == "The change is refused: FreeCAD would also alter count of 'a' from 4 to 5."  # fmt: skip


def test_the_text_for_a_part_without_a_stored_rule_is_complete() -> None:
    feature = SimpleNamespace(Name=NAME, Base=(None, ["?Edge1"]))
    with pytest.raises(rt._Failure) as info:
        rt._choose_edges_again(None, None, feature, None, 0.01)
    assert len(info.value.message) <= LIMIT
    assert info.value.message == (
        f"The edges of '{NAME}' must be chosen again, but this part was rounded before the studio saved how. "
        "Nothing was saved. Go back to the revision before the rounding, change the size there, and round again."
    )
