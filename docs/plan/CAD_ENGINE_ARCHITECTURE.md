# CAD engine architecture

Deliverable G of the v2 blueprint. It describes the CAD-independent core with CAD-specific adapters as built (F02–F28), and how v2 extends it. Normative shapes live in `CONTRACTS.md` (C5, C6, C7, C8, C12–C15); this file explains them and records the extension plan.

## 1. Layers

```mermaid
flowchart TB
  ir[CAD-IR<br/>0.1 part, 0.2 assembly, 0.3 part v2, C22 drawing spec] --> tr[Translators<br/>IR to operations, parity labels]
  tr --> reg[Operation registry + Pydantic schemas<br/>C5: name, version, params, risk, capabilities]
  reg --> pol[Policy and capability check<br/>C8, C12]
  pol --> ad[CADAdapter C7<br/>FreeCAD · Mock · Onshape · Bridge]
  ad --> ex[Executor<br/>staging, process, timeouts, env allowlist]
  ex -->|request.json / response.json C13| rt[[FreeCAD runtime<br/>freecadcmd, own Python]]
  rt --> chk[Runtime self-checks C14]
  ex --> insp[Independent re-inspection C15<br/>fresh process]
  insp --> val[Validation vs plan expectations,<br/>rule packs, drawing 3-way checks]
  val --> rev[Revision store<br/>promote or discard]
```

Rules that hold at every layer: geometry is chosen by criteria, never by names such as `Edge7` (topological naming); nothing outside the registry runs; missing values are never defaulted; a passing exit code is not success.

## 2. FreeCAD evaluation

| Area | What FreeCAD offers | How we use it | Status and limits |
|---|---|---|---|
| Part Design | Body, Pad, Pocket, Hole, Fillet, Chamfer, Revolution, Groove, patterns, Mirror, Thickness (shell), datum tools (1.1) | Pad, pocket, holes, fillet, chamfer, modify parameter (F03, F04) | v2 adds revolve, groove, patterns, mirror, shell, datums, holes v2 (F38) |
| Sketcher | Constraint solver with DoF reporting | Constrained rectangles and circles; DoF reported | v2 adds polylines, arcs, slots, more constraint kinds (F38) |
| Part | Primitives, booleans, STEP/IGES/STL I/O, shape analysis | Primitives; import and export with round-trip checks (F22) | Geometry-only imports have no history |
| TechDraw | Pages, SVG templates with editable fields, part views, projection groups, sections, details, dimensions, annotations, hatching; export PDF/SVG through `TechDrawGui`, DXF through `TechDraw.writeDXFPage` | Views and dimensions headless; files written by the app (D-035) | `TechDrawGui` does not load headless, so native PDF/SVG export needs the GUI; sections, details, hidden lines, templates: spike in F33 |
| Assembly workbench (1.0+) | Joints (fixed, revolute, slider, cylindrical, distance…), solver, exploded views and BOM in recent versions | Fixed, revolute, slider on planar faces (F23) | Solver code 0 is not trusted (D-034); 1.0.0 frame bug (F32); exploded view and BOM headless: spike in F46 |
| Materials (1.0+) | Material library and cards | Not used | F44 spike |
| Spreadsheet and expressions | Aliases, expression engine, configurations | Not used | F45 maps CAD-IR expressions to them |
| Topological naming | Mitigations in 1.0+, still not a guarantee | Avoided: selectors by geometry (C5 `EdgeSelector`) | Keep the rule in every new operation |

## 3. Interfaces

### 3.1 CAD engine interface (C7)

`connect` · `disconnect` · `health_check` · `get_capabilities` · `inspect_document` · `execute_operation` · `validate_document` · `export_document`, each returning a C1 envelope. Optional protocols, checked with `isinstance`: `DocumentImporter` (F21), `GeometryImporter` (F22). v2 adds, each as an optional protocol so adapters that cannot do it simply do not implement it:

| Protocol | Feature | Purpose |
|---|---|---|
| `ShapeInspector.inspect_shape(ref)` | F33 | Facts about any solid (primitives, imports), not only PartDesign Bodies |
| `BatchExecutor.execute_steps(steps)` | F37 | Protocol v2: many operations in one process |
| `GeometryComparer.compare(ref_a, ref_b)` | F48 | Symmetric difference and measured deltas |
| `LiveSession` | F52 | Transactions in an open document (FreeCAD add-on only) |

### 3.2 Operation registry (C5)

Each entry: `name`, `version`, parameter model (strict Pydantic, `extra="forbid"`, no defaults for engineering values), `risk` (C12), `requires_capabilities`, `idempotent`, handler. Repeating an `operation_id` against the same revision returns the stored result.

Current operations (25): primitives (4), `create_sketch`, `add_pad`, `add_pocket`, `add_hole`, `create_fillet`, `create_chamfer`, `modify_parameter`, `inspect_document`, `validate_document`, `save_document`, `export_document`, assembly (6), drawing (4). Planned: F33 (5), F38 (about 12), F44 (material), F45 (spreadsheet/expressions), F46 (exploded view).

### 3.3 Operation schema rules

1. Units are explicit; lengths in mm and angles in degrees after normalisation (C3).
2. A geometric reference is a criterion (face normal and extreme, cylinder axis and radius, bounding-box corner, feature id plus role), never a CAD object name.
3. Every operation states what its independent check measures (C14 check ids), decided before the handler is written.
4. A new operation needs: schema tests, a real FreeCAD test that re-inspects in a fresh process, a capability row with a reason when not `native`, and a mock adapter simulation.

### 3.4 CAD intermediate representation

| Version | Scope | Notes |
|---|---|---|
| 0.1 | Parts: box, cylinder, rectangle and circle sketches, extrude, pocket, hole pattern, fillet, chamfer | Linear chain; parameters with `source` and `confirmed`; critical values cannot be `default` |
| 0.2 | Assemblies (separate `AssemblyIR`) | Components with pinned source sha256; joints with face references |
| 0.3 (F38) | Parts v2: revolve, groove, patterns, mirror, shell, datums, holes v2, sketch v2; DAG with branches | 0.1 documents keep parsing; 0.3 is a superset model routed by `schema_version` |
| Expressions (F45) | Parameter expressions and tolerances inside 0.3 | Hand-written parser, no `eval` |
| C22 drawing spec (F33) | Drawing as data: standard, projection, sheet, views by kind, title block, layout | Hash-bound like plans |

The IR is stored per revision (`cad_revisions.design_ir`, F39), which makes parameter diffs (F48), language edits (F40) and reconstruction (F41) possible.

## 4. Execution lifecycle

```mermaid
sequenceDiagram
  participant S as Service / agent
  participant A as Adapter
  participant X as Executor
  participant F as FreeCAD process
  participant R as Revision store
  S->>A: capability check (C8)
  S->>S: policy (C12) and approval (plan hash)
  S->>R: stage copy of source revision
  loop each step (v1) or one batch (v2, F37)
    A->>X: operation request (validated params)
    X->>F: request.json, timeout, env allowlist
    F-->>X: response.json + self-checks
  end
  S->>A: inspect in a fresh process (C15)
  S->>S: validate against plan expectations, rule packs
  alt all checks pass
    S->>R: promote staged copy as new revision
  else any check fails
    S->>R: discard staged copy (nothing promoted)
  end
```

Document lifecycle: source revision (immutable) → staged copy (scratch) → per-step documents → validated result → promoted revision (new number, parent link, sha256). Rollback creates a new revision from an older one; nothing is rewritten. Scratch documents are purged by the F55 garbage collector.

## 5. Validation pipeline

| Stage | Check | Owner |
|---|---|---|
| 1 Schema | Strict Pydantic parameters; units | App |
| 2 Capability | Operation level on this adapter and CAD version | Adapter probe |
| 3 Policy | Risk tier, approval, assumed values shown | Agent / service |
| 4 Runtime self-checks | Feature valid, solver status, volume deltas, counts | Runtime |
| 5 Independent inspection | Reopen the saved file in a fresh process; measure bounding box, volume, solids, holes, features | App + runtime |
| 6 Plan expectations | Measured values vs IR expectations within C3 tolerances | App |
| 7 Rule packs | Closed-vocabulary checks (F26) | App |
| 8 Domain checks | Drawings: three-way dimension checks, arrangement, vector-only PDF (F33). Assemblies: joint faces measured independently of the solver (F32). Conversions: round trip | App |
| 9 Promotion | Only when every required check passes; a `warn` is shown, a `fail` blocks | Service |

`unmeasured` is a status, never a pass.

## 6. Error handling and results

Every call returns C1. Failures use C2 codes with fixed HTTP statuses (`common/errors.py`). Only transient failures are retryable. Recovery in the agent is bounded (two attempts per step, three per run) and deterministic: it may retry a timeout or re-stage a copy; it never asks the model to invent a different geometry without a new approval. Execution results carry `operation_id`, adapter and CAD version, duration, warnings, checks and artifacts (native file, exports, preview mesh) with sha256.

## 7. Adapter boundaries and multi-CAD

| An adapter may | An adapter may not |
|---|---|
| Translate registered operations into its CAD's API | Contain agent logic or call the LLM |
| Report capabilities from a runtime probe | Hard-code universal support |
| Mark `translated` or `limited` with a reason | Substitute a different feature silently |
| Refuse with `CAPABILITY_UNSUPPORTED` before any process | Return success without measurements |

Different CAD systems do not expose identical capabilities. Parity is measured per operation (`docs/CAPABILITY_MATRIX.md`, conformance suite). Onshape uses only documented requests and has never made a live call (F53). SOLIDWORKS requires a licensed Windows host and would run through the bridge executor (F29 stays SKIPPED until one exists).

## 8. Isolated execution and process management

Today: one `freecadcmd` process per operation, per-run temp directory, environment allowlist (L-17), bounded output (F30-02), process-tree kill on timeout or cancel, workspace under the user's home (Snap cannot read `/tmp`).

v2 (F37): protocol v2 runs a plan's steps in one process with per-step results streamed to a file, so a crash keeps finished steps and cancellation still kills the tree. Isolation stays **per job** (no long-lived FreeCAD worker shared between users), because a shared FreeCAD process can leak state across documents and users. A persistent pool is a later option only if measurements on Windows show process start dominates.

## 9. Runtime modularisation (F37)

```
cad_runtime/
  __init__.py      protocol version, dispatcher
  context.py       request/response, logging, tolerances
  primitives.py    box, cylinder, sphere, cone
  sketch.py        sketches and constraints
  features.py      pad, pocket, revolve, patterns, shell, mirror
  holes.py         holes v1 and v2
  edges.py         fillet, chamfer, selectors
  inspection.py    inspect_document, inspect_shape, recognition
  conversion.py    import, export, round trip, preview mesh
  assembly.py      assembly operations and measurements
  drawing.py       TechDraw operations and DXF
```

Constraints: only FreeCAD modules and the standard library; syntax compatible with the oldest supported FreeCAD-bundled Python; `py_compile` in CI with that interpreter; an isolation test proves no app module imports it and it imports no app module.

## 10. Live session design (F52)

The add-on runs inside the FreeCAD GUI, so it executes the same `cad_runtime` handlers in-process on the open document. Every approved plan is one FreeCAD transaction (`openTransaction` / `commitTransaction`), so Undo reverts it. Before applying, the add-on compares the document's current state hash with the one the plan was made from and refuses on mismatch. Validation runs after apply; "Save as revision" saves a copy and uploads it to the project, where the fresh-process inspection runs as for any revision. The system never saves over the user's file. This changes CLAUDE.md rule 7 for live mode only and needs an ADR in F52.
