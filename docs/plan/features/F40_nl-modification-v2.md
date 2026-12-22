# F40 — Natural-language modification v2

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F39, F21 |
| Spec depth | outline |
| Branch | `feature/F40-nl-modification-v2` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F40` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** A change request today changes one length parameter (F21). Allow several parameters, angles and counts, and adding, removing or suppressing features on IR-built parts, always with a dry run and an impact report before anything is applied.

**User workflow.**

1. User: 'Make the wall 3 mm and put 2 mm fillets on the outer edges'.
2. The agent resolves the document and revision and proposes an IR patch.
3. Checks run; a dry run builds the result on a staged copy.
4. The impact report shows before and after measurements, affected features, and dependent drawings and assemblies (from `revision_links`).
5. Approve → new revision; reject → nothing changes.

## 2. Read first

- `engineering/change_intelligence/`
- `agent_core/graph/nodes/changes.py`
- `backend/app/services/changes.py`
- CONTRACTS C18
- ADR D-032

## 3. Build

### Functional requirements

- IR patch schema (replace parameter, add feature, remove feature with dependants check, suppress feature).
- Angles and counts accepted (F09 gap); several changes per request.
- Documents without an IR (imported or legacy): parameter changes through the F21 path only, with a clear message; reconstruction is F41.
- `inspect_part` answers from measured facts only.

### Non-functional requirements

- No change applied without an impact report and approval (C12 `modify`).
- Every patch is reversible through rollback.

### Backend tasks

- Patch validator and applier; analyzers for IR diffs; impact report v2.

### Frontend tasks

- Impact report v2 with a feature diff list.

### CAD integration tasks

- None new.

### Database changes

- None (patch stored in `change_requests.request`).

### API changes

- `POST /projects/{pid}/changes` accepts `ir_patch` (additive).

## 4. Out of scope (do not build)

- Assembly-wide changes (F47).

## 5. Contracts touched

- C18: `ir_patch` and impact report v2 (ADR).

## 6. Tests required

### Unit

- Patch validator (dangling dependants, unknown ids); impact computation.

### Integration

- Real FreeCAD dry runs: add a fillet, remove a hole, change three parameters at once; golden NL-to-patch suite.

### End to end

- Playwright change flow on the stub adapter; ten reference edits on real FreeCAD on Windows.

### Acceptance criteria

- Ten reference edits on three reference parts applied on real FreeCAD with impact reports whose numbers match fresh measurements.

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
| Patches that break downstream references | Dependants check refuses with the list of affected features. |
