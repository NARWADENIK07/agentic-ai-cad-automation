"""The revision saves that existed before migration 0009 behave exactly as before (F33 Step 4, change c).

Written and green on the code of ``cbf1280``, before ``DbRevisionStore`` was extended. **Do not edit it to make
a store change pass**: every column that existed then is compared, every file with its checksum, every error
code and its details, and that no other table gets a row.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import RevisionRepository
from common.errors import CADError, ErrorCode
from tests.unit.test_persistence import factory, fcstd, world  # noqa: F401

DOCUMENT_COLUMNS = {
    "id", "project_id", "name", "adapter_id", "head_revision_id", "created_at", "deleted_at",
}  # fmt: skip
REVISION_COLUMNS = {
    "id", "project_id", "document_id", "number", "parent_revision_id", "storage_key", "sha256", "size_bytes",
    "kind", "adapter_id", "adapter_version", "operation_ids", "validation_status", "validation_report",
    "validation_override_reason", "rolled_back_to", "change_request_id", "actor", "created_at",
}  # fmt: skip
REPORT_COLUMNS = {
    "id", "project_id", "request_id", "revision_id", "status", "report", "created_at",
}  # fmt: skip
PASS = {"status": "pass", "checks": []}
WARN = {"status": "warn", "checks": [{"id": "x", "status": "warn"}]}
FAIL = {"status": "fail", "checks": []}
TIME = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?\+00:00$")


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class Watched:
    """A store with a snapshot of all it can change: rows, files and row counts of every other table."""

    def __init__(self, session_factory, project: str, root: Path, tmp_path: Path):
        self.factory, self.project = session_factory, project
        self.root, self.tmp = root, tmp_path
        self.store = DbRevisionStore(session_factory, root, actor="ann")
        self.others = self.counts()

    def rows(self, table: str) -> list[dict]:
        with self.factory() as session:
            found = session.execute(text(f"SELECT * FROM {table} ORDER BY created_at"))
            return [dict(row) for row in found.mappings()]

    def counts(self) -> dict[str, int]:
        """Rows of every table a revision save does not write, whatever tables the schema has."""
        watched = {"cad_documents", "cad_revisions", "validation_reports"}
        with self.factory() as session:
            names = set(inspect(session.get_bind()).get_table_names()) - watched
            return {
                n: session.execute(text(f'SELECT count(*) FROM "{n}"')).scalar_one()
                for n in sorted(names)
            }

    def snapshot(self) -> dict:
        documents, revisions = self.rows("cad_documents"), self.rows("cad_revisions")
        reports = self.rows("validation_reports")
        names = {d["id"]: "DOC" for d in documents}
        names |= {r["id"]: f"R{r['number']}" for r in revisions}
        for table, rows, columns in (
            ("cad_documents", documents, DOCUMENT_COLUMNS),
            ("cad_revisions", revisions, REVISION_COLUMNS),
            ("validation_reports", reports, REPORT_COLUMNS),
        ):
            for row in rows:
                assert columns <= set(row), table
                # A later column may exist only when an ordinary save leaves it saying "not known".
                later = {k: row.pop(k) for k in set(row) - columns}
                assert later in ({}, {"document_type": "unknown"}), table
                assert TIME.match(row.pop("created_at")), table
                assert row.pop("project_id") == self.project
                for key, value in row.items():
                    if isinstance(value, str) and value in names:
                        row[key] = names[value]
        for row in reports:
            row.pop("id")
        files = {
            p.relative_to(self.root / self.project).as_posix(): sha(p.read_bytes())
            for p in self.root.rglob("*.FCStd")
        }
        assert self.counts() == self.others  # nothing else was written
        return {
            "document": documents,
            "revisions": revisions,
            "reports": reports,
            "files": files,
        }

    def source(self, content: bytes) -> Path:
        return fcstd(self.tmp, "source", content)

    def first(self, content: bytes = b"one"):
        return self.store.init_document(
            self.project,
            "plate",
            self.source(content),
            actor="ann",
            validation_report=PASS,
            adapter_id="freecad",
            adapter_version="1.1.4",
            operation_ids=["op_1"],
        )

    def staged(self, content: bytes, revision: str | None = None):
        area = self.store.stage(self.project, "plate", revision)
        Path(area.working_path).write_bytes(content)
        return area


@pytest.fixture
def w(factory, world, tmp_path) -> Watched:  # noqa: F811
    return Watched(factory, world["a"], tmp_path / "store", tmp_path)


def document(head: str, **over) -> dict:
    row = {"id": "DOC", "name": "plate", "adapter_id": "freecad", "head_revision_id": head, "deleted_at": None}  # fmt: skip
    return {**row, **over}


def revision(w: Watched, number: int, content: bytes, kind: str, **over) -> dict:
    """A stored revision as the database holds it: JSON columns are JSON text on SQLite."""
    row = {
        "id": f"R{number}",
        "document_id": "DOC",
        "number": number,
        "parent_revision_id": f"R{number - 1}" if number > 1 else None,
        "storage_key": f"{w.project}/plate/revisions/r{number:04d}.FCStd",
        "sha256": sha(content),
        "size_bytes": len(content),
        "kind": kind,
        "adapter_id": None,
        "adapter_version": None,
        "operation_ids": "[]",
        "validation_status": "none",
        "validation_report": "null",
        "validation_override_reason": None,
        "rolled_back_to": None,
        "change_request_id": None,
        "actor": "ann",
    }
    return {**row, **over}


def first_revision(w: Watched, content: bytes = b"one") -> dict:
    return revision(
        w, 1, content, "initial", adapter_id="freecad", adapter_version="1.1.4",
        operation_ids='["op_1"]', validation_status="pass",
        validation_report='{"status": "pass", "checks": []}',
    )  # fmt: skip


def report(number: int, status: str, body: str) -> dict:
    return {"request_id": "", "revision_id": f"R{number}", "status": status, "report": body}  # fmt: skip


FIRST_REPORT = report(1, "pass", '{"status": "pass", "checks": []}')


def refused(call, code: ErrorCode, message: str, **details) -> None:
    with pytest.raises(CADError) as err:
        call()
    assert (err.value.code, err.value.message) == (code, message)
    assert err.value.details == details


def test_first_import(w) -> None:
    record = w.first()
    assert w.snapshot() == {
        "document": [document("R1")],
        "revisions": [first_revision(w)],
        "reports": [FIRST_REPORT],
        "files": {"plate/revisions/r0001.FCStd": sha(b"one")},
    }
    shown = record.model_dump(mode="json")
    ref = f"db:cad_revisions/{record.revision_id}/validation_report"
    assert TIME.match(shown.pop("created_at")) and shown.pop("revision_id")
    assert shown == {
        "number": 1, "parent_revision_id": None, "file": f"{w.project}/plate/revisions/r0001.FCStd",
        "sha256": sha(b"one"), "size_bytes": 3, "kind": "initial", "adapter_id": "freecad",
        "adapter_version": "1.1.4", "operation_ids": ["op_1"], "validation_status": "pass",
        "validation_report_ref": ref, "validation_override_reason": None, "rolled_back_to": None,
        "actor": "ann",
    }  # fmt: skip


def test_import_without_a_report_and_import_over_an_existing_document(w) -> None:
    w.store.init_document(w.project, "plate", w.source(b"one"), actor="ann")
    before = w.snapshot()
    assert before["document"] == [document("R1", adapter_id=None)]
    assert before["revisions"] == [revision(w, 1, b"one", "initial")]
    assert before["reports"] == []
    refused(
        lambda: w.store.init_document(w.project, "plate", w.source(b"x"), actor="ann"),
        ErrorCode.CONFLICT,
        "The document already exists; pass overwrite to add a new revision.",
        project=w.project,
        document="plate",
    )
    assert w.snapshot() == before
    w.store.init_document(
        w.project, "plate", w.source(b"new"), actor="bob", overwrite=True
    )
    after = w.snapshot()
    assert after["document"] == [document("R2", adapter_id=None)]
    assert after["revisions"] == [
        revision(w, 1, b"one", "initial"),
        revision(w, 2, b"new", "overwrite", actor="bob"),
    ]


def test_promote(w) -> None:
    w.first()
    area = w.staged(b"two!")
    w.store.promote(
        area, actor="ann", validation_report=WARN, adapter_id="mock", adapter_version="2",
        operation_ids=["op_2", "op_3"], change_request_id="chg_1",
    )  # fmt: skip
    body = '{"status": "warn", "checks": [{"id": "x", "status": "warn"}]}'
    assert w.snapshot() == {
        "document": [document("R2")],
        "revisions": [
            first_revision(w),
            revision(
                w, 2, b"two!", "promote", adapter_id="mock", adapter_version="2",
                operation_ids='["op_2", "op_3"]', change_request_id="chg_1",
                validation_status="warn", validation_report=body,
            ),
        ],
        "reports": [FIRST_REPORT, report(2, "warn", body)],
        "files": {
            "plate/revisions/r0001.FCStd": sha(b"one"),
            "plate/revisions/r0002.FCStd": sha(b"two!"),
        },
    }  # fmt: skip
    assert not Path(area.directory).exists()


@pytest.mark.parametrize("bad", [FAIL, None, {"status": "unmeasured"}])
def test_promote_with_an_override(w, bad) -> None:
    w.first()
    area = w.staged(b"two")
    before = w.snapshot()
    refused(
        lambda: w.store.promote(area, actor="ann", validation_report=bad),
        ErrorCode.VALIDATION_FAILED,
        "Validation did not pass; promotion needs an explicit override reason.",
        validation_status=(bad or {}).get("status"),
    )
    assert w.snapshot() == before
    w.store.promote(area, actor="ann", validation_report=bad, override_reason=" seen ")
    saved = w.snapshot()["revisions"][1]
    assert saved["validation_override_reason"] == "seen"
    assert saved["validation_status"] == ("fail" if bad is FAIL else "none")
    assert len(w.snapshot()["reports"]) == (2 if bad is FAIL else 1)


def test_rollback(w) -> None:
    first = w.first()
    w.store.promote(w.staged(b"two"), actor="ann", validation_report=PASS)
    w.store.rollback_to(w.project, "plate", first.revision_id, actor="bob")
    after = w.snapshot()
    assert after["document"] == [document("R3")]
    assert after["revisions"][2] == revision(
        w, 3, b"one", "rollback", actor="bob", validation_status="pass", rolled_back_to="R1",
    )  # fmt: skip
    assert len(after["reports"]) == 2  # a rollback writes no report of its own
    assert after["files"]["plate/revisions/r0003.FCStd"] == sha(b"one")


def test_discard(w) -> None:
    w.first()
    before = w.snapshot()
    area = w.staged(b"two")
    with pytest.raises(CADError) as err:
        w.store.discard(area)
    assert err.value.code == ErrorCode.CONFLICT
    assert Path(area.working_path).read_bytes() == b"two"
    w.store.discard(area, force=True)
    assert w.snapshot() == before
    assert not Path(area.directory).exists()


def test_a_stale_base_and_an_unchanged_file_are_refused(w) -> None:
    first = w.first()
    old = w.staged(b"late")
    refused(
        lambda: w.store.promote(
            w.store.stage(w.project, "plate"), actor="ann", validation_report=PASS
        ),
        ErrorCode.INVALID_OPERATION,
        "The staged document has no changes to promote.",
    )
    second = w.store.promote(w.staged(b"two"), actor="ann", validation_report=PASS)
    before = w.snapshot()
    refused(
        lambda: w.store.promote(old, actor="ann", validation_report=PASS),
        ErrorCode.CONFLICT,
        "The document changed since this staging area was created.",
        head=second.revision_id,
        base=first.revision_id,
    )
    assert w.snapshot() == before


@pytest.mark.parametrize("failure", ["commit", "insert"])
@pytest.mark.parametrize("save", ["import", "promote", "rollback"])
def test_a_failed_save_leaves_rows_and_files_as_they_were(
    w, monkeypatch, failure, save
) -> None:
    if save != "import":
        first = w.first()
        w.store.promote(w.staged(b"two"), actor="ann", validation_report=PASS)
        area = w.staged(b"three")
    before = w.snapshot()

    def boom(*_a, **_k):
        raise RuntimeError("injected")

    owner, name = (Session, "commit") if failure == "commit" else (RevisionRepository, "add")  # fmt: skip
    calls = {
        "import": w.first,
        "promote": lambda: w.store.promote(area, actor="ann", validation_report=PASS),
        "rollback": lambda: w.store.rollback_to(
            w.project, "plate", first.revision_id, actor="ann"
        ),
    }
    monkeypatch.setattr(owner, name, boom)
    with pytest.raises(RuntimeError):
        calls[save]()
    monkeypatch.undo()
    assert w.snapshot() == before
    # The same save works when the fault is gone.
    assert calls[save]().number == (1 if save == "import" else 3)
