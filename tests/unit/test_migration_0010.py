"""Migration 0010 (F36): up, down and up again on a database that holds a project. SQLite, and PostgreSQL when offered."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import inspect, text

from backend.app.database import make_engine, make_session_factory
from backend.app.database.migrate import downgrade, upgrade
from backend.app.database.models import (
    LLMCall,
    Membership,
    Organization,
    Project,
    ProjectSettings,
    User,
)

NEW = {"project_settings", "llm_calls"}


def _round_trip(url: str) -> None:
    upgrade(url, "0009")
    engine = make_engine(url)
    factory = make_session_factory(engine)
    assert not NEW & set(inspect(engine).get_table_names())
    with factory.begin() as s:
        s.add_all([User(id="usr_a", email="a@example.test"), Organization(id="org_a", name="A")])  # fmt: skip
        s.flush()
        s.add(Membership(organization_id="org_a", user_id="usr_a", role="owner"))
        s.add(
            Project(id="proj_a", organization_id="org_a", name="P", created_by="usr_a")
        )
    for _ in range(2):
        upgrade(url, "0010")
        with factory.begin() as s:
            s.add(ProjectSettings(project_id="proj_a", llm_policy={"provider": "x"}))
            s.add(
                LLMCall(
                    id="llm_a", project_id="proj_a", provider="x", model="m",
                    is_local=False, outcome="ok", cost_microusd=5_000_000_000,
                )
            )  # fmt: skip
        with factory() as s:
            assert s.get(LLMCall, "llm_a").cost_microusd == 5_000_000_000
        downgrade(url, "0009")
        assert not NEW & set(inspect(engine).get_table_names())
        with factory() as s:
            assert s.execute(text("SELECT name FROM projects")).scalars().all() == ["P"]
    engine.dispose()


def test_0010_on_sqlite(tmp_path):
    _round_trip(f"sqlite:///{(tmp_path / 'm.sqlite3').as_posix()}")


@pytest.mark.integration
def test_0010_on_postgresql():
    url = os.environ.get("CADSTUDIO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("set CADSTUDIO_TEST_POSTGRES_URL to a scratch database")
    downgrade(url)
    try:
        _round_trip(url)
    finally:
        downgrade(url)
