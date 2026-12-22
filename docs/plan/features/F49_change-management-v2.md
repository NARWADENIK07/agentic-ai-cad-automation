# F49 — Engineering change management v2

| | |
|---|---|
| Phase | 12 Change and automation |
| Milestone | M12 |
| Depends on | F48, F43, F33, F21 |
| Spec depth | outline |
| Branch | `feature/F49-change-management-v2` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F49` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** Change requests cover one document (F21) and impact reports say `drawings: not_analyzed` and `assemblies: not_analyzed`. Add multi-document change requests with where-used impact, reviewers, an approver-differs-from-creator policy (L-10) and release states.

**User workflow.**

1. Create an ECR naming parts; impact shows affected drawings and assemblies.
2. Reviewers decide; the policy can require someone other than the creator.
3. Approved changes produce new revisions; released revisions are marked.

## 2. Read first

- `engineering/change_intelligence/`
- `backend/app/services/changes.py`
- `docs/plan/security/KNOWN_LIMITATIONS.md` L-10

## 3. Build

### Functional requirements

- Drawings and assemblies analyzers using `revision_links`.
- Change items across documents; reviewer decisions with comments.
- Organisation policy `approver_must_differ` (off by default for solo users).
- Revision lifecycle: draft, in_review, released, obsolete.

### Non-functional requirements

- Every decision audited; released revisions immutable.

### Backend tasks

- ECR service; analyzers; policy checks in the service gate.

### Frontend tasks

- ECR list and detail; reviewer actions; lifecycle chips.

### CAD integration tasks

- None.

### Database changes

- `change_requests` gains title, description, priority.
- `change_request_items` (id, change_request_id FK, document_id, base_revision_id, result_revision_id, kind).
- `change_reviews` (id, change_request_id FK, reviewer, decision, comment, created_at).
- `cad_revisions.lifecycle_state`.

### API changes

- `POST /projects/{pid}/changes` accepts several items; `POST .../changes/{id}/reviews`; `POST .../revisions/{rid}/release`.

## 4. Out of scope (do not build)

- PLM integration.

## 5. Contracts touched

- C18 v2 (ADR).

## 6. Tests required

### Unit

- Policy rules; analyzer outputs.

### Integration

- Changing a part lists its drawing and assembly; approving updates both after rebuild.

### End to end

- Browser ECR with two reviewers.

### Acceptance criteria

- A part change propagates to a drawing and an assembly with impact shown before approval, on Windows.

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
| Solo users blocked by policy | Policy off by default; explicit org setting. |
