"""The source of the FreeCAD runtime as one tree, for tests that check its code (F37)."""

from __future__ import annotations

import ast

from cad_engine.executor.runtime_files import runtime_files


def runtime_tree() -> ast.Module:
    """Every top-level statement of the entry script and the package."""
    body = [
        node
        for path in runtime_files()
        for node in ast.parse(path.read_text(encoding="utf-8")).body
    ]
    return ast.Module(body=body, type_ignores=[])
