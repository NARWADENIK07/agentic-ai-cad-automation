# F37 — Runtime v2: modular FreeCAD runtime and batched execution

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F07, F13 |
| Spec depth | detailed |
| Branch | `feature/F37-runtime-v2` |
| Estimated size | L (2 sessions) |

> Detailed on 2026-12-28 from the outline of 2026-12-17, after reading the code and one timing trial. **Accepted by the owner in chat on 2026-12-28: change 1 (the document stays open between chained steps) and change 2 (2.5× for the three-step plate plan), with two added tests (section 6).** The owner also set: session 1 is the split only; ask before any FreeCAD test, before the add-on is installed again and before FreeCAD is restarted.

## 1. Goal

**Business objective.** `cad_engine/runtime/freecad_runtime.py` has 5,694 lines (4,177 when the outline was written), and every operation starts a new FreeCAD process. Before F38 adds many operations, split the runtime into a FreeCAD-side package and add a protocol that runs a chain of steps in one process, with one checked result per step.

**User workflow.**

1. No user-facing change. Plans and drawings run faster; results are the same.

**Measured before building** (2026-12-28, Linux, FreeCAD 1.1.4 Snap; trial script, not product code; the recorded requests of the flagship were replayed in one process). The response of every step was equal to the one-process-per-step response, numbers within 1e-9 relative; the only difference was the random name of the staged DXF file.

| Work | Today | One process, document reopened for each step | One process, document kept open |
|---|---|---|---|
| Flagship drawing, 25 calls (probe, inspection, 20 steps, 3 exports) | 8.5 s | 2.9 s (2.9×) | 1.14 s (7.5×) |
| Plate plan, 3 steps (sketch, pad, holes) | 0.71 s | 0.25 s (2.8×) | not measured apart; reopening takes 4 ms here |

- Reopening a drawing is most of what is left (1.8 of 2.9 s). The outline's rule "each step opens and closes its own document as today" therefore misses the outline's own 3× mark.
- A plan of three steps cannot reach 3×: it saves two of three process starts.
- The trial put the inspection and the exports in the same process. The product does not (section 3), so its drawing gain is smaller than 7.5×.

## 2. Read first

- `cad_engine/runtime/freecad_runtime.py`
- `cad_engine/executor/` (`protocol.py`, `process.py`, `primitives.py`)
- `cad_adapters/base/adapter.py`, `cad_adapters/freecad/adapter.py`
- The two callers: `agent_core/execution/runner.py`, `engineering/drawing_engine/build.py`
- The code that reads the runtime **as one file**: `automation_engine/macro_export.py`, `scripts/install_freecad_addon.py`, `freecad_addon/CADStudioLive/cadstudio_live/start.py`, `cad_adapters/freecad_live/client.py`
- `scripts/flagship_drawing.py`
- CONTRACTS C7, C8, C13, C23
- ADR D-003, D-013, D-048 addendum 7 (TechDraw wait), D-070
- `docs/plan/security/KNOWN_LIMITATIONS.md` L-17

## 3. Build

### Functional requirements

**A. The package (no behavior change).**

- `cad_engine/runtime/cad_runtime/`, only FreeCAD modules and the standard library: `common` (failure, response, tolerances, paths), `documents` (open, close, TechDraw wait), `validation`, `primitives`, `sketch`, `features`, `holes`, `inspection`, `recognition`, `assembly`, `drawing` (more than one file if it is over about 1,000 lines), `conversion`, `registry` (handler tables), `main`.
- Functions move with their text unchanged. Top-level names stay unique in the whole package, because the macro export joins the files.
- `freecad_runtime.py` stays the entry script and gives out the old names, so the command line, the old imports and the tests keep working.
- The launcher sets `CADSTUDIO_RUNTIME_PATH`; the entry script puts that folder on `sys.path`. The variable is set by the app, as `CADSTUDIO_REQUEST_FILE` is, and is never inherited. Without it (unit tests, the add-on) the script uses its own folder.
- Syntax: Python 3.11, checked with `ast` `feature_version`, and `py_compile` with the Python of the installed FreeCAD (3.12.3 here). The outline names a value from CH-1; no Windows machine has recorded one.

**B. Consumers of the single file.**

- Macro export: collects the needed functions from the package. The macro stays one file, without imports from the package.
- Live add-on: the installer copies the entry script and the package. The digest in `hello` covers every runtime file, computed by the same rule on both sides. An add-on installed before this feature is refused as today (`CAD_VERSION_UNSUPPORTED`), so **the owner runs `python scripts/install_freecad_addon.py` once and restarts FreeCAD**.

**C. Protocol v2.**

- Request: `{protocol_version: 2, workspace_root, tolerances, steps: [{operation_id, operation, params, document_path, source_document_path}]}`. At least 1 step, at most 200.
- Results file `results.jsonl`: one line per finished step, `{step, response}`, where `response` has the v1 shape; flushed after each line; last line `{end: true}`. A half-written last line is ignored.
- Every step saves its document, as today. The run stops at the first failure.
- **Change 1, accepted by the owner (2026-12-28): the document stays open between two steps when the next step reads exactly the file the step before wrote.** In every other case it is closed and the source is opened. A failed step's document is never used again. At most one chain document is open.
- The proof does not depend on the open document: the final inspection of a plan and `export_drawing` run in their own process, on the saved file.
- v1 is unchanged and stays the way for a single call.

**D. Executor and callers.**

- `PrimitiveExecutor.execute_batch(steps, on_result=None)` returns one envelope per step that ran. All steps are validated before a process starts. Each result passes the same checks as in v1 (C14 report, document exists and is readable) and gets its own idempotency record when it arrives. Steps at the start that are already recorded are replayed, not run.
- Time limit: `timeout_seconds` for each step, counted again from each result, with the tighter limit of `use_call_timeout`.
- Cancel, time limit or an exception from `on_result` kills the process tree. Finished steps are kept; the step that ran is the one that failed.
- Exit code not 0, or no `end` line: the first step without a result is `CAD_PROCESS_FAILED` with `details.step`. If every step has a result, the last one is failed, as in v1.
- Optional adapter protocol `BatchExecutor` on C7 (same pattern as `DocumentImporter`), implemented by the FreeCAD adapter only.
- `PlanRunner.run_pending` and `build_drawing` use it when the adapter has it and reports `batched_runtime`; otherwise they run step by step as today. The attempts, audit rows, stage calls and error details stay the same. `build_drawing` batches from `create_drawing` to `set_title_block`.
- Only Body operations that write a document and drawing operations that write a document go into a batch of several steps. Primitives (one step, no source) and assemblies (they load other documents) keep one process per step.

**Traps found in the code.**

- `_techdraw_failure` and `_written_files` live as long as the process. After a failed wait only the files of the failed step may be removed, and nothing more may run.
- `_add_template` reads `CADSTUDIO_REQUEST_FILE` to find its folder and changes the working directory; in the trial this failed without the variable. It gets the run folder from the request.

### Non-functional requirements

- Results are the same in v1 and v2 for every FreeCAD test (numbers within C3 tolerances).
- Speed on Linux, median of 5, v1 against v2 on the same machine: `build_drawing` of the flagship at least **3×**; the three-step plate plan at least **2.5×** (change 2, accepted by the owner on 2026-12-28) in place of the outline's 3×, which it cannot reach. Windows is not measured (no machine).
- No import from the runtime package into the app or from the app into the package, except the unit tests and the entry script (test extended).

### Backend tasks

1. Package split, entry script, macro export, add-on, digest. Gate: the FreeCAD suite passes before anything else changes.
2. `protocol.py` v2 models and the results reader.
3. `cad_runtime` batch loop.
4. `process.py`: a hook called while the process runs, for incremental reading and the time limit per step.
5. `execute_batch`, adapter, capability, the two callers.
6. `scripts/bench_runtime.py` and the report `docs/plan/reports/F37_runtime.md`.

### Frontend tasks

- None.

### CAD integration tasks

- Tasks 1 and 3, on real FreeCAD.

### Database changes

- None.

### API changes

- No route changes. The capability report shows `batched_runtime`; `docs/openapi.json` and the capability matrix are generated again if they change.

## 4. Out of scope (do not build)

- A persistent FreeCAD worker or a pool. Each batch has its own process.
- New operations (F38).
- Batches over the bridge, in the live window, on Onshape and for the dry run of a change: they run step by step as today.
- `Midplane` to `SideType` (PROGRESS notes it for F37): it changes how features are built, and this feature promises no change. It stays an open issue for F38.
- F33-HOLE-MERGE (chore CH-2) and removal of the legacy operation path.
- Surface rule: engine-only. Users reach it through the plans and drawings they already have.

## 5. Contracts touched

- C13: protocol v2, `CADSTUDIO_RUNTIME_PATH`, the package.
- C7: optional `BatchExecutor`.
- C8: feature `batched_runtime` (true for FreeCAD, false for every other adapter).
- C23: what the digest in `hello` covers.
- Two ADRs: **D-087** (session 1: the package, `CADSTUDIO_RUNTIME_PATH`, the digest, the macro header; C13 and C23; contracts 1.49; accepted by the owner on 2026-12-28) and **one of its own for batching in session 2** (protocol v2, C7, C8; the owner accepts it before the contracts change).

## 6. Tests required

### Unit

- Protocol v2 models; results reader (empty, half a line, missing `end`, wrong step number, line that is not valid).
- `execute_batch` with a fake launcher: replay of finished steps, failure in the middle, crash, cancel, time limit per step, exception from `on_result`.
- `PlanRunner` and `build_drawing`: same records, audit rows, stages and errors with and without batching.
- Package: allowed imports only, unique top-level names, 3.11 syntax, every old name still in `freecad_runtime`.
- Macro export and add-on installer with the package; digest equal on both sides.

### Integration

- The whole `-m freecad` suite twice, one part at a time: once as today and once with `--runtime-protocol 2`, a pytest option that sends every call as protocol v2.
- Real FreeCAD: flagship part and drawing in v1 and v2, compared step by step; two independent chains in one process in both orders; cancel in the middle; a crash in the middle; a failed TechDraw wait in the middle keeps the earlier documents and removes only its own.
- **Added by the owner (2026-12-28):** a step that fails in the middle of a chain keeps the earlier saved steps.
- **Added by the owner (2026-12-28):** the flagship drawing gives identical results with the document kept open and with it reopened for each step.
- An exported macro runs in real FreeCAD.
- Benchmark report.

### End to end

- Flagship chat and the F33 drawing build on Linux with batching on. Windows: deferred, unverified.
- `tests/gui` (live window with the new add-on files): needs the owner's word before the run.

### Reference values (owner, 2026-12-28): recorded before the split, the same after it

| Value | How it is made |
|---|---|
| 111 pinned drawing checks | `pytest tests/unit/test_drawing_projection.py tests/unit/test_drawing_callouts.py tests/unit/test_drawing_layout.py` |
| 133 drawing tests on FreeCAD | `pytest -m freecad` on `tests/adapters/test_drawing*freecad.py`, `tests/adapters/test_techdraw_wait_freecad.py` and `tests/api/test_drawing*freecad.py`, one part at a time |
| Fixtures `f9b43b63fd60db1b` | first 16 digits of the SHA-256 of the `sha256sum` list of the **40 files that `tests/fixtures` had at `F33-done`**, in `en_US.UTF-8` order: `git ls-tree -r --name-only F33-done tests/fixtures \| sort \| xargs -d '\n' sha256sum \| sha256sum`. F34 and F35 added three files; all 43 give `3915dca9f90182e2` |

### Results of session 2 on real FreeCAD (2026-12-28)

Code as at `38d5980`, Linux, FreeCAD 1.1.4 (Snap), run by the owner from a terminal labelled `unconfined`. **Windows is not verified.**

| What | Result |
|---|---|
| FreeCAD suite without window tests, batching off | 323 passed, 1 known skip; of these 133 drawing tests |
| The same, batching on | 323 passed, 1 known skip; of these 133 drawing tests |
| Drawing tests as the product runs | 133 passed |
| Pinned drawing checks | 111 passed |
| Fixtures, database checksum | `f9b43b63fd60db1b`, `9fad45d19022fc1d` (unchanged) |
| Cancel, crash of FreeCAD and failed TechDraw wait in the middle of a batch | passed |
| Capability matrix | only `batched_runtime` is new |

### Acceptance criteria

- The FreeCAD suite passes in both modes on Linux; no geometry difference; the marks of the non-functional requirements are met in the report.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with `F35-done`).
- Surface rule: engine-only, see section 4.
- Real acceptance: proven on real FreeCAD on Linux, inspected in a fresh process. Windows is deferred and unverified (PROGRESS Open issues). MockAdapter results never count as acceptance.
- `ruff check .`, `ruff format --check .` are clean; `docs/openapi.json`, `apps/web/src/services/api-schema.ts` and the capability matrix are regenerated when they change.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADR, CONTRACTS version bump, CODEMAP, PROGRESS (with evidence in the Tests column), user docs (install the add-on again) and known limitations updated; committed and tagged. Pushes and tags only with the owner's approval.

## 8. Handoff

Closed 2026-12-28. Results: PROGRESS, ledger row F37; speed: `docs/plan/reports/F37_runtime.md`; decisions: D-087, D-088; contracts 1.51 (C7, C8, C10, C13, C23).

- **Evidence is for Linux only** (FreeCAD 1.1.4 Snap). Windows is not verified: no machine.
- **A new operation** goes into the module of `cad_engine/runtime/cad_runtime/` that fits, and into `registry.py`. Top-level names must be unique in the whole package, because the macro export joins the files. A new module goes into `MODULES` in `__init__.py`, after the modules it needs.
- **To batch it,** add it to `_BATCH_OPERATIONS` (`cad_runtime/registry.py`) and `BATCH_OPERATIONS` (`cad_engine/executor/protocol.py`); both lists must be equal. Only steps that write a document are batched. Primitives, exports, inspections and assemblies are single calls; the bridge, the live window and Onshape run step by step.
- **Callers** use `batch_executor(adapter)` (`cad_adapters/base`); it gives nothing when the adapter does not batch, and then the caller goes step by step (`PlanRunner`, `build_drawing`).
- **The document stays open** only when the next step reads exactly the file just written. A step counts only when `_accept` in `cad_engine/executor/batch.py` has taken it; nothing is taken after a cancel or a timeout.
- **A failure in a batch differs from single calls in two ways:** a document whose own report failed is removed (a single call leaves it), and an abnormal exit fails only the last step.
- **Every change of a runtime file** changes the digest, so the live add-on must be installed again: close FreeCAD, `python scripts/install_freecad_addon.py`, start FreeCAD. `tests/gui` uses a copy of its own and does not check the installed add-on.
- **Tests:** `pytest --runtime-protocol 1` turns batching off, `2` sends every batchable call as a batch; without the option the product runs as it is. The mark `needs_v1_single_calls` leaves out three `bad_report` cases with `2` only. `tests/unit/scripted_freecad.py` stands in for FreeCAD; it proves nothing about FreeCAD itself.
- **Run FreeCAD tests from a normal terminal, not from VS Code** (KILL-APPARMOR): there the kill is refused, and the cancel test fails.
- **Speed:** `scripts/bench_runtime.py` on a quiet computer. The marks (3×, 2.5×) are for the product, with the document kept open. The plate has little room: 2.52× in the worst pair of runs.
- **Open issues:** F37-WINDOW-CRASH (1 of 41 test windows crashed; cause unknown, `main` untested), KILL-APPARMOR (the stop file, D-088 point 9b, is deferred), F37-PARITY-BASELINE.
- **Helpers of the owner's runs** are in the git-ignored `output/f37_work/s2`: `freecad_suite.py`, `window_runs.py`, `gui_runs.py`; not to be deleted before the owner says so.
- **Unblocks:** F38; chore CH-2 comes first (owner, 2026-12-23).

## 9. Complexity and risks

Estimated complexity: **L (2 sessions)**. Session 1: the split and its consumers (task 1). Session 2: batching (tasks 2 to 6).

| Risk | Handling |
|---|---|
| State leaking between steps in one FreeCAD process | Only a direct chain keeps its document; step-by-step comparison with v1; two chains in both orders; the final check reads the saved file in a new process. |
| A crash mid-batch | Finished steps are kept; the job fails with the step index. |
| The split changes behavior unnoticed | Function text is moved unchanged and compared by script; the FreeCAD suite runs before batching starts. |
| The macro export or the live add-on breaks, because both read one file | They are part of task 1, with tests of their own. |
