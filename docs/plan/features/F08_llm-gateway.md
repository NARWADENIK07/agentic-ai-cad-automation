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

- **Script the fake:** `fake = FakeProvider([{"a": 1}, "not json", SomeModel(...), CADError(ErrorCode.LLM_UNAVAILABLE, "x", retryable=True), lambda msgs: "text"])`; `fake.queue(...)` adds more; `fake.calls[i].messages/.json_schema` record prompts; an empty queue raises `FakeProviderExhausted`. `FakeProvider(is_local=False)` tests the privacy gate. `gw = LLMGateway(fake, sleep=lambda s: None)`; `gw.structured(messages, Model)` -> `res.ok`, `res.data.value` (a `Model`), `res.data.repaired`, `res.data.usage`.
- **Errors:** `LLM_OUTPUT_INVALID` after one repair (2 calls total), `LLM_UNAVAILABLE`, `PERMISSION_DENIED` for refused external provider. Envelopes, not exceptions.
- **Config keys** (`configs/model_providers.yaml`): `default_provider`, `privacy.allow_external_data_transfer`, `privacy.log_content`, `retry.{max_attempts,backoff_seconds,max_backoff_seconds}`, `timeout_seconds`, `providers.<name>.{kind,model,context_size,base_url,api_key_env}`. Env: `CADSTUDIO_LLM_PROVIDER`; `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`. `build_gateway()` reads them.
- **Ollama on the dev machine:** server at `localhost:11434`; models `qwen3:30b-a3b`, `nomic-embed-text` (embedding only, cannot chat). Live structured round trip: 1 test, 36.5 s wall (includes model load; one call). The shipped default model `llama3.1:8b` is not installed.
- Gotchas: log extras must be `extra={"fields": {...}}` or `JsonFormatter` drops them. Ollama `format` takes the JSON schema directly.
