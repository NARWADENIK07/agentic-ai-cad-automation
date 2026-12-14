# F03 — Sketches, pad, pocket and feature inspection

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | F02 |
| Spec depth | detailed |
| Branch | `feature/F03-sketch-pad-pocket` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F03`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Real parametric modeling: constrained sketches, Pad and Pocket inside a PartDesign Body, and a typed feature-tree inspection.

## 2. Read first

- Existing sketch / Pad / Pocket code and tests (the audit says what exists)
- `docs/plan/CONTRACTS.md` C5, C6, C14, C15
- FreeCAD Sketcher and PartDesign behavior in the installed version

## 3. Build

- `create_sketch`: support plane (XY, XZ, YZ or a named datum); geometry `line`, `rectangle`, `circle`, `arc`; constraints `coincident`, `horizontal`, `vertical`, `equal`, `distance`, `radius`, `diameter`, `symmetric`, `fix`. Dimensional constraints are named after parameter ids.
- Return solver status from FreeCAD: degrees of freedom, conflicting and redundant constraints. Report `fully_constrained` only when the solver reports 0 DoF.
- `add_pad` and `add_pocket`: length, through-all, reversed, midplane; operate on a sketch id inside one PartDesign Body.
- `inspect_document`: ordered feature tree per C15 (name, type, key parameters, upstream links, state) plus body bounding box, volume, solid count. A stable typed model, not raw FreeCAD dumps.
- Validator additions: sketch DoF, feature states, solid count after pad/pocket.
- Extend the existing Pad/Pocket implementation. Do not replace it.

## 4. Out of scope (do not build)

- Holes, fillets, chamfers (F04)
- Assemblies and drawings
- Sketch auto-repair

## 5. Contracts touched

Uses C5, C6, C14. Finalizes C15 (record any field changes in the log).

## 6. Tests required

- freecad: 120×80 rectangle sketch fully constrained → pad 10 mm → bounding box 120×80×10, volume 96000 mm³ within tolerance
- freecad: a pocket removes the expected volume
- freecad: an under-constrained sketch is reported as under-constrained, not as fully constrained
- freecad: conflicting constraints → `VALIDATION_FAILED` with solver detail
- freecad: `inspect_document` order and links are correct for a three-feature part
- unit: sketch, pad and pocket parameter schemas

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] The mounting-plate base (no holes) can be produced from a registered-operation list alone
- [ ] Inspection model documented in CONTRACTS C15
- [ ] Existing Pad/Pocket tests still pass
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Sketch geometry and constraint vocabulary as implemented
- How DoF and solver messages are surfaced
- Known FreeCAD behaviors that affected the design

_Not yet written._
