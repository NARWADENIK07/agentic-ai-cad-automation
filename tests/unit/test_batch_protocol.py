"""F37, D-088: the models of protocol v2 are closed, and ``results.jsonl`` is read strictly."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from cad_engine.executor.protocol import (
    BATCH_OPERATIONS,
    MAX_BATCH_STEPS,
    BatchRequest,
    ResultLines,
)
from common.ids import IdPrefix, new_id


def step(root: Path, number: int = 0, **over: Any) -> dict[str, Any]:
    return {
        "operation_id": new_id(IdPrefix.OPERATION),
        "operation": "add_pad",
        "params": {"length": 10.0},
        "document_path": str(root / "documents" / f"s{number}.FCStd"),
        "source_document_path": str(root / "documents" / "source.FCStd"),
    } | over


def request(root: Path, *steps: dict[str, Any], **over: Any) -> dict[str, Any]:
    return {
        "protocol_version": 2,
        "workspace_root": str(root),
        "tolerances": {"linear_mm": 0.01, "volume_relative": 1e-4},
        "steps": list(steps) or [step(root)],
    } | over


def refused(data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        BatchRequest.model_validate(data)


def test_a_request_is_read_and_written_without_a_change(tmp_path) -> None:
    data = request(tmp_path, step(tmp_path, 0), step(tmp_path, 1))
    again = BatchRequest.model_validate(data).model_dump_json()
    assert json.loads(again) == data


def test_one_to_two_hundred_steps(tmp_path) -> None:
    many = [step(tmp_path, n) for n in range(MAX_BATCH_STEPS + 1)]
    assert MAX_BATCH_STEPS == 200
    BatchRequest.model_validate(request(tmp_path, *many[:-1]))
    refused(request(tmp_path, *many))
    refused(request(tmp_path) | {"steps": []})


def test_only_operations_that_write_a_body_or_a_drawing() -> None:
    assert set(BATCH_OPERATIONS) == {
        "create_sketch", "add_pad", "add_pocket", "add_hole", "create_fillet", "create_chamfer",
        "modify_parameter", "create_datum_plane", "add_revolve", "add_groove",
        "add_linear_pattern", "add_polar_pattern", "add_mirror", "add_boss", "add_shell", "create_drawing", "add_view", "add_section_view", "add_detail_view",
        "add_dimension", "add_annotation", "set_title_block",
    }  # fmt: skip


@pytest.mark.parametrize(
    "name",
    ["run_macro", "exec", "python", "", "create_box", "insert_component"]
    + ["inspect_document", "export_drawing", "probe_runtime", "import_geometry"],
)
def test_another_operation_is_refused(tmp_path, name) -> None:
    refused(request(tmp_path, step(tmp_path, operation=name)))


@pytest.mark.parametrize("field", ["code", "script", "macro", "module", "env", "argv"])
def test_there_is_no_field_for_code(tmp_path, field) -> None:
    refused(request(tmp_path, step(tmp_path) | {field: "import os"}))
    refused(request(tmp_path) | {field: "import os"})
    refused(request(tmp_path) | {"tolerances": {"linear_mm": 1, "volume_relative": 1, field: 1}})  # fmt: skip


@pytest.mark.parametrize("value", [print, object(), b"code", float("nan"), {1, 2}])
def test_parameters_are_plain_data(tmp_path, value) -> None:
    refused(request(tmp_path, step(tmp_path, params={"length": value})))


@pytest.mark.parametrize("field", ["document_path", "source_document_path"])
def test_a_batch_cannot_name_the_workspace_of_another_job(tmp_path, field) -> None:
    mine, other = tmp_path / "job_a", tmp_path / "job_b"
    for folder in (mine, other):
        (folder / "documents").mkdir(parents=True)
    (mine / "link").symlink_to(other, target_is_directory=True)
    BatchRequest.model_validate(request(mine))
    for path in (
        other / "documents" / "part.FCStd",
        mine / ".." / "job_b" / "documents" / "part.FCStd",
        mine / "link" / "documents" / "part.FCStd",
        tmp_path / "job_a2" / "part.FCStd",  # same beginning, another folder
        mine,
    ):
        refused(request(mine, step(mine), step(mine, 1, **{field: str(path)})))


def test_a_workspace_is_one_absolute_folder(tmp_path) -> None:
    refused(request(tmp_path, workspace_root="."))
    refused(request(tmp_path, workspace_root=""))
    refused(request(tmp_path, step(tmp_path, workspace_root="/")))


def test_two_steps_cannot_write_the_same_document(tmp_path) -> None:
    refused(request(tmp_path, step(tmp_path), step(tmp_path)))


@pytest.mark.parametrize("version", [1, 3, "2", None])
def test_the_version_is_two(tmp_path, version) -> None:
    refused(request(tmp_path, protocol_version=version))


# ---- results.jsonl
def line(number: Any, **over: Any) -> bytes:
    response = {"protocol_version": 1, "ok": True, "data": {"n": number}}
    return json.dumps({"step": number, "response": response | over}).encode() + b"\n"


END = b'{"end": true}\n'


def test_whole_lines_count_and_half_a_line_waits() -> None:
    lines, text = ResultLines(2), line(0) + line(1) + END
    found = [r for k in range(len(text)) for r in lines.feed(text[k : k + 1])]
    assert [r.data for r in found] == [{"n": 0}, {"n": 1}] and lines.ended
    half = ResultLines(2)
    assert half.feed(b"") == []
    assert len(half.feed(line(0) + line(1)[:-2])) == 1
    assert half.next_step == 1 and not half.ended


@pytest.mark.parametrize(
    "text",
    [
        line(1),  # not the next one
        line(0) + line(0),
        line(0) + line(1) + line(2),  # more than were asked for
        END + line(0),
        END + END,
        b"\n",
        b"not json\n",
        b'{"end": false}\n',
        b'{"step": 0}\n',
        line("0"),
        line(-1),
        line(0, protocol_version=2),
        line(0, code="import os"),
        b'{"step": 0, "end": true}\n',
    ],
)
def test_a_line_that_is_not_expected_is_refused(text) -> None:
    with pytest.raises(ValueError):
        ResultLines(2).feed(text)
