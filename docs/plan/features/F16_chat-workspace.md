# F16 — Chat workspace: clarification, plan approval, tool steps

| | |
|---|---|
| Phase | 4 Interface |
| Depends on | F15, F13 |
| Spec depth | detailed |
| Branch | `feature/F16-chat-workspace` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F16`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

The conversation experience: streaming messages, clarification cards, plan cards with provenance and approval, collapsed tool-step rows, validation and error cards.

## 2. Read first

- `docs/plan/DESIGN_SYSTEM.md` §4–§8
- `docs/plan/CONTRACTS.md` C9, C10, C14
- `docs/plan/CODEMAP.md` (web primitives, job events)

## 3. Build

- Composer per §5: auto-grow, Enter/Shift+Enter, attach menu, CAD connection chip, Local/Cloud model chip, Send that becomes Stop.
- Conversation list and view; streaming of assistant text and job events over the F13 channel.
- Clarification card with quick-answer chips and a free-text field.
- Plan card: ordered operations, parameters in mono with units, provenance chips, risk, dependencies. Approve and run is disabled while any critical parameter is assumed or unconfirmed. Edit and Reject actions.
- Tool-step row: collapsed summary that expands to a timeline of operations with parameters and status.
- Validation card (expected, measured, tolerance, pass/fail) with the 'geometric checks only' footer. Error card per §5.
- High-risk approval dialog requiring the document name to be typed.

## 4. Out of scope (do not build)

- 3D viewer and artifact tabs (F17)
- Project dashboards (F18)
- Voice or file-drop drawing intake (F25)

## 5. Contracts touched

Consumes C9, C10, C14.

## 6. Tests required

- Playwright against a MockAdapter backend: the full flagship conversation — offsets requested, answered, plan shown, approved, validation shown
- The approve button is disabled with an assumed parameter and enabled after confirmation
- Reconnect after a dropped event stream resumes without duplicate messages
- Keyboard-only run of the whole flow
- axe accessibility check and light/dark screenshots of each card

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] The flagship flow completes in the UI against the mock backend (`e2e/chat.spec.ts`)
- [x] DESIGN_SYSTEM §12 checklist completed (see PROGRESS evidence; 1280, 1024 and 390 px)
- [x] Copy follows §8 (reviewed: one verb Approve → Approved → Approved by you; no exclamation marks; no safe/correct/compliant)
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Message and card types and their source events
- How streaming is wired
- Test fixtures for UI e2e

Written by `/finish-feature` on 2026-12-15.

**Item types** (`features/chat/model.ts`, `ChatItem`) and where they come from:

| Item | Source |
|---|---|
| `user` | the text sent; on reload `view.text` |
| `steps` (tool-step row) | live: `progress {node}` and `validation_started` events (one row per run segment, a new one after `progress {phase: resumed}`); when the job ends, `view.report.executed` joined with the plan steps becomes `operations`. On reload: from the report only |
| `clarification` | `progress {phase: clarification_required}` then `GET request` (`awaiting=clarification`, `questions[{field, question, choices}]`); answers are keyed by `field` |
| `plan` | `approval_required` then `GET request` (`awaiting=approval`, `approval.plan`, `plan_hash`, `policy`); decision `pending|approved|rejected|edited` |
| `assistant` | `completed` (report outcome, revision `rNNNN`), `cancelled`, rejection |
| `validation` | `completed` with `report.validated`; tolerances come from `plan.expectations` (the report has none) |
| `error` | `failed` payload `error`, or an API error from a user action; Retry only if `retryable` |

**Streaming:** `followJob` opens `ws://…/api/v1/ws/jobs/{job_id}?after=N`, sends `{"token"}` first, delivers each event once (filter by sequence), reconnects at the last sequence, falls back to polling. The backend sends no token stream, so assistant text is revealed on the client. The store applies events in order through one promise chain (`settled()` awaits it in tests).

**Gotchas:** (1) a React effect must return nothing or a function: `useEffect(() => el.scrollIntoView())` crashed the page on unmount in Chromium (fixed by using braces). (2) `ensureProject()` is single-flight; without it the first send and `init()` each created a project. (3) `PlanCard` keeps the "confirmed" ticks in local state; they are a UI gate only, the server still checks the plan hash. (4) Playwright's `webServer` needs an absolute Python path (a relative `.venv` path breaks venv detection). (5) The MockAdapter cannot measure geometry, so its validation card shows "Not measured" rows and the summary "n of m checks passed · k not measured"; that is correct, not a bug.

**Test fixtures for UI e2e:** `tests/e2e/web_backend.py` (real API + MockAdapter + scripted flagship model, started by `playwright.config.ts` on port 8765, real registration); `e2e/support.ts` (`mockApi`, `mockChatBasics`, `mockConversations(page, requests, onPost)`); `e2e/chat-fixtures.ts` (`ASKING`, `PLANNED`, `ASSUMED`, `DONE`, `FAILED`, `HIGH`). Vitest mocks `chat-api` and `job-stream` (`features/chat/chat.test.tsx`).

**Backend additions:** `/diagnostics.model`, `conversation_id` and `text` on request views, `title`/`text` on the request list (ADR D-027).
