"""F11: migrations, project scoping, DB revision store (atomic promote), DB audit sink."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from backend.app.database import make_engine, make_session_factory
from backend.app.database.migrate import downgrade, upgrade
from backend.app.database.models import (
    SCOPED_TABLES,
    Base,
    CadRevision,
    Organization,
)
from backend.app.auth.permissions import Action  # noqa: E402
from backend.app.repositories import AccountRepository, ProjectRepository, Scope
from backend.app.repositories.audit_sink import DbAuditSink
from backend.app.repositories.revision_store import DbRevisionStore
from backend.app.repositories.runs import (
    ApprovalRepository,
    AuditRepository,
    ConversationRepository,
    DocumentRepository,
    MessageRepository,
    OperationRepository,
    PlanRepository,
    RevisionRepository,
)
from common.errors import CADError, ErrorCode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from exec_support import FLAGSHIP, FLAGSHIP_ANSWERS, IDS, Env  # noqa: E402

from agent_core.graph import resume_approval, resume_request, start_request  # noqa: E402

TABLES = {
    "assistant_tokens",
    "project_settings",
    "llm_calls",
    "users",
    "organizations",
    "memberships",
    "projects",
    "cad_documents",
    "cad_revisions",
    "cad_operations",
    "conversations",
    "messages",
    "execution_plans",
    "execution_jobs",
    "job_events",
    "validation_reports",
    "approvals",
    "audit_logs",
    "change_requests",
    "impact_reports",
    "idempotency_records",
    "agent_requests",
    "auth_sessions",
    "auth_events",
    "bridge_pairings",
    "bridge_devices",
    "bridge_sessions",
    "knowledge_documents",
    "rule_packs",
    "workflows",
    "batch_runs",
    "batch_items",
    "drawing_specs",
    "revision_links",
}
PASS = {"status": "pass", "checks": []}


def sqlite_url(tmp_path: Path) -> str:
    return f"sqlite:///{(tmp_path / 'db.sqlite3').as_posix()}"


@pytest.fixture
def factory(tmp_path):
    url = sqlite_url(tmp_path)
    upgrade(url)
    engine = make_engine(url)
    yield make_session_factory(engine)
    engine.dispose()


@pytest.fixture
def world(factory):
    """Two users, two organizations, one project each."""
    with factory.begin() as s:
        accounts = AccountRepository(s)
        ann, bob = (
            accounts.create_user("ann@example.test"),
            accounts.create_user("bob@example.test"),
        )
        org_a, org_b = (
            accounts.create_organization("A", ann.id),
            accounts.create_organization("B", bob.id),
        )
        proj_a = ProjectRepository(s, ann.id).create(org_a.id, "plates")
        proj_b = ProjectRepository(s, bob.id).create(org_b.id, "brackets")
        return {"ann": ann.id, "bob": bob.id, "a": proj_a.id, "b": proj_b.id}


def fcstd(tmp_path: Path, name: str, content: bytes) -> Path:
    path = tmp_path / "src" / f"{name}.FCStd"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(content)
    return path


# ---------------------------------------------------------------- migrations
def test_migrations_apply_on_empty_sqlite_and_match_models(tmp_path):
    url = sqlite_url(tmp_path)
    upgrade(url)
    engine = make_engine(url)
    assert TABLES <= set(inspect(engine).get_table_names())
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"models and migration disagree: {diff}"
    downgrade(url)
    assert not (TABLES & set(inspect(engine).get_table_names()))
    upgrade(url)  # and up again
    engine.dispose()


def test_every_table_of_a_project_is_registered_as_scoped():
    for name, table in Base.metadata.tables.items():
        assert ("project_id" in table.c) == (name in SCOPED_TABLES), name
    assert set(Base.metadata.tables) == TABLES


@pytest.mark.integration
def test_migrations_apply_on_postgresql():
    url = os.environ.get("CADSTUDIO_TEST_POSTGRES_URL")
    if not url:
        pytest.skip(
            "set CADSTUDIO_TEST_POSTGRES_URL (docker compose --profile postgres up -d)"
        )
    engine = make_engine(url)
    try:
        downgrade(url)
        upgrade(url)
        assert TABLES <= set(inspect(engine).get_table_names())
    finally:
        downgrade(url)
        engine.dispose()


# ---------------------------------------------------------------- scoping
def test_project_scope_requires_membership(factory, world):
    with factory() as s:
        assert [p.id for p in ProjectRepository(s, world["ann"]).list()] == [world["a"]]
        with pytest.raises(CADError) as err:
            ProjectRepository(s, world["ann"]).scope_for(
                world["b"], Action.PROJECT_READ
            )
        assert err.value.code == ErrorCode.NOT_FOUND
        with pytest.raises(CADError) as denied:
            ProjectRepository(s, world["ann"]).create(
                s.scalars(
                    select(Organization.id).where(Organization.name == "B")
                ).one(),
                "x",
            )
        assert denied.value.code == ErrorCode.PERMISSION_DENIED


def test_project_a_scope_cannot_read_project_b_rows(factory, world, tmp_path):
    scope_a, scope_b = Scope("ann", world["a"]), Scope("bob", world["b"])
    with factory.begin() as s:
        conv = ConversationRepository(s, scope_b).create("conv_b", "secret")
        MessageRepository(s, scope_b).add(conv.id, "user", "private")
        PlanRepository(s, scope_b).add("plan_b", "req_b", "h", {"steps": []})
        ApprovalRepository(s, scope_b).add("req_b", "h", "approved", "bob")
        OperationRepository(s, scope_b).add(
            "req_b", {"operation_id": "op_b", "operation": "create_box", "ok": True}
        )
        AuditRepository(s, scope_b).add(
            "aud_b", "req_b", "plan_created", "bob", {}, "2026-01-01T00:00:00+00:00"
        )
        DocumentRepository(s, scope_b)._add(id="doc_b", name="bracket")
    with factory() as s:
        # Same ids, other scope: every read says NOT_FOUND or returns nothing.
        for repo, row_id in (
            (ConversationRepository, "conv_b"),
            (PlanRepository, "plan_b"),
            (DocumentRepository, "doc_b"),
            (AuditRepository, "aud_b"),
        ):
            with pytest.raises(CADError) as err:
                repo(s, scope_a).get(row_id)
            assert err.value.code == ErrorCode.NOT_FOUND
            assert repo(s, scope_a).list() == []
            assert repo(s, scope_b).get(row_id)
        assert (
            MessageRepository(s, scope_a).list() == []
            and len(MessageRepository(s, scope_b).list()) == 1
        )
        assert OperationRepository(s, scope_a).for_request("req_b") == []
        assert ApprovalRepository(s, scope_a).for_request("req_b") == []
        assert DocumentRepository(s, scope_a).find_by_name("bracket") is None
        with pytest.raises(CADError):
            MessageRepository(s, scope_a).add(
                "conv_b", "user", "injected"
            )  # conversation of project B


def test_a_row_cannot_be_written_into_another_project(factory, world):
    with factory() as s, pytest.raises(CADError) as err:
        PlanRepository(s, Scope("ann", world["a"]))._add(
            id="plan_x",
            project_id=world["b"],
            request_id="r",
            plan_hash="h",
            plan={},
            created_by="ann",
        )
    assert err.value.code == ErrorCode.PERMISSION_DENIED


def test_soft_deleted_rows_are_hidden_and_audit_logs_cannot_be_deleted(factory, world):
    scope = Scope("ann", world["a"])
    with factory.begin() as s:
        ConversationRepository(s, scope).create("conv_a", "t")
        AuditRepository(s, scope).add(
            "aud_a", "r", "plan_created", "ann", {}, "2026-01-01T00:00:00+00:00"
        )
    with factory.begin() as s:
        ConversationRepository(s, scope).soft_delete("conv_a")
        with pytest.raises(CADError) as err:
            AuditRepository(s, scope).soft_delete("aud_a")
        assert err.value.code == ErrorCode.INVALID_OPERATION
    with factory() as s:
        assert ConversationRepository(s, scope).list() == []
        assert (
            s.get(type(ConversationRepository.model()), "conv_a").deleted_at is not None
        )  # row kept


def test_repositories_have_no_unscoped_lookup():
    """Guard: repository code never reads a scoped table with ``session.get`` or a bare select."""
    root = Path(__file__).resolve().parents[2] / "backend" / "app" / "repositories"
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name in ("revision_store.py",):
            assert text.count("session.get(") == 1  # the project existence check only
        else:
            assert "session.get(" not in text, path.name


# ---------------------------------------------------------------- revision store
@pytest.fixture
def store(factory, world, tmp_path):
    return DbRevisionStore(factory, tmp_path / "store", actor="ann"), world["a"]


def test_store_init_stage_promote_rollback(store, tmp_path, factory):
    st, proj = store
    r1 = st.init_document(
        proj,
        "plate",
        fcstd(tmp_path, "v1", b"one"),
        actor="ann",
        validation_report=PASS,
        adapter_id="mock",
        operation_ids=["op_1"],
    )
    assert r1.kind == "initial" and r1.number == 1 and r1.validation_status == "pass"
    area = st.stage(proj, "plate")
    (Path(area.working_path)).write_bytes(b"two")
    r2 = st.promote(area, actor="ann", validation_report=PASS)
    assert (r2.number, r2.parent_revision_id, r2.kind) == (2, r1.revision_id, "promote")
    assert not Path(area.directory).exists()
    assert st.revision_path(proj, "plate").read_bytes() == b"two"
    assert st.revision_path(proj, "plate", r1.revision_id).read_bytes() == b"one"
    r3 = st.rollback_to(proj, "plate", r1.revision_id, actor="ann")
    assert (
        r3.kind == "rollback" and r3.rolled_back_to == r1.revision_id and r3.number == 3
    )
    manifest = st.get_manifest(proj, "plate")
    assert [r.number for r in manifest.revisions] == [
        1,
        2,
        3,
    ] and manifest.head_revision_id == r3.revision_id
    with factory() as s:  # the database holds keys and checksums, not file bytes
        row = RevisionRepository(s, Scope("ann", proj)).get(r1.revision_id)
        assert (
            row.storage_key == f"{proj}/plate/revisions/r0001.FCStd"
            and len(row.sha256) == 64
        )


def test_store_rules_match_the_filesystem_store(store, tmp_path):
    st, proj = store
    st.init_document(proj, "plate", fcstd(tmp_path, "a", b"one"), actor="ann")
    with pytest.raises(CADError) as dup:
        st.init_document(proj, "plate", fcstd(tmp_path, "b", b"x"), actor="ann")
    assert dup.value.code == ErrorCode.CONFLICT
    area = st.stage(proj, "plate")
    with pytest.raises(CADError) as unchanged:
        st.promote(area, actor="ann", validation_report=PASS)
    assert unchanged.value.code == ErrorCode.INVALID_OPERATION
    Path(area.working_path).write_bytes(b"two")
    with pytest.raises(CADError) as failed:
        st.promote(
            area, actor="ann", validation_report={"status": "fail", "checks": []}
        )
    assert failed.value.code == ErrorCode.VALIDATION_FAILED
    rec = st.promote(
        area,
        actor="ann",
        validation_report={"status": "fail", "checks": []},
        override_reason="reviewed",
    )
    assert (
        rec.validation_status == "fail" and rec.validation_override_reason == "reviewed"
    )
    stale = st.stage(
        proj, "plate", st.get_manifest(proj, "plate").revisions[0].revision_id
    )
    Path(stale.working_path).write_bytes(b"three")
    with pytest.raises(CADError) as conflict:
        st.promote(stale, actor="ann", validation_report=PASS)
    assert conflict.value.code == ErrorCode.CONFLICT
    with pytest.raises(CADError) as missing:
        st.get_manifest(proj, "nope")
    assert missing.value.code == ErrorCode.DOCUMENT_NOT_FOUND


def test_store_detects_a_tampered_revision_file(store, tmp_path):
    st, proj = store
    st.init_document(proj, "plate", fcstd(tmp_path, "a", b"one"), actor="ann")
    st.revision_path(proj, "plate").write_bytes(b"tampered")
    with pytest.raises(CADError) as err:
        st.revision_path(proj, "plate")
    assert err.value.details["reason"] == "CHECKSUM_MISMATCH"


def test_store_does_not_cross_projects(factory, world, tmp_path):
    st_a = DbRevisionStore(factory, tmp_path / "store", actor="ann")
    st_a.init_document(world["a"], "plate", fcstd(tmp_path, "a", b"one"), actor="ann")
    with pytest.raises(
        CADError
    ) as err:  # same document name in project B does not exist
        st_a.get_manifest(world["b"], "plate")
    assert err.value.code == ErrorCode.DOCUMENT_NOT_FOUND
    with pytest.raises(CADError) as nop:
        st_a.get_manifest("proj_unknown", "plate")
    assert nop.value.code == ErrorCode.NOT_FOUND
    # Same name in B is independent.
    st_a.init_document(world["b"], "plate", fcstd(tmp_path, "b", b"B"), actor="bob")
    assert st_a.revision_path(world["a"], "plate").read_bytes() == b"one"
    assert st_a.revision_path(world["b"], "plate").read_bytes() == b"B"


def _rows(factory, project: str) -> int:
    with factory() as s:
        return len(
            list(
                s.scalars(select(CadRevision).where(CadRevision.project_id == project))
            )
        )


def _revision_files(tmp_path: Path) -> list[str]:
    return sorted(p.name for p in (tmp_path / "store").rglob("r0*.FCStd"))


@pytest.mark.parametrize("failure", ["commit", "insert"])
def test_failed_promote_leaves_no_db_row_and_no_file(
    store, factory, tmp_path, monkeypatch, failure
):
    st, proj = store
    st.init_document(proj, "plate", fcstd(tmp_path, "a", b"one"), actor="ann")
    area = st.stage(proj, "plate")
    Path(area.working_path).write_bytes(b"two")
    assert _rows(factory, proj) == 1 and _revision_files(tmp_path) == ["r0001.FCStd"]

    def boom(*_a, **_k):
        raise RuntimeError("injected failure")

    if failure == "commit":
        monkeypatch.setattr(Session, "commit", boom)
    else:
        monkeypatch.setattr(RevisionRepository, "add", boom)
    with pytest.raises(RuntimeError):
        st.promote(area, actor="ann", validation_report=PASS)
    monkeypatch.undo()
    assert _rows(factory, proj) == 1  # no orphan row
    assert _revision_files(tmp_path) == ["r0001.FCStd"]  # no orphan file either
    assert st.get_manifest(proj, "plate").revisions[0].number == 1
    assert Path(
        area.working_path
    ).is_file()  # staged work survives; promote can be retried
    assert st.promote(area, actor="ann", validation_report=PASS).number == 2


def test_failed_first_import_creates_no_document_row(
    store, factory, tmp_path, monkeypatch
):
    st, proj = store
    monkeypatch.setattr(
        Session,
        "commit",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("injected")),
    )
    with pytest.raises(RuntimeError):
        st.init_document(proj, "plate", fcstd(tmp_path, "a", b"one"), actor="ann")
    monkeypatch.undo()
    with factory() as s:
        assert DocumentRepository(s, Scope("ann", proj)).list() == []
    assert _revision_files(tmp_path) == []
    assert (
        st.init_document(
            proj, "plate", fcstd(tmp_path, "a", b"one"), actor="ann"
        ).number
        == 1
    )


def test_a_crash_after_the_file_write_leaves_only_an_ignorable_orphan_file(
    store, factory, tmp_path
):
    st, proj = store
    st.init_document(proj, "plate", fcstd(tmp_path, "a", b"one"), actor="ann")
    orphan = tmp_path / "store" / proj / "plate" / "revisions" / "r0002.FCStd"
    orphan.write_bytes(
        b"crashed before commit"
    )  # simulates a killed process: file, no row
    assert [r.number for r in st.get_manifest(proj, "plate").revisions] == [1]
    area = st.stage(proj, "plate")
    Path(area.working_path).write_bytes(b"two")
    assert st.promote(area, actor="ann", validation_report=PASS).number == 2
    assert orphan.read_bytes() == b"two"


# ---------------------------------------------------------------- audit sink + agent persistence
def test_db_audit_sink_redacts_scopes_and_projects_run_data(factory, world):
    scope_a, scope_b = Scope("ann", world["a"]), Scope("bob", world["b"])
    sink_a, sink_b = DbAuditSink(factory, scope_a), DbAuditSink(factory, scope_b)
    sink_a.record(
        "req_1",
        "plan_created",
        "agent",
        {
            "plan_id": "plan_1",
            "plan_hash": "h1",
            "plan": {"steps": [1]},
            "api_key": "sk-secret",
        },
    )
    sink_a.record(
        "req_1", "approval_decided", "ann", {"decision": "approved", "plan_hash": "h1"}
    )
    sink_a.record(
        "req_1",
        "operation_attempt",
        "agent",
        {
            "step": 1,
            "operation": "create_box",
            "operation_id": "op_1",
            "attempt": 1,
            "ok": True,
        },
    )
    sink_a.record("req_1", "validation", "agent", {"status": "pass", "sources": []})
    sink_b.record("req_2", "run_finished", "bob", {})
    assert [e.kind for e in sink_a.events("req_1")] == [
        "plan_created",
        "approval_decided",
        "operation_attempt",
        "validation",
    ]
    assert sink_a.events("req_2") == [] and [e.kind for e in sink_b.events()] == [
        "run_finished"
    ]
    assert "sk-secret" not in str(sink_a.events("req_1")[0].data)
    with factory() as s:
        assert PlanRepository(s, scope_a).for_request("req_1")[0].plan == {"steps": [1]}
        assert (
            ApprovalRepository(s, scope_a).for_request("req_1")[0].decision
            == "approved"
        )
        assert (
            OperationRepository(s, scope_a).for_request("req_1")[0].operation
            == "create_box"
        )
        assert PlanRepository(s, scope_b).for_request("req_1") == []


def test_agent_flagship_persists_plan_approval_operations_and_audit(tmp_path):
    os.environ["CADSTUDIO_TEST_DB"] = "1"
    try:
        env = Env(tmp_path)
    finally:
        del os.environ["CADSTUDIO_TEST_DB"]
    first = start_request(env.graph, user_request=FLAGSHIP, **IDS)
    second = resume_request(env.graph, first.request_id, FLAGSHIP_ANSWERS)
    assert second.status == "awaiting_approval"
    done = resume_approval(env.graph, first.request_id, "approve")
    assert done.status == "completed"
    scope = Scope("agent", IDS["project_id"])
    with env.factory() as s:
        plans = PlanRepository(s, scope).for_request(first.request_id)
        assert len(plans) == 1 and plans[0].plan_hash == second.approval["plan_hash"]
        assert [
            a.decision
            for a in ApprovalRepository(s, scope).for_request(first.request_id)
        ] == ["approved"]
        ops = OperationRepository(s, scope).for_request(first.request_id)
        assert [o.operation for o in ops] == [
            "create_sketch",
            "add_pad",
            "add_hole",
        ] and all(o.ok for o in ops)
        kinds = [
            a.kind for a in AuditRepository(s, scope).for_request(first.request_id)
        ]
        assert {
            "plan_created",
            "approval_decided",
            "operation_attempt",
            "validation",
            "run_finished",
        } <= set(kinds)
