"""F01: common/ must not import FreeCAD, FastAPI or any database (CLAUDE.md rule 8)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

COMMON_DIR = Path(__file__).resolve().parents[2] / "common"
FORBIDDEN_ROOTS = {
    "FreeCAD",
    "freecad",
    "fastapi",
    "starlette",
    "sqlalchemy",
    "alembic",
    "sqlite3",
    "psycopg",
    "psycopg2",
    "asyncpg",
}


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


@pytest.mark.parametrize("path", sorted(COMMON_DIR.glob("*.py")), ids=lambda p: p.name)
def test_common_module_has_no_forbidden_imports(path: Path) -> None:
    assert not (_imported_roots(path) & FORBIDDEN_ROOTS), path.name
