# F13 — Background jobs and live events

| | |
|---|---|
| Phase | 3 Platform |
| Depends on | F12 |
| Spec depth | detailed |
| Branch | `feature/F13-jobs-events` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F13`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Run agent and CAD work outside request handlers with persisted state transitions, cancellation, and a live event stream.

## 2. Read first

- `docs/plan/CONTRACTS.md` C9, C10, C11
- `docs/plan/DECISIONS.md` D-004
- `docs/plan/CODEMAP.md` (jobs tables, agent graph)

## 3. Build

- `JobQueue` interface and an in-process worker implementation (separate worker process or thread pool) backed by the `execution_jobs` table.
- Job state machine with persisted transitions; cooperative cancellation; per-job timeouts; idempotent creation.
- Events per C10 written to `job_events` and streamed over WebSocket `/api/v1/ws/jobs/{job_id}` (or server-sent events if simpler; record the choice in an ADR). Reconnect with last sequence number.
- The approval interrupt pauses the job as `approval_required` and resumes when the user approves or rejects.
- Decide in an ADR whether Celery and Redis are needed now. Add them only if the in-process queue cannot meet a stated requirement.

## 4. Out of scope (do not build)

- Multi-machine scaling
- UI
- Scheduling and recurring jobs (F27)

## 5. Contracts touched

Implements C10.

## 6. Tests required

- A job moves queued → started → progress → approval_required → completed with events in order
- Cancel stops a running job and leaves the source revision unchanged
- A reconnecting client receives missed events
- A worker crash leaves the job `failed` with diagnostics, not stuck `started`
- A timeout kills the CAD process

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] The API never runs CAD work inside a request handler
- [ ] ADR recorded for the queue choice
- [ ] Event schema documented in CODEMAP
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- How to start the worker and the API together
- Event payload examples
- Queue interface for later swap

_Not yet written._
