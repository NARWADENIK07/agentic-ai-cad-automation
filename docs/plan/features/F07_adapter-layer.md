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

- [x] Existing service-level tests still pass
- [x] Capability matrix generated
- [x] Conformance suite is the documented way to add an adapter
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- How to register an adapter and run conformance tests
- MockAdapter failure-injection API
- Capability names in use

- Decision record: D-018. The FreeCAD adapter wraps `PrimitiveExecutor`, not `CADService` (legacy path untouched).
- Register and use: `reg = AdapterRegistry(); reg.register("freecad", FreeCADAdapter); a = reg.get("freecad"); a.connect(AdapterConfig(workspace_root=..., cad_executable=None, timeout_seconds=60))`. Every method returns a C1 envelope; all but `connect`/`disconnect` fail `SESSION_UNAVAILABLE` until connected. Documents are bare names (`DocumentRef(name="plate")`) under `<workspace>/documents/`; operations write a new document (`target_name`) and never modify `source`.
- Routing: `select_adapter(RoutingRequest(requested_cad=None|id, required_operations=[...]), registry)` -> `RoutingDecision.decision` in `selected | ask | rejected`; `alternatives`, `missing_operations`, `limited_operations`. Callers must surface `ask` and `limited_operations` to the user.
- Add an adapter: write `tests/adapters/test_conformance_<x>.py` with a `Harness` (see docstring of `tests/adapters/conformance.py`), run it. Run: `python -m pytest tests/adapters/test_conformance_mock.py` (no CAD) and `-m freecad` for FreeCAD.
- MockAdapter: `MockAdapter(operations=None, cad_version, export_formats=["MOCK"], adapter_id="mock", simulated=True)`; `inject_failure(op, ErrorCode, message, times=None)`, `inject_timeout(op, times=None)`, `clear_injections()`, `.recorded` (list of `OperationRequest`), `.documents`. A repeated `operation_id` returns the stored result. Needs `connect()` first. Pass `simulated=False` to make routing treat it as a real CAD.
- Capability names in use (C5): `create_box create_cylinder create_sphere create_cone create_sketch add_pad add_pocket add_hole create_fillet create_chamfer modify_parameter inspect_document validate_document save_document export_document`. FreeCAD 1.1.4 here: all native except `validate_document` translated, `export_document` limited (FCStd copy only), `save_document` unsupported. Feature flags: `sketch_constraints`, `assembly`, `drawing`. Matrix: `docs/CAPABILITY_MATRIX.md` (`python scripts/gen_capability_matrix.py [--check]`).
- Gotchas: `inspect_document`/`validate_document` only work on documents with a PartDesign Body (primitive boxes return `NOT_FOUND`). The probe costs one FreeCAD launch (about 1 s); it is cached at `connect`. `-I` Python ignores `PYTHONPATH`, so subprocess tests insert the repo into `sys.path`. Conformance tests import `from conformance import ...` (tests have no `__init__.py`).
