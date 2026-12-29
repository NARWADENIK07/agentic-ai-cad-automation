# F38 — Modeling vocabulary v2 and CAD-IR 0.3

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F37, F06, F04 |
| Spec depth | detailed |
| Branch | `feature/F38-modeling-vocabulary-v2` |
| Estimated size | XL (3 sessions on one branch, see section 3) |

> Detailed on 2026-12-28 from the outline of 2026-12-17, after reading the code and two trials in the installed FreeCAD. **Accepted by the owner in chat on 2026-12-28, with conditions on the placement rule, the thread sizes and the sessions (ADR D-090).**

## 1. Goal

**Business objective.** MecAgent's own examples (a flange with 6 M8 holes, a shaft with a keyway, an enclosure with bosses and fillets) need operations we do not have. Add the PartDesign vocabulary for common prismatic and turned parts as registered, typed, independently validated operations, and CAD-IR 0.3 feature types for them.

**User workflow.**

1. No new screen. A hand-written CAD-IR 0.3 document builds such parts and validates them (model-written in F39).
2. The new operations are also steps of a workflow (F27): its list of allowed steps is made from the registered modeling operations, so the API and the automation screen get them without a new route.

**Measured before building** (2026-12-28, Linux, FreeCAD 1.1.4 Snap, no window; trial scripts in the git-ignored `output/f38_work/`, not product code).

| Tried | Result |
|---|---|
| Revolve, groove, pad up to a face, shell of a box (also after a corner fillet), linear pattern in one and two directions, polar pattern, mirror | Volume equals the hand calculation |
| `PartDesign::Hole`: plain, blind flat, blind 118° tip, counterbore, countersink | Volume equals the hand calculation |
| Tapping drill from FreeCAD's own ISO metric table, M2 to M24 coarse, 12 sizes | 1.6, 2.05, 2.5, 3.3, 4.2, 5, 6.8, 8.5, 10.2, 14, 17.5, 21 mm |
| Shell with FreeCAD's default direction | **Grows outward**: the 60 mm box becomes 64 mm |
| Pattern whose copies run off the part (2 of 4 miss) | **FreeCAD reports success**: valid, one solid |
| Pattern whose copies overlap | **FreeCAD reports success** |
| Pattern whose copy is a loose block | **FreeCAD reports success**, two solids |
| Chamfer on the top edges, then the cut below it moves | The stored edge names break (`?Edge17`) and the feature fails |
| Shell thicker than the part, fillet larger than the part | FreeCAD marks the feature invalid, but the body keeps the old, valid solid |
| Datum plane turned by 30°, construction lines, tangent, angle, perpendicular, parallel, point on object | Work without a window |

So the state FreeCAD reports proves nothing for a pattern, and stored edge or face names are not safe across a change.

## 2. Read first

- `cad_engine/schemas/sketch.py`, `cad_engine/schemas/features.py`
- `cad_engine/runtime/cad_runtime/`: `sketch.py`, `features.py`, `holes.py`, `inspection.py`, `registry.py`, `__init__.py`
- `cad_engine/executor/protocol.py` (`BATCH_OPERATIONS`)
- `cad_ir/`, `schemas/cad_ir_0.1.json`
- `cad_adapters/mock/adapter.py`, the capability tables of `cad_adapters/freecad/adapter.py`, `onshape/adapter.py`, `freecad_live/adapter.py`
- Readers of feature types: `engineering/change_intelligence/graph.py`, `agent_core/planning/plan.py` (`describe`), `automation_engine/workflows/check.py`, `automation_engine/macro_export.py`
- CONTRACTS C5, C6, C8, C13, C14, C15, C18
- ADR D-014, D-015, D-017, D-073, D-087, D-088, D-089
- `features/F37_runtime-v2.md`, section 8 only (how to add an operation)

## 3. Build

### Functional requirements

**A. Rules for every new operation.**

- Strict schema, C3 quantities, no default for a dimension, a count, an angle or a direction of the shell. A missing value is `MISSING_REQUIRED_PARAMETER`.
- Geometry is chosen by criteria. FreeCAD's `EdgeN` and `FaceN` exist only inside the runtime.
- Each operation has a check that does not rely on FreeCAD's own status (table in D).
- Plain calls of the seven existing operations keep their result: same parameters, same FreeCAD objects, same answer. New options are optional fields.
- New operations are batched and are in the registry, the capability report and the workflow steps.

**B. Placement that follows the part** (D-090, point 1). Closes K-6 (`SKETCH_PLANE_NOT_FOLLOWING`) for parts made with the new form.

- `FaceSelector`: `{normal: "+X".."-Z", at: "max" | "min" | {offset from the origin, mm}, expected_count?}`. It picks planar faces only.
- `create_sketch`, `add_hole`, `add_boss` and `create_datum_plane` accept `on: FaceSelector` in place of a plane with a fixed offset.
- The runtime stores the **criterion** (selector, not a face name) with the sketch or datum plane in the document. `modify_parameter` goes through the body in order after a change, resolves each stored criterion again on the solid before that feature, and moves the plane.
- The same is done for the edges and faces of fillets, chamfers, shells and up-to-face lengths. A selector that then matches nothing, or another number of edges than when the feature was made, fails the change and nothing is saved.
- **A stored placement must match exactly one face (owner's condition).** No face or more than one face: the change is refused with a clear message, nothing is picked and nothing is saved. The same holds when the feature is made.
- One rule per sketch: with a stored criterion the new rule applies, without one the rule of D-073. Documents saved earlier behave as today. The old warning stays for a sketch with a plain fixed offset.

**C. Operations.** Eight new names; the rest extends existing ones.

| Operation | Content |
|---|---|
| `create_sketch` (extended) | New geometry: `polyline` (closed, lines and arcs), `slot`, `rounded_rectangle`; `construction: true` on any item. New constraints: `tangent`, `perpendicular`, `parallel`, `angle` (named, degrees), `point_on_object` |
| `create_datum_plane` | From an origin plane, a datum plane or a face: offset, and one turn about an axis of that plane |
| `add_pad`, `add_pocket` (extended) | `up_to: FaceSelector` beside `length`; pocket keeps `through_all`. A pad through all stays refused (D-014) |
| `add_revolve`, `add_groove` | Profile sketch, axis (sketch axis or a construction line), angle up to 360° |
| `add_shell` | Faces to open, wall thickness, `direction: inward \| outward` (**required**, because FreeCAD's default grows the part) |
| `add_linear_pattern` | One or more features, one or two directions along X, Y or Z; count and spacing for each |
| `add_polar_pattern` | One or more features, axis X, Y or Z through the origin or the axis of a revolve; count and total angle |
| `add_mirror` | One or more features, an origin plane or a datum plane |
| `add_boss` | Round bosses of one diameter and height at explicit positions on a face; the counterpart of `add_hole` (sketch `<id>_sketch`, pad `<id>`) |
| `add_hole` (extended) | `counterbore {diameter, depth}`, `countersink {diameter, angle}`, `thread {size, depth?}`; at most one of counterbore and countersink. These forms use `PartDesign::Hole`; a plain hole stays a pocket (D-015) |
| `create_fillet`, `create_chamfer` (extended) | Selectors by face (`FaceSelector`, all its edges) and by loop (outer loop, or inner loops with a diameter) |
| `modify_parameter` (extended) | New lengths: shell thickness, pattern spacing, datum offset, boss height, hole, counterbore and countersink diameters and depths. The value stays a length in mm |

- **Threads are data, not geometry.** `thread.size` is one of M2, M2.5, M3, M4, M5, M6, M8, M10, M12, M16, M20, M24, coarse pitch. The bore gets the tapping drill of the table. Giving a `diameter` together with a `thread` is refused. The table is in one file with its source (pitch ISO 261, tapping drill ISO 2306); a FreeCAD test compares it with FreeCAD's own table. The ISO texts themselves have not been checked: the numbers were compared with FreeCAD only, and the file says so. **Before the sizes are released, all 12 drill values are compared with an independent source and the comparison is shown to the owner. Until then the user documents say that the bore is a tapping-drill hole and not a modeled thread, and that the values are not checked against the standard (D-090 point 2).**
- **"6 M8 holes" does not say tapped or clearance.** The schema has no guess for it; asking is the task of F39.

**D. Independent checks (C14).**

| Operation | Proof |
|---|---|
| Revolve, groove | Volume from profile area, centroid distance and angle (Pappus); the profile may not cross the axis |
| Up to face | The end lies on the chosen face: measured height; volume = area × measured length for a first pad, at most that otherwise |
| Shell | Outer size unchanged (inward) or grown by the thickness (outward); wall thickness measured by rays at the middle of each planar wall; volume smaller, one solid |
| Patterns, mirror | The material that the original added or removed is copied by our own calculation to each place; **every copy must have its full volume there, no two may overlap, one solid**. This catches the three cases that FreeCAD passes |
| Boss | Volume = n × area × height; each cylinder measured at its position |
| Counterbore, countersink, thread | Bore, counterbore and cone measured from the faces (diameter, depth, angle, position); removed volume against the formula for blind holes and for a flat entry and exit |
| Fillet, chamfer by face or loop | As today, with the edge count |
| Every change | All stored criteria resolved again; per feature no invalid state |

A failed check is `GEOMETRY_VALIDATION_FAILED` with the check id; a selector that matches nothing is `INVALID_OPERATION`. An invalid feature is always read from its own state, never from the body, which keeps the old solid.

**E. CAD-IR 0.3 (parts).**

- A model of its own, routed by `schema_version` in `parse_cad_ir`. 0.1 and 0.2, their JSON Schemas and their translation do not change.
- All 0.1 feature types, plus `sketch` (geometry and constraints as in `create_sketch`, values may be `{"ref": …}`), `datum_plane`, `revolve`, `groove`, `shell`, `linear_pattern`, `polar_pattern`, `mirror`, `boss`, `hole` (v2).
- The first solid feature may be an extrude or a revolve. Sketches and datum planes may branch; solid features stay one chain (one Body).
- Rules of D-017 stay: null blocks, unknown keys are refused, status is derived, positions need a coordinate system. A numeric count and an angle are parameters with units `count` and `deg`.

### Non-functional requirements

- Upstream dimension change rebuilds downstream features (one robustness test for each feature type).
- Limits: 500 geometry items, 200 pattern copies, 500 holes or bosses, as in the schemas.
- Runtime code: Python 3.11 syntax, only FreeCAD modules and the standard library, top-level names unique in the whole package.

### Backend tasks, by session (one feature, one branch, three sessions, a checkpoint after each; after each session the owner is asked before the branch is pushed, D-090 point 3)

1. **Sketches, planes, turned parts.** Sketch v2, `FaceSelector` and stored criteria, `create_datum_plane`, `up_to`, `add_revolve`, `add_groove`; CAD-IR 0.3 with these types. Proof: the shaft with a keyway.
2. **Patterns, holes, bosses.** `add_linear_pattern`, `add_polar_pattern`, `add_mirror`, holes v2 with the thread table, `add_boss`. Proof: the flange.
3. **Shell, selectors, close-out.** `add_shell`, face and loop selectors, the enclosure, workflow end-to-end tests, capability matrix, documentation.

In each session: schema and unit tests, runtime handler and FreeCAD tests, translator, mock, Onshape rows (`unsupported` with a reason), `describe` sentences, change graph (C18) for the new feature types.

### Frontend tasks

- None. The change report and the feature tree must show an unknown feature type as text; checked by a Vitest case for one new type.

### CAD integration tasks

- New modules in `cad_runtime/` (placement, turned, patterns, dress-up), added to `MODULES`, `registry.py` and both batch lists. The probe reports PartDesign; no new probe row is needed unless a test shows otherwise.
- Every change of a runtime file changes the digest: **the owner installs the live add-on again after the feature** (ask first).

### Database changes

- None.

### API changes

- None. The capabilities route and the workflow steps list the new operations.

## 4. Out of scope (do not build)

- Lofts, sweeps, freeform surfaces, sheet metal, threads as real helices.
- Pad through all, two-sided and tapered extrusions, variable fillets, chamfer angles, counterdrill, other thread series, fine pitch, clearance-hole tables, ribs and screw holes inside a boss as one operation (use `add_boss`, then `add_hole`).
- Changing an angle or a count with `modify_parameter` (its value is a length; F40).
- Drawing the new operations step by step in the live window: they are `unsupported` there with a reason. New options of the six live operations are accepted there because the add-on uses the same runtime; not claimed until tested in a window.
- Plans written by a model, and questions such as tapped or clearance (F39).
- Drawings of the new features: section views of counterbores and thread callouts. `body.holes` keeps its shape and order, because saved drawings use its index. F33-INSP-1 stays open for drawings.
- `SideType` in place of `Midplane` in the old pad code (F57-MIDPLANE).

## 5. Contracts touched

One ADR for each session (from D-090), accepted in chat before its contract text is written.

- C5: eight operation names, `FaceSelector`, two more `EdgeSelector` kinds, new optional parameters.
- C6: CAD-IR 0.3.
- C8: rows of the new operations. C13: batched operations.
- C14: check ids of table D.
- C15: feature types `datum_plane` (exists), `revolve`, `groove`, `shell`, `linear_pattern`, `polar_pattern`, `mirror`, `boss`, `hole`, with parameters and upstream; stored placement of a sketch.
- C18: following planes in the impact report; warning `SKETCH_PLANE_NOT_FOLLOWING` only for a fixed offset.

## 6. Tests required

### Unit

- Schemas of every operation and option: strict, no defaults, missing unit, wrong combination.
- Translator 0.3: mapping of every type, null values, first solid, chain rule, golden operation lists of the three parts; 0.1 and 0.2 schemas and goldens unchanged.
- Thread table: every size, unknown size, table complete with source.
- Both batch lists equal; names in C5; macro export of every new operation; malformed-operation tests (`tests/security`) cover the new names.

### Integration (real FreeCAD, result inspected in a new process)

- Each operation with a measured result against a hand-calculated number, and at least one refusal.
- The cases from section 1: copies that run off, overlap or hang loose are refused; a shell thicker than the part, a fillet that is too large; the shell never grows the part when `inward`.
- Robustness, one for each feature type: change an upstream length, then measure again. Among them: hole through a thicker plate, chamfer whose edges are renumbered, datum plane and sketch on a moved face, pocket up to a moved face.
- Stored placement: a change after which the rule matches no face, and one after which it matches two; both refused, with the message, and no document left.
- Old documents: the tests of D-073 and D-089 pass unchanged; the pinned drawing tests and the F24 hashes are unchanged.
- Three reference parts from CAD-IR 0.3 fixtures in `tests/fixtures/cad_ir/`: flange (6 tapped M8 holes on a bolt circle), shaft with keyway, enclosure with bosses and fillets. Their dimensions are fixture values chosen for the test, not standard parts. With batching off and on.

### End to end

- Each reference part as a workflow through the API with real FreeCAD: approve, run, validate, save a revision. No test-only route.

### Acceptance criteria

- The three reference parts build and validate on Linux. Changing an upstream length rebuilds each with all checks passing.
- Windows: deferred, no machine; recorded as unverified.

## 7. Definition of done

- Every test listed in section 6 passes; existing tests do not regress (collected test ids compared with `main` at `9ee2b59`, which has CH-2 after `F37-done`).
- Surface rule: reachable from the API and the web app as workflow steps; the agent part is F39 (section 4).
- Real acceptance on real FreeCAD on Linux, inspected in a fresh process. Windows is deferred and unverified (PROGRESS, Open issues). MockAdapter results never count as acceptance.
- `ruff check .`, `ruff format --check .` clean; `docs/openapi.json`, `api-schema.ts` and the capability matrix regenerated when they change; `schemas/cad_ir_0.3.json` current.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADRs, CONTRACTS version, CODEMAP, PROGRESS with evidence, user docs and known limitations updated; committed and tagged (tag push with the owner's approval).

**Checked on 2026-12-29, Linux, FreeCAD 1.1.4 (Snap); every number was run on this machine:**

| Item | Evidence |
|---|---|
| Tests of section 6, no regressions | Real FreeCAD 631 passed + 1 known skip of 632; batching off and on 625 + 1 of 626 each; drawing 133 of 133 in each; pinned 111 (`~/cadstudio_f38_full_run_a246040/results.txt`). Without FreeCAD 4451 passed, 8 skipped, 3 expected failures. Test names against `9ee2b59`: 4572 then, 5127 now, none lost, one renamed |
| Surface rule | The operations are workflow steps: `tests/unit/test_workflows.py`; the three parts run through the API in `tests/api/test_reference_parts_freecad.py` (4 tests). The agent part is F39 |
| Real acceptance, measured in a new process | The same 4 tests, and the shaft, flange and enclosure with their changes in `tests/adapters` |
| Window and browser | Window tests 5 of 5 runs, 11 tests each; Playwright 156 of 156; two browser tests on real FreeCAD, 1 passed each (15.4 s, 5.9 s) |
| Lint, format, generated files | ruff, format, openapi, `api-schema.ts`, capability matrix, `schemas/cad_ir_0.3.json` current |
| Error codes, secrets, untrusted content | C2 codes only; `tests/security` passed with the new operation names |
| Documents | D-090 to D-096, contracts 1.57, CODEMAP, PROGRESS, user guide, known limitations, changelog |
| CI | Green on `python`, `dependency-audit`, `clean-install`, push and pull request 18, `a246040` |
| Not verified | Windows: no machine. The live add-on was not reinstalled |

## 8. Handoff

Closed 2026-12-29. Results: PROGRESS, ledger row F38; decisions D-090 to D-096; contracts 1.57 (C5, C6, C8, C13, C14, C15, C18).

- **Evidence is for Linux only.** Windows is not verified.
- **For F39 (parts from text):** the target is CAD-IR 0.3, `PartIR` in `cad_ir/models/part.py`, translated by `cad_ir/translators/to_operations.py`. A null at any depth blocks its feature, also in an optional field. No operation has a default for a dimension, an angle or a direction. The chat makes none of the new shapes yet. "6 M8 holes" does not say tapped or clearance: F39 has to ask.
- **Examples to start from:** `shaft_with_keyway.json`, `flange.json`, `enclosure.json` in `tests/fixtures/cad_ir/`, each with its list of operations. Their sizes were chosen for the tests.
- **For F41 (STEP to an editable part):** the operations are `create_datum_plane`, `add_revolve`, `add_groove`, `add_linear_pattern`, `add_polar_pattern`, `add_mirror`, `add_boss`, `add_shell`, and `add_hole` with an entry or a thread. Not there: lofts, sweeps, tapered or two-sided pads, variable fillets.
- **For F45 (parameters):** `modify_parameter` takes lengths only, not an angle, a count or a direction. The studio writes no FreeCAD expression (`test_no_expressions_freecad.py`); a change that moves another stored size is refused (`cad_runtime/kept.py`).
- **Faces and edges by rule:** the rule is stored with the feature and applied again after every change. None, several or other matches refuse the change, and nothing is saved. Limit: the same number of edges in another place is accepted when FreeCAD lost all the old ones.
- **Threads** are data and a tapping-drill bore, 12 coarse sizes. The note on the drill values must stay in the user documents and the tool descriptions (D-092).
- **Sizes:** use `_exact_box` in `cad_runtime/validation.py`, never `optimalBoundingBox` directly: it raises on a shape without points. Drawings, assemblies and file conversion use it too since D-097 (F38-PLAIN-BOX, built after F38); a drawing step takes it from `_box_of_step`. STL alone stays on the box of the mesh. F38-BOX-ONCE is open (low).
- **Live add-on:** the runtime changed. On this computer 26 of 41 files match; it has to be installed again before the live view works. The new operations are not drawn step by step in the window.
- **Onshape:** the new operations answer `unsupported` with a reason.
- **Helpers of the owner's runs,** git-ignored in `output/f38_work`: `freecad_suite.py` (full run), `web_run.py` (web build and Playwright), `addon.py` (check before and after the installation); the window tests use `output/f37_work/s2/gui_runs.py`. The first three are bound to `a246040` (`COMMIT` in `freecad_suite.py`).
- **Unblocks:** F39, F41, F45 (their other dependencies stay).

## 9. Complexity and risks

Estimated complexity: **XL (3 sessions)**.

| Risk | Handling |
|---|---|
| FreeCAD reports success for a wrong pattern | Own calculation for each copy (section 3, D). |
| Edge and face names change after an upstream change | Stored criteria are resolved again; a different count fails the change. |
| The stored criteria change how old documents behave | Only sketches made with `on` have one; old tests of D-073 pass unchanged. |
| Plain operations change by accident | Existing FreeCAD tests, pinned drawings and hashes run in every session. |
| `PartDesign::Hole` behaves differently in another FreeCAD version | Every result is measured from the solid; the minimum version gate of F31 stays. |
| Scope growth | The lists above are closed; anything else goes to Open issues. |
