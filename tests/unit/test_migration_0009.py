"""Migration 0009 up, down and up again on a database with rows in every table (F33 Step 4 part 4).

The same function runs on SQLite and, with ``CADSTUDIO_TEST_POSTGRES_URL``, on PostgreSQL. That URL must point at
a throwaway database: the test empties it. ``pytest -s`` prints the before and after comparison.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from backend.app.database import make_engine, make_session_factory
from backend.app.database.migrate import downgrade, upgrade
from backend.app.database.models import DOCUMENT_TYPES
from backend.app.repositories.revision_store import DbRevisionStore
from tests.unit.test_drawing_save import drawing_of, fcstd

NEW_TABLES = {"drawing_specs", "revision_links"}
PASS = {"status": "pass", "checks": []}


def _value(column: sa.Column, k: int) -> Any:
    kind = column.type
    if column.name in ("deleted_at", "retain_until"):
        return None if k == 0 else "2026-01-02T00:00:00+00:00"
    if isinstance(kind, sa.JSON):
        return {"row": k, "text": "Ø8 ± 0,1 'quoted'"}
    if isinstance(kind, sa.Boolean):
        return bool(k)
    if isinstance(kind, sa.Integer):
        return k + 1
    if isinstance(kind, (sa.Float, sa.Numeric)):
        return k + 0.1
    if isinstance(kind, sa.LargeBinary):
        return bytes([k, 0, 255])
    return f"{k}_{column.table.name}_{column.name}"[: getattr(kind, "length", None)]


def fill(engine: sa.Engine) -> int:
    """Two rows in every table of the schema as it is, foreign keys respected. Returns the number of tables."""
    meta = sa.MetaData()
    meta.reflect(engine)
    tables = [t for t in meta.sorted_tables if t.name != "alembic_version"]
    keys: dict[str, list[Any]] = {}
    with engine.begin() as conn:
        for table in tables:
            for k in (0, 1):
                row = {}
                for column in table.columns:
                    target = next(iter(column.foreign_keys), None)
                    # Integer keys are left to the database, so its own numbering goes on afterwards.
                    if column.primary_key and isinstance(column.type, sa.Integer):
                        continue
                    row[column.name] = (
                        keys[target.column.table.name][k]
                        if target is not None
                        else _value(column, k)
                    )
                done = conn.execute(table.insert().values(row))
                keys.setdefault(table.name, []).append(done.inserted_primary_key[0])
        # The head of each document is a real revision, as in the app.
        documents = meta.tables["cad_documents"]
        for k in (0, 1):
            conn.execute(
                documents.update()
                .where(documents.c.id == keys["cad_documents"][k])
                .values(head_revision_id=keys["cad_revisions"][k])
            )
    return len(tables)


def snapshot(engine: sa.Engine) -> dict[str, dict[str, Any]]:
    """Every table: its rows, and its schema (columns, keys, indexes) as the database reports it."""
    inspector = sa.inspect(engine)
    found: dict[str, dict[str, Any]] = {}
    with engine.connect() as conn:
        for name in sorted(inspector.get_table_names()):
            if name == "alembic_version":
                continue
            rows = conn.execute(sa.text(f'SELECT * FROM "{name}"')).mappings()
            found[name] = {
                "rows": sorted(
                    json.dumps(dict(r), sort_keys=True, default=repr) for r in rows
                ),
                "schema": [
                    [(c["name"], str(c["type"]), c["nullable"], c["default"]) for c in inspector.get_columns(name)],
                    inspector.get_pk_constraint(name),
                    sorted(inspector.get_foreign_keys(name), key=str),
                    sorted(inspector.get_unique_constraints(name), key=str),
                    sorted(inspector.get_indexes(name), key=str),
                    sorted(inspector.get_check_constraints(name), key=str),
                ],
            }  # fmt: skip
    return found


def _digest(value: Any) -> str:
    return hashlib.sha256(repr(value).encode()).hexdigest()[:12]


def _without_type(rows: list[str]) -> tuple[list[str], list[str]]:
    """The rows as before 0009, and the ``document_type`` of each."""
    loaded = [json.loads(r) for r in rows]
    types = [r.pop("document_type") for r in loaded]
    return sorted(json.dumps(r, sort_keys=True) for r in loaded), types


def round_trip(url: str, folder: Path, say: Callable[[str], None] = print) -> None:
    """0008 with rows -> 0009 -> a real drawing saved -> 0008 -> 0009, compared at every stop."""
    engine = make_engine(url)
    dialect = engine.dialect.name
    upgrade(url, "0008")
    empty = not snapshot(engine)["projects"]["rows"]
    if empty:
        fill(engine)

    def version() -> str:
        with engine.connect() as conn:
            if dialect == "sqlite":
                assert conn.execute(sa.text("PRAGMA foreign_keys")).scalar_one() == 1
                assert not conn.execute(sa.text("PRAGMA foreign_key_check")).all()
                assert conn.execute(sa.text("PRAGMA integrity_check")).scalar() == "ok"
            return conn.execute(
                sa.text("SELECT version_num FROM alembic_version")
            ).scalar_one()

    def show(stop: str, state: dict[str, dict[str, Any]]) -> None:
        say(f"[{dialect}] {stop}: version {version()}, {len(state)} tables, {sum(len(t['rows']) for t in state.values())} rows")  # fmt: skip
        for name in ("cad_documents", "cad_revisions", *sorted(NEW_TABLES)):
            if name in state:
                rows = state[name]["rows"]
                say(f"    {name}: {len(rows)} rows, content {_digest(rows)}, schema {_digest(state[name]['schema'])}")  # fmt: skip
        rest = {n: t for n, t in state.items() if n not in NEW_TABLES | {"cad_documents", "cad_revisions"}}  # fmt: skip
        say(f"    the other {len(rest)} tables: {sum(len(t['rows']) for t in rest.values())} rows, content and schema {_digest(rest)}")  # fmt: skip

    before = snapshot(engine)
    show("before", before)

    # ---- up: only cad_documents changes, by one column that says "unknown"
    upgrade(url, "0009")
    up = snapshot(engine)
    show("up", up)
    assert set(up) == set(before) | NEW_TABLES
    assert {n: up[n] for n in before if n != "cad_documents"} == {
        n: before[n] for n in before if n != "cad_documents"
    }
    rows, types = _without_type(up["cad_documents"]["rows"])
    assert rows == before["cad_documents"]["rows"]
    assert types == ["unknown"] * len(rows)
    say(f"    compared with before: all rows equal; document_type of {len(types)} documents: {sorted(set(types))}")  # fmt: skip
    if rows:
        for value in ("'sketch'", "NULL"):
            with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
                conn.execute(
                    sa.text(f"UPDATE cad_documents SET document_type = {value}")
                )
        for value in DOCUMENT_TYPES:  # each allowed value is accepted, then undone
            with engine.connect() as conn:
                conn.execute(
                    sa.text(f"UPDATE cad_documents SET document_type = '{value}'")
                )
                conn.rollback()

    # ---- a part and its drawing, saved by the real store
    projects = [json.loads(r) for r in up["projects"]["rows"]]
    project = next((p["id"] for p in projects if not p["deleted_at"]), None)
    added = 0
    if project is not None:
        store = DbRevisionStore(make_session_factory(engine), folder, actor="ann")
        part = store.init_document(
            project, "up_part", fcstd(folder, "part", b"part"), actor="ann"
        )
        store.init_document(
            project,
            "up_drawing",
            fcstd(folder, "drawing", b"drawing"),
            actor="ann",
            validation_report=PASS,
            drawing=drawing_of("up_part", part),
        )
        added = 2
    saved = snapshot(engine)
    show("a part and a drawing saved", saved)
    if added:
        assert len(saved["drawing_specs"]["rows"]) == 1
        assert len(saved["revision_links"]["rows"]) == 1

    # ---- down: the schema of 0008 again; documents and revisions stay, the spec and the link are gone
    downgrade(url, "0008")
    down = snapshot(engine)
    show("down", down)
    assert set(down) == set(before)
    assert {n: t["schema"] for n, t in down.items()} == {
        n: t["schema"] for n, t in before.items()
    }
    kept = _without_type(saved["cad_documents"]["rows"])[0]
    assert down["cad_documents"]["rows"] == kept
    assert len(kept) == len(before["cad_documents"]["rows"]) + added
    for name, table in before.items():
        assert set(table["rows"]) <= set(down[name]["rows"]), name
        if name != "cad_documents":
            assert down[name]["rows"] == saved[name]["rows"], name
    say("    compared with before: same schema, every earlier row equal")

    # ---- up again
    upgrade(url, "0009")
    again = snapshot(engine)
    show("up again", again)
    assert {n: t["schema"] for n, t in again.items()} == {
        n: t["schema"] for n, t in up.items()
    }
    rows, types = _without_type(again["cad_documents"]["rows"])
    assert rows == kept and types == ["unknown"] * len(kept)
    assert not again["drawing_specs"]["rows"] and not again["revision_links"]["rows"]
    say("    compared with the first up: same schema, every document row equal")
    engine.dispose()


def test_up_down_up_with_rows_on_sqlite(tmp_path) -> None:
    url = f"sqlite:///{(tmp_path / 'db.sqlite3').as_posix()}"
    round_trip(url, tmp_path / "store")


@pytest.mark.integration
def test_up_down_up_with_rows_on_postgresql(tmp_path) -> None:
    url = os.environ.get("CADSTUDIO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("set CADSTUDIO_TEST_POSTGRES_URL to a throwaway database")
    downgrade(url)
    try:
        round_trip(url, tmp_path / "store")
    finally:
        downgrade(url)
