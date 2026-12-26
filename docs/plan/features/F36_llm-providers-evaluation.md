# F36 — LLM providers, budgets and evaluation harness

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 (session 1 is step 4 of `docs/plan/LIVE_DEMO_PLAN.md`) |
| Depends on | F08, F09, F10 |
| Spec depth | detailed |
| Branch | `feature/F36-llm-providers-evaluation` |
| Estimated size | L (2 sessions, ADR D-068) |

> Rewritten from the outline on 2026-12-26 against `main` at `b0f0d20`. Facts about the cloud APIs were read in the providers' documentation on that day (links in section 0). They change: read them again before session 1 step 2.

## 0. What the code and the documents say today

**Code**

- `llm_gateway/providers/cloud.py` holds two stubs. They check the key variable, then always fail with `not_implemented`.
- `LLMGateway` always passes `temperature` (0.0) to the provider. Retries, repair and the privacy gate live there; providers do one call.
- `ProviderEntry` has no output limit, price, effort or vision setting.
- Prompts and schemas: three structured calls exist: `IntentClassification`, `ExtractionResult` and `_Proposals` (drawing roles, CLI only). The web app sends no image to a model.
- `runtime.gateway_factory()` is called **without a project** in five places: `services/agent_graph.py`, `services/batches.py`, `services/workflows.py`, `jobs/workflow_run.py`, `api/v1/system.py`. Session 2 has to pass the project in the first four.
- The knowledge embedder is local only and does not use the gateway. It is not touched.
- The golden set has **22** cases, not 23. `tests/agent/test_golden_ollama.py` compares status and missing fields only, never values.
- `eval/ollama-baseline` has a stricter scorer (`evals/ollama-baseline/score.py`) and 30 cases, on a branch that is not in `main`.
- Next free numbers: ADR D-078, contracts 1.40, migration 0010.

**Cloud APIs**

| Fact | Consequence |
|---|---|
| `claude-sonnet-5-5` (the configured id) is an older model that is still served; the current ones are `claude-opus-5-6`, `claude-sonnet-5-6`, `claude-haiku-5-5` | Change the pinned id |
| `gpt-4.1` is still on the OpenAI price list | Keep it, marked "not measured", unless the owner has a key and names another |
| Anthropic API version `2026-10-21` refuses `temperature`, `top_p` and `top_k` on every model; current models refuse them on the old version too | The Anthropic provider never sends them |
| Newer OpenAI models can refuse `temperature: 0` and `max_tokens` (`max_completion_tokens` replaces it); older compatible servers know only `max_tokens` | Both are settings per entry |
| Anthropic structured output is `output_config.format` = `{type: json_schema, schema}`. `minimum` and `maximum` are a 400, every object needs `additionalProperties: false` | `IntentClassification.confidence` (0 to 1) would be refused as it is: adapt the schema before sending |
| Optional properties can be skipped by the model; both vendors advise "all required, null allowed" | The adapted schema lists every property in `required` |
| A 200 can carry `stop_reason` `refusal`, `max_tokens` or `schema_enforcement_failed` | Read it before the text |
| Current Claude models think by default and thinking tokens are billed as output | `effort` is a setting; the output limit leaves room for it |

Sources: [schema rules](https://platform.claude.com/docs/en/build-with-claude/structured-outputs/schema-rules), [Claude Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview), [API version 2026-10-21](https://platform.claude.com/docs/en/api/migration-2026-10-21), [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [OpenAI prices](https://developers.openai.com/api/docs/pricing.md), [OpenAI chat completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/).

## 1. Goal

**Business objective.** Requests can be answered by a real cloud model when a project allows it, and the quality of every model is a measured number. Later features (F39, F42) rely on that number.

**User workflow.**

1. A project admin opens Settings → Models and chooses "Local only" (default) or a named cloud provider and model.
2. The consent text states exactly what leaves the machine: the request, clarification answers that are sent to the model, text attachments and text read from drawings. Never CAD files, never images.
3. A daily budget and an output limit per call are set.
4. Each model call records provider, model, prompt version, tokens, cost and latency.
5. `python -m agent_core.eval --suite golden --provider <name>` writes a report.

**Session 1:** steps 1 to 6 of section 3, behind the existing gate `allow_external_data_transfer`. **Session 2:** steps 7 to 11. `/checkpoint` between them; F36 is DONE only after both.

## 2. Read first

- `llm_gateway/` (all files)
- `configs/model_providers.yaml`, `configs/model_providers.compose.yaml`
- `agent_core/prompts/`, `agent_core/graph/nodes/classify.py`, `extract.py`, `_util.py`
- `agent_core/requirements/verify.py`, `numbers.py`
- `tests/agent/golden/requests.yaml`, `tests/agent/test_golden.py`, `test_golden_ollama.py`, `agent_test_support.py`
- `tests/unit/test_llm_gateway.py`, `tests/conftest.py`
- `git show eval/ollama-baseline:evals/ollama-baseline/score.py` (read only; the branch is not merged)
- ADR D-019, D-020, D-068, D-069, D-071
- Session 2 also: `backend/app/core/runtime.py`, `services/agent_graph.py`, `auth/permissions.py`, `apps/web/src/features/workspace/Settings.tsx`, `DESIGN_SYSTEM.md`

## 3. Build

### Session 1

1. **Settings per provider.** `ProviderEntry` gains `max_output_tokens`, `effort`, `send_temperature`, `output_limit_field` (`max_tokens` or `max_completion_tokens`), `structured_output` (`json_schema` or `json_object`), `vision` (default false) and `price` (`input_usd_per_mtok`, `output_usd_per_mtok`, `as_of`). A new kind `openai_compatible` needs a `base_url`; `openai` keeps working. Setting names that do not fit the kind are refused. Both YAML files change together.
2. **`llm_gateway/schema.py`.** A pure function turns a Pydantic schema into the strict form: no `minimum`, `maximum`, `maxLength`, `default` or `title`, `additionalProperties: false`, all properties required. The gateway still validates the answer with the original Pydantic model, so no check is lost.
3. **`providers/openai_compat.py`.** `POST {base_url}/chat/completions`. Local only when the host is loopback, as for Ollama (D-019). A key is optional for loopback and required otherwise. A host that is not loopback must use `https`. Redirects are not followed.
4. **`providers/anthropic.py`.** `POST /v1/messages` with `anthropic-version: 2026-10-21`; system text goes into `system`; the answer is the last `text` block.
   - Both cloud providers: 408, 429 and 5xx and connection faults are retryable `LLM_UNAVAILABLE`, other statuses are not; the gateway waits for `Retry-After` up to `max_backoff_seconds`. 401 and 403 say that the key was refused, without the key. The vendor's error text is never put into our message, because it can quote the request.
   - A refusal, a truncated answer and `schema_enforcement_failed` are `LLM_OUTPUT_INVALID` with `details.reason` = `model_refused`, `output_truncated`, `schema_not_met`. The first two get no repair call. No fallback to another model: the pinned model is the one that was measured.
   - Images are refused unless `vision: true`; no shipped entry sets it.
   - `httpx` is used, as for Ollama. No vendor SDK (see "Decisions").
   - `AnthropicProvider` and `OpenAIProvider` stay importable from `llm_gateway`.
5. **`agent_core/eval/`** (`suites.py`, `metrics.py`, `runner.py`, `report.py`, `__main__.py`) and the new suite `agent_core/eval/suites/extended.yaml`.
   - CLI: `python -m agent_core.eval --suite golden|extended|all --provider <name> [--model <id>] [--runs N] [--allow-external] [--max-cost-usd 1.00] [--out <file>]`. `--allow-external` opens the gate for this run only and is needed for a cloud provider; only the suites' made-up texts are sent. The run stops when the cost limit is reached and the report says "incomplete".
   - It runs the real agent graph up to the first pause or end. No CAD, no approval.
   - The golden file keeps its cases and expectations. What a request really states is written in a separate file, `suites/golden_stated.yaml`, because most golden cases do not list values.
   - The 50 new cases: about 12 complete, 12 with something missing, 8 on units, 6 with a contradiction, 6 unsupported, 6 injection. Expectations are written and committed **before** the first model run and are not changed afterwards, except for a proven error in the case, which the report lists. The 30 baseline cases are not copied: they stay a separate check.
   - Metrics, each for the model's first answer and for the agent after its checks:

     | Metric | Definition |
     |---|---|
     | Case passed | intent, status, missing fields and all values as expected, nothing invented |
     | Intent accuracy | expected intent, over all cases |
     | Field exact match | stated values held with the right value (0.01 mm, counts exact), over all stated values |
     | **Invented-value rate** | cases that hold at least one value, unit or choice that the text does not state, over all cases. The agent's rate is the one for acceptance |
     | Clarification precision, recall | asked and needed, over asked; asked and needed, over needed |
     | Schema-valid rate | first answers that match the schema; repaired ones counted apart |
     | Latency, tokens, cost | p50 and p95 per call; tokens and USD from `usage` and `price` |

   - The report `docs/plan/reports/F36_model_eval.md` states date, commit, model id (and digest for Ollama), prompt versions, runs, every failed case with its cause, and that the cases were written by the project itself.
6. **Measure, then fix what was measured.** Baseline on `llama3.1:8b` and one cloud model, three runs each. Then fix CH-6-CONFLICT in code (a second length for the same field, such as "10 cm long (120 mm)", is asked, not ignored), with a red test first, and measure again. Prompt changes only for a measured failure, as a new `.v2` file. CH-7-REST is measured, not fixed.

### Session 2

7. **Database**, migration `0010`: `project_settings` (project_id PK/FK, llm_policy JSON, updated_by, updated_at) and `llm_calls` (id, project_id FK, request_id, provider, model, prompt_id, prompt_version, input_tokens, output_tokens, cost_microusd, latency_ms, outcome, created_at; index (project_id, created_at)). No prompt or answer text is stored.
8. **`ProjectSettingsService` and policy.** `allow_external`, provider, model, output limit per call, daily budget. Both gates must be open: the server file and the project. No row means local only. Only providers and models in the server file can be chosen; a budget needs a model with a price.
9. **Budget and ledger.** `gateway_factory` takes the project. The estimate (input tokens estimated from the text, plus the output limit) is reserved in the ledger before the call, in one transaction, so two jobs cannot both take the last of the budget; the actual cost replaces it afterwards, also for a failed, repaired or refused call. The day is the UTC day.
10. **API** (section 5) with actions `settings.read`, `settings.write` and `usage.read`; every change of the policy writes an audit event.
11. **Web.** Settings → Models: choice, consent text with a checkbox, budget, usage table, and the used model on the request. Loading, empty and error states; axe light and dark.

### Non-functional requirements

- Default stays local only. An external call without the opt-in is `PERMISSION_DENIED` and nothing is sent.
- Keys come from the server's environment only. No API, log line, report or error message carries one.
- Model ids are pinned; changing one needs an eval rerun recorded in PROGRESS.
- Normal tests and CI never reach the network.

### CAD integration tasks

- None.

### Decisions (ADR D-078 for session 1, D-079 for session 2; accepted by the owner 2026-12-26)

- **`httpx` instead of the vendor SDKs.** The providers need one POST each, the gateway already owns retries, tests use `MockTransport`, and no dependency is added. The cost: API changes have to be followed by hand.
- **Temperature is not sent to cloud models**, so their runs differ more; that is why each model is run three times.
- **`--allow-external` for the eval only.** The server's setting stays false.

## 4. Out of scope (do not build)

- Fine-tuning; prompt optimisation beyond fixing measured failures.
- Streaming, prompt caching, batch APIs, automatic fallback to another model.
- Images to cloud models; the consent text says that they are not sent.
- Entering API keys in the web app. Models hosted by AWS, Google or Microsoft.
- Requests in other languages and shapes described without a known word (CH-7-REST): measured only.
- Session 1 has no web or API surface: it is reached by the server's configuration and the eval CLI. The surface follows in session 2.

## 5. Contracts touched

- Session 1, version 1.40: C2 usage note, `LLM_OUTPUT_INVALID` with `details.reason` `model_refused`, `output_truncated`, `schema_not_met`. Additive.
- Session 2, version 1.41 or the next free one:
  - C2: `RATE_LIMITED` with `details.reason = budget_exceeded`, `retryable: false`. The envelope has no `details`, so the message itself says that the daily budget is used up and when it starts again.
  - C11: `GET` and `PUT /projects/{pid}/settings/models` (admin, owner); `GET /projects/{pid}/usage?from=&to=` (admin, owner, reviewer).
  - The reviewer role gets `usage.read`. An engineer does not have it although engineers otherwise have the reviewer's actions; permissions tests cover it.

## 6. Tests required

Red first for every behavior change.

### Unit

- `test_llm_schema.py`: the three schemas in strict form; the original model still refuses confidence 1.5.
- `test_llm_openai_compat.py`, `test_llm_anthropic.py`: request and answer mapping with `httpx.MockTransport`; no `temperature` where it must not be; every status and stop reason above; `Retry-After`; key missing, refused, never in message, details or log; loopback and `https` rules; images refused; no request sent when the gate is closed.
- `test_eval_metrics.py`: each metric on small hand-made results, with an invented value, an invented unit, an invented choice and a missed question.
- `test_eval_suites.py`: 50 cases, unique ids, all kinds present, every stated value is written in its request.
- `test_eval_runner.py`: a scripted model; cost limit stops the run; a cloud provider without `--allow-external` is refused.
- CH-6-CONFLICT: the C05 text and the golden text "(that is 6 in)"; lengths that agree ("10 cm (100 mm)") are not asked.
- Session 2: budget estimate, reservation by two callers at once, UTC day, policy gate, ledger without text, role matrix, migration 0010.

### Integration

- New marker `cloudllm`, run only when `-m` names it, like `freecad_gui`; `ollama` as today. The marker is added to `pyproject.toml` and `tests/conftest.py`.
- Existing files that change: assertions in `tests/unit/test_llm_gateway.py` that expect `not_implemented`. They are shown to the owner before they are changed.
- Session 2: migration 0010 on a scratch PostgreSQL.

### End to end (session 2)

- Playwright: admin sets the policy; an engineer's request shows the model used; an exhausted budget shows a clear error; a viewer does not see the panel.

### Acceptance criteria

- `docs/plan/reports/F36_model_eval.md` has numbers for at least one local and one cloud model, three runs each. **Not verified: no real cloud call** (owner, 2026-12-26: the criterion stays; F36-REAL-CALL).
- The chosen default has an agent invented-value rate of 0 on both suites, in all runs. If no model reaches it, F36 stays open and the owner decides; the metric is not changed.
- PROGRESS records the numbers.

## 7. Definition of done

- Every test in section 6 passes; existing tests do not regress (collected test ids compared with `main` at `b0f0d20`).
- Surface rule: after session 2 the capability is reachable from the API and the web app.
- F36 touches no CAD code. One flagship request with the cloud model through to real FreeCAD on Linux, approved by the owner, is recorded. Windows is not verified (deferred, PROGRESS Open issues). **Not verified: no real cloud call** (owner, 2026-12-26: the criterion stays; F36-REAL-CALL).
- `ruff check .`, `ruff format --check .` and (session 2) `tsc --noEmit` are clean; `docs/openapi.json` and `apps/web/src/services/api-schema.ts` are regenerated when they change.
- Errors use the C2 codes and the C1/C11 envelopes; no secrets in logs; untrusted content stays data.
- ADR, CONTRACTS version, CODEMAP, PROGRESS, `.env.example`, user guide, `docs/release/TELEMETRY.md` and known limitations updated; committed. Pushes, `main` and the tag only with the owner's approval.

## 8. Handoff

Closed 2026-12-26. Results: PROGRESS, ledger row F36; measured models: `docs/plan/reports/F36_model_eval.md`.

- **Not verified: no real cloud call.** Two criteria (a measured cloud model, the flagship request with one). F36-REAL-CALL, only when the owner asks: key in the environment, then `python -m pytest -m cloudllm`.
- **Default model:** `ollama`, `llama3.1:8b`, chosen by the owner for its speed. Final code, three runs: golden 19, 20, 20 of 22; new cases 42 of 50; no invented value; about 0.7 s per call. `qwen3:14b`, one run: 19 and 44, about 9 s per call.
- **Measure again** after a change of a prompt, a model or `agent_core/requirements/`: `python -m agent_core.eval --suite all --provider ollama --runs 3` (about 10 minutes, one GPU). Reports go to `output/evals/F36/`.
- **A gateway for project work comes from `gateway_for(runtime, scope, request_id=)`** (`backend/app/services/model_access.py`), never from `runtime.gateway_factory()`: only the first has consent, budget and ledger. F39 and F42 must use it.
- **A cloud model answers only** with the server setting, the consent, a daily budget, and the model chosen by name. Known limits: the agent CLI, `--allow-external` of the eval, F36-LOOPBACK.
- **Budget:** the highest cost of a call is reserved first (`worst_case_usage`: text bytes / 2 + 1000 tokens, plus the output limit). A long output limit with a small budget blocks calls early.
- **Differs from section 3:** `llm_calls` has `step` (the name of the answer's schema) instead of `prompt_id` and `prompt_version`; the prompt versions are in the audit log.
- **Images** are not sent by the server. `agent_core/drawing_vision.py` is used by the CLI only; F42 needs its own consent text before it sends drawings.
- **Migrations:** 0010 and 0011. An existing database needs `upgrade`. On SQLite, a rebuild of a table that others point to needs the foreign keys off outside of the transaction; `0011_job_status_width.py` shows how.
- **A new column with a fixed list of values** must be named in `tests/unit/test_job_status_column.py`.
- **Tests with models:** `Api(tmp_path, providers_config=, provider_factory=)`, see `World` in `tests/api/test_model_policy.py`.
- **Unblocks:** F58 next; F39 and F42 later.

## 9. Complexity and risks

Estimated complexity: **L (2 sessions)**.

| Risk | Handling |
|---|---|
| Evaluation cost | About 72 cases with up to two calls each. `--max-cost-usd` stops a run; the first cloud run uses the golden set only |
| Cases written by the same project that wrote the checks | Expectations fixed before the first run; the report says so; the 30 baseline cases are a second check |
| Runs differ | Three runs; the report shows each, not the best |
| The agent's rate of 0 is not reached | The run shows which check let the value through; fix that check, not the metric |
| Provider terms on engineering data | Only text leaves, after the opt-in; the owner reviews the consent text |
| API changes at the vendor | API version and model ids pinned; the `cloudllm` test shows a break |
