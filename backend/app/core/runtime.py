"""Process-wide objects the API needs (F12): database, workspace, adapters, model gateway.

Nothing is created at import time. ``create_app`` takes an ``ApiRuntime`` (tests) or a
factory; the default factory builds one from the environment on the first request:

* database: ``CADSTUDIO_DATABASE_URL`` or ``output/cadstudio.sqlite3``, migrated on start
* workspace: ``CADSTUDIO_API_WORKSPACE`` or ``output/api``
* adapters: ``freecad`` and ``mock`` (connected lazily, on first use)
* model: ``llm_gateway.build_gateway()`` (configs/model_providers.yaml), built per request
* jobs: one in-process queue (F13), created on first use; ``close()`` stops it

``LOCAL_ACTOR`` is the one actor until F14 brings authentication.
"""

from __future__ import annotations

import importlib
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from backend.app.database import make_engine, make_session_factory
from backend.app.database.migrate import upgrade
from backend.app.database.models import Membership, Organization, User
from backend.app.database.session import default_database_url
from cad_adapters.base import AdapterConfig, AdapterRegistry, CADAdapter
from common.errors import CADError, ErrorCode
from agent_core.graph import sqlite_checkpointer
from llm_gateway import LLMGateway, build_gateway

LOCAL_ACTOR = "usr_local"
LOCAL_ORG = "org_local"
WORKSPACE_ENV = "CADSTUDIO_API_WORKSPACE"
DEFAULT_WORKSPACE = "output/api"
DEFAULT_ADAPTER = "freecad"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 500 * 1024 * 1024

# adapter id -> (module, class); imported lazily, by name.
BUILTIN_ADAPTERS = {"freecad": ("cad_adapters.freecad", "FreeCADAdapter"), "mock": ("cad_adapters.mock", "MockAdapter")}


@dataclass
class ApiRuntime:
    session_factory: sessionmaker[Session]
    workspace: Path
    adapters: AdapterRegistry
    gateway_factory: Callable[[], LLMGateway] = build_gateway
    default_adapter: str = DEFAULT_ADAPTER
    max_upload_bytes: int = MAX_UPLOAD_BYTES
    max_unpacked_bytes: int = MAX_UNPACKED_BYTES
    _connected: dict[str, CADAdapter] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    job_workers: int = 2
    job_timeout_seconds: float = 900.0
    event_poll_seconds: float = 0.2
    queue: Any = None  # a ``JobQueue``; created on first use unless a test sets one
    _checkpointer: Any = None

    def __post_init__(self) -> None:
        self.workspace = self.workspace.resolve()
        for sub in ("cad", "store", "artifacts", "uploads"):
            (self.workspace / sub).mkdir(parents=True, exist_ok=True)

    @property
    def checkpoint_path(self) -> Path:
        return self.workspace / "checkpoints.sqlite3"

    def ping_database(self) -> None:
        """Raises if the database cannot be queried."""
        with self.session_factory() as session:
            session.execute(text("SELECT 1"))

    def checkpointer(self) -> Any:
        """One SQLite checkpointer for all runs (a pause survives a restart)."""
        with self._lock:
            if self._checkpointer is None:
                self._checkpointer = sqlite_checkpointer(self.checkpoint_path)
            return self._checkpointer

    def job_queue(self) -> Any:
        """The job queue (``backend.app.jobs.JobQueue``). The first call creates the in-process
        queue and recovers jobs a previous process left behind."""
        with self._lock:
            if self.queue is None:
                from backend.app.jobs import InProcessJobQueue  # local: jobs imports this module

                self.queue = InProcessJobQueue(self, max_workers=self.job_workers,
                                               default_timeout_seconds=self.job_timeout_seconds)
                self.queue.recover()
            return self.queue

    def close(self) -> None:
        """Stop the queue (running segments finish; queued ones stay ``queued`` for the next start)."""
        with self._lock:
            queue, self.queue = self.queue, None
        if queue is not None:
            queue.shutdown(wait=True)

    def adapter(self, adapter_id: str) -> CADAdapter:
        """The adapter, connected on first use. ``CADError`` if it is unknown or cannot connect."""
        with self._lock:
            if adapter_id in self._connected:
                return self._connected[adapter_id]
            adapter = self.adapters.get(adapter_id)
            result = adapter.connect(AdapterConfig(workspace_root=str(self.workspace / "cad"), timeout_seconds=120))
            if not result.ok:
                error = result.error
                raise CADError(
                    ErrorCode(error.code) if error else ErrorCode.SESSION_UNAVAILABLE,
                    error.message if error else "The CAD adapter could not connect.",
                    retryable=error.retryable if error else None,
                )
            self._connected[adapter_id] = adapter
            return adapter


def builtin_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    for adapter_id, (module, cls) in BUILTIN_ADAPTERS.items():
        registry.register(adapter_id, lambda m=module, c=cls: getattr(importlib.import_module(m), c)())
    return registry


def ensure_local_actor(factory: sessionmaker[Session]) -> None:
    """Create the single local user, its organization and membership if missing."""
    with factory.begin() as session:
        if session.get(User, LOCAL_ACTOR) is None:
            session.add(User(id=LOCAL_ACTOR, email="local@cadstudio.local", display_name="Local user"))
        if session.get(Organization, LOCAL_ORG) is None:
            session.add(Organization(id=LOCAL_ORG, name="Local"))
        session.flush()
        if session.scalars(select(Membership).where(
                Membership.organization_id == LOCAL_ORG, Membership.user_id == LOCAL_ACTOR)).first() is None:
            session.add(Membership(organization_id=LOCAL_ORG, user_id=LOCAL_ACTOR, role="owner"))


def runtime_from_environment() -> ApiRuntime:
    url = default_database_url()
    upgrade(url)
    factory = make_session_factory(make_engine(url))
    ensure_local_actor(factory)
    return ApiRuntime(
        session_factory=factory,
        workspace=Path(os.environ.get(WORKSPACE_ENV) or DEFAULT_WORKSPACE),
        adapters=builtin_registry(),
    )
