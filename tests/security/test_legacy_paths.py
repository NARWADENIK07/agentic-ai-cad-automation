"""F30-04: the legacy document manager (local mode only) opens any ``.FCStd`` path it is given. It must stay inside the
output folder. A spy stands in for the executor, so no FreeCAD starts.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

import cad_engine.document_manager.manager as manager_module
from cad_engine.document_manager.manager import DocumentManager


class SpyExecutor:
    def __init__(self) -> None:
        self.calls = 0

    def run_macro(self, macro, arguments=None):  # noqa: ANN001, ANN201
        self.calls += 1
        return {"success": False, "stderr": "stopped by the test", "stdout": ""}


def make_fcstd(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Document.xml", "<Document/>")
    path.with_suffix(".STEP").write_text(
        "ISO-10303-21; step data"
    )  # the pad and pocket paths need the sibling STEP
    return path


def untouched(folder: Path, names: set[str]) -> bool:
    """No backup, staging or other new file next to a document that is not ours to touch."""
    return {p.name for p in folder.iterdir()} == names


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    out = tmp_path / "output"
    out.mkdir()
    monkeypatch.setattr(manager_module, "OUTPUT_DIR", out)
    spy = SpyExecutor()
    return DocumentManager(executor=spy), spy, out, tmp_path


class Op:
    """Just enough of a ``CreatePocketOperation`` / ``CreatePadOperation`` for the manager's own checks."""

    def __init__(self, name: str) -> None:
        self.operation = name
        self.parameters = type("P", (), {"model_dump": staticmethod(lambda: {})})()


POCKET, PAD = Op("create_pocket"), Op("append_pad")


def calls_for(manager: DocumentManager, method: str, path: Path) -> None:
    arguments = (
        (path,)
        if method == "inspect_document"
        else (path, POCKET if method == "apply_pocket" else PAD)
    )
    getattr(manager, method)(*arguments)


@pytest.mark.parametrize("method", ["inspect_document", "apply_pocket", "apply_pad"])
def test_a_document_outside_the_output_folder_is_refused_before_any_process(
    world, method: str
):
    manager, spy, out, tmp = world
    outside = make_fcstd(tmp / "elsewhere" / "secret.FCStd")
    with pytest.raises(Exception) as caught:  # noqa: PT011 - the legacy code raises ValueError or its own error type
        calls_for(manager, method, outside)
    assert spy.calls == 0, (
        f"{method}: a process was started for a file outside the output folder ({caught.value!r})"
    )
    assert untouched(outside.parent, {"secret.FCStd", "secret.STEP"}), (
        "files were created next to a document outside the output folder"
    )


@pytest.mark.parametrize("method", ["inspect_document", "apply_pocket", "apply_pad"])
def test_a_path_that_climbs_out_or_is_a_link_is_refused(world, method: str):
    manager, spy, out, tmp = world
    outside = make_fcstd(tmp / "elsewhere" / "secret.FCStd")
    (out / "link.FCStd").symlink_to(outside)
    for candidate in (out / ".." / "elsewhere" / "secret.FCStd", out / "link.FCStd"):
        with pytest.raises(Exception):  # noqa: B017, PT011
            calls_for(manager, method, candidate)
    assert spy.calls == 0


@pytest.mark.parametrize("method", ["inspect_document", "apply_pocket", "apply_pad"])
def test_a_document_inside_the_output_folder_still_reaches_the_executor(
    world, method: str
):
    manager, spy, out, tmp = world
    inside = make_fcstd(out / "plate.FCStd")
    with pytest.raises(Exception):  # noqa: B017, PT011 - the spy reports failure, which the manager raises
        calls_for(manager, method, inside)
    assert spy.calls == 1
