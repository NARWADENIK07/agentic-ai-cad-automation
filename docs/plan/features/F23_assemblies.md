# F23 — Assembly intelligence

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F07, F10 |
| Spec depth | detailed |
| Branch | `feature/F23-assemblies` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F23`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

Build an assembly from existing parts with explicit joints, inspect where each component ended up and how many degrees of freedom remain, and check pairs of components for geometric interference. The slice is the **engine layer**: CAD-IR, operations, adapters, inspection, interference. No agent intent, API route or UI screen for assemblies (section 4).

Facts found when this spec was written (2026-12-15, FreeCAD 1.1.4 on the F00 machine):

- `import Assembly, JointObject, UtilsAssembly` succeeds in the FreeCAD interpreter, so the Assembly workbench is installed. `probe_runtime` already reports `modules.assembly`; `build_capabilities` already sets `features.assembly` from it (`cad_adapters/freecad/adapter.py`).
- `CADIR.document.document_type` is `Literal["part"]` and `schema_version` is `Literal["0.1"]` (`cad_ir/models/ir.py`). Feature types are a closed list (`feature_types.py`).
- `agent_core/planning/ir_builder.py` `EXECUTABLE_INTENTS` has three part intents; the agent cannot plan assemblies.
- `engineering/change_intelligence/analyzers.py` lists `assemblies` as a required downstream kind that is always `not_analyzed` today. It can be filled by `register("assemblies", fn)` without touching other files.
- `freecad_runtime.py` is about 2000 lines; the F23 handlers go in their own section, same file (the interpreter cannot import repo modules, F03 note).

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C6, C8, C12, C13, C14, C15 (already read at start)
- `docs/plan/CODEMAP.md` (already read at start)
- `cad_ir/models/ir.py`, `cad_ir/models/feature_types.py`, `cad_ir/translators/to_operations.py`
- `cad_adapters/freecad/adapter.py` (`build_capabilities`, operation table), `cad_adapters/mock/adapter.py`
- `cad_engine/schemas/features.py` (how `EdgeSelector` and the parameter schemas are written)
- `cad_engine/runtime/freecad_runtime.py`: only `_run_modeling`, `MODEL_HANDLERS`, `_probe_runtime`, `_measure_holes`
- `agent_core/policy.py`, `engineering/change_intelligence/analyzers.py` (to confirm the risk rule and the analyzer hook; no change planned)

## Spike result (step 0, FreeCAD 1.1.4, 2026-12-15)

Measured with scratch scripts (deleted). Use these facts; do not re-derive them.

- Assembly = `Assembly::AssemblyObject`; joints live in `asm.newObject("Assembly::JointGroup","Joints")`; each joint is `jg.newObject("App::FeaturePython", name)` then `JointObject.Joint(j, type_index)` (index in `JointObject.JointTypes`: 0 Fixed, 1 Revolute, 3 Slider). Grounding: `JointObject.GroundedJoint(gj, component)`.
- Reference format: `j.Reference1 = [component, [element, vertex]]`; for a face-center connector pass the face name in both slots (`["Face6","Face6"]`). A blank vertex slot silently gives an identity placement and the joint does nothing. After setting both, set `j.Placement1/2 = j.Proxy.findPlacement(j, j.ReferenceN, 0|1)`, recompute, then `asm.solve()` (0 = solved).
- Faces and edges are chosen by geometry (normal and center from `Shape.Faces[i]`), then named only to build the reference; the request never carries names.
- Fixed joint: grounded 20x20x10 box A, free 10x10x10 box B started at (50,50,50). Face joint (A top, B bottom) gave B at (5,5,10): flush and centered, solve 0. A revolute joint on the same faces also solved to 0.
- **Cross-document links work** (`App.Link` with `LinkedObject` from another saved document) **only if the assembly document is saved first** ("Owner document not saved" otherwise). Volume reads through the link. Saved and reopened: children, placements, joint references and `solve()` all persisted.
- **Degrees of freedom are not readable** from the Assembly API (no dof method). Available: `solve()` code, `isPartGrounded`, `isPartConnected`. Decision: `degrees_of_freedom.method` is `computed` = 6 per non-grounded component minus the joint rows (fixed 6, revolute 5, slider 5), assuming independent joints; the report says redundant or conflicting joints are not detected beyond a non-zero solve code. Verified by measured pose, not by a solver count.
- Gotchas: Snap FreeCAD cannot read `/tmp`; run from the workspace under home; start with `stdin=DEVNULL`.

## 3. Build

Order matters: step 0 decides whether the rest is feasible.

0. **Spike (no repo changes beyond a scratch script).** In FreeCAD 1.1.4, in one script: make two `Part::Box` documents, build an assembly with two links, create a Fixed joint and a Revolute joint by selecting faces/edges by geometry, `solve()`, read back placements and the solver result. Record in the ADR what the Assembly API gives: solve return code, whether degrees of freedom are readable, whether cross-document links work. If degrees of freedom are not readable, they are computed from the joint vocabulary (below) and checked against measured motion; the report says which.
1. **ADR D-034 and CONTRACTS 1.10** (C5 names, C6 schema 0.2, C8 capability rows, C13 runtime ops, C15 `inspect_assembly` model, risk rule). Tests that lock the names.
2. **CAD-IR 0.2** (`cad_ir/`): `schema_version` accepts `0.1` and `0.2` (0.1 documents keep loading unchanged; a golden test pins that). `document_type` becomes `part | assembly`. An assembly document carries an `assembly` block, a part document must not:
   - `components[]`: `{id, source_document, source_revision_id | null, source_sha256 | null, placement: {position_mm [x,y,z] | null, rotation_deg [rx,ry,rz] | null}, grounded: bool, suppressed: bool}`. The source is an existing document of the project; the IR never embeds geometry. Position null means "not stated"; it is never defaulted to the origin (CLAUDE.md rule 5).
   - `joints[]`: `{id, type, component_a, component_b, reference_a, reference_b, parameters, suppressed}`. `type` is `fixed | revolute | slider`. `reference_*` is a **geometric selector** (`FaceSelector`/`EdgeSelector` style: kind, axis or normal, position along an axis, `expected_count`), never a CAD object name. Parameters: revolute `{axis_offset_mm | null, limits_deg: {min, max} | null}`; slider `{limits_mm | null}`; fixed none. Missing required values make the joint `blocked_missing_parameters`.
   - Validation: component ids unique, joint endpoints exist, a component cannot be joined to itself, at least one grounded component for a solvable assembly (warning, not error, if none), joint graph reported as connected or not.
   - Regenerate `schemas/cad_ir_0.2.json` (keep `cad_ir_0.1.json`; both are committed and a test checks both are current).
3. **Schemas and operations** (`cad_engine/schemas/assembly.py`, strict Pydantic, lengths as C3 quantities in, mm out): `create_assembly`, `insert_component`, `place_component`, `add_joint`, `inspect_assembly`, plus the read-only `check_interference`. `create_assembly` and `check_interference` are additions to the four the outline names: an assembly document has to be created before a component can be inserted, and interference is a separate read-only call so it can run on any revision. Each carries `operation_id` and is idempotent per C5.
4. **Runtime** (`freecad_runtime.py` assembly section): handlers for the six operations inside one `Assembly::AssemblyObject`. The source part is opened read-only from the workspace and linked or copied as the spike decides; the source file is never modified (rule 7). Joints are built from selector-resolved references. Every handler ends in a C14 report with these check ids: `recompute_ok`, `component_count`, `component_placed_<id>` (expected vs measured position and rotation, tolerance C3), `joint_count`, `joint_solved_<id>`, `solver_ok`, `dof_total`. `inspect_assembly` returns the C15-style model: components (id, source document and sha256, position, rotation, bounding box, grounded, suppressed), joints (type, endpoints, state), `degrees_of_freedom` `{total, method: "solver" | "computed", per_component[]}`, `validation`.
5. **Capability gating** (`cad_adapters/freecad/adapter.py`): the six operations are `native` only when `modules.assembly` is true and Part is present; otherwise `unsupported` with a `reasons` entry, and calling one returns `CAPABILITY_UNSUPPORTED` before any process starts. Joint types beyond `fixed | revolute | slider` are not offered; the capability report lists the supported joint types as `features.assembly_joints` (a list, empty when unsupported). `MockAdapter` implements the same operations deterministically (transforms and axis-aligned box math, simulated flag on) so every non-FreeCAD test runs; the conformance suite gains an assembly group that both adapters pass or skip by capability.
6. **Translator**: `to_operations` maps an assembly IR to ordered operations (`create_assembly`, one `insert_component` per component, `place_component` where a placement is stated, one `add_joint` per non-suppressed joint). A joint or component with null required values is `blocked_missing_parameters`; translation fails with `CLARIFICATION_REQUIRED` and lists the missing items. Nothing is guessed.
7. **Interference check** (`check_interference`): for each pair of non-suppressed components, bounding boxes first (skip when separated by more than the tolerance), then the exact common volume of the two shapes in their placed positions. A pair interferes when the common volume exceeds `max(volume_abs_floor_mm3, volume_relative x smaller component volume)` (C3 volume tolerance 1e-4; floor 1 mm3, configurable). Faces that merely touch have zero common volume and are **not** interference. The result lists `pairs[]` `{a, b, common_volume_mm3, bbox_overlap_mm}`, `checked_pairs`, `skipped_pairs`, the tolerance used, and the fixed text label `geometric_check: true` with the note "Geometric overlap of the placed solids only. Not a clearance, fit, tolerance stack or motion check." It never says an assembly is acceptable. Components that have no solid are listed as `not_checked`, not as passing.
8. **Risk** (C12, `agent_core/policy.py` is not edited; the plan risk is set by the translator or planner): `inspect_assembly` and `check_interference` are `read`; `create_assembly` of a new document is `low`; `insert_component`, `place_component`, `add_joint` or suppression on an **existing** assembly document are `high` (assembly-wide). Approval always applies to `high` and shows explicit confirmation. A test pins the table.
9. **Downstream analyzer** (NOT BUILT, see ADR D-034 deviation 5; kept here as the original text): register `assemblies` in `engineering/change_intelligence/` so a part change reports which assemblies of the project use the part (by `source_document` in stored assembly inspections). If skipped, record it in Open issues; it must not delay the rest.
10. Docs: ADR D-034, CONTRACTS 1.10 and the PROGRESS log, CODEMAP rows, `docs/CAPABILITY_MATRIX.md` regenerated, handoff section below.

**Rule from the F22 handoff caution (confirmed with the user at go-ahead):** assembly code never reads `recognized` items or the `extrusion` / `hole` labels, and never infers a component's shape from them. Geometry comes from the real solid (placement, bounding box, common volume) and joint references from geometric selectors on faces and edges. Components that are history-free STEP imports (`provenance.feature_history: none`) are allowed, since only their solid is used. A test inserts a part with rounded corners (a filleted extrusion) and checks that interference matches the analytic volume (946.35 mm3, where a rectangular-prism assumption gives 1000). A slot was not added to that test.

## 4. Out of scope (do not build)

- Motion studies, simulation, kinematics, collision during motion
- Exploded view generation (later)
- Any joint type beyond `fixed | revolute | slider` (cylindrical, ball, planar, parallel, gears, belts) even when FreeCAD has them
- An agent intent ("assemble these parts"), natural-language joint extraction, API routes and web UI for assemblies. They are Open issues for a later feature.
- Bridge support (the bridge adapter answers `CAPABILITY_UNSUPPORTED` for the new operations)
- STEP assemblies, nested sub-assemblies, patterns, mates by CAD names, clearance or tolerance analysis
- Changing the F21 change-request flow (only the optional analyzer registration in step 9)

## 5. Contracts touched

C5 (six new operation names), C6 (schema 0.2: assembly block, `document_type`), C8 (assembly operations and `features.assembly_joints`), C12 (the assembly risk rule), C13 (new runtime operations), C15 (assembly inspection model). Shape changes are additive; 0.1 documents and every existing operation keep their behavior. ADR D-034, CONTRACTS version 1.10.

## 6. Tests required

Without FreeCAD (`unit`, MockAdapter):

- IR 0.2: valid two-part assembly loads; 0.1 fixtures still load and the committed 0.1 schema is current; unknown joint type, duplicate component ids, dangling endpoint, self-joint are `CAD_IR_INVALID`; a part document with an `assembly` block is rejected
- Translator: operation order; a revolute joint without its required value gives `CLARIFICATION_REQUIRED` listing the item and the placement is never defaulted
- Capability gating: with `assembly` false the six operations are `unsupported` with reasons and calls return `CAPABILITY_UNSUPPORTED` without launching anything
- Risk table (read, low, high) and that `high` demands explicit confirmation
- Interference math on the mock: overlapping boxes found with the right common volume, separated boxes absent, touching faces absent, suppressed and solid-less components listed, label text present
- Golden scenario "two-part assembly" fixture in `tests/fixtures/` (IR plus expected operations and expected inspection numbers)

With FreeCAD (`freecad` marker, real 1.1.4):

- Two-part assembly with an explicit fixed joint: component B ends at the expected position (tolerance 0.01 mm), `degrees_of_freedom.total` is 0, source files byte-identical afterwards
- Two-part assembly with a revolute joint: 1 degree of freedom, B's placement matches the expected pose, the report states which method gave the DoF count
- Interference: overlapping parts report a common volume equal to the analytic value within `volume_relative`; the same parts after a separating move report none
- A missing selector match (`expected_count` mismatch) fails with `INVALID_OPERATION` and `details.matched`
- The assembly document survives save and reopen with the same inspection (independent validation, rule 6)

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] No use of recognition labels; rounded-corner extrusion test passes (`test_interference_uses_the_real_solid_not_a_prism_assumption`)
- [ ] Spike result recorded in ADR D-034 (what the Assembly API gives, how DoF is obtained)
- [ ] Golden scenario 'two-part assembly' added to the test suite (mock and real FreeCAD)
- [ ] Interference detected for overlapping parts, absent for separated parts, labeled as a geometric check
- [ ] Missing joint parameters give `CLARIFICATION_REQUIRED`, never a guess
- [ ] Capability gating proven with the assembly module reported absent
- [ ] Existing tests still pass (F22 baseline: 1040 passed + 2 skipped, not integration, not ollama), `ruff` clean, openapi and capability matrix current
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Assembly IR additions
- Joint vocabulary and adapter support
- How DoF is obtained and what the interference check does and does not claim

Written 2026-12-15 at the end of F23. Facts only.

**Assembly IR additions.** CAD-IR 0.2 is a *separate* model `AssemblyIR` in `cad_ir/models/assembly.py` (not a change to `CADIR`; ADR D-034). `parse_cad_ir` routes on `schema_version`; `schemas/cad_ir_0.2.json` is committed. Translator: `cad_ir/translators/assembly.py` (`translate_assembly`, `build_assembly_report`). Fixtures: `tests/fixtures/assembly/two_part.json` and `two_part.operations.json`. A part IR claiming `0.2` is now routed to `AssemblyIR`, so the old test that used `0.2` as "wrong version" uses `0.3`.

**Operations and where they live.** Schemas `cad_engine/schemas/assembly.py` (`ASSEMBLY_OPERATIONS`, `JOINT_TYPES`, `normalize_assembly_params`); executor wiring in `cad_engine/executor/primitives.py` (`SUPPORTED_OPERATIONS`, `READ_ONLY_OPERATIONS`); runtime section "assemblies (F23)" in `cad_engine/runtime/freecad_runtime.py` (`_op_*`, `MODEL_HANDLERS`); FreeCAD adapter `_finish_assembly` adds degrees of freedom and the interference verdict; pure rules in `engineering/assembly_engine/` (`dof`, `verify`, `interference`, `risk`, `boxes`); mock in `cad_adapters/mock/assembly.py`.

**Joint vocabulary and adapter support.** `fixed` (6 rows), `revolute` (5), `slider` (5); planar faces only, chosen by `{kind: planar_face, normal, extreme}`; no offset, angle or limit parameters. FreeCAD (1.1.4, Linux): native when the probe reports Assembly and Part; verified with a primitive and a PartDesign Body as components. Mock: simulated from scripted bounding boxes, opposed-normal faces only. Bridge: not supported (no new command is allowed; `execute_operation` would forward but nothing was tested through the bridge).

**How DoF is obtained.** Computed by the app, `method: "computed"` always (FreeCAD gives none): `6 x free - rows`, independent joints assumed; negative `raw` means over-constrained. It is not a solver result and is not a measurement.

**What the solver check does and does not claim.** `solve()` returned 0 for a joint that could not hold (gap 20 mm, spike and `test_a_conflicting_second_joint_is_reported_not_hidden`), so every joint's connector gap is re-measured after the solve (`joint_satisfied_<id>`); a non-zero code is the failed check `solver_ok`. In the conflict case the solver kept the newest joint and broke the earlier one, so the failed check can name either joint.

**What interference does and does not claim.** Exact `common` volume of the placed solids, bounding-box prefilter, verdict by `is_interference` (floor 1 mm3, relative 1e-4 of the smaller volume). Touching is not interference. It is labeled `geometric_check` and says it is not clearance, fit, tolerance stack or motion. Poses are those stored from the last solve (`check_interference` does not re-solve).

**Gotchas.** (1) A joint reference needs the face name in both slots; a blank slot silently does nothing (guarded in the schema and `_reference_ok`). (2) The assembly document must be saved before `App::Link` to another document works; the runtime opens a saved copy each step. (3) `inspect_assembly` re-solves in memory and does not write. (4) A part whose root object is displaced from the origin is refused. (5) Face frame rotation about the normal comes from FreeCAD's own face frame; no parameter controls it (open issue). (6) Snap FreeCAD cannot read `/tmp`.
