"""F35: a knowledge document indexed by a job. The direct upload (201) stays as it was."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from typing import Any

import pytest
from api_support import V1, Api

from backend.app.jobs import JobStore
from backend.app.services.knowledge import KnowledgeService
from common.errors import CADError, ErrorCode
from knowledge_engine.embeddings import HashingEmbedder
from knowledge_engine.vector_store import InMemoryVectorStore

TEXT = b"# Holes\n\nRemove burrs from every drilled hole.\n"


class Gate(HashingEmbedder):
    """Indexing stops at the door until ``let_go`` is set; ``error`` is raised instead of vectors."""

    def __init__(self) -> None:
        super().__init__()
        self.at_door, self.let_go = threading.Event(), threading.Event()
        self.let_go.set()
        self.error: Exception | None = None

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.at_door.set()
        assert self.let_go.wait(15)
        if self.error:
            raise self.error
        return super().embed_documents(texts)


@pytest.fixture
def gate(api: Api):  # noqa: ANN201
    api.runtime.knowledge_store = InMemoryVectorStore()
    api.runtime.knowledge_embedder = Gate()
    yield api.runtime.knowledge_embedder
    api.runtime.knowledge_embedder.let_go.set()


def begin(api: Api, project: str, data: bytes = TEXT, name: str = "rules.md", client: Any = None, **headers: str):  # noqa: ANN201  # fmt: skip
    return (client or api.client).post(
        f"{V1}/projects/{project}/knowledge",
        params={"filename": name, "wait": "false"},
        content=data,
        headers={"Content-Type": "application/octet-stream", **headers},
    )


def ended(api: Api, project: str, job_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 15
    while True:
        job = api.client.get(f"{V1}/projects/{project}/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed", "cancelled"):
            return job
        assert time.monotonic() < deadline, job
        time.sleep(0.02)


def listed(api: Api, project: str) -> dict[str, Any]:
    return api.client.get(f"{V1}/projects/{project}/knowledge").json()


def stored(api: Api) -> list[str]:
    return sorted(p.name for p in (api.runtime.workspace / "knowledge").rglob("art_*"))


def nothing_left(api: Api, project: str) -> None:
    found = listed(api, project)
    assert found["items"] == [] and found["indexing"] == [] and stored(api) == []
    hits = api.client.post(
        f"{V1}/projects/{project}/knowledge/search", json={"query": "burrs"}
    ).json()["hits"]
    assert hits == []


def test_a_job_indexes_the_document_like_the_direct_upload(api: Api, gate: Gate):
    project = api.project()
    accepted = begin(api, project)
    assert accepted.status_code == 202, accepted.text
    body = accepted.json()
    assert body["status"] == "indexing"
    job = ended(api, project, body["job_id"])
    assert job["status"] == "completed" and job["kind"] == "knowledge_ingest"
    assert job["result"] == {"document_id": body["document_id"], "chunk_count": 1}
    events = api.client.get(
        f"{V1}/projects/{project}/jobs/{body['job_id']}/events"
    ).json()["items"]
    assert [e["payload"]["node"] for e in events if e["type"] == "progress"] == [
        "read",
        "index",
        "save",
    ]
    (row,) = listed(api, project)["items"]
    assert row["id"] == body["document_id"] and row["name"] == "rules.md"
    other = api.project("Other")
    direct = api.client.post(
        f"{V1}/projects/{other}/knowledge",
        params={"filename": "rules.md"},
        content=TEXT,
    )
    assert direct.status_code == 201  # unchanged for callers from before F35
    differs = {"id", "project_id", "created_at"}
    assert {k: v for k, v in direct.json().items() if k not in differs} == {
        k: v for k, v in row.items() if k not in differs
    }
    assert not [n for n in stored(api) if n.endswith(".upload")]


def test_a_running_upload_is_listed_and_the_same_file_is_refused(api: Api, gate: Gate):
    project = api.project()
    gate.let_go.clear()
    first = begin(api, project).json()
    assert gate.at_door.wait(15)
    assert listed(api, project)["indexing"] == [
        {
            "document_id": first["document_id"],
            "job_id": first["job_id"],
            "name": "rules.md",
        }
    ]
    assert begin(api, project, name="copy.md").status_code == 409
    gate.let_go.set()
    assert ended(api, project, first["job_id"])["status"] == "completed"
    assert begin(api, project, name="copy.md").status_code == 409
    assert len(listed(api, project)["items"]) == 1


def test_an_upload_that_ends_between_the_two_reads_is_still_listed(api: Api, gate: Gate, monkeypatch: pytest.MonkeyPatch):  # fmt: skip
    """F35-LIST-RACE: the job is held until the list has done its first read, and has ended before the second one."""
    project = api.project()
    gate.let_go.clear()
    upload = begin(api, project).json()
    assert gate.at_door.wait(15)
    jobs, reads = JobStore(api.runtime.session_factory), []

    def then_finish(name: str) -> None:
        read = getattr(KnowledgeService, name)

        def wrapped(*args: Any) -> Any:
            found = read(*args)
            reads.append(name)
            if len(reads) == 1:
                gate.let_go.set()
                deadline = time.monotonic() + 15
                while jobs.get(upload["job_id"]).status != "completed":
                    assert time.monotonic() < deadline
                    time.sleep(0.01)
            return found

        monkeypatch.setattr(KnowledgeService, name, wrapped)

    then_finish("list")
    then_finish("indexing")
    found = listed(api, project)
    assert sorted(reads) == ["indexing", "list"]
    ready = [d["id"] for d in found["items"]]
    running = [i["document_id"] for i in found["indexing"]]
    assert upload["document_id"] in ready + running, (reads, found)


@pytest.mark.parametrize(
    ("data", "name"), [(b"", "a.md"), (TEXT, "a.exe"), (TEXT, "a.pdf")]
)
def test_a_wrong_file_is_refused_at_once(api: Api, gate: Gate, data, name):  # noqa: ANN001
    project = api.project()
    refused = begin(api, project, data, name)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "INVALID_PARAMETERS"
    nothing_left(api, project)


def test_a_failed_job_says_why_and_leaves_nothing(api: Api, gate: Gate):
    project = api.project()
    unreadable = begin(api, project, b"\xff\xfe\xfa bad", "a.txt").json()
    job = ended(api, project, unreadable["job_id"])
    assert job["status"] == "failed" and "UTF-8" in job["error"]["message"]
    gate.error = CADError(ErrorCode.LLM_UNAVAILABLE, "Not reachable.", retryable=True)
    job = ended(api, project, begin(api, project).json()["job_id"])
    assert job["error"]["code"] == "LLM_UNAVAILABLE" and job["error"]["retryable"]
    nothing_left(api, project)
    gate.error = None  # the same file can be sent again
    job = ended(api, project, begin(api, project).json()["job_id"])
    assert job["status"] == "completed"


def test_a_cancelled_job_leaves_nothing(api: Api, gate: Gate):
    project = api.project()
    gate.let_go.clear()
    job_id = begin(api, project).json()["job_id"]
    assert gate.at_door.wait(15)
    api.client.post(f"{V1}/projects/{project}/jobs/{job_id}/cancel")
    gate.let_go.set()
    assert ended(api, project, job_id)["status"] == "cancelled"
    nothing_left(api, project)


def test_a_key_gives_the_first_answer_again(api: Api, gate: Gate):
    project = api.project()
    first = begin(api, project, **{"Idempotency-Key": "k1"})
    again = begin(api, project, **{"Idempotency-Key": "k1"})
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replay"] == "true"
    ended(api, project, first.json()["job_id"])
    other = begin(api, project, TEXT + b"x", **{"Idempotency-Key": "k1"})
    assert other.status_code == 409


def test_an_old_upload_without_a_job_is_removed_at_the_next_one(api: Api, gate: Gate):
    project = api.project()
    ended(api, project, begin(api, project).json()["job_id"])
    folder = api.runtime.workspace / "knowledge" / project
    old, fresh = folder / f"art_{'a' * 32}.upload", folder / f"art_{'b' * 32}.upload"
    for path in (old, fresh):
        path.write_bytes(b"x")
    os.utime(old, (time.time() - 7200,) * 2)
    ended(api, project, begin(api, project, TEXT + b"more").json()["job_id"])
    assert fresh.exists() and not old.exists()


def test_a_viewer_and_a_stranger_cannot_upload(api: Api, gate: Gate):
    project = api.project()
    viewer = api.add_member(project, "v@example.test", "viewer")
    assert begin(api, project, client=viewer).status_code == 403
    stranger = api.sign_in("s@example.test")
    assert begin(api, project, client=stranger).status_code == 404


def test_the_service_can_be_imported_first() -> None:
    """Its job imports it back: a new process that starts with this module must not end in a circle."""
    code = "import backend.app.services.knowledge"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
