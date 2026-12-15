# F27 — Automation studio and background batches (Milestone M5)

| | |
|---|---|
| Phase | 5 Engineering intelligence |
| Depends on | F13, F10 |
| Spec depth | detailed |
| Branch | `feature/F27-automation-studio` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F27`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

> **Completing this feature reaches milestone M5 Engineering intelligence.** Say so in the `/finish-feature` message and record it in PROGRESS.md.

## 1. Goal

Save, parameterize, run and share reusable workflows made of registered operations. Run batches in the background. Reaches Milestone M5.

A **workflow** is data: an ordered list of registered operations whose parameters are literals or named workflow parameters. Running it builds an ordinary `ExecutionPlan` (F10) and goes through the same approval policy, `PlanRunner`, inspection, validation and revision code as an agent request. The workflow engine never executes anything itself and no model is involved at run time.

## 2. Read first

- `docs/plan/CONTRACTS.md` C5, C10, C12 (and C1, C2, C11 for the envelope, codes and routes)
- `docs/plan/CODEMAP.md`
- Code, read only these: `agent_core/planning/plan.py`, `agent_core/policy.py`, `agent_core/execution/{runner,measure,artifacts}.py`, `agent_core/graph/nodes/running.py` (how `execute`, `inspect`, `validate_model`, `artifacts` chain), `backend/app/jobs/{runner,queue,store,states}.py`, `backend/app/services/{jobs,agent_graph}.py`, `backend/app/auth/permissions.py`, `cad_engine/executor/primitives.py` (`SUPPORTED_OPERATIONS` and the per-operation parameter schemas), `cad_adapters/base/` (capability report).

## 3. Build

Decisions are numbered; each becomes an ADR (D-038) in step 1.

**3.1 Workflow schema (`automation_engine/workflows/`, pure package, no CAD library, no DB)**

- `WorkflowDefinition` (Pydantic v2, `extra="forbid"`, `schema_version: "1"`): `name`, `description`, `parameters[]` (`id` snake_case, `label`, `kind: "length" | "count"`, `unit` (mm for length), `default` (nullable), `min`, `max`), `steps[]` (`id`, `operation`, `params`), `expectations[]` (same shape as `PlanExpectation`, values literal or `{"param": id}` with an optional `scale`), `source` (`{"request_id"?, "plan_hash"?}` provenance only).
- A step parameter value is either a literal or `{"param": "<id>"}` (D-1: whole-value substitution only, plus optional `{"param": id, "scale": number}` for derived values such as `width / 2`; no expression language, no string templates, no `eval`).
- Step documents chain exactly as the planner does (step N reads step N-1). References to earlier steps (for example `sketch_id`) are step ids, checked to exist earlier.
- Validation on parse and on every write: operation is in the workflow registry: `PRIMITIVE_OPERATIONS + MODELING_OPERATIONS` from `cad_engine/executor/primitives.py` minus `modify_parameter`, i.e. exactly 10 operations (`create_box create_cylinder create_sphere create_cone create_sketch add_pad add_pocket add_hole create_fillet create_chamfer`). `SUPPORTED_OPERATIONS` also holds assembly and drawing operations and read-only ones; those are excluded, and a test pins the 10; each step's resolved params validate against that operation's existing parameter schema (`normalize_params`); every `{"param"}` names a declared parameter; every declared parameter is used; declared `min/max` hold; no unknown keys anywhere; size limits (at most 60 steps, 40 parameters, 256 KiB serialized). Failures raise `CADError` `INVALID_PARAMETERS` or `UNKNOWN_OPERATION` with `details.path`.
- Never invent values: a parameter without a default and without a supplied value is `MISSING_REQUIRED_PARAMETER`; the run does not start and the API lists the missing ids (the UI asks).
- `WorkflowDefinition.instantiate(values) -> ExecutionPlan` resolves parameters to literals, assigns fresh `operation_id`s, derives `risk` from the operations (new isolated document = `low`; any batch = `high`), builds `PlanStep`s with `describe()`, sets `PlanParameter.source="user"` for supplied values and `"default"` for defaults (so C12 still forces approval and shows the assumption).
- `content_hash(definition)`: SHA-256 of canonical JSON (same method as `plan_hash`).

**3.2 Create from a successful agent run**

- `workflow_from_plan(plan, parameter_ids)`: takes a completed request's approved plan, turns the chosen `PlanParameter`s into workflow parameters by replacing matching literals in step params and expectations with `{"param"}`. Only values that equal a plan parameter's value are replaced; anything else stays literal. The user chooses which parameters become variables; nothing is guessed. Hole positions derived from offsets are replaced only when the user parameterizes the offsets and the derivation is a simple `scale`; otherwise they stay literal and the workflow says so in `limitations`.
- Acceptance check built in: instantiating with the original values reproduces the original plan's step list (operations and resolved params) exactly; if not, creation fails with `PLAN_INVALID` rather than saving a workflow that differs from the run it came from.

**3.3 Storage, service, API**

- Table `workflows` (project-scoped, soft delete): `id` (new prefix `wf_`), `name`, `version` (int, bumped on edit; old versions kept), `definition` (JSON), `content_hash`, `created_by`, `source_request_id`, timestamps. Table `batch_runs` and `batch_items` (see 3.4). Migration `0008_workflows.py` (SQLite verified, PostgreSQL via `-m integration`). New `IdPrefix.WORKFLOW = "wf_"` and `BATCH = "bat_"` (C4 change, ADR).
- Actions: `workflow.read` (viewer+), `workflow.write` (engineer+: create, edit, import, delete), `workflow.run` (engineer+: dry run, run), `batch.confirm` (reviewer and above: the explicit confirmation of a batch; D-2: a reviewer or admin confirms, an engineer cannot confirm their own batch alone, which closes the F21 self-approval gap for batches only).
- `WorkflowService` (authorization first, audit rows `workflow_created`, `workflow_edited`, `workflow_imported`, `workflow_run`, `batch_confirmed`) and routes under `/projects/{pid}/workflows`: `POST` (from a definition or `from_request_id` + `parameter_ids`), `GET` list and one, `PUT` (new version, `If-Match: <content_hash>` else `CONFLICT`), `DELETE`, `POST .../{id}/dry-run`, `POST .../{id}/runs`, `POST .../{id}/export` (JSON), `POST .../import`, `POST .../{id}/macro` (see 3.6).
- **Dry run:** resolves parameters, builds the plan, runs the policy and the capability check against the chosen adapter's capability report, returns the plan, plan hash and policy; touches no CAD and writes no document.
- **Run:** a single run creates a job of new kind `workflow_run`; its plan needs approval by the C12 policy exactly like an agent plan (approval is by plan hash; `APPROVAL_REQUIRED` on mismatch). After approval the job runs `PlanRunner`, then the existing inspect, validate, artifacts and report steps, and saves a revision the same way an agent run does. No new execution or validation logic. **Spec correction (found reading `running.py`):** those post-run stages exist only as LangGraph nodes (`make_execute`, `make_inspect`, `make_validate_model`, `make_artifacts`, `make_report`), each a plain function of `(state, deps)`. The workflow runner builds a minimal `AgentState` (plan, plan hash as approved hash, capabilities, adapter) and calls those node functions in order; it does not start the graph and does not copy their logic. No automatic recovery or retry in v1: a failed step is a failed run. Approval is by service: the job pauses at `approval_required` and `POST .../runs/{id}/approve` carries `plan_hash`.

**3.4 Background jobs and batches (builds on F13)**

- `JobRunner._drive` dispatches on `job.kind`: `agent_request` (unchanged) and the new `workflow_run` and `batch_run`, each handled by a small class in `backend/app/jobs/` that writes the same C10 events (`queued`, `started`, `progress`, `approval_required`, `validation_started`, `completed`, `failed`, `cancelled`). No change to the `JobQueue` protocol.
- Batch definition: one workflow plus a list of parameter sets (at most 200 items). Each item creates a new document. D-3: batches are parameter sweeps; "batch over many existing documents" is not built, because every supported workflow operation creates or extends a new document and editing existing documents belongs to change requests (F21).
- A batch is always `high` risk: it creates a `batch_runs` row in status `awaiting_confirmation` with the expanded item list (parameter values per item, resolved plan hash per item, and one `batch_hash` over all of them). It runs only after `POST .../batches/{id}/confirm` with `{"batch_hash": ..., "confirm_item_count": N}`; a different hash is `APPROVAL_REQUIRED`; a typed item count that differs from the real count is `INVALID_PARAMETERS`. Editing the parameter sets after expansion creates a new batch.
- Per-item status: `queued | running | completed | failed | cancelled | skipped`, each with `revision_id` (when completed), `validation_status`, `error` (public C1 error shape), `started_at`, `finished_at`. Items run **sequentially** inside one job (D-4: one FreeCAD process at a time, predictable load); a failing item is recorded and the batch continues unless `stop_on_first_failure: true`. The batch status is `completed` (all items completed), `completed_with_errors` (at least one completed and at least one failed), `failed` (none completed) or `cancelled`; cancel kills the running CAD process (existing token) and marks remaining items `cancelled`; finished items are kept.
- Per item progress is a `progress` event `{phase: "batch_item", index, total, status}`. Item results never contain filesystem paths (use `scrub`).
- Recovery: a restart fails a running batch job like any job (F13 note) but items already `completed` keep their revisions and the batch shows `completed_with_errors` with the interrupted item `failed` (`worker_lost`); a new batch is needed to finish.
- **Scheduling:** D-5, "schedule through the job queue" means **deferred start**, not recurring jobs: a run or batch may carry `run_at` (UTC, at most 30 days ahead); the job is created `queued` with `not_before`, and the in-process queue submits it when due (checked on a 5 s timer thread owned by `InProcessJobQueue`, restored from the table on `recover`). A scheduled run that needs approval still stops at `approval_required` when it starts; a batch must be confirmed before `run_at`, else it stays `awaiting_confirmation`. No cron expressions, no recurrence, no external scheduler (CLAUDE.md rule 12). Migration adds `execution_jobs.not_before`.

**3.5 Import and export of definitions (JSON)**

- Export is the canonical JSON of `WorkflowDefinition` plus `content_hash`; it contains no project ids, user ids, paths or request text.
- Import is **data, never instructions** (CLAUDE.md rule 9): size cap 256 KiB checked while reading; `json` parsed with duplicate-key rejection; schema validation as in 3.1; operation names checked against the registry (an unregistered name is rejected with `UNKNOWN_OPERATION` and `details.path`, nothing stored); `content_hash` in the file, if present, must match the recomputed one (else `INVALID_PARAMETERS`, `details.reason="hash_mismatch"`); imported workflows are saved as a new workflow with `source="imported"`, never auto-run, and the audit row records the hash.
- A content check beyond the schema: parameter bounds must be sane (`min <= default <= max`), resolved dimensions of the default values must pass the same executor schemas, a step list that resolves to a plan with no operations is rejected, and strings are limited to printable text (names 80 chars, descriptions 500) so a hostile description cannot carry control characters. Descriptions are shown as plain text only.

**3.6 Macro export (output only)**

- `automation_engine/macro_export.py`: `render_macro(definition, values, document_name) -> str`, deterministic. **Spec change (step 3):** instead of a hand-written template table (which would be a second copy of the geometry code that could drift), the macro embeds the *verbatim source text* of the `freecad_runtime.py` functions the chosen operations need (found by static name analysis with `ast`; the runtime is never imported or run by the app), plus a fixed driver and the resolved, schema-validated parameters as a JSON literal. A header names the workflow, content hash, runtime file sha256 and resolved values. An operation with no handler fails with `EXPORT_UNSUPPORTED`; a test covers all 10 operations.
- The macro is a download only (`POST .../{id}/macro` with parameter values returns text, `Content-Disposition: attachment`, `X-Content-Sha256`). The app never imports, executes, stores for execution, or accepts a macro. A test parses every file in `automation_engine` and fails on any call to `exec`, `eval`, `compile` or `__import__`, or any import of `subprocess`, `runpy` or `importlib`.
- Honest limits: the macro rebuilds the geometry with the same operations but does not include the app's validation, approval or revision history; the header says so. Where the C13 runtime performs extra checks the template cannot reproduce, the header lists them.

**3.7 Web UI**

- Minimal, following `DESIGN_SYSTEM.md`: a "Workflows" tab in the project nav (list, create from a finished request via an "Save as workflow" button on the plan card, edit parameter bounds and defaults, dry run result view, run, import and export buttons) and a "Batches" view (parameter-set table, confirmation dialog that requires typing the item count, per-item status list with live progress over the existing job stream, cancel). Keyboard operable, axe clean, light and dark baselines. If time is tight the UI is the first thing to cut: the API and tests are the milestone, and the cut goes into PROGRESS.md → Open issues. (Decision for the go-ahead: build the UI in this feature or defer? Recommendation: build the list, run and batch views; defer the definition editor beyond bounds and defaults.)

## 4. Out of scope (do not build)

- Public marketplace
- Running user-supplied macros or scripts
- Recurring schedules, cron expressions, an external scheduler or a new queue service
- Batches that modify existing documents, assemblies or drawings (only the ten registry operations above; D-3)
- Conditionals, loops, expressions or branching inside a workflow
- Parallel items inside a batch (D-4)
- Sharing between projects or organizations (export and import only)
- Changing the agent graph, the LLM path or any adapter

## 5. Contracts touched

Adds C21 "Workflows and batches" to CONTRACTS (schema, parameter substitution rule, batch statuses and item shape, routes and actions, job kinds `workflow_run` and `batch_run`, `run_at`) and updates C4 (prefixes `wf_`, `bat_`), C11 (routes), C12 (a batch is `high`; the confirmation rule) and C10 (batch progress payload). Version 1.14, ADR D-038, tests updated.

## 6. Tests required

- A saved workflow reproduces the flagship result with changed dimensions: create from the flagship mounting-plate plan (MockAdapter), instantiate with the original values and get the identical step list; instantiate with other dimensions, run, and the validation passes with the new bounding box and hole count. The same on real FreeCAD (`freecad` marker): 120 × 80 × 10 plate rebuilt as 150 × 90 × 12, measured by the independent inspection.
- A workflow containing an unregistered operation is rejected on import (also: unknown key, `{"param"}` to an undeclared parameter, unused parameter, hash mismatch, oversize file, duplicate JSON key, out-of-range default); nothing is stored.
- A batch with one failing item (injected failure through `MockAdapter.inject_failure`) reports per-item status, the other items keep their revisions, the batch status is `completed_with_errors`; with `stop_on_first_failure` the rest are `skipped`.
- Batch needs confirmation: run without confirm does nothing; wrong `batch_hash` is `APPROVAL_REQUIRED`; wrong item count is rejected; an engineer cannot confirm (403 `PERMISSION_DENIED`), a reviewer can.
- Cancel of a running batch kills the process, keeps finished items and marks the rest `cancelled`.
- Scheduling: a job with `run_at` in the future does not start; one due starts; `recover` restores pending scheduled jobs; `run_at` more than 30 days ahead is rejected.
- Authorization on every new route across roles and a second organization (`NOT_FOUND`), `Idempotency-Key` on create run and batch.
- Macro export: byte-identical across two calls; every supported operation has a template; the generated text for the flagship contains the resolved numbers; the generated macro executes in FreeCAD in a throwaway test and the result matches the app's own result volume (`freecad`), while no production code path runs it.
- Schema fuzz: random JSON never raises anything but `CADError` (property test with a fixed seed).
- Existing suites (agent, api, jobs) still pass; the F13 flake family does not recur in 5 full `tests/api` runs.
- Web (if built): Vitest for the pure model code, Playwright for create, run, batch confirm and per-item status against the real API, axe light and dark.

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] Milestone M5 recorded in PROGRESS.md with a short demo script (save the flagship as a workflow, run it with new dimensions, run a 5-item batch with one bad item, export the macro)
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- Workflow schema and example
- Batch result format

Facts (written 2026-12-15):

- **Workflow schema** (`automation_engine/workflows/models.py`, CONTRACTS C21): `WorkflowDefinition{schema_version "1", name, description, parameters[{id,label,kind,unit,default,min,max}], steps[{operation, params}], expectations, limitations, original_values, source}`. Only the 10 registry operations `create_box create_cylinder create_sphere create_cone create_sketch add_pad add_pocket add_hole create_fillet create_chamfer`. A number is a literal, `{"param": id[, "scale": n]}` or `{"terms": [{"param","scale"}...1-4], "offset": n}` (value = sum of scale x param + offset). Limits: 60 steps, 40 parameters, 256 KiB. Example: `apps/web/e2e/fixtures/plate.workflow.json` (the flagship plate: 5 parameters, 3 steps) and `tests/unit/workflow_support.py`.
- **Flow:** `instantiate(defn, values, request_id, document_name)` gives an ordinary `ExecutionPlan` (risk low, intent "workflow", plan field is `steps`, not `operations`). A run is a job of kind `workflow_run`; `POST .../workflows/{id}/runs` returns `{job_id,...}` (not `id`), pauses `approval_required` with `result.approval{plan, plan_hash}`, approve with the plan hash. Stages are the agent's own node functions (`make_execute`, `make_inspect`, `make_validate_model`, `make_artifacts`, `make_report`). No auto-retry. `from_plan` needs explicit `Replacement(pointer, ref)` entries because equal numbers (10 mm thickness and 10 mm offset) cannot be matched by value.
- **Batch result format** (`GET .../batches/{id}`): `{id, status, risk "high", batch_hash, stop_on_first_failure, run_at, job_id, created_by, confirmed_by, confirmed_at, item_count, counts{queued,running,completed,failed,cancelled,skipped}, items[{index, values, document, plan_hash, status, revision_id, validation_status, error{code,message,retryable}|null, started_at, finished_at}]}`. Status `awaiting_confirmation -> queued -> running -> completed | completed_with_errors | failed | cancelled`. `failed` means no item completed. Confirm body `{batch_hash, confirm_item_count}`; wrong hash `APPROVAL_REQUIRED` (409), wrong count `INVALID_PARAMETERS` (422). The batch job's result is `{batch_id, batch_status, counts, total}`; progress events `{phase:"batch_item", index, total, status, document}`. Up to 200 items, sequential, documents `<prefix>_001...`.
- **Roles:** `workflow.read` viewer+, `workflow.write` and `workflow.run` engineer+, `batch.confirm` reviewer, admin, owner (not engineer). An admin or owner may confirm their own batch; audit row `batch_confirmed` has `self_confirmed`.
- **Deferred start:** `run_at` (ISO with zone, at most 30 days ahead) sets `ExecutionJob.not_before`; `InProcessJobQueue` holds it with a timer thread (`schedule_tick_seconds`, default 5 s). One process only.
- **Restart:** a lost `batch_run` job fails; `reconcile_lost` marks the running item `failed` (worker stopped), queued items `skipped`, finished items stay.
- **Gotchas:** public error bodies carry no `details`, so a bad batch item cannot be named over HTTP (the web UI checks bounds per item before sending). `UNKNOWN_OPERATION` answers HTTP 404. The e2e `GeometryStubAdapter` always measures a 120 x 80 x 10 block, so any other dimensions fail validation there (used as the failing item); real geometry is proven on FreeCAD. A hole tangent to the plate edge (diameter 20 at offset 10) is accepted by the schema and fails real validation with `GEOMETRY_VALIDATION_FAILED`. Snap FreeCAD writes macro output under `~/snap/freecad/<rev>/` and leaves a `.pyc` in `~/__pycache__`; the macro prints `Saved <path>` and `RESULT {json}`. Real FreeCAD processes have the argument `cad_engine/runtime/freecad_runtime.py` (used to prove none are left after a cancel).
- **Numbers:** a batch item on real FreeCAD takes about 1.3 s; a 3-item run 5 s.
