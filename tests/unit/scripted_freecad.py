"""A program that stands in for ``freecadcmd`` (F37): the real entry script and the real batch loop, with a FreeCAD that
only keeps a list of the operations of a document. A real process, so a crash, a hang and a kill are real too.

``scripted(folder, {2: "crash"})`` writes the command; the numbers count the operations of one process from 0::

    fail | error | bad_report | crash | hang | hang_in_save | wait_fails | late_wait_fails | exit_3 | slow |
    very_slow

Every start, open, save and close is a line in ``<folder>/events.txt``.
"""

from __future__ import annotations

import json
import os
import runpy
import sys
import time
import types
import zipfile
from pathlib import Path

SLOW_SECONDS = 0.4
VERY_SLOW_SECONDS = 3.0


def scripted(folder: Path, script: dict[int, str] | None = None) -> Path:
    """The command to give to ``PrimitiveExecutor(freecad_cmd=...)``."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "script.json").write_text(json.dumps(script or {}))
    command = folder / "freecadcmd"
    command.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).resolve()}" "{folder}" "$@"\n'
    )
    command.chmod(0o755)
    return command


def events(folder: Path) -> list[str]:
    path = folder / "events.txt"
    return path.read_text().splitlines() if path.exists() else []


def content(document: Path) -> list[list]:
    """The operations in a saved document, each ``[name, params]``."""
    with zipfile.ZipFile(document) as archive:
        return json.loads(archive.read("model.json"))


def _main(folder: Path, entry: str) -> None:
    script = json.loads((folder / "script.json").read_text())
    state = {"calls": 0, "documents": {}, "waits_left": None}

    def log(text: str) -> None:
        with (folder / "events.txt").open("a") as handle:
            handle.write(text + "\n")

    class Document:
        def __init__(self, model: list) -> None:
            self.model, self.Objects, self.do = model, [], ""
            self.Name = f"Doc{len(state['documents'])}"
            state["documents"][self.Name] = self

        def saveAs(self, path: str) -> None:
            if self.do == "hang_in_save":
                Path(path).write_bytes(b"half a document")
                Path(path + ".a1b2").write_bytes(b"FreeCAD's own file while it saves")
                time.sleep(60)
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("model.json", json.dumps(self.model))
            log(f"save {Path(path).stem}")

    def open_document(path: str) -> Document:
        log(f"open {Path(path).stem}")
        return Document(content(Path(path)))

    def close_document(name: str) -> None:
        log("close")
        del state["documents"][name]

    app = types.ModuleType("FreeCAD")
    app.newDocument = lambda name: Document([])
    app.openDocument = open_document
    app.closeDocument = close_document
    app.getDocument = lambda name: state["documents"][name]
    app.Version = lambda: ["1", "1", "4"]
    sys.modules["FreeCAD"] = app

    class Pool:
        @staticmethod
        def globalInstance():
            return Pool

        @staticmethod
        def waitForDone(ms: int) -> bool:
            state["waits_left"] -= 1
            return state["waits_left"] >= 0

    core = types.ModuleType("PySide6.QtCore")
    core.QThreadPool = Pool
    sys.modules["PySide6"], sys.modules["PySide6.QtCore"] = types.ModuleType("PySide6"), core  # fmt: skip

    sys.path.insert(0, os.environ["CADSTUDIO_RUNTIME_PATH"])
    from cad_runtime import registry
    from cad_runtime.common import _Failure

    def handler(name: str):
        def run(App, doc, params, ctx):
            do = script.get(str(state["calls"]), "")
            state["calls"] += 1
            doc.do = do
            if do == "fail":
                raise _Failure("INVALID_OPERATION", "Refused.", {"reason": "scripted"})
            if do == "error":
                raise RuntimeError("something broke")
            if do == "crash":
                os._exit(139)
            if do == "hang":
                time.sleep(60)
            if do == "slow":
                time.sleep(SLOW_SECONDS)
            if do == "very_slow":
                time.sleep(VERY_SLOW_SECONDS)
            if do in ("wait_fails", "late_wait_fails"):
                # Before the document is saved, or only after it was saved.
                state["waits_left"] = 0 if do == "wait_fails" else 1
                doc.Objects.append(types.SimpleNamespace(TypeId="TechDraw::DrawViewDetail"))  # fmt: skip
            if do == "exit_3":
                import atexit

                atexit.register(os._exit, 3)
            doc.model.append([name, params])
            status = "fail" if do == "bad_report" else "pass"
            checks = [{"id": "scripted", "status": status}]
            return {
                "validation": {"status": status, "checks": checks},
                "geometry": {"operations": len(doc.model)},
            }

        return run

    for name in registry.MODEL_HANDLERS:
        registry.MODEL_HANDLERS[name] = handler(name)
    log("start")
    runpy.run_path(entry)


if __name__ == "__main__":
    _main(Path(sys.argv[1]), sys.argv[2])
