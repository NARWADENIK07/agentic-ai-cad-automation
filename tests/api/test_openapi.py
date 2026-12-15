"""F12: the committed OpenAPI file is current, and routes only reach data through services."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_committed_openapi_is_current():
    sys.path.insert(0, str(ROOT / "scripts"))
    import export_openapi

    assert (ROOT / "docs" / "openapi.json").read_text(
        encoding="utf-8"
    ) == export_openapi.render(), "run: python scripts/export_openapi.py"


def test_openapi_lists_v1_and_legacy_routes():
    paths = json.loads((ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))[
        "paths"
    ]
    assert "/api/v1/projects/{project_id}/requests/{request_id}/approve" in paths
    assert "/models" in paths and "/documents/inspect" in paths


def test_no_route_module_touches_the_database_or_repositories():
    forbidden = ("sqlalchemy", "backend.app.database", "backend.app.repositories")
    for file in (ROOT / "backend" / "app" / "api" / "v1").glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            for name in names:
                assert not name.startswith(forbidden), f"{file.name} imports {name}"
