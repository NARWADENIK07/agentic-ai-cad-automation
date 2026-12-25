# F52 — Live CAD Agent for FreeCAD

| | |
|---|---|
| Phase | 13 Live agent and desktop |
| Milestone | M13 |
| Depends on | F51, F19, F39, F40 |
| Spec depth | outline |
| Branch | `feature/F52-live-cad-agent` |
| Estimated size | XL (3 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F52` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

> **F57 builds the first part of this feature** (ADR D-068): the add-on, the local connection and drawing **new** documents. When F52 starts, remove what F57 already did. F52 keeps the chat panel, the selection and editing an open document.
>
> **From F57-LIVE-CHANGES** (deferred here by the owner, 2026-12-25; details in PROGRESS → Open issues): changes to an existing part must be visible in the FreeCAD window. Today they run in the background, also when the switch is on. Proposal: trial run in the background; after approval replay the steps on a copy in the window, compare with the approved report, save one revision. Needs an ADR and new C23 messages.

## 1. Goal

**Business objective.** MecAgent's main mode works inside the open CAD session with the user's selection as context. Build a FreeCAD add-on: a chat panel inside FreeCAD, connected to the local backend, that applies approved plans to the open document inside an undoable transaction and saves to a project revision only when the user asks.

**User workflow.**

1. Install the add-on (Addon Manager metadata) and pair it with the desktop app.
2. Select faces in FreeCAD and type 'put four M6 holes on this face, 10 mm from the edges'.
3. The plan appears in the panel; approve.
4. The change applies to the open document in one transaction (Undo reverts it); validation runs.
5. 'Save as revision' uploads a copy to the project; the user's file is never overwritten by the system.

## 2. Read first

- `cad_runtime/` (F37)
- `cad_bridge/`
- `backend/app/bridge/`
- CONTRACTS C16
- ADR D-030

## 3. Build

### Functional requirements

- Add-on package with a Qt dock panel (FreeCAD's PySide).
- Auth through the existing bridge device pairing.
- Selection → geometric criteria (no names).
- Executes the same registered runtime handlers in-process; schema validation before any call.
- One FreeCAD transaction per plan; validation after apply; refuse if the document changed since the plan was made.
- Explicit 'Save as revision'.

### Non-functional requirements

- No `exec`/`eval` in the add-on (security test).
- UI stays responsive (work in chunks on the main thread as FreeCAD requires, with progress).

### Backend tasks

- Live session service; bridge protocol additions.

### Frontend tasks

- None in the web app beyond a sessions list.

### CAD integration tasks

- Add-on, selection mapping, transaction handling.

### Database changes

- `bridge_sessions.kind` (`bridge` or `live`); `live_transactions` (id, session_id, request_id, plan_hash, applied_at, undone_at, revision_id).

### API changes

- C16 frames for live plans and results.

## 4. Out of scope (do not build)

- Add-ins for other CAD systems.

## 5. Contracts touched

- C16 live frames; **amends CLAUDE.md rule 7 for live mode** (ADR).

## 6. Tests required

### Unit

- Add-on logic outside FreeCAD (selection mapping, conflict detection).

### Integration

- FreeCAD GUI tests offscreen on Linux: apply, undo, conflict refusal.

### End to end

- Windows manual acceptance script with the flagship request on a live document.

### Acceptance criteria

- On Windows FreeCAD, a live request changes the open part, Undo restores it, and 'Save as revision' creates a validated project revision.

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
| FreeCAD GUI threading rules | All document calls on the main thread; spike first. |
| Users expect auto-accept | Low-risk auto-run per C12 only when the user enables it. |
