# F10 — Agent graph part 2: plan, approve, execute, validate, report (Milestone M1)

| | |
|---|---|
| Phase | 2 Agent |
| Depends on | F05, F07, F09 |
| Spec depth | detailed |
| Branch | `feature/F10-agent-execution` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F10`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M1 Vertical slice.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

Complete the agent: CAD-IR, plan, capability and policy checks, approval, staged execution, validation, bounded recovery, artifacts and report. Ship a CLI. This reaches Milestone M1.

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C6, C7, C8, C9, C12, C14
- `docs/plan/CODEMAP.md` (agent_core, cad_ir, cad_adapters, revisions)
- `docs/plan/00_MASTER_PLAN.md` §7 (flagship test)

## 3. Build

- Nodes: `build_cad_ir` (LLM proposes; F06 validates and completes), `plan` (deterministic from IR via the translator; human-readable steps, risk, expected outputs), `capability_check` (F07), `policy_check` (C12), `approval` (interrupt: approve, reject, or edit → replan).
- `execute`: stage via F05, run adapter operations in dependency order, each with an `operation_id`. `inspect`, then `validate` using the IR's expectations against measured values.
- `recover`: bounded retries. Retry only classified transient failures. Never retry invalid dimensions without user input. Never repeatedly modify the source. Record every attempt.
- `artifacts`: promote the revision, export STEP when the adapter supports it. `report`: what was requested, understood, executed and validated, plus limitations. It never claims safety or compliance.
- `AuditSink` interface with in-memory and file implementations (the DB one comes in F11). Every plan, approval, operation and validation is recorded.
- CLI `python -m agent_core.cli`: interactive loop of request → clarifications → plan → approve → run → report.
- Freeze CONTRACTS.md at 1.0 when done, listing any final changes in the log.

## 4. Out of scope (do not build)

- HTTP API, jobs, UI (F11–F18)
- Assemblies, drawings, change impact
- Multiple adapters in one run

## 5. Contracts touched

Uses C5–C9, C12, C14. Freezes the set at 1.0.

## 6. Tests required

- Flagship (unit, MockAdapter): the request asks for offsets; no position is invented; after '10 mm from each edge' the plan has the expected operations
- Flagship (freecad marker): approve → bounding box 120×80×10, four Ø8 holes at the stated centers, valid single solid, native file saved as a new revision, STEP exported, audit recorded
- Rejecting the plan executes nothing
- An unapproved plan cannot execute (a test tries to bypass the approval node)
- A capability the adapter lacks yields a clear message and no execution
- Recovery retries stay within the bound; invalid dimensions are never retried
- The source revision is unchanged after a failed run

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] Flagship test passes against MockAdapter and FreeCAD
- [ ] Milestone M1 recorded in PROGRESS.md with the verification date
- [ ] CONTRACTS.md marked 1.0 with an ADR
- [ ] CLI usage documented in CODEMAP and README
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Graph node list and edges
- CLI usage and sample session
- Frozen contract version and list of changes made in this feature

_Not yet written._
