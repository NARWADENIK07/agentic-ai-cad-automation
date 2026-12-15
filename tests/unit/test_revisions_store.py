"""F05 revision store: staging, promotion, rollback, locks, integrity (no FreeCAD)."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from common.errors import CADError, ErrorCode
from storage.revisions import FilesystemRevisionStore
from storage.revisions.lock import document_lock
from storage.revisions.store import sha256_of

PASS = {"status": "pass", "checks": []}
FAIL = {"status": "fail", "checks": []}
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def store(tmp_path):
    return FilesystemRevisionStore(tmp_path / "ws")


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "input.FCStd"
    path.write_bytes(b"PK-original-bytes")
    return path


@pytest.fixture
def doc(store, source):
    store.init_document("proj1", "plate", source, actor="usr_a")
    return ("proj1", "plate")


def edit(staging, data=b"PK-edited"):
    Path(staging.working_path).write_bytes(data)


def code_of(exc_info) -> ErrorCode:
    return exc_info.value.code


def test_init_copies_and_never_touches_the_source_file(store, source):
    before = source.read_bytes()
    rec = store.init_document("proj1", "plate", source, actor="usr_a")
    assert source.read_bytes() == before
    assert rec.number == 1 and rec.parent_revision_id is None and rec.kind == "initial"
    assert rec.revision_id.startswith("rev_") and rec.file == "revisions/r0001.FCStd"
    assert rec.sha256 == sha256_of(store.revision_path("proj1", "plate"))


def test_init_existing_document_needs_explicit_overwrite(store, doc, source):
    with pytest.raises(CADError) as e:
        store.init_document(*doc, source, actor="usr_a")
    assert code_of(e) == ErrorCode.CONFLICT
    rec = store.init_document(*doc, source, actor="usr_a", overwrite=True)
    m = store.get_manifest(*doc)
    assert (
        rec.kind == "overwrite" and rec.number == 2 and len(m.revisions) == 2
    )  # history kept


def test_failure_mid_operation_leaves_source_revision_byte_identical(store, doc):
    rev_file = store.revision_path(*doc)
    before = rev_file.read_bytes()
    st = store.stage(*doc)
    edit(st, b"half-written garbage")
    store.discard(st, force=True)  # operation failed: roll back
    assert rev_file.read_bytes() == before
    assert not Path(st.directory).exists()
    assert len(store.get_manifest(*doc).revisions) == 1


def test_operations_only_touch_the_staged_copy(store, doc):
    rev_file = store.revision_path(*doc)
    before = rev_file.read_bytes()
    st = store.stage(*doc)
    assert Path(st.working_path).read_bytes() == before
    assert Path(st.working_path) != rev_file
    edit(st)
    assert rev_file.read_bytes() == before


def test_promote_creates_next_revision_with_correct_parent(store, doc):
    first = store.get_manifest(*doc).head_revision_id
    st = store.stage(*doc)
    edit(st)
    rec = store.promote(
        st,
        actor="usr_a",
        validation_report=PASS,
        adapter_id="freecad",
        adapter_version="1.1.4",
        operation_ids=["op_1", "op_2"],
    )
    m = store.get_manifest(*doc)
    assert rec.number == 2 and rec.parent_revision_id == first
    assert m.head_revision_id == rec.revision_id and len(m.revisions) == 2
    assert rec.operation_ids == ["op_1", "op_2"] and rec.adapter_id == "freecad"
    assert rec.validation_status == "pass" and rec.validation_report_ref
    report = json.loads(
        (store.root / "proj1/plate" / rec.validation_report_ref).read_text()
    )
    assert report["status"] == "pass"
    assert store.revision_path(*doc).read_bytes() == b"PK-edited"
    assert not Path(st.directory).exists()


def test_promote_refuses_failed_validation_without_override(store, doc):
    st = store.stage(*doc)
    edit(st)
    for report in (FAIL, None):
        with pytest.raises(CADError) as e:
            store.promote(st, actor="usr_a", validation_report=report)
        assert code_of(e) == ErrorCode.VALIDATION_FAILED
    assert len(store.get_manifest(*doc).revisions) == 1
    rec = store.promote(
        st, actor="usr_a", validation_report=FAIL, override_reason="accepted by lead"
    )
    assert (
        rec.validation_status == "fail"
        and rec.validation_override_reason == "accepted by lead"
    )


def test_promote_rejects_unchanged_and_stale_staging(store, doc):
    st = store.stage(*doc)
    with pytest.raises(CADError) as e:
        store.promote(st, actor="usr_a", validation_report=PASS)
    assert code_of(e) == ErrorCode.INVALID_OPERATION
    other = store.stage(*doc)
    edit(other, b"other")
    store.promote(other, actor="usr_b", validation_report=PASS)
    edit(st)
    with pytest.raises(CADError) as e:
        store.promote(st, actor="usr_a", validation_report=PASS)
    assert code_of(e) == ErrorCode.CONFLICT


def test_discard_with_unsaved_changes_needs_force(store, doc):
    st = store.stage(*doc)
    edit(st)
    with pytest.raises(CADError) as e:
        store.discard(st)
    assert code_of(e) == ErrorCode.CONFLICT and Path(st.directory).exists()
    store.discard(st, force=True)
    clean = store.stage(*doc)
    store.discard(clean)  # unmodified: no force needed
    assert not Path(clean.directory).exists()


def test_advance_staging_replaces_working_copy(store, doc):
    st = store.stage(*doc)
    produced = Path(st.directory) / "documents" / "next.FCStd"
    produced.write_bytes(b"PK-next")
    store.advance_staging(st, produced)
    assert Path(st.working_path).read_bytes() == b"PK-next" and not produced.exists()
    with pytest.raises(CADError) as e:
        store.advance_staging(st, store.root.parent / "evil.FCStd")
    assert code_of(e) == ErrorCode.INVALID_PARAMETERS


def test_rollback_appends_a_new_revision_pointing_at_the_old_one(store, doc):
    first = store.get_manifest(*doc).head_revision_id
    st = store.stage(*doc)
    edit(st)
    second = store.promote(st, actor="usr_a", validation_report=PASS)
    rec = store.rollback_to(*doc, first, actor="usr_a")
    m = store.get_manifest(*doc)
    assert rec.number == 3 and rec.kind == "rollback" and rec.rolled_back_to == first
    assert rec.parent_revision_id == second.revision_id
    assert [r.number for r in m.revisions] == [1, 2, 3]  # append-only
    assert store.revision_path(*doc).read_bytes() == b"PK-original-bytes"
    assert store.revision_path(*doc, second.revision_id).read_bytes() == b"PK-edited"


def test_tampered_revision_file_is_a_checksum_error(store, doc):
    (store.root / "proj1/plate/revisions/r0001.FCStd").write_bytes(b"tampered")
    for call in (
        lambda: store.revision_path(*doc),
        lambda: store.stage(*doc),
        lambda: store.rollback_to(
            *doc, store.get_manifest(*doc).head_revision_id, actor="usr_a"
        ),
    ):
        with pytest.raises(CADError) as e:
            call()
        assert e.value.details["reason"] == "CHECKSUM_MISMATCH"
    assert len(store.get_manifest(*doc).revisions) == 1


def test_missing_document_and_revision(store, doc):
    with pytest.raises(CADError) as e:
        store.stage("proj1", "nothing")
    assert code_of(e) == ErrorCode.DOCUMENT_NOT_FOUND
    with pytest.raises(CADError) as e:
        store.revision_path(*doc, "rev_" + "0" * 32)
    assert code_of(e) == ErrorCode.NOT_FOUND


def test_lock_contention_returns_document_locked(store, doc):
    st = store.stage(*doc)
    edit(st)
    with document_lock(store.root / "proj1/plate/.lock"):
        with pytest.raises(CADError) as e:
            store.promote(st, actor="usr_a", validation_report=PASS)
        assert code_of(e) == ErrorCode.DOCUMENT_LOCKED
        with pytest.raises(CADError) as e:
            store.rollback_to(
                *doc, store.get_manifest(*doc).head_revision_id, actor="usr_a"
            )
        assert code_of(e) == ErrorCode.DOCUMENT_LOCKED
    store.promote(st, actor="usr_a", validation_report=PASS)  # released: works


def test_stale_lock_of_dead_process_is_recovered(store, doc):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lock = store.root / "proj1/plate/.lock"
    import socket

    lock.write_text(
        json.dumps(
            {
                "pid": dead.pid,
                "host": socket.gethostname(),
                "token": "x",
                "created": time.time(),
            }
        )
    )
    st = store.stage(*doc)
    edit(st)
    assert store.promote(st, actor="usr_a", validation_report=PASS).number == 2
    assert not lock.exists()


def test_old_lock_is_stale_by_age(tmp_path):
    lock = tmp_path / ".lock"
    lock.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "host": "other-host",
                "token": "x",
                "created": time.time() - 100,
            }
        )
    )
    with document_lock(lock, stale_after_seconds=10):
        assert lock.exists()
    fresh = tmp_path / "fresh.lock"
    fresh.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "host": "other-host",
                "token": "x",
                "created": time.time(),
            }
        )
    )
    with pytest.raises(CADError) as e:
        with document_lock(fresh, stale_after_seconds=10):
            pass
    assert code_of(e) == ErrorCode.DOCUMENT_LOCKED


def test_killed_process_leaves_no_half_promoted_revision(store, doc, tmp_path):
    st = store.stage(*doc)
    edit(st)
    script = (
        "import os, sys\n"
        "from storage.revisions import FilesystemRevisionStore\n"
        "s = FilesystemRevisionStore(sys.argv[1])\n"
        "s._write_manifest = lambda *a, **k: os._exit(9)  # die after the file is written\n"
        "st = s.stage('proj1', 'plate')\n"
        "open(st.working_path, 'wb').write(b'PK-edited')\n"
        "s.promote(st, actor='usr_a', validation_report={'status': 'pass', 'checks': []})\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(store.root)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    assert proc.returncode == 9
    assert (store.root / "proj1/plate/revisions/r0002.FCStd").exists()  # orphan on disk
    m = store.get_manifest(*doc)
    assert len(m.revisions) == 1  # but never part of history
    assert store.revision_path(*doc).read_bytes() == b"PK-original-bytes"
    # the dead process's lock is recovered, the orphan is replaced, history stays consistent
    again = store.stage(*doc)
    edit(again, b"PK-second-try")
    rec = store.promote(again, actor="usr_a", validation_report=PASS)
    assert (
        rec.number == 2 and store.revision_path(*doc).read_bytes() == b"PK-second-try"
    )
    assert rec.sha256 == sha256_of(store.revision_path(*doc))


@pytest.mark.parametrize(
    "bad", ["..", "../x", "a/b", "a\\b", "", ".hidden", "x" * 81, "/abs"]
)
def test_path_traversal_and_bad_names_rejected(store, doc, bad):
    for project, document in ((bad, "plate"), ("proj1", bad)):
        with pytest.raises(CADError) as e:
            store.stage(project, document)
        assert code_of(e) == ErrorCode.INVALID_PARAMETERS


def test_forged_staging_cannot_escape_the_workspace(store, doc):
    st = store.stage(*doc)
    forged = st.model_copy(update={"staging_id": "../../../etc"})
    with pytest.raises(CADError) as e:
        store.discard(forged, force=True)
    assert code_of(e) == ErrorCode.INVALID_PARAMETERS
    assert Path(st.directory).exists()


def test_symlinked_document_folder_outside_workspace_is_rejected(store, doc, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (store.root / "proj1" / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(CADError) as e:
        store.stage("proj1", "link")
    assert code_of(e) == ErrorCode.INVALID_PARAMETERS
