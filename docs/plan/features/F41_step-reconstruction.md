# F41 — STEP-to-CAD v2: feature reconstruction

| | |
|---|---|
| Phase | 10 Reverse engineering |
| Milestone | M10 |
| Depends on | F22, F38, F39 |
| Spec depth | outline |
| Branch | `feature/F41-step-reconstruction` |
| Estimated size | XL (3 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F41` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** MecAgent describes STEP-to-SLDPRT with a reconstructed feature tree. Ours imports geometry with hole recognition only (F22). Reconstruct a CAD-IR 0.3 for prismatic and turned parts, rebuild it natively, and prove geometric equivalence; when equivalence fails, keep the part geometry-only and say which features were not explained.

**User workflow.**

1. Upload STEP (existing import).
2. Start reconstruction (job).
3. Review the proposed feature list with a confidence per feature.
4. Rebuild on a staged copy; equivalence check.
5. Accept → parametric revision with provenance `reconstructed`.

## 2. Read first

- `engineering/conversion/`
- `cad_runtime/` recognition code
- CONTRACTS C7 (`GeometryImporter`), C15 (`recognized`)
- ADR D-033

## 3. Build

### Functional requirements

- Recognise stock (extrusion profile from end faces, revolution profile), pockets, holes (including counterbore and countersink), fillets, chamfers, linear and polar patterns.
- Equivalence: volume within 1e-4 relative, bounding box within 0.01 mm, symmetric-difference volume below a tolerance, face class counts equal.
- Partial result never labelled parametric.

### Non-functional requirements

- Time limit per part; parts above 2,000 faces skipped with a reason (existing guard).
- Recognition prefers silence over guessing (D-033).

### Backend tasks

- `engineering/reconstruction/` (pure), job kind `reconstruct`, provenance column.

### Frontend tasks

- Reconstruction review panel on the document page.

### CAD integration tasks

- B-rep queries in the runtime; boolean symmetric difference for the check.

### Database changes

- `cad_revisions.provenance` VARCHAR(16) (`native`, `imported`, `reconstructed`), backfilled from validation reports.

### API changes

- `POST /projects/{pid}/documents/{name}/reconstruct` (202).
- `GET /projects/{pid}/documents/{name}/reconstruction`.

## 4. Out of scope (do not build)

- Free-form surfaces, castings with drafts, sheet metal unfolding.

## 5. Contracts touched

- C15 `provenance: reconstructed`; C11 routes (ADR).

## 6. Tests required

### Unit

- Recognition rules on synthetic B-rep summaries; equivalence verdict logic.

### Integration

- Round trip: export the F38 reference parts to STEP, reconstruct, compare feature counts and equivalence; five licence-clear external STEP samples measured.

### End to end

- Upload, review, accept in the browser on real FreeCAD on Windows.

### Acceptance criteria

- At least four of five own reference parts reconstructed and equivalent; external results reported as measured, including failures.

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

Estimated complexity: **XL (3 sessions)**.

| Risk | Handling |
|---|---|
| Recognition coverage is low on real parts | Scope limited to prismatic and turned parts; coverage reported, not hidden. |
