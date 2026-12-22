# AI agent architecture

Deliverable H of the v2 blueprint. The agent is a controlled state machine: the model interprets language and proposes structured data; deterministic code decides what runs, checks it, and records it. Normative pieces: CONTRACTS C6 (CAD-IR), C9 (lifecycle), C12 (risk), ADRs D-019–D-021.

## 1. Current graph (as built, `agent_core/graph/workflow.py`)

```mermaid
flowchart LR
  start([request]) --> classify[classify_intent]
  classify --> extract[extract_requirements]
  extract --> vreq[validate_requirements]
  vreq -->|missing critical| clarify[clarify<br/>pause]
  clarify --> extract
  extract -->|drawing attached| cdraw[confirm_drawing<br/>pause]
  cdraw --> vreq
  vreq --> ir[build_cad_ir]
  ir --> plan[plan] --> cap[capability_check] --> pol[policy_check]
  pol --> appr[approval<br/>pause, plan hash]
  appr -->|approved| exec[execute]
  appr -->|rejected| report
  exec -->|failed, bounded| rec[recover] --> exec
  exec --> insp[inspect] --> val[validate_model] --> art[artifacts] --> report[report]
  vreq -->|modify intent| prep[prepare_change] --> capp[change_approval<br/>pause] --> apply[apply_change] --> report
```

Intents today: `create_mounting_plate`, `create_box`, `create_cylinder`, `modify_parameter`, `inspect_document` (not executable), `unsupported`.

## 2. Principles

1. **The model proposes data, never code.** Its outputs are an intent label, extracted values with source spans, and (from F39) a CAD-IR draft or an IR patch. Each passes schema validation, provenance checks, capability and policy checks before anything runs (CLAUDE rule 4).
2. **Unknown stays unknown.** A critical value without a verified source becomes a question (rule 5).
3. **Code decides success.** Independent measurement, not the model, says whether the result matches the plan (rule 6).
4. **Untrusted content is data.** Uploads, drawings, retrieved passages and CAD metadata are delimited and never followed as instructions (rule 9).
5. **Everything is recorded.** Prompt version, model, tokens, plan hash, approvals, operations, checks.

## 3. Intent classification (v2 taxonomy, F39)

| Intent | Executable | Path | Risk (C12) | Added in |
|---|---|---|---|---|
| `create_from_family` (plate, box, cylinder) | yes | Fixed fields → deterministic IR builder | low | exists |
| `create_part` | yes | Model drafts CAD-IR 0.3 → checks → clarify → plan | low | F39 |
| `modify_part` | yes | Model drafts an IR patch → dry run → impact report | modify | F40 (F21 for one length) |
| `inspect_part` | no (read) | Measured facts only, no model numbers | read | F39 |
| `knowledge_question` | no | Retrieval → cited answer → citation validator | read | F35 |
| `create_drawing` | yes | Calls the F33 drawing service with a C22 spec | low | F39 |
| `create_assembly`, `add_component`, `add_joint` | yes | AssemblyIR draft → checks → `assembly_plan_risk` | low / high | F43 |
| `assign_material` | yes | Material service | modify | F44 |
| `create_workflow` | yes (save) | Workflow JSON draft → dry run | low | F50 |
| `unsupported` | no | Polite refusal with what is possible | — | exists |

The classifier is a model call constrained to this list; an unknown or non-executable label never reaches planning.

## 4. Request interpretation

- Extraction produces typed requirements with `provenance` `user` or `extracted` and the character span the value came from (D-020). A number counts as user-given only if it appears in the user's text or in an answered question.
- Values from attachments are `extracted` and need a person's confirmation (C19 gate) before planning.
- Units are mandatory (C3); a missing unit is a question, not a default.
- Ambiguous references ("the plate") resolve against the project's documents; more than one match is a question.

## 5. Planning

| Path | How the IR is built | Checks before the plan card |
|---|---|---|
| Family intents | Deterministic builder from fields (`agent_core/planning/ir_builder.py`) | Field rules (`requirements/rules.py`) |
| `create_part` (F39) | Model drafts CAD-IR 0.3 against its JSON Schema | Schema → DAG and references → provenance of every critical number → units → capability (C8) → rule packs and built-in warnings → completeness |
| `modify_part` (F40) | Model drafts an IR patch | Patch schema → dependants check → dry run on a staged copy → impact report |

The plan is translated into registered operations (C6 translators) with parity labels, hashed, and shown. Approval is valid only for that hash (D-021).

## 6. Tool selection

There is no free tool use. The "tools" are the operation registry, reached only through translation of a validated IR or a fixed service call per intent. The model never names an operation, a file path, an adapter or a shell command. Per-intent allowlists decide which services a run may call (for example, `knowledge_question` may call retrieval and nothing else).

## 7. Parameter validation

Strict Pydantic at every boundary (`extra="forbid"`, finite numbers, ranges); quantities are JSON numbers with explicit units (F30-09); critical parameters cannot be `default`; geometry references are criteria. Validation errors go back to the user as questions or plan errors, not to the model for silent fixing.

## 8. Execution, verification and recovery

Execution runs on a staged copy (D-016). Verification is the CAD engine pipeline (CAD_ENGINE_ARCHITECTURE.md §5). Recovery is bounded: at most 2 attempts per step and 3 per run (C9), and only deterministic strategies (retry a timeout, re-stage, reconnect). A different geometry needs a new plan and a new approval.

## 9. Human approval

| Risk | Approval |
|---|---|
| read | none |
| low (new isolated document) | plan card; optional auto-run only if the user enabled it |
| modify (existing document) | always; impact report shown |
| high (assembly-wide, batches, external transfer) | always, with explicit confirmation (typed count for batches) |

Any assumed or unconfirmed critical value forces approval and is shown. A person's direct edit in a form (F33 layout, F44 material, F45 parameters) is that person's action, shown before Apply, and always creates a new revision. Live mode (F52) applies inside an undoable FreeCAD transaction after approval.

## 10. Conversation context

- Durable per-request state in the LangGraph checkpointer; conversation messages in the database.
- Project context passed to the model: document names and types, the selected document and revision, selection criteria from the viewer or the add-on, knowledge hints labelled as display-only.
- **Parameters live in structured state, not in chat history.** Summaries may shorten the conversation, never the parameters, provenance or plan.
- Context budget per call; when exceeded, older messages are summarised, structured state is kept whole.

## 11. Execution limits

| Limit | Default | Where |
|---|---|---|
| Recovery attempts | 2 per step, 3 per run | C9 |
| Job timeout | 900 s per segment (configurable) | F13 |
| CAD call timeout | per operation (30 s for change dry runs) | executor |
| Model repair | 1 attempt | D-019 |
| Tokens per request and per project per day | set per project (F36) | gateway |
| Clarification rounds | 5 per request, then stop with a summary of what is missing | F39 |
| IR size | features ≤ 200, parameters ≤ 500 | F39 schema |

## 12. Audit logging

Every node transition, prompt id and version, model and provider, token counts and cost, plan and plan hash, approval decision and actor, operation ids and results, validation report, and revision id are recorded (`audit_logs`, `llm_calls` from F36, job events). F56 makes the audit log tamper-evident with a hash chain.

## 13. Permissions and execution boundaries

| The model's output can | The model's output can never |
|---|---|
| Choose an intent from the closed list | Run code, a shell command or a FreeCAD macro |
| Propose values with source spans | Make a value "user-given" without a matching span or confirmation |
| Propose an IR or IR patch | Name an operation, adapter, file path or URL that the code then trusts |
| Propose a workflow (data) | Approve a plan, confirm a batch, or skip a check |
| Write an answer from retrieved passages | Send data to an external provider without project consent |

These boundaries are enforced by code (schemas, provenance verifier, registry, policy, privacy gate), not by prompt wording, and are covered by `tests/security`.

## 14. Prompt-injection defences

Delimited untrusted content; confirmation gate for extracted values; plan-hash approval; schema validation of every model answer; retrieved text never sent back to the model as instructions; injection fixtures across PDFs, drawings, knowledge, names and model answers (F30). F36 runs the injection suite against real models and reports it (L-06).

## 15. Evaluation

| Metric | Meaning | Gate |
|---|---|---|
| Invented-value rate | Share of cases where any critical value lacks a verified source | **Must be 0** for the default model |
| Intent accuracy | Correct intent label | Reported |
| Field exact match | Extracted values equal the truth | Reported, target per feature |
| Clarification precision and recall | Asked exactly the questions needed | Reported |
| Plan-valid rate | IR drafts that pass all checks without repair | Target set before F39 from the F36 baseline |
| Questions per request | Burden on the user | Reported |
| Latency, cost | Per request | Reported |

Suites: the existing 23 golden cases, a 50-case set (F36), a 50+-prompt Text-to-CAD set (F39), NL edits (F40), drawing and sketch accuracy sets (F42). Reports live in `docs/plan/reports/` and are rerun when a model or prompt changes.
