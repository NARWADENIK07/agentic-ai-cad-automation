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

**Graph nodes and edges** (full diagram in CODEMAP): `classify_intent -> extract_requirements -> validate_requirements -> (clarify)* -> build_cad_ir -> plan -> capability_check -> policy_check -> [approval] -> execute -> (recover -> execute)* -> inspect -> validate_model -> artifacts -> report`. Any failure before `execute`, a rejection, a failed validation or a stopped recovery goes straight to `report`. `approval` can also loop back to `validate_requirements` (edit, max 3). Without `AgentDeps.execution` the graph ends after `validate_requirements` as in F09.

**Entry points:** `agent_core.graph.build_graph(AgentDeps(gateway, execution=ExecutionDeps(adapter, store, audit, artifacts_dir, auto_run_low_risk)), checkpointer)`; `start_request`, `resume_request(answers|None)`, `resume_approval(graph, id, "approve"|"reject"|"edit", answers)`; `AgentResult.approval|plan|report|artifacts|revision`. The adapter must already be connected. Document names: plan chain `<plan_id[:12]>_s<N>` in the adapter workspace; project documents `mounting_plate`, `box`, `cylinder` (suffix `_2` ... if taken).

**CLI:** `python -m agent_core.cli --adapter freecad|mock --workspace output/agent --project proj_demo [--provider NAME --providers-config PATH --auto-run-low-risk]`. Sample session (mock adapter, scripted model):
```
request > Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.
? Hole positions are measured from what ...? [plate_edges, plate_center, plate_corner] > corner
? How far from the plate edges should the hole centers be ...? > 10 mm
PLAN plan_... risk: low  hash: 3f9c...   (Parameters with sources; Steps 1-3; Expected; Policy)
approve / reject / edit > approve
Outcome: Completed and validated.  ... Validation (...)  Saved revision 1 ...  Artifact: step ...
```
Questions come in the order the requirements need them (`hole_reference` before `hole_edge_offset`).

**Gotchas:** (1) Each step writes a new document; the mock adapter refuses a repeated target name, FreeCAD refuses overwriting; retries reuse the same `operation_id` and target. (2) `init_document` gained optional `validation_report`, `adapter_id`, `adapter_version`, `operation_ids`. (3) STEP export is a new FreeCAD runtime op `export_step`; Snap FreeCAD still needs the workspace under the home folder. (4) `MockAdapter` yields validation `warn` (nothing measured) and no revision: it has no real file. (5) Do not run `pytest -m "not freecad and not integration"` without `and not ollama` on a machine with Ollama: the live golden test takes over 20 minutes. (6) Never `git stash` with the test run in background; use a branch.

**Contracts:** frozen at **1.0** (ADR D-021). Changes made in F10, additive only: C2 usage notes (`APPROVAL_REQUIRED`, `VALIDATION_FAILED`), C9 lifecycle implemented, C8 STEP listed for FreeCAD, C13 `export_step`, C14 plan-expectation check ids and `unmeasured`.

**Verification (2026-12-15):** `python -m pytest -m "not ollama"` 582 passed, 2 skipped; non-FreeCAD 512 passed, 1 skipped; FreeCAD 70 passed, 1 skipped; `python -m ruff check .` clean; `python scripts/gen_capability_matrix.py --check` exit 0.
