"""Process-wide objects the API needs (F12): database, workspace, adapters, model gateway.

Nothing is created at import time. ``create_app`` takes an ``ApiRuntime`` (tests) or a
factory; the default factory builds one from the environment on the first request:

* database: ``CADSTUDIO_DATABASE_URL`` or ``output/cadstudio.sqlite3``, migrated on start
* workspace: ``CADSTUDIO_API_WORKSPACE`` or ``output/api``
* adapters: ``BUILTIN_ADAPTERS`` (connected lazily, on first use)
* model: ``llm_gateway.build_gateway()`` (configs/model_providers.yaml), built per request; a project may choose
  another entry of that file (F36, ``services/model_access.py``)
* jobs: one in-process queue (F13), created on first use; ``close()`` stops it

Authentication (F14): ``CADSTUDIO_AUTH_MODE`` = ``required`` (default: every route needs a bearer
token) or ``local`` (single-user desktop mode: no token, but only loopback clients are served and
only the local actor exists). ``CADSTUDIO_AUTH_SECRET`` signs access tokens (else a random secret is
kept in ``<workspace>/auth_secret``); ``CADSTUDIO_REGISTRATION=closed`` disables ``/auth/register``.
"""

from __future__ import annotations

import importlib
import os
import secrets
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
from backend.app.auth.service import AuthService, AuthSettings
from cad_adapters.base import AdapterConfig, AdapterRegistry, CADAdapter
from common.config import Tolerances
from common.errors import CADError, ErrorCode
from agent_core.graph import sqlite_checkpointer
from llm_gateway import (
    LLMGateway,
    LLMProvider,
    ProvidersConfig,
    build_gateway,
    build_provider,
    load_providers_config,
)

LOCAL_ACTOR = "usr_local"
LOCAL_ORG = "org_local"
BRIDGE_ADAPTER = "bridge"  # F19: ``bridge`` or ``bridge:<device id>``; resolved per user, never registered
WORKSPACE_ENV = "CADSTUDIO_API_WORKSPACE"
AUTH_MODE_ENV = "CADSTUDIO_AUTH_MODE"
AUTH_SECRET_ENV = "CADSTUDIO_AUTH_SECRET"
REGISTRATION_ENV = "CADSTUDIO_REGISTRATION"
AUTH_MODES = ("required", "local")
DEFAULT_WORKSPACE = "output/api"
DEFAULT_ADAPTER = "freecad"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 500 * 1024 * 1024

# adapter id -> (module, class); imported lazily, by name.
BUILTIN_ADAPTERS = {
    "freecad": ("cad_adapters.freecad", "FreeCADAdapter"),
    "freecad_live": ("cad_adapters.freecad_live", "FreeCADLiveAdapter"),
    "mock": ("cad_adapters.mock", "MockAdapter"),
    "onshape": ("cad_adapters.onshape", "OnshapeAdapter"),
}


@dataclass
class ApiRuntime:
    session_factory: sessionmaker[Session]
    workspace: Path
    adapters: AdapterRegistry
    # The server's default model. Project work goes through ``services.model_access.gateway_for`` (F36), never this.
    gateway_factory: Callable[[], LLMGateway] = build_gateway
    default_adapter: str = DEFAULT_ADAPTER
    max_upload_bytes: int = MAX_UPLOAD_BYTES
    max_unpacked_bytes: int = MAX_UNPACKED_BYTES
    _connected: dict[str, CADAdapter] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    job_workers: int = 2
    job_timeout_seconds: float = 900.0
    schedule_tick_seconds: float = 5.0  # F27: how often deferred jobs are checked
    tolerances: Tolerances = field(
        default_factory=Tolerances
    )  # F22: comparison tolerances for conversion round trips
    change_call_timeout_seconds: float = (
        30.0  # F21: cap for each CAD process of a change request (D-032)
    )
    event_poll_seconds: float = 0.2
    queue: Any = None  # a ``JobQueue``; created on first use unless a test sets one
    _checkpointer: Any = None
    auth_mode: str = "required"  # "required" | "local" (see module doc)
    auth_settings: AuthSettings | None = (
        None  # None: a random per-process secret (tokens die with the process)
    )
    _auth: AuthService | None = None
    _assistants: Any = None
    bridge_options: dict[str, Any] = field(
        default_factory=dict
    )  # F19: ``BridgeHub``/``BridgeService`` keyword arguments (tests)
    _bridge: Any = None
    knowledge_embedder: Any = (
        None  # F26: an ``Embedder``; None builds one from the environment on first use
    )
    knowledge_store: Any = None  # F26: a ``VectorStore``; None builds Chroma (or an in-memory store without the package)
    measured_shapes: dict[tuple[str, str], dict[str, Any]] = field(
        default_factory=dict
    )  # F33: (revision id, adapter id) -> ``inspect_shape`` data; revisions never change
    # F33 (D-053): how many parts are measured in requests at the same time, and how long another one waits.
    measure_slots: threading.BoundedSemaphore = field(
        default_factory=lambda: threading.BoundedSemaphore(2)
    )
    measure_wait_seconds: float = 5.0
    # F36: the models a project may choose from, and how one is built.
    providers_config: Callable[[], ProvidersConfig] = load_providers_config
    provider_factory: Callable[[str, ProvidersConfig], LLMProvider] = build_provider
    measure_timeout_seconds: float = 30.0  # the whole measurement
    _knowledge_ready: set[tuple[str, str, str]] = field(
        default_factory=set
    )  # (project, embedder, document) known indexed

    def __post_init__(self) -> None:
        self.workspace = self.workspace.resolve()
        if self.auth_mode not in AUTH_MODES:
            raise CADError(
                ErrorCode.INVALID_PARAMETERS, f"auth_mode must be one of {AUTH_MODES}."
            )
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

    def knowledge_backend(self) -> tuple[Any, Any]:
        """``(embedder, store)`` for project knowledge (F26), built on first use.

        Embedder: ``CADSTUDIO_KNOWLEDGE_EMBEDDER`` = ``ollama`` (default; model ``CADSTUDIO_KNOWLEDGE_MODEL``, default
        ``nomic-embed-text``, local server only, ADR D-037) or ``hashing`` (lexical, no dependency, offline). Store: Chroma under
        ``<workspace>/knowledge/_index`` when ``chromadb`` imports, else an in-memory store that the service re-fills from
        the stored chunks.
        """
        with self._lock:
            if self.knowledge_embedder is None:
                from knowledge_engine.embeddings import HashingEmbedder, OllamaEmbedder

                kind = (
                    os.environ.get("CADSTUDIO_KNOWLEDGE_EMBEDDER", "ollama")
                    .strip()
                    .lower()
                )
                if kind == "ollama":
                    self.knowledge_embedder = OllamaEmbedder(
                        model=os.environ.get(
                            "CADSTUDIO_KNOWLEDGE_MODEL", "nomic-embed-text"
                        )
                    )
                elif kind == "hashing":
                    self.knowledge_embedder = HashingEmbedder()
                else:
                    raise CADError(
                        ErrorCode.INVALID_PARAMETERS,
                        "CADSTUDIO_KNOWLEDGE_EMBEDDER must be hashing or ollama.",
                    )
            if self.knowledge_store is None:
                from knowledge_engine.vector_store import (
                    ChromaVectorStore,
                    InMemoryVectorStore,
                )

                try:
                    self.knowledge_store = ChromaVectorStore(
                        self.workspace / "knowledge" / "_index"
                    )
                except CADError:
                    self.knowledge_store = InMemoryVectorStore()
            return self.knowledge_embedder, self.knowledge_store

    def auth(self) -> AuthService:
        """The authentication service (created on first use)."""
        with self._lock:
            if self._auth is None:
                settings = self.auth_settings or AuthSettings(
                    secret=secrets.token_urlsafe(48)
                )
                self._auth = AuthService(self.session_factory, settings)
            return self._auth

    def assistants(self) -> Any:
        """The assistant tokens (F58, ``AssistantTokenService``), created on first use."""
        with self._lock:
            if self._assistants is None:
                from backend.app.auth.assistants import AssistantTokenService

                self._assistants = AssistantTokenService(self.session_factory)
            return self._assistants

    def bridge(self) -> Any:
        """The local-CAD-bridge hub (F19), created on first use. ``hub.service`` holds the pairing and device rules."""
        with self._lock:
            if self._bridge is None:
                from backend.app.bridge import (
                    BridgeHub,
                    BridgeService,
                )  # local: keeps import time small

                options = dict(self.bridge_options)
                clock = options.pop("clock", None)
                service = BridgeService(
                    self.session_factory,
                    clock=clock,
                    attempts=(
                        self.auth_settings.rate_limit if self.auth_settings else 10
                    ),
                    window_seconds=(
                        self.auth_settings.rate_window_seconds
                        if self.auth_settings
                        else 60.0
                    ),
                )
                self._bridge = BridgeHub(service, self.workspace, **options)
            return self._bridge

    def bridge_adapter(
        self, actor: str, project_id: str, adapter_id: str
    ) -> CADAdapter:
        """The adapter for ``bridge`` or ``bridge:<device id>``: the caller's own device, never anyone else's.

        No device online gives an adapter that fails with a retryable ``SESSION_UNAVAILABLE`` on its first call.
        """
        from backend.app.bridge import RemoteBridgeAdapter

        hub = self.bridge()
        _, _, named = adapter_id.partition(":")
        if named:
            hub.service.get_device(actor, named)  # NOT_FOUND unless it is the caller's
            device_id: str | None = named
        else:
            online = sorted(hub.online_devices(actor))
            if len(online) > 1:
                raise CADError(
                    ErrorCode.INVALID_PARAMETERS,
                    "More than one of your bridges is online. Name one as bridge:<device id>.",
                    details={"devices": online},
                )
            device_id = online[0] if online else None
        return RemoteBridgeAdapter(
            hub, user_id=actor, project_id=project_id, device_id=device_id
        )

    def job_queue(self) -> Any:
        """The job queue (``backend.app.jobs.JobQueue``). The first call creates the in-process
        queue and recovers jobs a previous process left behind."""
        with self._lock:
            if self.queue is None:
                from backend.app.jobs import (
                    InProcessJobQueue,
                )  # local: jobs imports this module

                self.queue = InProcessJobQueue(
                    self,
                    max_workers=self.job_workers,
                    default_timeout_seconds=self.job_timeout_seconds,
                    schedule_tick_seconds=self.schedule_tick_seconds,
                )
                self.queue.recover()
            return self.queue

    def close(self) -> None:
        """Stop the queue (running segments finish; queued ones stay ``queued`` for the next start)."""
        with self._lock:
            queue, self.queue = self.queue, None
            hub, self._bridge = self._bridge, None
        if hub is not None:
            hub.close_all()
        if queue is not None:
            queue.shutdown(wait=True)

    @staticmethod
    def is_bridge(adapter_id: str) -> bool:
        return adapter_id == BRIDGE_ADAPTER or adapter_id.startswith(
            BRIDGE_ADAPTER + ":"
        )

    def adapter(self, adapter_id: str) -> CADAdapter:
        """The adapter, connected on first use. ``CADError`` if it is unknown or cannot connect."""
        with self._lock:
            if adapter_id in self._connected:
                return self._connected[adapter_id]
            adapter = self.adapters.get(adapter_id)
            result = adapter.connect(
                AdapterConfig(
                    workspace_root=str(self.workspace / "cad"), timeout_seconds=120
                )
            )
            if not result.ok:
                error = result.error
                raise CADError(
                    ErrorCode(error.code) if error else ErrorCode.SESSION_UNAVAILABLE,
                    error.message if error else "The CAD adapter could not connect.",
                    retryable=error.retryable if error else None,
                )
            self._connected[adapter_id] = adapter
            return adapter

    def isolated_adapter(self, adapter_id: str, workspace: Path) -> CADAdapter:
        """A new adapter connected to ``workspace`` only (F33: each drawing build has its own)."""
        adapter = self.adapters.create(adapter_id)
        result = adapter.connect(
            AdapterConfig(workspace_root=str(workspace), timeout_seconds=120)
        )
        if not result.ok:
            error = result.error
            raise CADError(
                ErrorCode(error.code) if error else ErrorCode.SESSION_UNAVAILABLE,
                error.message if error else "The CAD adapter could not connect.",
                retryable=error.retryable if error else None,
            )
        return adapter


def builtin_registry() -> AdapterRegistry:
    registry = AdapterRegistry()
    for adapter_id, (module, cls) in BUILTIN_ADAPTERS.items():
        registry.register(
            adapter_id, lambda m=module, c=cls: getattr(importlib.import_module(m), c)()
        )
    return registry


def ensure_local_actor(factory: sessionmaker[Session]) -> None:
    """Create the single local user, its organization and membership if missing."""
    with factory.begin() as session:
        if session.get(User, LOCAL_ACTOR) is None:
            session.add(
                User(
                    id=LOCAL_ACTOR,
                    email="local@cadstudio.local",
                    display_name="Local user",
                )
            )
        if session.get(Organization, LOCAL_ORG) is None:
            session.add(Organization(id=LOCAL_ORG, name="Local"))
        session.flush()
        if (
            session.scalars(
                select(Membership).where(
                    Membership.organization_id == LOCAL_ORG,
                    Membership.user_id == LOCAL_ACTOR,
                )
            ).first()
            is None
        ):
            session.add(
                Membership(organization_id=LOCAL_ORG, user_id=LOCAL_ACTOR, role="owner")
            )


def _signing_secret(workspace: Path) -> str:
    """``CADSTUDIO_AUTH_SECRET`` or a random secret kept (owner-only) in the workspace."""
    configured = os.environ.get(AUTH_SECRET_ENV)
    if configured:
        return configured
    path = workspace / "auth_secret"
    if not path.is_file():
        workspace.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            handle.write(secrets.token_urlsafe(48))
    return path.read_text().strip()


def runtime_from_environment() -> ApiRuntime:
    url = default_database_url()
    upgrade(url)
    factory = make_session_factory(make_engine(url))
    mode = os.environ.get(AUTH_MODE_ENV, "required").strip().lower()
    if mode == "local":
        ensure_local_actor(
            factory
        )  # the single-user desktop mode only; never created in "required" mode
    workspace = Path(os.environ.get(WORKSPACE_ENV) or DEFAULT_WORKSPACE)
    return ApiRuntime(
        session_factory=factory,
        workspace=workspace,
        adapters=builtin_registry(),
        auth_mode=mode,
        auth_settings=AuthSettings(
            secret=_signing_secret(workspace.resolve()),
            registration_open=os.environ.get(REGISTRATION_ENV, "open").lower()
            != "closed",
        ),
    )
