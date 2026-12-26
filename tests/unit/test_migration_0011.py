"""Migration 0011 (F36-PG-STATUS): up and down with saved jobs and their events. SQLite, and PostgreSQL when offered."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import insert, inspect, select, text
from sqlalchemy.exc import DBAPIError

from backend.app.database import make_engine, make_session_factory
from backend.app.database.migrate import downgrade, upgrade
from backend.app.database.models import (
    ExecutionJob,
    JobEvent,
    Organization,
    Project,
    User,
)
from backend.app.jobs.states import JobStatus

SHORT = [s.value for s in JobStatus if len(s.value) <= 16]
LONG = [s.value for s in JobStatus if len(s.value) > 16]


def _width(engine) -> int:
    columns = {c["name"]: c for c in inspect(engine).get_columns("execution_jobs")}
    return columns["status"]["type"].length


def _shape(engine) -> tuple:
    i = inspect(engine)
    keys = [
        (f["constrained_columns"], f["referred_table"])
        for f in i.get_foreign_keys("execution_jobs") + i.get_foreign_keys("job_events")
    ]
    return (
        sorted(x["name"] for x in i.get_indexes("execution_jobs")),
        sorted(u["name"] for u in i.get_unique_constraints("execution_jobs")),
        sorted(keys),
        [(c["name"], c["nullable"]) for c in i.get_columns("execution_jobs")],
    )


def _add(factory, statuses: list[str]) -> None:
    with factory.begin() as s:
        for status in statuses:
            s.execute(
                insert(ExecutionJob).values(
                    id=f"job_{status}", project_id="proj_a", status=status
                )
            )
            s.execute(
                insert(JobEvent).values(
                    project_id="proj_a", job_id=f"job_{status}", sequence=1, type="queued"
                )
            )  # fmt: skip


def _saved(factory) -> tuple[list[str], int]:
    with factory() as s:
        jobs = sorted(s.scalars(select(ExecutionJob.status)))
        return jobs, len(list(s.scalars(select(JobEvent.id))))


def _check(url: str) -> None:
    upgrade(url, "0010")
    engine = make_engine(url)
    factory = make_session_factory(engine)
    postgres = engine.dialect.name == "postgresql"
    with factory.begin() as s:
        s.add_all([User(id="usr_a", email="a@example.test"), Organization(id="org_a", name="A")])  # fmt: skip
        s.flush()
        s.add(Project(id="proj_a", organization_id="org_a", name="P", created_by="usr_a"))  # fmt: skip
    _add(factory, SHORT)
    shape = _shape(engine)
    assert _width(engine) == 16
    if postgres:  # the bug itself
        for status in LONG:
            with pytest.raises(DBAPIError, match="too long"):
                _add(factory, [status])

    upgrade(url, "0011")
    assert _width(engine) == 32 and _shape(engine) == shape
    assert _saved(factory) == (sorted(SHORT), len(SHORT))
    downgrade(url, "0010")
    assert _width(engine) == 16 and _shape(engine) == shape
    assert _saved(factory) == (sorted(SHORT), len(SHORT))

    upgrade(url, "0011")
    _add(factory, LONG)
    everything = (sorted(SHORT + LONG), len(SHORT + LONG))
    if (
        postgres
    ):  # a paused job does not fit into the old column: refused, nothing is cut
        with pytest.raises(DBAPIError, match="too long"):
            downgrade(url, "0010")
        assert _width(engine) == 32
    else:
        downgrade(url, "0010")
        upgrade(url, "0011")
        with engine.connect() as c:
            assert c.execute(text("PRAGMA foreign_key_check")).all() == []
    assert _saved(factory) == everything
    engine.dispose()


def test_0011_on_sqlite(tmp_path):
    _check(f"sqlite:///{(tmp_path / 'm.sqlite3').as_posix()}")


@pytest.mark.integration
def test_0011_on_postgresql():
    url = os.environ.get("CADSTUDIO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("set CADSTUDIO_TEST_POSTGRES_URL to a scratch database")
    downgrade(url)
    try:
        _check(url)
    finally:
        engine = make_engine(url)
        with engine.begin() as c:
            if inspect(engine).has_table("execution_jobs"):
                c.execute(text("DELETE FROM job_events"))
                c.execute(text("DELETE FROM execution_jobs"))
        engine.dispose()
        downgrade(url)
