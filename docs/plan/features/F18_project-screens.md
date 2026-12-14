# F18 — Project, document, revision, job and settings screens (Milestone M3)

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F17 |
| Spec depth | outline |
| Branch | `feature/F18-project-screens` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F18`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M3 Web product.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

Complete the web product: dashboard, document and revision browser, jobs, knowledge placeholder, settings and diagnostics, audit viewer. Reaches Milestone M3.

## 2. Read first

- `docs/plan/DESIGN_SYSTEM.md`
- `docs/openapi.json`
- `docs/plan/CODEMAP.md`

## 3. Build

- Dashboard: recent projects, documents, recent jobs, system health.
- Document manager and revision browser with a parameter diff between revisions; promote and rollback actions with confirmation.
- Jobs list with live status, cancel, logs.
- Settings and diagnostics: adapters and capabilities, model provider with a privacy indicator (local vs cloud), CAD paths, doctor results.
- Audit log viewer with filters. Organization and member management basics.

## 4. Out of scope (do not build)

- Knowledge base UI (F26)
- Automation library UI (F27)

## 5. Contracts touched

Consumes existing API contracts.

## 6. Tests required

- Playwright for each screen's primary flow
- Authorization visibility: viewer role sees no destructive actions
- axe and screenshots in light/dark

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Milestone M3 recorded in PROGRESS.md
- [ ] DESIGN_SYSTEM §12 checklist completed for each screen
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Screen map and routes
- Role-based visibility rules

_Not yet written._
