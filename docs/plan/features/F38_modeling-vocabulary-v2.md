# F38 — Modeling vocabulary v2 and CAD-IR 0.3

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F37, F06, F04 |
| Spec depth | outline |
| Branch | `feature/F38-modeling-vocabulary-v2` |
| Estimated size | XL (3 sessions; may split at `/start-feature` into F38a sketches, datums, revolve and F38b patterns, shell, holes v2) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F38` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** MecAgent's own examples (a flange with 6 M8 holes, a shaft with a keyway, an enclosure with bosses and fillets) need operations we do not have. Add the PartDesign vocabulary for common prismatic and turned parts as registered, typed, independently validated operations, and CAD-IR 0.3 feature types for them.

**User workflow.**

1. No new screen. A CAD-IR 0.3 document (hand-written in this feature; model-written in F39) builds such parts and validates them.

## 2. Read first

- `cad_engine/schemas/`
- `cad_runtime/` (from F37)
- `cad_ir/`
- `schemas/cad_ir_0.1.json`
- CONTRACTS C5, C6, C14, C15
- ADR D-014, D-015, D-017

## 3. Build

### Functional requirements

- Sketch v2: closed polylines, arcs, slots, rounded rectangles, construction geometry; constraints tangent, perpendicular, parallel, angle, point-on-object (F03 gap).
- Datum planes (offset and angle) using FreeCAD 1.1 datum tools; hole and feature sketches derive their plane from dependencies (fixes the F04 `SKETCH_PLANE_NOT_FOLLOWING` caveat).
- Features: revolve, groove, pad/pocket through-all and up-to-face, shell, linear pattern, polar pattern, mirror, boss on a face.
- Holes v2: through and blind, counterbore, countersink, cosmetic thread with a size table (M2–M24 coarse) carried with its cited source.
- Fillet and chamfer selectors by face and by loop, in addition to the F04 edge selectors.
- CAD-IR 0.3 (parts): feature types for all of the above; 0.1 and 0.2 unchanged; `parse_cad_ir` routes by version.

### Non-functional requirements

- Geometry chosen by criteria only, never by `EdgeN`/`FaceN` names.
- Every operation has an independent check (analytic volume where possible, feature counts, re-measured holes).
- Upstream dimension change rebuilds downstream features (robustness test per feature type).

### Backend tasks

- Schemas, translator for 0.3, JSON Schema `schemas/cad_ir_0.3.json`, mock adapter support, Onshape capability rows (`unsupported` where undocumented).

### Frontend tasks

- None beyond the capability matrix page if one exists.

### CAD integration tasks

- Runtime handlers in `cad_runtime/` modules; capability probe rows.

### Database changes

- None.

### API changes

- None (capabilities route reflects new operations).

## 4. Out of scope (do not build)

- Lofts, sweeps, freeform surfaces, sheet metal, threads as real helices.

## 5. Contracts touched

- C5 new operation names; C6 CAD-IR 0.3; C14 check ids; C15 feature data (ADR).

## 6. Tests required

### Unit

- Schema tests per operation (strict, no defaults); translator 0.3 mapping; thread table lookups.

### Integration

- Real FreeCAD test per operation with re-measurement; robustness tests (change pad length → hole still through); three reference parts (flange, shaft with keyway, enclosure with bosses and fillets) from CAD-IR 0.3 fixtures.

### End to end

- Reference parts built through the API (`/requests` with a supplied IR through a test-only route or the CLI) on Windows.

### Acceptance criteria

- The three reference parts build and validate on Linux and Windows; editing an upstream parameter rebuilds with all checks passing.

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

Estimated complexity: **XL (3 sessions; may split at `/start-feature` into F38a sketches, datums, revolve and F38b patterns, shell, holes v2)**.

| Risk | Handling |
|---|---|
| PartDesign failure modes (shell self-intersection, pattern overlap) | Mapped to `GEOMETRY_VALIDATION_FAILED` with reasons; tests for each. |
| Scope growth | The list above is closed; anything else goes to Open issues. |
