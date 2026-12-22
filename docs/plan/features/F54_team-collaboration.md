# F54 — Team collaboration

| | |
|---|---|
| Phase | 14 Team and production |
| Milestone | M14 |
| Depends on | F14, F18 |
| Spec depth | outline |
| Branch | `feature/F54-team-collaboration` |
| Estimated size | L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F54` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** Users join an organisation only by a database row (F14 row, L-11). Add invitations, password reset, project-level membership, comments on revisions and drawings, notifications and an organisation switcher.

**User workflow.**

1. Admin invites by e-mail (or copies an invite link when no mail server is configured).
2. Members are added to projects with a role.
3. Reviewers comment on a revision or a drawing area; authors get notified.

## 2. Read first

- `backend/app/auth/`
- `backend/app/services/organization.py`
- `apps/web/src/features/auth/`
- L-11

## 3. Build

### Functional requirements

- Invitations with expiring single-use tokens; password reset; optional SMTP.
- Project memberships overriding organisation role downward only.
- Comments with anchors (revision, drawing region, feature id); resolve.
- In-app notifications; organisation switcher.

### Non-functional requirements

- Tokens stored hashed; rate limits on invite and reset.
- No user enumeration through reset.

### Backend tasks

- Invitation, reset, membership, comment, notification services.

### Frontend tasks

- Members screens, comment threads, notification menu.

### CAD integration tasks

- None.

### Database changes

- `invitations`, `password_resets`, `project_memberships`, `comments`, `notifications` (see DATABASE_DESIGN.md).

### API changes

- Invitation, reset, membership, comment and notification routes (see API_SPECIFICATION.md).

## 4. Out of scope (do not build)

- SSO and MFA (F56 adds TOTP MFA; SSO later).

## 5. Contracts touched

- C11 routes; C4 prefixes `inv_`, `cmt_` (ADR).

## 6. Tests required

### Unit

- Token lifecycles; role resolution with project memberships.

### Integration

- Cross-project denial with project memberships; IDOR tests on comments.

### End to end

- Invite → accept → comment → notification in the browser.

### Acceptance criteria

- Two people collaborate on a drawing review end to end; security tests extended and passing.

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
| E-mail deliverability | Invite links usable without mail. |
