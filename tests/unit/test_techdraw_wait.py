"""The runtime opens and closes documents only through the helpers that wait for TechDraw (D-048 addendum 7)."""

from __future__ import annotations

import ast

from cad_engine.executor.primitives import RUNTIME_SCRIPT

HELPER = {"openDocument": "_open_document", "closeDocument": "_close_document"}


def test_every_open_and_close_goes_through_the_waiting_helpers() -> None:
    tree = ast.parse(RUNTIME_SCRIPT.read_text(encoding="utf-8"))
    found = []
    for fn in [n for n in tree.body if isinstance(n, ast.FunctionDef)]:
        for node in ast.walk(fn):
            if isinstance(node, ast.Attribute) and node.attr in HELPER:
                found.append((node.attr, fn.name))
    assert sorted(found) == sorted(HELPER.items())


def test_the_wait_is_limited_to_ten_seconds() -> None:
    tree = ast.parse(RUNTIME_SCRIPT.read_text(encoding="utf-8"))
    (value,) = [
        n.value.value
        for n in tree.body
        if isinstance(n, ast.Assign) and n.targets[0].id == "TECHDRAW_WAIT_MS"
    ]
    assert value == 10_000
