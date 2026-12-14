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

- [ ] The flagship flow completes in the UI against the mock backend
- [ ] DESIGN_SYSTEM §12 checklist completed
- [ ] Copy follows §8 (reviewed)
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Message and card types and their source events
- How streaming is wired
- Test fixtures for UI e2e

_Not yet written._
