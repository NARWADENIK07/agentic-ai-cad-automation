"""Migration 0012 (F58): assistant tokens, up, down and up again on a database that holds a request. SQLite, and
PostgreSQL when offered."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import inspect, text

from backend.app.database import make_engine, make_session_factory
from backend.app.database.migrate import downgrade, upgrade
from backend.app.database.models import (
    AgentRequest,
    AssistantToken,
    Conversation,
    Membership,
    Organization,
    Project,
    User,
)


def _columns(engine) -> set[str]:  # noqa: ANN001
    return {c["name"] for c in inspect(engine).get_columns("agent_requests")}


def _round_trip(url: str) -> None:
    upgrade(url, "0011")
    engine = make_engine(url)
    factory = make_session_factory(engine)
    assert "assistant_tokens" not in inspect(engine).get_table_names()
    with factory.begin() as s:
        s.add_all([User(id="usr_a", email="a@example.test"), Organization(id="org_a", name="A")])  # fmt: skip
        s.flush()
        s.add(Membership(organization_id="org_a", user_id="usr_a", role="owner"))
        s.add(
            Project(id="proj_a", organization_id="org_a", name="P", created_by="usr_a")
        )
        s.flush()
        s.add(Conversation(id="conv_a", project_id="proj_a", created_by="usr_a"))
        s.flush()
        s.execute(
            text(
                "INSERT INTO agent_requests (id, project_id, conversation_id, adapter_id, created_by, created_at) "
                "VALUES ('req_a', 'proj_a', 'conv_a', 'mock', 'usr_a', 'now')"
            )
        )
    for _ in range(2):
        upgrade(url, "0012")
        with factory.begin() as s:
            row = s.get(AgentRequest, "req_a")
            assert row.assistant_token_id is None  # an old request is a person's
            s.add(
                AssistantToken(
                    id="ast_a", user_id="usr_a", organization_id="org_a", name="Claude",
                    secret_hash="0" * 64, expires_at="later",
                )
            )  # fmt: skip
            row.assistant_token_id = "ast_a"
        downgrade(url, "0011")
        assert "assistant_token_id" not in _columns(engine)
        assert "assistant_tokens" not in inspect(engine).get_table_names()
        with factory() as s:
            ids = s.execute(text("SELECT id FROM agent_requests")).scalars().all()
            assert ids == ["req_a"]
    engine.dispose()


def test_0012_on_sqlite(tmp_path):
    _round_trip(f"sqlite:///{(tmp_path / 'm.sqlite3').as_posix()}")


@pytest.mark.integration
def test_0012_on_postgresql():
    url = os.environ.get("CADSTUDIO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("set CADSTUDIO_TEST_POSTGRES_URL to a scratch database")
    downgrade(url)
    try:
        _round_trip(url)
    finally:
        downgrade(url)
