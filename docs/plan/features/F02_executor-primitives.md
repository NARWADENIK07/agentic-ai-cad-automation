# F02 — Executor hardening, primitives and geometry validation

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | F01 |
| Spec depth | detailed |
| Branch | `feature/F02-executor-primitives` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F02`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Make `create_box` and `create_cylinder` (and sphere/cone if they already exist) reliable through a strict process boundary, and prove results with independent geometry validation instead of trusting exit codes.

## 2. Read first

- `cad_engine/executor/`, `cad_engine/registry/`, `cad_engine/service/`, `cad_engine/operations/`, `cad_engine/schemas/`
- Existing cylinder tests (earlier import problems were reported)
- `docs/plan/CONTRACTS.md` C1, C2, C3, C5, C13, C14
- `docs/plan/AUDIT.md`

## 3. Build

- Implement the executor ↔ FreeCAD protocol exactly as C13: request JSON in, response JSON out, in a per-run temp directory under the configured workspace. The app never imports FreeCAD.
- Launch `freecadcmd` as a subprocess with a hard timeout. On timeout kill the whole process tree. Capture stdout/stderr into diagnostics (truncated, redacted).
- Treat a missing, unparsable or schema-invalid response file as `CAD_PROCESS_FAILED` even when the exit code is 0.
- Validate operation parameters (Pydantic, units, ranges) before launching any process.
- Runtime script handlers: create document, build the shape, `recompute()`, check object states, save `.FCStd` to an approved path.
- In-runtime validator returns a C14 report: recompute OK, object exists, `Shape.isValid()`, solid count, bounding box, volume, and expected-versus-measured dimensions for the operation, with tolerances.
- Idempotency: every call carries an `operation_id`. Repeating the same id against the same document revision returns the stored result and creates no duplicate geometry.
- Path safety: all paths resolve under the workspace root. Traversal is rejected with `INVALID_PARAMETERS`.
- Fix the cylinder tests. Add sphere and cone only if they already exist in the repo.
- Return `ResultEnvelope` (via F01) while keeping legacy callers working.

## 4. Out of scope (do not build)

- Sketches, pad, pocket (F03)
- Revisions and staging (F05)
- Database, agents, API changes

## 5. Contracts touched

Implements C13 and C14. Uses C1, C2, C3, C5.

## 6. Tests required

- unit: parameter validation (negative, zero, NaN, missing unit) is rejected before any process starts (use a fake launcher)
- unit: response-file failure modes (missing, garbage, exit code 0 with failure payload)
- freecad: box and cylinder bounding box, volume (π·r²·h for the cylinder) and solid count within tolerance
- freecad: timeout kills the process and returns `EXECUTION_TIMEOUT`
- freecad: wrong executable path returns `CAD_NOT_INSTALLED`
- freecad: repeating an `operation_id` creates exactly one object
- regression: `scripts/smoke_test.py` still passes

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Unit tests pass everywhere; `freecad` tests pass on the dev machine
- [ ] No success is reported without a valid response file and a passing validation report
- [ ] No FreeCAD processes left running after the test run
- [ ] CODEMAP records where the runtime script lives and how to add an operation handler
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Where the runtime script lives and how to add an operation handler
- Validator check ids available
- Tolerances that held in practice

- Runtime script: `cad_engine/runtime/freecad_runtime.py`. Add an operation: write `_handle_xxx(doc, params) -> (obj, {"bbox": (x,y,z), "volume": v})`, register in `HANDLERS`, add the name to `SUPPORTED_OPERATIONS` in `cad_engine/executor/primitives.py`. F03 sketches/pad/pocket need a richer expectation than bbox+volume.
- Call: `PrimitiveExecutor(workspace).execute("create_cylinder", {"radius": {"value": 25, "unit": "mm"}, "height": {...}}, operation_id=..., document_name=...)` returns `ResultEnvelope`; `data` has `file`, `object_name`, `object_count`, `geometry`, `validation`. Bare numbers are `MISSING_REQUIRED_PARAMETER`.
- Validator check ids: `object_exists`, `recompute_ok`, `shape_present`, `shape_valid`, `solid_count`, `bbox_x/y/z`, `volume`.
- Tolerances that held: linear 0.01 mm and volume relative 1e-4 (C3 defaults) for box, cylinder, sphere, cone (tessellation-free analytic volumes).
- Gotchas: FreeCAD opens every argv entry as a file, so the request path goes in env `CADSTUDIO_REQUEST_FILE`; Snap FreeCAD cannot read `/tmp`; Snap launcher refuses SIGKILL for the first ~100 ms (kill retries); a FreeCAD box run takes about 0.2 s; `cad_engine/schemas/operation.py` uses CRLF line endings, edit it in binary-safe mode; `IdPrefix.OPERATION` is the op_ prefix.
- Legacy `create_*` functions and registries are untouched. See PROGRESS open issues for what is not yet migrated.
