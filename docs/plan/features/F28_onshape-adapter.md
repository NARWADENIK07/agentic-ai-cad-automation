# F28 — Onshape adapter

| | |
|---|---|
| Phase | 6 Multi-CAD |
| Depends on | F07, F10 |
| Spec depth | outline |
| Branch | `feature/F28-onshape-adapter` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F28`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Second CAD integration through a cloud API, proving the adapter contract and CAD-IR are genuinely CAD-neutral.

## 2. Read first

- `docs/plan/CONTRACTS.md` C7, C8
- `docs/plan/CODEMAP.md` (conformance suite, capability matrix)
- Current Onshape API documentation (verify against the live docs; this spec does not restate API details)

## 3. Build

- Credentials via environment or secret store; no secrets in config files.
- Handle documents, workspaces and versions, API rate limits and failures with retryable classification.
- Map the common operations (sketch, extrude, hole, fillet/chamfer where possible) and report the rest as `limited` or `unsupported` in the capability report.
- Make the adapter pass the conformance suite using recorded API fixtures; add live tests behind an `onshape` marker.
- Parity report: run the flagship IR on FreeCAD and Onshape and compare geometry within tolerance; document differences.

## 4. Out of scope (do not build)

- Onshape-specific features without a CAD-IR equivalent
- Real-time collaboration

## 5. Contracts touched

No contract change expected. Any needed change goes through an ADR.

## 6. Tests required

- Conformance suite passes with recorded fixtures
- Unsupported operations are rejected, never substituted
- Parity report generated for the flagship plate

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Capability matrix shows both adapters
- [ ] Parity differences documented in `docs/CAPABILITY_MATRIX.md`
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Auth setup steps
- Operation mapping and known gaps

_Not yet written._
