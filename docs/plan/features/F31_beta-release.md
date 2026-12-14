# F31 — Packaging, documentation and beta (Milestone M7)

| | |
|---|---|
| Phase | 7 Release |
| Depends on | F30 |
| Spec depth | outline |
| Branch | `feature/F31-beta-release` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F31`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M7 Beta.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

A repeatable installation, a user guide, example projects and a release checklist. Reaches Milestone M7.

## 2. Read first

- `docs/plan/00_MASTER_PLAN.md`
- `docs/plan/CODEMAP.md`
- `docs/CAPABILITY_MATRIX.md`

## 3. Build

- Docker Compose for API, worker, database and optional services; `.env.example` complete.
- Desktop packaging (evaluate PyInstaller or alternatives; record the choice) with a clean-machine install test.
- User guide, quick start, troubleshooting (built on `doctor.py`), known limitations.
- Examples under `examples/`: mounting plate, bracket, two-part assembly, drawing round trip.
- Release checklist, version policy, changelog, telemetry policy (default off, no engineering content).

## 4. Out of scope (do not build)

- Auto-update service
- Commercial licensing and billing

## 5. Contracts touched

None.

## 6. Tests required

- Clean-machine installation test passes
- The flagship flow runs from the packaged build
- All examples run in CI where FreeCAD is available

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Milestone M7 recorded in PROGRESS.md
- [ ] Tagged beta release candidate
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Release procedure
- Support and diagnostics workflow

_Not yet written._
