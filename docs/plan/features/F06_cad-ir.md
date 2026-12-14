# F06 — CAD-IR v0.1 and translator

| | |
|---|---|
| Phase | 1 CAD core |
| Depends on | F04 |
| Spec depth | detailed |
| Branch | `feature/F06-cad-ir` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F06`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

A versioned, CAD-neutral design representation with a feature dependency graph, plus a translator to registered operations for the supported subset.

## 2. Read first

- `docs/plan/CONTRACTS.md` C3, C5, C6
- `docs/plan/CODEMAP.md` (registered operation names and parameter models)

## 3. Build

- Pydantic v2 models in `cad_ir/models/`: `CADIR`, `Document`, `Parameter` (id, name, value or null, unit, tolerance, source, confirmed, critical), `Feature`, `Constraint`, `ValidationExpectation`, `CoordinateSystem`.
- Feature graph: topological order, cycle rejection, dangling-reference rejection, stable ids.
- Rules: a critical parameter may not have `source=default`. A feature that references a null critical parameter becomes `blocked_missing_parameters`. `confirmed=false` blocks approval downstream.
- Units normalized through `common.units`. No implicit units. Coordinate system required whenever positions appear.
- Serialization with `schema_version: "0.1"`. Export JSON Schema to `schemas/cad_ir_0.1.json`. Unknown critical fields are rejected; unknown optional fields are preserved.
- `cad_ir/translators/to_operations.py`: supported subset (`box`, `cylinder`, `rectangle_sketch`, `circle_sketch`, `extrude` → `add_pad`, `pocket`, `hole_pattern` with explicit positions, `fillet`, `chamfer`) → ordered registered operations. Returns a `TranslationReport` marking each feature `native | translated | limited | unsupported`. Unsupported features fail loudly.
- `cad_ir` imports no CAD library and no adapter.

## 4. Out of scope (do not build)

- Assemblies and drawings in CAD-IR (later features extend the schema)
- LLM generation of CAD-IR (F10)
- Adapter capability checks (F07)

## 5. Contracts touched

Implements C6. Any field rename needs an ADR.

## 6. Tests required

- The mounting-plate IR with `positions: null` → the hole feature is `blocked_missing_parameters`
- The same IR with positions → translates to sketch, pad, holes in dependency order
- Cycle and dangling reference rejected
- A default-sourced critical parameter rejected
- JSON Schema round trip; golden fixtures in `tests/fixtures/cad_ir/`
- Importing `cad_ir` does not import FreeCAD (test inspects imports)

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Translator output executes through the registry for the flagship plate (verified with the F02–F04 operations)
- [ ] `schemas/cad_ir_0.1.json` generated and committed
- [ ] CONTRACTS C6 matches the models
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Model and translator import paths
- Feature types supported and their operation mapping
- Fixture locations

- **Imports:** `from cad_ir import CADIR, parse_cad_ir, loads, dumps`; `from cad_ir.translators.to_operations import build_report, translate_to_operations, TranslationReport, PlannedOperation`; `from cad_ir.feature_graph import topological_order`.
- **Supported types -> operations:** `box`->`create_box`, `cylinder`->`create_cylinder`, `rectangle_sketch`/`circle_sketch`->`create_sketch`, `extrude`->`add_pad`, `pocket`->`add_pocket`, `hole_pattern`->`add_hole`, `fillet`->`create_fillet`, `chamfer`->`create_chamfer`. Parameter keys per type: `cad_ir/models/feature_types.py`.
- **Running the output:** step 0 runs with no source; each step's `source_document` is the previous step's `document_name` (see `tests/adapters/test_cad_ir_freecad.py`). The flagship plate gives 120x80x10 minus 4 holes of 8 mm (verified by FreeCAD).
- **Errors:** invalid IR `CAD_IR_INVALID` (`details.problems`); unsupported `CAPABILITY_UNSUPPORTED` (`details.features`); missing values `CLARIFICATION_REQUIRED` (`details.missing`, entries `field:<name>` / `param:<id>`).
- **Fixtures:** `tests/fixtures/cad_ir/` (plate with positions, plate with `positions: null`, golden operations). Schema: `schemas/cad_ir_0.1.json`, regenerate with `python -m cad_ir.serialization.schema`.
- **Gotchas:** status is derived on load; unknown fields fail unless `x_*`; ids are lower-case snake_case, at most 56 chars; `constraints`/`validation_expectations` are not translated (listed in `report.ignored`); a repeated parameter in one sketch becomes an `equal` constraint; `approval_blockers()` lists unconfirmed parameters.
