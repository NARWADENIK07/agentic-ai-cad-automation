# F37 — Runtime v2: modular FreeCAD runtime and batched execution

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F07, F13 |
| Spec depth | outline |
| Branch | `feature/F37-runtime-v2` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F37` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** `cad_engine/runtime/freecad_runtime.py` is 4,177 lines because FreeCAD's interpreter cannot import repo modules, and every operation starts a new FreeCAD process (the F24 flagship drawing is 19 processes). Before F38 adds many operations, split the runtime into a FreeCAD-side package and add a protocol that runs a whole plan in one process, keeping isolation per job.

**User workflow.**

1. No user-facing change. Plans and drawings run faster; results are identical.

## 2. Read first

- `cad_engine/runtime/freecad_runtime.py`
- `cad_engine/executor/` (protocol, process, primitives)
- CONTRACTS C13
- ADR D-003, D-013
- `docs/plan/security/KNOWN_LIMITATIONS.md` L-17

## 3. Build

### Functional requirements

- `cad_runtime/` package: only FreeCAD modules and the standard library; syntax limited to the oldest supported FreeCAD-bundled Python (recorded by CH-1); split by domain (primitives, sketch, features, holes, assembly, drawing, conversion, inspection).
- The launcher puts the package on FreeCAD's `sys.path` through an allowlisted environment variable; the single-file entry script stays as a thin shim.
- Protocol v2: `{protocol_version: 2, steps: [...]}`; per-step envelopes streamed to a results file; stop at first failure; step documents saved as today; v1 unchanged and still supported.
- Executor uses v2 for multi-step plans when the capability `batched_runtime` is true; cancellation kills the process and keeps finished step results.

### Non-functional requirements

- Geometry results identical between v1 and v2 for every existing FreeCAD test.
- At least 3× faster for the flagship plate plan and the F33 drawing build on Linux; Windows measured.
- No import path from runtime into app or app into runtime (isolation test extended).

### Backend tasks

- `cad_engine/executor/protocol.py` v2 models; `process.py` incremental result reading; `primitives.py` batching.

### Frontend tasks

- None.

### CAD integration tasks

- Mechanical split of the runtime with no behavior change; `py_compile` of the package with the FreeCAD-bundled Python version.

### Database changes

- None.

### API changes

- None (capabilities show `batched_runtime`).

## 4. Out of scope (do not build)

- A persistent FreeCAD worker pool.
- New operations (F38).

## 5. Contracts touched

- C13: protocol v2 (ADR).
- C8: feature `batched_runtime`.

## 6. Tests required

### Unit

- Protocol v2 models; result-stream parser (partial files, crash mid-step).

### Integration

- Every `-m freecad` test parametrized to run in v1 and v2 modes; cancellation mid-batch on real FreeCAD; benchmark report.

### End to end

- Flagship chat and F33 drawing build on Windows in v2 mode.

### Acceptance criteria

- All FreeCAD tests pass in both modes on Linux and Windows; benchmark report shows the speed-up; no geometry difference.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with the previous `Fxx-done` tag).
- Surface rule: the capability is reachable from the API and the web app (and the agent where section 3 says so). Engine-only reach needs an explicit line in section 4.
- Real acceptance: anything that touches CAD is proven on real FreeCAD on Linux **and** on the CH-1 Windows machine (deferred, unverified; Linux acceptance is mandatory, see PROGRESS Open issues), inspected in a fresh process. MockAdapter results never count as acceptance.
- `ruff check .`, `ruff format --check .` and (for web changes) `tsc --noEmit` are clean; `docs/openapi.json`, `apps/web/src/services/api-schema.ts` and the capability matrix are regenerated when they change.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADR (if any contract or decision changed), CONTRACTS version bump, CODEMAP, PROGRESS (with evidence in the Tests column), user docs and known limitations updated; committed and tagged.

## 8. Handoff

Record in PROGRESS: evidence per platform (Linux, Windows), measured numbers named in section 6, open issues found, and which later features this unblocks.

## 9. Complexity and risks

Estimated complexity: **L (2 sessions)**.

| Risk | Handling |
|---|---|
| State leaking between steps in one FreeCAD process | Each step opens and closes its own document as today; a test runs the same steps in both orders. |
| A crash mid-batch | Finished steps are kept; the job fails with the step index. |
