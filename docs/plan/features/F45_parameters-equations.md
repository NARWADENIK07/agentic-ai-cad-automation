# F45 — Parameters, equations and tolerances

| | |
|---|---|
| Phase | 11 Assemblies and product data |
| Milestone | M11 |
| Depends on | F38, F40 |
| Spec depth | outline |
| Branch | `feature/F45-parameters-equations` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F45` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** MecAgent drives dimensions with global variables and equations. Add named parameters with equations (a safe grammar, never `eval`), mapped to FreeCAD spreadsheet aliases and expressions so they survive in the native file, configurations as parameter sets, and per-parameter tolerances for drawings.

**User workflow.**

1. Open Parameters on a part; define `wall = 3 mm`, `boss_d = 2 * wall + 4 mm`.
2. Changing a driver goes through a change request with impact report.
3. Configurations are saved parameter sets (usable by batches).

## 2. Read first

- `cad_ir/`
- `automation_engine/workflows/`
- F40 patch code

## 3. Build

### Functional requirements

- Expression grammar: numbers with units, + − × ÷, parentheses, min, max, references; hand-written parser; cycle detection; unit checking.
- Native mapping to a FreeCAD Spreadsheet with aliases and feature expressions.
- Configurations = named parameter sets.
- Tolerances per parameter (± values or ISO 286 fit classes from a cited table).

### Non-functional requirements

- App and FreeCAD evaluate equations to the same value (cross-check test).
- No `eval` or `exec` anywhere (security test greps).

### Backend tasks

- Parser and evaluator in `cad_ir/expressions.py`; change path integration.

### Frontend tasks

- Parameters table editor with live evaluation and errors.

### CAD integration tasks

- Spreadsheet and expression writing; read-back.

### Database changes

- None (design_ir).

### API changes

- `GET /projects/{pid}/documents/{name}/parameters`; edits go through `POST /changes`.

## 4. Out of scope (do not build)

- Design tables from Excel files (batches already cover tables).

## 5. Contracts touched

- C6 expressions and tolerances (ADR).

## 6. Tests required

### Unit

- Parser fuzzing; cycles; units; tolerance table lookups.

### Integration

- Real FreeCAD: driver change regenerates dependants; spreadsheet values equal app values.

### End to end

- Edit a driver in the browser; impact report; apply.

### Acceptance criteria

- Three reference parts driven by equations; changing a driver rebuilds and validates on Windows.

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
| Expression features users expect (if/then, trig) | Closed grammar; additions only by ADR. |
