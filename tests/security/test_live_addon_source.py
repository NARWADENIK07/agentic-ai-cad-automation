"""F57: the FreeCAD add-on imports only the standard library, FreeCAD and Qt, and cannot run text as code."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ADDON = ROOT / "freecad_addon"
FILES = sorted(ADDON.rglob("*.py"))
ALLOWED = set(sys.stdlib_module_names) | {
    "FreeCAD",
    "FreeCADGui",
    "PySide6",
    "cadstudio_live",
}
FORBIDDEN_BUILTINS = {"exec", "eval", "compile", "__import__"}
FORBIDDEN_METHODS = {"system", "popen", "doCommand", "runCommand", "spawnl", "execv"}
FORBIDDEN_MODULES = {
    "subprocess",
    "ctypes",
    "pickle",
    "marshal",
    "code",
    "runpy",
    "builtins",
}


def test_the_add_on_is_found():
    assert {"session.py", "server.py", "drawer.py", "InitGui.py"} <= {
        f.name for f in FILES
    }


@pytest.mark.parametrize("file", FILES, ids=lambda f: str(f.relative_to(ADDON)))
def test_imports_and_calls(file: Path):
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [(node.module or "").split(".")[0]]
        for name in names:
            assert name in ALLOWED and name not in FORBIDDEN_MODULES, name
        if isinstance(node, ast.Call):
            assert getattr(node.func, "id", "") not in FORBIDDEN_BUILTINS
            assert getattr(node.func, "attr", "") not in FORBIDDEN_METHODS


def test_only_the_loopback_address_is_used():
    text = (ADDON / "CADStudioLive/cadstudio_live/server.py").read_text()
    assert "SpecialAddress.LocalHost" in text and "Any" not in text
