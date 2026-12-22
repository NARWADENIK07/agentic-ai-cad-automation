# Architecture (v2 target)

Deliverables C (system architecture), D (technology stack) and K (deployment) of the v2 blueprint. The master plan's architecture rules (§4) and ADRs D-001–D-043 stay in force; this file describes the system they produce and how it grows. Where this file and `CONTRACTS.md` disagree, `CONTRACTS.md` wins.

## 1. Principles (unchanged) and what v2 adds

Unchanged: modular monolith (D-001); the model produces data, registered operations execute (D-002); CAD in its own process (D-003); contracts first (D-005); one UI in two shells (D-006); untrusted content is data; UI → API → services → adapters.

v2 adds four principles:

1. **Surface rule.** A capability is not done until users can reach it through the API and the web app (and the agent where it makes sense). Engine-only features must say so in their spec.
2. **Local-first, server-capable.** The default product is one Windows machine with FreeCAD, SQLite and local files. The same code runs as a team server with PostgreSQL, separate workers and object storage, chosen by configuration, not by a fork.
3. **Measured intelligence.** No new agent capability ships without evaluation numbers from a real model (F36 harness).
4. **No new service without a measured need.** No Redis, broker or microservice until a feature shows a failure that the existing PostgreSQL or process model cannot handle.

## 2. System context

```mermaid
flowchart LR
  user([Engineer]) --> web[Web app<br/>React + TS]
  user --> desk[Desktop app<br/>PySide6 + QtWebEngine]
  user --> fcaddon[FreeCAD Live add-on<br/>F52]
  desk -->|loopback gateway| api
  web -->|HTTPS /api/v1 + WSS| api[API process<br/>FastAPI]
  fcaddon -->|paired device, WSS| api
  api --> svc[Services]
  svc --> agent[Agent<br/>LangGraph]
  agent --> llm[LLM gateway]
  llm --> ollama[(Ollama local)]
  llm -. consent only .-> cloud[(Cloud LLM)]
  svc --> jobs[Job queue]
  jobs --> worker[Worker<br/>in-process today, separate in F55]
  worker --> adapters[CAD adapters]
  adapters --> fc[[FreeCAD process<br/>freecadcmd + runtime]]
  adapters --> onshape[(Onshape API)]
  adapters --> bridge[Bridge adapter]
  bridge -->|outbound WSS| client[Local bridge on user PC] --> fc2[[FreeCAD on user PC]]
  svc --> db[(SQLite / PostgreSQL)]
  svc --> files[(Revision store<br/>local FS / S3 in F55)]
  svc --> vec[(Chroma, optional)]
```

## 3. Component catalogue

Each component lists responsibility, technology, why it exists, communication, dependencies, failure scenarios and testing. "Today" marks what exists; "v2" marks what the roadmap adds.

### 3.1 Web frontend
- **Responsibility**: chat, plan approval, viewers (3D, drawing), projects, documents, revisions, jobs, workflows, settings; v2 adds drawing wizard and editor (F33), intake card (F34), knowledge (F35), assemblies (F43), comparisons (F48), collaboration (F54).
- **Technology**: Vite, React, strict TypeScript, zustand, hand-written primitives, three.js in a lazy chunk, generated API types (D-026).
- **Why**: the main product surface; also embedded by the desktop app.
- **Communication**: REST `/api/v1` with bearer tokens; WebSocket for job events. Never talks to CAD or the database.
- **Dependencies**: API, design system.
- **Failures**: API down → error states with retry; token expiry → refresh; WebSocket drop → reconnect with `after=<sequence>` (exists).
- **Testing**: Vitest units; Playwright against the real API with a stub adapter; axe light and dark; screenshot baselines; v2 adds Windows/Edge and Firefox runs.

### 3.2 Desktop application
- **Responsibility**: host the same web app in a native window; file dialogs; bridge status; v2: supervise a bundled local backend, find FreeCAD, first-run setup, pairing screens (F51).
- **Technology**: PySide6 with QtWebEngine behind a loopback gateway with a three-call channel allowlist (D-031, C17); PyInstaller one-folder (D-043).
- **Why**: Windows users expect an installed app next to their CAD program (MecAgent ships one); local files and local FreeCAD.
- **Communication**: loopback HTTP to its own gateway → API; Qt channel for the allowlisted native calls.
- **Dependencies**: API, FreeCAD on the same machine.
- **Failures**: backend crash → supervisor restart and an error panel; FreeCAD missing or below 1.1 → setup screen and capability messages.
- **Testing**: offscreen Qt tests (exist); v2 Windows CI build and a clean-VM smoke test.

### 3.3 FreeCAD Live add-on (v2, F52)
- **Responsibility**: chat panel inside FreeCAD; sends selection as geometric criteria; applies approved plans to the open document in one transaction; "Save as revision".
- **Technology**: FreeCAD workbench add-on in FreeCAD's own Python and PySide; reuses the `cad_runtime` package (F37).
- **Why**: the live in-CAD mode is MecAgent's core experience; selection context is the fastest way to say "this face".
- **Communication**: paired device credentials and the bridge protocol (C16) over WSS to the API.
- **Dependencies**: desktop app (pairing), API, agent.
- **Failures**: document changed since planning → refuse and re-plan; FreeCAD crash → nothing saved to the project; network loss → panel offline, FreeCAD unaffected.
- **Testing**: logic tests outside FreeCAD; offscreen FreeCAD GUI tests on Linux; Windows acceptance script.

### 3.4 API layer (and the "API gateway" question)
- **Responsibility**: HTTP and WebSocket endpoints, envelopes, auth, idempotency, correlation ids, upload limits.
- **Technology**: FastAPI with Pydantic v2 (D-023), uvicorn with `--ws-max-size 1048576`.
- **Why**: single contract for web, desktop, add-on and scripts.
- **Gateway decision**: **no separate API gateway service.** FastAPI middleware does auth, correlation and limits; a team deployment puts a reverse proxy (Caddy recommended: automatic TLS, simple config) in front for TLS and static caching. A dedicated gateway (Kong, Envoy) adds a service with no feature that needs it.
- **Communication**: calls services only.
- **Failures**: overload → 429 from limits; worker unavailable → jobs stay `queued`; DB unavailable → 503 envelope.
- **Testing**: `tests/api` (envelope over every route, auth on every route, idempotency, cross-organisation denial), OpenAPI snapshot test.

### 3.5 Authentication
- **Responsibility**: accounts, login, refresh rotation, local mode for single-user loopback.
- **Technology**: argon2id, JWT HS256 access tokens, rotating refresh tokens (D-025). v2: invitations and reset (F54), httpOnly refresh cookie, asymmetric keys with rotation, optional TOTP MFA (F56); SSO later.
- **Failures**: token theft window limited by short access TTL and refresh rotation with reuse detection (exists).
- **Testing**: `tests/api/test_auth.py`, security suite.

### 3.6 Authorisation
- **Responsibility**: role → action checks inside an organisation; non-members see `NOT_FOUND`.
- **Technology**: pure role table (`backend/app/auth/permissions.py`), service gate. v2: new actions per feature (`drawing.create`, `drawing.edit`, …), project memberships (F54), approver-differs policy (F49).
- **Testing**: all-routes role tests; cross-organisation tests with real ids.

### 3.7 AI orchestration (agent)
- **Responsibility**: interpret requests, ask for missing values, build CAD-IR, plan, wait for approval, execute through adapters, validate, report. See `AI_AGENT_ARCHITECTURE.md`.
- **Technology**: LangGraph state machine with typed state and a durable checkpointer (D-020, D-021).
- **Why**: bounded, inspectable control flow; pauses survive restarts.
- **Communication**: LLM gateway for language; services for data; adapters only through the execution layer.
- **Failures**: invalid model output → one repair, then `LLM_OUTPUT_INVALID`; execution failure → bounded recovery (2 per step, 3 per run); validation failure → no revision.
- **Testing**: golden suites with the fake provider; F36 live eval; FreeCAD flagship tests.

### 3.8 LLM integration (gateway)
- **Responsibility**: one provider interface; privacy gate; retries; repair; v2: real cloud providers, budgets, usage ledger, vision flag (F36).
- **Technology**: Ollama (local default); Anthropic and OpenAI-compatible providers (F36) via `httpx`.
- **Failures**: provider down → `LLM_UNAVAILABLE` (retryable); budget exhausted → `RATE_LIMITED` with reason; external call without consent → `PERMISSION_DENIED`.
- **Testing**: recorded HTTP fixtures; `ollama` and `cloudllm` markers for live runs.

### 3.9 Agent execution
- **Responsibility**: turn an approved plan into operations, run them on staged copies, recover within bounds, inspect, validate, promote.
- **Technology**: `agent_core/execution/`, `cad_engine/executor/`, revision store.
- **Failures**: process timeout → `EXECUTION_TIMEOUT`; geometry mismatch → `VALIDATION_FAILED`, staged copy discarded.
- **Testing**: MockAdapter for logic; real FreeCAD for acceptance.

### 3.10 CAD engine
- **Responsibility**: operation schemas, registry, FreeCAD runtime, validation and inspection. See `CAD_ENGINE_ARCHITECTURE.md`.
- **Technology**: Pydantic schemas in the app; a runtime script executed by `freecadcmd` (FreeCAD's own Python); v2 `cad_runtime/` package and protocol v2 (F37).
- **Failures**: FreeCAD crash or hang → process killed, error envelope, API unaffected (rule 4 of the master plan).
- **Testing**: schema units; `-m freecad` tests with fresh-process re-inspection.

### 3.11 CAD adapters
- **Responsibility**: one interface (C7) per CAD system; capability reports probed at runtime (C8).
- **Technology**: FreeCAD adapter, mock adapter, Onshape adapter (documented requests only), bridge adapter.
- **Failures**: capability missing → `CAPABILITY_UNSUPPORTED` before any process; licence or session issues → C2 codes.
- **Testing**: conformance suite run against every adapter.

### 3.12 CAD intermediate representation
- **Responsibility**: CAD-neutral design description; parameters with provenance; DAG of features; translation to operations with parity labels.
- **Technology**: Pydantic models and JSON Schemas (`schemas/cad_ir_0.1.json`, `0.2`); v2 adds 0.3 for parts (F38), expressions and tolerances (F45), and the drawing spec C22 (F33).
- **Testing**: unit tests on validation and translation; round-trip tests.

### 3.13 Job processing and background workers
- **Responsibility**: run long work outside HTTP requests with events, cancellation, timeouts.
- **Technology today**: database-backed job table with an in-process queue and worker threads (D-024).
- **v2 (F55)**: a separate `worker` process type claiming jobs from PostgreSQL with `FOR UPDATE SKIP LOCKED` leases and heartbeats. SQLite mode keeps the in-process worker.
- **Why not Celery or RQ**: Celery does not officially support Windows (the target desktop OS) and RQ needs `fork`; both need Redis, a new service. PostgreSQL is already required for any server deployment and is a proven queue at this scale.
- **Failures**: worker crash → lease expires → job requeued or failed by policy; cancel → process tree killed.
- **Testing**: lease and reclaim tests with simulated clocks; chaos test with two workers.

### 3.14 Database
- **Responsibility**: system of record for users, organisations, projects, documents, revisions (metadata), requests, plans, approvals, jobs, audit. See `DATABASE_DESIGN.md`.
- **Technology**: SQLAlchemy 2 + Alembic; SQLite for single-user and tests; PostgreSQL 16 for servers (D-004).
- **Failures**: migration failure → startup refuses; SQLite locked → retries with timeouts (single-user only).
- **Testing**: migrations on SQLite in the default suite, on PostgreSQL in `-m integration` (CI job added in F55).

### 3.15 Vector database
- **Responsibility**: similarity search over project knowledge chunks.
- **Technology**: Chroma as an optional extra, an in-memory store as default fallback; embeddings from Ollama `nomic-embed-text` or the offline hashing embedder (D-037).
- **Justified?** Only as an optional extra. Project corpora are small; **pgvector** is the preferred server option when F55 makes PostgreSQL the server default (one less service, transactional consistency). Decision recorded as an open question; Chroma advisories (L-01) are a further reason.
- **Testing**: gold-set retrieval report (exists).

### 3.16 Object storage
- **Responsibility**: revision files, exports, uploads, previews.
- **Technology today**: local filesystem with checksums and a manifest. v2 (F55): `StorageBackend` interface with local filesystem (default) and S3-compatible backends (MinIO for self-hosting, any S3 service in the cloud).
- **Failures**: checksum mismatch → integrity error, nothing served (exists).

### 3.17 Cache
- **Decision**: **no cache service.** Expensive results are cached as content-addressed artifacts (preview meshes, geometry diffs, drawing previews) keyed by input hashes; `GET /diagnostics/environment` gets a 60 s in-process cache (L-09). Add Redis only if a measured hot path needs it.

### 3.18 Message broker
- **Decision**: **none.** Job events are rows; WebSockets read them (0.2 s polling, D-024). If many viewers make polling costly, PostgreSQL `LISTEN/NOTIFY` is the first step, a broker the last.

### 3.19 Local CAD bridge
- **Responsibility**: let a server reach FreeCAD on a user's PC without inbound ports: outbound WSS, device secret, per-command grants, file transfer with hashes (D-030, C16).
- **v2**: pairing UI (F51), live frames for the add-on (F52).
- **Testing**: real loopback server and client, hostile-bridge tests (exist).

### 3.20 Logging
- **Technology**: structured JSON logs with correlation ids and secret redaction (C4, L-02). v2: log records carry trace ids (F56).
- **Rule**: user-facing messages are safe text; stack traces only in protected logs.

### 3.21 Monitoring
- **Today**: health and diagnostics routes; no metrics.
- **v2 (F56)**: OpenTelemetry traces across API, worker and CAD process launches; Prometheus `/metrics` (protected); optional Grafana dashboards in a Compose `ops` profile. Telemetry is **off** for desktop users unless they opt in (`docs/release/TELEMETRY.md`).

### 3.22 Deployment
See section 5.

## 4. Technology stack decisions

Evaluation criteria: compatibility (Windows, FreeCAD's Python), maintenance, licence, hardware, complexity, cost.

| Layer | Decision | Status | Rationale | Rejected alternatives |
|---|---|---|---|---|
| Web UI | React + TypeScript (Vite) | **Keep** (D-026) | Working app with tests; largest ecosystem; MIT | Rewrite: no reason |
| API | FastAPI + Pydantic v2 | **Keep** (D-023) | Typed contracts shared with schemas; async WebSockets; MIT | Django: heavier, no gain |
| Database | SQLite (single-user), PostgreSQL 16 (server) | **Keep**, make PostgreSQL the server default in F55 | SQLite needs no install on Windows; PostgreSQL gives concurrency, `SKIP LOCKED`, `LISTEN/NOTIFY`, pgvector | MySQL: weaker JSON and queue features |
| Cache / broker | **None** (Redis deferred) | Keep deferred (D-004) | No measured need; Redis has no official Windows build, so it cannot be a desktop dependency anyway | Redis now: a service with no job |
| Background jobs | DB-backed queue; separate worker process on PostgreSQL in F55 | **Extend** | Works on Windows; no new service | Celery (no official Windows support), RQ (fork only), Dramatiq (needs a broker) |
| Agent framework | LangGraph | **Keep** (D-020) | Durable pauses, typed state, bounded loops; MIT | Free-form agent loops: unbounded tool use |
| Local LLM | Ollama | **Keep** as default | Runs on Windows; simple; MIT. Quality on small models is unmeasured (F36). Hardware: 8 GB VRAM or Apple-class memory for 7–8B models; CPU-only is slow | llama.cpp directly: more setup |
| External LLMs | Anthropic + OpenAI-compatible providers behind the gateway | **New** (F36) | Frontier quality for feature-graph drafting and vision; per-project consent and budgets keep privacy and cost controlled | One vendor SDK only: lock-in |
| CAD | FreeCAD **1.1.x** minimum for drawings and assemblies | **Keep** (D-003, D-042) | LGPL-2.1+, used as a separate process (no linking), free for every user | Embedding FreeCAD in the app venv: version conflicts (rule 8) |
| Desktop | PySide6 + QtWebEngine | **Keep** (D-031) | LGPL, same web UI; large (639 MB build) but acceptable | Electron: second runtime, no Python backend in-process; Tauri: Rust toolchain |
| Containers | Docker + Compose | **Keep** (D-042) | Reproducible server; clean-install test exists | Kubernetes: not justified for one-VM deployments |
| CI | GitHub Actions | **Keep and extend** | Free for public repos; add a Windows job, a FreeCAD job (FreeCAD 1.1 AppImage on Ubuntu) and a PostgreSQL job | Self-hosted runners: later, for live-model evals |
| Tracing and metrics | OpenTelemetry | **Adopt in F56** | Vendor-neutral, Python and JS SDKs | Vendor agents: lock-in |
| Dashboards | Prometheus + Grafana | **Optional ops profile** (F56) | Standard for self-hosting; not for desktop users | Always-on: wasted resources on desktops |
| Vector store | Chroma optional; pgvector on servers | **Keep / evaluate** | See 3.15 | Dedicated vector DB service: no scale need |

### 4.1 FreeCAD Python vs application Python

| Fact | Value |
|---|---|
| App Python | 3.11+ required; tested on 3.14 (Linux). Windows: deferred and unverified (no Windows machine now). |
| FreeCAD bundled Python | 3.12.3 in FreeCAD 1.1.4 (Linux Snap, PROGRESS). Windows 1.1.x bundled version: **unverified; deferred**. |
| Rule | Never import FreeCAD into the app venv (CLAUDE rule 8). The app writes `request.json`, starts `freecadcmd` with the runtime, reads `response.json` (C13). |
| Consequence today | The runtime cannot import repository modules, so it grew into one 4,177-line file. |
| v2 (F37) | `cad_runtime/` is a FreeCAD-side package that uses only FreeCAD and the standard library, placed on FreeCAD's `sys.path` by the launcher. A CI job runs `py_compile` on it with the oldest supported FreeCAD-bundled Python, so syntax newer than that interpreter fails CI. The Live add-on (F52) ships the same package inside FreeCAD's `Mod` folder. |
| Data crossing the boundary | JSON only (numbers in mm and degrees, C3). No pickles, no shared objects. |

### 4.2 Licences

FreeCAD LGPL-2.1+ (separate process: no linking obligations; bundling FreeCAD in an installer or image requires shipping its licence and source offer). PySide6/Qt LGPL-3 (dynamic linking; keep Qt libraries replaceable in the one-folder build). LangGraph, FastAPI, React, three.js, zustand MIT; Chroma and RapidOCR Apache-2.0; Ollama MIT; models carry their own licences (for example the Llama community licence). **The project itself has no licence** (README): choosing one is a precondition for distributing F51 installers (BLUEPRINT approval item).

## 5. Deployment architecture

### 5.1 Topologies

| Topology | Who | Components | Data |
|---|---|---|---|
| **A. Local single-user** (default product) | One engineer on Windows | Desktop app → bundled API + in-process worker; FreeCAD 1.1 on the same PC; Ollama optional | SQLite and local files under the user profile |
| **B. Hybrid** | Team server, CAD on users' PCs | Server (Topology C) + desktop app with the local bridge executing on the user's FreeCAD | Server database and storage; files transferred with hashes |
| **C. Team server** | Small team, self-hosted | Caddy (TLS) → `api` (1+), `worker` (1+, F55), PostgreSQL 16, storage (local volume or MinIO/S3), optional `ollama`, optional `ops` profile (otel-collector, Prometheus, Grafana) | PostgreSQL + object storage, nightly backups (F56) |

```mermaid
flowchart TB
  subgraph C[Topology C: team server, one VM, Docker Compose]
    caddy[Caddy TLS] --> api1[api]
    api1 --> pg[(PostgreSQL 16)]
    worker1[worker] --> pg
    worker1 --> fc[[FreeCAD 1.1 in image]]
    api1 --> store[(volume or S3)]
    worker1 --> store
    api1 -.-> oll[ollama, optional]
    otel[otel-collector, optional] --> prom[Prometheus] --> graf[Grafana]
  end
  pc[User PC: desktop app + bridge + FreeCAD] -->|outbound WSS| caddy
```

### 5.2 Environments

| Environment | Purpose | Database | CAD |
|---|---|---|---|
| Dev Linux | Existing development | SQLite | FreeCAD 1.1.4 Snap |
| Dev Windows (deferred, unverified) | Target platform | SQLite | FreeCAD 1.1.x installer |
| CI | Every push | SQLite; PostgreSQL service job (F55) | None in the main job; FreeCAD AppImage job (new) |
| Staging (team server) | Before upgrades | PostgreSQL | Image FreeCAD |
| Production (team server) | Real use | PostgreSQL with backups | Image FreeCAD (1.1.x pinned, decision pending) |

### 5.3 Configuration, secrets, upgrades

- Configuration: `configs/*.yaml` with `CADSTUDIO_*` overrides (exists). Secrets only from the environment or Docker secrets; the desktop app stores provider keys in the OS credential store (F51).
- Upgrades: `VERSION` and `docs/release/VERSIONING.md` (exist); Alembic migrations run at start and refuse on failure; desktop data migrations tested on a copy first.
- Backups (F56): `pg_dump` plus storage sync nightly; documented, tested restore drill.

### 5.4 Why not microservices

The workload is CPU-bound CAD processes and occasional model calls for a handful of users. A modular monolith with a separate worker process type scales by adding workers on the same database. Splitting services would add network failure modes, deployment work and distributed transactions without a feature that needs them (D-001 stands).
