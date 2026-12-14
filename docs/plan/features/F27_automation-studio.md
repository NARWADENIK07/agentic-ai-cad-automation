# F27 — Automation studio and background batches (Milestone M5)

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F13, F10 |
| Spec depth | outline |
| Branch | `feature/F27-automation-studio` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F27`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M5 Engineering intelligence.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

Save, parameterize, run and share reusable workflows made of registered operations. Run batches in the background. Reaches Milestone M5.

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C10, C12
- `docs/plan/CODEMAP.md`

## 3. Build

- Workflow definition: ordered, validated list of registry operations with named parameters. No arbitrary code.
- Create from a successful agent run, edit parameters, dry-run, run, schedule through the job queue.
- Batch runs over many documents or parameter sets as `high` risk with explicit confirmation and per-item results.
- Export a deterministic FreeCAD macro generated from the operations, for users who want a standalone script. The macro is output only; the app never runs user macros.
- Import/export of workflow definitions as JSON with schema validation and a content check on import.

## 4. Out of scope (do not build)

- Public marketplace
- Running user-supplied macros or scripts

## 5. Contracts touched

Adds workflow schema (log in CONTRACTS).

## 6. Tests required

- A saved workflow reproduces the flagship result with changed dimensions
- A workflow containing an unregistered operation is rejected on import
- A batch with one failing item reports per-item status and leaves other results intact

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Milestone M5 recorded in PROGRESS.md with a short demo script
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Workflow schema and example
- Batch result format

_Not yet written._
