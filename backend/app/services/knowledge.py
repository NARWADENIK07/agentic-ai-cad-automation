"""Project knowledge and rule packs (F26, ADR D-037): upload, list, search, delete; rule pack upload and deactivate.

Authority: the database says which documents exist. The vector index is a cache that this service re-fills when it is
missing or was built with another embedder. Text from uploaded files is untrusted data: it is parsed and indexed by
code, returned as quoted passages with citations, and never placed in a prompt or turned into a requirement value.
Audit rows hold counts and ids only: no document text and no query text.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend.app.auth.permissions import Action
from backend.app.core.runtime import ApiRuntime
from backend.app.database.base import utc_now
from backend.app.database.models import KnowledgeDocument, RulePackRow
from backend.app.repositories.base import Scope
from backend.app.repositories.knowledge import (
    KnowledgeDocumentRepository,
    RulePackRepository,
)
from backend.app.repositories.runs import AuditRepository, JobRepository
from backend.app.services import idempotency
from backend.app.services.pagination import Page, paginate
from backend.app.services.projects import ProjectService
from common.errors import CADError, ErrorCode
from common.ids import IdPrefix, new_id, parse_id
from common.logging import redact
from engineering.rule_packs import RulePack, parse_pack
from knowledge_engine.loaders.detect import detect_kind
from knowledge_engine.models import DocumentFacts
from knowledge_engine.pipeline import ingest
from knowledge_engine.retrieval import Retriever
from storage.revisions.paths import ensure_inside

MAX_DOCUMENTS = 200
MAX_RULE_PACK_ROWS = 100
SEARCH_NOTE = (
    "The closest passages in your uploaded documents, ranked by similarity. They may not be the most relevant ones, "
    "and they are reference text, not verified requirements."
)
JOB_KIND = "knowledge_ingest"
INDEX_TIMEOUT_SECONDS = 600.0  # checked between the stages
STAGED_SECONDS = 3600  # an upload without a job is left over after this time
EXT = {"pdf": "pdf", "docx": "docx", "markdown": "md", "text": "txt"}


def clean_name(filename: str) -> str:
    """A display name: last path component, no control characters, at most 200 characters, extension kept."""
    base = re.split(r"[\\/]", filename)[-1]
    base = "".join(ch for ch in base if ch.isprintable()).strip() or "document"
    if len(base) > 200:
        stem, dot, ext = base.rpartition(".")
        base = (
            (stem[: 200 - len(ext) - 1] + "." + ext)
            if dot and len(ext) < 10
            else base[:200]
        )
    return base


def _dir(runtime: ApiRuntime, kind: str, project_id: str) -> Path:
    root = runtime.workspace / kind / project_id
    root.mkdir(parents=True, exist_ok=True)
    return root


def _path(
    runtime: ApiRuntime, kind: str, project_id: str, item_id: str, suffix: str
) -> Path:
    parse_id(item_id, IdPrefix.ARTIFACT)
    return ensure_inside(
        runtime.workspace, _dir(runtime, kind, project_id) / f"{item_id}.{suffix}", kind
    )


def staged_upload(runtime: ApiRuntime, scope: Scope, document_id: str) -> Path:
    """Where an upload waits for its ``knowledge_ingest`` job (F35)."""
    return _path(runtime, "knowledge", scope.project_id, document_id, "upload")


def document_view(row: KnowledgeDocument) -> dict[str, Any]:
    """A document without paths or text."""
    return {
        "id": row.id,
        "project_id": row.project_id,
        "name": row.name,
        "kind": row.kind,
        "size_bytes": row.size_bytes,
        "sha256": row.sha256,
        "chunk_count": row.chunk_count,
        "embedder_id": row.embedder_id,
        "status": row.status,
        "created_by": row.created_by,
        "created_at": row.created_at,
    }


def load_active_packs(runtime: ApiRuntime, scope: Scope) -> list[RulePack]:
    """The project's active rule packs, parsed from their stored files. A file whose hash differs from the row is
    ``INTERNAL_ERROR`` (``details.reason=integrity``): a tampered pack is never evaluated."""
    with runtime.session_factory() as session:
        rows = RulePackRepository(session, scope).active()
    packs: list[RulePack] = []
    for row in rows:
        path = _path(runtime, "rule_packs", scope.project_id, row.id, "yaml")
        data = path.read_bytes() if path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != row.sha256:
            raise CADError(
                ErrorCode.INTERNAL_ERROR,
                "A stored rule pack failed its integrity check.",
                details={"reason": "integrity", "rule_pack_id": row.id},
            )
        packs.append(parse_pack(data))
    return packs


PASSAGES_NOTE = "Closest passages, may not be relevant."


def answer_view(
    runtime: ApiRuntime, scope: Scope, answer: dict[str, Any] | None
) -> dict[str, Any] | None:
    """The answer of a question (F35) with the text of its passages, read from the documents as they are now.

    A passage of a deleted document has ``text: null`` and ``deleted: true``; the sentences of the answer stay.
    """
    if answer is None:
        return None
    wanted = {p["document_id"] for p in answer["passages"]}
    texts: dict[tuple[str, str], str] = {}
    if wanted:
        with runtime.session_factory() as session:
            active = {
                r.id for r in KnowledgeDocumentRepository(session, scope).active()
            }
        for document_id in wanted & active:
            path = _path(
                runtime, "knowledge", scope.project_id, document_id, "chunks.json"
            )
            if path.is_file():
                for c in json.loads(path.read_text(encoding="utf-8")):
                    texts[document_id, c["chunk_id"]] = c["text"]
    passages = []
    for p in answer["passages"]:
        text = texts.get((p["document_id"], p["chunk_id"]))
        passages.append({**p, "text": text, "deleted": text is None})
    return {
        **answer,
        "passages": passages,
        "note": PASSAGES_NOTE if passages and answer["outcome"] != "answered" else None,
    }


class KnowledgeService:
    def __init__(self, runtime: ApiRuntime, actor: str) -> None:
        self.runtime, self.actor = runtime, actor
        self.projects = ProjectService(runtime, actor)

    # ---- helpers --------------------------------------------------------------------
    def _audit(self, scope: Scope, kind: str, **data: Any) -> None:
        with self.runtime.session_factory.begin() as session:
            AuditRepository(session, scope).add(
                new_id(IdPrefix.AUDIT), "", kind, self.actor, redact(data), utc_now()
            )

    def _chunks_path(self, scope: Scope, document_id: str) -> Path:
        return _path(
            self.runtime, "knowledge", scope.project_id, document_id, "chunks.json"
        )

    def _remove_files(
        self, scope: Scope, document_id: str, kind: str | None = None
    ) -> None:
        for suffix in ({EXT[kind]} if kind else set(EXT.values())) | {"chunks.json"}:
            _path(
                self.runtime, "knowledge", scope.project_id, document_id, suffix
            ).unlink(missing_ok=True)

    def _ensure_indexed(self, scope: Scope, rows: list[KnowledgeDocument]) -> list[str]:
        """Make sure every active document is in the index under the current embedder. Returns ids that cannot be searched."""
        from knowledge_engine.models import KnowledgeChunk

        embedder, store = self.runtime.knowledge_backend()
        unsearchable: list[str] = []
        for row in rows:
            key = (scope.project_id, embedder.id, row.id)
            if key in self.runtime._knowledge_ready:
                continue
            if row.embedder_id == embedder.id and store.has_document(
                scope.project_id, embedder.id, row.id
            ):
                self.runtime._knowledge_ready.add(key)
                continue
            path = self._chunks_path(scope, row.id)
            if not path.is_file():
                unsearchable.append(row.id)
                continue
            chunks = [
                KnowledgeChunk.model_validate(c)
                for c in json.loads(path.read_text(encoding="utf-8"))
            ]
            store.delete_document(scope.project_id, row.embedder_id, row.id)
            store.delete_document(scope.project_id, embedder.id, row.id)
            store.add(
                scope.project_id,
                embedder.id,
                chunks,
                embedder.embed_documents([c.text for c in chunks]),
            )
            if row.embedder_id != embedder.id:
                with self.runtime.session_factory.begin() as session:
                    KnowledgeDocumentRepository(session, scope).get(
                        row.id
                    ).embedder_id = embedder.id
            self.runtime._knowledge_ready.add(key)
        return unsearchable

    # ---- documents ------------------------------------------------------------------
    def _check_new(self, scope: Scope, sha: str, waiting: int = 0) -> None:
        """Refuse a file the project has, and one document too many. ``waiting`` uploads are still being indexed."""
        with self.runtime.session_factory() as session:
            repo = KnowledgeDocumentRepository(session, scope)
            existing = repo.by_sha256(sha)
            if existing is not None:
                raise CADError(
                    ErrorCode.CONFLICT,
                    "This file is already in the project's knowledge.",
                    details={"reason": "duplicate", "document_id": existing.id},
                )
            if len(repo.active()) + waiting >= MAX_DOCUMENTS:
                raise CADError(
                    ErrorCode.CONFLICT,
                    f"A project may hold at most {MAX_DOCUMENTS} documents.",
                    details={"reason": "limit_reached"},
                )

    def _indexing(self, scope: Scope) -> list[dict[str, Any]]:
        """Uploads whose job has not ended, oldest first: ``{document_id, job_id, name, sha256}``."""
        with self.runtime.session_factory() as session:
            jobs = JobRepository(session, scope).unfinished()
            return [
                {
                    "job_id": j.id,
                    **{k: j.command[k] for k in ("document_id", "name", "sha256")},
                }
                for j in sorted(jobs, key=lambda j: (j.created_at, j.id))
                if j.kind == JOB_KIND
            ]

    def _drop_left_over(self, scope: Scope, keep: set[str]) -> None:
        """Remove uploads that a stopped server left without a job."""
        for path in _dir(self.runtime, "knowledge", scope.project_id).glob("*.upload"):
            old = time.time() - path.stat().st_mtime > STAGED_SECONDS
            if old and path.stem not in keep:
                path.unlink(missing_ok=True)

    def start_add(
        self, project_id: str, filename: str, data: bytes, key: str | None
    ) -> tuple[dict[str, Any], bool]:
        """Set the file aside and queue a ``knowledge_ingest`` job (F35). Type, size, duplicates and the document limit
        are checked now, the content by the job. The key is saved after the work (CH-4); the checksum stops a second
        copy, also while the first is being indexed."""
        from backend.app.jobs.store import (
            JobStore,
        )  # the jobs package imports this module

        scope = self.projects.scope(project_id, Action.KNOWLEDGE_WRITE)
        name = clean_name(filename)
        sha = hashlib.sha256(data).hexdigest()

        def create() -> tuple[str, dict[str, Any]]:
            detect_kind(data, name)
            waiting = self._indexing(scope)
            self._check_new(scope, sha, len(waiting))
            same = next((w for w in waiting if w["sha256"] == sha), None)
            if same is not None:
                raise CADError(
                    ErrorCode.CONFLICT,
                    "This file is being added to the project's knowledge already.",
                    details={
                        "reason": "duplicate",
                        "document_id": same["document_id"],
                    },
                )
            self._drop_left_over(scope, {w["document_id"] for w in waiting})
            document_id = new_id(IdPrefix.ARTIFACT)
            staged = staged_upload(self.runtime, scope, document_id)
            try:
                staged.write_bytes(data)
                job = JobStore(self.runtime.session_factory).create(
                    scope,
                    request_id=None,
                    command={
                        "action": "start",
                        "document_id": document_id,
                        "name": name,
                        "sha256": sha,
                    },
                    timeout_seconds=INDEX_TIMEOUT_SECONDS,
                    kind=JOB_KIND,
                )
            except BaseException:
                staged.unlink(missing_ok=True)
                raise
            self.runtime.job_queue().submit(job.id)
            return document_id, {
                "document_id": document_id,
                "job_id": job.id,
                "status": "indexing",
                "events_url": f"/api/v1/projects/{project_id}/jobs/{job.id}/events",
                "stream_url": f"/api/v1/ws/jobs/{job.id}",
            }

        return idempotency.run_once(
            self.runtime.session_factory,
            scope.project_id,
            "knowledge.start_add",
            key,
            {"name": name, "sha256": sha},
            create,
        )

    def add(
        self,
        project_id: str,
        filename: str,
        data: bytes,
        *,
        document_id: str | None = None,
        on_stage: Callable[[str], None] = lambda _name: None,
    ) -> dict[str, Any]:
        """Index and store a document now. ``on_stage`` gets ``read``, ``index`` and ``save``, and may raise to stop;
        then nothing is kept."""
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_WRITE)
        name = clean_name(filename)
        self._check_new(scope, hashlib.sha256(data).hexdigest())
        embedder, store = self.runtime.knowledge_backend()
        document_id = document_id or new_id(IdPrefix.ARTIFACT)
        done = ingest(
            scope, document_id, name, data, embedder, store, on_stage
        )  # cleans the index itself on failure
        try:
            on_stage("save")
            _path(
                self.runtime, "knowledge", scope.project_id, document_id, EXT[done.kind]
            ).write_bytes(data)
            self._chunks_path(scope, document_id).write_text(
                json.dumps([c.model_dump(mode="json") for c in done.chunks]),
                encoding="utf-8",
            )
            with self.runtime.session_factory.begin() as session:
                row = KnowledgeDocumentRepository(session, scope)._add(
                    id=document_id,
                    name=name,
                    kind=done.kind,
                    size_bytes=done.size_bytes,
                    sha256=done.sha256,
                    chunk_count=len(done.chunks),
                    embedder_id=done.embedder_id,
                    created_by=self.actor,
                )
                AuditRepository(session, scope).add(
                    new_id(IdPrefix.AUDIT),
                    "",
                    "knowledge.added",
                    self.actor,
                    redact(
                        {
                            "document_id": document_id,
                            "kind": done.kind,
                            "size_bytes": done.size_bytes,
                            "chunks": len(done.chunks),
                        }
                    ),
                    utc_now(),
                )
                view = document_view(row)
        except BaseException:
            store.delete_document(scope.project_id, embedder.id, document_id)
            self._remove_files(scope, document_id)
            raise
        self.runtime._knowledge_ready.add((scope.project_id, embedder.id, document_id))
        return view

    def add_once(
        self, project_id: str, filename: str, data: bytes, key: str | None
    ) -> tuple[dict[str, Any], bool]:
        """``add`` under an ``Idempotency-Key``: the same key and file returns the stored view (``replayed``)."""
        scope = self.projects.scope(
            project_id, Action.KNOWLEDGE_WRITE
        )  # the role is checked before any replay
        body = {
            "name": clean_name(filename),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

        def create() -> tuple[str, dict[str, Any]]:
            view = self.add(project_id, filename, data)
            return view["id"], view

        return idempotency.run_once(
            self.runtime.session_factory,
            scope.project_id,
            "knowledge.add",
            key,
            body,
            create,
        )

    def list(
        self, project_id: str, limit: int, cursor: str | None
    ) -> Page[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        with self.runtime.session_factory() as session:
            rows = KnowledgeDocumentRepository(session, scope).list(limit=500)
            return paginate(
                [document_view(r) for r in rows], lambda r: r["id"], limit, cursor
            )

    def indexing(self, project_id: str) -> list[dict[str, Any]]:
        """Uploads that are still being indexed (F35)."""
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        return [
            {k: w[k] for k in ("document_id", "job_id", "name")}
            for w in self._indexing(scope)
        ]

    def get(self, project_id: str, document_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        with self.runtime.session_factory() as session:
            return document_view(
                KnowledgeDocumentRepository(session, scope).get(document_id)
            )

    def chunks(
        self, project_id: str, document_id: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        """The stored passages of a document, in order. ``cursor`` is the last ordinal returned."""
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        with self.runtime.session_factory() as session:
            KnowledgeDocumentRepository(session, scope).get(
                document_id
            )  # NOT_FOUND for another project's id
        path = self._chunks_path(scope, document_id)
        items = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        start = int(cursor) + 1 if cursor and cursor.isdigit() else 0
        window = items[start : start + limit]
        more = start + limit < len(items)
        return {
            "items": [
                {
                    k: c[k]
                    for k in ("chunk_id", "ordinal", "text", "page", "heading_path")
                }
                for c in window
            ],
            "next_cursor": str(window[-1]["ordinal"]) if more and window else None,
        }

    def delete(self, project_id: str, document_id: str) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_WRITE)
        embedder, store = self.runtime.knowledge_backend()
        with (
            self.runtime.session_factory.begin() as session
        ):  # the database first: it is the authority
            repo = KnowledgeDocumentRepository(session, scope)
            row = repo.get(document_id)
            kind, stored_embedder = row.kind, row.embedder_id
            repo.mark_deleted(document_id)
            AuditRepository(session, scope).add(
                new_id(IdPrefix.AUDIT),
                "",
                "knowledge.removed",
                self.actor,
                {"document_id": document_id},
                utc_now(),
            )
        for embedder_id in {stored_embedder, embedder.id}:
            store.delete_document(scope.project_id, embedder_id, document_id)
            self.runtime._knowledge_ready.discard(
                (scope.project_id, embedder_id, document_id)
            )
        self._remove_files(scope, document_id, kind)
        return {"id": document_id, "deleted": True}

    def search(
        self, project_id: str, query: str, k: int = 5, floor: float = 0.0
    ) -> dict[str, Any]:
        """Extractive answer: the best passages with citations. Never generated text."""
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        embedder, store = self.runtime.knowledge_backend()
        with self.runtime.session_factory() as session:
            rows = KnowledgeDocumentRepository(session, scope).active()
        facts = {
            r.id: DocumentFacts(document_id=r.id, name=r.name, sha256=r.sha256)
            for r in rows
        }
        unsearchable = self._ensure_indexed(scope, rows)
        hits = Retriever(embedder, store).search(scope, query, facts, k=k, floor=floor)
        self._audit(
            scope, "knowledge.searched", hits=len(hits), documents=len(rows), k=k
        )
        out: dict[str, Any] = {
            "hits": [h.model_dump(mode="json") for h in hits],
            "embedder": embedder.id,
            "note": SEARCH_NOTE,
        }
        if unsearchable:
            out["not_searched"] = unsearchable
        return out

    def hints(self, project_id: str, query: str, k: int = 2) -> list[dict[str, Any]]:
        """Passages for the agent's clarification hints. Empty (and silent) when the project has no documents; one audit
        row with counts when there are hits. Never raises for a project without knowledge."""
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        with self.runtime.session_factory() as session:
            rows = KnowledgeDocumentRepository(session, scope).active()
        if not rows:
            return []
        embedder, store = self.runtime.knowledge_backend()
        self._ensure_indexed(scope, rows)
        facts = {
            r.id: DocumentFacts(document_id=r.id, name=r.name, sha256=r.sha256)
            for r in rows
        }
        hits = Retriever(embedder, store).search(
            scope, query, facts, k=k, floor=float(getattr(embedder, "hint_floor", 0.0))
        )
        if hits:
            self._audit(scope, "knowledge.hinted", hits=len(hits), documents=len(rows))
        return [h.model_dump(mode="json") for h in hits]

    def for_question(
        self, project_id: str, question: str, k: int
    ) -> list[dict[str, Any]] | None:
        """The closest passages for a question of the chat (F35); ``None`` when the project has no documents."""
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        with self.runtime.session_factory() as session:
            if not KnowledgeDocumentRepository(session, scope).active():
                return None
        # A passage that shares nothing with the question scores 0 and is no result.
        return [
            h for h in self.search(project_id, question, k)["hits"] if h["score"] > 0
        ]

    # ---- rule packs -----------------------------------------------------------------
    def _pack_view(self, scope: Scope, row: RulePackRow) -> dict[str, Any]:
        view: dict[str, Any] = {
            "id": row.id,
            "project_id": row.project_id,
            "pack_id": row.pack_id,
            "version": row.version,
            "sha256": row.sha256,
            "rule_count": row.rule_count,
            "active": row.active,
            "created_by": row.created_by,
            "created_at": row.created_at,
            "note": "Limits chosen by this project's owners. Checks against them are configured "
            "checks, not compliance.",
        }
        path = _path(self.runtime, "rule_packs", scope.project_id, row.id, "yaml")
        data = path.read_bytes() if path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != row.sha256:
            view["integrity_ok"] = False
            return view
        pack = parse_pack(data)
        view.update(
            integrity_ok=True,
            title=pack.pack.title,
            rules=[r.model_dump(mode="json") for r in pack.rules],
        )
        return view

    def add_rule_pack(self, project_id: str, data: bytes) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_WRITE)
        pack = parse_pack(data)  # INVALID_PARAMETERS before anything is stored
        sha = hashlib.sha256(data).hexdigest()
        pack_row_id = new_id(IdPrefix.ARTIFACT)
        path = _path(self.runtime, "rule_packs", scope.project_id, pack_row_id, "yaml")
        path.write_bytes(data)
        try:
            with self.runtime.session_factory.begin() as session:
                repo = RulePackRepository(session, scope)
                known = [r for r in repo.all() if r.pack_id == pack.pack.id]
                if known and pack.pack.version <= max(r.version for r in known):
                    raise CADError(
                        ErrorCode.CONFLICT,
                        "A rule pack with this id needs a higher version number.",
                        details={
                            "reason": "version_not_newer",
                            "latest": max(r.version for r in known),
                        },
                    )
                if repo.count() >= MAX_RULE_PACK_ROWS:
                    raise CADError(
                        ErrorCode.CONFLICT,
                        f"A project may hold at most {MAX_RULE_PACK_ROWS} rule pack uploads.",
                        details={"reason": "limit_reached"},
                    )
                repo.deactivate_pack(pack.pack.id)
                row = repo._add(
                    id=pack_row_id,
                    pack_id=pack.pack.id,
                    version=pack.pack.version,
                    sha256=sha,
                    rule_count=len(pack.rules),
                    active=True,
                    created_by=self.actor,
                )
                AuditRepository(session, scope).add(
                    new_id(IdPrefix.AUDIT),
                    "",
                    "rules.added",
                    self.actor,
                    redact(
                        {
                            "rule_pack_id": pack_row_id,
                            "pack_id": pack.pack.id,
                            "version": pack.pack.version,
                            "rules": len(pack.rules),
                        }
                    ),
                    utc_now(),
                )
                view_row = row
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return self._pack_view(scope, view_row)

    def add_rule_pack_once(
        self, project_id: str, data: bytes, key: str | None
    ) -> tuple[dict[str, Any], bool]:
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_WRITE)

        def create() -> tuple[str, dict[str, Any]]:
            view = self.add_rule_pack(project_id, data)
            return view["id"], view

        return idempotency.run_once(
            self.runtime.session_factory,
            scope.project_id,
            "rules.add",
            key,
            {"sha256": hashlib.sha256(data).hexdigest()},
            create,
        )

    def list_rule_packs(
        self, project_id: str, active_only: bool = False
    ) -> list[dict[str, Any]]:
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_READ)
        with self.runtime.session_factory() as session:
            repo = RulePackRepository(session, scope)
            rows = repo.active() if active_only else repo.all()
            return [self._pack_view(scope, r) for r in rows]

    def deactivate_rule_pack(
        self, project_id: str, rule_pack_id: str
    ) -> dict[str, Any]:
        scope = self.projects.scope(project_id, Action.KNOWLEDGE_WRITE)
        with self.runtime.session_factory.begin() as session:
            row = RulePackRepository(session, scope).get(rule_pack_id)
            row.active = False
            AuditRepository(session, scope).add(
                new_id(IdPrefix.AUDIT),
                "",
                "rules.deactivated",
                self.actor,
                {"rule_pack_id": rule_pack_id, "pack_id": row.pack_id},
                utc_now(),
            )
        with self.runtime.session_factory() as session:
            return self._pack_view(
                scope, RulePackRepository(session, scope).get(rule_pack_id)
            )
