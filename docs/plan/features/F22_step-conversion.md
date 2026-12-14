# F22 — STEP/IGES import and export, honest conversion

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F07 |
| Spec depth | outline |
| Branch | `feature/F22-step-conversion` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F22`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Move geometry in and out reliably, and be explicit about what is not recovered: STEP carries boundary geometry, not feature history.

## 2. Read first

- `docs/plan/CONTRACTS.md` C7, C8
- `docs/plan/CODEMAP.md` (adapter export)

## 3. Build

- Export STEP, IGES and STL from native documents through the adapter; verify files exist, are non-empty, and re-import within tolerance.
- Import STEP as a geometry-only document labeled `feature_history: none`.
- Feature recognition v0 (cylindrical holes, simple extrusions) with clear labeling: 'recognized, not original'. Confidence and what was not recognized are reported.
- Round-trip validation: bounding box, volume and solid count before and after.
- Agent responses never imply that an imported STEP is parametric.

## 4. Out of scope (do not build)

- Full history reconstruction
- Mesh repair

## 5. Contracts touched

Uses C8 format lists.

## 6. Tests required

- Round trip of the flagship plate within tolerance
- Imported STEP is labeled history-free in the inspection model
- A corrupt file returns `IMPORT_FAILED` and creates no revision

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Conversion limits documented in CODEMAP and shown in the UI/report wording
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Supported formats per adapter
- Recognition rules and their limits

_Not yet written._
