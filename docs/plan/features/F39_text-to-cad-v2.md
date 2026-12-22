# F39 — Text-to-CAD v2: model-proposed feature graphs

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F36, F38 |
| Spec depth | outline |
| Branch | `feature/F39-text-to-cad-v2` |
| Estimated size | L (2 to 3 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F39` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** Chat builds only mounting plates, boxes and cylinders from fixed field lists. Let the model propose a CAD-IR 0.3 feature graph (data, never code) for any part the vocabulary can express; deterministic code checks provenance, completeness, units, references, capability and rules; missing critical values become questions.

**User workflow.**

1. User: 'Flange OD 120, bore 50, thickness 15, six M8 clearance holes on a 90 PCD'.
2. The agent classifies `create_part` and drafts an IR where every number carries the span of user text it came from.
3. Checks run: schema, DAG, references, units, capability, rule packs; a critical value without a verified source becomes a question.
4. The plan card shows the feature tree and each parameter's source; the user approves.
5. Build, independent validation against expectations derived from the IR, and a revision that stores the IR.

## 2. Read first

- `agent_core/graph/`
- `agent_core/requirements/`
- `agent_core/planning/`
- `cad_ir/` (0.3 from F38)
- `docs/plan/reports/F36_model_eval.md`
- ADR D-020, D-021

## 3. Build

### Functional requirements

- Intent taxonomy v2: `create_part`, `create_from_family` (the three existing families kept), `modify_part` (F40), `inspect_part`, `knowledge_question` (F35), `create_drawing` (calls the F33 service), `unsupported`.
- IR drafting with the JSON Schema of CAD-IR 0.3; provenance by verified spans (a number must appear in the user's text or a confirmed answer; D-020 pattern).
- Critic: rule packs plus built-in warnings (minimum wall, hole edge distance); warnings never block unless a rule pack says so.
- Expectations derived from the IR (bounding box, hole counts and diameters, analytic volume when available).
- The IR is stored on the revision; the plan card renders the feature tree.

### Non-functional requirements

- Invented-value rate 0 on the eval suites (blocking).
- Plan-valid rate and question count per request reported for the default model.
- Model can be swapped by configuration only.

### Backend tasks

- Graph nodes `draft_ir`, `check_ir`, `clarify_ir`; planning from IR; IR persistence.

### Frontend tasks

- Plan card feature tree; parameter source chips; clarification for IR fields.

### CAD integration tasks

- None new (F38 vocabulary).

### Database changes

- `cad_revisions.design_ir` JSON nullable and `design_ir_hash` CHAR(64) (migration).

### API changes

- Request and revision views carry `design_ir` (additive).

## 4. Out of scope (do not build)

- Assemblies from text (F43).
- Free-form surfaces.

## 5. Contracts touched

- C6 usage note (model-proposed IR is data and goes through the same validation); C9 new intents; C15 revision IR (ADR).

## 6. Tests required

### Unit

- Provenance verifier; IR completeness; derived expectations; intent routing.

### Integration

- Golden suite of 50+ prompts with recorded fake-provider answers; live eval with the F36 harness (report).

### End to end

- Five reference prompts (flange, enclosure, shaft, bracket, spacer) end to end on real FreeCAD on Windows through the web app.

### Acceptance criteria

- Eval report: invented-value rate 0; plan-valid rate at or above the target set from the F36 baseline (recorded before building); the five reference prompts validated on Windows.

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

Estimated complexity: **L (2 to 3 sessions)**.

| Risk | Handling |
|---|---|
| Model quality | Measured first (F36); fall back to family intents when the draft fails checks twice. |
| Too many questions | Question count is a reported metric; prompts tuned only against measured failures. |
