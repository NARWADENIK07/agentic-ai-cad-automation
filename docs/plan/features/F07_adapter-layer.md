# F07 — Adapter layer, FreeCAD adapter, mock adapter, capabilities

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | F05, F06 |
| Spec depth | detailed |
| Branch | `feature/F07-adapter-layer` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F07`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Put every CAD behind one contract. The agent will talk to adapters only. Add runtime capability detection and a shared conformance suite.

## 2. Read first

- `docs/plan/CONTRACTS.md` C7, C8, C12
- `cad_engine/service/cad_service.py` and `docs/plan/CODEMAP.md`

## 3. Build

- `cad_adapters/base/`: `CADAdapter` protocol with typed request and response models (C7), `AdapterRegistry` (register, discover, get by id).
- `cad_adapters/freecad/adapter.py`: wraps the existing `CADService`. No rewrite.
- Runtime capability detection (C8): probe the FreeCAD runtime for version and for Sketcher, PartDesign, TechDraw and Assembly availability. Report `native | translated | limited | unsupported` per operation.
- `cad_adapters/mock/`: deterministic in-memory adapter that records operations and can inject failures and timeouts. Used by all agent and API tests.
- `tests/adapters/conformance.py`: one suite parametrized over adapters (connect, health, capabilities, inspect, valid and invalid operations, validation, export, timeout). Skips need an explicit capability reason.
- `select_adapter(request, registry)`: implements routing — read requested CAD, fetch capabilities, compare required operations, then reject, ask, or propose a documented alternative. Never silently substitute an operation that changes design intent.
- `scripts/gen_capability_matrix.py` → `docs/CAPABILITY_MATRIX.md`.

## 4. Out of scope (do not build)

- Onshape and SolidWorks (F28, F29)
- Agent logic
- Remote or multi-session adapters

## 5. Contracts touched

Implements C7 and C8.

## 6. Tests required

- Conformance suite passes for `MockAdapter` and (marker `freecad`) `FreeCADAdapter`
- Capabilities are detected at runtime (test with a stubbed probe result)
- `select_adapter` rejects an operation the adapter lacks and never substitutes
- Agent-side packages do not import `cad_engine` internals or FreeCAD (import test)

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Existing service-level tests still pass
- [ ] Capability matrix generated
- [ ] Conformance suite is the documented way to add an adapter
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- How to register an adapter and run conformance tests
- MockAdapter failure-injection API
- Capability names in use

_Not yet written._
