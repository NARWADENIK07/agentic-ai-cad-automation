# F56 — Observability, operations and hardening v2

| | |
|---|---|
| Phase | 14 Team and production |
| Milestone | M14 |
| Depends on | F55, F30 |
| Spec depth | outline |
| Branch | `feature/F56-observability-hardening-v2` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F56` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** There is no tracing, metrics, backup or tamper evidence, and several security limits wait for this stage (L-09, L-12, L-22). Add OpenTelemetry, a Prometheus endpoint, an optional Grafana profile, backups with a restore drill, a hash-chained audit log, httpOnly refresh cookies with a CSP, asymmetric JWT keys with rotation, retention purges and optional TOTP MFA.

**User workflow.**

1. Operators enable the `ops` Compose profile and see dashboards; nightly backups; a documented restore drill.

## 2. Read first

- `common/logging.py`
- `backend/app/auth/tokens.py`
- `docs/plan/security/`
- `docker-compose.yml`

## 3. Build

### Functional requirements

- OpenTelemetry traces across API, worker and CAD process launches; metrics (job durations, CAD process time, LLM tokens); OTLP exporter optional.
- `/metrics` for Prometheus (protected); Grafana dashboards in an optional profile.
- Backups: `pg_dump` plus storage sync; restore drill script and test.
- Audit hash chain (`prev_hash`, `entry_hash`) with a verifier.
- Refresh token in an httpOnly cookie; CSP on web and gateway; EdDSA or RS256 keys with rotation.
- Retention purge jobs honouring `retain_until`; TOTP MFA optional.

### Non-functional requirements

- Telemetry off by default for desktop users (TELEMETRY.md promise kept).

### Backend tasks

- Instrumentation; token changes; audit chain; purge jobs.

### Frontend tasks

- Auth flow with cookies; MFA screens.

### CAD integration tasks

- Span around each CAD process.

### Database changes

- `audit_logs` gains `prev_hash`, `entry_hash`; `auth_events` the same; `users` gains `mfa_secret_encrypted`.

### API changes

- Auth cookie behaviour; MFA routes; `/metrics`.

## 4. Out of scope (do not build)

- External penetration test (recommended before a public launch, outside the repo).

## 5. Contracts touched

- C11 auth notes; C2 MFA usage (ADR).

## 6. Tests required

### Unit

- Hash chain verifier; token rotation.

### Integration

- Restore drill on PostgreSQL; tampering detected.

### End to end

- Login with MFA; refresh with cookie; CSP violations none in Playwright.

### Acceptance criteria

- Restore drill passes; L-09, L-12, L-22 closed or narrowed with evidence in KNOWN_LIMITATIONS.md.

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
| Cookie auth breaks the desktop gateway | Gateway tests updated with the change. |
