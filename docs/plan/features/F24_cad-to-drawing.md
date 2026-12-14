# F24 — CAD-to-drawing

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F07 |
| Spec depth | outline |
| Branch | `feature/F24-cad-to-drawing` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F24`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Generate dimensioned technical drawings from parts using the adapter's drawing capability, reviewable and exportable.

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C8, C14
- `docs/plan/CODEMAP.md`
- TechDraw availability in the installed FreeCAD version

## 3. Build

- Operations: `create_drawing` (sheet size, standard, units, scale), `add_view` (front, top, right, isometric), `add_dimension`, `export_drawing` (PDF/SVG).
- Dimension selection: start from the feature parameters (explicit holes, overall size). Auto-dimensioning is limited and every dimension is listed for review.
- Validation: view count, scale, every driving dimension present, drawing values match the model within tolerance.
- Drawings of the flagship plate are the ground-truth fixtures for F25.

## 4. Out of scope (do not build)

- Full GD&T
- Company templates beyond one configurable default

## 5. Contracts touched

Adds drawing operations to C5.

## 6. Tests required

- Flagship plate drawing contains front and top views with overall and hole dimensions matching the model
- A mismatched dimension is flagged by validation
- Export produces a non-empty PDF

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Fixture drawings committed under `tests/fixtures/drawings/`
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Drawing operation set
- Fixture locations and expected dimension lists

_Not yet written._
