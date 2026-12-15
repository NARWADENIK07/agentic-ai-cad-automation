# F29 — SOLIDWORKS adapter prototype (Milestone M6)

| | |
|---|---|
| Phase | 6 Multi-CAD |
| Depends on | F07, F28 |
| Spec depth | outline |
| Branch | `feature/F29-solidworks-adapter` |

> **Outline spec.** It is intentionally short. `/start-feature` will inspect the real code, rewrite this file as a detailed spec (same headings), summarise the changes, and wait for your go-ahead before building.

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F29`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M6 Multi-CAD.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

Prototype a Windows automation adapter. Requires a licensed SOLIDWORKS installation. If none is available, mark this feature SKIPPED. Reaches Milestone M6.

## 2. Read first

- `docs/plan/CONTRACTS.md` C7, C8
- `docs/plan/CODEMAP.md`
- Installed SOLIDWORKS version and its API documentation

## 3. Build

- First confirm access: SOLIDWORKS installed, licensed, automation permitted. If not, set SKIPPED with the reason in PROGRESS.md and stop.
- Adapter running behind the local bridge as a separate process; COM calls isolated with timeouts and cleanup of orphan processes.
- Subset: connect, health, inspect, create sketch and extrude, hole, save, export STEP.
- Detect version and edition at runtime; report headless and interactive limitations.
- Conformance suite subset with explicit skip reasons.

## 4. Out of scope (do not build)

- Full feature parity
- Macro recording or running user macros

## 5. Contracts touched

No change expected.

## 6. Tests required

- Conformance subset passes on a licensed Windows runner (marker `solidworks`)
- Process cleanup: no orphan SOLIDWORKS processes after failures

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Milestone M6 recorded (or this feature SKIPPED with Onshape alone satisfying M6 and the reason noted)
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Environment requirements
- Supported operations and known gaps

SKIPPED on 2026-12-16. Access check failed: Linux host, no Windows, no Wine, no SOLIDWORKS install or licence. No code, tests or contracts were changed. M6 rests on the Onshape adapter (F28), tested against a synthetic server only. To build later: Windows with licensed SOLIDWORKS, then rewrite this outline into a detailed spec first.
