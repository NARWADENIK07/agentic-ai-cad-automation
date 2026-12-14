# F23 — Assembly intelligence

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F07, F10 |
| Spec depth | outline |
| Branch | `feature/F23-assemblies` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F23`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Create assemblies from existing parts with explicit joints, inspect them, and check for obvious interference.

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C6, C8
- `docs/plan/CODEMAP.md`
- FreeCAD's available assembly workbench in the installed version (capability probe from F07)

## 3. Build

- Extend CAD-IR with assemblies: component instances (source document and revision), transforms, joints, suppression. Bump the schema version via ADR.
- Operations: `insert_component`, `place_component`, `add_joint` (fixed, revolute, slider, others only if the adapter reports them), `inspect_assembly`.
- Capability-gated: if the assembly workbench is unavailable, report `CAPABILITY_UNSUPPORTED`.
- Interference check between components, reported with tolerance and clearly labeled as a geometric check.
- Assembly-wide changes are `high` risk (C12).

## 4. Out of scope (do not build)

- Motion studies and simulation
- Exploded view generation (later)

## 5. Contracts touched

Extends C5 and C6 (ADR required).

## 6. Tests required

- Two-part assembly with an explicit joint: positions and degrees of freedom match expectations
- Missing joint parameters trigger clarification, not guesses
- Interference detected for overlapping parts and absent for separated parts

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Golden scenario 'two-part assembly' added to the test suite
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Assembly IR additions
- Joint vocabulary and adapter support

_Not yet written._
