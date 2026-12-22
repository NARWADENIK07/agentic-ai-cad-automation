# F55 — Production platform: durable workers, storage and shared limits

| | |
|---|---|
| Phase | 14 Team and production |
| Milestone | M14 |
| Depends on | F13, F11 |
| Spec depth | outline |
| Branch | `feature/F55-production-platform` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F55` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** Everything runs in one process today: a restart fails running jobs (F13 row), rate limits and the bridge registry are per process (L-08), files live on local disk, scratch documents are never purged (F10–F27 rows). For server deployments add separate worker processes on a durable PostgreSQL queue, a storage interface, shared limits and garbage collection.

**User workflow.**

1. Operators run `api` and one or more `worker` services; jobs survive restarts; files may live in S3-compatible storage.

## 2. Read first

- `backend/app/jobs/`
- `storage/revisions/`
- `backend/app/auth/limiter.py`
- `backend/app/bridge/hub.py`
- ADR D-004, D-024

## 3. Build

### Functional requirements

- Worker process claiming jobs with `SELECT … FOR UPDATE SKIP LOCKED` leases, heartbeats, retry policy for retryable errors, restart reconciliation (resume paused, fail or requeue running by policy).
- `StorageBackend` interface: local filesystem (default) and S3-compatible; revision files, exports and uploads go through it.
- Shared rate limiter and bridge registry in PostgreSQL (SQLite keeps the in-process versions for single-user mode).
- Garbage collection job for scratch documents, staging folders and expired uploads.

### Non-functional requirements

- No Redis or Celery (Celery has no official Windows support; PostgreSQL is already required for servers).
- Single-user desktop mode unchanged (SQLite, in-process).

### Backend tasks

- Worker entry point; lease logic; storage interface; GC job.

### Frontend tasks

- Jobs page shows worker id and attempts.

### CAD integration tasks

- None.

### Database changes

- `execution_jobs` gains `lease_expires_at`, `heartbeat_at`, `attempts`.
- `rate_limit_buckets` (key, window_start, count; PK (key, window_start)).

### API changes

- None (behaviour only).

## 4. Out of scope (do not build)

- Kubernetes manifests.

## 5. Contracts touched

- C10 attempt and worker notes (ADR).

## 6. Tests required

### Unit

- Lease expiry and reclaim; storage interface contract tests.

### Integration

- PostgreSQL: kill a worker mid-job → job requeued or failed by policy; two workers never take the same job.

### End to end

- Compose stack with two workers runs a batch while one is restarted.

### Acceptance criteria

- Chaos test passes on PostgreSQL 16; CI runs the integration suite against PostgreSQL.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with the previous `Fxx-done` tag).
- Surface rule: the capability is reachable from the API and the web app (and the agent where section 3 says so). Engine-only reach needs an explicit line in section 4.
- Real acceptance: anything that touches CAD is proven on real FreeCAD on Linux **and** on the CH-1 Windows machine (deferred, unverified; Linux acceptance is mandatory, see PROGRESS Open issues), inspected in a fresh process. MockAdapter results never count as acceptance.
- `ruff check .`, `ruff format --check .` and (for web changes) `tsc --noEmit` are clean; `docs/openapi.json`, `apps/web/src/services/api-schema.ts` and the capability matrix are regenerated when they change.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADR (if any contract or decision changed), CONTRACTS version bump, CODEMAP, PROGRESS (with evidence in the Tests column), user docs and known limitations updated; committed and tagged.

## 8. Handoff

Record in PROGRESS: evidence per platform (Linux, Windows), measured numbers named in section 6, open issues found, and which later features this unblocks.

## 9. Complexity and risks

Estimated complexity: **L (2 sessions)**.

| Risk | Handling |
|---|---|
| Lease timing bugs | Property tests with simulated clocks. |
