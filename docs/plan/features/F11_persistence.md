# F11 — Persistence, repositories and audit log

| | |
|---|---|
| Phase | 3 Platform |
| Depends on | F10 |
| Spec depth | detailed |
| Branch | `feature/F11-persistence` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F11`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Store projects, documents, revisions, plans, approvals, operations and audit events in a database with project scoping enforced in the repository layer.

## 2. Read first

- `docs/plan/CONTRACTS.md` C4, C9
- `docs/plan/CODEMAP.md` (RevisionStore, AuditSink interfaces)
- `docs/plan/DECISIONS.md` D-004

## 3. Build

- SQLAlchemy 2 models and Alembic migrations for: users, organizations, memberships, projects, cad_documents, cad_revisions, cad_operations, conversations, messages, execution_plans, execution_jobs, job_events, validation_reports, approvals, audit_logs, change_requests, impact_reports. Tables for later features may be empty.
- SQLite is the default for dev and tests. Add a PostgreSQL profile in `docker-compose.yml`.
- Repository layer: every query takes an actor and project scope. No unscoped `get_by_id` for scoped resources.
- DB-backed `RevisionStore` and `AuditSink`. Persist agent runs: plan, approvals, operations, validation reports.
- CAD binaries stay in files; the database stores storage keys, checksums and metadata only.
- Include retention fields and soft-delete where the schema calls for it.

## 4. Out of scope (do not build)

- Authentication (F14)
- API routes (F12)
- Vector storage (F26)

## 5. Contracts touched

Uses C4. Adds table definitions (record them in CODEMAP).

## 6. Tests required

- Migrations apply cleanly on an empty SQLite database and (integration marker) on PostgreSQL
- A repository call with project A's scope cannot read project B's rows
- The agent flagship test persists plan, approval, operations and audit events
- Revision promote writes both file and DB row atomically enough that a crash leaves no orphan DB row (test with an injected failure)

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Existing agent tests still pass with the DB-backed sinks
- [ ] Cross-project read test exists and passes
- [ ] Migration instructions in CODEMAP
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Table list and relationships actually created
- Repository base class and how scoping is enforced
- How to run migrations on both databases

_Not yet written._
