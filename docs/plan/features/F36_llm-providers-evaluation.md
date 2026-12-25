# F36 — LLM providers, budgets and evaluation harness

| | |
|---|---|
| Phase | 9 General modeling |
| Milestone | M9 |
| Depends on | F08, F09, F10 |
| Spec depth | outline |
| Branch | `feature/F36-llm-providers-evaluation` |
| Estimated size | M to L (2 sessions) |

> **Outline spec** from the v2 blueprint (`docs/plan/BLUEPRINT.md`, 2026-12-17). `/start-feature F36` inspects the code, rewrites this file into a detailed spec with the same headings, and waits for a go-ahead before building (WORKFLOW.md). Cold start: read `CLAUDE.md`, `PROGRESS.md`, `CONTRACTS.md`, `CODEMAP.md`, then only section 2.

## 1. Goal

**Business objective.** The agent has never been run against a real model on real prompts (F09 and F10 rows, L-06), and the cloud providers are stubs. Broader Text-to-CAD needs measured model quality. Implement real providers behind the existing gateway with per-project consent and budgets, and an evaluation harness that publishes numbers.

**User workflow.**

1. A project admin opens Settings → Models and chooses 'local only' (default) or a named cloud provider and model.
2. The consent text states exactly what leaves the machine (request text and structured summaries; never CAD files by default).
3. A daily budget and a per-request token cap are set.
4. Each request records provider, model, prompt version, tokens, cost and latency.
5. `python -m agent_core.eval --suite golden --model <id>` writes a report under `docs/plan/reports/`.

**Two sessions (ADR D-068, 2026-12-25).** Session 1: the OpenAI-compatible provider, then Anthropic, the evaluation harness and the report, behind the existing gate `allow_external_data_transfer`. Session 2: project policy, consent text, budgets, usage ledger and the Settings panel. `/checkpoint` between them; F36 is DONE only after both. Check the model ids in `configs/model_providers.yaml` first: they were placeholders for the stubs.

## 2. Read first

- `llm_gateway/`
- `configs/model_providers.yaml`
- `agent_core/prompts/`
- `tests/agent/golden/requests.yaml`
- `tests/agent/test_golden.py`
- ADR D-019, D-020

## 3. Build

### Functional requirements

- Providers: Anthropic Messages API and an OpenAI-compatible chat API (covers hosted APIs and local servers such as vLLM); structured output via JSON schema or tool calling where supported, existing one-repair fallback otherwise; `vision` capability flag.
- Per-project model policy: `allow_external`, provider, model, max tokens per request, daily budget; enforced before the call (estimate) and recorded after (actual).
- Usage ledger and a usage view.
- Evaluation harness: suites (existing 23 golden cases plus a new 50-case set covering clarification, units, injection), metrics: intent accuracy, field exact match, **invented-value rate** (any invented value fails the case), clarification precision and recall, schema-valid rate, latency, cost.

### Non-functional requirements

- Default remains local-only; an external call without the project opt-in is `PERMISSION_DENIED` (existing gate).
- API keys live only in server-side configuration or secrets; scrubbed from logs.
- Model ids and versions pinned in config; changing them requires an eval rerun recorded in PROGRESS.

### Backend tasks

- `llm_gateway/providers/anthropic.py`, `openai_compat.py`; budget checks in the gateway service; `ProjectSettingsService`; usage repository; `agent_core/eval/` module and CLI.

### Frontend tasks

- Settings → Models panel (admin only) and a usage table.

### CAD integration tasks

- None.

### Database changes

- `project_settings` (project_id PK/FK, llm_policy JSON, updated_by, updated_at).
- `llm_calls` (id, project_id FK, request_id, provider, model, prompt_id, prompt_version, input_tokens, output_tokens, cost_microusd, latency_ms, outcome, created_at; index (project_id, created_at)).

### API changes

- `GET/PUT /projects/{pid}/settings/models` (admin, owner).
- `GET /projects/{pid}/usage?from=&to=` (admin, owner, reviewer).

## 4. Out of scope (do not build)

- Fine-tuning; prompt optimisation beyond fixing measured failures.

## 5. Contracts touched

- C2: usage note for budget exhaustion (`RATE_LIMITED` with `details.reason: budget_exceeded`) (ADR).
- C11: settings and usage routes.

## 6. Tests required

### Unit

- Provider request/response mapping with recorded HTTP fixtures (httpx MockTransport).
- Budget estimate and enforcement; policy gate; redaction of prompts.
- Eval metrics computation, including invented-value detection.

### Integration

- New markers `cloudllm` (never default) and existing `ollama` run the golden suite live; results written to the report.

### End to end

- Playwright: admin sets policy; engineer's request shows the model used; budget exhaustion shows a clear error.

### Acceptance criteria

- `docs/plan/reports/F36_model_eval.md` with numbers for at least one local and one cloud model; the chosen default has invented-value rate 0 on both suites; PROGRESS records the numbers.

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

Estimated complexity: **M to L (2 sessions)**.

| Risk | Handling |
|---|---|
| Evaluation cost | Small default suite; full suite on demand. |
| Provider terms on engineering data | Only text leaves by default; consent text reviewed by the user. |
