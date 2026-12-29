"""F37: the runtime package keeps what the single file promised (no FreeCAD needed)."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from automation_engine.macro_export import runtime_extract
from cad_engine.executor.primitives import PrimitiveExecutor
from cad_engine.executor.process import LaunchResult, cad_process_environment
from cad_engine.executor.protocol import RUNTIME_PATH_ENV_VAR
from cad_engine.executor.runtime_files import (
    RUNTIME_SCRIPT,
    runtime_digest,
    runtime_files,
)
from cad_engine.runtime import freecad_runtime

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = [p for p in runtime_files() if p != RUNTIME_SCRIPT]
MODULES = [p for p in PACKAGE if p.name != "__init__.py"]
FREECAD = {"FreeCAD", "Part", "Sketcher", "PartDesign", "TechDraw", "Assembly", "Mesh"}
FREECAD |= {"MeshPart", "Import", "PySide6", "JointObject", "UtilsAssembly"}
FORBIDDEN = {"exec", "eval", "compile", "__import__"}


def _names(node: ast.stmt) -> list[str]:
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    return []


@pytest.mark.parametrize("path", runtime_files(), ids=lambda p: p.stem)
def test_only_freecad_and_the_standard_library(path: Path) -> None:
    """Syntax of Python 3.11, the oldest that a supported FreeCAD brings; nothing of the app; no text run as code."""
    tree = ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 11))
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [node.module or ""]
        for name in names:
            root = name.split(".")[0]
            assert root in FREECAD or root in sys.stdlib_module_names, name
            assert root not in {"subprocess", "ctypes", "runpy", "pickle"}, name
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in FORBIDDEN


def test_every_module_is_listed_and_needs_only_the_ones_before_it() -> None:
    order = list(sys.modules["cad_runtime"].MODULES)
    assert sorted(order) == sorted(p.stem for p in MODULES)
    for path in MODULES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                needed = [node.module] if node.module else [a.name for a in node.names]
                for name in needed:
                    assert order.index(name) < order.index(path.stem), path.stem


def test_top_level_names_are_unique_and_the_entry_script_gives_them_out() -> None:
    names = [
        name
        for path in MODULES
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        for name in _names(node)
    ]
    assert len(names) == len(set(names))
    assert [n for n in names if not hasattr(freecad_runtime, n)] == []


def test_the_app_never_imports_the_package() -> None:
    folders = ("agent_core", "automation_engine", "backend", "cad_adapters")
    folders += ("cad_bridge", "cad_engine", "cad_ir", "common", "engineering")
    folders += ("mcp_server", "scripts")
    for path in [p for f in folders for p in (ROOT / f).rglob("*.py")]:
        if path in PACKAGE or path == RUNTIME_SCRIPT:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            found = []
            if isinstance(node, ast.Import):
                found = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                found = [node.module or "", *(a.name for a in node.names)]
            for name in found:
                parts = set(name.split("."))
                assert not {"cad_runtime", "freecad_runtime"} & parts, path


def test_loading_leaves_no_folder_on_the_path() -> None:
    assert str(RUNTIME_SCRIPT.parent) not in sys.path


def test_the_folder_variable_is_set_by_the_app_and_not_inherited() -> None:
    kept = cad_process_environment({RUNTIME_PATH_ENV_VAR: "/somewhere", "PATH": "/bin"})
    assert kept == {"PATH": "/bin"}


def test_the_entry_script_takes_the_package_from_the_folder_it_is_given(
    tmp_path,
) -> None:
    """A copy of the script alone finds the package through the variable; without a request it runs nothing."""
    alone = tmp_path / RUNTIME_SCRIPT.name
    alone.write_bytes(RUNTIME_SCRIPT.read_bytes())
    code = (
        "import runpy, sys; print(len(runpy.run_path(sys.argv[1])['MODEL_HANDLERS']))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(alone)],
        env={RUNTIME_PATH_ENV_VAR: str(RUNTIME_SCRIPT.parent)},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.stdout.strip() == str(len(freecad_runtime.MODEL_HANDLERS)), done.stderr


@pytest.fixture
def decoy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with another ``cad_runtime``, named by the environment of this process."""
    folder = tmp_path / "decoy"
    (folder / "cad_runtime").mkdir(parents=True)
    (folder / "cad_runtime" / "__init__.py").write_text("raise SystemExit('DECOY')\n")
    monkeypatch.setenv(RUNTIME_PATH_ENV_VAR, str(folder))
    return folder


def test_a_folder_in_the_environment_is_ignored_when_the_app_starts_freecad(
    decoy, tmp_path
) -> None:
    """Whatever the server's environment says, FreeCAD gets the app's own folder (D-087)."""
    seen: list[dict[str, str]] = []

    class Spy:
        def launch(self, command, *, env, cwd, timeout_seconds):
            seen.append(dict(env))
            return LaunchResult(1, "", "", False, 0.0)

    command = tmp_path / "freecadcmd"
    command.write_text("")
    PrimitiveExecutor(tmp_path / "ws", command, launcher=Spy()).probe_runtime()
    assert os.environ[RUNTIME_PATH_ENV_VAR] == str(decoy)
    assert [e[RUNTIME_PATH_ENV_VAR] for e in seen] == [str(RUNTIME_SCRIPT.parent)]
    assert not any(str(decoy) in value for value in seen[0].values())


def test_a_folder_in_the_environment_is_ignored_by_the_add_on(decoy) -> None:
    """The live window loads its own copy. Without the add-on's rule the decoy would be loaded (second run)."""
    source = ROOT / "freecad_addon/CADStudioLive/cadstudio_live/start.py"
    code = (
        "import ast, hashlib, importlib.util, os, sys\n"
        "tree = ast.parse(open(sys.argv[1], encoding='utf-8').read())\n"
        "load = [n for n in tree.body if getattr(n, 'name', '') == 'load_runtime']\n"
        "RUNTIME_FILE = sys.argv[2]\n"
        "if sys.argv[3] == 'keep': load[0].body = [n for n in load[0].body if not isinstance(n, ast.For) "
        "or 'environ' not in ast.unparse(n)]\n"
        "exec(compile(ast.Module(load, []), 'start', 'exec'))\n"
        "module, digest = load_runtime()\n"
        "print(module._op_add_pad.__code__.co_filename, digest)\n"
    )
    out = [
        subprocess.run(
            [sys.executable, "-c", code, str(source), str(RUNTIME_SCRIPT), mode],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        for mode in ("drop", "keep")
    ]
    sketch = RUNTIME_SCRIPT.parent / "cad_runtime" / "sketch.py"
    assert out[0].stdout.split() == [str(sketch), runtime_digest()], out[0].stderr
    assert "DECOY" in out[1].stderr


def _addon_digest(folder: Path) -> str:
    """The digest as the add-on computes it: its own function, without the import of FreeCAD's modules."""
    source = ROOT / "freecad_addon/CADStudioLive/cadstudio_live/start.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    (load,) = [n for n in tree.body if getattr(n, "name", "") == "load_runtime"]
    space = {"os": os, "hashlib": hashlib, "importlib": importlib}
    space["RUNTIME_FILE"] = str(folder / RUNTIME_SCRIPT.name)
    exec(compile(ast.Module([load], []), "start", "exec"), space)  # our own source
    module, digest = space["load_runtime"]()
    assert "add_pad" in module.MODEL_HANDLERS
    return digest


def test_the_add_on_and_the_app_compute_the_same_digest(tmp_path) -> None:
    from tests.unit.test_install_freecad_addon import script

    installed = script.install(tmp_path / "Mod") / "cadstudio_live"
    assert _addon_digest(installed) == runtime_digest()
    assert _addon_digest(RUNTIME_SCRIPT.parent) == runtime_digest()
    changed = installed / "cad_runtime" / "sketch.py"
    changed.write_bytes(changed.read_bytes() + b"\n")
    assert runtime_digest(installed / RUNTIME_SCRIPT.name) != runtime_digest()


def test_a_macro_is_one_file_without_the_package() -> None:
    code, digest = runtime_extract(["create_box", "create_sketch", "add_hole"])
    assert digest == runtime_digest()
    assert "cad_runtime" not in code and not re.search(r"^\s*from \.", code, re.M)
    defined = {n for node in ast.parse(code).body for n in _names(node)}
    used = {n.id for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Name)}
    package = {
        n
        for p in MODULES
        for node in ast.parse(p.read_text(encoding="utf-8")).body
        for n in _names(node)
    }
    assert (used & package) <= defined


def test_only_one_place_asks_freecad_for_the_exact_box() -> None:
    """FreeCAD raises for a shape without points; ``_exact_box`` guards against it, so nothing may go around it."""
    root = Path(__file__).resolve().parents[2]
    folders = ("cad_engine", "cad_adapters", "backend", "engineering", "agent_core")
    found = [
        path.name
        for folder in folders
        for path in sorted((root / folder).rglob("*.py"))
        for _ in range(path.read_text(encoding="utf-8").count("optimalBoundingBox("))
    ]
    assert found == ["validation.py"]
