# CODEMAP — where things live

Kept current by `/finish-feature`. This is how a fresh session orients itself without re-exploring the repo. F00 filled it from the audit (`docs/plan/AUDIT.md`); every later feature adds its modules.

## Target repository structure

This is the shape the repo grows into across all 32 features — a reference, not something to build in one pass (see `DECISIONS.md` D-001: evolve the existing repo, add packages beside current code, migrate incrementally). When a feature creates a new top-level package, use the path shown here so every session agrees on names.

```text
agentic-ai-cad-automation/
├── apps/
│   ├── desktop/        # F20 — PySide6 shell
│   │   ├── main.py
│   │   ├── application/ windows/ panels/ widgets/ viewer/ bridge/ assets/
│   └── web/             # F15–F18 — React + TypeScript
│       ├── src/
│       │   ├── app/ components/ features/ hooks/ services/ stores/ types/
│       └── package.json
│
├── backend/
│   ├── app/             # existing + F12 extends under api/v1/, core/, auth/ (F14), database/, models/, repositories/, services/, websocket/ (F13)
│   └── workers/         # F13 — cad_worker.py, drawing_worker.py, task_worker.py
│
├── agent_core/          # F09–F10 — graph/ (workflow.py, state.py, nodes/), planning/, reasoning/, memory/, prompts/, recovery/, policies/
├── llm_gateway/         # F08 — providers/, routing/, schemas/, service.py
├── cad_ir/              # F06 — models/, feature_graph/, parameters/, units/, serialization/, translators/
│
├── cad_engine/          # existing — executor/, registry/, service/, document_manager/; F02–F05 extend operations/, schemas/, validators/, macros/
│
├── cad_adapters/        # F07 base/ (adapter.py, capabilities.py, registry.py); F07 freecad/; F28 onshape/; F29 solidworks/; inventor/ siemens_nx/ catia/ are later-target placeholders only
│
├── engineering/         # drawing_engine/ (F24), assembly_engine/ (F23), geometry_analysis/, engineering_rules/, validation/, conversion/ (F22), change_intelligence/ (F21)
├── knowledge_engine/    # F26 — loaders/, chunking/, embeddings/, vector_store/, retrieval/, rag_pipeline/
├── automation_engine/   # F27 — workflows/, templates/, executor/, scheduler/
├── storage/             # F05/F11 — file_manager/, revisions/, object_store/
│
├── configs/             # settings.yaml, cad_adapters.yaml, model_providers.yaml
├── migrations/          # F11 — Alembic
├── scripts/             # doctor.py (F00), setup_dev.py, smoke_test.py (existing, kept)
├── examples/            # F31 — mounting_plate/, mechanical_assembly/, drawing_to_cad/
│
├── tests/               # unit/ integration/ adapters/ agent/ api/ security/ end_to_end/
├── docs/plan/           # this plan (master plan, contracts, codemap, decisions, design system, features/)
│
├── .env.example  .gitignore  pyproject.toml  requirements.txt  docker-compose.yml  README.md
```

Packages not yet created show which feature creates them. Don't pre-create empty folders ahead of their feature — F00 rule 1 in `CLAUDE.md` ("one feature per session, no while-I'm-here work") applies to scaffolding too.

## Entry points

| What | Command or path |
|---|---|
| Unit tests (no FreeCAD needed) | `python -m pytest -m "not freecad and not integration"` (see PROGRESS for the F22 count; 877 passed, 1 skipped at F21; add `and not ollama` when a model server is running) |
| FreeCAD tests | `python -m pytest -m freecad` (140 passed, 1 skipped at F24) |
| All tests | `python -m pytest` (819 passed, 2 skipped; plus 3 deselected ollama/integration) |
| Live Ollama test | `python -m pytest -m ollama` (skips when no server) |
| Lint | `python -m ruff check .` (rules `E4,E7,E9,F` in `pyproject.toml`) |
| Health check | `python scripts/doctor.py` (`--json` for machine output) |
| Web app (F15) | `cd apps/web && npm ci && npm run dev` (needs Node 22; API at `CADSTUDIO_API_URL`). `npm test` (71), `npm run e2e` (91: starts the API from `tests/e2e/web_backend.py` too), `npm run build`; see `apps/web/README.md` |
| Bridge tests | `python -m pytest tests/bridge` (102: 101 unit with a real loopback server, 1 `freecad`) |
| Desktop shell (F20) | `python -m apps.desktop.main [--server URL] [--dist DIR] [--devtools]` after `cd apps/web && npm run build`; settings in `~/.config/cadstudio-desktop/settings.json`; tests `python -m pytest tests/desktop` (53, one `freecad`); see `apps/desktop/README.md` |
| Local CAD bridge (F19) | on the workstation: `python -m cad_bridge pair --server https://HOST --code ABCD-EFGH --name "Office PC"`, then `python -m cad_bridge run [--adapter freecad\|mock] [--status-port N]`; `status`, `unpair`. Server: run uvicorn with `--ws-max-size 1048576` |
| Health check via CLI | `python -m backend.app.main doctor` (older CLI, same environment checks) |
| FreeCAD smoke test | `python scripts/smoke_test.py` |
| API app (FastAPI) | `backend/app/api/` → `app` (run: `uvicorn backend.app.api:app`; env `CADSTUDIO_DATABASE_URL`, `CADSTUDIO_API_WORKSPACE`; docs at `/docs`) |
| OpenAPI file | `python scripts/export_openapi.py` (`--check` exits 1 if `docs/openapi.json` is stale) |
| API tests | `python -m pytest tests/api` (119 + 5 `freecad`, MockAdapter, no external service) |
| Start API and worker together | `uvicorn backend.app.api:app`: the in-process job queue starts on first use (and recovers jobs of a previous run); stopping the server stops it. No separate worker command (ADR D-024) |
| Agent CLI | `python -m agent_core.cli --adapter freecad\|mock --workspace output/agent --project proj_demo` (usage in README and `agent_core/cli.py`) |
| Run migrations (SQLite default or `CADSTUDIO_DATABASE_URL`) | `python -m backend.app.database.migrate [url]`; new migration: `alembic -x url=<url> revision --autogenerate -m msg` (a test fails if models and migrations differ) |
| Tests on PostgreSQL | `docker compose --profile postgres up -d`, `CADSTUDIO_TEST_POSTGRES_URL=postgresql+psycopg://cadstudio:cadstudio@localhost:5432/cadstudio python -m pytest -m integration` |
| Agent tests on the DB sinks | `CADSTUDIO_TEST_DB=1 python -m pytest tests/agent -m "not freecad and not ollama"` |
| Agent requirements graph | `from agent_core.graph import AgentDeps, build_graph, sqlite_checkpointer, start_request, resume_request` |

## Packages and modules

Full per-file table with public API, tests and status: `docs/plan/AUDIT.md` §3.

| Path | Purpose | Public entry points | Added by | Tests |
|---|---|---|---|---|
| `cad_engine/executor/cad_executor.py` | Runs a FreeCAD macro in a subprocess and saves a JSON log under `output/logs` | `CADExecutor.run_macro()`, `CADExecutionError` | existing | FreeCAD tests (indirect) |
| `cad_engine/registry/operation_registry.py` | Creation-operation dispatch | `OperationRegistry`, `operation_registry`, `.list_operations()`, `.execute()` | existing | `test_operation_registry.py` |
| `cad_engine/registry/document_action_registry.py` | Actions on existing `.FCStd` files | `DocumentActionRegistry`, `document_action_registry`, `.list_actions()`, `.execute()` | existing | `test_document_action_registry.py` |
| `cad_engine/service/cad_service.py` | Service boundary used by the API | `CADService`, `cad_service` | existing | `test_cad_service.py` |
| `cad_engine/document_manager/manager.py` | List, inspect, append Pad and Pocket with backup and rollback | `DocumentManager` | existing | `test_document_manager.py`, `test_append_pad.py` |
| `cad_engine/schemas/operation.py` | Pydantic v2 operation, sketch and constraint models | `Create*Operation`, `AppendPadOperation`, geometry and constraint models | existing | `test_*_schema.py`, `test_sketch_constraints.py` |
| `cad_engine/validators/operation_validator.py` | Discriminated-union validation of creation payloads | `CADOperation`, `validate_operation()` | existing | `test_operation_schema.py` |
| `cad_engine/operations/create_{box,cylinder,sphere,cone,sketch,pad,pocket}.py` | One creation operation per module, each running its macro | `create_box()` … `create_pocket()` | existing | matching `test_create_*.py` (FreeCAD) |
| `cad_engine/macros/*.FCMacro` | FreeCAD macros run in FreeCAD's own process | executed by the operations above | existing | via FreeCAD tests |
| `backend/app/api/legacy.py` | (moved from `backend/app/api.py`, F12) Old routes as an `APIRouter`, unchanged: `/health`, `/operations`, `/document-actions`, `/documents`, `/models`, `/documents/inspect`, `/documents/pad`, `/documents/pocket`; keep `{"detail"}` errors | `router`, `cad_service` | existing | `test_api.py` (24) |
| `backend/app/main.py` | Command-line entry point (`doctor` subcommand) | `main()` | existing | manual |
| `backend/app/core/environment_check.py` | Environment probes shared by executor, doctor and CLI | `PROJECT_ROOT`, `OUTPUT_DIR`, `find_freecad_cmd()`, `check_*()` | existing | indirect |
| `scripts/doctor.py` | Health check: Python, git, FreeCAD path and version, output dir, packages, optional services | `build_report()`, `main()` | F00 | `tests/unit/test_doctor.py` |
| `scripts/smoke_test.py` | FreeCAD regression check (renamed from `test_cad_executor.py`) | `main()` | F00 (renamed) | manual, exit 0 |
| `tests/conftest.py` | Marker handling: skips `freecad` without FreeCAD, tags others `unit` | pytest hook | F00 | — |
| `tests/unit/test_contract_c5_names.py` | Locks the C5 operation-name mapping (ADR D-010) | — | F00 | 5 tests |
| `common/__init__.py` | Package marker. Must not import FreeCAD, FastAPI or a database | — | F01 | `test_common_isolation.py` |
| `common/errors.py` | C2 error codes, HTTP status table, retryable defaults, base exception | `ErrorCode`, `HTTP_STATUS`, `RETRYABLE_BY_DEFAULT`, `http_status()`, `is_retryable_by_default()`, `CADError` (`code`, `message`, `retryable`, `details`, `correlation_id`, `http_status`) | F01 | `test_common_errors.py` (ADR D-011) |
| `common/results.py` | C1 result envelope and legacy conversion | `ResultEnvelope[T]` (`ok_result()`, `fail()`, `from_error()`), `ErrorInfo`, `Diagnostics`, `Warning`, `from_legacy_result()` | F01 | `test_common_results.py` |
| `common/units.py` | C3 quantities and unit conversion | `Quantity` (`to_mm(allow_negative=)`, `to_deg()`), `parse_quantity()`, `LENGTH_TO_MM`, `ANGLE_TO_DEG`, `ACCEPTED_UNITS` | F01 | `test_common_units.py` |
| `common/ids.py` | C4 prefixed IDs and correlation ids | `IdPrefix`, `new_id()`, `parse_id()`, `ParsedId`, `new_correlation_id()` | F01 | `test_common_ids.py` |
| `common/logging.py` | Structured JSON logging, correlation/operation ids, secret redaction | `configure_logging()`, `get_logger()`, `log_context()`, `redact()`, `is_sensitive_key()`, `JsonFormatter`, `ContextFilter`, `RedactionFilter` | F01 | `test_common_logging.py` (ADR D-011) |
| `common/config.py` | Typed settings: init > `CADSTUDIO_*` env > `configs/settings.yaml` > defaults | `AppSettings`, `Tolerances`, `load_settings()`, `config_file_path()`, `PROJECT_ROOT` | F01 | `test_common_config.py` (ADR D-012) |
| `configs/settings.yaml` | Non-secret settings (environment, log_level, output_dir, tolerances) | read by `common/config.py` | F01 | `test_common_config.py` |
| `cad_engine/runtime/freecad_runtime.py` | **Runs inside FreeCAD** (own Python 3.12, imports nothing from the repo). Reads `request.json` named by `CADSTUDIO_REQUEST_FILE`, runs a handler from `HANDLERS` (`create_box/cylinder/sphere/cone`), validates with `validate_object` (C14), saves the `.FCStd`, writes `response.json`. **To add an operation:** write `_handle_xxx(doc, params) -> (obj, {"bbox", "volume"})`, add it to `HANDLERS`, add it to `SUPPORTED_OPERATIONS` in `primitives.py` | `run()`, `HANDLERS`, `validate_object()` | F02 | `test_executor_protocol.py` (validator), `tests/adapters/test_primitives_freecad.py` |
| `cad_engine/executor/protocol.py` | C13 request/response Pydantic models and constants | `RuntimeRequest`, `RuntimeResponse`, `REQUEST_ENV_VAR` | F02 | `test_executor_protocol.py` |
| `cad_engine/executor/process.py` | Subprocess launcher with hard timeout, process-tree kill, output truncation and secret masking | `SubprocessLauncher`, `ProcessLauncher` (protocol), `LaunchResult`, `kill_process_tree()`, `sanitize_output()` | F02 | `test_executor_protocol.py`, freecad timeout test |
| `cad_engine/executor/primitives.py` | Validates units/ranges, safe paths, idempotency, launches runtime, interprets response; returns C1 envelope | `PrimitiveExecutor(workspace_root, freecad_cmd, timeout_seconds, launcher, tolerances).execute(operation, params, operation_id, document_name)` | F02 | `test_executor_protocol.py` (39 + 1), `tests/adapters/test_primitives_freecad.py` (8) |
| `cad_engine/executor/cad_executor.py` | (changed) `run_macro` report now has `log_file` | — | F02 | smoke test |
| `cad_engine/schemas/operation.py` | (changed) cone schemas `strict=True` | — | F02 | `test_operation_schema.py` |
| `cad_engine/schemas/sketch.py` | F03 parameter schemas: sketch geometry (`line rectangle circle arc`), constraints (`coincident horizontal vertical equal distance radius diameter symmetric fix`), pad, pocket. Lengths are C3 quantities in, mm floats out. **To add a sketch element:** add the model, extend `PART_KINDS` and `_check_references`, then `_add_geometry`/`_REF_TABLE`/`_add_constraints` in the runtime | `CreateSketchParams`, `AddPadParams`, `AddPocketParams`, `MODELING_PARAMS`, `normalize_modeling_params()` | F03 | `tests/unit/test_sketch_schemas.py` (29) |
| `cad_engine/runtime/freecad_runtime.py` | (changed) modeling section: `MODEL_HANDLERS` (`create_sketch`, `add_pad`, `add_pocket`, `inspect_document`) inside one PartDesign Body named `Body`; `_run_modeling` opens the source, writes a new document; solver status via `_solver_status`; `_Failure` carries C2 codes | `MODEL_HANDLERS`, `_run_modeling()` | F03 | `tests/adapters/test_modeling_freecad.py` (12) |
| `cad_engine/executor/primitives.py` | (changed) `execute(..., source_document=)`; `MODELING_OPERATIONS`, `READ_ONLY_OPERATIONS`; modeling params validated by `normalize_modeling_params`; warnings from the runtime pass through | `PrimitiveExecutor.execute()` | F03 | `test_executor_protocol.py`, `test_modeling_freecad.py` |
| `cad_engine/executor/protocol.py` | (changed) `RuntimeRequest.source_document_path` | — | F03 | `test_executor_protocol.py` |
| `cad_engine/schemas/features.py` | F04 schemas: `AddHoleParams` (explicit positions, `HolePlacement`, `RectangularHolePattern` expanded by `expand_rectangular_pattern`), `CreateFilletParams`, `CreateChamferParams`, `EdgeSelector` (3 kinds), `ModifyParameterParams`. Combines with F03 schemas | `FEATURE_PARAMS`, `ALL_MODELING_PARAMS`, `normalize_params()` | F04 | `tests/unit/test_feature_schemas.py` (25) |
| `cad_engine/runtime/freecad_runtime.py` | (changed) features section: `_op_add_hole`, `_op_create_fillet`, `_op_create_chamfer`, `_op_modify_parameter`, `_select_edges`, `_measure_holes`; `inspect_document` gains `body.holes` and fillet/chamfer features. Now about 1250 lines | `MODEL_HANDLERS` | F04 | `tests/adapters/test_features_freecad.py` (15) |
| `cad_engine/executor/primitives.py` | (changed) uses `ALL_MODELING_PARAMS` / `normalize_params` from `features.py`, so the 4 new operations are in `MODELING_OPERATIONS` | — | F04 | both test files above |
| `storage/revisions/models.py` | Manifest and staging models. `RevisionRecord`: `revision_id` (rev_), `number`, `parent_revision_id`, `file`, `sha256`, `size_bytes`, `kind` (initial/promote/rollback/overwrite), `adapter_id`, `adapter_version`, `operation_ids`, `validation_status`, `validation_report_ref`, `validation_override_reason`, `rolled_back_to`, `created_at`, `actor`. `DocumentManifest`: `manifest_version`, `project`, `document`, `head_revision_id`, `revisions[]` | `RevisionRecord`, `DocumentManifest`, `StagingArea` | F05 | `test_revisions_store.py` |
| `storage/revisions/store.py` | `RevisionStore` protocol + `FilesystemRevisionStore(workspace_root)`: `init_document`, `get_manifest`, `revision_path` (verifies sha256), `stage`, `advance_staging`, `promote`, `discard`, `rollback_to`. Layout and rules in D-016 | `FilesystemRevisionStore`, `RevisionStore`, `sha256_of()` | F05 | `test_revisions_store.py` (26), `tests/adapters/test_revisions_freecad.py` (1) |
| `storage/revisions/lock.py` | Per-document lock file, stale recovery, `DOCUMENT_LOCKED` | `document_lock()` | F05 | `test_revisions_store.py` |
| `storage/revisions/paths.py` | Name validation and inside-workspace check | `check_name()`, `ensure_inside()` | F05 | `test_revisions_store.py` |
| `cad_ir/models/` | CAD-IR v0.1 pydantic models: `CADIR`, `Document`, `CoordinateSystem`, `Parameter`, `Feature`, `Constraint`, `ValidationExpectation`; `feature_types.py` (`FEATURE_SPECS`, per-type keys), `values.py` (`{"ref"}` helpers). Derives status, rejects cycles, dangling refs, default-sourced critical params, unknown fields (except `x_*`) | `CADIR` (`ordered_features()`, `approval_blockers()`, `parameters_by_id()`), `Feature`, `Parameter` | F06 | `tests/unit/test_cad_ir.py` (31) |
| `cad_ir/feature_graph/graph.py` | Pure DAG helpers | `topological_order()`, `ancestors()`, `FeatureGraphError` | F06 | same |
| `cad_ir/serialization/` | JSON in/out wrapping errors as `CAD_IR_INVALID`; JSON Schema export (`python -m cad_ir.serialization.schema` -> `schemas/cad_ir_0.1.json`) | `parse_cad_ir()`, `loads()`, `dumps()`, `json_schema()`, `render()` | F06 | same |
| `cad_ir/translators/to_operations.py` | IR -> ordered registered operations; per-feature `native/translated/limited/unsupported` | `build_report()`, `translate_to_operations()`, `TranslationReport`, `PlannedOperation`, `FeatureTranslation` | F06 | same, `tests/adapters/test_cad_ir_freecad.py` (1) |
| `schemas/cad_ir_0.1.json` | Generated JSON Schema (committed; test fails if stale) | — | F06 | `test_committed_json_schema_is_current` |
| `tests/fixtures/cad_ir/` | `mounting_plate.json`, `mounting_plate_positions_null.json`, golden `mounting_plate.operations.json` | — | F06 | `test_cad_ir.py` |
| `cad_adapters/base/` | C7/C8 contract: `models.py` (`AdapterConfig`, `DocumentRef`, `OperationRequest`, `ExportRequest`, `CapabilityReport`, `Support`), `adapter.py` (`CADAdapter` protocol), `registry.py` (`AdapterRegistry.register/register_instance/discover/get`), `routing.py` (`select_adapter`, `RoutingRequest`, `RoutingDecision`). Imports no CAD library or `cad_engine` | `from cad_adapters.base import ...` | F07 | `tests/unit/test_adapters.py` |
| `cad_adapters/freecad/adapter.py` | `FreeCADAdapter(executor=None, probe=None)` wraps `PrimitiveExecutor`; `build_capabilities(probe_data)` | `FreeCADAdapter`, `build_capabilities()` | F07 | `test_adapters.py`, `tests/adapters/test_conformance_freecad.py`, `test_freecad_adapter_probe.py` |
| `cad_adapters/mock/adapter.py` | Deterministic in-memory adapter; `inject_failure(op, code, message, times)`, `inject_timeout(op, times)`, `clear_injections()`, `.recorded`, `.documents`; `simulated=True` by default | `MockAdapter` | F07 | `test_conformance_mock.py`, `test_adapters.py` |
| `tests/adapters/conformance.py` | Shared suite `AdapterConformance` + `Harness`; how to add an adapter is in its docstring | — | F07 | both conformance test files |
| `scripts/gen_capability_matrix.py` | Probes real adapters, writes `docs/CAPABILITY_MATRIX.md`; `--check` exits 1 if stale | `render()`, `collect()`, `main()` | F07 | `test_matrix_renders_reports_and_failures` |
| `cad_engine/runtime/freecad_runtime.py`, `cad_engine/executor/primitives.py` | (changed) `probe_runtime` operation; `PrimitiveExecutor.probe_runtime()`; `READ_ONLY_OPERATIONS` includes it | `probe_runtime()` | F07 | `test_freecad_adapter_probe.py` |
| `llm_gateway/models.py` | `Message`, `ModelInfo`, `Usage`, `ChatResult`, `StructuredResult`, `PrivacyPolicy`, `RetryPolicy` | `from llm_gateway import ...` | F08 | `tests/unit/test_llm_gateway.py` |
| `llm_gateway/providers/` | `LLMProvider` protocol (`info`, `chat(messages, json_schema=, temperature=, timeout_seconds=)`); `FakeProvider` (scripted queue, `.calls`, `.queue()`); `OllamaProvider` (httpx, `transport=` injectable); `AnthropicProvider`/`OpenAIProvider` stubs. To add a provider: implement the protocol, raise `CADError(LLM_UNAVAILABLE, retryable=...)`, add a `kind` in `config.py` | `FakeProvider`, `OllamaProvider` | F08 | same |
| `llm_gateway/service.py` | `LLMGateway(provider, policy=, retry=, sleep=, timeout_seconds=)`: `.chat(messages)`, `.structured(messages, SchemaModel)` return C1 envelopes (D-019) | `LLMGateway` | F08 | same |
| `llm_gateway/config.py` | Loads `configs/model_providers.yaml`; `build_gateway(path=, provider_name=, environ=, transport=)` | `build_gateway()`, `load_providers_config()` | F08 | same |
| `configs/model_providers.yaml` | Provider, privacy, retry and timeout settings; env var names only, no secrets | — | F08 | same |
| `tests/unit/test_llm_ollama_live.py` | Real round trip, marker `ollama`, skips when no server | — | F08 | live |
| `agent_core/requirements/` | Pure requirement code. `fields.py` (`FIELDS`, `INTENTS`: required fields and groups per intent), `verify.py` (`build_requirements`: span and number verification, units, conflicts; `ExtractionResult`), `rules.py` (`find_missing`), `answers.py` (`apply_answers`), `models.py` (`Requirement`, `MissingItem`), `numbers.py`. **To add an intent:** add an `IntentSpec` to `INTENTS` (+ fields in `FIELDS`), add golden cases | `build_requirements()`, `find_missing()`, `apply_answers()` | F09 | `tests/unit/test_agent_requirements.py` (20) |
| `agent_core/prompts/` | Versioned prompt files `<name>.v<N>.md` (`classify_intent.v1`, `extract_requirements.v1`); `load_prompt()`, `wrap_untrusted()`, `wrap_request()` | `load_prompt()`, `Prompt.render()` | F09 | same |
| `agent_core/graph/state.py` | `AgentState` TypedDict (JSON values only); see graph below | `AgentState`, `Lifecycle` | F09 | `tests/agent/` |
| `agent_core/graph/nodes/` | `classify_intent`, `extract_requirements`, `validate_requirements`, `clarify`, each `make_<name>(deps)`; `deps.py` has `AgentDeps(gateway)` | `make_*` | F09 | `tests/agent/` |
| `agent_core/graph/workflow.py` | `build_graph(deps, checkpointer)`, `sqlite_checkpointer(path)`, `start_request()`, `resume_request()`, `read_result()`, `AgentResult` | same | F09 | `test_golden.py` (23), `test_clarification.py` (9), `test_golden_ollama.py` (ollama) |
| `tests/agent/golden/requests.yaml` | 22 golden cases: scripted model replies plus expected outcome. Add a case: copy one | — | F09 | `test_golden.py` |
| `agent_core/planning/ir_builder.py` | Verified requirements -> CAD-IR by arithmetic only (ADR D-021). **To add an executable intent:** add a builder to `_BUILDERS` and the intent to `EXECUTABLE_INTENTS`, plus expectations | `build_cad_ir()`, `hole_positions()`, `EXECUTABLE_INTENTS` | F10 | `tests/unit/test_agent_planning.py` (25) |
| `agent_core/planning/plan.py` | `ExecutionPlan` (steps with pre-assigned `operation_id`, parameters with source, expectations, assumptions, limitations), `describe()`, `plan_hash()` | `build_plan()`, `plan_hash()`, `ExecutionPlan` | F10 | same |
| `agent_core/policy.py` | C12 decision | `decide_policy()`, `PolicyDecision` | F10 | same |
| `agent_core/recovery.py` | Failure classes and bounded retries (2 per step, 3 per run) | `classify_failure()`, `decide_recovery()`, `RecoveryPolicy` | F10 | same |
| `agent_core/audit.py` | `AuditSink` protocol; `InMemoryAuditSink`; `FileAuditSink` (JSON lines, redacted). The DB sink is `backend/app/repositories/audit_sink.py` (F11) | `AuditEvent`, `AuditSink` | F10 | `test_execution.py` |
| `agent_core/execution/` | `deps.py` (`ExecutionDeps`: connected adapter, store, audit, artifacts dir, `auto_run_low_risk`), `runner.py` (`PlanRunner.run_pending`; chain documents `<plan tag>_s<N>`), `measure.py` (`measurements_from`, `check_expectations`; `unmeasured` never passes), `artifacts.py` (`create_artifacts`: revision via `init_document`, STEP copy), `report.py` (`build_report`, `render_report`) | see files | F10 | `test_execution.py`, `test_flagship_freecad.py` |
| `agent_core/graph/nodes/planning.py`, `running.py` | F10 nodes: `build_cad_ir`, `plan`, `capability_check`, `policy_check`, `approval`, `execute` (`is_approved` re-checks the plan hash), `recover`, `inspect`, `validate_model`, `artifacts`, `report` | `make_*` | F10 | same |
| `agent_core/cli.py` | Interactive loop and `main()`; adapters loaded by name | `run_session()`, `build_runtime()`, `render_plan()`, `main()` | F10 | `tests/agent/test_cli.py` (6) |
| `cad_engine/runtime/freecad_runtime.py`, `cad_engine/executor/primitives.py`, `cad_adapters/freecad/adapter.py` | (changed) `export_step` runtime operation, `PrimitiveExecutor.export_step()`, adapter exports `STEP` | `export_document(target_format="STEP")` | F10 | `test_freecad_adapter_probe.py`, `test_adapters.py` |
| `storage/revisions/store.py` | (changed) `init_document` also takes `validation_report`, `adapter_id`, `adapter_version`, `operation_ids` | — | F10 | `test_execution.py`, FreeCAD flagship |
| `backend/app/database/` | `base.py` (`Base`, naming convention, `utc_now`), `models.py` (17 tables, `SCOPED_TABLES`), `session.py` (`make_engine`, `make_session_factory`, `default_database_url`, env `CADSTUDIO_DATABASE_URL`), `migrate.py` (`upgrade`, `downgrade`, CLI) | `make_engine()`, `upgrade()` | F11 | `tests/unit/test_persistence.py` |
| `migrations/`, `alembic.ini` | Alembic environment (URL: `-x url=` > config > env > default SQLite) and `versions/0001_initial_schema.py` | `python -m backend.app.database.migrate [url]` | F11 | same |
| `backend/app/repositories/base.py` | `Scope(actor, project_id)`, `ScopedRepository` (`_select`, `get`, `list`, `_add`, `soft_delete`). **To add a table:** model with `project_id` + `@_scoped`, subclass with `model = ...`, new migration | `Scope`, `ScopedRepository` | F11 | same |
| `backend/app/repositories/projects.py` | `AccountRepository` (users, orgs, members), `ProjectRepository(session, actor)` (membership-checked `get/list/create`, `scope_for`) | same | F11 | same |
| `backend/app/repositories/runs.py` | Scoped repositories: conversations, messages, plans, approvals, operations, validation reports, documents, revisions, jobs, job events (`append` keeps `sequence`), audit logs (append-only), change requests, impact reports | `PlanRepository` ... | F11 | same |
| `backend/app/repositories/audit_sink.py` | `DbAuditSink(session_factory, scope)`: audit row plus projection into plan/approval/operation/validation tables, one transaction | `DbAuditSink` | F11 | same, `test_flagship_freecad.py` |
| `backend/app/repositories/revision_store.py` | `DbRevisionStore(session_factory, workspace_root, actor)`: same interface as `FilesystemRevisionStore`; file first, rows second, cleanup on failure | `DbRevisionStore` | F11 | same |
| `backend/app/api/app.py`, `__init__.py` | App factory: correlation middleware, error handlers, legacy + v1 routers. `create_app(runtime=None)` (instance or factory; default reads the environment on first use, nothing at import) | `create_app()`, `app` | F12 | `tests/api/` |
| `backend/app/api/errors.py`, `middleware.py`, `deps.py` | C11 envelope handlers (`/api/v1` only); pure-ASGI correlation id; dependencies `get_current_actor` (F14: authenticated user id), `get_runtime`, service providers, `Limit`/`Cursor`/`IdempotencyKey` | `install_error_handlers()`, `CorrelationIdMiddleware` | F12 | `test_conventions.py` (17) |
| `backend/app/api/v1/` | Routers, no DB access (a test parses imports): `system.py`, `projects.py`, `documents.py`, `requests.py`, `jobs.py`, `schemas.py` (bodies). Routes below | `router` | F12 | `tests/api/` |
| `backend/app/core/runtime.py` | `ApiRuntime` (session factory, workspace, adapter registry, gateway factory, SQLite checkpointer, `adapter(id)` connects lazily), `runtime_from_environment()`, `ensure_local_actor()`, `LOCAL_ACTOR` | same | F12 | `tests/api/api_support.py` |
| `backend/app/services/` | Authorization and use cases: `projects.py` (`ProjectService.scope`), `documents.py`, `agent_requests.py` (runs the graph per call; `scrub()` removes path keys), `jobs.py` (stub), `uploads.py` (limit while streaming, `.FCStd` zip check), `idempotency.py` (`run_once`), `pagination.py` (`Page`, `paginate`) | `*Service` | F12 | `tests/api/` |
| `backend/app/database/models.py`, `repositories/runs.py`, `migrations/versions/0002_*` | (changed) tables `idempotency_records`, `agent_requests`; `AgentRequestRepository` | — | F12 | `test_persistence.py` |
| `scripts/export_openapi.py`, `docs/openapi.json` | Generates the schema (consumed by F15) | `render()`, `main()` | F12 | `tests/api/test_openapi.py` (3) |
| `docker-compose.yml` | Optional `postgres` profile (local dev only) | `docker compose --profile postgres up -d` | F11 | `-m integration` |
| `common/cancellation.py` | `CancelToken(timeout_seconds)` (`cancel()`, `stop_reason()` -> `cancelled`/`timeout`/None), `use_token()` context, `current_token()`. Pure Python | `CancelToken`, `use_token`, `current_token` | F13 | `tests/unit/test_cancellation.py` (4) |
| `cad_engine/executor/process.py`, `primitives.py` | (changed) `SubprocessLauncher` polls the current token every 0.1 s, kills the process tree, refuses to start when already stopped; `LaunchResult.cancelled`; executor maps it to `EXECUTION_FAILED` (`details.reason=cancelled`) | — | F13 | same |
| `agent_core/graph/workflow.py` | (changed) `start_request`/`resume_request`/`resume_approval` take `observer(node, update)`; with one the run is streamed node by node and an exception from the observer stops it | `NodeObserver` | F13 | `tests/api/test_jobs.py` |
| `backend/app/jobs/states.py` | `JobStatus`, `EventType` (C10), `TRANSITIONS`, `TERMINAL`, `WAITING`, `check_transition()` | same | F13 | `test_jobs.py` |
| `backend/app/jobs/store.py` | `JobStore(session_factory)`: `create`, `claim` (queued -> started, one winner), `transition` (compare-and-set + event in one transaction), `resume`, `flag_cancel`, `add_event`, `events_after`, `active_ids` | `JobStore` | F13 | same |
| `backend/app/jobs/runner.py` | `JobRunner.run(job_id, token)`: one segment (`start`/`clarify`/`decide`/`cancel` command), node-by-node progress events, cancel/timeout checks, settles to a pause or a terminal state, catches every exception | `JobRunner` | F13 | same |
| `backend/app/jobs/queue.py` | `JobQueue` protocol (`submit`, `cancel`, `recover`, `shutdown`) and `InProcessJobQueue(runtime, max_workers=2)`. **To swap the queue:** implement the protocol, set `ApiRuntime.queue` | `JobQueue`, `InProcessJobQueue` | F13 | same |
| `backend/app/services/agent_graph.py` | `build_request_graph(runtime, scope, adapter_id, connect=)`, `scrub()`, `public_error()` (moved from `agent_requests.py`) | same | F13 | `tests/api/` |
| `backend/app/services/jobs.py` | `JobService`: `enqueue`, `resume`, `for_request`, `list`, `get`, `events(after=)`, `cancel`, `authorize`, `stream_state`; `job_view()` | `JobService` | F13 | `test_jobs.py` |
| `backend/app/services/agent_requests.py`, `api/v1/requests.py` | (changed) create and decisions only record a command and queue the job (HTTP 202); reads never connect an adapter; views carry `job_id`, `job_status` | — | F13 | `test_flow.py`, `test_conventions.py` |
| `backend/app/api/v1/jobs.py`, `api/v1/ws.py` | `POST /jobs` (creates request + job), `GET`, `events?after=`, `POST /jobs/{id}/cancel`; WebSocket `/api/v1/ws/jobs/{job_id}?after=` | `router` | F13 | `test_jobs.py` |
| `backend/app/core/runtime.py` | (changed) `job_queue()` (lazy, recovers on creation), `close()`, fields `job_workers`, `job_timeout_seconds`, `event_poll_seconds`, `queue`; `create_app` closes the queue on shutdown | — | F13 | same |
| `backend/app/database/models.py`, `migrations/versions/0003_job_columns.py` | (changed) `execution_jobs` gains `kind command result error timeout_seconds cancel_requested worker_id started_at finished_at` | — | F13 | `test_persistence.py` |
| `tests/api/jobs_support.py` | `SlowAdapter` (CAD step is a real killable child process; `crash` raises), `pid_alive()` | — | F13 | `test_jobs.py` |
| `backend/app/auth/permissions.py` | `Role`, `Action`, `ROLE_ACTIONS`, `allows(role, action)`. **To add an action:** add it to `Action`, put it in the right role sets, name it in the service method | same | F14 | `tests/unit/test_auth_core.py` (6) |
| `backend/app/auth/passwords.py`, `tokens.py`, `limiter.py` | argon2id hashing; access JWT (`issue_access_token`, `read_access_token`) and refresh token digest; sliding-window `RateLimiter` | same | F14 | same |
| `backend/app/auth/service.py` | `AuthService(factory, AuthSettings)`: `register`, `login`, `refresh` (rotation, reuse detection), `logout`, `authenticate`, `profile`; `record_event()` writes `auth_events` | `AuthService`, `AuthSettings`, `record_event` | F14 | `tests/api/test_auth.py` (24) |
| `backend/app/api/deps.py` | (changed) `Principal`, `authenticate_connection` (token or loopback local mode), `get_principal`, `get_current_actor` (now authenticated), `legacy_guard`, `Authenticated` (router guard) | — | F14 | same |
| `backend/app/api/v1/auth.py`, `__init__.py`, `system.py`, `ws.py` | `/auth/{register,login,refresh,logout,me}`; v1 routers included with the guard, `system.public` (`/health`) and auth are open; WebSocket authenticates by header or first message | `router` | F14 | same |
| `backend/app/repositories/projects.py`, `services/*.py` | (changed) `scope_for(project_id, action)` is the role gate; every service names its `Action`; `ProjectService.scope` audits `permission_denied` | — | F14 | same |
| `backend/app/database/models.py`, `migrations/versions/0004_auth.py` | (changed) `users.password_hash`; tables `auth_sessions`, `auth_events`; role `member` -> `engineer` | — | F14 | `test_persistence.py` |
| `backend/app/core/runtime.py` | (changed) `auth_mode` (`required`/`local`), `auth_settings`, `auth()`; env `CADSTUDIO_AUTH_MODE`, `CADSTUDIO_AUTH_SECRET`, `CADSTUDIO_REGISTRATION`; local user created only in local mode | — | F14 | same |
| `apps/web/` | F15 web app. `package.json`, `vite.config.ts` (proxy `/api`, Vitest), `playwright.config.ts`, `README.md` (run, test, baseline workflow). Node 22; no repo Python imports it | `npm run dev/build/test/e2e/gen:api` | F15 | `npm test` (24), `npm run e2e` (15) |
| `apps/web/src/styles/` | `tokens.css` = DESIGN_SYSTEM section 2 as CSS variables (colors light and `html[data-theme="dark"]`, spacing `--space-1..8`, radii, `--shadow-raised`, fonts, `--sidebar-width --column-max --panel-min --touch`, motion `--ease-fast/-panel`); `base.css` (reset, focus ring, `.sr-only`, reduced motion); `shell.css`, `auth.css` | tokens only, no raw colors outside `tokens.css` | F15 | e2e axe + screenshots |
| `apps/web/src/components/ui/` | Primitives, one file each, exported from `index.ts`: `Button`/`IconButton` (aria-label required), `TextArea` (auto-grow, Enter sends), `Chip`/`ChipButton` (tones neutral selected warning success danger), `Card`, `Dialog` (portal, focus trap, Esc), `Menu` (ARIA menu button), `Tooltip`, `ToastProvider`/`useToast` (4 s, live region), `Tabs` (roving tabindex), `Skeleton`, `ResizeHandle` (separator, drag + arrows); `focus.ts` (`useFocusTrap`), `icons.tsx` (inline SVG), `ui.css`. **To add a primitive:** new file, export it, tokens only, add a test in `primitives.test.tsx` for keyboard and ARIA | `import {...} from "components/ui"` | F15 | `primitives.test.tsx` (14) |
| `apps/web/src/components/shell/` | `Shell` (3 columns; `useBreakpoint` wide >=1200, mid 900-1199 rail + overlay panel 55 %, narrow drawer + full-screen sheet), `Sidebar` (new chat, projects and recents empty states, Settings menu = theme, Account menu = sign out), `ArtifactPanel` (tabs Preview, Feature tree, Checks, Files, History; Esc closes and returns focus; F17/F18 fill the tabs) | `Shell`, `ArtifactPanel`, `Sidebar`, `Wordmark` | F15 | `e2e/shell.spec.ts` |
| `apps/web/src/stores/` | `theme.ts` (`useTheme`: `mode`, `setMode`, `cycle`, `forUser`; `initTheme()`), `auth.ts` (`useAuth`: `status`, `bootstrap`, `signIn`, `register`, `signOut`; single-flight refresh), `layout.ts` (sidebar and panel open state, panel width) | zustand hooks | F15 | `stores.test.ts` (10) |
| `apps/web/src/services/` | `api.ts` (`request`, `api.login/register/refresh/logout/me`, `ApiError`, `setTokenSource`), `api-schema.ts` (generated, do not edit) | `api` | F15 | `stores.test.ts` |
| `apps/web/src/features/` | `auth/AuthPages.tsx` (`LoginPage`, `RegisterPage`), `home/Home.tsx` (serif greeting, composer, suggestion chips; `onSend` prop is wired by F16). Routes in `app/App.tsx`: `/login`, `/register`, `/` and `/c/:conversationId` (guarded, inside `Shell`, both `ChatPage`) | — | F15 | e2e |
| `apps/web/e2e/` | `support.ts` (`mockApi`, now also `mockChatBasics`), `shell.spec.ts` (10), `screenshots.spec.ts` (5 tests, 6 baselines in `__screenshots__/`) | — | F15 | — |
| `apps/web/src/services/chat-api.ts`, `job-stream.ts` | F16: typed calls and shapes for requests, plan, report, events (`chatApi.create/get/clarify/approve/reject/edit/cancel/events/diagnostics`); `followJob({projectId, jobId, after, onEvent, onState})` = WebSocket with token in the first message, reconnect at the last sequence, polling fallback | `chatApi`, `followJob` | F16 | `chat.test.tsx`, `e2e/chat.spec.ts` |
| `apps/web/src/stores/chat.ts` | Conversation state: `items` (user, assistant, steps, clarification, plan, validation, error), `run` (`idle|running|waiting`), `stream`, `recents`, `model`, `adapter`; actions `send answer approve reject edit stop retry open reset init`. Events drawn as steps; cards fetched from the request view at pause/finish; repeats rejected by `lastSequence`. `settled()` for tests | `useChat` | F16 | `chat.test.tsx` (14) |
| `apps/web/src/features/chat/` | `ChatPage` (`/` and `/c/:conversationId`, live region `data-testid=announcer`), `Composer` (auto-grow, attach menu (disabled items), CAD and model chips, Send -> Stop), `Message` (`StreamingText`, copy), `ToolSteps`, `ClarificationCard`, `PlanCard` (+ `ConfirmByName`, edit dialog), `ValidationCard`, `ErrorCard`, `model.ts` (pure: `provenance`, `canApprove`, `buildOperations`, `paramLines`, `formatQuantity`, `ERROR_HELP`, `COPY`), `chat.css`. **To add a card:** add a `ChatItem` kind in `model.ts`, a component, a `case` in `ChatPage`, a fixture in `e2e/chat-fixtures.ts` and a screenshot in `chat-cards.spec.ts` | — | F16 | `chat.test.tsx`, `e2e/chat*.spec.ts` |
| `apps/web/e2e/chat.spec.ts`, `chat-cards.spec.ts`, `chat-fixtures.ts`, `support.ts` | F16: flagship, assumed-parameter gate, reconnect, keyboard-only, Stop, axe (6 tests, real API); 15 card/dialog baselines light and dark, axe per card, layout at 1024 and 390 (17 tests, mocks). `mockConversations(page, requests, onPost)` serves list, view, events | — | F16 | `npm run e2e` (38 in all) |
| `tests/e2e/web_backend.py` | Real API + MockAdapter + scripted model for the web e2e (`--port`); fresh temp database; real auth | — | F16 | started by `playwright.config.ts` |
| `backend/app/api/v1/system.py`, `services/agent_requests.py` | (changed) `diagnostics.model`; `conversation_id` in create answers and views; `text` and `title` in views and list | — | F16 | `tests/api/test_flow.py` (11) |
| `cad_engine/runtime/freecad_runtime.py`, `cad_engine/executor/primitives.py`, `cad_adapters/freecad/adapter.py` | F17: runtime op `export_preview` (`_export_preview`, `_glb_bytes`: tessellate, flat normals, GLB in mm / Z up, triangle limit), `PrimitiveExecutor.export_preview(source, name, max_triangles=200000)`, capability `features.preview_mesh`, `export_document(target_format="GLB")` | `export_preview()` | F17 | `tests/unit/test_preview_glb.py` (2), `tests/agent/test_preview_freecad.py` (2, `freecad`) |
| `agent_core/execution/artifacts.py`, `report.py` | F17: artifact kind `preview_mesh` (sha256, `source_artifact_id`, `bounds_mm`, `triangle_count`); a failed or missing preview adds a limitation, never fails the run; report gains `inspection` (body + features) | `create_artifacts()` | F17 | `tests/api/test_preview.py` (4) |
| `backend/app/services/agent_requests.py`, `api/v1/requests.py` | F17: `preview_file()`, route `.../artifacts/{aid}/preview`; artifact views gain `preview_url` and mesh fields | — | F17 | same |
| `apps/web/src/features/artifacts/` | F17: `Viewer.tsx` (three.js, lazy; orbit pan zoom, fit, wireframe, perspective/orthographic, dimension overlay, keyboard; props `url`, `sha256`, `onMeasured`; data attributes `data-state/camera/wireframe/dimensions/triangles/azimuth` for tests), `Tabs.tsx` (`PreviewTab`, `TreeTab`, `ChecksTab`, `FilesTab` with `downloadArtifact`, `HistoryTab`), `model.ts` (pure: `modelSize`, `textAlternative`, `treeRows`, `fileName`, ...), `viewer-label.ts`, `viewer.css`, `artifacts.css` | — | F17 | `artifacts.test.ts` (10), `e2e/artifacts.spec.ts` (19) |
| `apps/web/src/stores/artifacts.ts` | `useArtifacts`: `shown` (project, request, document name, report, plan, artifacts), `tab`, `show(projectId, view, {open})` (opens the panel once per request), `clear()`; `hasResult()`, `previewOf()`. `chat.ts` calls `show` from `fetchView` and `open` | `useArtifacts` | F17 | same |
| `apps/web/src/services/api.ts` | (changed) `requestBytes(url)`: authenticated binary GET for downloads and the mesh | — | F17 | e2e |
| `tests/e2e/web_backend.py` | (changed) adapter is `GeometryStubAdapter`: MockAdapter that writes a block GLB, a STEP header file and a zipped FCStd, so preview, download and history work through the real API | — | F17 | `e2e/artifacts.spec.ts` |
| `backend/app/services/documents.py`, `api/v1/documents.py` | F18: `diff()` (stored metadata and reports only, `parameters: "not_recorded"`), `rollback()` (name confirmation, new revision, audit row, `run_once`); document views carry `role` | `DocumentService.diff/rollback` | F18 | `tests/api/test_project_screens_api.py` (16) |
| `backend/app/services/audit.py`, `api/v1/audit.py`, `AuditRepository.search` | F18: filtered, redacted, newest-first audit read with cursor `timestamp|id` | `AuditService.list` | F18 | same |
| `backend/app/services/organization.py`, `api/v1/organization.py` | F18: organization view, add member by e-mail, change role; owner rules; `require_admin()` | `OrganizationService` | F18 | same |
| `backend/app/api/v1/system.py` | (changed) `GET /diagnostics/environment` wraps `scripts/doctor.py` `build_report()` for admins | `_doctor_report()` | F18 | same |
| `backend/app/auth/permissions.py`, `services/projects.py` | (changed) actions `document.rollback audit.read member.read member.manage`; `project_view(row, role)` | — | F18 | `test_auth.py` fixtures gained bodies for the new POSTs |
| `apps/web/src/features/workspace/` | F18 screens: `Dashboard`, `Projects` (`ProjectsPage`, `ProjectPage`, import dialog, `ProjectNav`), `DocumentPage` (revisions, `DiffView`, `RollbackDialog`), `Jobs` (`JobsPage`, `JobPage`, cancel dialog), `Audit`, `Settings` (5 tabs), `ui.tsx` (`useLoad`, `Page`, `Async`, `Empty`, `ErrorNote`), `model.ts` (pure: `can(role, capability)`, labels, `summarizeDiff`, `auditQuery`), `workspace.css`. **To add a screen:** a component using `Page` and `Async`, a route in `app/App.tsx`, a case in `screens-visual.spec.ts` | `can()` | F18 | `workspace.test.ts` (9), `e2e/screens.spec.ts` (7), `e2e/screens-visual.spec.ts` (19) |
| `apps/web/src/services/admin-api.ts`, `stores/projects.ts`, `services/api.ts` | F18: typed calls (`adminApi.*`), project list and current project (`useProjects`, selecting also points the chat at it), `requestUpload`, `PATCH` | `adminApi`, `useProjects` | F18 | same |
| `tests/e2e/web_backend.py` | (changed) harness-only `POST /__test/revise` (second revision, optional report) | — | F18 | `e2e/screens.spec.ts` |
| `common/bridge_protocol.py` | C16: frame models and allowlists (`parse_bridge_frame`, `parse_server_frame`, `FrameError`), grants (`sign_grant`, `verify_grant`, `GrantError`, `documents_in`, `new_grant_key`), limits and `COMMANDS`. Pure: no web framework, no CAD library | `Hello Result FileBegin FileChunk FileEnd Heartbeat Bye Welcome Command Cancel Revoked ErrorFrame Grant` | F19 | `tests/bridge/test_protocol.py` (17) |
| `backend/app/bridge/service.py` | `BridgeService(factory, clock=)`: `create_pairing`, `pair`, `authenticate_device`, `start_session`, `end_session`, `touch`, `is_active`, `reject`, `denied`, `list_devices`, `get_device`, `revoke`, `list_sessions`. Hashes only; audits to `auth_events` | `BridgeService` | F19 | `test_pairing.py` (11) |
| `backend/app/bridge/hub.py` | `BridgeHub(service, workspace, hello_timeout=, heartbeat_seconds=, max_unauthenticated=, max_pending=, max_file_bytes=)`: `serve(websocket)` (handshake, allowlist, files, heartbeat, revoke check), sync `call(device, user, project, command, body, timeout)` (cancel via `CancelToken`), `revoke()`, `online_devices()`, `close_all()`. **The hub removes `file` from every remote result** | `BridgeHub` | F19 | `test_connection.py` (26), `test_hostile_bridge.py` (14) |
| `backend/app/bridge/remote_adapter.py` | `RemoteBridgeAdapter(hub, user_id=, project_id=, device_id=)`: C7 adapter whose methods send one command each | `RemoteBridgeAdapter` | F19 | `test_bridge_flow.py` (7), `test_bridge_freecad.py` (1, `freecad`) |
| `backend/app/api/v1/bridge.py` | `POST /bridge/pairings`, `POST /bridge/pair` (public), `GET /bridge/devices`, `DELETE /bridge/devices/{id}`, `GET /bridge/sessions`, `WS /bridge/connect`; included in `api/v1/__init__.py` (`public` and `sockets` routers unguarded) | `router`, `public`, `sockets` | F19 | same |
| `backend/app/core/runtime.py`, `services/agent_graph.py`, `services/agent_requests.py`, `api/v1/system.py` | (changed) `ApiRuntime.bridge()`, `bridge_adapter()`, `is_bridge()`, `bridge_options`; `build_request_graph` resolves `bridge`/`bridge:<id>` per user; `GET /adapters` lists `bridge` (`available`); `/adapters/bridge/capabilities` | — | F19 | `tests/bridge/` |
| `backend/app/database/models.py`, `migrations/versions/0005_bridge.py` | (changed) tables `bridge_pairings`, `bridge_devices`, `bridge_sessions` (user-scoped, not project-scoped) | — | F19 | `test_persistence.py` |
| `cad_bridge/` | The bridge process. `client.py` (`BridgeClient.run_forever/run_once`, backoff, `Fatal`), `executor.py` (`BridgeExecutor`: grant check, one folder per project, typed adapter calls, file export, path scrub), `credentials.py` (0600 file, `CADBRIDGE_HOME`), `urls.py` (TLS rule), `status.py` (`StatusServer`, loopback only), `cli.py` (`pair run status unpair`) | `python -m cad_bridge` | F19 | `test_network.py` (26) |
| `tests/bridge/` | `bridge_support.py` (`Live` real uvicorn on 127.0.0.1, `RunningBridge` real client in a thread, `GeometryStubAdapter` as local CAD) | — | F19 | 102 tests |
| `apps/desktop/` | F20 desktop shell (PySide6, QtWebEngine). Pure modules (no Qt, tested without a display): `settings.py` (`DesktopSettings`, 0600 `settings.json`, `CADSTUDIO_DESKTOP_HOME`), `navigation.py` (`NavigationGuard`), `channel.py` (`ChannelPolicy`, `ALLOWED_CALLS`, `BridgeStatus`: C17), `gateway.py` (`GatewayServer`, `build_gateway_app`, `bind_loopback`, `PORT_FALLBACK_NOTICE`: serves `apps/web/dist`, forwards `/api/**` HTTP and WebSocket), `bridge_status.py` (`read_bridge_status`). Qt: `window.py` (`MainWindow`, `DesktopChannel`, `GuardedPage`, `Poller`, tray, menu, status strip, error panel, `strip_text`), `main.py` (`Shell`, `main`). `README.md` has the run steps. **To add a channel call:** an ADR and C17 row first, then a model in `ARGS`, a `_name` method in `ChannelPolicy`, a slot in `DesktopChannel`, a test that the declared methods equal the allowlist | `python -m apps.desktop.main` | F20 | `tests/desktop/` (53) |
| `tests/desktop/` | `test_channel_policy.py`, `test_navigation.py`, `test_gateway.py`, `test_gateway_port.py`, `test_bridge_status.py` (no display), `test_shell_smoke.py` and `test_parity.py` (offscreen Qt; parity against `apps/web/e2e/__desktop_parity__/*.png` made by `e2e/desktop-parity.spec.ts`), `test_flagship_desktop.py` (`freecad`: the real web app in the shell, real API, FreeCAD); `support.py` (`serve`, `make_dist`, `upstream_app`) | — | F20 | 53 |
| `tests/unit/test_common_*.py` | Tests for every `common/` module (196 non-FreeCAD tests in total at F01 end) | — | F01 | — |
| `engineering/change_intelligence/` | F21 pure package (no CAD library, no DB). `models.py` (`ImpactReport`, `ChangeSpec`, `ChangeRecord`, `FeatureImpact`, `GeometryDelta`, `DownstreamItem`, `compute_hash`, `approvable`), `graph.py` (`dependency_map`, `affected_by`, `find_parameter`, `addressable_parameters`), `compare.py` (`build_report`, `feature_impacts`, `hole_deltas`, `geometry_delta`, `reports_agree`), `analyzers.py` (`REQUIRED_KINDS`, `register(kind, analyzer)`, `run_all`; a missing or failing analyzer gives `not_analyzed`), `states.py` (`TRANSITIONS`, `check_transition`), `dry_run.py` (`run_dry_run(adapter, base_file, spec, tag, ...)` creates `<tag>_base` and `<tag>_chg`) | `run_dry_run`, `build_report`, `register` | F21 | `tests/unit/test_change_intelligence.py` (47), `tests/adapters/test_change_impact_freecad.py` (4, freecad) |
| `cad_adapters/base/adapter.py`, `freecad/adapter.py`, `mock/adapter.py` | F21: optional `DocumentImporter.import_document(name, file)`; FreeCAD and Mock implement it, bridge does not (`CAPABILITY_UNSUPPORTED`). Mock gains `inspections` and `modify_effect` hooks for tests | `DocumentImporter` | F21 | `test_change_impact_freecad.py`, `tests/api/changes_support.py` |
| `common/cancellation.py`, `cad_engine/executor/primitives.py` | F21: `use_call_timeout(seconds)` ContextVar caps each CAD process; `PrimitiveExecutor._effective_timeout()`; `ApiRuntime.change_call_timeout_seconds = 30.0` | `use_call_timeout`, `call_timeout_cap` | F21 | `test_executor_protocol.py` (+2) |
| `backend/app/services/changes.py`, `change_gateway.py`, `api/v1/changes.py` | F21: `ChangeService` (create = dry run, list, get, resolve, approve = decide + apply, reject), `change_view`; `ServiceChangeGateway` (agent side); routes in the API table below; actions `change.read` (viewer+), `change.create` (engineer+), `change.decide` (reviewer+) | `ChangeService`, `ServiceChangeGateway` | F21 | `tests/api/test_changes.py` (19), `tests/api/test_changes_freecad.py` (4, freecad), `tests/api/changes_support.py` (`ChangeMock`, `plate()`) |
| `backend/app/database/models.py`, `migrations/versions/0006_change_requests.py`, `repositories/runs.py`, `repositories/revision_store.py` | F21: `change_requests` +`base_revision_id result_revision_id decided_by decided_at error`; `impact_reports` +`report_hash`; `cad_revisions.change_request_id` (indexed, no FK); `ImpactReportRepository.latest_for`, `ChangeRequestRepository.for_project`; `promote` takes `change_request_id`. `IdPrefix.IMPORT` is now `IdPrefix.IMPACT = "imp_"` | | F21 | migration tests (SQLite, PostgreSQL integration) |
| `agent_core/changes.py`, `graph/nodes/changes.py`, `graph/workflow.py`, `execution/report.py` | F21: `ChangeGateway` protocol, `build_change_plan`; nodes `prepare_change`, `change_approval`, `apply_change`, wired only when `AgentDeps.changes` is set (`build_request_graph` sets it); `modify_parameter` intent resolves the parameter with `find_parameter`, approval always required; report key `change` | `ChangeGateway`, `build_change_plan` | F21 | `tests/agent/test_change_flow.py` (13) |
| `apps/web/src/features/changes/` | F21: `model.ts` (pure: `changeLine`, `geometryRows`, `holeRows`, `featureRows`, `downstreamRows`, `warningLines`, `STATUS_LABEL`), `ImpactReport.tsx` (`ImpactReportView`), `changes.css`. Used by `PlanCard` (change plans show it instead of the operation list; Edit sends `new_value`), `ValidationCard` (applied line) and `DocumentPage` (`ChangeDialog` from the "Impact report" button on revisions with `change_request_id`) | `ImpactReportView` | F21 | `changes.test.tsx` (12), `e2e/changes.spec.ts` (4) |
| `tests/e2e/web_backend.py` | (changed) F21: imported documents carry a scripted plate inspection; the model script answers "In document plate set ..." as a `modify_parameter` request | | F21 | `e2e/changes.spec.ts` |
| `cad_engine/runtime/freecad_runtime.py`, `cad_engine/executor/primitives.py` | F22: runtime ops `export_geometry` (STEP, IGES, STL: header check, re-read, bbox, volume and solid-count compare, file deleted on failure; `export_step` is its STEP form) and `import_geometry` (Body-less `ImportedShape`, `doc.Meta` history none, IGES faces closed into a solid only when watertight); recognition v0 `_recognize_features` (holes: full 360 degree walls merged when coaxial; stepped bores, partial cylinders and cone-touched walls guarded; extrusions: two planar ends plus lateral faces parallel to one axis; confidence only from `_confidence(fit_residual_mm)`); `inspect_document` returns `provenance` and, for history-free documents, `recognized`. Executor: `export_geometry()`, `import_geometry(file, name, fmt)`, `_header_ok()`, `MAX_IMPORT_BYTES` 50 MiB. **Gotchas:** a FreeCAD script file named `build.py` is silently not run; start FreeCAD with `stdin=DEVNULL` | `PrimitiveExecutor.export_geometry`, `.import_geometry` | F22 | `tests/adapters/test_geometry_conversion_freecad.py` (12), `test_recognition_freecad.py` (11), `tests/unit/test_conversion_headers.py` (5), `test_recognition_confidence.py` (11) |
| `cad_adapters/base/adapter.py`, `freecad/adapter.py`, `mock/adapter.py` | F22: optional `GeometryImporter.import_geometry(name, file, source_format)`; FreeCAD exports STEP/IGES/STL and imports STEP/IGES when Part probes true (`formats.import` also lists FCStd); capability `features.feature_recognition`; Mock takes `import_formats=[...]` and checks the header | `GeometryImporter` | F22 | `tests/unit/test_adapters.py`, `docs/CAPABILITY_MATRIX.md` regenerated |
| `engineering/conversion/` | F22 pure package. `limits.py` (`CONVERSION_LIMITS`, `HISTORY_FREE_LIMITATION`, `limits_for`, `normalize_format`: the one place for conversion wording), `roundtrip.py` (`compare_round_trip`, `report_from_runtime`: the app recomputes the verdict), `provenance.py` (`is_history_free`, `limitation_lines`, `recognized_lines`) | `report_from_runtime`, `limits_for` | F22 | `tests/unit/test_conversion_helpers.py` (11) |
| `backend/app/services/conversion.py`, `api/v1/documents.py`, `core/runtime.py` | F22: `ConversionService.import_geometry` (scratch import, inspection must say history none, native copy saved as revision 1 with `provenance` and `recognized` inside the report), `.export` (stage the revision, load it, export, recompute the round trip, keep file and JSON under `<workspace>/conversions/<project>/<doc>/art_<id>`), `.export_file`; `ApiRuntime.tolerances`; routes in the table below | `ConversionService` | F22 | `tests/api/test_conversion.py` (15), `tests/api/test_conversion_freecad.py` (7, freecad), `conversion_support.py` (`ConversionMock`) |
| `backend/app/services/changes.py`, `agent_core/graph/nodes/changes.py`, `agent_core/execution/report.py` | F22: `resolve` returns `feature_history`; `prepare_change` stops with `CAPABILITY_UNSUPPORTED` / `history_free` for geometry-only documents; the report adds the history-free limitation and keeps `provenance` and `recognized` in `inspection` | | F22 | `tests/agent/test_change_flow.py` (+1), `tests/unit/test_execution_report_provenance.py` (2) |
| `apps/web/src/features/conversion/` | F22: `model.ts` (pure: `importFormatOf`, `isGeometryOnly`, `recognizedRows`, `roundTripLine`, `EXPORT_CHOICES`, `GEOMETRY_ONLY_NOTE`), `ConversionPanel.tsx` (geometry-only label, "Recognized, not original", export buttons with limits, round-trip line, download). Used by `DocumentPage`; the import dialog in `Projects.tsx` accepts .step .stp .iges .igs. The short format texts mirror the server's `CONVERSION_LIMITS`; a Vitest test keeps them honest | `ConversionPanel` | F22 | `conversion.test.tsx` (8), `e2e/conversion.spec.ts` (4) |
| `cad_engine/schemas/assembly.py` | F23 parameter schemas for the six assembly operations: `PlanarFaceSelector` (joint connector by geometry), `Point3D`, `Rotation3D`, `ASSEMBLY_PARAMS`, `ASSEMBLY_OPERATIONS`, `JOINT_TYPES`, `normalize_assembly_params()`. A missing or blank selector is rejected here. **To add a joint type:** an ADR and C6/C8 rows first, then `JointType`, `JOINT_ROWS` in `dof.py`, `_JOINT_NAMES` in the runtime, mock and tests | `normalize_assembly_params` | F23 | `tests/unit/test_assembly.py` |
| `cad_engine/runtime/freecad_runtime.py`, `cad_engine/executor/primitives.py` | F23: runtime section "assemblies (F23)" (`_op_create_assembly`, `_op_insert_component`, `_op_place_component`, `_op_add_joint`, `_op_inspect_assembly`, `_op_check_interference`; `_select_face`, `_reference_ok`, `_joint_measure`, `_joint_checks`, `_solver_check`), registered in `MODEL_HANDLERS`; `_READ_ONLY_MODEL_OPERATIONS` and `_NEW_DOCUMENT_OPERATIONS`; executor `SUPPORTED_OPERATIONS` includes `ASSEMBLY_OPERATIONS` (not `MODELING_OPERATIONS`). Components are `App::Link` to a saved part document; joints in an `Assembly::JointGroup`. **Gotchas:** joint reference needs the face name in both slots; the assembly must be saved before linking; `solve()` can return 0 for a joint that does not hold | `MODEL_HANDLERS` | F23 | `tests/adapters/test_assembly_freecad.py` (15, `freecad`) |
| `engineering/assembly_engine/` | F23 pure package. `dof.py` (`compute_dof`, `JOINT_ROWS`: always `method: "computed"`), `verify.py` (`joint_checks`, `solver_check`: independent checks, equal to the runtime's by test), `interference.py` (`is_interference`, `assess_interference`, `INTERFERENCE_NOTE`), `risk.py` (`assembly_plan_risk`: read, low, high), `boxes.py` (box math for the mock) | `compute_dof`, `assess_interference` | F23 | `tests/unit/test_assembly.py` (41) |
| `cad_ir/models/assembly.py`, `cad_ir/translators/assembly.py`, `schemas/cad_ir_0.2.json` | F23: CAD-IR 0.2 `AssemblyIR` (separate from `CADIR`; `parse_cad_ir` routes on `schema_version`), `translate_assembly` (`CLARIFICATION_REQUIRED` for a null pose or selector; nothing guessed). Fixtures `tests/fixtures/assembly/` | `AssemblyIR`, `translate_assembly` | F23 | same |
| `cad_adapters/freecad/adapter.py`, `cad_adapters/mock/adapter.py`, `cad_adapters/mock/assembly.py` | F23: capability rows for the six operations (native only with the Assembly workbench and Part; `features.assembly_joints`); `_finish_assembly` adds degrees of freedom and the interference verdict; the mock simulates assemblies from scripted bounding boxes (`mock.assemblies`, `mock.solver_code`) | `FreeCADAdapter._finish_assembly` | F23 | same, `docs/CAPABILITY_MATRIX.md` regenerated |
| `cad_engine/schemas/drawing.py` | F24 parameter schemas for the four drawing operations: `CreateDrawingParams` (sheet, standard and scale required; `scale` a ratio or `"auto"` with a `views` list), `AddViewParams` (explicit `SheetPoint`), `AddDimensionParams` (`length`/`diameter`/`position` by geometry: `axis`, `hole_index`, optional `expected_mm`), `ExportDrawingParams`; `DRAWING_OPERATIONS`, `DRAWING_READ_ONLY`, `DRAWING_NEW_DOCUMENT`, `normalize_drawing_params()`. **To add a dimension kind:** `DimensionKind` in `engineering/drawing_engine/models.py`, the validator here, `_drawn_dimension` and `_model_dimension` in the runtime, `plan.py`, mock | `normalize_drawing_params` | F24 | `tests/unit/test_drawing_adapters.py` |
| `cad_engine/runtime/freecad_runtime.py` | F24: section "drawings (F24)": `_op_create_drawing`, `_op_add_view`, `_op_add_dimension`, `_op_export_drawing` (read-only), helpers `_view_geometry` (visible edges to unscaled Y-up view units, centered on their bounds), `_hole_in_view`, `_drawn_dimension`, `_model_dimension`, `_VIEW_BASIS`; registered in `MODEL_HANDLERS`, `_READ_ONLY_MODEL_OPERATIONS`, `_NEW_DOCUMENT_OPERATIONS`. Document layout: `Source` snapshot, `Page`, `view_<id>`, `dim_<id>`, records in `doc.Meta`. **Gotchas:** `ScaleType="Custom"` is needed for `Scale`; view geometry and vertices have Y down; a position dimension has no TechDraw object | `MODEL_HANDLERS` | F24 | `tests/adapters/test_drawing_freecad.py` (9, `freecad`) |
| `cad_engine/executor/primitives.py` | F24: `DRAWING_OPERATIONS` in `SUPPORTED_OPERATIONS`, `export_drawing` in `READ_ONLY_OPERATIONS`; `_finish_export_drawing` (verify, render, write, re-read, delete on failure) | `PrimitiveExecutor.execute("export_drawing", ...)` | F24 | same |
| `engineering/drawing_engine/` | F24 pure package (no CAD library). `models.py` (`DrawingModel`, `ViewModel`, `DimensionModel` with `.text`, `SkippedItem`, `SHEET_SIZES_MM`, `STANDARD_SCALES`, `frame_rect`, `usable_rect`, `scale_label`), `plan.py` (`plan_dimensions`, `x_levels`, `auto_scale`, `layout_views`, `PlannedDimension`), `verify.py` (`drawing_checks`, `export_checks`, `overall_status`), `primitives.py` (lines and texts in sheet mm, fixed offset layout), `svg.py` (`render_svg`), `pdf.py` (`render_pdf`, `read_pdf`, `pdf_text`), `synth.py` (`synthesize_drawing`: bounding-box drawing from an inspection, for the mock and tests) | `plan_dimensions`, `render_svg`, `render_pdf`, `drawing_checks` | F24 | `tests/unit/test_drawing_engine.py` (21) |
| `cad_adapters/freecad/adapter.py`, `cad_adapters/mock/adapter.py`, `cad_adapters/mock/drawing.py` | F24: capability rows for the four operations (native only with TechDraw and Part); `FreeCADAdapter._resolve_auto_scale`; the mock simulates drawings from `mock.inspections` (`mock.drawings`), runs the real checks, writes no file, `simulated: true` | `MockAdapter._drawing_operation` | F24 | `tests/unit/test_drawing_adapters.py` (11), `tests/adapters/conformance.py` (C5 names), `docs/CAPABILITY_MATRIX.md` regenerated |
| `tests/fixtures/drawings/` | `flagship_plate.drawing.json` (expected dimension list: overall 120 x 80 x 10, hole diameter 8, hole positions (10,10) (110,10) (10,70) (110,70), 15 dimensions, A3 ISO 1:1, front and top) and `flagship_plate.svg` (the real FreeCAD-made drawing, for review) | — | F24 | `test_flagship_fixture_lists_the_expected_dimensions` |

## API v1 routes (F12, F14), prefix `/api/v1`. All except the public ones need `Authorization: Bearer`

| Method and path | Purpose |
|---|---|
| `GET /health` (public), `GET /diagnostics` | liveness; database and adapters |
| `POST /auth/register`, `/auth/login`, `/auth/refresh` (public, rate limited); `POST /auth/logout`, `GET /auth/me` | F14: accounts and tokens |
| `GET /adapters`, `GET /adapters/{id}/capabilities` | registered adapters; C8 report (connects on first use) |
| `GET/POST /projects`, `GET /projects/{pid}` | list (paginated), create, read |
| `GET /projects/{pid}/documents`, `GET .../{name}` | list, read |
| `POST .../documents/{name}/import` | raw `.FCStd` body -> revision 1 |
| `GET .../{name}/inspect[?revision_id=]`, `GET .../{name}/revisions` | stored facts, checksum verified; revision list |
| `GET .../{name}/revisions/{rev}/download`, `POST .../{name}/export` | authorized download; `FCStd` only |
| `POST/GET /projects/{pid}/requests`, `GET .../{rid}` | create (`Idempotency-Key`, 202 + `job_id`), list, state (`awaiting`: clarification, approval or null; `job_status`) |
| `POST .../{rid}/clarifications`, `GET .../{rid}/plan` | answers (`null` cancels; 202); plan, hash, policy |
| `POST .../{rid}/approve`, `/reject`, `/edit` | decisions; approve may carry `plan_hash` (mismatch -> `APPROVAL_REQUIRED`) |
| `GET .../{rid}/artifacts`, `GET .../{rid}/artifacts/{aid}/download` | artifact list; authorized download |
| `POST/GET /projects/{pid}/jobs`, `GET .../{job}`, `.../{job}/events?after=`, `POST .../{job}/cancel` | F13: `POST` creates a request and its job (same body as `POST /requests`, `Idempotency-Key`, 202); C10 events; cancel |
| `WS /ws/jobs/{job_id}?after=` | live C10 events; closes after a terminal event |
| `GET .../documents/{name}/revisions/diff?from=&to=`, `POST .../revisions/{rev}/rollback` | F18: compare two revisions (stored data); roll back by creating a new revision (`confirm_name`, `Idempotency-Key`) |
| `GET /projects/{pid}/audit` | F18: `kind actor request_id since until`, newest first |
| `GET /organization`, `POST /organization/members`, `PATCH /organization/members/{user_id}` | F18: members and roles (admin and owner change) |
| `GET /diagnostics/environment` | F18: doctor checks, admin and owner only |
| `POST/GET /projects/{pid}/changes`, `GET .../{id}`, `POST .../{id}/approve` (`report_hash`), `POST .../{id}/reject` | F21: change requests and impact reports (C18) |
| `POST .../documents/{name}/import?format=step\|iges`, `POST .../{name}/export` (`STEP\|IGES\|STL`), `GET .../{name}/exports/{id}/download` | F22: geometry-only import, conversion export with round-trip report and limits |
| `POST /bridge/pairings`, `POST /bridge/pair` (public, rate limited), `GET /bridge/devices`, `DELETE /bridge/devices/{id}`, `GET /bridge/sessions`, `WS /bridge/connect` | F19: local CAD bridge (C16); the caller's own devices only |

## Agent graph (F09 + F10)

```
START -> classify_intent -> extract_requirements -> validate_requirements -- missing --> clarify (interrupt) -+
              |                                              |   ^---------------- answers ----------------+
              +-- unsupported / LLM error --> END            +-- complete --> build_cad_ir -> plan -> capability_check -> policy_check
                                                                                  | (any failure goes to report)            |
                                                       auto-approved (C12) --------------------------------+  needs approval
                                                                                                           v        v
                                    +------------------ edit (answers, replan) <---- approval (interrupt: approve | reject | edit)
                                    v                                                      | reject --> report
                         validate_requirements                                             v approve
   execute <-- retry (transient only, 2 per step, 3 per run) -- recover <-- step failed -- execute
   execute --ok--> inspect -> validate_model --fail--> report ; --pass/warn--> artifacts -> report -> END
```

Without `AgentDeps.execution` the graph ends after `validate_requirements` (the F09 behaviour). `execute` refuses to run unless the plan in the state hashes to `approved_plan_hash` (`APPROVAL_REQUIRED`).

State fields (`AgentState`): `request_id` (also the checkpoint thread id) `user_id` `project_id` `conversation_id` `user_request` `attachments` `status` (C9) `intent` `requirements` `extraction_issues` `missing_information` `clarification_round`; F10: `cad_ir` `document_name` `execution_plan` `plan_hash` `policy` `adapter_id` `capabilities` `approval_status` (`pending|approved|auto_approved|rejected|edited`) `approved_plan_hash` `approval_round` `operation_results` (one entry per attempt) `recovery` (`attempts` per step) `retry_count` `step_error` `inspection` `validation_results` `artifacts` `revision` `artifact_notes` `report`; `error` (C1 shape) `audit_context`. Why and rules: ADR D-020, D-021. Runner: `start_request`, `resume_request` (answers), `resume_approval(graph, id, "approve"|"reject"|"edit", answers)`; `AgentResult` carries `approval`, `plan`, `report`, `artifacts`, `revision`.

## Legacy paths and shims

| Old path/import | Replacement | Shim removed when |
|---|---|---|
| `scripts/test_cad_executor.py` | `scripts/smoke_test.py` | renamed in F00; no shim kept (nothing imported it) |
| `backend/app/main.py` as API entry | `backend/app/api.py` is the API; `main.py` is only the CLI | not a shim; documented here so nobody looks in the wrong file |

## Config files

| File | Purpose |
|---|---|
| `pyproject.toml` | ruff rule set and pytest config (`testpaths`, `pythonpath`, markers). No package metadata yet |
| `configs/settings.yaml` | Non-secret app settings, read by `common/config.py` (F01) |
| `requirements.txt` | pinned runtime and test dependencies |
| `requirements-dev.txt` | `-r requirements.txt` plus `ruff==0.17.7` |
| `.gitignore` | ignores `output/`, `logs/`, `.venv/`, generated CAD files |

## Test layout

| Folder | Contents | Marker |
|---|---|---|
| `tests/` (flat, existing) | 18 files: API, services, registries, schemas, document manager, FreeCAD creation tests | `freecad` on 15 tests; the rest are `unit` by `conftest.py` |
| `tests/unit/` | `test_auth_core.py` (6), `test_persistence.py` (17 + 1 `integration`), `test_doctor.py`, `test_contract_c5_names.py`, `test_common_{errors,results,units,ids,logging,config,isolation}.py`, `test_revisions_store.py` (26), `test_cad_ir.py` (31), `test_adapters.py` (23), `test_llm_gateway.py` (29), `test_llm_ollama_live.py` (1, `ollama`) | `unit`, one `freecad` |
| `tests/adapters/` | `test_primitives_freecad.py` (8), `test_modeling_freecad.py` (12), `test_features_freecad.py` (15), `test_revisions_freecad.py` (1), `test_cad_ir_freecad.py` (1), `test_conformance_freecad.py` (13), `test_freecad_adapter_probe.py` (3), `test_conformance_mock.py` (13, no FreeCAD, unmarked) real FreeCAD runs (except the mock file), workspace under `output/test_workspaces/` | `freecad` |
| `tests/agent/` | `test_golden.py`, `test_clarification.py`, `test_golden_ollama.py` (`ollama`), `agent_test_support.py`, `golden/requests.yaml`; F10: `test_execution.py` (18, mock), `test_cli.py` (6), `exec_support.py`, `test_flagship_freecad.py` (2, `freecad`) | `unit`, one `ollama`, 2 `freecad` |
| `tests/api/` | (101 tests at F18; F18: `test_project_screens_api.py` (16)) (81 tests at F16) F14: `test_auth.py` (24), `Api.sign_in/add_member/anonymous`; F12: `test_flow.py` (10), `test_conventions.py` (17), `test_documents.py` (13 + parametrized), `test_openapi.py` (3), `api_support.py` (`settle`, `post_settled`), `conftest.py`; F13: `test_jobs.py` (14), `test_jobs_freecad.py` (1, `freecad`), `jobs_support.py`; 82 tests total | `unit`, one `freecad` |
| `tests/bridge/` | F19: `test_protocol.py` (17), `test_pairing.py` (11), `test_connection.py` (26), `test_bridge_flow.py` (7), `test_hostile_bridge.py` (14), `test_network.py` (26), `test_bridge_freecad.py` (1, `freecad`) | `unit`, one `freecad` |
| `tests/adapters/` (F24) | `test_drawing_freecad.py` (9, `freecad`); unit side `tests/unit/test_drawing_engine.py` (21), `test_drawing_adapters.py` (11) | `freecad` / `unit` |
| `tests/e2e/` | not created yet (web tests live in `apps/web`: Vitest in `src/**/*.test.ts(x)`, Playwright in `e2e/`) | — |

Existing flat tests are to be moved into the CLAUDE.md folders when their feature touches them (AUDIT.md §5 issue 4).

## Fixtures and golden data

| Path | Used by |
|---|---|
| `output/` (git-ignored) | written by FreeCAD tests and the smoke test; `output/logs/` gets one JSON per executor run |
| `tests/conftest.py` | every test (marker handling) |

## Job events (F13, C10)

Table `job_events` (`job_id`, `sequence` from 1 without gaps, `type`, `payload`, `timestamp`), streamed as JSON objects `{"job_id", "sequence", "type", "timestamp", "payload"}`. Job statuses: `queued started approval_required needs_clarification completed failed cancelled` (state machine: `backend/app/jobs/states.py`, ADR D-024).

```json
{"job_id": "job_…", "sequence": 1, "type": "queued", "timestamp": "2026-12-15T10:00:00+00:00", "payload": {"action": "start"}}
{"sequence": 2, "type": "started", "payload": {"worker": "w_1a2b3c4d"}}
{"sequence": 3, "type": "progress", "payload": {"node": "classify_intent", "status": "classified"}}
{"sequence": 9, "type": "progress", "payload": {"phase": "clarification_required", "fields": ["hole_edge_offset"]}}
{"sequence": 20, "type": "approval_required", "payload": {"plan_hash": "…"}}
{"sequence": 21, "type": "progress", "payload": {"phase": "resumed", "worker": "w_1a2b3c4d"}}
{"sequence": 26, "type": "validation_started", "payload": {}}
{"sequence": 30, "type": "completed", "payload": {"request_status": "completed", "validation_status": "pass", "revision_id": "rev_…", "artifact_count": 2}}
{"sequence": 30, "type": "failed", "payload": {"error": {"code": "EXECUTION_TIMEOUT", "message": "…", "retryable": true, "details": {}}}}
{"sequence": 30, "type": "cancelled", "payload": {"reason": "cancelled_by_user"}}
```

## Conversion limits (F22, ADR D-033)

The wording below is the one in `engineering/conversion/limits.py`; the API returns it with every import and export and the UI shows it.

| Format | Direction | Keeps | Loses |
|---|---|---|---|
| STEP | import, export | exact boundary geometry, units (mm) | feature history, sketches, constraints, parameters, names; colors, layers and PMI are not exported |
| IGES | import, export | boundary surfaces; the solid is closed again on re-read only when the faces form one watertight shell | feature history, sketches, parameters, names; a guaranteed solid |
| STL | export only | an approximate triangle mesh (volume within 0.5 % checked) | exact curved surfaces, feature history, units, editability |
| FCStd | import, export (copy) | everything, including feature history | nothing |

An imported STEP or IGES is a **geometry-only document** (`provenance.feature_history: "none"`): no Body, no parameters, `modify_parameter` is refused with `history_free`. Recognition v0 only labels guesses: holes (full cylindrical walls) and simple extrusions, always `recognized_not_original`, `high` only at a fit residual of 0.01 mm or less; stepped bores, slots, countersinks, tapers, steps and free-form surfaces are not recognized and are counted as `unrecognized`.
