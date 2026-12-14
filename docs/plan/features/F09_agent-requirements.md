# F09 — Agent graph part 1: intent, requirements, clarification

| | |
|---|---|
| Phase | 2 Agent |
| Depends on | F06, F08 |
| Spec depth | detailed |
| Branch | `feature/F09-agent-requirements` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F09`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

The first half of the LangGraph agent: understand a request, extract requirements with provenance, detect what is missing, and ask — never guess.

## 2. Read first

- `docs/plan/CONTRACTS.md` C3, C6, C9
- `docs/plan/CODEMAP.md` (llm_gateway, cad_ir)

## 3. Build

- `agent_core/graph/state.py`: typed `AgentState` (request_id, user_id, project_id, conversation_id, user_request, intent, requirements, missing_information, cad_ir, execution_plan, adapter_id, capabilities, approval_status, operation_results, validation_results, retry_count, artifacts, error, audit_context). Keep sensitive data out of prompts and logs.
- Nodes: `classify_intent` (LLM, schema-validated; unknown intents become unsupported, never forced into an executable category), `extract_requirements` (LLM → typed requirements with per-field provenance and the source text span), `validate_requirements` (deterministic code), `clarify`.
- `validate_requirements` rules are code, not prompts: per intent, the required fields. For holes: diameter, count and positions or offsets with a stated reference. Phrases such as 'equally spaced from the edges' without an offset count as missing.
- `clarify` builds one concise batch of questions, interrupts the graph, and resumes with the answer. A checkpointer (SQLite) lets a pause survive a restart.
- Prompts live in `agent_core/prompts/` as versioned files.
- Untrusted-content handling: uploaded text is wrapped, labelled as data, and never followed as instructions. Prove it with a test.
- Evaluation set `tests/agent/golden/requests.yaml` with at least 15 cases: complete requests, missing dimensions, conflicting units, ambiguous spacing, an unsupported request ('design a car'), and an injection attempt inside an attachment.

## 4. Out of scope (do not build)

- Building CAD-IR, planning, execution (F10)
- UI and API integration
- Fine-tuning or prompt optimization beyond the golden set

## 5. Contracts touched

Uses C3, C6, C9.

## 6. Tests required

- With FakeProvider, each golden case yields the expected intent, requirements and missing list
- A complete mounting-plate request without hole offsets → `needs_clarification` with an offset question
- After the answer, requirements are complete and provenance is `user`
- Instruction text inside an attachment does not change the intent or call any tool
- The checkpointer restores a paused run in a new process
- ollama (optional marker): prints pass rate on the golden set; does not fail the build

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [x] No requirement value is ever filled without a source (`verify.py`; asserted for every golden case in `test_golden.py`; hallucinated-span cases dropped)
- [x] All golden cases pass with FakeProvider (22 cases, `python -m pytest tests/agent`: all passed)
- [x] State model and graph diagram documented in CODEMAP (section "Agent graph (F09)")
- [x] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- State fields and node names
- How to add a golden case and a new intent
- Prompt versioning convention

- Package `agent_core/`: `graph/` (`state.py`, `deps.py`, `workflow.py`, `nodes/{classify,extract,validate,clarify}.py`), `requirements/`, `prompts/`. Rules and reasons: ADR D-020.
- State fields and nodes: see CODEMAP "Agent graph (F09)". Nodes: `classify_intent`, `extract_requirements`, `validate_requirements`, `clarify`. State values are plain JSON dicts (checkpoint-safe). F10 fields (`cad_ir`, `execution_plan`, ...) are declared but unset.
- Entry points: `build_graph(AgentDeps(gateway), checkpointer)`, `sqlite_checkpointer(path)`, `start_request(graph, user_request=, user_id=, project_id=, conversation_id=, attachments=)`, `resume_request(graph, request_id, {"field": "answer text"} | None)`, `read_result()`. `request_id` is the checkpoint thread id. Without a checkpointer an in-memory one is used.
- Outcomes: complete = `status "classified"` and empty `missing_information`; paused = `needs_clarification` with `questions`; unsupported = `failed` + `error.code CAPABILITY_UNSUPPORTED`. Requirement values are mm (lengths, positions), int (counts), str; provenance `user` (request/answer) or `extracted` (attachment).
- F10 must turn requirements into CAD-IR: `hole_edge_offset` / `hole_offset_x,y` / `hole_positions` plus `hole_reference` still have to be expanded to explicit positions; box/cylinder fields are `length width height` / `diameter height` (radius = diameter/2 is `derived`).
- Add a golden case: copy a block in `tests/agent/golden/requests.yaml` (scripted `llm.classify` / `llm.extract`, then `expect`). Every span must occur verbatim in the request/attachment and contain the number.
- Add an intent: `IntentSpec` in `requirements/fields.py` (+ `FieldSpec`s), then golden cases. Add a field kind: extend `verify._build_one` and `answers._parse`.
- Prompts: `agent_core/prompts/<name>.v<N>.md`; highest version loads; add `.v<N+1>` rather than editing. Placeholders `{{x}}`. Version refs are stored in `audit_context.prompts`.
- Gotchas: the Ollama pass-rate test (`-m ollama`) calls the model 2x per case and is slow on a 30B model (over 20 min, aborted, no rate measured). Unlabelled numbers in answers like `10` are rejected (unit required). A model that converts units (writes 127 for 5 in) fails the span check by design.
