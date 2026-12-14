# F08 — LLM gateway with Ollama and a fake provider

| | |
|---|---|
| Phase | 2 Agent |
| Depends on | F01 |
| Spec depth | detailed |
| Branch | `feature/F08-llm-gateway` |

> **Cold start.** You have no memory of earlier sessions. Run `/start-feature F08`. Read `CLAUDE.md` rules, `docs/plan/PROGRESS.md`, `docs/plan/CONTRACTS.md`, `docs/plan/CODEMAP.md`, then only the files listed in section 2. Do not open other feature files.

## 1. Goal

One provider interface for all model calls: structured output with validation, bounded retries, privacy flags, and a scripted fake for deterministic tests.

## 2. Read first

- `docs/plan/CONTRACTS.md` C1, C2
- `configs/` and `docs/plan/CODEMAP.md`

## 3. Build

- `llm_gateway/` with an `LLMProvider` protocol: `chat`, `structured(schema)`, model metadata (id, context size, `is_local`), usage, timeouts, bounded retries with backoff for transient errors only.
- `OllamaProvider`: HTTP to a configurable base URL and model.
- `FakeProvider`: scripted or queued responses, records prompts. All agent tests use it.
- Structured output: JSON schema in the request, Pydantic validation, exactly one repair attempt, then `LLM_OUTPUT_INVALID`.
- `configs/model_providers.yaml`; secrets only from environment variables.
- Cloud providers (`AnthropicProvider`, `OpenAIProvider`) as stubs that raise a clear not-configured error unless keys exist. Full implementations are optional and later.
- Privacy gate: the gateway refuses a non-local provider unless project policy allows external data transfer. Prompt/response logging is off by default and redacted when on.

## 4. Out of scope (do not build)

- Agent graph (F09, F10)
- Embeddings (F26)
- Streaming to the UI (F16)

## 5. Contracts touched

Uses C1, C2. Adds `LLM_UNAVAILABLE` and `LLM_OUTPUT_INVALID` behavior.

## 6. Tests required

- FakeProvider returns scripted structured output validated against a schema
- Invalid JSON triggers one repair attempt, then `LLM_OUTPUT_INVALID`
- Retries happen only for transient errors
- A non-local provider is refused when policy forbids external transfer
- ollama (optional marker): a real round trip when a server is running

Test markers: use `freecad` for tests that need FreeCAD, `integration` for services such as PostgreSQL, `ollama` for a running model server. Everything else must run with no external dependency.

## 7. Definition of done

- [ ] No test needs a network or a model server
- [ ] No secret appears in logs (test)
- [ ] Provider interface documented in CODEMAP
- [ ] Common DoD in `CLAUDE.md` satisfied (tests run and seen passing, lint clean, errors use CONTRACTS envelope, no secrets in logs, state files updated, committed)

## 8. Handoff

Written by `/finish-feature`, read by later features. Facts only: paths, names, numbers, gotchas. Record:

- How to script FakeProvider responses in tests
- Config keys for provider and model selection
- Measured Ollama latency on the dev machine, if tested

_Not yet written._
