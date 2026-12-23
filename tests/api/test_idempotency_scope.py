"""CH-3: the ``Idempotency-Key`` of a rollback, by length of the document name and with keys of the old scope.

``idempotency_records.scope`` is ``VARCHAR(32)`` and the scope used to be ``rollback:<document name>``. SQLite ignores
the length; PostgreSQL refused it after the rollback was saved. Every test runs on SQLite and, marked ``integration``,
on the throwaway database in ``CADSTUDIO_TEST_POSTGRES_URL``: the test empties it.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path

import api_support
import pytest
from api_support import V1, Api, fcstd_bytes
from sqlalchemy import select

from backend.app.database import make_engine
from backend.app.database.migrate import downgrade, upgrade
from backend.app.database.models import IdempotencyRecord
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.services.idempotency import SCOPE_LENGTH, fingerprint, run_once

PASS = {"status": "pass", "checks": []}
KEY = "k-1"


@pytest.fixture(
    params=["sqlite", pytest.param("postgresql", marks=pytest.mark.integration)]
)
def api(request, tmp_path, monkeypatch):
    url = None
    if request.param == "postgresql":
        url = os.environ.get("CADSTUDIO_TEST_POSTGRES_URL")
        if not url:
            pytest.skip("set CADSTUDIO_TEST_POSTGRES_URL to a throwaway database")
        downgrade(url)
        monkeypatch.setattr(api_support, "upgrade", lambda _: upgrade(url))
        monkeypatch.setattr(api_support, "make_engine", lambda _: make_engine(url))
    made = Api(tmp_path)
    try:
        yield made
    finally:
        made.runtime.close()
        made.runtime.session_factory.kw["bind"].dispose()
        if url:
            downgrade(url)


class Document:
    """A document with two revisions."""

    def __init__(self, api: Api, project: str, name: str) -> None:
        self.api, self.project, self.name = api, project, name
        self.url = f"{V1}/projects/{project}/documents/{name}"
        out = api.client.post(f"{self.url}/import", content=fcstd_bytes())
        self.first = out.json()["revision"]["revision_id"]
        self.second = self.new_revision(b"changed")

    def new_revision(self, more: bytes) -> str:
        runtime = self.api.runtime
        store = DbRevisionStore(runtime.session_factory, runtime.workspace / "store", "x")  # fmt: skip
        area = store.stage(self.project, self.name)
        with open(area.working_path, "ab") as handle:
            handle.write(more)
        return store.promote(area, actor="x", validation_report=PASS).revision_id

    def roll_back(self, to: str | None = None, key: str = KEY):
        return self.api.client.post(
            f"{self.url}/revisions/{to or self.first}/rollback",
            json={"confirm_name": self.name},
            headers={"Idempotency-Key": key},
        )

    def count(self) -> int:
        return len(self.api.client.get(f"{self.url}/revisions").json()["items"])


def as_before_the_fix(api: Api, document: Document, revision_id: str) -> None:
    """Rewrite the stored key of ``document`` into the row that the code before CH-3 wrote."""
    scope = f"rollback:{document.name}"
    with api.runtime.session_factory.begin() as session:
        row = session.scalars(
            select(IdempotencyRecord).where(IdempotencyRecord.scope == "rollback")
        ).one()
        row.scope = scope
        row.fingerprint = fingerprint(scope, {"revision_id": revision_id})


def conflict(response) -> None:
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "CONFLICT"


@pytest.mark.parametrize("length", [23, 24, 40, 80])
def test_a_rollback_with_a_key_works_for_every_name(api, length) -> None:
    document = Document(api, api.project(), "n" * length)
    first = document.roll_back()
    after_first = document.count()
    again = document.roll_back()
    after_retry = document.count()
    print(
        f"\n{length} characters: first {first.status_code}, {after_first} revisions;"
        f" retry {again.status_code}, {after_retry} revisions"
    )
    assert (first.status_code, after_first) == (201, 3), first.text
    assert (again.status_code, after_retry) == (200, 3), again.text
    assert again.headers["idempotent-replay"] == "true"
    assert again.json() == first.json()
    conflict(document.roll_back(to=document.second))  # same key, another revision
    assert document.count() == 3


def test_a_key_with_another_document_name_is_a_conflict(api) -> None:
    project = api.project()
    plate, cover = Document(api, project, "plate"), Document(api, project, "cover")
    assert plate.roll_back().status_code == 201
    conflict(cover.roll_back())
    assert cover.count() == 2
    assert cover.roll_back(key="k-2").status_code == 201
    # A key belongs to its project.
    other = Document(api, api.project("other"), "plate")
    assert other.roll_back().status_code == 201


@pytest.mark.parametrize("length", [5, 23])
def test_a_key_stored_under_the_old_scope_still_works(api, length) -> None:
    """The rollback was made before the fix, the retry comes after it. 23 is the longest name PostgreSQL stored."""
    project = api.project()
    plate = Document(api, project, "p" * length)
    first = plate.roll_back()
    as_before_the_fix(api, plate, plate.first)
    again = plate.roll_back()
    assert again.status_code == 200, again.text
    assert again.headers["idempotent-replay"] == "true"
    assert again.json() == first.json() and plate.count() == 3

    conflict(plate.roll_back(to=plate.second))
    cover = Document(api, project, "cover")
    conflict(cover.roll_back())  # the old row belongs to another document
    assert (plate.count(), cover.count()) == (3, 2)


def test_one_old_key_used_for_two_documents_still_answers_both(api) -> None:
    """The old scope allowed it: each document gets its own first answer back."""
    project = api.project()
    plate, cover = Document(api, project, "plate"), Document(api, project, "cover")
    answers = {}
    for document in (plate, cover):
        answers[document.name] = document.roll_back(key=f"k-{document.name}").json()
        as_before_the_fix(api, document, document.first)
    with api.runtime.session_factory.begin() as session:
        for row in session.scalars(select(IdempotencyRecord)):
            row.key = KEY
    for document in (plate, cover):
        again = document.roll_back()
        assert again.status_code == 200, again.text
        assert again.json() == answers[document.name] and document.count() == 3


def test_every_scope_in_the_code_is_a_fixed_word_that_fits() -> None:
    """A scope built from a name comes back here, not in production."""
    scopes = {}
    root = Path(__file__).parents[2] / "backend"
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "attr", getattr(node.func, "id", ""))
                == "run_once"
            ):
                scope = node.args[2]
                assert isinstance(scope, ast.Constant), f"{path}:{node.lineno}"
                scopes[scope.value] = path.name
    assert scopes["rollback"] == "documents.py" and len(scopes) >= 8
    assert all(len(s) <= SCOPE_LENGTH == 32 for s in scopes)


def test_a_scope_that_is_too_long_is_refused_before_the_work() -> None:
    done = []
    with pytest.raises(ValueError, match="longer than 32"):
        run_once(None, "p", "s" * 33, "k", {}, lambda: done.append(1))  # type: ignore[arg-type]
    assert done == []
