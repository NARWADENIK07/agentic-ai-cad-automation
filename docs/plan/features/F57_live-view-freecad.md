# F57 — Live view: approved plans drawn in an open FreeCAD window

| | |
|---|---|
| Phase | 13 Live agent and desktop (moved forward, ADR D-068) |
| Milestone | Live demo (`docs/plan/LIVE_DEMO_PLAN.md`) |
| Depends on | F07, F10, F16 |
| Spec depth | detailed |
| Branch | `feature/F57-live-view-freecad` |
| Estimated size | M (2 sessions; `/checkpoint` after stage B) |

## 1. Goal

A person types "Create a box with length 100 mm, width 60 mm and height 30 mm", reads the plan, approves it, and watches FreeCAD draw the sketch, its dimensions and the pad in an open window. The result is validated and saved as a revision exactly as today.

This is the first, small part of F52. It only creates **new** documents, so CLAUDE.md rule 7 stays as it is. F52 keeps the hard part: editing a document the user already has open.

**User workflow.**

1. Install the add-on once with one command, then start FreeCAD. A small panel says "Ready".
2. In the web app, turn on "Draw in my FreeCAD window" and send a request.
3. Answer questions if asked, read the plan, approve.
4. FreeCAD opens a new document and draws each step. The panel lists the steps and their check results.
5. The revision appears in the project. In FreeCAD, Ctrl+Z steps back one operation at a time.

## 2. Read first

- `docs/plan/spikes/F57/README.md`, `live_addon.py`, `live_demo.py` (working prototype)
- `cad_adapters/base/` and `cad_adapters/freecad/adapter.py`
- `cad_engine/runtime/freecad_runtime.py`: `MODEL_HANDLERS`, `_run_modeling`, `_op_create_sketch`, `_extrude`
- `cad_engine/executor/primitives.py`: `validate_params`, `_document_path`, `_fingerprint`, `_replay`
- `agent_core/execution/runner.py`, `agent_core/recovery.py`
- `agent_core/planning/ir_builder.py`: `_plate`, `_box`
- `tests/adapters/conformance.py`
- `backend/app/core/runtime.py`: `BUILTIN_ADAPTERS`
- `apps/web/src/features/chat/Composer.tsx`, `apps/web/src/stores/chat.ts`

## 3. Build

### Facts from the spike (2026-12-25, FreeCAD 1.1.3 from conda-forge, Linux, virtual display)

- The existing handlers run unchanged on an open GUI document. The plate took 106, 24 and 81 ms for its three steps.
- A Qt socket inside FreeCAD delivers its signals on the GUI thread, so the handlers need no extra dispatching.
- One undo transaction per step works: undo returned to an empty document, redo gave the same volume. After a failed hole operation, `abortTransaction` left no trace.
- `saveCopy` after each step gives the headless `FreeCADAdapter` a file to inspect, so validation stays in a separate process (rule 6).
- FreeCAD's Python has no `pydantic`, `websockets` or `mcp`. The add-on may use the standard library and Qt only.
- **Not tried:** the owner's Snap FreeCAD 1.1.4, a real display, Windows.

### Stage A: check the owner's FreeCAD (do this first, stop if it fails)

Snap changes `HOME` and blocks hidden folders. On the owner's machine confirm that the Snap FreeCAD can (1) load an add-on from its `Mod` folder, (2) listen on 127.0.0.1, (3) write to `~/CADStudioLive/` (not hidden; use `SNAP_REAL_HOME` when it is set). Record the results in PROGRESS → Environment facts. If one fails, use the official AppImage for the live window and say so in the user docs.

### Stage B: adapter and add-on

**`cad_adapters/freecad_live/`**

- `FreeCADLiveAdapter` holds a headless `FreeCADAdapter`. Only `execute_operation` goes to the window. Inspect, validate and export run headless on the saved copy.
- Registered as `freecad_live` in `BUILTIN_ADAPTERS`. `connect` fails with `SESSION_UNAVAILABLE` and "Start FreeCAD with the CAD Studio Live add-on" when the add-on does not answer.
- Capabilities: `create_sketch`, `add_pad`, `add_pocket`, `add_hole`, `create_fillet`, `create_chamfer` are `native`; everything else is `unsupported` with a reason, so an unsuitable plan is refused before approval.
- Saved documents record the adapter id `freecad`. Later changes, exports and drawings of that part must run headless.
- Parameters pass `validate_params` before they leave the app.

**`freecad_addon/CADStudioLive/`** (`package.xml`, `Init.py`, `InitGui.py`, server, panel)

- `python scripts/install_freecad_addon.py` copies the add-on and `freecad_runtime.py` into the `Mod` folder. The adapter sends the SHA-256 of its own runtime file in `hello`; a mismatch answers `CAD_VERSION_UNSUPPORTED` with "run the install script again".
- Listens on 127.0.0.1 with a random port. `~/CADStudioLive/session.json` (mode 0600) holds the port and a token that is new at every start; compared with `hmac.compare_digest`.
- Messages: `hello`, `begin_run`, `step`, `end_run`, `cancel`. One JSON line each, at most 1 MiB. One client and one run at a time. Anything else is refused and logged without its content.
- The add-on never accepts a path. It saves to `~/CADStudioLive/documents/<name>.FCStd` and returns name, size and SHA-256; the adapter checks these and copies the file into its workspace.
- `step` runs in one undo transaction. On failure: abort, recompute, stop the run, keep the earlier steps visible, save no revision.
- **Replay:** `recover` may send a step again after a lost answer. A finished `operation_id` with the same fingerprint returns its stored result and draws nothing.
- **User edits:** before each step compare the undo count, the last undo name and the object list with what the previous step left. A difference is `CONFLICT` ("The document was changed during the run"). A closed document is `SESSION_UNAVAILABLE`.
- Only documents created in the current run are ever touched.
- A pause between steps (default 400 ms, setting in the panel) so that a person can follow the drawing.

### Stage C: a box becomes sketch + pad

Today `_box` makes a Part primitive: no sketch, no constraints, and the report says it "could not be re-inspected independently". Change `_box` in `ir_builder.py` to the `rectangle_sketch` and `extrude` features `_plate` uses, ids `base_sketch` and `base_pad`, origin (0, 0).

Measured on a copy: 1689 tests in `tests/agent`, `tests/unit` and `tests/api/test_flow.py` still pass. One FreeCAD test must change, `test_a_box_goes_through_the_primitive_path_…`, because the limitation it expects is gone. Existing box documents and the `create_box` operation do not change.

### Stage D: web app

- A switch "Draw in my FreeCAD window" in the composer, shown when `GET /adapters` reports `freecad_live` as available. It sends `adapter_id: "freecad_live"` with the request. Remembered per user.
- When FreeCAD is not reachable the switch is off with the reason next to it.

## 4. Out of scope (do not build)

- Editing a document the user has open, selection as context, a chat panel inside FreeCAD (F52).
- Cylinders, assemblies and drawings in the live window.
- The live window through the CAD bridge on another computer.
- Any FreeCAD viewport inside the web page.

## 5. Contracts touched

- C7/C8: new adapter id `freecad_live` (ADR D-068).
- New contract for the add-on messages (next free C number).
- C21 and stored plans: check that a workflow saved with a `box` feature still runs.

## 6. Tests required

### Unit

- The conformance suite with `FreeCADLiveAdapter` against a fake add-on on a real loopback socket. Unsupported operations count as skips with a reason.
- Wrong token, unknown message, oversized line, second client, runtime hash mismatch, file hash mismatch.
- Replay of a finished `operation_id` draws once; the same id with other input is `CONFLICT`.
- The add-on imports only the standard library, FreeCAD and Qt, and has no `exec`, `eval`, `compile` or `subprocess` (read with `ast`, in `tests/security`).

### Integration (new marker `freecad_gui`, virtual display, never in the default run)

- Flagship plate and box through the agent graph: nothing reaches the add-on before approval; validation passes; one revision each.
- Undo to empty and redo to the same volume; a failing step leaves the earlier steps and no revision.
- A user edit between two steps is `CONFLICT`; a closed document is `SESSION_UNAVAILABLE`.
- A part made live can then be changed (F21), exported to STEP and put on a drawing (F33) headless.

### End to end

- Playwright: the switch is shown, hidden and disabled correctly and sends the right `adapter_id`.

### Acceptance criteria

- On the owner's Linux desktop with a real display: the box sentence from section 1 and the flagship plate are drawn live, validated and saved. A screen recording of both is kept outside the repository and named in PROGRESS.

## 7. Definition of done

- Every test in section 6 passes; existing tests do not regress (collected ids compared with `F33-done`).
- Real acceptance on Linux as above. Windows stays unverified and the user docs say so.
- `ruff check .`, `ruff format --check .` and `tsc --noEmit` are clean; openapi, `api-schema.ts` and the capability matrix are regenerated if they change.
- Errors use the C2 codes; no token or path in logs; no secrets in the repository.
- ADR, CONTRACTS, CODEMAP, PROGRESS, user docs and known limitations updated; committed and tagged.

## 8. Handoff

Closed 2026-12-25. Results and the rehearsal: PROGRESS, ledger row F57 and Environment facts ("F57 stage A", "F57 acceptance").

- **Switch it on:** the server needs `CADSTUDIO_LIVE_HOME` (a full path, normally `/home/<user>/CADStudioLive`); without it the window is never used (D-070). Install: `scripts/install_freecad_addon.py`. After a change to `cad_engine/runtime/freecad_runtime.py` install again, because `hello` compares the hash of that file.
- **Time:** plate from approval to revision 4.5 s with pauses of 400 ms, of which 2 s are pauses; saving a copy about 8 ms.
- **Snap:** the add-on folder is `~/snap/freecad/common/Mod/`; Snap FreeCAD cannot read `/tmp`; the real home is in `SNAP_REAL_HOME`.
- **Stored documents** carry the adapter `freecad` (`document_adapter_id`), so changes, exports and drawings run without the window.
- **F52 can reuse:** `session.py` (rules, no Qt or FreeCAD), `server.py`, the one undo entry per step in `drawer.py`, the check for edits by hand, and the C23 messages. Missing for it: opening a saved file and `modify_parameter`.
- **F58:** the live view works with bearer tokens (`tests/api/test_live_view_api.py`).
- **Tests:** `-m freecad_gui tests/gui` opens a FreeCAD window of its own (20 s); ask the owner first.
- **Open issues:** `CH-8`, `F57-LIVE-CHANGES`, `F57-MIDPLANE`, `F57-REFUSAL-HINT`.

## 9. Complexity and risks

| Risk | Handling |
|---|---|
| Snap confinement blocks the socket or the folder | Stage A first; the AppImage is the fallback |
| A long operation freezes the window | Live operations are the short ones; the panel names the running step |
| The user edits during a run | Detected before each step, never merged |
| Another program of the same user reads the token file | Accepted: such a program can already control FreeCAD. Recorded in the security register |
| Two copies of the runtime drift apart | Hash check in `hello` |
