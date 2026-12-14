# DECISIONS — architecture decision records

Append only. To change a decision, add a new ADR that supersedes the old one and mark the old one `Superseded by D-xxx`.

Template:

```
## D-0xx Title
Status: Proposed | Accepted | Superseded by D-0yy
Date: YYYY-MM-DD · Feature: Fxx
Context: why this came up
Decision: what we chose
Consequences: what it costs and what it enables
```

---

## D-001 Evolve the existing repository as a modular monolith
Status: Accepted · Date: baseline · Feature: plan
Context: A working FreeCAD executor, registries, service layer, document manager, API and tests already exist.
Decision: Keep them. Add new packages beside them (`common/`, `cad_ir/`, `cad_adapters/`, `agent_core/`, `llm_gateway/`, `apps/`). Migrate one module at a time with compatibility shims.
Consequences: No big-bang rewrite. Old imports keep working until their replacements are tested.

## D-002 Structured operations only; the model never runs code
Status: Accepted · Date: baseline · Feature: plan
Context: LLM-generated Python or macros cannot be trusted with the host or the CAD session.
Decision: Agents emit schema-validated plans. Only allowlisted registry operations execute.
Consequences: Some requests are unsupported until an operation exists. That is intended.

## D-003 FreeCAD runs in its own runtime behind a JSON file protocol
Status: Accepted · Date: baseline · Feature: F02
Context: FreeCAD bundles its own Python; the app venv is a different interpreter.
Decision: The app never imports FreeCAD. It exchanges `request.json` / `response.json` with a FreeCAD runtime process (CONTRACTS C13).
Consequences: Slower than in-process calls; robust against version mismatch and crashes.

## D-004 Persistence and queue
Status: Accepted (revisit at F13) · Date: baseline · Feature: F11, F13
Context: PostgreSQL, Redis and Celery are in the target stack, but a first single-user release may not need all of them.
Decision: SQLAlchemy 2 + Alembic. SQLite for dev and tests, PostgreSQL deployment profile. Jobs sit behind a `JobQueue` interface with an in-process implementation first; Redis/Celery are added only when F13 shows a concrete need.
Consequences: Fewer moving parts early. The interface keeps the later swap cheap.

## D-005 Contracts first
Status: Accepted · Date: baseline · Feature: plan
Decision: `CONTRACTS.md` is the single definition of shared shapes. Draft until F10, then frozen at 1.0. Changes need an ADR.

## D-006 One UI, two shells
Status: Proposed (confirm at F20) · Date: baseline · Feature: F15, F20
Context: Two separate UIs drift apart and double the work. The desktop app must look like the web app.
Decision: Build the Claude-style UI once in React. The PySide6 desktop app hosts it in a web view and adds native capabilities (CAD connection, file dialogs, bridge status).
Consequences: One design system. Desktop needs QtWebEngine packaging. Fallback: pure PySide6 widgets styled from the same tokens.

## D-007 Session discipline
Status: Accepted · Date: baseline · Feature: plan
Decision: One feature per Claude Code session. State lives in `docs/plan/*` and git, never only in chat. `/finish-feature` ends every feature; `/clear` follows.

## D-008 Own brand, Claude-style visual language
Status: Accepted · Date: baseline · Feature: F15
Decision: The look follows `DESIGN_SYSTEM.md`. No Anthropic or Claude name, logo, mark, mascot or proprietary font.

## D-009 Error code naming
Status: Accepted · Date: baseline · Feature: F01
Decision: The list in CONTRACTS C2 is canonical. Older documents used variants (`UNSUPPORTED_ADAPTER_CAPABILITY`, `CAD_APPLICATION_NOT_FOUND`, `AUTHORIZATION_FAILED`); use `CAPABILITY_UNSUPPORTED`, `CAD_NOT_INSTALLED`, `PERMISSION_DENIED`.
