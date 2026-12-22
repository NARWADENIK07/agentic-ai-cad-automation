# F50 — AI-authored automations

| | |
|---|---|
| Phase | 12 Change and automation |
| Milestone | M12 |
| Depends on | F27, F39 |
| Spec depth | outline |
| Branch | `feature/F50-ai-automations` |
| Estimated size | M to L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F50` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** MecAgent's macros are saved, shareable automations. Ours are workflows: data that runs registered operations (F27), with a deterministic macro export. Let the agent draft workflows from a description, add drawing and export steps, and keep the rule that no model-written code ever runs.

**User workflow.**

1. 'For each row of this table make a plate and its drawing' → workflow draft → dry run → save.
2. Run as a batch with confirmation; download the deterministic macro if wanted.

## 2. Read first

- `automation_engine/`
- `backend/app/services/workflows.py`
- CONTRACTS C21
- ADR D-038

## 3. Build

### Functional requirements

- Intent `create_workflow`: draft C21 JSON with parameters and replacements; validator and dry run.
- New step kinds: drawing build (F33) and export.
- 'Save as workflow' button in chat (F27 gap); sharing inside the organisation.

### Non-functional requirements

- Workflows are data; macro export stays deterministic from verbatim runtime source (D-038).

### Backend tasks

- Workflow drafting node; new step kinds.

### Frontend tasks

- Save-as-workflow; workflow editor for steps (not just values).

### CAD integration tasks

- None new.

### Database changes

- None (workflows table).

### API changes

- C21 step kinds (additive).

## 4. Out of scope (do not build)

- Running macros written by the model.

## 5. Contracts touched

- C21 v2 (ADR).

## 6. Tests required

### Unit

- Draft validation; step kinds.

### Integration

- Real FreeCAD batch of three plates with drawings.

### End to end

- Browser: describe → save → batch → results.

### Acceptance criteria

- A described automation runs as a confirmed batch on Windows and produces validated revisions and drawings.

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

Estimated complexity: **M to L (2 sessions)**.

| Risk | Handling |
|---|---|
| Users expect arbitrary scripting | Documented difference; registered operations grow instead. |
