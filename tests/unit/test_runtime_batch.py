"""F37, D-088: the batch loop of the runtime, in a process of its own on a scripted FreeCAD."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from cad_engine.executor.protocol import BATCH_OPERATIONS, MAX_BATCH_STEPS, ResultLines
from cad_engine.executor.runtime_files import RUNTIME_SCRIPT
from cad_engine.runtime import freecad_runtime
from tests.unit.scripted_freecad import content, events, scripted

NAMES = ("create_sketch", "add_pad", "add_hole")


@pytest.fixture
def ws(tmp_path) -> Path:
    (tmp_path / "ws" / "documents").mkdir(parents=True)
    return tmp_path / "ws"


def doc(ws: Path, name: str) -> Path:
    return ws / "documents" / f"{name}.FCStd"


def step(ws: Path, operation: str, target: str, source: str | None = None) -> dict:
    return {
        "operation_id": "op_" + "0" * 32,
        "operation": operation,
        "params": {"target": target},
        "document_path": str(doc(ws, target)),
        "source_document_path": str(doc(ws, source)) if source else None,
    }


def chain(ws: Path, tag: str = "s", names=NAMES) -> list[dict]:
    return [
        step(ws, name, f"{tag}{k}", f"{tag}{k - 1}" if k else None)
        for k, name in enumerate(names)
    ]


def run(ws: Path, steps, script=None, **over):
    """Exit code, the responses, whether the end line is there, and the events."""
    folder = ws.parent / "cad"
    command = scripted(folder, script)
    (folder / "events.txt").unlink(missing_ok=True)
    run_dir = ws / "runs" / os.urandom(4).hex()
    run_dir.mkdir(parents=True)
    tolerances = {"linear_mm": 0.01, "volume_relative": 1e-4}
    request = {"protocol_version": 2, "workspace_root": str(ws), "tolerances": tolerances, "steps": steps}  # fmt: skip
    (run_dir / "request.json").write_text(json.dumps(request | over))
    done = subprocess.run(
        [str(command), str(RUNTIME_SCRIPT)],
        env={
            "PATH": os.environ["PATH"],
            "CADSTUDIO_REQUEST_FILE": str(run_dir / "request.json"),
            "CADSTUDIO_RUNTIME_PATH": str(RUNTIME_SCRIPT.parent),
        },
        cwd=run_dir,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    lines = ResultLines(MAX_BATCH_STEPS)
    path = run_dir / "results.jsonl"
    found = lines.feed(path.read_bytes()) if path.exists() else []
    return done.returncode, found, lines.ended, events(folder)


def test_both_sides_have_the_same_list_and_limits() -> None:
    assert set(freecad_runtime._BATCH_OPERATIONS) == set(BATCH_OPERATIONS)
    assert set(BATCH_OPERATIONS) <= set(freecad_runtime.MODEL_HANDLERS)
    assert not set(BATCH_OPERATIONS) & set(freecad_runtime._READ_ONLY_MODEL_OPERATIONS)
    assert freecad_runtime.MAX_BATCH_STEPS == MAX_BATCH_STEPS


def test_a_chain_keeps_its_document_open_and_saves_every_step(ws) -> None:
    code, found, ended, log = run(ws, chain(ws))
    assert code == 0 and ended and [r.ok for r in found] == [True] * 3
    assert log == ["start", "save s0", "save s1", "save s2", "close"]
    assert [len(content(doc(ws, f"s{k}"))) for k in range(3)] == [1, 2, 3]
    assert found[2].data["file"] == str(doc(ws, "s2"))
    assert found[2].data["operation"] == "add_hole"


def test_a_step_that_reads_another_file_opens_it(ws) -> None:
    steps = [*chain(ws), step(ws, "add_pocket", "x", "s0"), step(ws, "add_pad", "y", "x")]  # fmt: skip
    _, found, ended, log = run(ws, steps)
    assert ended and all(r.ok for r in found)
    assert log == ["start", "save s0", "save s1", "save s2", "close", "open s0", "save x", "save y", "close"]  # fmt: skip
    assert [name for name, _ in content(doc(ws, "y"))] == ["create_sketch", "add_pocket", "add_pad"]  # fmt: skip


@pytest.mark.parametrize("tags", [("a", "b"), ("b", "a")])
def test_two_chains_in_one_process_do_not_touch_each_other(ws, tags) -> None:
    _, found, ended, _ = run(ws, [s for tag in tags for s in chain(ws, tag)])
    assert ended and len(found) == 6
    for tag in tags:
        assert [p["target"] for _, p in content(doc(ws, f"{tag}2"))] == [f"{tag}{k}" for k in range(3)]  # fmt: skip


def test_the_answers_are_those_of_single_calls(ws, tmp_path) -> None:
    from cad_engine.executor.protocol import RuntimeResponse

    _, together, _, _ = run(ws, chain(ws))
    for k, call in enumerate(chain(ws, "v")):
        folder = ws / "runs" / f"one{k}"
        folder.mkdir()
        shared = {"protocol_version": 1, "workspace_root": str(ws), "tolerances": {}}
        (folder / "request.json").write_text(json.dumps(call | shared))
        env = {"PATH": os.environ["PATH"], "CADSTUDIO_REQUEST_FILE": str(folder / "request.json")}  # fmt: skip
        env["CADSTUDIO_RUNTIME_PATH"] = str(RUNTIME_SCRIPT.parent)
        command = scripted(tmp_path / "one")
        subprocess.run([str(command), str(RUNTIME_SCRIPT)], env=env, check=True, timeout=30)  # fmt: skip
        alone = RuntimeResponse.model_validate_json((folder / "response.json").read_bytes())  # fmt: skip
        expected = together[k].model_dump()
        expected["data"]["file"] = str(doc(ws, f"v{k}"))
        assert alone.model_dump() == expected


@pytest.mark.parametrize(
    ("do", "code"), [("fail", "INVALID_OPERATION"), ("error", "EXECUTION_FAILED")]
)
def test_the_run_stops_at_the_first_failure(ws, do, code) -> None:
    _, found, ended, log = run(ws, chain(ws), {1: do})
    assert [r.ok for r in found] == [True, False] and ended
    assert found[1].error.code == code
    assert log == ["start", "save s0", "close"]
    assert doc(ws, "s0").exists() and not doc(ws, "s1").exists()


@pytest.mark.parametrize("do", ["wait_fails", "late_wait_fails"])
@pytest.mark.parametrize("at", [1, 2])
def test_a_failed_techdraw_wait_removes_only_the_files_of_its_step(ws, do, at) -> None:
    code, found, ended, log = run(ws, chain(ws), {at: do})
    assert code == 1 and not ended and "close" not in log
    assert [r.ok for r in found] == [True] * at + [False]
    assert found[at].error.code == "EXECUTION_TIMEOUT"
    assert found[at].error.details["reason"] == "techdraw_wait_timeout"
    assert (f"save s{at}" in log) == (do == "late_wait_fails")
    assert [doc(ws, f"s{k}").exists() for k in range(3)] == [k < at for k in range(3)]


def test_an_existing_document_is_never_overwritten(ws) -> None:
    doc(ws, "s1").write_bytes(b"somebody else's")
    _, found, ended, _ = run(ws, chain(ws))
    assert ended and [r.ok for r in found] == [True, False]
    assert found[1].error.code == "CONFLICT"
    assert doc(ws, "s1").read_bytes() == b"somebody else's"


@pytest.mark.parametrize("field", ["document_path", "source_document_path"])
def test_the_runtime_refuses_the_workspace_of_another_job_itself(ws, field) -> None:
    other = ws.parent / "other" / "documents"
    other.mkdir(parents=True)
    (other / "part.FCStd").write_bytes(b"another job")
    name = "part.FCStd" if field == "source_document_path" else "new.FCStd"
    for path in (other / name, ws / ".." / "other" / "documents" / name):
        bad = step(ws, "add_pad", "s1", "s0") | {field: str(path)}
        _, found, _, log = run(ws, [step(ws, "create_sketch", "s0"), bad])
        assert [r.ok for r in found] == [True, False]
        assert found[1].error.code in ("DOCUMENT_NOT_FOUND", "INVALID_PARAMETERS")
        assert not any("open" in line for line in log)
        doc(ws, "s0").unlink()
    assert [p.name for p in other.iterdir()] == ["part.FCStd"]


def test_a_part_named_in_the_parameters_stays_in_the_workspace(ws) -> None:
    outside = ws.parent / "other.FCStd"
    outside.write_bytes(b"another job")
    with pytest.raises(freecad_runtime._Failure):
        freecad_runtime._part_path({"workspace": str(ws)}, "../../other")


@pytest.mark.parametrize(
    "bad",
    [
        {"operation": "export_drawing"},
        {"operation": "create_box"},
        {"operation": "run_macro"},
        {"operation": "os.system"},
        {"code": "import os"},
        {"workspace_root": "/"},
    ],
)
def test_a_bad_step_anywhere_refuses_the_whole_batch(ws, bad) -> None:
    steps = chain(ws)
    steps[2] = steps[2] | bad
    _, found, ended, log = run(ws, steps)
    assert ended and [r.ok for r in found] == [False] and log == ["start"]
    assert list((ws / "documents").iterdir()) == []


def test_text_in_the_parameters_is_never_run(ws) -> None:
    mark = ws.parent / "mark"
    text = f"__import__('os').system('touch {mark}')"
    steps = [step(ws, "create_sketch", "s0") | {"params": {"text": text}}]
    _, found, _, _ = run(ws, steps)
    assert found[0].ok and not mark.exists()
    assert content(doc(ws, "s0")) == [["create_sketch", {"text": text}]]


@pytest.mark.parametrize("steps", [[], None, "x", [1]])
def test_a_batch_without_valid_steps_is_refused(ws, steps) -> None:
    _, found, _, log = run(ws, steps)
    assert [r.ok for r in found] == [False] and log == ["start"]
