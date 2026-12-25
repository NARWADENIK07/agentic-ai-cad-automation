"""F57: the install script copies the add-on with the app's own handlers and replaces nothing else."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from cad_engine.executor.primitives import RUNTIME_SCRIPT

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "install_freecad_addon", ROOT / "scripts" / "install_freecad_addon.py"
)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def test_install_and_update(tmp_path, capsys):
    mod = tmp_path / "Mod"
    (mod / "Other").mkdir(parents=True)
    assert script.main(["--mod-dir", str(mod)]) == 0
    addon = mod / "CADStudioLive"
    copied = addon / "cadstudio_live" / "freecad_runtime.py"
    assert copied.read_bytes() == RUNTIME_SCRIPT.read_bytes()
    assert (addon / "InitGui.py").is_file() and (addon / "package.xml").is_file()
    copied.write_text("old")
    (addon / "left_over.py").write_text("")
    script.main(["--mod-dir", str(mod)])
    assert copied.read_bytes() == RUNTIME_SCRIPT.read_bytes()
    assert sorted(p.name for p in mod.iterdir()) == ["CADStudioLive", "Other"]
    assert not (addon / "left_over.py").exists()


def test_a_folder_of_someone_else_is_left_alone(tmp_path):
    mine = tmp_path / "CADStudioLive" / "notes.txt"
    mine.parent.mkdir()
    mine.write_text("mine")
    with pytest.raises(SystemExit):
        script.install(tmp_path)
    assert mine.read_text() == "mine"
