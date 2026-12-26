"""A FreeCAD window without FreeCAD (F57): the real server and session of the add-on with a drawer that only counts.

Run as a program it serves on a real loopback socket until it is killed::

    python live_addon_fake.py <home> <runtime sha256> [seconds per step]

``FakeLauncher`` stands in for the headless FreeCAD process that inspects the saved copies.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ADDON_DIR = Path(__file__).resolve().parents[2] / "freecad_addon" / "CADStudioLive"
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))

from cadstudio_live.session import LiveSession, Refusal  # noqa: E402

PASS = {"status": "pass", "checks": [{"id": "fake", "status": "pass"}]}


class FakeDrawer:
    """Documents are lists of step names. ``edit`` and ``close`` play the person at the window."""

    def __init__(self, seconds: float = 0.0) -> None:
        self.seconds = seconds
        self.documents: dict[int, list[str]] = {}
        self.drawn: list[str] = []
        self.finished = 0
        self.fail_next: Exception | None = None
        self.shown = False
        self.titles: dict[int, str] = {}
        self.editing: set[int] = set()
        self.measured = ([120.0, 80.0, 12.0], 115200.0)
        self.front: int | None = None

    @staticmethod
    def version() -> str:
        return "1.1.fake"

    def new_document(self) -> int:
        handle = len(self.documents) + 1
        self.documents[handle] = []
        return handle

    def is_open(self, handle: int) -> bool:
        return handle in self.documents

    def snapshot(self, handle: int) -> list[str]:
        return list(self.documents[handle])

    def draw(self, handle, operation, params, tolerances, path):  # noqa: ANN001, ANN201
        time.sleep(self.seconds)
        if self.fail_next is not None:
            failure, self.fail_next = self.fail_next, None
            raise failure
        doc = self.documents[handle]
        doc.append(operation)
        self.drawn.append(operation)
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("model.json", json.dumps(doc))
        name = params.get("feature_id") or params.get("sketch_id")
        kind = "sketch" if operation == "create_sketch" else "solid"
        data = {"feature_id": name, "feature_type": kind, "validation": PASS}
        return data, [], len(doc)

    def show(self, handle, data) -> bool:  # noqa: ANN001
        return self.shown

    def finish(self, handle) -> None:  # noqa: ANN001
        self.finished += 1

    # ---- D-077: changes and saved versions
    def is_editing(self, handle: int) -> bool:
        return handle in self.editing

    def label(self, handle: int, title: str) -> None:
        self.titles[handle] = title

    def change(self, handle, params, tolerances) -> None:  # noqa: ANN001
        if self.fail_next is not None:
            failure, self.fail_next = self.fail_next, None
            raise failure
        self.documents[handle].append(
            f"{params['feature_id']}.{params['parameter']}={params['value']:g}"
        )

    def undo(self, handle: int, count: int) -> None:
        del self.documents[handle][-count:]

    def measure(self, handle: int):  # noqa: ANN201
        return self.measured

    def open(self, path: str, title: str) -> int:
        handle = self.new_document()
        self.documents[handle].append("opened")
        self.titles[handle] = title
        return handle

    def bring_to_front(self, handle: int) -> None:
        self.front = handle

    def edit(self, handle: int) -> None:
        self.documents[handle].append("by hand")

    def close(self, handle: int) -> None:
        del self.documents[handle]


class FakeLauncher:
    """Answers the C13 requests of the headless adapter from the zip that ``FakeDrawer`` wrote."""

    def launch(self, command, *, env, cwd, timeout_seconds):  # noqa: ANN001, ANN201
        from cad_engine.executor.process import LaunchResult

        request_file = Path(env["CADSTUDIO_REQUEST_FILE"])
        request = json.loads(request_file.read_text(encoding="utf-8"))
        if request["operation"] == "probe_runtime":
            modules = dict.fromkeys(
                ("part", "sketcher", "partdesign", "techdraw", "assembly"), True
            )
            data = {"freecad_version": "1.1.fake", "modules": modules}
        else:
            with zipfile.ZipFile(request["source_document_path"]) as archive:
                steps = json.loads(archive.read("model.json"))
            data = {"features": [{"id": s} for s in steps], "validation": PASS}
        (request_file.parent / "response.json").write_text(
            json.dumps(
                {"protocol_version": 1, "ok": True, "data": data, "error": None, "warnings": [], "diagnostics": {}}
            ),
            encoding="utf-8",
        )  # fmt: skip
        return LaunchResult(0, "", "", False, 0.0)


def start_fake_addon(home: Path, digest: str, seconds: float = 0.0) -> subprocess.Popen:
    """Start the program below and wait for its session file."""
    process = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            str(home),
            digest,
            str(seconds),
        ],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    deadline = time.monotonic() + 20
    while not (home / "session.json").is_file():
        if process.poll() is not None or time.monotonic() > deadline:
            process.kill()
            raise RuntimeError("the fake add-on did not start")
        time.sleep(0.02)
    return process


def main() -> None:
    from PySide6 import QtCore

    from cadstudio_live.server import LiveServer

    home, digest, seconds = Path(sys.argv[1]), sys.argv[2], float(sys.argv[3])
    documents = home / "documents"
    documents.mkdir(parents=True, exist_ok=True)
    app = QtCore.QCoreApplication([])
    token = "t" * 43
    session = LiveSession(
        FakeDrawer(seconds), str(documents), digest, token, QtCore.QTimer.singleShot, lambda: 0
    )  # fmt: skip
    server = LiveServer(session, hello_ms=1000)
    new = home / "session.new"
    new.write_text(json.dumps({"v": 1, "port": server.listen(), "token": token}))
    os.replace(new, home / "session.json")
    app.exec()


__all__ = ["FakeDrawer", "FakeLauncher", "Refusal", "start_fake_addon"]

if __name__ == "__main__":
    main()
