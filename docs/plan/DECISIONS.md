# DECISIONS — architecture decision records

A decision is marked "accepted by the owner" only when the owner approved that exact decision in chat (owner rule, 2026-12-23). Anything else says what was approved and what was not.

Append only. To change a decision, add a new ADR that supersedes the old one and mark the old one `Superseded by D-xxx`.

Template:

```
## D-0xx Title
Status: Proposed | Accepted | Superseded by D-0yy
Date: YYYY-MM-DD · Feature: Fxx
Context: why this came up
Decision: what we chose
Consequences: what it costs and what it enables
```

---

## D-001 Evolve the existing repository as a modular monolith
Status: Accepted · Date: baseline · Feature: plan
Context: A working FreeCAD executor, registries, service layer, document manager, API and tests already exist.
Decision: Keep them. Add new packages beside them (`common/`, `cad_ir/`, `cad_adapters/`, `agent_core/`, `llm_gateway/`, `apps/`). Migrate one module at a time with compatibility shims.
Consequences: No big-bang rewrite. Old imports keep working until their replacements are tested.

## D-002 Structured operations only; the model never runs code
Status: Accepted · Date: baseline · Feature: plan
Context: LLM-generated Python or macros cannot be trusted with the host or the CAD session.
Decision: Agents emit schema-validated plans. Only allowlisted registry operations execute.
Consequences: Some requests are unsupported until an operation exists. That is intended.

## D-003 FreeCAD runs in its own runtime behind a JSON file protocol
Status: Accepted · Date: baseline · Feature: F02
Context: FreeCAD bundles its own Python; the app venv is a different interpreter.
Decision: The app never imports FreeCAD. It exchanges `request.json` / `response.json` with a FreeCAD runtime process (CONTRACTS C13).
Consequences: Slower than in-process calls; robust against version mismatch and crashes.

## D-004 Persistence and queue
Status: Accepted; revisited at F13 (in-process queue kept, no Redis/Celery: see D-024) · Date: baseline · Feature: F11, F13
Context: PostgreSQL, Redis and Celery are in the target stack, but a first single-user release may not need all of them.
Decision: SQLAlchemy 2 + Alembic. SQLite for dev and tests, PostgreSQL deployment profile. Jobs sit behind a `JobQueue` interface with an in-process implementation first; Redis/Celery are added only when F13 shows a concrete need.
Consequences: Fewer moving parts early. The interface keeps the later swap cheap.

## D-005 Contracts first
Status: Accepted · Date: baseline · Feature: plan
Decision: `CONTRACTS.md` is the single definition of shared shapes. Draft until F10, then frozen at 1.0. Changes need an ADR.

## D-006 One UI, two shells
Status: Accepted (confirmed at F20, see D-031) · Date: baseline · Feature: F15, F20
Context: Two separate UIs drift apart and double the work. The desktop app must look like the web app.
Decision: Build the Claude-style UI once in React. The PySide6 desktop app hosts it in a web view and adds native capabilities (CAD connection, file dialogs, bridge status).
Consequences: One design system. Desktop needs QtWebEngine packaging. Fallback: pure PySide6 widgets styled from the same tokens.

## D-007 Session discipline
Status: Accepted · Date: baseline · Feature: plan
Decision: One feature per Claude Code session. State lives in `docs/plan/*` and git, never only in chat. `/finish-feature` ends every feature; `/clear` follows.

## D-008 Own brand, Claude-style visual language
Status: Accepted · Date: baseline · Feature: F15
Decision: The look follows `DESIGN_SYSTEM.md`. No Anthropic or Claude name, logo, mark, mascot or proprietary font.

## D-009 Error code naming
Status: Accepted · Date: baseline · Feature: F01
Decision: The list in CONTRACTS C2 is canonical. Older documents used variants (`UNSUPPORTED_ADAPTER_CAPABILITY`, `CAD_APPLICATION_NOT_FOUND`, `AUTHORIZATION_FAILED`); use `CAPABILITY_UNSUPPORTED`, `CAD_NOT_INSTALLED`, `PERMISSION_DENIED`.

## D-010 Operation names: existing registry names win (C5 mapping)
Status: Accepted · Date: 2026-12-14 · Feature: F00
Context: CONTRACTS C5 lists initial operation names. The repository already registers operations under other names for some of them: `add_pad` and `add_pocket` exist as the new-document operations `create_pad` and `create_pocket` plus the document actions `append_pad` and `append_pocket`. The contract requires that existing code names win.
Decision: Record the mapping in CONTRACTS C5 without renaming anything. `create_box`, `create_cylinder`, `create_sphere`, `create_cone`, `create_sketch` keep their names. `add_pad` maps to `create_pad` (new document) and `append_pad` (existing document action); `add_pocket` maps to `create_pocket` and `append_pocket`. `inspect_document` is a document action. The seven remaining contract names (`add_hole`, `create_fillet`, `create_chamfer`, `modify_parameter`, `validate_document`, `save_document`, `export_document`) are not implemented. `tests/unit/test_contract_c5_names.py` locks this mapping and fails when a name is added or removed, so the mapping gets updated in the same change.
Consequences: `add_pad` and `add_pocket` are not a single operation name yet. F03 decides whether the unified name is a new operation or an alias. Until then, callers use the names above.

## D-011 Foundation API naming, HTTP mapping and logging redaction (common/)
Status: Accepted · Date: 2026-12-14 · Feature: F01
Context: CONTRACTS C1–C4 define shapes but not the Python names, HTTP statuses or how logs redact secrets. The `ok` field in C1 blocks a classmethod named `ok`.
Decision:
- Success is built with `ResultEnvelope.ok_result(data)`; failure with `ResultEnvelope.fail(code, message)`. The spec's `ok()` name is not used because it would shadow the `ok` field.
- HTTP statuses (`common/errors.py` `HTTP_STATUS`): 400 INVALID_OPERATION; 401 AUTHENTICATION_REQUIRED; 403 PERMISSION_DENIED; 404 UNKNOWN_OPERATION, ADAPTER_NOT_FOUND, DOCUMENT_NOT_FOUND, NOT_FOUND; 409 APPROVAL_REQUIRED, CONFLICT; 422 INVALID_PARAMETERS, MISSING_REQUIRED_PARAMETER, CLARIFICATION_REQUIRED, PLAN_INVALID, CAD_IR_INVALID, CAPABILITY_UNSUPPORTED, GEOMETRY_VALIDATION_FAILED, VALIDATION_FAILED, IMPORT_FAILED, EXPORT_UNSUPPORTED; 423 DOCUMENT_LOCKED; 429 RATE_LIMITED; 500 CAD_PROCESS_FAILED, EXECUTION_FAILED, EXPORT_FAILED, INTERNAL_ERROR; 502 LLM_OUTPUT_INVALID; 503 CAD_NOT_INSTALLED, CAD_VERSION_UNSUPPORTED, LICENSE_UNAVAILABLE, SESSION_UNAVAILABLE, LLM_UNAVAILABLE; 504 EXECUTION_TIMEOUT.
- Retryable by default only for EXECUTION_TIMEOUT, LLM_UNAVAILABLE, SESSION_UNAVAILABLE, RATE_LIMITED.
- Legacy executor reports convert with `from_legacy_result`. On success `stdout`/`stderr` are dropped from `data`; on failure the message is generic text built from status and exit code, so no paths or raw output reach users.
- Logging: JSON lines; secrets are redacted by key name (password, passwd, token, apikey, secret, authorization; case and separators ignored, substring match) at any depth, applied to `extra={"fields": ...}`. Correlation and operation ids come from `contextvars` via `log_context`.
Consequences: Statuses are a judgement call and can change with a note here; the table is locked by tests that check every code has one. Log redaction matches by key only, not by value, so callers must put secrets under such keys or not log them.

## D-012 PyYAML added for configs/settings.yaml
Status: Accepted · Date: 2026-12-14 · Feature: F01
Context: F01 requires non-secret settings in `configs/settings.yaml`. `pydantic-settings` reads YAML only with PyYAML, which was not installed.
Decision: Pin `PyYAML==6.0.4` in `requirements.txt`. Settings precedence is init > `CADSTUDIO_*` env > YAML > defaults; unknown YAML keys are rejected.
Consequences: One new runtime dependency, pure Python in the app venv. No FreeCAD import.

## D-013 C13 protocol details: request path via environment variable, additive `tolerances`, workspace location
Status: Accepted · Date: 2026-12-14 · Feature: F02
Context: C13 says the app launches the runtime script and reads `response.json`, but not how the runtime learns the request path. Measured on FreeCAD 1.1.4: `freecadcmd` tries to open every trailing command-line argument as a document and logs an error for `request.json`. A Snap-confined FreeCAD cannot read `/tmp`. Validation tolerances (C3) must reach the runtime.
Decision:
- The request path is passed in the environment variable `CADSTUDIO_REQUEST_FILE`, not argv. The command line is just `<freecadcmd> cad_engine/runtime/freecad_runtime.py`.
- `request.json` gains an optional field `tolerances` (`linear_mm`, `volume_relative`). Additive; C13's other fields are unchanged. The runtime has the C3 defaults when it is absent.
- The runtime may also return `GEOMETRY_VALIDATION_FAILED`, `CONFLICT` (document exists, never overwritten) and `UNKNOWN_OPERATION` in `response.json` `error.code`; an unknown code maps to `EXECUTION_FAILED`.
- The workspace must live where FreeCAD can read it (not `/tmp` with Snap). Tests use `output/test_workspaces/`.
- Idempotency records are `<workspace>/idempotency/<operation_id>.json` holding a fingerprint (operation, parameters in mm, document name). Same id and same fingerprint returns the stored result with warning `IDEMPOTENT_REPLAY`; same id with different input is `CONFLICT`.
- The app re-checks the validation report (status and every check must be `pass`, at least one check) and that the saved `.FCStd` exists and is a zip, instead of trusting `ok: true`.
- `ConeParameters` / `CreateConeOperation` now have `strict=True` like the other creation schemas (AUDIT issue 2).
Consequences: Legacy `create_*` operations and `CADExecutor.run_macro` are unchanged except that `run_macro` now returns `log_file` (AUDIT issue 1). New code uses `PrimitiveExecutor`. CONTRACTS C13 updated, version 0.2.

## D-014 Modeling operations: new names, source/target documents, solver reporting, C15 shape
Status: Accepted · Date: 2026-12-14 · Feature: F03
Context: C5 left `add_pad` / `add_pocket` open (D-010). The legacy `create_pad`/`append_pad`/`create_pocket` macros build one rectangle per run and cannot chain features, so they cannot carry real sketches. Rule 7 forbids overwriting a source document; F05 (revisions) is not built yet.
Decision:
- `create_sketch`, `add_pad`, `add_pocket` and `inspect_document` are new operations on the C13 protocol (schemas in `cad_engine/schemas/sketch.py`, handlers in `freecad_runtime.py`, run by `PrimitiveExecutor`). The legacy names and macros are untouched; `add_pad`/`add_pocket` are the unified names and do not alias the legacy ones.
- All features live in one PartDesign Body named `Body`. A feature id is the FreeCAD object `Name` (snake_case, max 64) and is the stable handle for upstream links.
- `request.json` gains optional `source_document_path`. A modeling run opens the source (never saved) and writes a NEW document; an existing target is `CONFLICT`. `create_sketch` may omit the source and start a new part. `inspect_document` is read-only and writes nothing. F05 replaces this stop-gap with real staging and revisions.
- Lengths are C3 quantities on input; the runtime receives millimetres and degrees. Sketch references are `{geometry, part}` with parts `start end center edge` (line/arc/circle) and `sw se ne nw bottom right top left` (rectangle). A rectangle expands to 4 lines with built-in coincident/horizontal/vertical constraints.
- Solver status comes from FreeCAD (`solve()`, `DoF`, `ConflictingConstraints`, `RedundantConstraints`, `MalformedConstraints`; FreeCAD indices are 1-based and are mapped back to `constraints[n]`). `fully_constrained` is true only when the solver succeeds and `DoF == 0`. Conflicting, redundant or malformed constraints fail with `VALIDATION_FAILED` and the solver detail in `error.details.solver`. An under-constrained sketch succeeds with warning `SKETCH_UNDER_CONSTRAINED`.
- Pad/pocket are checked against an independent expectation: profile area x length from the sketch face. Pad: added volume equals it (first feature) or is in (0, it]. Pocket: removed volume in (0, it] (any positive for through-all). Solid count must be 1. Failures are `GEOMETRY_VALIDATION_FAILED`.
- A pad with `through_all` is rejected (no meaningful FreeCAD meaning); a pocket accepts it. Pocket needs an existing solid (`INVALID_OPERATION` otherwise).
Consequences: C13 gains `source_document_path` (version 0.3); C14 gains check ids; C15 is finalized (see CONTRACTS). `inspect_document` here is the new typed model; the legacy `DocumentManager.inspect_document` keeps its own shape until F07 wraps it. Every modeling step writes a new `.FCStd` until F05.


## D-015 Holes, fillets, chamfers and parameter modification
Status: Accepted · Date: 2026-12-14 · Feature: F04
Context: C5 names `add_hole`, `create_fillet`, `create_chamfer`, `modify_parameter` were unimplemented. Edge and face names (`Edge7`) change when a model changes, so they cannot be a public handle (rule 5, F04 spec).
Decision:
- All four are C13 protocol operations (schemas `cad_engine/schemas/features.py`, handlers in `freecad_runtime.py`, run by `PrimitiveExecutor`). They read a source document and write a new one, like F03.
- A hole is a named sketch `<id>_sketch` of circles plus a pocket `<id>` (not `PartDesign::Hole`), so every value has a stable name: constraints `diameter` (others equal to it), `x<i>`, `y<i>` (offsets from the plane origin). Hole `feature_id` is limited to 56 characters.
- Hole positions are required, explicit 2D coordinates in the placement plane's frame from its origin. Placement is `face: top|bottom` (planar +Z / -Z face at the part's extreme, resolved to the XY plane at that height; bottom cuts upward) or `plane` + `plane_offset`. A `pattern` (rectangular grid) is accepted as input sugar and expanded to explicit positions in the schema; it is never stored or sent on. Overlapping holes are rejected.
- `EdgeSelector` kinds and semantics are documented in CONTRACTS C5. Edge names exist only inside the runtime; the selector is resolved there and the count is checked. Cylinder seam edges are excluded from `parallel_to_axis` (found when a hole made the selector match 8 edges, not 4).
- `modify_parameter` addresses `feature_id` + `parameter`: sketch -> dimensional constraint name; pad/pocket -> `length` or a profile-sketch constraint name (hole: `diameter`, `x0`...); fillet `radius`; chamfer `size`. It reports `edited_feature`, `affected_features` (edited object plus everything downstream, body order) and `changed_features` (shape fingerprint differs).
- Holes are validated by measuring the saved result (`_measure_holes`), not by trusting the request. Also exposed as `body.holes` in `inspect_document`.
- Missing coordinates map to `MISSING_REQUIRED_PARAMETER` through the existing pydantic `missing` rule; a selector mismatch is `INVALID_OPERATION`.
Consequences: CONTRACTS 0.4 (C5 mapping and EdgeSelector, C14 ids, C15 additive fields). A hole sketch sits on a fixed plane offset, so it does not follow later changes of the part's height; `modify_parameter` warns `SKETCH_PLANE_NOT_FOLLOWING` (see open issues).

## D-016 Revision store: layout, manifest, promote rules, error mapping
Status: Accepted · Date: 2026-12-14 · Feature: F05
Context: Rule 7 forbids overwriting a source document; F03/F04 wrote a new file per step as a stop-gap. F05 needs staging, validated promotion and append-only history with no database (F11 comes later).
Decision:
- New package `storage/revisions/` (`models.py`, `paths.py`, `lock.py`, `store.py`); no vendor CAD imports, no new dependency. `RevisionStore` is a `Protocol`; `FilesystemRevisionStore` implements it. Methods raise `CADError`; callers convert with `ResultEnvelope.from_error`.
- Layout `<workspace>/<project>/<document>/{manifest.json, revisions/rNNNN.FCStd, revisions/rNNNN.validation.json, staging/<stg_id>/documents/working.FCStd + staging.json, .lock}`. Project/document names match `[A-Za-z0-9][A-Za-z0-9_-]{0,79}`; every resolved path (symlinks followed) must stay inside the workspace, else `INVALID_PARAMETERS`.
- The staging working copy lives at `<staging>/documents/working.FCStd` so `PrimitiveExecutor(workspace_root=<staging dir>)` runs operations on it unchanged (`source_document="working"`, new `document_name`), then `advance_staging` moves the produced file over the working copy. No executor change.
- The manifest is the commit point and is replaced atomically (temp file, fsync, `os.replace`). A revision file without a manifest entry is an orphan from a crashed promote: ignored, and replaced by the next promote. Revision files are never rewritten.
- `promote` is the only way to create a revision from staging. It needs a C14 report with status `pass` or `warn`; otherwise a non-empty `override_reason` (recorded) or `VALIDATION_FAILED`. It refuses an unchanged copy (`INVALID_OPERATION`) and a staging whose base is no longer the head (`CONFLICT`; no merging).
- `rollback_to` appends a `rollback` revision with the old content, parent = current head. `init_document` on an existing document is `CONFLICT` unless `overwrite=True`, which appends an `overwrite` revision. `discard` of a modified working copy is `CONFLICT` unless `force=True` (explicit handling of unsaved changes).
- Checksum mismatch and missing revision file use `INTERNAL_ERROR` with `details.reason` = `CHECKSUM_MISMATCH` / `REVISION_FILE_MISSING`, because C2 has no integrity code and C2 is frozen without an ADR.
- Lock: `.lock` created with `O_EXCL`, holds pid/host/token/time. Stale when older than 600 s, or when the owner pid is dead on the same host (POSIX). Contention is `DOCUMENT_LOCKED`.
Consequences: No CONTRACTS shape change; manifest format recorded in CODEMAP. On Windows only the age rule detects stale locks (no safe pid probe); unverified there.


## D-017 CAD-IR v0.1: models, derived status, extensions, translation rules
Status: Accepted · Date: 2026-12-14 · Feature: F06
Context: C6 gave an example, not rules. F06 needed exact semantics for references, units, unknown fields and translation.
Decision:
- Package `cad_ir/` (`models/`, `feature_graph/`, `serialization/`, `translators/`). It imports no CAD library or adapter; the translator imports only the pure-pydantic `cad_engine.schemas` to validate its output against the registered parameter models.
- Ids are lower-case `^[a-z][a-z0-9_]{0,55}$` and unique across parameters, features, coordinate systems, constraints and expectations, so an id can be a CAD handle and a sketch constraint name unchanged.
- A feature parameter is a literal (`{"value","unit"}`, bool, string, object, list) or a reference `{"ref": "<parameter id>"}`. `null` (or a null inside) means unknown. Unknown parameter keys for a known feature type are rejected; each type's keys are in `cad_ir/models/feature_types.py`.
- Units: `Parameter`, `tolerance` and expectations are converted to canonical units (mm, deg; `count`, `mm2`, `mm3`, `kg` as-is) at validation, so JSON round trips are stable. A parameter with null value cannot be `confirmed`. Bare numbers in feature length fields are rejected at translation (`CAD_IR_INVALID`).
- `Feature.status` and `blocked_by` are derived on load: `ready` / `blocked_missing_parameters` are recomputed (a null required field, an empty `one_of` group, or a reference to a null parameter blocks); an unknown type becomes `unsupported`; `executed` / `failed` are kept. `blocked_by` entries are `field:<name>` or `param:<id>`.
- Unknown fields: rejected, except fields named `x_*`, which are preserved (and in `metadata`). A misspelled critical field is never dropped silently.
- Positions: a feature with `positions`, `origin` or `center` (and every `hole_pattern`) needs `coordinate_system` naming an existing system. `inputs` must also be in `depends_on`.
- Translation (`build_report` never raises for status; `translate_to_operations` raises `CAPABILITY_UNSUPPORTED` for unsupported, else `CLARIFICATION_REQUIRED` for blocked). Operations are a linear chain in topological order. Unsupported contexts: a primitive (box/cylinder) mixed with sketch/solid features or a second primitive; the first solid feature not an `extrude`; a solid feature that does not depend on the previous solid feature (no branching history); `extrude`/`pocket` without exactly one sketch input. Sketch dimensions are named by parameter id (else `<feature>_<key>`); a repeated parameter becomes an `equal` constraint. A sketch positioned away from (0,0) is `limited` (pinned by `fix`, not parametric).
- `constraints` and `validation_expectations` are stored but not translated; they are listed in `TranslationReport.ignored`.
Consequences: CONTRACTS 0.5 (C6 details). JSON Schema is generated by `python -m cad_ir.serialization.schema` into `schemas/cad_ir_0.1.json`; a unit test fails if it is stale.

## D-018 Adapter layer: what the FreeCAD adapter wraps, routing, mock, probe
Status: Accepted · Date: 2026-12-14 · Feature: F07
Context: F07 said the FreeCAD adapter "wraps the existing `CADService`". `CADService` only reaches the legacy macro path: dict results, raises `CADServiceError`, no C13 operations (sketch, pad, hole, fillet, ...), no source/target documents. The C7 contract needs C1 envelopes and every registered operation.
Decision:
- `FreeCADAdapter` wraps `PrimitiveExecutor` (the C13 path that already returns envelopes and runs all 12 protocol operations). `CADService` and the legacy registries are untouched and keep their tests; they are not routed through the adapter. Migrating them is out of scope.
- Documents are addressed by bare name (`DocumentRef(name="plate")`) under `<workspace>/documents/`, as `PrimitiveExecutor` already does. Revision-store integration stays with F10.
- Capabilities come from a read-only runtime operation `probe_runtime` (the runtime process imports `Part Sketcher PartDesign TechDraw Assembly` and reports FreeCAD's version). It is not in `SUPPORTED_OPERATIONS`, so `execute()` refuses it. Cached at `connect`; `disconnect` clears it. Levels: primitives need Part; sketch/pad/pocket/hole/fillet/chamfer/modify/inspect need Sketcher + PartDesign; `validate_document` is `translated` (runs inspect); `export_document` is `limited` (FCStd copy only, STEP/IGES is F22); `save_document` is `unsupported` (every operation saves its own new document).
- `inspect_document` only reads documents that hold a PartDesign Body (F03). A primitive-only document returns `NOT_FOUND`. Conformance therefore inspects sketch-based documents.
- Routing (`select_adapter`): `selected` / `ask` / `rejected`. If the requested CAD lacks an operation, other adapters that cover everything are listed as `alternatives` and the decision is `ask`; routing never switches CAD or swaps an operation. Adapters with `simulated=True` (the mock) are never proposed as alternatives.
- `MockAdapter` validates parameters with the same pure schemas, supports idempotent operation ids, and injects failures/timeouts (`inject_failure`, `inject_timeout`, `clear_injections`).
- Conformance suite lives in `tests/adapters/conformance.py` as a base class; a skip is allowed only through `require_operation`/`require_format`, which cite the capability the adapter reported.
Consequences: CONTRACTS 0.6 (C7, C8 details, C13 `probe_runtime`).


## D-019 LLM gateway: provider interface, privacy gate, retries, repair
Status: Accepted · Date: 2026-12-14 · Feature: F08
Context: Every model call must go through one interface that is testable without a model, bounded, and private by default.
Decision:
- `LLMProvider` (protocol) does one call: `chat(messages, json_schema=, temperature=, timeout_seconds=) -> ChatResult`, plus `info` (`ModelInfo`: provider_id, model_id, context_size, is_local). Providers raise `CADError(LLM_UNAVAILABLE)`; `retryable=True` marks transient failures (connection, timeout, HTTP 429/5xx). Everything else (HTTP 4xx, unreadable body, not configured) is non-retryable.
- `LLMGateway` owns policy, in order: privacy gate (non-local provider and no `allow_external_data_transfer` -> `PERMISSION_DENIED`, provider never called), bounded retries (`RetryPolicy`, exponential backoff, only retryable errors), structured output (schema sent, Pydantic validation, exactly one repair call, then `LLM_OUTPUT_INVALID`, `retryable=false`). Both entry points return C1 envelopes and do not raise. `FakeProviderExhausted` (an `AssertionError`) is deliberately not caught.
- The repair prompt lists field paths and messages only, never the offending values.
- `OllamaProvider.info.is_local` is derived from the base URL host (loopback only), not from config, so a remote Ollama is treated as external.
- Content logging is off by default. When on, prompts/responses are logged through `redact()` plus a token scrub (`sk-...`, `Bearer ...`). Log fields go in `extra={"fields": ...}` (what `JsonFormatter` emits).
- Config: `configs/model_providers.yaml` (`ProvidersConfig`, extra keys forbidden, so a literal `api_key` is rejected). Cloud providers name an env var (`api_key_env`). `CADSTUDIO_LLM_PROVIDER` overrides `default_provider`.
- `AnthropicProvider`/`OpenAIProvider` are stubs: not configured or not implemented, never a network call. HTTP uses `httpx` (already pinned); tests inject `httpx.MockTransport`.
Consequences: CONTRACTS 0.7 (C2 detail). No new dependency.

## D-020 Agent requirements: provenance by verified source, code-owned rules, durable pause
Status: Accepted · Date: 2026-12-15 · Feature: F09
Context: The agent must extract requirements from free text without ever inventing a value, and must be able to pause for answers across a restart.
Decision:
- Package `agent_core/` (`graph/`, `requirements/`, `prompts/`). It imports no CAD library or adapter. LangGraph 1.3.3 and `langgraph-checkpoint-sqlite` 3.2.0 are added now (F09 is the feature that needs them); transitive pins are in `requirements.txt`.
- The model proposes `(field, value, unit, source_span)` where value and unit are exactly as written. Code keeps a value only if: the field belongs to the intent; the span occurs verbatim (whitespace/case ignored) in the request or one attachment; for numbers, the stated number occurs inside the span (digits or the words one..twelve), so "equally spaced from the edges" can never become 10; lengths have an accepted unit (C3). Two different values for one field are a conflict and are asked, not picked. Values converted by the model (e.g. 5 in written as 127) fail the span check and are asked.
- Provenance: `user` for the request and clarification answers; `extracted` for attachments (C6 `source`). Each requirement stores `source` (`request | answer | attachment:<name>`) and the span.
- Completeness rules are data in `requirements/fields.py` (`INTENTS`): required fields plus groups with alternatives (hole layout = explicit positions, or X and Y offsets, or one edge offset), and a reference (edges/center/corner) is always required. Cross-field check: number of positions must equal hole count. No defaults exist anywhere.
- Intents: `create_mounting_plate`, `create_box`, `create_cylinder`, `modify_parameter`, `inspect_document`, `unsupported`. An unknown intent string, or confidence below 0.5, becomes `unsupported` and ends with error `CAPABILITY_UNSUPPORTED` (status `failed`; C9 has no "unsupported" state).
- Untrusted content: the intent step never sees attachments. The extraction step sees them only inside `<untrusted_data>` blocks (delimiter tags in the text are neutralised, labels sanitised) and the system prompt labels them data. Fields outside the intent are dropped, so injected text cannot add output.
- Clarification: `clarify` uses LangGraph `interrupt` with one batch of code-generated questions (no LLM). Resume value is `{"answers": {field: text}}` or `{"cancel": true}`. Answers are parsed by code (length with unit, count, enum, short text, positions); unreadable answers are asked again with the reason. At most 3 rounds, then `CLARIFICATION_REQUIRED`. State holds plain JSON dicts only, so the SQLite checkpointer restores a pause in a new process.
- Prompts are files `agent_core/prompts/<name>.v<N>.md`; the highest version loads; released versions are never edited. `audit_context` records prompt refs, model id and token counts, never text.
Consequences: No contract change (C3, C6, C9 used as written). The state declares F10's fields (`cad_ir`, `execution_plan`, ...) but F09 never sets them.


## D-021 Agent execution: deterministic IR, hash-bound approval, bounded recovery, STEP, contracts 1.0
Status: Accepted · Date: 2026-12-15 · Feature: F10
Context: F10 closes the loop from verified requirements to a saved revision. Several spec phrases needed a concrete rule.
Decision:
- **IR is built by code, not proposed by the model.** The F10 spec says "LLM proposes; F06 validates". After F09 every value already has a verified source, so a model step could only add risk (an invented offset). `agent_core/planning/ir_builder.py` maps requirements to CAD-IR by arithmetic only (hole centres from an edge offset; radius from a diameter, marked `derived`). A layout that needs a guess (edge offset with a hole count other than 4, edge offset measured from the plate centre, holes that overlap or leave the plate) raises `INVALID_PARAMETERS`. Explicit positions with reference `plate_edges` or `plate_corner` are measured from the lower-left corner; `plate_center` shifts them by half the plate. The model is used only for intent and extraction (F09). Executable intents: `create_mounting_plate`, `create_box`, `create_cylinder`; others fail with `CAPABILITY_UNSUPPORTED`.
- **Approval is bound to a plan hash.** `ExecutionPlan` carries pre-assigned `operation_id`s; `plan_hash` is the SHA-256 of its canonical JSON. `approval` records `approved_plan_hash`; `execute` recomputes the hash from the plan in the state and refuses with `APPROVAL_REQUIRED` unless it equals the approved one, so a bypassed node, forged status or edited plan cannot run. Reply `approve` runs; `edit` applies answers and replans (max 3 rounds); anything else is a rejection. C12: new document = `low`, approval unless the user turned on low-risk auto-run; assumptions or unconfirmed parameters always need approval.
- **New documents are staged in the adapter workspace, promoted by `init_document`.** F05 staging copies an existing revision; a new part has none. The chain runs in the adapter workspace (every step writes a new document, none is modified), and only after validation passes (or warns) is the native file exported and imported as revision 1 (`init_document` now also takes `validation_report`, `adapter_id`, `adapter_version`, `operation_ids`; additive). A name already used in the project gets `_2`, `_3`; an existing document is never touched. Modifying an existing document through staging is not part of F10.
- **Validation is code over measurements.** `validate_model` combines the adapter's re-inspection of the saved document with the plan's expectations (bbox, solid count, hole count, hole diameter, each hole centre, from `body.holes`). A value the adapter cannot measure is `unmeasured` and lowers the status to `warn`; it is never a pass. Primitive-only FreeCAD documents cannot be re-inspected (F07), so the operation's own report is used and the report says so. The mock adapter therefore yields `warn`, and, having no real file, no revision.
- **Recovery** (`agent_core/recovery.py`): invalid/missing parameters, rejected operations and invalid IR are `needs_user_input` and never retried (checked before any `retryable` flag); timeouts, session loss and rate limits are `transient`, retried on the same step with the same `operation_id`, at most 2 retries per step and 3 per run; everything else is permanent. Every attempt and decision is audited.
- **Audit:** `AuditSink` (`record`, `events`) with `InMemoryAuditSink` and `FileAuditSink` (JSON lines, redacted). Events: plan_created, policy_decided, approval_requested, approval_decided, operation_attempt, validation, recovery_decision, artifact, revision_promoted, run_finished. The database sink is F11.
- **STEP export is added to the FreeCAD adapter** (the F10 flagship requires STEP; F07 had deferred it to F22). The runtime operation `export_step` (reachable only through `PrimitiveExecutor.export_step`, not `execute`) writes `<workspace>/exports/<name>.step`, checks the header, re-reads it in FreeCAD and compares the volume. The adapter lists `STEP` only if the Part module exists. This proves the file is readable; F22 still owns IGES, import and a full round-trip comparison.
- **Adapters are loaded by name** in the CLI (`importlib`), so `agent_core` never imports `cad_adapters.freecad` or `cad_adapters.mock` (the isolation test stays green).
- **CONTRACTS frozen at 1.0.** F10 used C5-C9, C12, C14 as written. Additions only: C8/C7 STEP in the FreeCAD report, C13 `export_step`, C14 expectation check ids (`exp_*`, `hole_<k>_center`), C9 reached in full. From 1.0 on, a change needs an ADR and a version bump as before; no shape was broken.
Consequences: No new dependency. M1 (vertical slice) is reached when the flagship passes on MockAdapter and FreeCAD, which the tests show.

## D-022 Persistence: SQLAlchemy models, scope-only repositories, file-first revisions
Status: Accepted · Date: 2026-12-15 · Feature: F11
Context: F11 stores projects, documents, revisions, plans, approvals, operations and audit events with project scoping enforced below the API. CONTRACTS C4 (ids) and C9 (lifecycle) are used as written; no contract changed.
Decision:
- **Layout:** `backend/app/database/` (models, session, migrate), `backend/app/repositories/` (repositories, DB `RevisionStore`, DB `AuditSink`), `migrations/` + `alembic.ini` at the repo root. DB sinks live in `backend/` and implement the protocols of `agent_core.audit` and `storage.revisions`; `agent_core` and `storage` import nothing from `backend`.
- **Scoping:** `Scope(actor, project_id)` is the only input of a `ScopedRepository`. Every read is built by `_select()` (project filter, soft-deleted rows hidden). There is no unscoped `get_by_id`; another project's row is `NOT_FOUND`, not `PERMISSION_DENIED`, so ids do not leak. A write with a different `project_id` is `PERMISSION_DENIED`. `ProjectRepository(session, actor).scope_for(project_id)` is the only constructor that checks organization membership. A test guards that repository code never calls `session.get` on scoped tables.
- **Ids and timestamps:** C4 prefixed string primary keys for addressable resources (`usr_ org_ proj_ doc_ rev_ conv_ plan_ job_ chg_ imp_ aud_`); internal rows (messages, approvals, cad_operations, validation_reports, job_events, memberships) use integer keys. Timestamps are UTC ISO-8601 strings. JSON columns hold plans, reports and event data.
- **Files stay files:** `cad_revisions` stores `storage_key` (relative to the workspace root), `sha256`, `size_bytes`; the validation report is a JSON column. Revision rows are immutable (no update/delete in the repository).
- **Atomic promote:** write the revision file (atomic copy), then add the rows and commit in one transaction; on any failure roll back and delete the file. A crash between the two leaves at most an orphan file, never a row pointing at a missing file; the next promote overwrites it. Reads verify sha256. Staging is still on disk, same layout as F05.
- **Runs:** `DbAuditSink(session_factory, scope)` writes `audit_logs` and projects `plan_created`, `approval_decided`, `operation_attempt`, `validation` into `execution_plans`, `approvals`, `cad_operations`, `validation_reports` in the same transaction. `DbRevisionStore` writes the full report of a saved revision to `validation_reports` too. The graph is unchanged (the nodes already talk to the `AuditSink` and `RevisionStore` protocols).
- **Databases:** SQLite default (`output/cadstudio.sqlite3`, foreign keys on), PostgreSQL by `CADSTUDIO_DATABASE_URL` and a `postgres` profile in `docker-compose.yml` (throwaway local credentials). Dependencies added: SQLAlchemy, Alembic, `psycopg[binary]`. Migrations use batch mode so SQLite can alter tables.
- **Reuse test:** `CADSTUDIO_TEST_DB=1` makes `tests/agent/exec_support.Env` use the DB sinks, so the existing agent tests run against both back ends.
Consequences: The store acts for one fixed `actor` given at construction; real per-request identity arrives with F14. Tables for jobs, change requests and impact reports exist but have only minimal repositories (F13, F21 fill them).

## D-023 API v1: package layout, envelope scope, idempotency storage, raw uploads
Status: Accepted · Date: 2026-12-15 · Feature: F12
Context: F12 exposes the platform under `/api/v1` while the old routes must keep working. CONTRACTS C11 is implemented as written; C11 gets implementation notes only (version 1.1, no shape change).
Decision:
- **Package, not module.** `backend/app/api.py` became the package `backend/app/api/` (`legacy.py` holds the old routes unchanged as an `APIRouter`; `__init__` exports `app`, `create_app`, `cad_service`). `uvicorn backend.app.api:app` and `from backend.app.api import app` still work; the old tests pass untouched (they patch `api.cad_service`, which is the same object).
- **The error envelope applies to `/api/v1` only.** Legacy routes keep `{"detail": ...}`; handlers branch on the path prefix and delegate to FastAPI's defaults otherwise. Envelope: exactly `code`, `message`, `correlation_id`, `retryable`. `details` are never returned (they may hold paths). Validation errors list field names and rules, never submitted values. Unexpected errors are a generic `INTERNAL_ERROR`; the trace goes to the log.
- **Layers.** Routes (`api/v1/*.py`) import only FastAPI, schemas, dependencies and services (a test parses their imports). Services (`backend/app/services/`) check project membership (`ProjectService.scope`) and use the scoped repositories. `backend/app/core/runtime.py` (`ApiRuntime`) holds the session factory, workspace, adapter registry and gateway factory; it is built lazily on the first request so importing the app has no side effects.
- **One local actor.** `get_current_actor` returns `usr_local` (created with `org_local` on first start). F14 replaces that dependency.
- **Requests bind to a project by a table.** New table `agent_requests` (`req_` id = checkpoint thread id, project, conversation, adapter). A request id of another project is `NOT_FOUND`. The graph is rebuilt per call with that project's `DbRevisionStore` and `DbAuditSink`, over one SQLite checkpointer (`<workspace>/checkpoints.sqlite3`), so a pending approval survives a restart. Requests run synchronously inside the HTTP call; F13 moves that to workers.
- **Idempotency.** New table `idempotency_records` (project, scope `request|job`, key, fingerprint of the body, stored response). Same key and body: the stored response, status 200, header `Idempotent-Replay: true`. Same key, other body: `CONFLICT`. Keys are per project. Known gap: two concurrent first calls with one key can both create (the second insert fails and returns the first record, but the second resource exists). Migration `0002`.
- **Uploads without a new dependency.** `python-multipart` is not installed (rule 12), so import takes the raw body (`POST .../documents/{name}/import`, `application/octet-stream`). The size limit (default 50 MiB, `ApiRuntime.max_upload_bytes`) is checked against `Content-Length` and again while streaming; the temp file name is generated (`upl_<uuid>.FCStd`); content must be a zip with `Document.xml`, at most 5000 entries and 500 MiB unpacked; the temp file is always deleted; the store generates the storage key. Oversize returns `INVALID_PARAMETERS` (422, `details.reason=upload_too_large` exists on the exception but, like all details, is not returned): C2 has no 413-style code and a new code needs a contract change; revisit if the UI needs the distinction.
- **Responses never carry server paths.** The request view removes the keys `path`, `file`, `storage_key`, `directory`, `working_path` at any depth; artifacts and revisions are downloaded through authorized routes that verify the file is inside the workspace and that its sha256 matches.
- **Honest limits.** `inspect` of a document returns the stored revision facts and the saved validation report with the checksum re-verified; it does not re-open the file in a CAD adapter (the adapter workspace layout is adapter-private; F22 or F23 can add an import into the adapter). Export supports `FCStd` (a verified copy) only; `STEP`/`IGES` of a stored revision return `EXPORT_UNSUPPORTED`. Jobs are rows with a `queued` event; nothing runs them (F13).
Consequences: New tables and a migration; the OpenAPI file `docs/openapi.json` is generated by `scripts/export_openapi.py` and a test fails when it is stale.

## D-024 Background jobs: in-process queue over the database, WebSocket events, no Celery/Redis
Status: Accepted · Date: 2026-12-15 · Feature: F13 (settles D-004 for now)
Context: F12 ran the agent inside the HTTP call. F13 needs work outside handlers, persisted transitions, cancellation, timeouts and a live C10 event stream. The target is a single-user local product (F20 desktop shell), SQLite by default.
Decision:
- **Queue.** `JobQueue` protocol (`submit`, `cancel`, `recover`, `shutdown`) in `backend/app/jobs/queue.py`; the only implementation is `InProcessJobQueue` (thread pool, 2 workers by default). **Celery and Redis are not added**: no stated requirement needs them (one machine, one user, jobs are minutes long, state is already in `execution_jobs`). Reasons to revisit: several machines, jobs that must survive an API restart *while running*, or more than a few concurrent CAD sessions (F19/F27). A replacement implements the same four methods; `JobStore` (all state) does not change.
- **One job = one agent request.** A job spans clarification and approval pauses. Each *segment* is one command stored on the row (`start`, `clarify`, `decide`, `cancel`); the API handler records the command, flips the job to `queued` and calls `submit`. A worker claims it (compare-and-set `queued -> started`), streams the graph node by node, and ends the segment in a pause or a terminal state. The handler never runs the agent or a CAD process; `GET`s rebuild the graph without connecting an adapter.
- **State machine** (`backend/app/jobs/states.py`): statuses `queued started approval_required needs_clarification completed failed cancelled`; every change plus its C10 event is one transaction (`JobStore.transition`, compare-and-set on the current status). `needs_clarification` is a status only; its event is `progress` with `payload.phase=clarification_required`. A resumed segment emits `progress {phase: resumed}` (no second `started`). A rejected plan ends `completed` with `payload.outcome=rejected`; only a user cancel ends `cancelled`.
- **Cancellation and timeouts are cooperative plus a kill.** `common/cancellation.py`: a `CancelToken` (cancel flag and deadline) installed per segment in a context variable. The runner checks it after every graph node (so `artifacts`, which saves the revision, never runs after a cancel); `SubprocessLauncher` polls it every 0.1 s and kills the whole FreeCAD process tree, and refuses to start a process when the token is already stopped. A job deadline is a timeout (`EXECUTION_TIMEOUT`, job `failed`); a cancel inside a CAD step surfaces as `EXECUTION_FAILED` with `details.reason=cancelled` and the job ends `cancelled`. The per-job limit is `timeout_seconds` (1 s to 24 h, default 900 s) per segment.
- **Crashes.** The runner catches everything and fails the job (`INTERNAL_ERROR`, `details.reason=worker_exception`, event `failed`). After a process restart `recover()` (run when the queue is created) fails jobs left `started` (`worker_lost`) and re-submits jobs left `queued`; paused jobs stay paused (their checkpoint is in SQLite).
- **Events.** WebSocket `/api/v1/ws/jobs/{job_id}?after=<sequence>` (FastAPI/Starlette, no new dependency; `websockets` was already pinned) plus `GET .../events?after=`. The server polls `job_events` (0.2 s) rather than keeping an in-memory bus, so a later separate worker process works unchanged. It sends every event after `after`, stays open through `approval_required`, and closes (1000) after a terminal event. Unknown job or foreign project: one `{"error": ...}` message, close 1008. Server-sent events were the alternative; WebSocket was chosen because the spec lists it first and F16 needs a bidirectional channel later.
- **API changes.** `POST /requests`, `/clarifications`, `/approve`, `/reject`, `/edit` and `POST /jobs` now answer **202** with the request (`id`, `job_id`) instead of the finished state; read the outcome with `GET /requests/{id}` (adds `job_id`, `job_status`) or watch the events. `POST /jobs` takes the body of `POST /requests` (a job is a request run in the background; the stub that took `request_id` is gone). New: `POST /jobs/{id}/cancel`. Migration `0003` adds job columns (`kind command result error timeout_seconds cancel_requested worker_id started_at finished_at`).
Consequences: F12 tests changed to wait for the job (`Api.settle`). SQLite writers are serialized by its lock (busy timeout 5 s); event sequence numbers are retried on a collision. The process restart does not resume a *running* segment; the user starts the request again. Idempotent creation is unchanged (F12 note about concurrent first calls stands).

## D-025 Authentication and authorization: argon2id, JWT access + rotating refresh tokens, role table, local mode
Status: Accepted · Date: 2026-12-15 · Feature: F14 (milestone M2)
Context: F12/F13 ran every call as the fixed actor `usr_local`. F14 needs real accounts and server-side authorization with vetted libraries and no custom crypto. New dependencies (allowed by the F14 spec): `argon2-cffi` (+ `argon2-cffi-bindings`, `cffi`, `pycparser`) and `PyJWT`.
Decision:
- **Passwords:** argon2id through `argon2-cffi` defaults (`backend/app/auth/passwords.py`), 10-256 characters, rehash on login when parameters change. A login for an unknown email verifies against a dummy hash and returns the same message as a wrong password.
- **Tokens:** access token = JWT HS256 (PyJWT), 15 min, claims `sub sid iss typ iat exp`; `alg=none`, other algorithms and a wrong `typ` are refused. It is valid only while its session row (`auth_sessions`) is not revoked or expired, so logout and revocation act at once. Refresh token = 32 random bytes (`secrets`), stored only as SHA-256, **rotated on every use**; presenting an already rotated token revokes the whole session (`refresh_reuse`). Refresh lifetime 30 days. The signing secret is `CADSTUDIO_AUTH_SECRET` or a random 48-byte secret kept in `<workspace>/auth_secret` (mode 0600). HS256 is acceptable because one process both signs and verifies; revisit if a second service must verify.
- **Roles** (`backend/app/auth/permissions.py`, `ROLE_ACTIONS`): `owner`, `admin`, `engineer`, `reviewer`, `viewer`, stored in `memberships.role` (migration 0004 renames `member` to `engineer`). Actions are resource-style (`request.approve`, `document.import`, ...). viewer = reads and downloads; reviewer = viewer + approve/reject; engineer = reviewer + create projects, import, create/clarify/edit requests, cancel jobs; admin and owner = every action (organization administration is later work). A role applies only inside its own organization.
- **Membership first.** `ProjectRepository.scope_for(project_id, action)` is the single gate: non-member -> `NOT_FOUND` (the project looks nonexistent, ids do not leak); member without the action -> `PERMISSION_DENIED`. Every service method names its action (`ProjectService.scope(project_id, Action.X)`); the routes only authenticate (router-level dependency). `ProjectRepository.create` checks the role in the organization.
- **Audit:** table `auth_events` (kind, user, client address, project the denial concerned, small data dict; never a password or token): `register`, `register_rejected`, `login`, `login_failed`, `refresh_reuse`, `refresh_rejected`, `logout`, `permission_denied`, `rate_limited`, `local_mode_refused`. Not part of `audit_logs` because that table is project-scoped and request-scoped. Not tamper-evident (F30).
- **Rate limiting:** in-process sliding window (10 attempts / 60 s by default) per client address and, for login, per email, on register, login and refresh. `RATE_LIMITED`, HTTP 429, `retryable`. Per-process only; a multi-process deployment needs a shared store (F30).
- **Every route is guarded:** `/api/v1` routers are included with the authentication dependency; only `/api/v1/health`, `/health` and register/login/refresh are public. A test enumerates the OpenAPI schema and fails when a route answers an anonymous call with anything but 401/403. WebSocket: bearer header, or `{"token": ...}` as the first message within 5 s; never a URL token (URLs get logged).
- **Local single-user mode:** `CADSTUDIO_AUTH_MODE=local`. No token; only clients whose socket peer address is loopback (`127.0.0.1`, `::1`) are served, as `usr_local`; others get `PERMISSION_DENIED` and an audit event. `X-Forwarded-For` and similar headers are ignored. The local user exists only in this mode. Default mode is `required`. Local mode is unsafe behind a reverse proxy on the same host (every request would look like loopback): do not combine them.
- **Legacy routes** (`/operations`, `/models`, `/documents*`, `/document-actions`) act on one shared output folder with no project scoping, so they are served in local mode only (403 otherwise). Their tests run against a local-mode app. `/health` stays open.
- **Registration** is open by default; `CADSTUDIO_REGISTRATION=closed` disables it. A new user gets a personal organization (owner). Inviting users into an organization has no API yet (tests insert memberships); that and password reset, e-mail verification, MFA and SSO are not built.
Consequences: contract C2 unchanged in shape (`AUTHENTICATION_REQUIRED`, `PERMISSION_DENIED`, `RATE_LIMITED` used as defined); C11 gains implementation notes (1.3). `ApiRuntime` gains `auth_mode`, `auth_settings`, `auth()`. Test helper `Api` now registers and signs in `alice@example.test`; `Api.sign_in`, `Api.add_member`, `Api.anonymous` are the dev/test way to make users.

## D-026 Web app: Vite + React + strict TypeScript, zustand, hand-written primitives, generated API types
Status: Accepted · Date: 2026-12-15 · Feature: F15
Context: F15 starts the web interface (`apps/web`). The plan names Vite, React and TypeScript and says to keep state small and to self-host fonts. Node was not installed; Node 22.24.0 was installed from the official tarball into `~/.local/node` (sha256 checked).
Decision:
- **Stack:** Vite, React 19, `react-router-dom` 7, `zustand` (three small stores: `auth`, `theme`, `layout`). TypeScript pinned to `~5.9`: `openapi-typescript` needs the TypeScript JS API, which TypeScript 7 does not ship. Tests: Vitest + Testing Library (jsdom), Playwright (Chromium) with `@axe-core/playwright`. Fonts: `@fontsource` packages imported from `main.tsx`; nothing loads from a CDN (a Playwright test fails on any request leaving the origin).
- **No UI kit.** The 12 primitives (Button, IconButton, TextArea, Chip, Card, Dialog, Menu, Tooltip, Toast, Tabs, Skeleton, ResizeHandle) are written by hand against the ARIA patterns, use tokens only, and have Vitest tests for focus, keyboard and ARIA. Icons are inline SVG. This avoids a dependency tree for twelve small components and keeps the look exact; revisit if a component needs real complexity (date pickers, comboboxes).
- **API client:** `src/services/api-schema.ts` is generated from `docs/openapi.json` (`npm run gen:api`) and committed; `src/services/api.ts` is a small typed `fetch` wrapper that reads the C11 error body into `ApiError`. Auth response bodies are untyped in OpenAPI (`dict`), so their TypeScript types (`TokenPair`, `Profile`) are written by hand in `api.ts` and checked against the live API.
- **Auth in the browser:** access token in memory; refresh token in `localStorage` (key `cadstudio.refresh`) so a reload keeps the session. One refresh at a time (the server rotates the token and treats reuse as theft); a 401 triggers one refresh and one retry. A failed refresh drops the token and signs out. `localStorage` is readable by any script on the page; an httpOnly cookie would be safer but needs a backend change (F30).
- **Theme:** `html[data-theme]` always holds the resolved `light` or `dark`; `data-theme-mode` holds `light|dark|system`. The choice is stored per user (`cadstudio.theme.<userId>`) and also as a device default (`cadstudio.theme`) used on the sign-in screens.
- **Dev/preview server proxies `/api`** (including WebSocket) to `CADSTUDIO_API_URL` (default `http://127.0.0.1:8000`) because the API has no CORS. No backend change.
- **Composer is visual only.** Send is disabled until F16 passes `onSend`; chips fill the field. No adapter or model chips yet (they need F16 data).
Consequences: contracts unchanged (consumes C11 and the F14 auth routes as written). Screenshot baselines are Chromium on Linux; font rendering can differ on other OSes, so regenerate them on a new platform with `npm run e2e:update` and review the diff.


## D-027 Chat workspace: events for progress, request view for cards, a small backend addition for reload
Status: Accepted · Date: 2026-12-15 · Feature: F16
Context: F16 turns the F13 job events and the F12 request view into a conversation. The events carry no questions, plans or reports; the request view carries no history of steps. A reloaded chat needs the text the user sent.
Decision:
- **Two sources, one reducer** (`apps/web/src/stores/chat.ts`). C10 events draw the tool-step row (one row per run segment; a node is one line). When an event says the user is needed (`progress {phase: clarification_required}`, `approval_required`) or the job ended (`completed`, `failed`), the store fetches the request view and adds the card. A card is added only if the view agrees (`awaiting` is `clarification` or `approval`), so replaying old events never creates a stale card. `lastSequence` rejects any event already applied; events are processed in order through one promise chain.
- **Stream** (`services/job-stream.ts`): WebSocket with the token in the first message; after a drop it reopens at `after=<last sequence>` (backoff 0.5 s steps, max 4 s); after 4 failed reconnects it polls `GET .../events?after=N` every 1.5 s. The stream ends on a terminal event. There is no token streaming in the backend, so assistant text is revealed on the client (`StreamingText`, instant under reduced motion); live progress is the tool-step row.
- **Conversation = one `conversation_id`, many requests.** A chat page is `/c/:conversationId`. History is rebuilt from request views only (user text, plan card with its decision, tool-step row from the report, outcome, validation, error); only the newest request, if its job is still running, is followed live.
- **Approval gate in the browser:** `provenance()` treats source `default` or `confirmed=false` as Assumed; Approve stays disabled until the user ticks a confirmation for each assumed parameter. The server check is unchanged (approval names the plan hash; a mismatch is `APPROVAL_REQUIRED`, and the UI then shows the new plan and marks the old card as replaced). High-risk plans (`policy.explicit_confirmation` or risk `high`) open a dialog that needs the document name typed.
- **Backend additions (no contract shape broken, additive keys only):** `GET /diagnostics` gains `model: {id, is_local}` (the composer chip, so Local/Cloud is not guessed; `null` when no model is configured); `POST /requests` and `POST /jobs` answers gain `conversation_id`; `GET /requests/{id}` gains `conversation_id` and `text`; `GET /requests` items gain `title` and `text`. Needed to reload a conversation and to continue it.
- **E2E backend:** `tests/e2e/web_backend.py` runs the real API on a temporary database with the MockAdapter and a `FakeProvider` that answers the flagship request for every run; Playwright starts it beside the built web app (`apps/web/playwright.config.ts`). Card screenshots use browser-side mocks (`e2e/chat-fixtures.ts`) so every state is reachable.
Consequences: C9, C10, C14 are consumed as written. The attach menu items are present but disabled (drawing and STEP intake belong to F22/F25). Recents come from the request list of the working project (first project, or one created as "My designs"); project choice belongs to F18.

## D-028 Preview mesh: GLB written inside FreeCAD, a separate artifact, three.js in a lazy chunk
Status: Accepted · Date: 2026-12-15 · Feature: F17
Context: The panel must show what was made. The native `.FCStd` stays the source of truth; a display mesh must be a separate, checksummed artifact, produced by the adapter (agent and API code never import FreeCAD).
Decision:
- **Format and frame:** binary glTF 2.0 (`.glb`), one mesh, flat normals, **millimetres and Z up** (stated in `asset.extras`: `units`, `up`). glTF itself says Y up and metres; keeping the CAD frame means vertex values equal the model's bounding box and the viewer sets `camera.up = Z`. The writer is `_glb_bytes` in `cad_engine/runtime/freecad_runtime.py` (FreeCAD's interpreter cannot import repo modules); it is pure Python and is unit tested without FreeCAD (`tests/unit/test_preview_glb.py`).
- **Runtime operation `export_preview`** (read-only, like `export_step`; reachable only through `PrimitiveExecutor.export_preview(source_document, target_name, max_triangles=200000)`): tessellates the Body (or last solid) with linear deflection `max(0.002 x bbox diagonal, 0.01 mm)`, writes `<workspace>/previews/<name>.glb`, never overwrites. **Size guard:** more triangles than `max_triangles` fails with `EXPORT_FAILED` and `details = {reason: "preview_too_large", triangles, limit}`; nothing is written. Data returned: `file`, `size_bytes`, `triangle_count`, `bounds_mm` (from the written vertices) and `bounding_box_mm` (from the CAD shape).
- **Adapter:** the FreeCAD capability report gains `features.preview_mesh` (true with the Part module); `export_document(target_format="GLB")` runs it. The export *format list* is unchanged (GLB is a display copy, not an interchange format), so STEP/IGES work in F22 is not mixed with it. The MockAdapter reports no preview (it builds no geometry); the report then says "No 3D preview: ...".
- **Artifact:** `agent_core/execution/artifacts.py` adds kind `preview_mesh` (`format GLB`, `units mm`, `up_axis Z`, `triangle_count`, `bounds_mm`, `source_artifact_id` = the native revision artifact, `revision_id`) with sha256 and size like the others. A failed preview never fails the run; it adds a limitation note.
- **API:** `GET /projects/{pid}/requests/{rid}/artifacts/{aid}/preview` serves the GLB (`model/gltf-binary`, header `X-Preview-Sha256`); `aid` may be the preview itself or the native file it was made from. Same checks as download: project scope, role action `ARTIFACT_DOWNLOAD`, path inside the workspace, checksum (`INTERNAL_ERROR`/`artifact_integrity` on mismatch). Artifact views gain `preview_url`, `source_artifact_id`, `triangle_count`, `bounds_mm`, `units`, `up_axis`. The report gains `inspection` (`body`, `features` of the final re-inspection, C15) for the feature tree.
- **Web:** `three` (+ `@types/three`) is the only new dependency. The viewer (`features/artifacts/Viewer.tsx`) is loaded with `React.lazy`, so the chat bundle does not contain three.js; assets are bundled, no CDN. The mesh is fetched with the bearer token (`requestBytes`), its SHA-256 is compared with the artifact's when Web Crypto exists, and a mismatch is shown as an error instead of a model. Scene colors are read from the CSS tokens and re-read when the theme changes. Without WebGL the viewer says so; size, features and checks are always text.
- **Panel opens once per finished request** (`stores/artifacts.ts`): the first fetch of a completed view opens it, closing it is respected, history shows the result without popping the panel open. Narrow screens get an "Open preview" row under the conversation (the F15/F16 open item).
- **Downloads** go through `fetch` with the token and a Blob link, because a plain `<a href>` carries no Authorization header.
Consequences: contracts keep their shapes; C8 (`features.preview_mesh`), C11 (preview route, artifact fields), C13 (`export_preview`) gain notes (version 1.4). The web e2e backend adapter writes small real files (a block mesh, a STEP header, a zipped FCStd) so preview, download and history run through the real API; the real mesh is tested with FreeCAD (`tests/agent/test_preview_freecad.py`).

## D-029 Project screens: a small backend slice first, roles only hide controls, rollback not promote
Status: Accepted · Date: 2026-12-15 · Feature: F18
Context: The F18 outline said the screens "consume existing API contracts". They did not: there was no revision diff, rollback, audit read, member management, role in views or environment report.
Decision:
- **Additive backend slice** (no shape broken): `GET .../documents/{name}/revisions/diff?from=&to=`; `POST .../revisions/{rev}/rollback` (body `confirm_name` must equal the document name; new revision of kind `rollback`, history never rewritten; audited as `document.rollback`; `Idempotency-Key` supported, replay answers 200); `GET /projects/{pid}/audit` (filters `kind actor request_id since until`, newest first, cursor `timestamp|id`, data passed through `redact`); `GET /organization`, `POST /organization/members`, `PATCH /organization/members/{user_id}`; `GET /diagnostics/environment` (the `scripts/doctor.py` checks, admin and owner only because it names local paths). Project, document and project-list views gain `role` (the caller's role).
- **Actions** (`permissions.py`): `document.rollback` engineer and up; `audit.read` reviewer and up; `member.read` every role; `member.manage` admin and owner. Viewer and reviewer therefore have no destructive action.
- **Diff compares stored data only** (revision metadata and the validation report saved with each revision), with no CAD call. Parameter values are not stored per revision, so the response says `parameters: "not_recorded"` and the UI says so. Required `from`/`to` are checked after authorization so a non-member still sees `NOT_FOUND`, not `422` (the F14 cross-organization test enforces this).
- **No standalone promote.** Promotion exists only as the approval of a request (F10 staging); there is no staging API. The revision page states this instead of showing a button that would need a new, unspecced route.
- **Members basics:** the organization is the caller's first membership (as for project creation). A person must already have an account; no invites, e-mail or password reset. Only an owner may add or change an owner; the last owner cannot be demoted (`CONFLICT`).
- **Roles hide, the server decides.** `features/workspace/model.ts` `can()` mirrors the permission table to hide controls (absent, not disabled). Direct API calls still return `PERMISSION_DENIED`; tests cover both.
- **Web:** no new dependency. Routes `/dashboard /projects /projects/:pid /projects/:pid/documents/:name /projects/:pid/jobs[/:jobId] /projects/:pid/audit /settings`. The dashboard reads documents and jobs of the five newest projects (client side, `Promise.allSettled`, one failure does not hide the rest). Job list polls every 3 s while a job is active; a job page follows the WebSocket via `followJob`. Sidebar shows the project list and a switcher (`stores/projects.ts`, same `localStorage` key as the chat).
- **E2E:** behaviour tests run on the real API; a test-only `POST /__test/revise` in `tests/e2e/web_backend.py` (outside `/api/v1`, harness only) makes a second revision because the stub adapter cannot repeat a document. Baselines use fixed mocks so dates and ids are stable. Refresh tokens are single use, so each test signs in afresh.
Consequences: CONTRACTS version 1.5 (C11 notes). Open: invites and member removal, per-project sharing, parameter-level diff (needs parameters stored per revision, F21), standalone promote.

## D-030 Local CAD bridge: outbound WSS, device secret plus per-command grants, `RemoteBridgeAdapter`
Status: Accepted · Date: 2026-12-15 · Feature: F19
Context: The hosted backend must drive CAD on the user's workstation without any inbound port on that machine. No new dependency (`websockets` and `httpx` were already pinned).
Decision:
- **Direction and shape.** The bridge (`cad_bridge/`) dials `WS /api/v1/bridge/connect`. The server side is `backend/app/bridge/` (`BridgeService` = database rules, `BridgeHub` = live sockets, `RemoteBridgeAdapter` = a C7 adapter). `adapter_id` `bridge` or `bridge:<device id>` is resolved per user in `build_request_graph`; it is never registered or cached in the shared adapter registry. The shared frame models and grant code live in `common/bridge_protocol.py` so that neither side imports the other (an isolation test enforces it).
- **Credentials.** Pairing code: 8 characters from a 31-letter alphabet, 10 minutes, single use (claimed with a compare-and-set `UPDATE`), SHA-256 only, max 5 open per user. Device secret `cbs_...` (32 random bytes): 30 days, SHA-256 only, **reusable for every reconnect** until expiry or revocation; shown once. Per-session grant key (32 random bytes) is sent in `welcome` over TLS. Per-command grant: HMAC-SHA256 over `{session_id, user_id, project_id, command, documents, nonce, exp}`, valid 120 s, nonce single use; the bridge verifies it and refuses a body naming any document the grant does not list. Documents live in one folder per project on the bridge.
- **Files.** `export_document` streams the file (256 KiB chunks, sha256 and size declared up front, 50 MiB cap) before its `result`. The hub verifies and writes it under `<workspace>/bridge_cache/<session>/`; `data.file` is set only by the hub. A remote result's own `file` key is always dropped (see T7). The bridge also removes path-like keys from every result.
- **Revocation.** `DELETE /bridge/devices/{id}` marks the row, closes a live socket with 4401 and fails in-flight commands with `SESSION_UNAVAILABLE`. A separate check every heartbeat interval (10 s) re-reads the row, so a revocation made by another process also takes effect; a bridge silent for 3 intervals is dropped.
- **Unauthenticated sockets.** First frame must be a valid `hello` of at most 4 KiB within 5 s; at most 20 such sockets at once and 3 per client address; failures are audited and the connect attempts are rate limited.
- **Audit.** `auth_events` kinds `bridge_pairing_created bridge_paired bridge_pair_failed bridge_connected bridge_connect_failed bridge_disconnected bridge_revoked bridge_message_rejected bridge_grant_denied` (type name truncated to 40 characters and a reason; never content, code, secret or grant). `common/logging.py` redacts keys containing `grant` and `pairing`.
- **Transport.** The bridge refuses `ws://`/`http://` to any non-loopback host and URLs with credentials. No listener by default; the optional `--status-port` binds `127.0.0.1` only (there is no host option), needs a bearer token, and checks `Host` and `Origin`.
Security review (threat -> control -> test, all in `tests/bridge/`):
- T1 stolen pairing code -> 10 min, single use, hashed, rate limited, generic failure text -> `test_pairing.py`.
- T2 stolen device secret -> hashed at rest, owner-only file (0600, refused if lax), 30 days, revoke closes the socket at once; residual: until revoked the thief acts as that user's bridge (cannot reach other users' devices) -> `test_connection.py` revoke tests, `test_network.py` credentials.
- T3 replayed or forged grant -> HMAC, session binding, expiry, nonce set -> `test_protocol.py`, `test_bridge_flow.py` executor test.
- T4 malicious server frame -> bridge accepts only the allowlist and validates schemas; commands map to typed adapter methods, no shell, no path from the server -> `test_protocol.py`, `test_network.py` (no `exec`/`eval`/`shell=True`).
- T5 malicious bridge frame -> allowlist, sizes, 3 strikes, per-id state -> `test_connection.py`.
- T6 malicious file -> declared size and cap before any byte, sequence check, base64 strict, hash check, name pattern -> `test_hostile_bridge.py`.
- T7 compromised bridge naming a server path (`data.file=/etc/passwd`) -> hub drops `file` from remote results -> `test_a_result_can_never_name_a_file_on_the_server`.
- T8 DNS rebinding or a web page calling the status port -> loopback bind, token, `Host`/`Origin` check -> `test_network.py`.
- T9 secret leakage in logs and audit -> redaction keys, audit holds no content -> `test_bridge_flow.py` (log and audit scan).
- T10 revoked-but-connected, and slow-loris on the handshake -> heartbeat re-check, hello timeout and caps -> `test_connection.py`.
- T11 another user's device or document -> device ownership check (`NOT_FOUND`/`PERMISSION_DENIED`, audited), per-project folders, document scope in the grant -> `test_bridge_flow.py`.
- Residual risks, recorded as open issues: uvicorn buffers up to `--ws-max-size` before the app sees a frame (run the server with `--ws-max-size 1048576`; the test server does); rate limiters and the unauthenticated-socket counters are per process; the status port token is printed on the console; no mutual TLS.
Consequences: CONTRACTS 1.6 adds C16. `ApiRuntime` gains `bridge()`, `bridge_adapter()`, `is_bridge()`, field `bridge_options`. Migration 0005. Not built: pairing UI (F20), uploading an existing revision to the bridge (F21), installer and auto-start (F31).

## D-031 Desktop shell: QtWebEngine hosts the built web app behind a loopback gateway; a three-call channel
Status: Accepted · Date: 2026-12-15 · Feature: F20 · Confirms D-006
Context: D-006 proposed one React UI in a PySide6 web view. The web app uses relative `/api/v1` URLs and `location.host` for WebSockets and the API has no CORS, so the page must come from the same origin as the API calls. Spike on Linux, PySide6 6.12.1 (QtWebEngine included): a page loads headless and the real web app runs, including the flagship on FreeCAD.
Decision:
- D-006 is **Accepted**. The fallback (pure PySide6 widgets from the tokens) is not built.
- A loopback gateway (Starlette app on uvicorn, thread, `127.0.0.1`) serves `apps/web/dist` and forwards `/api/**` to `server_url` (httpx for HTTP, websockets for WebSocket). The web app is unchanged. Alternatives rejected: a custom `app://` scheme (WebSocket and fetch semantics differ), adding CORS to the API (widens the server for one client), loading the remote server's own page (offline start impossible).
- Fixed preferred port 47800 (setting `gateway_port`) because `localStorage` is per origin. If the port is busy the gateway takes a free one and shows a notice that a different port is a different origin, so the user must sign in again (`PORT_FALLBACK_NOTICE`). Applies to any configured port.
- The channel is C17: `openFileDialog`, `revealInFolder`, `bridgeStatus`. Decisions live in a pure class (`ChannelPolicy`); the Qt object only forwards, and reads the origin from the page at call time.
- The shell only reads status. It never starts the API, the bridge or CAD. The bridge status port token comes from `settings.json` (0600) and is never sent to the page or logged. The page console is never logged.
- The shell shows "local model" or "cloud model" from `GET /diagnostics` when the call works without a token (single-user local mode); otherwise the chat chip carries it after sign-in.
Threats and tests:
- Page script abuse of the channel: allowlist, origin check, strict arguments, size and path rules -> `test_channel_policy.py`, `test_shell_smoke.py` (declared methods equal the allowlist).
- Navigation to or framing of other sites: `NavigationGuard` plus `createWindow` returns none -> `test_navigation.py`.
- Gateway as an open proxy or file server: only `/api/**` to one fixed upstream, static paths resolved inside `dist` -> `test_gateway.py` (traversal, 404 for missing assets, no address in errors, no tokens or bodies in logs).
Consequences: CONTRACTS 1.7 adds C17. New dependency `PySide6==6.12.1` (pinned with its parts in `requirements.txt`). `apps/web` gains the `desktop:file-chosen` listener on the import dialog. Fix found by running the real flagship in the shell: validation checks from a real CAD run can have text or true/false values; `formatCheckValue` crashed on them (blank page); now handled. Not built: installer, auto-update, code signing (F31); pairing screen; Windows run.

## D-032 Parameter change: dry run on a staged copy, hash-protected impact report, approval before any revision
Status: Accepted · Date: 2026-12-15 · Feature: F21
Context: `modify_parameter` existed only as a runtime operation; the agent stopped at `CAPABILITY_UNSUPPORTED` for it (F10). A change to an existing document must show its effect before anything is saved (CLAUDE.md rules 3, 6, 7).
Decision:
- A change is measured by a **dry run**: the head revision is copied into the adapter workspace (`DocumentImporter`, optional protocol, C7 note), the change is run on that copy, both documents are inspected, and an impact report is built. The source document and the base revision are never touched. Approval carries `report_hash`; apply re-runs on a fresh stage and promotes only if the result equals the reviewed report (`reports_agree`). A head that moved makes the request `stale`.
- **A deleted hole is a warning (`HOLE_LOST`), not a failure.** Moving a hole off the plate is a legitimate result of an edit the user may want to see; blocking it would hide it. The user sees it in the report.
- **Not analyzed is stated, never empty.** Five downstream kinds are always listed; assemblies, drawings, exports and cross-document references report `not_analyzed` with a reason until F23/F24/later features register analyzers.
- **Deviation from the F21 spec, decided with the user:** (1) approval needs reviewer and above (`change.decide`), matching plan approval; engineers create (`change.create`). The spec said engineer and above for approval. The self-approval gap is logged for F30. (2) The dry run and apply run **inside** the HTTP request, not as a job: measured about 0.7 s and 1 s on a 14 KB plate on Linux; each CAD call is capped at 30 s (`ApiRuntime.change_call_timeout_seconds`, `common.cancellation.use_call_timeout`). Whether large models need the job system is logged as open (F27+). The spec's `impact_analyzed` job event was therefore not added.
- The agent's approval step is the only gate: the `modify_parameter` plan is `risk: modify`, approval is always required, and the agent job actor is the request creator.
- `IdPrefix.IMPORT` was renamed `IdPrefix.IMPACT = "imp_"`; the prefix string and C4 are unchanged.
Threats and tests:
- Approving a report other than the one reviewed: hash check -> `test_changes.py` (hash mismatch, missing hash).
- Applying onto a head that moved: `stale`/`CONFLICT` -> `test_changes.py`.
- Apply giving a different result than the dry run: `reports_agree` -> `test_change_intelligence.py`, `test_changes.py`.
- Overwriting the user's document: base file hash unchanged after a dry run -> `tests/adapters/test_change_impact_freecad.py`.
- A hung CAD process holding the request: per-call cap -> `test_executor_protocol.py`, `test_changes_freecad.py`.
- Model text selecting what to change: the parameter is resolved by `find_parameter` from the inspection; 0 or more than 1 match asks a question -> `test_change_flow.py`.
Consequences: CONTRACTS 1.8 adds C18 and the `DocumentImporter` note on C7. Migration 0006. New routes (`/changes`). `Rev` views gain `change_request_id`. Verified on SQLite and PostgreSQL 16 (columns, no model/migration drift, downgrade). Not built: assembly, drawing, export and cross-document analyzers; bridge changes; multi-parameter changes; adding or deleting features.

## D-033 Conversion: geometry-only imports, recognition that prefers silence, app-side round-trip verdict
Status: Accepted · Date: 2026-12-15 · Feature: F22
Context: STEP, IGES and STL carry boundary geometry, not feature history. The system had STEP export only (F10) and no geometry import. A recognizer that is silently wrong is worse than one that is unsure (raised by the user before the build).
Decision:
- An import of STEP or IGES is a **history-free document**: one `Part::Feature` named `ImportedShape`, no Body, `doc.Meta` keys `cadstudio_feature_history=none`, source format and sha256. The label travels with the file, so any later inspection says so. IGES re-reads as faces; a solid is made only when they close one watertight shell (`IGES_SOLID_RECOVERED` warning), never by inventing geometry. STL is export only (a mesh cannot become a solid without repair, out of scope).
- **Round-trip verdict is recomputed by the app** (`engineering/conversion/roundtrip.py`) from the adapter's before/after numbers; a runtime that says "pass" over numbers that disagree is overruled (`EXPORT_FAILED`). The file is deleted on any failed check. STL uses a looser volume tolerance (0.5 %) and is labelled `mesh: true, exact: false`.
- **Recognition v0 guards:** confidence is derived from a measured `fit_residual_mm` only (`high` <= 0.01 mm, `low` <= 0.1 mm, above that: not recognized). A hole needs a full 360 degree cylindrical wall; partial arcs, stepped or counterbored bores and walls touching a coaxial cone are not holes (a cone caps confidence at `low`). An extrusion needs exactly two planar end faces and lateral faces parallel to one axis; a plain block is valid along three axes, so it is reported once with `axis_ambiguous` and `low`. Everything not explained is counted in `unrecognized`. Every item is `origin: recognized_not_original`.
- Deviations from what was said before building: (1) a hole drilled at a small angle is reported **with its measured axis** and `axis_aligned: false`, not downgraded (the fit is exact, snapping or downgrading it would misreport); it is not part of an extrusion. (2) Vertical corner rounding is still an extrusion (a profile with arcs); only fillets on the end faces break it. 
- Provenance is stored in the revision's `validation_report` (`provenance`, `recognized`); no schema change. A revision without it reports `feature_history: unknown`, never assumed native.
- Agent: a `modify_parameter` request on a history-free document stops with `CAPABILITY_UNSUPPORTED` (`details.reason=history_free`) and says why; reports add the limitation line. No new intent.
Threats and tests: mislabelled features -> `tests/adapters/test_recognition_freecad.py` (11 negative and positive cases), `tests/unit/test_recognition_confidence.py`; corrupt or empty file creating a document or revision -> `test_geometry_conversion_freecad.py`, `tests/api/test_conversion*.py`; lying runtime -> `test_conversion_helpers.py`, `test_conversion.py` (drift, omitted round trip); path traversal in export ids -> `test_conversion.py`; a FreeCAD script crash on a malformed file -> executor maps a missing response to `IMPORT_FAILED`.
Consequences: CONTRACTS 1.9 (C7 `GeometryImporter`, C8 formats and `feature_recognition`, C13 `export_geometry` and `import_geometry`, C15 `provenance` and `recognized`, C11 import `format` and export routes). Not built: history reconstruction, mesh repair, STL import, assemblies, colors and PMI, import through the bridge, agent import or export intents.


## D-034 Assemblies: a separate CAD-IR 0.2 model, face-selector joints, computed degrees of freedom, a verdict that does not trust the solver
Status: Accepted · Date: 2026-12-15 · Feature: F23
Context: The system built parts only. F23 adds assemblies of existing parts with explicit joints, inspection and an interference check. A spike on FreeCAD 1.1.4 (recorded in `docs/plan/features/F23_assemblies.md`, "Spike result") measured what the Assembly workbench does and does not give.
Decision:
- **A separate model, not a changed one.** CAD-IR 0.2 is `AssemblyIR` (`cad_ir/models/assembly.py`, `document_type: assembly`, `components[]`, `joints[]`); `CADIR` 0.1 and `schemas/cad_ir_0.1.json` are byte-identical to before. `parse_cad_ir` routes on `schema_version`. This deviates from the spec wording "bump the schema version"; it keeps every 0.1 consumer and the committed 0.1 schema untouched (wrap before replacing). A part IR that carries an assembly block, or an assembly claiming `part`, is `CAD_IR_INVALID`. `schemas/cad_ir_0.2.json` is committed and a test checks it is current.
- **Vocabulary (C5):** `create_assembly`, `insert_component`, `place_component`, `add_joint`, `inspect_assembly`, `check_interference`. The last two are read-only. They are a separate tuple `ASSEMBLY_OPERATIONS` (not in `MODELING_OPERATIONS`), because they need the Assembly workbench, not Sketcher and PartDesign. Joint types: `fixed`, `revolute`, `slider`, on planar faces only. No offsets, angles or limits in v1.
- **Geometry by selector, never by name.** A joint connector is a `planar_face` selector (`normal` plus `extreme` min/max along that axis) resolved in the component's own frame; exactly one face must match (`INVALID_OPERATION`, `details.matched`). A missing, blank or malformed selector is rejected before FreeCAD starts (schema) and again in the runtime (`_reference_ok`), because a blank reference slot is silently accepted by FreeCAD as a joint that does nothing. In the IR a null selector is `blocked_missing_parameters` and translation raises `CLARIFICATION_REQUIRED`.
- **Poses are never defaulted.** `place_component` needs position and rotation; a grounded component with no stated pose is blocked in the IR and fails `grounded_placed_<id>` at inspection. A free component is only seeded at the origin and reported `placement_stated: false`.
- **Degrees of freedom are computed, and say so.** FreeCAD exposes no DoF. `engineering/assembly_engine/dof.py`: `6 x free components - rows removed` (fixed 6, revolute 5, slider 5), assuming independent joints. The report always carries `method: "computed"` and an `assumption` text, plus `status` (`fully_constrained`, `under_constrained`, `over_constrained`) and `raw` (negative means redundant or conflicting joints). Both adapters apply this one function; the runtime does not compute it.
- **The solver is not trusted on its own.** The spike showed `solve()` returning 0 for an impossible second fixed joint, with a connector gap of 10 mm. Every write re-measures every joint's connector frames after the solve (`joint_satisfied_<id>`, `joint_axes_<id>`, tolerance 0.01 mm) and a gap is a failed check and a `GEOMETRY_VALIDATION_FAILED` with the report in `details.validation`. A non-zero solver code is its own failed check `solver_ok` with an explicit message ("failure or conflict (code N)"). The runtime and `engineering/assembly_engine/verify.py` hold the same rule; a unit test keeps them equal. In the measured conflict case the solver kept the newest joint and broke the earlier one, so the failed check can name either joint.
- **Interference is a labeled geometric check.** `check_interference` returns raw pair measurements (bounding-box prefilter, then exact `common` volume of the placed solids); the app decides (`interference.py`): a pair interferes when its common volume exceeds `max(volume_floor_mm3 (default 1), volume_relative x smaller volume)`. Touching faces have zero common volume and are not interference. Results carry `geometric_check: true` and the note "Geometric overlap of the placed solids only. Not a clearance, fit, tolerance stack or motion check." Components with no solid are listed in `not_checked`, never as passing.
- **Source parts are read, never changed.** A component is an `App::Link` to the root object of a saved part document in the workspace (Body, or the single solid of a primitive or imported part). The assembly document must be saved before links are added (the runtime opens a saved copy each step, the F03 chain pattern). The part file's sha256 is stored in the link and `inspect_assembly` warns `SOURCE_CHANGED` when it differs. A part whose root object is displaced from its origin, nested assemblies, and documents with several solids are refused (`INVALID_OPERATION`).
- **No recognition labels.** Assembly code never reads `recognized` items or the `extrusion` and `hole` labels (the F22 caution). Geometry comes from the real solid. A test measures the overlap of a rounded-corner extrusion and gets 946 mm3, not the 1000 mm3 a prism assumption gives.
- **Risk (C12), decided with the user:** `inspect_assembly`, `check_interference` read; a plan that starts with `create_assembly` low; any insert, place or joint on an existing assembly high (`engineering/assembly_engine/risk.py`). The planner that applies it is not part of F23.
- **Mock:** `MockAdapter` simulates the same operations from scripted bounding boxes (`cad_adapters/mock/assembly.py`), exact for right-angle rotations, opposed-normal faces only; `solver_code` can be set to exercise the explicit solver-failure report.
- Capability: the six operations are `native` only when the probe reports the Assembly workbench and Part; otherwise `unsupported` with a reason and `CAPABILITY_UNSUPPORTED` before any process starts. `features.assembly_joints` lists the joint types (empty when unsupported).
Deviations from the F23 spec: (1) separate `AssemblyIR` instead of changing `CADIR`; (2) `insert_component` carries no pose, `place_component` does; (3) no `axis_offset_mm` or limits on joints; (4) selectors are planar faces only (no cylinder or edge selectors); (5) the downstream `assemblies` analyzer (spec step 9, optional) was not built because no assembly is stored in a project yet, so there is nothing for it to read.
Threats and tests: a blank or wrong reference -> `test_assembly.py` (schema, runtime guard), `test_assembly_freecad.py` (empty selector, no match); a lying solver -> conflicting-joint tests (FreeCAD and mock), `solver_ok` on non-zero code; a DoF number presented as measured -> `method: computed` asserted in every DoF test; a changed source part -> `SOURCE_CHANGED`; overwriting a part -> file hashes compared before and after; prism assumption on an extrusion -> rounded-corner interference test; assembly operations on a FreeCAD without the workbench -> gating test with an executor that must not be called; guessing a missing pose or joint value -> translator tests.
Consequences: CONTRACTS 1.10 (C5 names, C6 0.2, C8 `assembly_joints`, C12 rule, C13 operations, C14 check ids, C15 assembly model). `docs/CAPABILITY_MATRIX.md` regenerated. No migration, no route, no UI, no agent intent. Verified on FreeCAD 1.1.4 on Linux only.


## D-035 Drawings: TechDraw geometry in the runtime, files written by the app, dimensions re-measured
Status: Accepted (confirmed at F24 close-out) · Date: 2026-12-15 · Feature: F24
Context: F24 generates dimensioned drawings. A spike on FreeCAD 1.1.4 (snap, Linux, `freecadcmd`) measured what TechDraw gives headless (scripts in `output/spike_f24/`, git-ignored).
Spike facts:
- `import TechDraw` works. `DrawPage`, `DrawSVGTemplate` (template path `<App.getResourceDir()>Mod/TechDraw/Templates/Default_Template_A4_Landscape.svg`, ISO and ASME folders beside it) and `DrawViewPart` (`Source`, `Direction`, `XDirection`, `Scale`) recompute headless. `TechDraw.writeDXFPage` works.
- `TechDrawGui` cannot load in a console application: `exportPageAsPdf` and `exportPageAsSvg` do not exist headless. Neither can be used.
- Dimensions work headless: `DrawViewDimension` with `Type` `DistanceX`/`DistanceY`/`Diameter` and `References2D` `[(view, "VertexN")...]` or `[(view, "EdgeN")]` measured 120.0, 80.0 and 6.0 mm on a 120 x 80 x 10 mm plate with 6 mm holes at scale 1; `getRawValue()` gives the number, `isValid()` true. `DrawViewDimension` has no `Measurement` attribute and no usable formatted-string method headless.
- View coordinates are centered on the view's bounding box (plate corners at (-60,-40) and (60,40)). `getVisibleVertexes()` lists vertices (duplicates exist at circle seams), `getVertexByIndex(i)` gives the position that `VertexN` refers to, and `getVisibleEdges()` gives edges. **Vertex Y and edge-geometry Y have opposite signs** (a vertex at y=-30 belongs to a circle whose `Curve.Center` y is +30). Anything that places hole dimensions or draws edges must not mix the two without converting.
- A dimension reference by `Vertex` index is a CAD-internal name. It is used only inside the runtime, chosen by matching measured positions; the operation schema never takes it (C5 rule: geometry by criteria).
Decision:
- The runtime builds views and dimensions with TechDraw, then **the app side writes the files**: SVG from visible edges, dimension values and the sheet frame (`engineering/drawing_engine/svg.py`); PDF from the same drawing model by a small dependency-free writer (`pdf.py`, lines and text, standard fonts). No new package (CLAUDE rule 12).
- **Dimension values are re-measured, not read back from TechDraw alone.** Validation compares the value in the drawing with the same distance measured on the source part's geometry (tolerance C3, 0.01 mm). A dimension that TechDraw reports valid but that disagrees with the model is a failed check.
- The drawing is a new document that links the part by name and sha256; the part document is never modified (rule 7).
- Adapter-only reach (like F23); no agent intent, route or UI.
Close-out decisions and corrections (F24 build):
- **Correction to the spike:** with a second probe (asymmetric plate, scale 0.5) both `getVisibleEdges()` geometry and `getVisibleVertexes()` have **Y pointing down**; the runtime converts both to Y up. Vertex index order is only used to pick extremes, where the sign does not matter.
- A view honours `Scale` only with `ScaleType = "Custom"`; its geometry is then scaled, so the runtime divides by the scale to get unscaled view units. `getRawValue()` of a dimension is the true model value at any scale. Saved views, geometry and dimensions survive reopening.
- **Drawing document:** a new `.FCStd` with a `Part::Feature` named `Source` (a snapshot of the part's shape, so no cross-document link), a `TechDraw::DrawPage` with the best matching template (falls back to the A4 default, warning `TEMPLATE_MISSING`), views `view_<id>`, dimensions `dim_<id>`. Source name, sha256, sheet, standard, scale and the view and dimension records are stored as JSON in `doc.Meta`. The part file is never modified.
- **Position dimensions** (hole center from the lower-left corner of a view) are not TechDraw objects: TechDraw cannot dimension a circle center headless. They exist in the app drawing model and in the exports, measured from the circle geometry; `length` and `diameter` dimensions are real TechDraw objects whose values are read back. Their `source` is `derived`.
- **Export in two stages.** The runtime op `export_drawing` is read-only and returns the drawing model plus the part's own measurements (`source_model`: bounding box and holes). `PrimitiveExecutor._finish_export_drawing` rebuilds the plan from those measurements, runs `drawing_checks`, writes `<workspace>/exports/<name>.<svg|pdf>` (never overwrites: `CONFLICT`), re-reads the file from disk (`export_checks`) and on any failed check deletes the file and answers `GEOMETRY_VALIDATION_FAILED` with the checks. Every dimension of the plan must exist: a missing one fails `dimension_present_<id>`.
- **Three-way dimension check:** drawing value vs part measurement (`dimension_value_<id>`, 0.01 mm), label vs its own drawn points (`dimension_geometry_<id>`), and, when the request gave `expected_mm`, `dimension_expected_<id>` in the runtime. Added check ids beyond the spec list: `dimension_valid_<id>`, `dimension_geometry_<id>`, `dimension_expected_<id>`, `view_<id>_scale_measured` (drawn width divided by model width, relative 1e-3, orthographic views only), `source_linked`, `source_solid_count`.
- **`scale: "auto"`** is accepted by the schema (with a `views` list) and resolved by the adapter before the runtime runs (`auto_scale`: largest ISO 5455 standard scale at which the views and their dimension stacks fit the usable sheet area; `INVALID_PARAMETERS` when none fits). The runtime refuses `auto`. Null or missing sheet, standard, scale or view position is rejected by the schema before any process starts.
- **Layout** is fixed: front at lower left, top above it, right beside the front; the gap between front and top grows by 7 mm for every horizontal dimension stacked under the top view (`x_levels`). Dimension lines stack below (horizontal) or left (vertical) of a view. No chains, tolerances, GD&T, or collision avoidance beyond that.
- **Writers:** `svg.py` (one `<g>` per view and dimension, `data-value-mm` on dimension groups) and `pdf.py` (one page, lines and Helvetica text, no compression, deterministic; a small reader re-checks header, `%%EOF`, `startxref`, page count and the dimension texts). Both draw from `primitives.py`. Title block carries the note "Geometry only. Not a compliance, fit or manufacturability check."
- Reach stays adapter-only (no agent intent, route or UI). Risk (C12): `create_drawing` and `export_drawing` are low/read, nothing edits an existing part. The `drawings` change-impact analyzer is not built (drawings are not stored in projects), so impact reports still say `drawings: not_analyzed`.
- Mock adapter: `cad_adapters/mock/drawing.py` simulates from scripted inspections, runs the same checks, writes no file, marks results `simulated: true`.
Consequences: CONTRACTS 1.11 (C5 four names, C8, C13, C14 ids, C15 drawing data); `docs/CAPABILITY_MATRIX.md` regenerated; fixtures in `tests/fixtures/drawings/`. Verified on FreeCAD 1.1.4 on Linux only; Windows not run.

## D-036 Drawing intake: PDF text first, RapidOCR as optional OCR, no required dependency
Status: Accepted (spike 2026-12-15; confirmed at F25 close-out) · Date: 2026-12-15 · Feature: F25
Context: F25 reads dimensions from a PDF or image drawing. Nothing for this was installed (`.venv` has no OpenCV, NumPy, Pillow, OCR or PDF reader; the system has poppler binaries only, not portable to Windows). The spike used a throwaway venv on Python 3.14 (scratchpad, not the project venv) and the F24 flagship plate PDF (`render_pdf`; 15 dimension texts) and its 200 and 100 dpi rasters (`pdftoppm`).
Spike facts:
- **Wheels on Python 3.14 / Linux x86_64:** installable: `numpy 2.5.5`, `onnxruntime 1.32.0`, `opencv-python-headless 5.1.0.95`, `rapidocr 3.10.1`, `pypdf 7.4.0`, `pdfminer.six 20260107`, `pillow 13.0.0`, `pymupdf 2.2`. **Not installable:** `paddlepaddle` (no matching distribution for cp314), so PaddleOCR is out. `pytesseract` installs but there is no `tesseract` binary on this machine, so it is out as a default.
- **Sizes:** onnxruntime 78 MB, OpenCV 79 MB, NumPy 43 MB, rapidocr 33 MB (its wheel is 27 MB and **contains the three ONNX models**, so no download at run time).
- **PDF text:** `pypdf` returned all 15 dimension texts plus the title block exactly (`Ø6.00`, `120.00`, ...) in 0.0 s, pure Python. `pdfminer.six` also returned them, in a different order, with more output. No OCR needed for vector PDFs.
- **OCR on the raster (RapidOCR, 1.3 s at 200 dpi, 0.7 s at 100 dpi, init under 1 s):** reads titles and plain numbers with confidence 0.96 to 1.0, but makes errors that carry **high confidence**: `Ø6.00` read as `06.00` (0.99 and 0.93, the diameter sign is lost, so 6 mm could pass as a plain length), touching labels merged (`70.000.00`, `10.00.00`), dimension arrowheads read as text (`个`, `V`, `10.00↑`). 100 dpi dropped fewer arrows but lost nothing else in this sample; a single sample, not a benchmark.
Decision:
- **Vector PDF text is the primary path** (`pypdf`, pure Python, tiny). Images and scanned PDFs use **RapidOCR** behind a `TextExtractor` protocol, imported lazily. When OCR or OpenCV is not installed, an image gives `CAPABILITY_UNSUPPORTED` with `details.reason=engine_missing`; the PDF text path keeps working (approved degradation).
- **OCR confidence is not trusted alone.** Every OCR item that is a diameter candidate (a bare number where `Ø` may have been lost, a merged label, a glyph next to a number) is marked `uncertain` and needs confirmation; items from OCR are never `ok` without a plausibility rule (format `^\d+(\.\d+)?$` after cleaning, symbol present, no neighbor merged). Items from vector PDF text keep confidence 1.0 for the text, but role (which number is the length) is still assigned by `assign.py` and can be `uncertain`.
- Optional packages are pinned in `requirements-vision.txt`; `requirements.txt` is unchanged; unit tests that need them use `pytest.importorskip`. `pypdf` is also optional for the same reason (unit tests of the PDF path skip when absent); the F24 `read_pdf` helper stays the dependency-free reader for our own PDFs.
- PaddleOCR, Tesseract and PyMuPDF are not used (no cp314 wheel, no binary, AGPL license respectively).
Consequences: accuracy on the raster path will be reported per path in `docs/plan/reports/F25_accuracy.md`; the known OCR failure types above become test cases. Linux only; Windows not run.
Close-out decisions and corrections (F25 build):
- **Drawing text is read by code before the graph, not by a node.** `read_drawing()` (`engineering/drawing_intake/service.py`) turns the uploaded bytes into a `DrawingInterpretation`; the graph starts with it (`start_request(drawing=...)`, state `drawing_interpretation`). There is no `interpret_drawing` node (the spec had one): untrusted bytes stay out of the checkpoint and no prompt ever contains drawing text. The only graph node is `confirm_drawing`; it sits between `classify_intent` and `extract_requirements`, loops on one `interrupt` of type `drawing_confirmation` and ends only when `DrawingInterpretation.ready`. The LLM still reads the user's request text; confirmed drawing values are merged by code (`merge_drawing_requirements`); a field the request states with another value becomes a `conflict` question quoting both.
- **The gate is in `build_cad_ir`, for every extracted value.** `Requirement.confirmed` (default `False`; user text counts as confirmed) and `needs_confirmation()` in `agent_core/planning/ir_builder.py`: an `extracted` requirement that is not confirmed raises `CLARIFICATION_REQUIRED` with `details.unconfirmed`. This also covers the older F09 path (values the model extracts from attachment text), which used to count as confirmed. Plan parameters carry `confirmed` from it.
- **Every role is critical.** A drawing item that gets a role (`plate_length`, `plate_width`, `plate_thickness`, `hole_diameter`) is `critical` and stays pending until a person accepts, corrects or rejects it, however clean it reads. Reason: a lost diameter sign that comes back as a clean `6.00` cannot be detected from text. Roles come from verified proposals (a vision model or code) or one conservative guess (largest length is the plate length; a single diameter value is the hole diameter); width, thickness and hole positions are never guessed. Two different values for one role make both items conflicts. `hole_count` comes only from a printed `4x` prefix.
- **OCR failure rules (`parse.py`):** OCR confidence below 0.85 is uncertain; a number with a leading zero (`06.00`) is a suspected lost diameter sign with both readings kept as candidates; a number with two decimal points is merged labels (conflict, no value); a trailing glyph is a stray glyph; a lone glyph or any text that is not wholly a dimension, scale or unit note is ignored (counted in `ignored_text_count`). No unit in the text and no unit note on the sheet leaves the value null (`unit_unknown`); nothing is assumed to be mm.
- **Scanned PDFs (`pdf_scan.py`):** only when the text layer gives no dimensions, the page-sized embedded image (long side at least 1000 px, aspect ratio within 20 % of the page) is taken out with `pypdf` and Pillow and read by OCR. Logos, stamps and thumbnails are never used; a text layer with dimensions always wins. Pillow is added to `requirements-vision.txt`.
- **The sheet unit is a person's statement** (`set_sheet_unit`, graph reply `unit`, API `unit`, CLI prompt) when the drawing has none; it refuses to override a unit the drawing states and confirms nothing.
- **Gateway images:** `Message.images` (`ImagePart`: PNG or JPEG bytes, no URLs or paths, never printed); Ollama sends base64; cloud providers refuse (`CAPABILITY_UNSUPPORTED`, `images_unsupported`); the privacy gate applies to images like text; logs keep only the image count. The vision role proposer (`agent_core/drawing_vision.py`, prompt `drawing_roles.v1`) is advice: `assign_roles` drops any proposal for an unknown item, a wrong kind or a field outside the intent. No vision model was available, so only the fake provider and the Ollama transport were exercised.
- **API:** two steps, `POST /projects/{id}/drawings` (raw body, 20 MiB, reads by code, stores the original and the interpretation under `<workspace>/drawings/<project_id>/`, ids use the existing `art_` prefix so C4 is unchanged) then `drawing_id` on the request. Reuses job status `needs_clarification` (progress phase `drawing_confirmation_required`) and the runner action `confirm_drawing`. Cross-project and cross-organization access is `NOT_FOUND`. The public error envelope carries no `details`, so the failure reason of a refused upload is only in its message.
- **Optional packages stay optional:** `requirements.txt` is unchanged; `requirements-vision.txt` pins `numpy`, `opencv-python-headless`, `onnxruntime`, `rapidocr`, `pypdf`, `pillow`. Tests that need them use `pytest.importorskip`; the suite was also run with all six hidden (see PROGRESS).
- **Accuracy:** `scripts/f25_accuracy.py` writes `docs/plan/reports/F25_accuracy.md`; `engineering/drawing_intake/accuracy.py` scores clean correct, silent wrong, flagged recoverable, unit blocked, flagged other and missing. One synthetic drawing (n = 1); the invariant tested is silent wrong = 0 on every path.
- **Not built:** the web card (the API serves the interpretation, the original file and the confirmations route, so it needs no backend change); PDF rasterization; vision for a PDF with a text layer; reading dimension lines; hole position and width and thickness assignment.
Consequences: CONTRACTS 1.12 (C19 new; C6, C9, C10, C11 notes). Verified on Python 3.14 and Linux only; Windows not run.

## D-037 Project knowledge: Chroma and Ollama embeddings as optional extras, rule packs as a closed vocabulary
Status: Accepted · Date: 2026-12-15 · Feature: F26
Spike facts (Python 3.14.4, Linux): `chromadb 1.5.9` and `python-docx 1.2.0` install from wheels and run; a persistent client wrote a collection, was reopened, and answered a filtered cosine query correctly. `nomic-embed-text` through Ollama `/api/embed` returns 768 dimensions, about 0.95 s for a 3-text batch including model load. BGE-M3 is not installed and was not measured.
Decision: pinned extras live in `requirements-knowledge.txt`; nothing is added to `requirements.txt`; every test that needs them uses `importorskip`. The embedder choice, vocabulary and isolation layers follow.
Rule pack parsing (decided in step 3): the YAML loader refuses **aliases** and **duplicate keys on purpose**, not as a side effect. Aliases allow expansion bombs that fit under the 64 KiB cap; duplicate keys would let a later line silently override an earlier rule or limit. Python tags are refused by the safe loader. The check vocabulary is closed (six checks); a pack never contains an expression, a script or a formula.

Embedding choice (decided in step 7, gold set `tests/fixtures/knowledge`, report `docs/plan/reports/F26_retrieval.md`): default embedder is **`nomic-embed-text` through a local Ollama** (`CADSTUDIO_KNOWLEDGE_EMBEDDER=ollama`); `hashing` stays as an offline, dependency-free lexical option. Measured on 10 answerable questions: nomic top 1 8/10, hashing 5/10; both top 3 8/10; all 7 plain questions in the top 3 for both; paraphrases 1/3 for both; median query 13 ms against 0.6 ms. The sample is small and synthetic, so the 8 against 5 is weak evidence, not proof; it agrees with what a semantic model should do. BGE-M3 was not measured (not installed). Reasons for nomic as default: better top-1 ranking (hints show 2 passages), already installed on the development machine, runs on loopback (no external transfer), no new Python dependency. Cost: knowledge upload needs Ollama running (`ollama pull nomic-embed-text`); without it upload answers retryable `LLM_UNAVAILABLE`, and hints are skipped with a note.
Hint floors are per embedder (`hint_floor`): 0.6 for nomic, 0.2 for hashing, 0.0 for unmeasured models. No floor separates useful from wrong passages cleanly (nomic scores 0.50 to 0.83 for found answers and 0.46 to 0.57 for no-answer questions), so hints stay display-only, cited and labelled reference text.
Bug found by the gold set: the first hashing embedder (signed, 512 buckets) let two words that shared a bucket cancel to zero, which erased "anodizing" from a query. Fixed: unsigned damped counts, 1024 buckets, embedder id `hashing-1024-v2` (older indexes rebuild on first search).
Isolation layers (decided in steps 2 and 4): a stored passage is returned only if all four hold: the Chroma collection belongs to the project and embedder (`kn_<project>_<embedder>_<hash>`); the query carries a `project_id` filter; the query carries the `allowed_document_ids` list; the result is post-filtered against active database rows. The database is the authority and the vector index is a cache: a missing or stale index is rebuilt from `<art_id>.chunks.json`. A test uses a store that ignores the allowed list and shows a deleted document still cannot leak.
Parsing (step 2): PDF and DOCX are parsed in a `python -I` child process with a 30 s timeout, resource limits and an output cap (500 pages, 2,000,000 characters); a DOCX zip is checked (2000 members, 50 MiB uncompressed, ratio 100) before any parser starts. Type comes from magic bytes, not the file name or header.
Untrusted retrieval (steps 4 and 6): passages are display data only: quoted with a citation, never generated text, never in a prompt, a requirement value or a parse. A test asserts that no `FakeProvider` call contains knowledge text, and a hostile document test checks that its specific injected value (99 mm) does not reach a plan.
Rule packs (steps 3 and 6): a closed vocabulary of six checks (`min_hole_edge_distance`, `min_hole_spacing`, `hole_diameter_range`, `thickness_range`, `bbox_max`, `hole_count_max`); limits are quantities with units or `factor_of_hole_diameter`; no expression language; no built-in pack carries engineering numbers. Results are labeled configured checks, never compliance. Edge distance is computed only for a rectangular outline (`create_mounting_plate`); otherwise `unmeasured`. A pack whose stored sha256 differs is never evaluated and fails the job closed (`INTERNAL_ERROR`, `reason=integrity`). `warn` gives a saved revision with `validation_status: warn`; `fail` gives `VALIDATION_FAILED` and no revision.
Hints (step 6): hints sit on clarification questions from fixed per-field queries. A failing source gives `hints: []` and a note; it never blocks the question. The note says the passages are the closest by similarity and may not be the most relevant (changed after review: the gold set showed wrong paraphrase hits scoring 0.63 to 0.66, above the 0.6 floor, so wording must not imply confidence).
Gold-set pins (step 7): the tests pin floors at the measured values (hashing: plain 7/7 in the top 3, top 1 at least 5/10, top 3 at least 8/10, paraphrase at least 1/3; nomic: top 1 at least 8/10). The first draft of the spec required every question in the top 3 for hashing; it was revised after measurement and the questions were not tuned.
Consequences: knowledge upload needs a running Ollama by default; ingestion is synchronous inside the request; there is no retention policy or purge job (a deleted document loses its files and index entries, rule pack files stay); no web UI yet.

## D-038 Workflows and batches: data over code, node functions reused, batches need a second person
Status: Accepted · Date: 2026-12-15 · Feature: F27
Decision: a workflow is validated data (`WorkflowDefinition`, schema version "1"): ordered steps over a registry of exactly 10 operations (`create_box create_cylinder create_sphere create_cone create_sketch add_pad add_pocket add_hole create_fillet create_chamfer`), values are literals or `{"param": id[, "scale": n]}`. No expressions, templates, conditionals or loops.
D-1 Substitution replaces a whole number by a reference; a reference is a linear sum `sum(scale * param) + offset` over at most 4 parameters (needed for hole positions such as `length - edge_offset`). Nothing else is computed: no products of parameters, no functions, no strings. Found in step 2: a plate has 10 mm thickness and 10 mm edge offset, so equal numbers cannot be matched to parameters by value; `workflow_from_plan` takes explicit `replacements` (pointer to a number, reference) and accepts the workflow only if instantiating it with the original values reproduces the plan exactly.
D-2 A batch is always `high` risk and runs only after a confirmation by a reviewer, admin or owner (`batch.confirm`); an engineer cannot confirm. Roles are a lattice in which an engineer already holds every reviewer action, so `batch.confirm` is removed from the engineer set on purpose. An admin or owner who created the batch can confirm it (a solo owner must be able to work), and the audit row says `self_confirmed`. This closes the self-approval gap (F21 note) for batches only; plan approval is unchanged.
D-3 Batches are parameter sweeps that create new documents. Batches over existing documents are not built: every registry operation creates or extends a new document, and editing existing ones is a change request (F21).
D-4 Batch items run sequentially in one job (one CAD process at a time).
D-5 "Schedule" is a one-shot deferred start (`run_at`, at most 30 days ahead, checked by a timer thread in the in-process queue). No recurrence, cron or external scheduler (CLAUDE.md rule 12).
Run path: the post-run stages exist only as graph nodes that are plain functions of `(state, deps)`. The workflow runner builds a minimal `AgentState` and calls `make_execute`, `make_inspect`, `make_validate_model`, `make_artifacts`, `make_report` in order, so a workflow run cannot drift from agent behavior. No automatic retry in v1.
Import is untrusted data: size cap, duplicate-key rejection, schema, registry and hash checks. Macro export is a deterministic template output; the app never runs a macro.
Consequences: new tables, migration 0008, `execution_jobs.not_before`, prefixes `wf_` and `bat_` (C4), C21 (contracts 1.14).
Added during the build (steps 3 to 6): the macro embeds the verbatim source text of the `freecad_runtime.py` functions the operations need (found with `ast`, never imported or run by the app) instead of a second template table, so it cannot drift from the geometry code; `workflow_from_plan` takes explicit `replacements` because equal numbers (10 mm thickness, 10 mm edge offset) cannot be matched by value; `UNKNOWN_OPERATION` keeps its frozen HTTP status 404 for a bad workflow step (code and `details.path` say what is wrong); a batch item runs through `drive_workflow` and accepts the confirmed hash of the stored plan as well as the post-capability-check hash (only advisory limitation notes can differ); a workflow job keeps its plan in `command["plan"]` and its approval payload and final report in `result` because it has no graph checkpoint; `validate_params` was extracted from `PrimitiveExecutor._validate` as a module function (same behavior).


## D-039 Onshape adapter: documented shapes only, synthetic fixtures, replay instead of copy
Status: Accepted · Date: 2026-12-15 · Feature: F28
Decision: `cad_adapters/onshape/` is a C7 adapter over Onshape's REST API with no vendor SDK (`httpx` only), request signing per the public "request signature" scheme, credentials only from `ONSHAPE_ACCESS_KEY` and `ONSHAPE_SECRET_KEY` (optional `ONSHAPE_BASE_URL`). No contract changed.
D-1 Only feature JSON shown in the public docs is `native` or `translated`. What the docs do not show (rectangle line entities, `Top` and `Right` plane ids, `REMOVE` extrude, sketch units, mass-properties units, the failed `featureStatus` value) is built from the documented pattern and reported `limited` with that reason. Fillet, chamfer, hole, revolve (sphere, cone), modify and anything reversed, mid-plane or through-all are `unsupported`, fail with `CAPABILITY_UNSUPPORTED` before any request, and are never approximated. This is narrower than the outline spec, which expected hole, fillet and chamfer.
D-2 Fixtures are **synthetic**: `tests/adapters/onshape_fake.py` is a hand-written test server, not a recording (no account on the build machine). A pass proves adapter logic and request building. Live proof is `-m onshape` (`tests/adapters/test_onshape_live.py`), not run in F28.
D-3 No copy endpoint is documented, so an operation on a source creates a new Onshape document and replays the source's steps (kept in `<workspace>/onshape_index.json`, no credentials) then the new step. The source is never modified. Cost: API calls grow with history; the free tier allows 2,500 calls a year.
D-4 `connect` and `health_check` send no request (every call counts against the annual quota); `connect` fails `SESSION_UNAVAILABLE` (not retryable) when credentials are missing. HTTP: 401 and 403 `PERMISSION_DENIED`; 402 (quota) `RATE_LIMITED` not retryable; 429 honors `Retry-After` (two retries, at most 30 s each) then retryable `RATE_LIMITED`; 5xx and network errors retryable `SESSION_UNAVAILABLE`; timeout retryable `EXECUTION_TIMEOUT`; 307 is followed with a fresh signature.
D-5 Bounding box has no documented endpoint: inspection reports `bbox_mm: null` and the check `onshape_bounding_box` is `unmeasured`, so a validation is `warn` at best, never `pass`.
Consequences: `onshape` is in `BUILTIN_ADAPTERS` and in `GET /adapters` (`available` only when credentials exist); capability matrix and `docs/plan/reports/F28_parity.md` generated by script; marker `onshape`.

## D-040 C21 Substitution wording restored after the CONTRACTS.md corruption
Status: Accepted · Date: 2026-12-16 · Feature: F28 (chore)
Decision: no contract shape changes. Commit `d735b92` (F27) inflated `docs/plan/CONTRACTS.md` to 43 MB (a 765-character line inserted between every character, the signature of `str.replace("", x)`). The file was restored from `a94970c` in `d262e57`, which kept the one real F27 edit, the C21 Substitution bullet. That recovered bullet was then checked against `automation_engine/workflows/refs.py`, `check.py`, `build.py` and `models.py`, and three behaviours it had lost were put back: the substituted result is rounded to 9 decimals; step, parameter and expectation ids are unique; a reference stands where a number is, so a quantity keeps its unit. Everything else in the bullet already matched the code. Rule 10 is satisfied by this entry; the C21 tests already cover the behaviour (`tests/unit/test_workflows.py`).
Guards added with it: `scripts/safe_replace.py` (empty or non-unique old text refused) and `scripts/check_growth.py` (pre-commit, 5,000 lines or 1 MiB per file). See PROGRESS.md, Open issues, row "Chore: CONTRACTS.md corruption".

## D-041 F30 security hardening: decisions and what was deliberately left
Status: Accepted · Date: 2026-12-16 · Feature: F30
Decision (no contract shape changed; C3 already said a quantity is a number with a unit):
- **CAD child processes get an allowlisted environment** (`cad_engine/executor/process.py::cad_process_environment`), not a copy of the server's. An allowlist fails safe (a missing variable gives a normal process error); a denylist would miss the next secret. The legacy `CADExecutor` uses it too.
- **Process output is bounded.** `SubprocessLauncher` drains both pipes in reader threads, keeps a 64 KiB tail and stops the process above 64 MiB per stream (`LaunchResult.output_exceeded`, `CAD_PROCESS_FAILED` with `details.reason = "output_limit"`). Chosen over a file redirect (disk could fill) and over a hard memory limit (not portable).
- **Redaction by value** (`common/logging.py::scrub_text`) added to key-name redaction: applied to `redact` string values, the JSON formatter's message and exception, and `sanitize_output`. Known shapes only (L-02).
- **`Quantity.value` must be a JSON number** (no bool, no string). One disclosed behavior change: `POST /changes` with a string `new_value.value` is now `INVALID_PARAMETERS`.
- **Windows reserved device names** are refused as document names (`common/names.py::RESERVED_NAMES`, used by `check_name` and the bridge executor).
- **Image size is read from the PNG or JPEG header before decoding** (`declared_pixels`).
- **Legacy document manager is confined to the output folder** (`_confine`), because `apply_pocket` and `apply_pad` copy and replace the file they are given (rule 7).
- **Bridge project folders** need the `proj_` prefix (or the internal `probe`) and a non-reserved name. Path characters were already refused by `SCOPE_ID_RE`; the first version of this finding overstated that.
- **Method:** a security test is accepted only after a red run against the unfixed behavior (or, where no bug exists, a deliberate break that it catches). Logs are in `docs/plan/security/RELEASE_GATE.md`.
- **Tooling:** `pip-audit` lives in `requirements-security.txt`, not `requirements-dev.txt`, so the application venv is unchanged. The CI file was written and never run (L-15).
- **Left on purpose** (register `docs/plan/security/KNOWN_LIMITATIONS.md`): chromadb advisories with no fix (L-01), legacy `run_macro` output buffered in memory (L-03), self-approval (L-10), per-process rate limits (L-08), no retention (L-12), Windows and every other untested environment (L-14).
Consequences: no contract change. New modules are in CODEMAP.


## D-042 F31 packaging: container image, FreeCAD version gate, web mount, version file
Status: Accepted · Date: 2026-12-16 · Feature: F31
Decision (no contract shape changed; `reasons` and `unsupported` already exist in C8):
- **Container image** (`Dockerfile`, `docker-compose.yml`): `python:3.14-slim` (Debian 13) plus the **Debian `freecad` package**, which runs as its own process (rule 8). The user decided on 2026-12-16 not to pin a FreeCAD build; the build prints the package version into `/etc/freecad-package-version`. Qt is left out of the server image (`PySide6` and `shiboken6` filtered from `requirements.txt`). Non-root user `cadstudio` (uid 10001), data on the named volume `cadstudio_data`. The older single-user code writes to `<code>/output` (hardcoded, F00 issue), so `/app/output` is a plain writable folder that is **not** on the volume.
- **Found by running it, not by reading:** Debian ships FreeCAD **1.0.0**. On it the plate workflow and the bracket pass, but (a) assembly joints are not solved (block B stays at the origin inside block A) while `validate` still reports `pass` and 0 degrees of freedom, and (b) TechDraw views come out with no edges (`add_view` fails its edge check). The capability probe still said `native` for both. All tests before F31 ran on 1.1.4.
- **Version gate** (`cad_adapters/freecad/adapter.py::build_capabilities`, `MIN_ASSEMBLY_DRAWING_VERSION = (1, 1)`): when the probe's version parses and is below 1.1, every assembly and drawing operation is `unsupported` with a reason that names the version, `features.assembly`, `features.drawing` and `assembly_joints` are off. A version that does not parse blocks nothing (existing tests probe with `"x"`). Chosen over "document the gap" because the failure on 1.0.0 is a silent wrong result, which rule 6 forbids; chosen over a pinned 1.1.x AppImage because the user chose the distribution package. The gate is evidence-based for 1.0.0 only; other versions below 1.1 are blocked on that evidence, not individually tested. **The silent `pass` on 1.0.0 is a defect in the F23 validation (the joint gap check did not catch an unsolved joint); the gate hides it, it does not fix it.** Logged in PROGRESS Open issues.
- **Compose**: one always-on service `api` (jobs run in-process, no worker, no Redis), profiles `postgres` and `ollama`. `CADSTUDIO_AUTH_SECRET` is required by interpolation (`${...:?}`), so Compose itself refuses to start without it; the app's own behavior (a random secret kept in the workspace when none is set) is unchanged. The postgres password now comes from `POSTGRES_PASSWORD` in `.env` (the old throwaway literal is gone): the F11 integration test needs `POSTGRES_PASSWORD=cadstudio` in `.env` to reach it. `/diagnostics` needs a login, so the image healthcheck uses `/api/v1/health`.
- **Ollama in Compose**: the provider URL is only configurable in `configs/model_providers.yaml`, so the stack mounts `configs/model_providers.compose.yaml` (same file, `base_url: http://ollama:11434`). The knowledge embedder URL is hardcoded to `localhost:11434` (`knowledge_engine/embeddings/ollama.py`) and the knowledge packages are not in the image, so knowledge search is not available in the container (user docs say so).
- **Web app served by the API** (`backend/app/api/static_web.py`): off unless `CADSTUDIO_WEB_DIST` is set; same rules as the desktop gateway (never answers `/api/**`, no traversal, a missing asset is 404, deep links get `index.html`); routes are added last so no API route is shadowed; an unusable folder stops startup with a message that has no path.
- **Version**: `VERSION` file is the only source (`common/version.py`, `unknown` when unreadable). `/diagnostics` gains an additive `version`; OpenAPI `info.version` follows it. The desktop window title is **unchanged** (existing tests pin "CAD Studio"); the version is in the About box.
- **Examples need no model**: the flagship plate is a saved workflow run through the HTTP API (`examples/mounting_plate`); the chat flagship needs Ollama and is not part of the clean-install test.
Consequences: no contract change. New files are in CODEMAP. `ruff format --check .` is now a gate (chore commit `a77cdf3`).

## D-043 F31 desktop packaging: PyInstaller one-folder, Linux only, window only
Status: Accepted (evaluation) · Date: 2026-12-16 · Feature: F31
Decision: package the desktop shell with **PyInstaller 6.22.3, one-folder mode** (`scripts/build_desktop.py`). PyInstaller is a build tool run in its own environment, **not** added to `requirements.txt` (rule 12). Alternatives were **not measured**: Briefcase and "ship the venv with a launcher" were considered on paper only (Briefcase needs a project layout the repository does not have and targets installers that are out of scope; a shipped venv is not relocatable). PyInstaller was chosen because it worked on the first try with the project's existing entry point.
Measured on Linux (Python 3.14.4, PySide6 6.12.1, offscreen display with `--no-sandbox --disable-gpu`): build 14 s after the dependencies were installed; **639 MB** folder; the packaged executable starts, its gateway answers on port 47800 within 2 s, serves the web app (`<title>CAD Studio</title>`) and proxies `/api/v1/health` to a running API. One packaging bug found and fixed by running it: in a frozen build `DEFAULT_DIST` pointed outside the bundle; `apps/desktop/main.py::_default_dist` now uses `sys._MEIPASS` when frozen.
**Not measured:** Windows and macOS builds (the command is the same, `--add-data` uses `os.pathsep`; untested), a real display, the 3D viewer in the packaged shell (offscreen has no WebGL, as in F20), a start on a machine without the system libraries Qt WebEngine needs (the packaged build was run on the development machine, not on a clean one), signing, an installer, auto-update.
The packaged shell is **only the window**: it needs a running CAD Studio server (`--server`), as in F20. It carries no FreeCAD and no API. So "the flagship runs from the packaged build" is true for the Compose image (server and web app, `scripts/clean_install_test.py`), not for the desktop folder; this was stated plainly rather than faked. Packaging the server into the desktop folder is a later feature.
Consequences: no contract change. `build/` is git-ignored.

## D-044 F32: joints are validated against the faces that were asked for
Status: Accepted · Date: 2026-12-16 · Feature: F32
Context: on FreeCAD 1.0.0 `add_joint` stored identity connector frames, the solver had nothing to do, and the joint check read those same frames, so an unsolved assembly passed (F32 section 0).
Decision:
- New C14 check `joint_faces_<joint_id>` next to `joint_satisfied_<id>`; both must pass. It measures the two selected faces (centre and outward normal through each component's placement). The component ids and selectors of the request are stored on the joint (`CadSelectors`); `Placement1/2` are not read. Missing data fails closed. The rule is in `engineering/assembly_engine/verify.py`, copied in the runtime, kept equal by a test.
- Spec step 2 (own connector frames) is **dropped** (user decision 2026-12-16): the spike showed correct frames and still no solve on 1.0.0.
- Limit: the rotation about the face normal is not checked.
Consequences: CONTRACTS 1.15, additive. An assembly that older code called valid can now be reported failed.
- **Reference form (found by the spike):** no single form works on both versions. 1.1.4 solves `[link, [Face, Face]]`; 1.0.0 solves only `[assembly, ["<link>.Face", ...]]`. The runtime picks by version, 1.0 only.
- **Gate (amends D-042):** assemblies need FreeCAD 1.0, drawings 1.1. Evidence for 1.0: the 15 real-FreeCAD assembly tests, the two-block example and three joint types passed on Debian's `1.0.0+dfsg-8+deb13u3`.

## D-045 v2 product direction: MecAgent-inspired roadmap F33–F56, built on the existing architecture
Status: Proposed · Date: 2026-12-17 · Feature: none (planning; becomes Accepted when the owner approves `BLUEPRINT.md` §4)
Context: After the beta (M7), the owner asked for a product blueprint inspired by MecAgent (an AI copilot for commercial CAD) without discarding existing work. A repository audit (`AUDIT_2026-12-17.md`) found that several engines (assemblies, drawings, drawing intake, knowledge) are not reachable by users, that Windows and real-model behaviour were never verified, and that the drawing layout is third-angle even for ISO. The reference analysis (`REFERENCE_ANALYSIS.md`) separates MecAgent's verified, inferred and unknown capabilities.
Decision (proposed; each item is listed for approval in `BLUEPRINT.md` §4):
- Keep every existing decision, contract and the one-feature-per-session workflow. Add features **F33–F56** in the existing format and milestones **M8–M14** (master plan §6). CAD-to-Drawing as a product workflow is **F33** (not F01), building on F24.
- Order by technical dependency, not by the reference product's feature order: Linux baseline chore (CH-1L, done 2026-12-22; Windows deferred and unverified) and a test-stability chore first; surface existing engines (F33–F35); measure real models (F36) and split the runtime (F37) before widening the modelling vocabulary (F38) and model-proposed feature graphs (F39); F32 before assemblies reach users (F43); the live in-CAD agent (F52) after the agent and the Windows desktop app exist; team and production platform (M14) last while the first user is a single engineer.
- New rules in every new spec's Definition of done: surface rule (API and web reach), real acceptance on FreeCAD on Linux **and** Windows with fresh-process re-inspection, evidence labels in PROGRESS, flaky tests are never passes.
- Direction for later ADRs (decided in their features): ISO drawings offer first-angle and third-angle with the projection stated on the sheet (F33); cloud model providers only with per-project consent and budgets (F36); PostgreSQL-backed worker processes and no Redis/Celery for server deployments (F55); the live agent may modify the open document inside an undoable FreeCAD transaction, amending rule 7 for live mode only (F52); the model keeps producing data, never code (rule 4 unchanged, including F50 automations).
- Master plan baseline rows corrected to match accepted ADRs (knowledge: D-037; desktop: D-031).
Consequences: no contract or code change by this ADR. 24 new feature files (F33 detailed, F34–F56 outlines rewritten at `/start-feature`), new planning documents (`BLUEPRINT.md`, `REFERENCE_ANALYSIS.md`, `AUDIT_2026-12-17.md`, `ARCHITECTURE.md`, `CAD_ENGINE_ARCHITECTURE.md`, `AI_AGENT_ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `API_SPECIFICATION.md`, `TESTING_STRATEGY.md`, `security/SECURITY_ARCHITECTURE.md`), ledger rows NOT_STARTED, three Open issues rows. F32's own ADR takes the next free number (D-045 or later). Open decisions owned by the owner: licence, cloud provider, container FreeCAD version, first user group, docs repository notice.

## D-046 C15 drawing data v2 and C22 DrawingSpec v1 (F33 Step 2)

Status: Accepted · Date: 2026-12-22 · Feature: F33 (Steps 2a to 2g) · Supersedes: none · Extends: D-035

Context: F33 turns the F24 drawing (one fixed third-angle sheet, orthographic views only, no hidden lines, no title block) into a drawing with a stated projection, section and detail views, hidden lines, title block and notes (`BLUEPRINT.md` §4; audit defect K-2 in `AUDIT_2026-12-17.md`). The drawing data (C15) and the request shape for a drawing (new C22) must change. Contracts change only through an ADR.

Decision:

1. **C15 drawing data v2 (additive, ADR D-046).** `ViewModel` gains `kind` (`orthographic | isometric | section | detail`, default `orthographic`), `label` (`str | null`, default `null`) and `hidden_edges` (polylines, default `[]`). `DrawingModel` gains `projection` (`first_angle | third_angle`, default `third_angle`), `title_block` (`dict[str, str]`, default `{}`), `notes` (`list[str]`, default `[]`) and `spec_hash` (`str | null`, default `null`). `DimensionModel` is unchanged in this ADR.
2. **Compatibility of stored data (decisive).** Every new field is optional on read. Existing stored or emitted F24 drawing data (the runtime envelope under `drawing`, the mock output, any saved JSON in the F24 shape) must load unchanged. The default `projection = third_angle` is a statement of fact about F24 output: the F24 layout was fixed third-angle for both standards (audit K-2). It is not an engineering value invented for a new drawing. Unknown keys stay refused (`extra="forbid"`). A compatibility test loads a hand-written F24-era dict into the v2 model.
3. **C22 DrawingSpec v1 (new, ADR D-046).** A versioned request (`drawing_spec_version: "1"`), strict, no defaults except the optional fields named below:
   - required: `source_document` (str), `source_revision_id` (str), `source_sha256` (64 hex), `standard` (`ISO | ASME`), `projection` (`first_angle | third_angle`, **no default**), `sheet` (`A4`..`A0`), `scale` (`auto` or a ratio > 0), `views` (list), `show_hidden` per view (required).
   - rules: `ASME` allows only `third_angle`; a `section` view needs `base_view` and `cut`; a `detail` view needs `base_view`, `anchor`, `radius_mm` and `scale`; an unknown field is refused.
   - optional, default empty: `title_block` (`dict[str, str]`, fields validated in Step 2e), `notes` (`list[str]`), `layout` (view id to sheet point, applied by Step 2c).
   - `spec_hash`: SHA-256 of the canonical JSON (sorted keys, no whitespace) of the validated spec.
   - `LayoutPatch` is **not** defined here. It is defined with the layout API in Step 6.
4. **Projection default is not changed by this ADR.** `DrawingSpec` has no default projection. The F24 layout shim (`layout_views`) keeps `third_angle`, so F24 output does not change silently. Fixing the ISO layout (K-2) is a visible output change and is a separate, owner-approved step (Open issues).

Alternatives considered: a new `DrawingModelV2` class (rejected: two models for one drawing, and every consumer would branch); optional fields without defaults (rejected: F24 data would stop loading).

Consequences: `CONTRACTS.md` version 1.16 (C15 drawing note, new C22). Tests: `tests/unit/test_drawing_model_v2.py` (F24-era load, defaults, strict refusal) and `tests/unit/test_drawing_spec.py` (2a). Test expected values are written by hand in the tests, never derived from the code under test.

### D-046 amendment (2026-12-22): `left` view direction

- `ViewDirection` gains `left` on the **model** (`engineering/drawing_engine/models.py`, C15 drawing data and C22 `views[].direction`). It is optional on read: F24-era data (no `left`) loads unchanged, and a test loads it.
- **Older readers reject unknown enum values.** A reader built before this amendment (any F24-era code or a saved drawing read by it) rejects `left` with a validation error rather than drawing it. That is the intended safe failure. Nothing writes `left` into F24-era data.
- **The C13 runtime protocol keeps the F24 literal** (`cad_engine/schemas/drawing.py`, `RuntimeViewDirection`): `left` is refused before any FreeCAD process starts. It joins the protocol only when the FreeCAD runtime maps it, which is the F33 Step 3 acceptance item "left mapped and read back" (F33 spec). That is a separate C13 change and does not need a new ADR.
- Arrangement: the left-side view is on the side opposite the right-side view (`Arrangement.left_side`, `engineering/drawing_engine/standards.py`).

### D-046 addendum 2 (2026-12-22): engine decisions for F33 steps 2d to 2f

Status: Accepted (engine-internal; no contract change). Feature: F33.

- **Proposals never guess.** Missing inspection facts (pocket position, counterbore/countersink detection on the Body path, a missing bounding box) become `needs_input` proposals naming the missing field (`engineering/drawing_engine/proposals.py`).
- **Through or blind is derived**, from the hole span against the body extent along its axis (tolerance 0.01 mm). It is not a stored field.
- **Hole base view:** the view that looks down the hole's axis: Z on top, Y on front, X on right (`HOLE_VIEW_BY_AXIS`). Position dimensions use that view's drawn axes.
- **Grouping is a new planner function** (`plan_feature_dimensions`). `plan_dimensions` (F24) is unchanged, so F24 output does not change. The count lives on `PlannedDimension` (engine-internal), not on `DimensionModel`.
- **`depth` is a planned kind only.** `DimensionKind` and `DimensionModel` are unchanged. Adapters must not be given `depth` until `DimensionModel` accepts it, which needs an ADR amendment (Open issues F33-DEPTH-MODEL).
- **Detail scale is absolute, relative to the real part (ISO 5455).** A detail's ratio is the scale of the real part drawn on the detail, not a multiple of the parent view's scale. Candidates are 2:1, 5:1, 10:1, each larger than the sheet view's scale. The chosen one is the smallest whose drawn size (model diameter x detail scale) reaches 5 mm. Worked example: Ø1.5 at 1:2. 2:1 draws 1.5 x 2 = 3.0 mm (under 5). 5:1 draws 1.5 x 5 = 7.5 mm, so the label is **5:1** and the drawn size 7.5 mm. The spec's test 4 (5:1) is correct. The earlier code multiplied the sheet scale in and labelled 10:1 (relative to the parent view); that was a defect, fixed in this addendum (F33-DETAIL-SCALE, resolved).

### D-046 addendum 3 (2026-12-23): renderer and verify rules for F33 step 2g

1. **v2 rendering is opt-in by data.** A drawing is v2 when `DrawingModel.title_block` is non-empty (`primitives.is_v2`). Only then the generated title block, the notes block and the center lines are drawn. F24 data (no title block) renders through the unchanged F24 title block path, so F24 output stays byte-identical. Hidden lines follow the data: they are drawn wherever `ViewModel.hidden_edges` is non-empty.
2. **Center lines, not center marks.** A dimensioned hole gets a dash-dot center line through its center, reaching its rim plus 3 mm. Only the dimensioned hole of a group gets one. The rule uses the existing diameter dimension (`p1` center, `p2` rim), so no new field was added.
3. **Projection is stated as text only.** The sheet shows `Projection: <label>` in the title block. The graphic symbol waits for the owner check (F33-SYMBOL).
4. **Verify ids are the agreed set only.** Step 2g adds `projection_arrangement`, `projection_symbol_present`, `views_inside_sheet`, `views_no_overlap`, `titleblock_fields` (`sheet_checks`) and `pdf_vector_only` (`vector_checks`). No other C14 id was added. A notes-versus-view check was written, found to be a new C14 id, and removed until an ADR allows it (F33-NOTES-LAYOUT).
5. **Inside and overlap use raw view boxes.** They exclude dimension stacks and the layout GAP. This is a deliberate, stated difference from `layout.check_layout`, which inflates boxes for stacks.
6. **Section hatch, cutting-plane line and detail circle move to Step 3.** They need cut-face, cut-line and detail data that the model does not carry yet. This is a proposal, awaiting owner confirmation (WIP question 5).

### D-046 addendum 4 (2026-12-23): naming guard for TechDraw view objects (F33 Step 3 item 6)

1. **Rule.** Every TechDraw view object is named `view_<id>` (D-S7). The `add_view` id must match `^[a-z][a-z0-9_]{0,31}$` (`models.VIEW_ID_PATTERN`), so the object name matches `^view_[a-z][a-z0-9_]{0,31}$`. Ids such as `detA` and `dA` are refused, because a saved TechDraw object with those names crashed FreeCAD on reopen (Open issue F33-S7).
2. **Where it runs.** In the schema (`AddViewParams.view_id`), so `validate_params` refuses the call before any process starts. The mock adapter calls the same normalizer and inherits the guard.
3. **Reason location.** The reason `bad_object_name` is reported in `details.problems[].reason`, the convention used for every parameter error. The F33 spec table said `details.reason`; the convention wins, and this addendum records the difference.
4. **No C5 change.** The guard is an engine check, not a request field, so no CONTRACTS version bump is needed (D-S7, F33 spec section 3 step 6).
5. **Scope.** Only view ids. Dimension ids (`dim_<id>`) are not TechDraw objects and keep the existing `Ident` rule.

### D-046 addendum: Step 4 layout (2026-12-23): the app places the whole sheet and chooses the scale

**Status:** accepted by the owner (2026-12-23), as built (`b304d4a`), after looking at `before_step4.png` and `after_step4.png`.

1. **Order:** plain views in the arrangement of the projection, sections, details, isometric. The same input gives the same layout. A person's own position wins.
2. **Section:** beside its base view where the cut arrows point; if that is taken, the nearest free spot. **Detail:** the free spot nearest its anchor. Grid 5 mm; (d) a spot exactly in line with the preferred place is also tried, so that views stay aligned.
3. **Scale:** `auto` is the largest standard scale at which everything fits, notes included. A fixed scale that does not fit is `views_do_not_fit` with the view named. No view is dropped.
4. (d) **Reserved room:** each view keeps the room its own dimension lines, labels, caption and cut arrows need, instead of a flat 25 mm; reserved boxes stay 8 mm apart. Text room is an estimate.
5. (d) The block of plain views is centered; when something else does not fit, it moves to a side or corner of the sheet.
6. `place_views`, `layout_views` and `auto_scale` are unchanged, so F24 output is unchanged.

**Limit:** a section may land beyond another view (on the flagship sheet A-A sits above the front view). It is labelled, so it stays readable.

## D-047 Drawing data v3 (C15) and depth dimensions (F33 Step 3)

**Status:** accepted by the owner with five conditions (2026-12-23). Written before any code, per the owner's order. Addendum 1 below has its own status.

**Context.** Step 3 draws section views, detail views and hatching, and depth dimensions on sections. The v2 model (D-046) has no place for a cut line, a detail circle, the hatch geometry or the expected cut-face area, and `DimensionModel` cannot carry a depth. Owner answers (2026-12-23): Q1 option A (fields on `ViewModel`), Q3 option A (depth kind with an axis rule; depth is verified by reading the saved sheet back).

**Decision.**

1. **New optional fields on `ViewModel` (C15, additive).** All default to empty or `null`. F24, 2a to 2g data load unchanged.
   - `cut_line`: `null` or `{p1, p2, label, arrows}`. `p1`, `p2` are points in the base view's view units (Y up). `label` is a capital letter (`A`). Only views of kind `section` carry it.
   - `detail_circle`: `null` or `{center, radius_mm, label, ratio}`. `center` in base view units; `radius_mm` in base view units; `ratio` a standard detail ratio (2, 5 or 10, relative to the real part, ISO 5455). Only the base view carries it; the detail view has its own `label`.
   - `hatch`: `list[list[point]]`. Closed polygons of the cut face in the section view's units. Empty for non-section views.
   - `expected_cut_area_mm2`: `null` or a number. The cut-face area measured by the runtime from the source solid (`Part` slice at the cut plane). Used only by the independent check (D-S1).
2. **`DimensionModel.kind` gains `depth`.** Rules: `depth` needs an `axis` (the section view's `y`, the in-plane axis along the hole); `depth` is allowed only on a view of kind `section`; the source is `measured`. The validator on `DrawingModel` refuses a depth on any other view.
3. **Depth verification.** The depth value is read back from the saved sheet (the SVG `data-value-mm` and the drawn points), not only from the model. Same rule as lengths (C14 three-way check).
4. **`DrawingModel` gains no required fields.** The title block and notes stay as D-046.

**Compatibility.** Each new field is optional on read. A v2 document (any 2a to 2g output) loads and renders byte-identically (the F33 2g tests already pin this for the SVG and PDF). Tests for the new fields are added in the stage that introduces each field, because a test for a field that does not exist yet can only fail.

**Consequences.** Renderers draw the cut line, the detail circle and the hatch only when the data has them. Verify gains the C14 ids in D-048 point 4.

**Not decided here.** Counterbore and pocket sections (Q4 option C: follow-up item, home F38).

### D-047 addendum 1 (2026-12-23): section views, independent cut-face check

**Status:** accepted by the owner (2026-12-23): point 1 (`base_view`), and points 2 (`cut_material_points`), 3 (`arrows` type), 6 (`add_dimension` kind `depth`) and 7 (`cut` as `{hole_index, axis}`). Points 4 and 5 implement the owner's stage (b) condition on independence. Points 1, 2 and 6 change C15 or C5 beyond D-047 and D-048.

**Context.** D-047 puts `cut_line` on the section view, with points in the base view's units, but no field names the base view, so a renderer cannot place the line. The owner also requires the expected and the checked cut-face areas to come from different methods.

**Evidence (real FreeCAD 1.1.4, drawing saved and reopened).** Block 120 x 80 x 10 mm, cut through a blind hole (diameter 8, depth 6) and a through hole (diameter 6), with a third hole behind the plane. The section view's own edges enclose four regions: 822, 270, 60 and 48 mm2. The first two are material: 1092 mm2. The `Part` slice gives 1092 mm2, and so does hand calculation (1200 - 48 - 60). The edges do not say which regions are material: the two hole openings are closed regions too.

**Decision (proposed).**

1. **New C15 field `ViewModel.base_view`**: `str | None`, default `None`, pattern `^[a-z][a-z0-9_]{0,63}$` (as `ViewModel.id`).
   - On the view: `cut_line` and `base_view` come together; both are refused unless `kind` is `section` (stage (c) may allow `base_view` on `detail`).
   - On the drawing: it must name another view of the same drawing, of kind `orthographic`.
   - On the operation: `add_section_view.base_view` is required, and that view must show the cut plane edge-on.
   - Old data: a missing key loads as `None` and the rules apply only when one of the two is present, so a section view saved by 2a to 2g without them still loads. Older code refuses data that has the new keys (`extra="forbid"`).
2. **New C15 field `ViewModel.cut_material_points`**: list of points in the section view's units, default empty, allowed only on kind `section`. The runtime takes one interior point in each region enclosed by the TechDraw section edges and keeps the points where `Shape.isInside` says the solid has material.
3. **`cut_line.arrows` type** (named but not typed in D-047): the viewing direction as a unit vector `(x, y)` in base view units.
4. **Three areas, by method:**

   | Area | Method | Source |
   |---|---|---|
   | Expected | `Part` slice of the solid at the cut plane, then face area (`expected_cut_area_mm2`) | source solid |
   | Actual | The app rebuilds the regions enclosed by the section view's edges and sums those that hold a material point | TechDraw edges, read back from the saved SVG |
   | Drawn hatch | Area of the hatch polygons | read back from the saved SVG |

   **The hatch polygons are built from the same `Part` slice as the expected area. Hatch against expected is therefore not an independent check.** It only proves that the hatch was drawn and saved correctly. The independent check is actual against expected.
   Shared inputs that remain: both methods read the same solid, and both use the requested cut position. A wrong hole reference is therefore not caught here; it is caught by comparing the TechDraw `SectionOrigin` of the reopened file with the measured hole centre.
5. **`section_<id>_hatch_area` (no new C14 id)** passes only when the hatch agrees with expected, the hatch agrees with actual, and actual agrees with expected, each within 1 %. `measured` reports hatch and actual separately. No regions, no material points or an empty hatch is a fail.
6. **C5 `add_dimension` accepts kind `depth`** with `hole_index` and no `axis` from the caller; allowed only on a section view whose plane contains that hole's axis. D-047 approved the kind in the data but not the operation's parameters.
7. **`add_section_view.cut`** is `{hole_index, axis}`: `axis` (`x`, `y` or `z`) is the plane normal and must be perpendicular to the hole axis. This makes D-048's "measured feature reference" concrete in the form `add_dimension` already uses.

**Alternatives considered.** Deciding which regions are material from the hatch: needs no new field, but then a hole missing from the slice is also counted as material in the actual area, so the check is not independent. Rejected.

**Compatibility.** Both fields are optional on read; F24 to stage (a3) data loads unchanged.

**Implemented (stage b, 2026-12-23).** As decided, with these details:

- **Independence, as built.** Expected area: `_section_data` in the runtime (`Part` slice). Checked area: `regions.enclosed_area` in the app, from the TechDraw edges in the saved SVG. PDF and DXF exports are measured on the SVG form of the same model, not on the PDF or DXF file.
- **Depth is refused unless the bore wall is drawn without a gap** (`_drawn_between`). `_measure_holes` merges two bores on one axis (F33-HOLE-MERGE), so flanges bored 5 and 10 deep measure as one hole 10 deep. Both ends of that length are real corners in the section; without the guard a false depth of 10 was accepted (shown on real FreeCAD).
- **The mock** draws a drilled block from its scripted data. Its expected area and its edges come from the same numbers, so its check proves the plumbing, not the geometry. The proof is the FreeCAD tests.

## D-048 Drawing operations and protocol (C5, C8, C13, C14), CONTRACTS 1.17 (F33 Step 3)

**Status:** accepted by the owner with five conditions (2026-12-23). One CONTRACTS bump, to 1.17, covers C5, C8, C13, C14 and C15 (owner answer Q2 option A).

**Context.** F33 Step 3 needs new operations, two capability features and the DXF path. The naming guard (D-046 addendum 4) is an engine check, not a contract change, and is not part of this ADR.

**Decision.**

1. **C5 new operations** (all in `DRAWING_OPERATIONS`, risk `low`, each refused before a process starts if its parameters are invalid):
   - `inspect_shape` (read-only): `source_document` (a `.FCStd` in the workspace or a geometry import). Returns solid count, bounding box, and holes from the F22 recognizer when present. A source with more than one solid is refused with `INVALID_PARAMETERS`, reason `multi_solid`. Primitives and geometry-only imports become drawable through it. Bodies keep using `inspect_document`.
   - `add_section_view`: `view_id` (naming guard), `base_view`, `cut` (a measured feature reference plus `axis`), `label` (a capital letter), `position`.
   - `add_detail_view`: `view_id`, `base_view`, `anchor` (a measured feature reference), `radius_mm`, `ratio` (2, 5 or 10), `label`, `position`.
   - `add_annotation`: `kind` `note` (text, validated by `validate_notes`) or `center_marks` (a `view_id`). Center marks are drawn only if the S6 acceptance passes (stage d); otherwise the capability row is `unsupported` on that platform.
   - `set_title_block`: a field map validated against `REQUIRED_FIELDS` and `FIELD_LABELS` by `build_title_block`. A missing required field is refused by name.
2. **C5 changed operations** (additive parameters):
   - `create_drawing` gains `projection` (`first_angle | third_angle`). Required: no default in the schema (rule 5). ASME accepts `third_angle` only.
   - `add_view` gains `show_hidden` (boolean, required).
   - `export_drawing` gains format `DXF`. DXF is written by the runtime with `TechDraw.writeDXFPage` into the run directory; the app copies it and re-reads it.
3. **C8 capability rows and features.** Rows: `add_section_view`, `add_detail_view`, `add_annotation`, `set_title_block`, `inspect_shape`. Features: `drawing_sections`, `drawing_details`, `drawing_hidden_lines`, `drawing_dxf` (booleans). `formats.drawing_export` is `["SVG","PDF","DXF"]` as probed. A row is `unsupported` with a `reasons` entry on a platform where its acceptance failed (S1, S2 for sections and details; S6 for center marks).
4. **C14 check ids added** (the six in `sheet_checks` and `vector_checks` already exist from 2g and are listed for completeness): `view_<id>_from_brep` (the view's edges came from the TechDraw view of the `Source` shape; edge count above zero), `section_<id>_hatch_area` (the hatched area read back from the saved SVG agrees with `expected_cut_area_mm2` within 1 %; a deliberately wrong expected area must fail), `detail_<id>_scale_measured` (the detail's drawn scale, measured, equals its label ratio), `dxf_reread` (entity counts above zero and every dimension value present as text in the re-read file).
5. **C13 protocol.** The new operations use the existing request and response shapes. `RuntimeViewDirection` gains `left` only after the runtime maps it and a fresh-process read-back passes (D-046 amendment, Step 3 acceptance 10). The DXF export and the read-back of the saved file are done in the runtime's read-only path.
6. **Naming guard.** Unchanged from D-046 addendum 4. It applies to every new view-producing operation: section and detail views get `view_<id>` names too.

**Compatibility.** Existing operations, their parameters and their responses do not change except the additive fields in point 2, and `create_drawing` projection becomes required for new calls. F24 callers that omit `projection` are refused with `INVALID_PARAMETERS` (reason `missing`); this is the one breaking point, and it is intentional (no invented engineering value, rule 5). The F24 tests that build a drawing will pass `projection` explicitly. This change is proposed here; the owner approves it before any code.

**Consequences.** `inspect_shape` changes nothing in existing inspection output. `RuntimeViewDirection` stays F24-only until its acceptance passes. The mock adapter simulates every new operation from scripted data (`simulated: true`).

**Not decided here.** Counterbore and pocket sections (follow-up, home F38). The ISO first-angle default flip (F33-K2, its own approved step after Step 3).

### D-048 addendum 1 (2026-12-23): DXF omits hole position dimensions (limit of the headless writer)

**Status:** accepted by the owner (option B, strict), 2026-12-23.

**Context.** The first real FreeCAD DXF export (stage a3) omits the hole **position** dimensions (circle centres). (Corrected: the first report said 11 of 15 were present. That count matched several dimensions to the same number in the file. With each number used once, every position dimension is missing and every other dimension is present.) TechDraw cannot dimension a circle centre headless (F24 spike), so the writer never contains them, and the app does not draw them into the DXF.

**Decision.**

1. **The DXF carries the dimensions TechDraw can write.** Hole position dimensions are a documented limit of the headless writer. They are not drawn into the DXF by the app. They are still drawn in the SVG and PDF.
2. **The omission set is derived, not counted.** `dxf_omissions(model)` is the set of planned dimensions of kind `position`. `dxf_reread` passes only when every planned dimension that is missing from the DXF is in that derived set and there are entities. A missing dimension of any other kind, or a missing one not in the declared set, fails the check.
3. **The export reports the limit.** A DXF export response has `warnings: [{code: "DXF_OMITS_DIMENSIONS", message}]` (present only when the set is not empty; the message names the ids, because the C1 `Warning` has only `code` and `message`) and `report.dxf_omitted: [ids]`. The web UI shows the warning (UI work is in F33 step 7).
4. **SVG and PDF are unchanged** and still carry every dimension.
5. **The mock omits the same dimensions.** Its DXF writer skips the groups of the same position dimensions, so a conformance test compares the two omission sets.
6. **`drawing_dxf` is advertised** by both adapters only when the real FreeCAD DXF test passes under this rule. C8 carries the limit as a feature note.
7. **Follow-up.** Revisit when a position dimension can be written by a headless TechDraw (Open issue F33-DXF-POSDIM).
8. **Contract text.** CONTRACTS stays at 1.17: the warning code `DXF_OMITS_DIMENSIONS` and `report.dxf_omitted` are recorded in the C8 F33 note, which this addendum covers.

**Consequences.** The contract wording of D-048 point 4 ("every dimension value is in it") is replaced by points 1 to 3 above. The F33 spec's "every dimension value present as text" is updated to match.

### D-048 addendum 2 (2026-12-23): `inspect_shape` details

**Status:** accepted by the owner (2026-12-23): points 2 to 5. Point 1 follows the owner's condition that `inspect_shape` calls `_measure_holes`.

1. Holes come from `_measure_holes`, the function `inspect_document` uses, not from the F22 recognizer as D-048 point 1 said. There is one hole rule.
2. The source is the operation's source document, as for `inspect_document`; `params` is empty.
3. The response has the C15 `body` block (`id`, `solid_count`, `volume_mm3`, `bounding_box_mm`, `holes`), so the planners read it unchanged, plus `validation`.
4. No solid is `INVALID_OPERATION`, reason `no_solid`. More than one is `INVALID_PARAMETERS`, reason `multi_solid`.
5. `create_drawing` with `scale: "auto"` falls back to it for a part without a Body, so primitives can be drawn with an automatic scale.

### D-048 addendum 3 (2026-12-23): `add_detail_view` details and the independent ratio check

**Status:** accepted by the owner (2026-12-23): points 1 to 7, including the limit of one detail per base view. No new C14 id and no C15 field beyond D-047 (`detail_circle`).

1. **Parameters (C5).** `{view_id, base_view, anchor: {hole_index}, radius_mm, ratio, label, position}`, all required. `ratio` is 2, 5 or 10, relative to the real part (ISO 5455, `628268d`). `radius_mm` is a number in part mm.
2. **How the view is placed.** TechDraw's `Scale` is set to the declared ratio. `AnchorPoint` is set to the hole's position in base view 2D coordinates: part mm, Y up, origin at the center of the base view (S2, confirmed again on FreeCAD 1.1.4).
3. **How `detail_<id>_scale_measured` checks it.** Neither property is read. The circles drawn in the saved SVG are measured:
   - `ratio_from_part`: the hole's drawn diameter in the detail, divided by its diameter in the part;
   - `ratio_from_base`: the same circle in the detail against the base view, times the sheet scale;
   - both must be within 1 % of the declared ratio, and the declared ratio must be printed at the view;
   - the detail circle on the base view must be within 0.05 sheet mm of the hole's position in the part;
   - everything drawn in the detail must also be drawn there in the base view.
4. **Shared input that remains.** The hole's position and diameter come from `_measure_holes` for the placement and for the check. A wrong hole measurement is not caught here. As for sections, a PDF or DXF is checked on its SVG form (Open issue F33-DELIVERED).
5. **The circle comes from the saved view's `AnchorPoint` and `Radius`,** not from the request, so a view that points elsewhere draws its circle elsewhere and fails.
6. **TechDraw's own border arcs** (1.01 x `Radius`) are left out of the view's edges; the app draws the border.
7. **Limits.** One detail per base view, because D-047 gives a view one `detail_circle`. The anchor is a hole seen as a circle. A detail view takes no dimensions. Refusal reasons: `label_used`, `base_view_not_plain`, `base_view_has_detail`, `ratio_not_larger`, `hole_not_circle_in_view`, `hole_not_visible`, `radius_too_small`.

### D-048 addendum 4 (2026-12-23): center marks, title block and notes (F33 stage d)

**Status:** accepted by the owner (2026-12-23), points 1 to 11. The owner approved the points as summarized in chat, and then, one by one, the details the summary had left out: point 2 (`report.dxf_omitted_center_marks`), point 4 (0.05 sheet mm), point 6 (no center lines on a view with center marks), point 9 (later views are refused too; notes are drawn without a generated title block) and point 10 (`source_part` and `source_sha256` only from the drawing document).

**Evidence, S6 (FreeCAD 1.1.4 headless, `output/spike_f33/d/`, git-ignored).**

| Route | Result |
|---|---|
| `makeCenterLine` with one hole circle | refused: wrong number of edges |
| `makeCenterLine` with two circles, or one circle twice, modes 0, 1 and 2 (the acceptance in the spec) | **fails**: "line creation failed" |
| `makeCenterLine` with two straight edges, or with a face | works; one line per call |
| `makeCosmeticLine` (two per hole) | works; kept after save and reopen; written into the DXF |
| Side effect of `makeCosmeticLine` | the lines join the view's visible edges and widen its bounds (left side from -30 to -32 sheet mm in the test). Hole positions and overall lengths are measured from those bounds |

**Decision (proposed).**

1. **S6 is a fail as the spec words it.** D-048 points 1 and 3 would make center marks `unsupported`. Instead **the app draws them** in the SVG and PDF, like the hatch. TechDraw's cosmetic lines are not used, because they change the edges that every other check measures.
2. **The DXF and the native drawing carry no center marks.** The DXF export says so in a warning (`DXF_OMITS_CENTER_MARKS`) and in `report.dxf_omitted_center_marks`.
3. **C15, additive:** `ViewModel.center_marks`: list of `{center, radius_mm, hole_index}` in view units, default empty, only on an orthographic view.
4. **C14, new id `view_<id>_center_marks`, with two different measurements.**
   - Placed from: `_measure_holes`, projected by the runtime.
   - Checked against: the F22 recognizer's hole centers, projected by the app. The mark positions are read back from the saved SVG.
   - Pass: every mark matches one recognized hole within 0.05 sheet mm, and every recognized hole that the view shows as a circle has a mark.
   - Shared input that remains: **both methods read the same solid. The check proves that the marks are drawn at the measured centers, not that the measurement is right.**
5. **A hole the recognizer does not report gets no mark.** It is listed in `skipped` with the reason. Example: a counterbore is two holes for `_measure_holes` and none for the recognizer. An unverified mark is never drawn.
6. **A view with center marks draws no center lines** (D-046 addendum 3 point 2), so a hole never has both.
7. **`add_annotation` parameters:** `{kind: "note", text}` or `{kind: "center_marks", view_id}`.
8. **Notes:** 1 to 200 characters, at most 10 notes. **Only characters the PDF font can show (Windows-1252) are accepted.** Others are refused with the character, its position and what works instead (for example `Ø`). Today the PDF writer silently turns them into `?` (found now: `Ra <= 3.2` typed with the single "less or equal" sign prints as `Ra ? 3.2`). The same rule applies to title block fields.
9. **Notes never overlap views:** `add_annotation` and the views added later are refused (reason `note_overlaps_view`) when a view reaches into the strip kept for the notes. Notes are drawn also on a sheet without a generated title block; today they would be left out silently.
10. **`set_title_block` parameters:** `{fields}`. `source_part` and `source_sha256` come from the drawing document and are refused from the caller. Scale, sheet, projection, standard and units are computed. Everything else comes from the caller. A missing required field is refused by name. `general_tolerance` and `material` stay `Not specified` unless given.
11. **ISO 7200:2004 field check** (read in IS 11665, the identical Indian adoption):

    | ISO 7200 mandatory field | Ours |
    |---|---|
    | Legal owner, identification number, date of issue, title, creator | present and required |
    | Segment/sheet number | present, computed (`1/1`) |
    | Approval person | present, but may be empty |
    | **Document type** | **missing** |

    Proposed: add `document_type` as a required caller field (for example "Part drawing"; never filled in by the app). `approved_by` stays empty until a person approves, and the export report lists it as unfilled. The sheet does not claim conformity with ISO 7200.

**Compatibility.** `center_marks` is optional on read. F24 drawings have no notes, marks or title block and stay byte-identical. A title block saved without `document_type` still loads and renders; only a new `set_title_block` call requires it.

### D-046 addendum 5 (2026-12-23): room for the notes

**Status:** accepted by the owner (Q7 option A). No C14 id.

The layout keeps a full-width strip at the top of the frame free when the drawing has notes. Its height follows the number of notes. A full-width strip is used because the engine does not measure text width. A drawing without notes is laid out exactly as before.

## D-049 Hole position along the axis corrected (F04 defect F33-HOLE-Z)

**Status:** accepted by the owner (2026-12-23): the position fix, and keeping the old list order and the old depth.

**Decision.** `_measure_holes` adds the cylinder's own start position, so `center_mm` is the axis point at the lower end, as C15 always said. Nothing else in the result changes:

- **Order is kept.** Sorting by the corrected position would reorder holes along X or Y, and saved drawings store `hole_index`. The list is sorted by the earlier key.
- **Depth is kept.** Taking the depth from corrected positions would turn two 5 mm bores on one axis into one 25 mm hole (they are merged: open issue F33-HOLE-MERGE).

**Who reads `center_mm`:**

| Reader | Uses the along-axis value | Effect of the fix |
|---|---|---|
| `plan_dimensions`, `x_levels` | no (x and y of Z holes only) | none |
| `plan_feature_dimensions`, `propose_views` (through `is_through`) | yes | corrected: the flagship's through holes were classed as blind from real data. Not used in a live path yet |
| Runtime `add_hole` checks, `_hole_in_view` (drawings) | no (across the axis only) | none |
| F22 recognizer (`_recognize_holes`) | has its own, correct measurement | none; both now agree |
| Change impact (`hole_deltas`, `reports_agree`) | yes | corrected: a hole can no longer look "moved" along its axis only because the cylinder starts elsewhere |
| Agent graph checks (`measure.py`) | x and y of every hole, so yes for holes along X or Y | corrected for those; Z holes unchanged. Planned holes today are along Z |
| Rule packs (edge distance, spacing) | no: they refuse holes not along Z | none |
| Mock drawings (`synth.py`) | yes, from scripted data | none |
| Agent report and web UI | passed through; the change screen shows x and y | shows the corrected value |
| Onshape adapter | reports no holes | none |

**Stored values.** Nothing is migrated.

| Store | Holds it | What happens |
|---|---|---|
| Change requests: `impact_reports.report` | yes | A report made before the fix and approved after it can disagree with the fresh run. The request then becomes `stale`, nothing is saved, and the user is asked to analyze again. Finished reports keep the old number |
| Agent runs: LangGraph `checkpoints.sqlite3`, and the report in `execution_jobs.result` of workflow jobs | yes | Kept as history. A run paused before its inspection measures again. A run resumed between inspection and validation uses the saved number (matters only for holes along X or Y) |
| Replay records `idempotency/op_*.json` (`add_hole`) | yes | A replay of the same operation id returns the saved result, with the old number |
| Saved drawings (`.FCStd`) | no, only `hole_index` | Order is kept, so the index still means the same hole; positions are measured again on export |
| Revisions (`cad_revisions`) | no: the file and the validation checks | none |
| Caches | none exist for inspections | none |

### D-049 addendum 1 (2026-12-23): a hole's circle is matched by center and radius (F24 defect F33-CONCENTRIC)

**Status:** accepted by the owner (2026-12-23).

**Defect.** `_hole_in_view` matched a hole to a drawn circle by center only. A counterbore draws two circles with one center, so the 6 mm bore got the 12 mm circle. The value check refused the dimension ("shows 12.000 mm but the part measures 6.000 mm"), so no wrong drawing was written, but a drawing with such a view could not be exported.

**Decision.** The center and the radius must both match within `_CIRCLE_MATCH_MM` (0.05 part mm). If no circle does, the call is refused with the existing reason `hole_not_visible`; the nearest circle is never used instead.

**Who matches holes to the drawing:**

| Function | Used by | Rule |
|---|---|---|
| `_hole_in_view` | diameter and position dimensions, detail views | was center only; now center and radius |
| `_bore_wall` | depth dimensions | no circle: end points of the bore wall, which include the radius. Unchanged |
| `_section_plane`, `_section_data` | section views | no circle: the measured hole axis. Unchanged |
| `_marks_of_view` (stage d) | center marks | center and radius, the same tolerance |
| `center_mark_checks` (app, stage d) | check of the center marks | center within 0.05 sheet mm and radius within 1 % or 0.01 sheet mm, in the saved SVG |
| `detail_checks` (app) | check of a detail view | center and radius in the saved SVG, radius within 0.5 % or 0.01 sheet mm. Unchanged |

**Effect.** A bore that the view does not show (a counterbore cut from the far side) used to borrow the circle of the hole in front of it for its position dimensions. It is now refused. The dimension plan still asks for that hole, so such a view still cannot be exported: open issue F33-HIDDEN-HOLE.

### D-048 addendum 5 (2026-12-23): the DXF warns that it has no title block (F33-DXF-TITLE)

**Status:** accepted by the owner (2026-12-23): a warning code, an updated export report, and no native title block text yet. The names `DXF_OMITS_TITLE_BLOCK` and `report.dxf_title_block` were also accepted by the owner (2026-12-23).

Every DXF export carries the warning `DXF_OMITS_TITLE_BLOCK` and `report.dxf_title_block: false`, in both adapters. TechDraw writes the DXF; the app draws the title block, so it is in the SVG and PDF only.

### D-048 addendum 6 (2026-12-23): wait for TechDraw before closing a document with a detail view

**Status:** not approved as written (owner, 2026-12-23). Not built. The 0.5 s wait must not be built; the owner wants the crash investigated first, in an order the owner sets.

**Defect F33-DETAIL-CRASH** (real FreeCAD 1.1.4, Linux; also in `37c335f`). Adding dimensions to a sheet that already has a detail view ends in a segmentation fault or exit code 1, after the response was written. The app refuses the step ("FreeCAD reported success but exited abnormally"), so no wrong drawing is accepted, but the drawing cannot be finished in that order. Retries fail too.

| Tried in scratch copies of the runtime (`_run_modeling`, before `App.closeDocument`) | Result |
|---|---|
| As today, or without closing the document | crashes |
| Wait until the detail's visible edges can be read | crashes; they can be read at once |
| Wait 0.1 s, 0.3 s or 1 s | all steps succeed (one run each) |
| No wait, detail added after the dimensions | all steps succeed (one run) |

Cause, inferred from these results: TechDraw still works on the detail view in the background when the document closes or the process exits.

**Proposed, not approved.** `_run_modeling` waits 0.5 s before closing a document that has a `TechDraw::DrawViewDetail`. No "finished" signal was found, so this is a margin, not a guarantee; an abnormal exit stays refused. A real test adds the detail first and then the dimensions, repeated to check that it is stable.

**Investigation, steps 1 to 3 of the owner's order (2026-12-23). Findings only; no fix chosen, no product code changed.** Scripts: git-ignored `output/spike_f33/crash/`. FreeCAD 1.1.4 Snap, Linux.

- **Reproduced:** the flagship order failed 6 of 6, always at the second hole's diameter. That step replayed alone: 12 of 12. Trigger as first reported (**corrected in step 4 below: it is the number of objects, not the hole dimension**): the sheet has a detail view and already a hole dimension; then a length or diameter dimension, a note or a new view crashes (10 to 12 of each). No crash seen (0 of 10 to 12) with only overall dimensions present, or for a position dimension, center marks, title block or SVG export. That is timing, not safety: the worker was also running at close in the two cases of these that were sampled.
- **Where:** SIGSEGV in `TechDraw::DrawViewDetail::makeDetailShape`, called by `QtConcurrent::RunFunctionTaskBase<void>::run` on a Qt pool worker (FreeCAD's own handler; many traces are cut short because the process ends). No gdb trace: the Snap confinement was not worked around.
- **Still working at close: yes, measured.** `QThreadPool::activeThreadCount()` is 1 right after `openDocument`, after the save, and before the close. Opening a sheet with a detail starts the worker. Holding the close until the count is 0 (about 9 to 15 ms): 0 of 10 crashes, against 10 of 10 without. **Inferred, not proven:** `makeDetailShape` holds a pointer to the base view, which the closing document has already deleted.
- **(a) Pumping the Qt event loop is not a fix.** `FreeCADCmd` has no `QCoreApplication`. 1000 pumps without sleep: 20 of 20 crash, with or without an application created. It only "works" (0 of 20) when the loop lasts longer than the worker (54 and 83 ms), so it is a timed wait. Importing PySide6 just before the close, with no pump, also gives 0 of 20: a hidden wait.
- **(b) No setting that disables the thread was found.** `KeepPagesUpToDate`, `GlobalUpdateDrawings`, the page's `KeepUpdated`, and pool maximum 1 or 0 threads: 20 of 20 crash each. `CoarseView` looked good (0 of 20) only because it adds a recompute; saved in the file it crashes 20 of 20, and it turns circles into straight lines, so holes can no longer be dimensioned.
- **Side effect:** when a step is refused on such a sheet, the crash can come before the response is written, so the real reason is lost (`CAD_PROCESS_FAILED` instead).
- **Candidate for step 4, not tested as a fix:** Qt's `QThreadPool.globalInstance().waitForDone(timeout_ms)` or the active count, a real "no worker is running" signal, reachable from FreeCAD's bundled PySide6.

**Investigation, step 4 (2026-12-23, scratch copies only, owner-approved). The signal works. Not in the product; waits for the owner.**

- **Trigger, corrected.** The crash depends on how many objects the document holds, not on a hole dimension. Predicted from the C++ hash table growing at its 14th entry and reversing its order, then measured (5 runs each): detail added early, crash with 13 to 28 objects before the step, none with 6 to 12 or 29 to 33; detail added last, crash with 13, none with 11, 12, 14, 15. So detail-last sheets crash too. This supports the inferred cause (the base view is deleted before the detail while the worker still uses it); FreeCAD's source was not read or debugged.
- **Signal, 30 runs each** on three sheets that crash 30 of 30 as the product is today (flagship, detail first, detail last). Control, PySide6 imported early and no wait: 30 of 30 crash on each. `waitForDone` and the active count, called without any import: 0 of 30 at close, 0 of 30 right after open, on each sheet. `waitForDone` through PySide6: also 0 of 30, but the import alone outlasts the worker, so only the import-free runs prove the signal. That the PySide6 call really waits was shown with a busy worker: 500 ms.
- **Position.** After open is enough for steps on an existing detail, but not for `add_detail_view`: it starts a new worker, which still runs at close. Both positions are needed. Without a detail view no worker ran at close (two sheets, one with a section, 10 runs each).
- **Full shape in a scratch runtime** (wait after every open, before save and before every close; 5 open and 6 close sites). 19 operations, 2 sheets, 10 runs each: 0 crashes. The product crashes in 16 of the 19, including STEP export (4 of 10) and preview (2 of 10); refused steps lost their reason in every crash and keep it in the scratch version. Flagship build: 30 of 30 with the detail first, 30 of 30 with the detail last. Its SVG export is still refused for `views_no_overlap`, the known layout fault of the script.
- **Failure paths.** Timeout: `EXECUTION_TIMEOUT`, reason `techdraw_wait_timeout`, nothing saved. No PySide6 or no `waitForDone`: `CAPABILITY_UNSUPPORTED`, reason `techdraw_wait_unavailable`, nothing saved, also when adding the first detail; a sheet without a detail still works. After either, the document is not closed and the process ends by `os._exit(1)`, because closing would crash.
- **Cost** (median of 30, one at a time): 34 ms per dimension, 32 ms per note, 50 ms per SVG export on a sheet with a detail; 0 ms without one. Flagship build without exports: 9.4 s (detail first), 8.6 s (detail last), 3 runs each. This is not the official S9 number.

### D-048 addendum 7 (2026-12-23): the runtime waits for TechDraw's workers (fix of F33-DETAIL-CRASH)

**Status:** accepted by the owner (2026-12-23), including the 10 s limit. Replaces the 0.5 s wait proposed in addendum 6, which was never built.

1. **Rule.** For a document with a `TechDraw::DrawViewDetail`, the runtime calls Qt's `QThreadPool.globalInstance().waitForDone(10000)` after every open, before saving and before every close. All opens and closes go through `_open_document` and `_close_document`; a test refuses any other call. Other documents are not waited for and do not need PySide6.
2. **It is a real signal, not a sleep:** the call returns when no worker of the pool is running. It was proven without the PySide6 import, which would have hidden a delay (addendum 6, step 4).
3. **Fail closed.** Limit reached: `EXECUTION_TIMEOUT`, reason `techdraw_wait_timeout`. No PySide6 or no `waitForDone`: `CAPABILITY_UNSUPPORTED`, reason `techdraw_wait_unavailable`. Files written by the process are removed, the error is written, and the process ends without closing the document, because closing is what crashes.
4. **Trigger, corrected.** It depends on the **number of objects** in the document. The earlier claims, that the order "detail first" or an existing hole dimension causes it, were wrong. Detail added first: 13 to 28 objects before the step crash. Detail added last: 13 and 29 crash. Adding details last was never safe.
5. **Cause: still inferred.** The numbers fit a hash table that grows and reverses its order, so that the base view is deleted before the detail while the worker still uses it. FreeCAD's source was not read or debugged.
6. **Reach.** 16 of 19 operations tried on such sheets crashed at least sometimes, among them STEP export and preview, and a refused step could lose its real reason. After the change: none.
7. **Cost:** 32 to 50 ms per operation on a sheet with a detail view, none otherwise.
8. **Proof.** `tests/adapters/test_techdraw_wait_freecad.py`: exact object counts 12, 13, 14, 20, 28, 29, detail first and last. With the old runtime 9 of its 16 step cases fail, every 13-object case among them. Stress, outside the test set: `python scripts/stress_techdraw_wait.py` (30 runs on each of 3 sheets, 0 failed).

**Limits.** Linux and FreeCAD 1.1.4 only; Windows is not verified. The wait looks at the Qt that PySide6 uses, which must be the one TechDraw uses, as it is in this build.

### D-048 addendum 8 (2026-12-23): diameter labels keep clear, and a check says so (F33-LABEL-OVERLAP)

**Status:** accepted by the owner (2026-12-23), as built (`97b7309`), after looking at `before_step4.png` and `after_step4.png`.

1. **Placement.** In an F33 drawing (one with a title block, a section or a detail) a diameter label that meets a cutting-plane line, its arrows or letter, a detail circle's letter or another dimension label is moved: other angles around the hole first, then longer leaders. A label that is clear is not moved. (d) Among the free places, one that is clear of every line and text is preferred. F24 output is unchanged.
2. **Check, C14:** `dimension_labels_clear`, read from the saved SVG. `measured` lists the clashing group pairs. A clash is `warn`, never `fail`: the drawing is right but hard to read. Text widths are estimates (0.6 of the font size per character).
3. (d) `overall_status` now returns `warn` when a check warns and none fails. An export is refused on `fail` only.
4. **Limits.** The DXF has no such check: TechDraw places its text. Only diameter labels move. A label crossed by another **dimension's line** is not a clash under this rule: on the flagship sheet two vertical `10.00` labels are still crossed by the 70 mm dimension lines (F24 stacking; equal positions are dimensioned twice).

### D-048 addendum 9 (2026-12-23): how a drawing is built from a spec (Step 4 part 3)

**Status:** building it without a database is accepted by the owner (2026-12-23). The points below were chosen while building; the owner has not reviewed them.

1. `build.build_drawing` runs the registered operations through a `CADAdapter` and returns a `DrawingResult`. It saves nothing. Any refusal or failed check raises `CADError` with `details.stage`.
2. The source file's checksum is compared with the spec before and after the build; a difference is `CONFLICT` (`source_checksum`).
3. The adapter's own verdict is not enough: an export with no checks, or with any check other than `pass` or `warn`, is refused.
4. `auto` picks only scales below the smallest detail ratio, because a detail must be larger than the sheet scale.
5. The title block's `source_revision` is the source revision's id unless the person gives a readable one. A missing required field is refused by name.
6. A section always gets the depth dimension of the hole it was made for, compared with the part's measurement.
7. The mock now draws the isometric view at FreeCAD's size (it was 22 % too large).

### D-048 addendum 10 (2026-12-23): two Step 4 decisions

**Status:** accepted by the owner (2026-12-23).

1. The preview SVG of a drawing needs `artifact.download`, not the feature file's `document.read`. It gets its own ADR in step 5, when the route is built.
2. Grouped callouts (`4× Ø8`) get their own ADR after Step 4 and before F33 closes (Open issue F33-GROUPED-CALLOUTS).

### D-048 addendum 11 (2026-12-23): only `fail` refuses a drawing export

**Status:** accepted by the owner (2026-12-23, change d of the Step 4 plan). Contracts 1.19 (C13, C14).

A drawing with a check at `warn` is right but needs a look, so its file is written and the report says `warn`. A check at `fail` refuses the export and leaves no file. This writes down what addendum 8 point 3 built. Tests: `test_export_is_refused_only_on_fail` (mock), `test_export_with_a_warning_is_written` and `test_export_with_a_failed_check_leaves_no_file` (FreeCAD).

## D-050 A hole the chosen views cannot show is a declared skip (F33-HIDDEN-HOLE)

**Status:** accepted by the owner (2026-12-23): a declared skip with a reason in the plan, the export report and a warning; the app proposes the view that would show the hole; only declared skips pass, any other missing dimension fails. The points marked (d), chosen while building, were also accepted by the owner (2026-12-23).

- (d) **Measured, C15 additive:** `body.holes[].visible_from`, for example `["+z", "-z"]`: the sides from which the hole is seen as a full circle. The runtime (`_holes_with_sides`) sends 12 lines outward from the rim of each end; none may meet material. Only holes along X, Y or Z, and the first 16. Without the key nothing is treated as hidden, so older data behaves as before.
- **Plan:** a hole that the view along its axis cannot show is in `skipped` with the reason and what to add. There is no view from below or behind, so that is the left view for a hole open to -X, else a section through it.
- **Proposal:** `propose_views` returns the same as a proposal; (d) new kind `view`.
- (d) **Warning** `DRAWING_OMITS_HOLES`: every hole of the plan without dimensions, with its reason. This also covers holes that were skipped without a warning before (side holes, more than 16).
- (d) **Check, C14** `hole_<k>_hidden`: declared from rays on the solid; checked against the circles in the saved SVG, which come from TechDraw's own hidden-line removal. A drawn circle with that center and diameter fails the export. Limit: a boss with exactly the same axis and diameter in front of the hole also fails it (safe side).

## D-051 Drawings in the database: document type, spec and link (migration 0009)

**Status:** Accepted by the owner as built (2026-12-23), with two additions: rolling back a drawing is refused with a clear error (point 5), and `document_type` comes from the measured solid count (point 7). Contracts 1.20 (C4, C22); the additions are in 1.21.

- **Type.** `cad_documents.document_type` is `part | drawing | assembly | unknown`. Every existing row becomes `unknown`: any `.FCStd` can be uploaded, so a stored document may be an assembly, and the rows do not say. This replaces the feature file's backfill `part`.
- **One transaction.** `DbRevisionStore.init_document` and `promote` take `drawing=DrawingSave(spec, scale)`. Revision, spec row and link are committed together; a failure at any point leaves no row and no file.
- **Ordinary saves are unchanged.** `tests/unit/test_revision_store_unchanged.py` was committed first (`dc15d2a`), green on the old store, and passes unedited on the new one.
- **No rebuild.** The column is added and dropped with plain SQL that SQLite (3.35 or newer) and PostgreSQL run in place. Alembic's batch mode would rebuild `cad_documents` while `cad_revisions` points at it.
- **A drawing is never without its spec.** A document of type `drawing` refuses a promote, an overwrite and, until rollback copies the spec and the link, a rollback (`INVALID_OPERATION`, `drawing_needs_spec`): "A drawing cannot be rolled back yet. Make a new drawing from the part revision you want." No revision, row or file is created (`test_rolling_back_a_drawing_is_refused_and_creates_no_revision`). **Superseded for rollback by D-054 (part 6):** a rollback now copies the spec and the link. Promote and overwrite are still refused.
- **A failed drawing cannot be saved with an override reason.** The override stays for parts.
- **`part` comes from a measurement (owner).** A new document is `part` when its report measured exactly one solid (`exp_solid_count`, else the last `solid_count`), and `unknown` otherwise: several solids, none, not measured. `assembly` is never written by a guess. This covers agent runs and STEP or IGES imports. An uploaded `.FCStd` is not measured on import, so it stays `unknown`. Existing documents keep their type.
- **Downgrade** drops both tables and the column. Documents, revisions and files stay; drawings then look like ordinary documents, and after a new upgrade they are `unknown`.

## D-052 The preview of a drawing needs `artifact.download`

**Status:** Accepted by the owner (2026-12-23). Contracts 1.21 (C11, C22).

- **Context.** The F33 feature file gave `GET /{drawing}/sheet/preview.svg` the permission `document.read`. The route returns the bytes of a stored file. The F17 rule (D-028, D-029) is that file bytes need project scope, a download permission, a path inside the workspace and a matching checksum.
- **Decision.** The preview needs `artifact.download`, like every other stored preview. `GET /sheet`, which returns data and no file, stays `document.read`.
- **How it is served.** The file is found by an id the server generated, never by a name from the request. Its SHA-256 is compared with the one in the revision's report before a byte is sent; a missing or changed file is `INTERNAL_ERROR` with reason `CHECKSUM_MISMATCH`. Headers: `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; sandbox`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-cache`.
- **Consequences.** Every role has both permissions today, so nobody loses access. If downloads are ever taken from a role, that role also stops seeing drawing previews.

## D-053 Drawings are built by a job, `drawing_build`

**Status:** Accepted by the owner as built (2026-12-23), the points marked (d) included, with one addition: the measurement in the options request gets a cap on simultaneous measurements and a clear error on timeout. Contracts 1.21 and 1.22 (C10, C11, C22).

- **Permissions.** `drawing.create` and `drawing.edit` for engineer, admin and owner. `drawing.edit` has no route until part 6.
- **Job.** Kind `drawing_build`, no agent and no approval pause. One `progress` event before each stage; cancel and timeout are looked at before each stage, and a running CAD process is killed. Nothing is retried.
- **Nothing is saved early.** The build runs in an empty workspace of its own with its own adapter. Only a build whose checks are `pass` or `warn` reaches the store. The workspace is always removed, and so is a preview whose revision was not saved.
- (d) **Checked before queueing.** Spec, title block, notes, drawing name, source and the adapter's capabilities are checked in the request, so a bad request gives 422, 404 or 409 and no job. What only the build can find (a view that does not fit, a failed check) is on the job.
- (d) **Where the drawn data is.** Views, dimensions, positions and the preview's id and checksum are in the revision's stored report; the preview file is `artifacts/<project>/sheets/art_….svg`.
- **Limits of that measurement (owner's addition, built with part 6).** At most two parts are measured at the same time (`ApiRuntime.measure_slots`); another request waits up to 5 s and then gets `RATE_LIMITED` (429, retryable). One measurement may take 30 s in all, not per CAD call; then its process is killed and the answer is `EXECUTION_TIMEOUT` (504, retryable) with the limit in the message. Two requests for one revision measure it once. A layout edit measures through the same path. Tests: `tests/api/test_drawing_measure.py`.
- (d) **Options measure the part in the request.** The result is kept in memory per revision and adapter, because a revision never changes.
- **Queue fix.** The first job after a server start was submitted twice (by `recover` and by its caller). The second run could not claim the job but took away its cancel token, so a cancel did not stop the CAD process. Each run now adds and removes only its own token. This was so for every job kind, not only drawings.
- **Test adapter.** `MockAdapter(writes_files=True)` writes its simulated files, so the job can be tested without FreeCAD. The default is unchanged.

## D-054 Changing, exporting and rolling back a drawing

**Status:** accepted by the owner (2026-12-23) as built, the points marked (d) included, with one change: a new scale keeps the views a person placed (see "A new scale" below). Step 4 part 6 had been approved with seven conditions (bounds of the patch, warnings, tests, rollback). Contracts 1.22 and 1.23 (C10, C11, C12, C22).

- **Layout edit.** `PUT /{drawing}/layout` takes a `LayoutPatch` and queues a `drawing_build` job that saves the next revision of the drawing. The edit is a person's own change, so applying it is the approval (C12). No stored revision changes.
- **It draws the same part revision.** The new drawing is made from the part revision the drawing already had, never from the part's head. It can therefore be `stale` from the start.
- **Base revision.** `base_revision_id` must be the current one in the request and again when the job saves (`promote` compares it under the document lock). Both are `CONFLICT`; the job then saves nothing.
- **Bounds.** Scale only from `STANDARD_SCALES` (`auto` is refused too); at least one view visible; at most 10 notes of 200 characters; title fields up to 120 characters. A position outside the sheet, or on another view, is refused with the view's name and never clamped. All of this is refused in the request, before a job exists.
- (d) **What the change does not name stays as drawn.** The new spec carries the drawn scale and the drawn positions, also when the old one said `auto`: moving or hiding one view never rescales or moves the others.
- **A new scale (owner's change, 2026-12-23; before, it placed all views again).** The views the app placed are placed again. A view a person placed, in this change or an earlier one, stays where it is, as with the notes rule. When the layout does not fit at the new scale, the change is refused and the message names the views placed by hand; `null` as the position gives a view back to the app.
- (e) **Projection views line up.** Accepted by the owner (2026-12-23). The front, top and side views of one projection always line up. When one of them has a given position, the app has exactly one place for the others and looks for no other; if that place is outside the sheet or on another view, or a given position is on the wrong side for the projection, the layout is refused (`view_outside_sheet`, `views_overlap`, `views_do_not_fit`), and the message names the view that leaves them only that place (`in line with v_top`). The rule is in `sheet_layout.py`, so it holds for new drawings with given positions too. Two such views that a person placed out of line with each other are not moved.
- (d) **More notes need room.** They make the area for views smaller, and the app itself puts views at its edge. A view the app placed is then placed again and named in `placed_again`. A view a person placed is not moved: the change is refused. Which views a person placed is in the stored report (`sheet.placed`).
- (d) **Hidden views.** A hidden view leaves the spec. Shown again, it gets the newest definition it had in any revision of the drawing. Hiding the base view of a visible section or detail is refused.
- **Exports.** The existing export route makes PDF, SVG and DXF of a drawing on demand from the stored native file; the adapter reads each file back and a file with a failed check is not kept. FCStd is the stored revision. A drawing gives no STEP, IGES or STL, a part no PDF, SVG or DXF (`EXPORT_UNSUPPORTED`).
- **Warnings.** Every export answer has all warnings: `DXF_OMITS_DIMENSIONS`, `DXF_OMITS_TITLE_BLOCK`, `DXF_OMITS_CENTER_MARKS`, `DRAWING_OMITS_HOLES`, and `DRAWING_SOURCE_CHANGED` with `stale: true` when the part changed. (d) A part that no longer exists uses the same code; the message and `stale_reason: source_missing` say so.
- (d) **`Idempotency-Key` on the export route**, for every format. A replay returns the first answer, `stale` included.
- **Rollback.** A rollback of a drawing copies the spec row and the link, in the transaction of the new revision. (d) It also copies the stored report, because the sheet view, the checks and the preview are read from it; both revisions then use one preview file. (d) When the part no longer exists, a rollback and a layout edit are refused (`DOCUMENT_NOT_FOUND`); exports still work.

## D-055 CH-3: a rollback stores its `Idempotency-Key` under a fixed scope
Status: approved by the owner (2026-12-23) · Chore: CH-3, branch `chore/CH-3-idempotency-scope` from `main`. The numbers D-044 to D-054 are used on branches that are not on `main` yet.
Context: a rollback stored its key under the scope `rollback:<document name>`, and `idempotency_records.scope` is `VARCHAR(32)`. On PostgreSQL a name of 24 characters or more failed when the key was written, which is after the rollback was saved: the answer was 500 `INTERNAL_ERROR`, and every retry added another revision. SQLite does not check the length. Reproduced on postgres:16.
Decision:
- The scope is the fixed word `rollback`; the document name is in the fingerprint. No migration, no contract change: C11 already says that a key belongs to the project and that another request with it is a `CONFLICT`. The same key with another document name is now that conflict; before, it was accepted.
- Keys stored under the old scope still count (`OldScope`). The same rollback is replayed, any other use of the key is a `CONFLICT`. If one old key was used for two documents, each document gets its own first answer. This lookup may be removed when no old rows are left; keys do not expire today.
- `run_once` refuses a scope longer than the column with `ValueError` before the work starts, on every database. A test reads the code and fails when a scope is not a fixed word.
**Limit:** a rollback that failed with 500 before the fix stored no key. A retry of such a call after the fix is a new request and adds one revision, once.
**Not solved, not part of CH-3:** `run_once` still writes the key after the work. A crash between the two, or two calls with one key at the same moment, can do the work twice. This holds for every action that uses it.

## D-056 Grouped hole callouts (`4× Ø8`)

**Status:** accepted by the owner (2026-12-23), with three changes, which are in the text: the answers under "Operation" and "Existing drawings", the origin of the 16-hole limit, and the limit of `callout_count_<id>`. Closes F33-GROUPED-CALLOUTS. Contracts 1.24.

**Context.** The flagship sheet has 15 dimensions: `Ø8.00` four times and every hole position twice. Grouped it has 8. The unused planner of stage 2f states false counts: it merges a blind hole into `4×` and writes `16×` for a part with 20 holes; it also repeats equal positions.

1. **Operation (C5).** `add_dimension` takes an optional `hole_indexes` (1 to 16 different indexes) for the kinds `diameter` and `position`, instead of `hole_index`. The count is measured, never given by the caller: every listed hole is looked up in the part and in the view. The call is refused when a hole does not exist, is not visible as a circle in the view, or differs from the first one in diameter, depth, or (for a position) in the coordinate, by more than 0.01 mm. The owner accepts this instead of a plain count field.
2. **Drawing data (C15), additive.** A dimension has optional `hole_indexes` and `count` (the number of holes measured). Without them everything is as before. The text of a diameter with `count` is `4× Ø8` (ISO) or `4X Ø8` (ASME), `Ø8` for one hole, rounded to 2 decimals without trailing zeros. Lengths and positions stay `120.00`.
3. **Planner.** One callout for holes with the same view, diameter, state (through or blind) and, when blind, depth. Each equal position is drawn once per axis. The build, the export check and the drawing options use this one planner. Only holes along Z, as before; holes on side faces are a separate later step on the F33 close-out list.
4. **The 16-hole limit.** It comes from the F24 spec ("one diameter and one X and Y position each, up to 16 holes"): a choice for a readable sheet, not a limit of measuring (`MAX_HOLES_DIMENSIONED`). `inspect_shape` and `inspect_document` return every hole with its position, diameter and depth. But `visible_from` (D-050) is measured for the first 16 only, and the inspection did not say so. Now it does: `body.holes_truncated: {field: "visible_from", measured, total}`, absent when nothing is left out. What was not measured stays unknown. The drawing options show the limit and the truncation. A group with a hole beyond the limit gets no callout, because its count would be wrong; its holes are listed as skipped with the reason.
5. **DXF.** TechDraw's headless writer keeps the prefix (measured on FreeCAD 1.1.4), so the count must be in the DXF, and the check says so. TechDraw writes UTF-8 into a file that declares `ANSI_1252` (R14), so `×` and `Ø` would be read as `Ã—` and `Ã˜`. The callouts are therefore written with the DXF codes `\U+00D7` and `%%c`, in memory at export; the stored file keeps the plain text. The re-read never takes the number of holes for a dimension. Notes and older drawings have the same encoding problem: Open issue F33-DXF-CODEPAGE.
6. **Sheet.** Grouping alone does not clear the labels: the 70 mm line would still run through the `10.00` label. On a grouped drawing the shorter dimension is nearer the part, vertical dimension lines have more room between them, and a label that does not fit between its extension lines moves beside its line. `dimension_labels_clear` also counts a dimension's line through another dimension's label; still `warn`.
7. **Check (C14) `callout_count_<id>`:** the circles with the callout's diameter at the holes' places, found in the saved SVG, are as many as the callout says; else `fail`. **It is not fully independent:** the circles come from TechDraw's own projection, but where to look and what diameter to expect come from the same measured holes the planner reads. A hole that the measurement misses or merges is missed by both.
8. **Existing drawings.** No migration. A drawing is grouped when a stored dimension has `hole_indexes`; any other drawing is checked against the old plan and drawn as before, so its files do not change. A rollback copies the old drawing. **A layout edit of an old drawing switches it to grouped callouts.** This is an explicit exception to D-054 ("what the change does not name stays as drawn"), and the answer of the edit carries the warning `DIMENSIONS_REGROUPED`.
9. **Limits.** Two bores on one axis are measured as one hole and count as one (F33-HOLE-MERGE, CH-2). A counterbore is not named in the callout (F33-INSP-1).

**As built: accepted by the owner (2026-12-23)**, after looking at `before.png`, `after.png` and `after_asme.png`. Where the code is more exact than the text above:
- Point 1: a `diameter` compares diameter and depth; a `position` compares only the coordinate, so holes of different diameters may share one position. Two listed holes that are the same circle in the view are refused.
- Point 3: through and blind are told apart by `visible_from` when it was measured. The depth is always compared, also for through holes, so holes through places of different thickness get separate callouts. The unused planner of stage 2f groups with the same function.
- Point 4: the **group** is listed as skipped (`hole_group_<n>`, with the reason), not each of its holes; the positions of its first 16 holes are still drawn.
- Point 6: horizontal dimensions stay 7 mm apart, vertical ones are 15 mm apart (more for texts above `999.99`), and the layout keeps that room, so a sheet with many rows of holes may get a smaller scale than before. A text that does not fit stands left of or below its line.
- Point 7: a second check, `dimension_holes_<id>`, compares **which** holes a grouped dimension stands for with the plan made again from the measured part. The count alone would accept a callout for the wrong four holes.
- Found on the way: a third-angle sheet with an isometric view and notes could be refused, because the layout rounds a center to 0.001 mm and the guard for the notes allowed 0.000001 mm. The guard now allows 0.001 mm.

## D-057 First-angle for ISO drawings, and every new sheet states its projection (K-2)

**Status:** accepted by the owner (2026-12-23), with the label on plain sheets, the refusal of a mismatch and six additions. Closes F33-K2. Contracts 1.25. The reference `tests/fixtures/drawings/flagship_plate.svg` was replaced by the first-angle sheet on 2026-12-23, after the owner looked at the before and after.

**Context.** Audit K-2: an ISO sheet was laid out third-angle and did not say so. Drawings made in the app were already right (stated, suggested, checked). What was left: `layout_views` drew third-angle whatever was asked, plain sheets (without a title block) printed no projection, and a plain sheet that stated first-angle but was drawn third-angle was exported with `pass` (reproduced on FreeCAD).

1. **Default.** `standards.default_projection`: ISO first-angle, ASME third-angle. It is a suggestion for a person (drawing options). A request still has to state its projection; nothing fills it in.
2. **F24 shim.** `layout_views` and `auto_scale` have a required `projection`. Asked for third-angle, `layout_views` gives the F24 positions. The automatic scale did not depend on the projection in 2160 cases tried.
3. **`projection_stated` (C15), additive.** True when the document records its projection (every drawing since D-048), false for older data. `projection` keeps its default third-angle for reading old data: that is what F24 drew.
4. **Label.** A plain sheet with `projection_stated` prints `FIRST ANGLE PROJECTION` or `THIRD ANGLE PROJECTION` under the sheet size. The owner accepts the text label for F33; the graphic symbol stays open and unverified against the standard (F33-SYMBOL).
5. **Refusal.** `projection_arrangement` now also runs on plain sheets with `projection_stated`; a mismatch fails the export. With a right and a left view it checks both, also on app sheets. The error names the stated and the drawn projection, each view with its place, and what to do. ASME is never told to use first-angle.
6. **DXF.** TechDraw's DXF does not have the label. A plain sheet gets the warning `DXF_OMITS_PROJECTION`, which names the projection. With a title block `DXF_OMITS_TITLE_BLOCK` covers it.

**Pinned by hash, must not change:**
- F24 data without `projection_stated`: SVG and PDF of two sheets, hashes made by the code of `F32-done` (`tests/unit/test_drawing_projection.py`).
- An F33 sheet from before grouped callouts: SVG and PDF, made by `8138b69` (`tests/unit/test_drawing_callouts.py`).
- The app flagship, first-angle and third-angle: SVG, made by `a2cd022` (`tests/unit/test_drawing_projection.py`).
- The F24 shim is pinned by its hand-calculated third-angle positions (`tests/unit/test_drawing_layout.py`), not by a hash of its own; the F24 hashes above are drawn at its positions.

**Changes by design:**
- A plain sheet that records its projection: the label is added. In a FreeCAD test this line is the only difference from the same sheet without a record.
- `examples/drawing_roundtrip`: first-angle, so its views change places and it has the label.
- `tests/fixtures/drawings/flagship_plate.svg`: replaced, now first-angle with the label (made by FreeCAD). No test reads it. Asked for third-angle, today's code draws the old one the same except for the file checksum and the label.

**Stored drawings.** No migration, no file rewritten, revisions keep their stored previews. A plain drawing with a record gets the label at its next export, and is refused there when its views do not match.

## D-058 View frames in the sheet, and the source part in the document list (web step 1)

**Status:** accepted by the owner (2026-12-23): decisions A, B and C of the web plan. The field names and what is written for older drawings are details of the build. Contracts 1.26, additive.

**Context.** The layout editor must draw a frame for each view and check it before Apply. `GET /sheet` had only the view centers. And no route said which drawings belong to a part.

1. **A, view frames.** `GET /sheet` adds `layout_frames` (per view: `size_mm`, and `room_mm`, what its dimensions and labels need on each side) and `layout_area` (where views may go). They are the numbers the server's own layout check used. The rules: a frame with its room lies inside the area; two frames without their room do not overlap. The server still checks every change.
2. **From the stored report.** The build writes them with the revision; `GET /sheet` never measures the part. So a stale drawing, or one whose part was deleted, returns them too. A rollback copies them.
3. **Drawings saved before** have `null` for both, nothing is computed later. Their layout can still be changed with numbers, and the new revision has frames.
4. **B, source part.** Each document in the list, and `GET /{name}`, has `source_document`: the part's name for a drawing, else `null`. It is read from the drawing spec of the current revision, inside the project's scope, so another organization's documents cannot appear (tested with equal names, and with the other's revision id).
5. **C, projection as text.** The wizard shows `First-angle` or `Third-angle` as text. The graphic symbol stays open (F33-SYMBOL).
6. **Preview, required by the owner for step 2.** The web shows a preview only in an `<img>` from a `data:` address, never as inline SVG, `<object>` or `<iframe>`. A Playwright test with markup in a title and in a note must prove that nothing runs.

### D-058 addendum 1: the web plan, and how the preview is shown

**Status:** the web plan is accepted by the owner (2026-12-23) with eight changes, all in `features/F33_web-plan.md`; steps 1 and 2 are approved to build, steps 3 to 6 are not. The points marked (d) are details of the build.

1. **Where the image comes from.** The page fetches the preview with the sign-in token, and shows the bytes in an `<img>` from a `data:` address. Not `blob:`: opened in its own tab, such an image runs with the app's origin. The route's own CSP does not cover bytes the page fetched.
2. **The checksum** finds bytes damaged on the way. It does not protect against a lying server, which sends both the file and the checksum. (d) Where the browser cannot compute it (no HTTPS, not this computer) the image is shown with a note.
3. **Proof.** A Playwright test draws a sheet with markup in the title and in a note. A second one serves a preview with a live script, an `onload`, an outside image and a frame; its control puts the same file inline into a page, where it does run and does load. In the drawing page nothing runs, nothing is requested, no tab opens.
4. **Exports (step 3)** are fetched as bytes and saved as a file; an SVG is never opened in a tab.
5. (d) **The drawing page is read only and the same for every role.** An older revision can be shown. A part's page lists its drawings; the STEP, IGES and STL panel is not shown for a drawing.
6. **The step 2 pictures are accepted by the owner** (2026-12-23). They are not baselines yet.

## D-059 A new drawing dimensions up to 32 holes, and every drawing remembers its limit (F33-HOLE-LIMIT)

**Status:** accepted by the owner (2026-12-23): points 1 to 4. The points marked (d) are details of the build. Contracts 1.27, additive.

**Context.** The limit of 16 came from the F24 spec, for a readable sheet. A plate with 20 equal holes got no diameter at all, because a count of 16 would be wrong (D-056). An export plans a stored drawing again, so a new limit for all would refuse the export of old drawings.

1. **32 for a new drawing** (`MAX_HOLES_DIMENSIONED`). The server sets it; a request cannot choose it. The inspection measures `visible_from` for 32 holes.
2. **Each drawing stores its limit:** `hole_limit` in the DrawingSpec, in the drawing document and in the drawing data.
3. **No stored limit means 16**, for ever. Such a drawing exports exactly as before, and a layout edit keeps the limit.
4. **The options say it:** `part.holes_dimensioned_max` is 32.
5. (d) **Old facts for old drawings.** The measurement now knows the open sides of holes 17 to 32. That could change which holes an old drawing counts as equal or hidden, so everything beyond a drawing's own limit is left out before it is planned or checked (`within_hole_limit`), and its export measures only that many.
6. (d) **Hashes.** A spec with limit 16 leaves the field out of its hash, so the hash of every stored spec stays valid.
7. (d) `create_drawing` without `hole_limit` stores none, so it means 16. The app always sends it.

**Proof.** `tests/fixtures/drawings/limit16` is a drawing saved by FreeCAD 1.1.4 with commit `48bd385`, before this change. Its SVG, PDF and DXF, report, checks and warnings are the same, compared by hash; building its spec again gives the same SVG. With another FreeCAD version the hashes may differ. The options for a part with 32 holes took 1.7 s on FreeCAD (allowed: 30 s, test limit: 10 s).

**Not solved.** More than 32 equal holes still give no callout, only the warning. A higher limit needs a faster side check first (F33-FAST-SIDES). The callout text can touch the next hole (F33-CALLOUT-PLACE).

## D-060 Hole callouts stand outside the part (F33-CALLOUT-PLACE)

**Status:** accepted by the owner (2026-12-23): points 1 to 4, and the pictures `after_plate20.png` and `after_flagship.png`. `hole_limit` (D-059) stays as it is. The points marked (d) are details of the build. Contracts 1.28, additive.

**Context.** A callout stood 6 mm right of its first hole, inside the part. On the 20-hole plate `20× Ø8` touched the next hole, and `dimension_labels_clear` passed, because it compared texts only with texts and dimension lines.

1. **Place.** The text goes outside the box of its view (right, above or left), with a leader to the rim of one hole of the group. It meets no hole, no edge and no other text. The leader takes the way that crosses the fewest lines (one, the outline, cannot be avoided), so it goes round other holes when it can.
2. **Check.** `dimension_labels_clear` also compares every dimension text with the edges and circles of all views. Still `warn`. A callout without a clear place stays beside its hole and is reported.
3. **Old drawings keep their look and their checks.** Nothing is migrated; a layout edit keeps the old look too.
4. **One stored `layout_rules` number instead of a field per change.** Something must be stored, because a sheet is drawn again at every export. A field such as `callouts_outside` would do for this change, but the next change of the look needs another one, and then every mix of fields must be tested. One number means one known look: 1 is the look before this decision and of every drawing that stores none, 2 is this decision, the next change is 3. Today both cost the same: one field. `hole_limit` (D-059) stays a field of its own, because it is a quantity that the options show, not a look. Not built: any way to choose or change the number of an existing drawing.
5. (d) The leader goes to the hole nearest the right side of the view; that hole comes first in `hole_indexes`.
6. (d) The layout reserves the width of the longest callout right of the view, so a new drawing with long callouts may get a smaller scale.
7. (d) **DXF.** TechDraw writes the DXF and draws no leader for a diameter. So the app works out the places from a first run and FreeCAD writes the file in a second one, with the text moved and the leader drawn as cosmetic lines, only in memory. A DXF of a new drawing with callouts therefore takes one more FreeCAD start.

**Proof.** `tests/fixtures/drawings/rules1` holds two drawings saved by FreeCAD 1.1.4 with commit `b655bf5` (20-hole plate, flagship): SVG, PDF and DXF are the same by hash, and so is the SVG of a sheet built again from the old spec. With another FreeCAD version the hashes may differ.

**Found on the way, not changed.** In the DXF the other dimension texts (sizes, depths) all stand at the center of their view, on top of each other and of the part: TechDraw's default, since F33 stage a3. The values are right. Open issue F33-DXF-TEXT.

## D-061 Dimension texts of the DXF stand where the sheet has them (F33-DXF-TEXT)

**Status:** accepted by the owner (2026-12-23) for its scope, after looking at the before and after pictures of the flagship plate and the 20-hole plate: text size and placement, notes no longer overlap. What the DXF still lacks is D-062. The points marked (d) are details of the build. Contracts 1.29, additive.

**Context.** TechDraw writes the DXF. The app never told it where a size goes, so every size and depth stood at the center of its view, on the part and on each other. Notes were 5 mm high and 4 mm apart, centered on one point, so two notes overlapped. A DXF text height is that of a capital, so texts were also about 1.4 times as large as on the sheet.

1. **Place.** In the DXF each dimension text, dimension line and note stands where the SVG has it, as large as there. No text lies on another.
2. **New drawings only:** `layout_rules` 3. Drawings with 1 or 2 export exactly as before. The SVG and PDF are the same with 2 and 3.
3. **No new dependency.** Values, DIMENSION entities and layers stay as TechDraw writes them (`120`, not `120.00`).
4. (d) TechDraw takes one point per dimension: line and text move together, and the text stands on its line. So the second FreeCAD run (D-060 point 7) puts the dimension lines in place, and the app then corrects the text points in the finished file (`dxf.place_texts`). Only coordinates, text heights, note alignment and the flag "text placed by hand" change. A drawing with sizes but no callout now also takes a second FreeCAD start.
5. (d) TechDraw draws the line 5 mm from the point, on a side given by the order of the two measured corners. This is fixed in its code, not documented; the new check `dxf_text_places` (`warn`) reads the saved file and reports a text or line that is elsewhere, so another FreeCAD version cannot change it unseen.
6. (d) With 3, `dimension_labels_clear` also runs for a DXF.

**Not changed.** Hole position dimensions, title block, captions, section lines and center marks are still not in the DXF; the export says so. A CAD program that draws a dimension again uses its own style.

**Proof.** `tests/fixtures/drawings/rules2`: two drawings saved with commit `81713d4`; SVG, PDF and DXF are the same by hash. The tests of new drawings read the DXF of real FreeCAD back: positions, overlaps (each character counted as wide as a capital is high), values.

## D-062 The DXF export names the view graphics it lacks (F33-DXF-OMISSIONS)

**Status:** built as the owner directed (2026-12-23): warnings only, no change to the exported file. The names of the code and the report field are details of the build. Contracts 1.30, additive.

**Context.** The owner compared the DXF with the SVG. Read back from real FreeCAD files of the flagship and the 20-hole plate:

- Missing with a warning already: hole position dimensions (`DXF_OMITS_DIMENSIONS`), center marks (`DXF_OMITS_CENTER_MARKS`), title block (`DXF_OMITS_TITLE_BLOCK`).
- Missing without any warning: view labels (with the scale of a detail view), section hatch, cutting-plane line, detail circle. The app draws them; TechDraw writes the DXF.
- **Not missing:** the leader of the hole callout. TechDraw writes it as three loose lines on the layer of the view, not in the dimension's block, where the line has length zero. Its tip is on the hole's edge.

1. A DXF export has the warning `DXF_OMITS_VIEW_GRAPHICS` and `report.dxf_omitted_view_graphics` (`<view>:label|hatch|cut_line|detail_circle`), derived from the drawing model, in both adapters. The message names only what this drawing has, with its views.
2. `limits.loses` of the DXF names the four as well.
3. The file does not change, for old and new drawings. The warning is about the file, so the export of an old drawing has it too; its bytes are as before (`tests/fixtures/drawings/rules2`, by hash).

**Logged, not built** (they need another file): thin arrowheads outside the span, and hidden edges drawn as solid lines (F33-DXF-ARROWS, F33-DXF-HIDDEN).

## D-063 The DXF export warns that hidden edges are solid (F33-DXF-HIDDEN)

**Status:** decided by the owner (2026-12-24): a warning now, no change to the DXF; dashed lines stay a logged issue. The names of the code and the report field are details of the build. Contracts 1.31, additive.

**Context.** TechDraw writes the hidden edges of a view on the same layer as the visible ones, and the file defines only the line type CONTINUOUS. A person reading the DXF takes them for visible edges.

1. A DXF export of a drawing with hidden edges has the warning `DXF_HIDDEN_EDGES_SOLID` and `report.dxf_solid_hidden_edges` (the view ids), in both adapters. Without hidden edges there is neither.
2. A view counts when the drawing has hidden edges in it, not when they were only asked for. FreeCAD also reports the lower outline of a plate as hidden in its top view; the SVG has those lines too, so the warning names that view.
3. The file does not change. As in D-062, the export of an old drawing has the warning, and its bytes are as before.
4. Wording (owner, 2026-12-24): the message names the views that draw hidden edges as solid lines and gives, for a top view, the cause: the outline of the underside. It says "the usual cause", because a top view can also have hidden pockets or holes. The sentence is there when the view id is `top`, the id the app gives a top view; a caller of the API who names it otherwise gets the message without it. No code, field or rule changes, so no contract version.

## D-064 Wording of the drawing warnings and the wizard
**Status:** decided by the owner (2026-12-24) with the acceptance of web steps 3 and 4. Texts and layout only: no code, field, rule or file changes, so no contract version.
1. A warning says the number and the reason in plain words. Ids come last, after `Ids:`; the page shows them behind "Show ids". Another client of the API still gets every id.
2. The reasons stored in a drawing (`skipped[].reason`) keep their text, because they are part of saved reports. The warning and the page put them into plain words. A drawing saved before keeps the warning text stored with it until it is made again.
3. `Checks of the drawing: N of N passed`. The wizard says that the drawing will still be made when the person leaves the page.
4. A field shows an error only when it was wrong at the moment Next was pressed. Before, a note added after a failed Next was marked at once.
5. A note is typed in a field of several lines and stays one line of the sheet: a line break becomes a space.

## D-065 Plain words when a layout is refused; positions are stored to 0.001 mm
**Status:** wording decided by the owner (2026-12-24). Texts only: no error code, reason, field or rule changes, so no contract version.
1. A refused layout says which views are concerned, by the name on the sheet ("the isometric and top views", "section A"), and what to do: "The isometric and top views overlap. Move one of them, or let the app place it." The texts are in `engineering/drawing_engine/refusals.py`. A view placed by hand in an earlier revision is named after that ("The app does not move what a person has placed"); one moved by the same change is not.
2. `details.reason` (`views_overlap`, `view_outside_sheet`, `views_do_not_fit`, `unknown_view`, `base_view_hidden`, `no_change`), `details.views` and `details.placed` stay as they were. **Consequence:** the HTTP error envelope has four fields and no `details` (C1, C11), so a caller of `PUT /layout` could read the reason only inside the old text and now sees `INVALID_PARAMETERS` and the sentence. A failed job still stores `details`. Sending the reason in the envelope would be a contract change and is not done.
3. The same texts appear when a new drawing is given positions that do not fit. The message of `projection_arrangement` (D-057) stays: it is a check of the finished sheet.
4. **Rounding, existing behavior written down:** the center of every view, also one a person typed, is stored rounded to 0.001 mm. It is done in `_place` in `engineering/drawing_engine/sheet_layout.py` (`round(centers[v.id][0], 3)`). Until now only D-057's notes mentioned it.

## D-066 The FreeCAD file of a drawing carries the drawing's own title block (F33-NATIVE-TITLE)
**Status:** accepted by the owner (2026-12-24), with the warning code of point 4. Contracts 1.32, additive. PDF, SVG and DXF do not change.

**Context.** The runtime put a sheet template of FreeCAD on the page. Its title block has sample texts (a material, `ISO 2768-m`, names) that looked like values of the drawing, and a first-angle symbol drawn into the picture, also on a third-angle sheet. An ASME sheet got the A4 default, without a title block, for every size.

1. The runtime writes its own template, `cadstudio_sheet.svg`: frame, labels and footer of the PDF, and one empty `freecad:editable` cell per field, named like the field. It has no sample value and no symbol; the projection is written in words. The size is that of the sheet, ISO and ASME.
2. `set_title_block` fills the cells with the values that the PDF shows. A field that was left out is empty; tolerance and material say `Not specified`. The runtime reads the cells back and fails (`EXECUTION_FAILED`, reason `native_title_block`) when one differs. `ProjectionType` of the page is set.
3. The runtime cannot import the app, so it has copies of the labels, sheet sizes and texts; `tests/unit/test_drawing_native_title.py` keeps them equal.
4. **Drawings saved before:** the stored file is never changed. Its FCStd export has the warning `FCSTD_SAMPLE_TITLE_BLOCK`: the title block does not show the person's values, do not use it, the PDF and SVG are right, and a layout edit makes a new revision with the right one. A file is old when it has a sheet picture (`.svg`) but not `cadstudio_sheet.svg`; the name of our template decides, because a drawing with a section also holds the picture of a hatch pattern (`simple.svg`). The first build (`cbc19cb`, never pushed) got that wrong for new drawings with a section. The plain download of a revision (`/revisions/{id}/download`) is a file without a place for a warning.
5. The warning `TEMPLATE_MISSING` (F24) is gone with the templates of FreeCAD; it was in no contract.

## D-067 The FCStd export says that FreeCAD's own page is not a readable drawing (F33-NATIVE-LOOK)
**Status:** decided by the owner (2026-12-24): a warning now, for new and old drawings; the page itself stays a logged issue. Contracts 1.33, additive. No file changes.

**Context.** Pictures of four saved files, drawn by FreeCAD's window code, show a page unlike the PDF. The app places dimensions, notes, hatch, cutting line and names itself when it writes the PDF and SVG; the FreeCAD objects keep their default places.

1. Every FCStd export of a drawing has the warning `FCSTD_PAGE_NOT_READABLE`. It names the faults seen and says that the PDF and SVG are right. PDF, SVG and DXF do not have it.
2. It is given for every drawing and does not look at which views the drawing has, so its text says "can" where a fault depends on the drawing.
3. An old drawing has this warning and `FCSTD_SAMPLE_TITLE_BLOCK` (D-066).

**Other decisions of the owner on that day:** holes on side faces are deferred, and the user guide says that they are listed as skipped; F33 may close without the Windows lines, and the known limits say "not verified on Windows"; ASME stays on the sheets A4 to A0 in F33, the sheets A to D are not built, and the known limits say so.

## D-068 Live view and MCP before F34, in this repository
**Status:** proposed 2026-12-25; accepted when the owner commits it.

**Context.** Two outside plans proposed a new repository with a FreeCAD add-on, an MCP server, the OpenAI Agents SDK and a new state machine. This repository already has the contracts, the approval by plan hash, the executor, the web app and revisions. It does not have a visible FreeCAD, MCP, or any run with a real model. F52 waited for F51, F39 and F40 because it edits the user's open document.

1. No new repository, no second orchestration framework. LangGraph stays.
2. **F57** takes the part of F52 that needs none of those features: draw an approved plan in a **new** document in an open FreeCAD window. CLAUDE.md rule 7 is not amended. The reason for "live agent late" (BLUEPRINT 5.3) is about open files of the user, so it still holds for F52.
3. The live window is an adapter (`freecad_live`) that draws in the window and leaves inspection, validation and export to the headless `FreeCADAdapter` on a saved copy. A spike showed that it works (`spikes/F57`).
4. A box is planned as sketch and pad, like the plate, instead of a Part primitive. It gains constraints and an independent inspection. Built in F57.
5. **F58** is a thin MCP client of our API for outside assistants, with a token that can propose, answer and read, and cannot approve. No tool per CAD step. Our own agent does not go through MCP.
6. F36 is built in two sessions; the provider and the evaluation come first.
7. Order: `main` up to date, measure a local model, F57, F36 session 1, F58, then F34 as before.

**Not decided here:** contract numbers and versions (set in F57 and F58), the cloud model used for the demo.

## D-069 CH-6: a value is kept only when the text states it, with that unit, for that field
**Status:** accepted by the owner (2026-12-25), the patch `ac2564c` and the corrections `deedc3e`. Chore CH-6, branch `chore/CH-6-extraction-guards`. No contract change: the same fields, reasons and error codes.

**Context.** `llama3.1:8b` added units that the user did not write, used one number for two fields, and wrote numbers as text, which our code dropped. The checks looked only for the number inside the quoted words. The owner supplied a patch (`ac2564c`); its review found new faults in it, corrected in `deedc3e` with a test for each.

1. **Unit.** The unit of a length and of hole positions must be written in the source: after the number, shared by a list ("120 x 80 x 10 mm", "50, 30 and 20 mm"), before it ("length in mm: 50") or for all ("dimensions in mm"). No unit written: `unit_missing`. Another unit written: the value is dropped and asked.
2. **Field.** The words after a number can give it to a use: distance ("from the edges"), hole ("8 mm holes") or size ("10 mm thick"). Another field may not take it. `new_value` may take any.
3. **One number, one field.** Thickness, hole diameter and edge distance may not share one written number with another size. Two sides of a square plate or a cube may.
4. **Numbers as text** are read when they are only a number. `1,000` is refused: it can mean one or one thousand.
5. **Reference.** When the model leaves out `hole_reference`, code reads it from "<distance> from the edges" in the request. Not when the text also measures from a corner or the center, and not when the model reported two references: that stays a conflict. "From the center" is never stored as edges, and the reverse.
6. The checks look at patterns of English words. An unknown wording leads to a question, not to a value.

**Rejected.** Changing the prompt or the cases (the comparison would be lost). Letting the model check itself.

**Not solved:** an unsupported shape called a box or a cylinder (CH-6-SHAPE, chore CH-7), a contradiction that the model does not report (CH-6-CONFLICT), numbers joined to a letter (CH-6-GLUED).

## D-070 F57: how the live view talks to FreeCAD, and what it refuses
**Status:** accepted by the owner (2026-12-25), with the two limits and one condition (point 9). Contracts version 1.34 (C23 new, notes in C7, C8, C11).

**Context.** D-068 decided an adapter `freecad_live` that draws in an open window and leaves checking to the headless adapter. The details were open. Measured on the owner's machine: Snap FreeCAD 1.1.4, real display.

1. **The window draws, the headless adapter decides.** The add-on saves a copy after each step and reports name, size and SHA-256. The adapter compares them, copies the file into its workspace, and everything after that is the existing headless path.
2. **Inspect, validate and export stay in the capability report**, as the headless adapter reports them. The spec said "everything else unsupported", but these three do work on such a part. All other operations are `unsupported` with a reason.
3. **A run is named by the operation id of its first step.** So a first step that is sent again finds its run, and C7 needs no new method. The first inspection, validation or export of the last document ends the run.
4. **Every step is one connection.** One client and one run at a time; others wait up to 30 s (`RATE_LIMITED` in between). A run that nobody continues for 120 s no longer blocks.
5. **A sketch is shown in FreeCAD's sketch editor**, because only the editor shows dimensions. The copy is saved before the editor opens, and the editor opens and closes inside the step's undo entry: measured, one entry per step. Leaving the editor outside of it adds an entry of its own ("Sketch recompute").
6. **Edits by hand** are found by comparing the undo entries, the redo count, the objects and the sketches with what the last step left. A document that is being edited is a conflict too.
7. **Revisions record `freecad`** through the optional adapter attributes `document_adapter_id` and `document_adapter_version`; other adapters do not have them.
8. **A box is planned as sketch and pad** (D-068, point 4). The `box` feature and `create_box` stay for stored workflows.
9. **Off unless switched on (the owner's condition).** The server uses the live view only when `CADSTUDIO_LIVE_HOME` names the add-on's folder as a full path. There is no default on the server side, so a running window alone is not enough. Without the setting `GET /adapters` says `enabled: false` with the reason, a request to `freecad_live` fails with `SESSION_UNAVAILABLE`, and the web app does not show the switch. The add-on keeps its default folder `~/CADStudioLive`. Works with bearer tokens (`CADSTUDIO_AUTH_MODE=required`), which F58 needs: `tests/api/test_live_view_api.py`.
10. **The web switch** is remembered per user in the browser. While FreeCAD cannot be reached it is off with the reason, and requests go to the default adapter. The web app asks again when the page gets the focus and when a run starts or ends.

**Rejected.** One connection per run (an answer lost with the connection would lose the run). A path in a message. `runCommand` or macros instead of the registered handlers.

**Accepted limits.** Another program of the same user can read the token file (security register L-23). Everyone who may create requests on a server draws in the window of the person at that computer (L-24).

## D-071 CH-7: a shape that the studio cannot build is refused, from the user's own words
**Status:** accepted by the owner (2026-12-25). Chore CH-7, branch `chore/CH-7-unsupported-shapes`. No contract change: the code `CAPABILITY_UNSUPPORTED` with the new `details.reason` value `unsupported_shape`. (D-070 is on the F57 branch.)

**Context.** `llama3.1:8b` calls an L-shaped bracket a box, and a tube and a sphere cylinders. Nothing compared that with the request. Replayed with the recorded answers and a person who answers and approves, all three were built and reported as completed. The geometry check compares the part with the plan, so it cannot see that the plan is wrong.

1. **Where.** Code checks the request right after the model has chosen the intent, before anything is extracted. It is `agent_core/requirements/shapes.py`; only the three `create_*` intents are checked.
2. **Ruled out by a word.** Another shape ("sphere", "L-shaped", "star-shaped"), a change of the shape ("hollow", "tapered", "round" plate) or a feature that the intent does not have ("slot", "chamfer", "rounded", a hole in a box). "Without holes", "bolt holes" and "a plate for a gear motor" do not count.
3. **The shape must be named.** A request that names no shape the intent builds is refused too, so unknown words ("gizmo") do not become a box.
4. **Refused, not asked.** No answer to a question can make the studio build a tube. The message quotes the word, says what can be built, and that nothing was built.
5. **Attachments** (untrusted) are read only when the request itself names no shape. They can only name the shape or add a refusal. A part from a confirmed drawing (F25) need not be named, but another shape in the request is refused.

**Consequences.** A block with a slot is refused as a whole; before, it was built without the slot. English words only: a request in another language is refused with the same message. Some harmless requests are refused ("a box for an L-shaped bracket"); the user can say it in other words.

**Rejected.** Changing the prompt (the comparison would be lost, and the model still decides). Asking the model a second time. Asking "did you mean a box?" (it invites a wrong part).

**Not solved:** a shape described without any of these words ("a box with one corner missing"), a second value that the model does not report (CH-6-CONFLICT).

## D-072 CH-8: several dimensions are one change, read from the user's words, on the part of the chat
**Status:** accepted by the owner (2026-12-25), in chat, before the fix was built. Chore CH-8, branch `chore/CH-8-multi-parameter-changes`.

**Context.** Found in the F57 rehearsal. A change request holds one name and one value, so "length 120, width 80, height 40" is read as a contradiction. The recorded answers of `llama3.1:8b` show that the model cannot be asked for the pairs: it left out the third value, changed the quoted words, and for "Set the length to 120 mm" named no parameter. On a box "length" matched only `base_pad.length`, so the height became 120 mm.

1. **Code reads the pairs.** Each length in the request belongs to the dimension word written next to it ("length to 120 mm", "Width: 80 mm", "12 mm thick"). The model still chooses the intent. Its name and value are used only when the text gives no pair and they are one name and one value. A length that belongs to no word is asked, never dropped.
2. **A contradiction** is two different values for the same dimension. The question names the dimension and both values.
3. **Words to dimensions**, for parts the studio made: length and width are `box_length`, `box_width`, `plate_length`, `plate_width`; height of a box and thickness of a plate are the length of `base_pad`. "Thickness" of a box, "height" of a plate, and any part without these names: the user is asked, with the choices and their present values. `find_parameter` stays as it is for exact names.
4. **Document.** A name that the user calls a document ("document box") counts as written. Otherwise the parts made or changed in this chat come first: one that fits is used, several are asked. Only without any does the old rule apply. The plan shows the document.
5. **One change.** `POST /changes` takes `changes: [{feature_id, parameter, new_value}]`, 1 to 20, as an alternative to the three single fields, which stay. The same parameter twice is `INVALID_PARAMETERS`. All steps run on one staged copy, in the order written; the first failure fails the whole request and nothing is saved. One report, one hash, one approval, one revision. Approval runs all steps again and compares, as today.
6. **Report version 2:** `changes[]` lists every change. `change` stays and holds the first one, so older reports and readers still work. The web shows all of them.
7. **Number words** are read in English up to 999 ("one hundred and twenty millimeters"). Anything else is asked.
8. **Answers.** A unit or a bare number is not accepted as a parameter name; the question comes back with the choices.
9. **Measured against the request** (added by the owner in chat, 2026-12-25, after a FreeCAD test ended with a 2 mm plate when 12 mm was asked). After the trial run and again at approval, each requested value is compared with the solid: the outer size for length, width and height or thickness, the measured holes for a diameter; tolerance C3 (0.01 mm). A difference is `GEOMETRY_VALIDATION_FAILED` and nothing is saved. A value the solid does not show directly (a hole position, a fillet radius, a size of a part that something else sticks out of) is `unmeasured`: the report is `warn`, not `pass`, and can be approved.

**Consequences.** Contracts 1.35 (C18, C11, C14). No migration: `change_requests.request` is JSON. A change that is valid only at the end (for example a smaller plate whose holes move after it) can fail at a step in between; the report says at which.

**Rejected.** One request per dimension (three approvals, and a half-changed part when the second fails). A better prompt alone (the model decides which value belongs to which name).

**Not solved here:** changes are not drawn in the FreeCAD window (F57-LIVE-CHANGES).

## D-073 CH-8-HOLES-FIXED: holes and cuts on the top face follow the thickness
**Status:** accepted by the owner (2026-12-26), in chat, with option A, before the fix was built. Chore CH-8-HOLES-FIXED, branch `chore/CH-8-holes-follow-thickness`, red tests in `6528724`.

**Context.** The sketch of a hole on the top face is stored at a fixed height, the thickness of the plate on the day the hole was made. The cut goes down from there. When the plate gets thicker, the new material above the sketch is not cut. Measured on FreeCAD 1.1.4, plate 120 x 80 x 10 mm, four 8 mm holes, today:

- through holes: 12 mm closes them (2 mm of material on top), 8 and 4 mm are right;
- holes 5 mm deep: at 12 mm they are closed cavities inside the plate, at 8 mm they are only 3 mm deep, at 4 mm they are gone; the size check of D-072 passes each time, because the thickness itself is right;
- holes from the bottom face are right in every case, their sketch is at height 0.

**Proposal.**

1. **What moves.** When the length of a pad changes, `modify_parameter` moves every sketch that is (a) the profile of a cut (`Pocket`, which is also what a hole is), (b) attached parallel to the XY plane without a turn, and (c) at the old height of the top face of that pad, within the C3 tolerance. It goes to the new height of that face. Only for a pad that goes up from its sketch, not reversed and not symmetric. The rule runs at the time of the change, so plates that were saved earlier are covered too. Diameters, positions in the plane and depths do not change.
2. **Holes that go all the way through** (`through_all`) stay open through the whole new thickness.
3. **Holes that do not go all the way through.** Options:
   - **A. They follow the top face and keep their depth (recommended).** 5 mm deep stays 5 mm deep, measured from the face it was drilled in. The depth is a value the user gave; the height of the sketch is not, the code chose it.
   - B. They stay where they are and the warning stays. Leaves the closed cavities and the 3 mm depth of today, and the user has to repair the part.
   - C. They follow and the depth changes in proportion, or so that the floor under the hole stays equally thick. Changes an engineering value nobody asked to change (CLAUDE.md rule 5).
   - D. The change is refused. Safe, but a plate with one blind hole could never change its thickness.
4. **When keeping the depth changes the kind of hole.** With A, a 5 mm hole in a plate that becomes 4 mm goes through, and a hole given as 10 mm deep (not as `through_all`) in a 10 mm plate that becomes 12 mm no longer goes through. The change is not refused; the plan warns, and the user decides at the approval. Measured on the holes of the solid before and after, not read from the settings.
5. **What the plan says.**
   - Cut moved, still the same kind of hole: **no warning**. `SKETCH_PLANE_NOT_FOLLOWING` is not given for a sketch that moved. The report still lists the cut under affected features.
   - Kind of hole changed: new warning code **`HOLE_END_CHANGED`**, once per feature, with one of two texts: "The holes of mount_holes did not go through the part before. After this change they do." or "The holes of mount_holes went through the part before. After this change they do not." For a cut that is not made of round holes only (asked for by the owner in chat, 2026-12-26): "The cut slot_cut did not go through the part before. After this change it does." or "The cut slot_cut went through the part before. After this change it does not." Plan and web show the text as it is.
   - Sketch that does not move (a cut that starts at another height, a pad on top of the plate, a reversed or symmetric pad): `SKETCH_PLANE_NOT_FOLLOWING` with today's text, unchanged.
6. **Proof.** One more check in the result of `modify_parameter` for every moved sketch: `sketch_on_face_<sketch>` (expected and measured height, C3 tolerance); a `fail` is `GEOMETRY_VALIDATION_FAILED` and nothing is saved.
7. **Contract number: 1.36**, additive. C18: the warning code `HOLE_END_CHANGED`, and when `SKETCH_PLANE_NOT_FOLLOWING` is still given. C14: the check `sketch_on_face_<sketch>` and the optional list `moved_sketches: [{sketch_id, from_mm, to_mm}]` in the result of `modify_parameter`. No new C2 error code, no new route, no migration, the report version stays 2. `affected_features` keeps its meaning and does not list the moved sketch.

**Existing tests.** Two of them expect the old warning for 10 to 12 mm. Inputs stay, in each one the expectation changes from `assert any(` to `assert not any(`: `tests/adapters/test_features_freecad.py` (F04) and `tests/api/test_multi_parameter_changes_freecad.py` (CH-8).

**Consequences.** The shared runtime changes, so the pinned drawing tests, the FreeCAD drawing tests and the fixtures are compared before and after (before: 111 passed, 133 passed, fixtures `f9b43b63fd60db1b`). The add-on for the open FreeCAD window holds a copy of the runtime and refuses to connect when it differs, so it has to be installed again before the next live demo. A user's own document is covered by the same rule when its cut starts exactly at the top of the changed pad. New tests: 5 mm deep holes at 12, 8 and 4 mm, 10 mm deep holes at 12 mm, a cut at another height that must not move.

**Rejected.** Attaching the sketch to the top face of the solid (FreeCAD can renumber faces after a change, the hole could jump to another face). A formula in the document that ties the height to the pad (helps only plates made from now on, changes every new file and what the drawings read). Extending the cut upwards as well (hides the fault for through holes and does nothing for the others).

## D-074 CH-8-NOOP: a change that changes nothing is a finished answer, not a new revision
**Status:** accepted by the owner (2026-12-26), in chat, with option A, before the fix was built. The check sits in the change service, not in the operation `modify_parameter` (condition of the owner). Chore CH-8-NOOP, branch `chore/CH-8-noop`, red tests in `535ce34`.

**Context.** Found by the owner in the app: "Make the plate 12 mm thick" sent twice asked for approval twice and saved two equal revisions. Nothing compares the requested value with the present one. The revision store refuses a file that is byte for byte the same, but FreeCAD writes a slightly different file for the same part each time, so that does not help.

**Proposal.**

1. **When.** After the present part is inspected and before any CAD operation runs, every requested value is compared with the present one. All of them within the C3 tolerance (0.01 mm): nothing to change. The change is not run, no approval is asked, no revision is saved.
2. **Measured, not only read.** The present solid must also show the requested sizes (the checks of D-072 on the present part). If one of them fails or cannot be measured on the solid (a fillet radius, a hole position), the change runs as today, so a part whose solid does not match its own parameters is never called right.
3. **What the user sees.** A normal, finished answer in the chat, no red card:
   - one value: "Nothing to change: the thickness of mounting_plate is already 12 mm. No new revision was saved."
   - several: "Nothing to change: in box the length is already 120 mm, the width is already 80 mm and the height is already 40 mm. No new revision was saved."
   - the value shown is the present one; the word is the user's own, or the parameter name (`base_pad.length`) when there is none, as in the changes API.
4. **Options for the outcome:**
   - **A. A finished answer (recommended).** The user did nothing wrong and the part is as asked. The agent request ends `completed` without a revision; the change request ends with the new final status `unchanged`.
   - B. An error (`INVALID_OPERATION`). Smaller to build, but the chat shows a red card with "Change the request, then try again" for a part that is right.
   - C. The plan is shown with a warning and the user may still approve. Keeps the needless click and the equal revision.
5. **Some values new, some already right.** Still one change, with approval, as today. The plan says for each value that is already right "base_sketch.box_length stays 100 mm." instead of "Change ... from 100 mm to 100 mm.".
6. **Contract number: 1.37**, additive. C18: change request status `unchanged` (`draft -> unchanged`, final, cannot be approved: `INVALID_OPERATION`), report `outcome: "unchanged"`, warning code `NOTHING_TO_CHANGE` with the message in `warnings[]`. `POST /changes` still answers 201 with the view. C9: a `modify_parameter` request may go from `classified` to `completed` without approval, only in this case. No new C2 error code, no new route, no migration, the report version stays 2.

**Existing tests.** None asks for a value that is already there in the tests without FreeCAD that use changes (measured with a probe). The FreeCAD tests were not probed; if one does, the build stops and the owner is asked. No existing test line should change. The chat needs no change: a completed request without checks is already shown as a plain message. Found while building: the web app has its own list of change statuses, so `unchanged` got its label and its headline there.

**Consequences.** Repeating a request is safe. "Approval is always required" for `modify_parameter` stays true for everything that changes a document. A plate saved before D-073 whose holes were closed is not repaired by asking for the same thickness again.

**Rejected.** Comparing the two files or the two solids after the run (costs a full CAD run and an approval to learn that nothing happened). Dropping the values that are already right from a mixed request (the stored request would no longer be what the user asked).

**Not solved.** The text for screen readers after every finished job is "The job finished. Validation results are below.", also when there are none. It goes into Open issues with the fix and is not changed here, because it is in `apps/web`.

## D-075 CH-8-NO-PREVIEW: a changed part gets its preview and its file, like a new part
**Status:** accepted by the owner (2026-12-26), in chat, with option A, before the fix was built. Chore CH-8-NO-PREVIEW, branch `chore/CH-8-no-preview`, red tests `tests/api/test_preview_after_change.py` and `tests/api/test_preview_after_change_freecad.py`.

**Context.** Found by the owner in the app: after a change the Preview tab says "No 3D preview for this result". A new part goes through `create_artifacts`, which records the native file, a STEP copy and the preview mesh. A change is applied by the change service, which saves the revision and records no artifact at all. So the Files tab is empty after a change too.

**Proposal.**

1. **When.** After the approved change is promoted, the change service exports the preview (`GLB`) of the same document it just saved, before the staging is removed. One more CAD call for each applied change, none for the analysis, a rejected change or `unchanged`.
2. **A preview never stops a change.** If the export fails or the adapter has no preview meshes, the revision stays saved and the answer says "No 3D preview: ..." with the reason, as for a new part (D-028).
3. **One file per revision:** `artifacts/<project>/<document>/<revision_id>.glb`. The preview of a new part is stored under the name of the part; writing there again would break the checksum of the older answer, and every answer in a chat keeps its own picture.
4. **What the answer carries. Options:**
   - **A. The preview and the native file (recommended).** The Preview tab shows the new shape and the Files tab offers the changed `.FCStd`. The native file is the stored revision itself, so it costs no CAD call, and the preview names it as its source, as D-028 says.
   - B. As A, and a STEP copy too, exactly like a new part. One more CAD call for each change.
   - C. Only the preview. The Files tab then lists the mesh and not the part.
5. **Paths stay inside.** The view of the changes API (`/changes`) does not change and still holds no path. The change service hands the files to the agent separately; the request view shows them through the existing artifact and preview routes. Found while building: a change approved through `/changes` has no place to show a preview, so none is made there and it costs no extra CAD call.
6. **Contract number: 1.38**, additive. C11: a finished `modify_parameter` request may carry the artifacts `native_revision` and `preview_mesh`. No new route, status, error code or migration.

**Existing tests.** No existing test line should change. If one does, the build stops and the owner is asked.

**Consequences.** Applying a change takes one more FreeCAD start. Answers from before this fix keep "No 3D preview", because nothing is made afterwards for them. The web page needs no change: it already shows a preview when the answer has one, and takes the size from it when the report has none.

**Rejected.** Making the preview when the page asks for it (starts CAD from a read, and the file would have no recorded checksum). Showing the preview before approval (useful, but a feature of its own).

**Not solved.** The change page outside the chat has no 3D view.

## D-076 CH-10: the build map is generated from PROGRESS.md
**Status:** proposed (2026-12-26). The owner asked in chat for the map in the main project, changing by itself when work is finished. Chore CH-10, branch `chore/CH-10-build-map`. No contract change, no app code changed.

**Context.** The map was a page made by hand on 2026-12-25. CH-8 was finished the same night, so the page was wrong the next morning.

1. **One source.** States, dates, counts, needs and the next step come from PROGRESS.md: the ledger, and the rows of Open issues (done when the text or the planned fix starts with DONE, RESOLVED, Fixed or Closed; IN PROGRESS; else open). Nothing in the page or in `content.json` repeats them.
2. **Words apart.** `docs/build-map/content.json` holds the plain words. A limit, a problem or a decision there names a feature or an issue and disappears when that is done. A feature without words is shown with its ledger title.
3. **A generated file, not a live read.** A page opened from disk may not fetch PROGRESS.md, so `scripts/gen_build_map.py` writes `data.js`, like the capability matrix. Same input, same file: no clock, no git hash.
4. **The commit hook runs it** when PROGRESS.md, the map or the screenshots are in the commit, and adds the result to that commit. `tests/unit/test_build_map.py` fails when the map is stale, for clones without the hook.
5. **A status outside the five of the ledger stops the commit** with the feature's id, so the map never guesses.
6. **Outside the product.** It lives in `docs`, not in `apps/web`: users of the studio do not need the roadmap.

**Rejected.** A GitHub Action that commits to `main` (pushes to `main` need the owner). A page inside the web app.

**Not automatic:** the test counts and a track step without an id (the demo video) are written by hand in `content.json`, with their date.

## D-077 F57-LIVE-CHANGES: a change shows on the same part in the FreeCAD window, and earlier versions open beside it
**Status:** accepted by the owner (2026-12-26), in chat, before anything was built. Branch `feature/F57-live-changes`. (D-076 is left free for the build map of pull request 7, which first used D-075 too.)

**Context.** The owner wants a part to be made, changed and looked back at in one FreeCAD window. Today the window draws new parts only. A change is made and checked in the background on a saved copy, so the window keeps the old size. The add-on cannot open a saved part, does not know which part and version a tab shows, and refuses `modify_parameter`, although it holds the code for it.

**Proposal.**

1. **Save first, then show.** The change runs as today: trial, approval, second run, checks, new revision, preview. Only then the same steps are done in the window. The window never decides whether a change is saved. (The earlier idea in Open issues was the other way round: draw in the window, then save. Then a closed window or a hand edit would stop a change that is right.)
2. **Same part, same tab.** When the tab still shows the version the change started from, each new size is applied there, one undo entry for each size, with the usual pause. Afterwards size and volume are compared with the saved revision. If they differ, the steps are undone and the saved revision is opened in a new tab.
3. **The tab says what it shows:** "mounting_plate r0002". After a new part is saved, its tab gets its name and version too.
4. **Work done by hand is never touched.** If the tab was changed since the app last drew in it (also by Ctrl+Z), or is being edited, it stays as it is, and the new version opens in its own tab. The same when the tab was closed or FreeCAD was restarted.
5. **Earlier versions.** The History tab of the web page gets a button "Open in FreeCAD" for every version. It opens a copy in its own tab, for example "mounting_plate r0001", beside the present one. A version that is already open and not changed is brought to the front. Nothing in the project changes, and work in an opened copy is not read back.
6. **When.** Only with the switch "Draw in my FreeCAD window" on and `CADSTUDIO_LIVE_HOME` set. If the window cannot show the change, the change stays saved and the answer says why ("Not shown in FreeCAD: ...").
7. **Files.** No message carries a path (C23 stays). The app puts a copy into the shared folder `documents` and names it with size and SHA-256; the add-on compares both before it opens the file. Only revisions of parts the studio made are opened, never an uploaded file or a revision that comes from one, because a full FreeCAD window opens such a file with more rights than the background process.
8. **Contract number: 1.39**, additive. C23: messages to name a tab, to open a saved version and to apply a change. C11: one route that opens a revision in the window, and the note in `limitations`. The protocol number stays 1; the app reads `addon_version` from `hello` and says "Run the install script again" to an older add-on. No migration, no new error code.

**Order of building.** (a) name the tabs and show changes, (b) open earlier versions. Each part: red tests first with the fake add-on, then in a real FreeCAD window. The tests in `tests/gui` open a window of their own; the owner is asked before each run.

**Measured before building** (background FreeCAD 1.1.4): a change on the drawn document is one undo entry, undo gives back the exact old volume, and a saved part can be opened and changed without touching the first one. **In a real window** (`tests/gui/test_live_changes_window.py`): the same tab, a tab changed by hand, a closed tab, three sizes at once.

**Found while building.** The copy put into the shared folder is removed again when it was not opened. Whether the studio made a part is read from its revisions: each needs operation ids and no import provenance. Every copy gets a file name of its own, because FreeCAD answers a second open of the same file with the tab that is already there, also when it was changed by hand. The server cannot see the switch of the chat (it lives in the browser), so the web page keeps the button off while the switch is off; the route itself checks the rights and `CADSTUDIO_LIVE_HOME`.

**Existing tests.** No existing test line should change. If one does, the build stops and the owner is asked.

**Consequences.** The add-on must be installed again, with the owner's approval. A change takes a moment longer when the switch is on.

**Rejected.** Reading the part back from the window as the new revision (hand edits would get in unchecked). Closing the old tab and opening the new version each time (simple, but the part does not change before the eyes, and undo is lost).

**Left for later.** "Go back to version 1" as a sentence in the chat, which saves a new revision equal to the old one. Taking over work done by hand (F52). Drawings and assemblies in the window.

## D-078 F36, session 1: cloud models over plain HTTP, and models are measured with fixed cases
**Status:** Accepted by the owner in chat (2026-12-26), on condition that the known limits below are written here and in the limitations page.
Date: 2026-12-26 · Feature: F36

**Context.** The cloud providers were stubs, and the quality of a model was known only from the 22 golden cases.

**Decision.**

1. **No vendor SDK.** `httpx` is there already. One module per interface: Anthropic Messages, and OpenAI chat completions, which also serves other hosts and local servers (`openai_compatible`). `providers/cloud.py` stays as the old import path.
2. **Local means this machine.** `openai_compatible` is local only on a loopback address; Anthropic is always external, also behind a local proxy. Other addresses need `https`. Redirects are not followed.
3. **A strict copy of the schema is sent** (`llm_gateway/schema.py`): no limits, every property required, null for "not stated". The answer is still checked with the original model. An optional number that cannot be null is refused, because the model would have to invent it.
4. **No switch to another model.** A refusal or a cut-off answer is `LLM_OUTPUT_INVALID` with a reason. An answer that the vendor threw away (`schema_not_met`) is asked for once more.
5. **Vendor error texts are never shown**, because they can quote the request. Only the vendor's error code is.
6. **Evaluation** (`python -m agent_core.eval`): 22 golden and 50 new cases, committed before any model ran on them. What a text states is written down for each case, and any other value counts as invented. The model alone and the agent after its checks are scored apart. A paid run stops before a call that could exceed the limit.
7. **CH-6-CONFLICT.** Code reads a second value for the same length in two forms: right after the first ("10 cm long (120 mm)", "120 mm, i.e. 6 in"), and in a later sentence ("The height should be 35 mm"). Equal values are not asked, and up to 0.5 mm of rounding is accepted between metric and inches. "From the corner" is recorded as `plate_corner` when the model says `plate_edges`; the holes are the same.
8. **A new part from the person's words** (`121da80`). When the model says "change a parameter" but the text names a shape and gives all its dimensions, it is a new part (`new_part_intent`). Case `conflict_box_height`.

**Consequences.** The gate `allow_external_data_transfer` stays false and Ollama stays the default. Contracts 1.40, additive. No new dependency.

**Not done.** No cloud model was called: the owner has no API key. The cloud providers are tested against a scripted server only.

**Known limits** (named by the owner as the condition of the acceptance). The rule "a cloud model answers only with the server setting, the consent of the project and a daily budget" holds for the app. Three things are outside of it:

- the command-line agent (`python -m agent_core.cli`) has no project: it checks the server setting only, with no consent and no budget;
- the measuring tool (`python -m agent_core.eval`) has its own switch `--allow-external`, which does not look at the server setting. It sends only the made-up texts of the test cases, and stops at `--max-cost-usd`;
- an Ollama or a proxy on this computer counts as local, even when it passes the text on to a cloud model (F36-LOOPBACK).

**Rejected.** Vendor SDKs (two dependencies for one call each). Asking a second model when the first refuses (the measured model would not be the one that answers).

## D-079 F36, session 2: a project chooses its model, and pays from a daily budget
**Status:** Accepted by the owner in chat (2026-12-26), on the same condition as D-078, and with the change that a cloud model is always chosen by name.
Date: 2026-12-26 · Feature: F36

**Context.** The model was one setting for the whole server. A cloud model costs money and receives the text of requests, so each project has to decide, and jobs run at the same time.

**Decision.**

1. **Two gates.** A cloud model answers only when the server file has `allow_external_data_transfer: true` and the project has `allow_external: true`. The project must also **name** the model: with "server default" only local models answer, whatever consent and budget say, because the default can change later without anyone in the project knowing.
2. **Only what the server file offers.** A cloud entry needs a price and an output limit, and the project a daily budget; otherwise the cost could not be limited. A project may lower the output limit, not raise it. An entry that was removed from the file is an error, never another model.
3. **Reserve, then pay.** Before a cloud call the most it can cost is written to `llm_calls`; the real cost replaces it afterwards. The transaction first writes to the settings row, which makes other jobs wait, so two jobs cannot spend the same money. When nobody knows whether a call was billed (a lost connection, a crash), the reserved amount stays. The day is the UTC day.
4. **An empty budget is `RATE_LIMITED`, not retryable,** `details.reason=budget_exceeded`. There is no silent change to a local model: the person would not know who answered.
5. **The ledger has no text.** Counts, cost, time and outcome only.
6. **`step` instead of `prompt_id` and `prompt_version`** (differs from the spec): the ledger sits below the prompts and knows only the name of the answer's schema. The prompt versions are in the audit log of the request.
7. **Roles.** `settings.read` and `settings.write`: admin and owner. `usage.read`: reviewer, admin and owner. An engineer has no access to costs. Every member sees whether the project's model is local or in the cloud, because the text they type goes there.

8. **Migration 0011** (F36-PG-STATUS, approved by the owner in chat): `execution_jobs.status` holds 32 characters instead of 16. `approval_required` and `needs_clarification` did not fit, so on PostgreSQL no request could wait for a person. `tests/unit/test_job_status_column.py` compares every column that has a fixed list of values with the longest one. On SQLite the table is rebuilt with the foreign keys at rest and every link checked. The downgrade is refused on PostgreSQL while a paused job exists.

**Consequences.** Migration 0010, two new tables. Contracts 1.41, additive. Every model call for a project writes two short transactions. Costs are estimates from the list price in the server file; the invoice counts.

**Existing tests.** Three fixed lists have the new names, four added lines, approved by the owner: the table set in `test_persistence.py`, the id prefixes in `test_common_ids.py`, and the request bodies in `test_auth.py`.

**Known limits** (named by the owner as the condition of the acceptance). The rule "a cloud model answers only with the server setting, the consent of the project and a daily budget" holds for the app. Three things are outside of it:

- the command-line agent (`python -m agent_core.cli`) has no project: it checks the server setting only, with no consent and no budget;
- the measuring tool (`python -m agent_core.eval`) has its own switch `--allow-external`, which does not look at the server setting. It sends only the made-up texts of the test cases, and stops at `--max-cost-usd`;
- an Ollama or a proxy on this computer counts as local, even when it passes the text on to a cloud model (F36-LOOPBACK).

**Rejected.** A budget checked after the call (two jobs can pass together). Keys entered in the web page (keys stay in the server's environment).

**Not done.** No cloud model was called. All tests use scripted models.

## D-080 F58: an assistant can propose, answer and read; a person approves
**Status:** accepted by the owner (in chat, 2026-12-26).
Date: 2026-12-26 · Feature: F58

**Context.** Claude and other MCP clients should be able to ask for parts. An assistant can be wrong, or misled by a text it read. The approval gate must hold also when the assistant tries to go around it.

**Decision.**

1. **A token of its own**, not the person's session: `cas_...`, 90 days, stored as SHA-256, revocable, for one organization.
2. **Two closed gates.** The routes an assistant may call are a list (`ASSISTANT_ROUTES`), checked where a request becomes a `Principal`; the actions are a second list (`ASSISTANT_ACTIONS`), checked where a `Scope` is made. The first is needed because an action can cover more than one thing: `request.clarify` also decides drawing values, which is a person's confirmation. Both are tested from the code: every value of `Action`, every route of the app.
3. **An assistant's request always waits for a person**, also with low-risk auto-run. The name of the assistant is on the approval card and in the audit log.
4. **Only its own requests.** Answers to the questions of a person's request would stand in a plan that names no assistant.
5. **Only its own conversation.** The chat page decides about the last request of a conversation. In a conversation that a person has open, an assistant could have put another plan under the Approve button.
6. **Only the default CAD system or the live view.** Another one could send the part to an outside service.
7. **Local mode is refused** on both sides. There a call needs no token, so an assistant with a shell could approve. The MCP server finds out by asking for the project list without a token.
8. **The MCP server is a thin HTTP client** (`mcp_server/`, SDK `mcp==2.4.1`, stdio only). It imports nothing of the backend, so authorization stays in one place.
9. **A repeated proposal is the same request while the first is open.** MCP clients repeat a call when an answer takes long.

**Consequences.** Migration 0012. Contracts 1.42, additive. Ten packages in `requirements-mcp.txt`, all pinned so that the audit sees them; `requirements-dev.txt` includes them, so CI runs the MCP tests. The server itself does not need them. A request that a person makes and an assistant's request look the same to the agent, apart from the approval.

**Existing tests.** Three fixed lists got one new name each: the tables in `test_persistence.py` and the id prefixes in `test_common_ids.py` and the known route parameters in `test_cross_project.py`. All three approved by the owner in chat, 2026-12-26.

**Rejected.** One MCP tool per CAD step (approval covers a whole plan). The person's own token in the MCP client (it could approve). A foreign key on `agent_requests.assistant_token_id` (SQLite would rebuild the table; tokens are never deleted).

## D-081 F58-PART-NAME: a new part gets the name the request says, or the person is asked
**Status:** accepted by the owner (in chat, 2026-12-26), with contract 1.43 and the points 7 and 8.
Date: 2026-12-26 · Chore: F58-PART-NAME

**Context.** Asked for `security_test_block`, the studio planned `box_6` and did not say why. `build_cad_ir` names a new part by its kind plus the next free number; it never reads a name, and the intents for new parts have no field for one. So since F10, with and without MCP.

**Decision.**

1. **Code reads the name from the request text, not the model.** Fixed phrases: "named X", "called X", "name it X", "call it X", "with the name X", also with quotes. A name that only the model or an attachment says is not used. The prompts do not change.
2. **A valid, free name is used exactly as written.** The rule is the existing `check_name`: letters, digits, `_` and `-`, at most 80 characters, no reserved device name.
3. **Otherwise the person is asked** and nothing is planned: the name is taken, is not allowed, has no clear end ("named security test block"), or the request says two names. The question gives the reason and offers free names. It is never replaced, shortened or numbered without a word. An answer is checked in the same way.
4. **The plan says it.** When the part gets another name than the request said, `limitations` has a line: the name, that it was not used, and why.
5. **No name in the request:** as today (`box`, `box_2`), and no question.
6. **A name taken between plan and approval:** as today, `CONFLICT`; the existing part does not change.
7. **Words that are no names** (addition of the owner). "after", "as", "by", "like", "the", "a", "an", "this", "that", "it", "something" and similar words after one of the phrases are not taken as the name; the person is asked. "A box named after the customer" does not give a part called `after`.
8. **A naming word that is not understood** (addition of the owner). When the request has a naming word (name, title, label, call and their forms) in another form than the listed phrases, for example "name the part cover_a", and no name was read, the person is asked. The part is not numbered without a word.

**Contract (1.43, additive).** C9 and C11: the question field `document_name` can now also come for `create_box`, `create_cylinder` and `create_mounting_plate`, with free names in `choices`. C12: the line in `limitations`, so it is part of the plan hash that is approved. No new error code, route, table or MCP tool.

**Consequences.** `IntentSpec` gets optional fields, which are never asked when they are absent and are not listed to the model. The question card shows names as they are written; today it would show `cover_a_2` as "Cover a 2".

**Known limits.** "A box named bracket" is still refused by the shape guard (D-071), openly. Names that differ only in upper and lower case count as different, as today; on a file system that ignores case (Windows) they would collide. Logged for F51, no fix now. The phrases are English.

**Rejected.** The model reports the name (it rewrites and invents names, and the prompt would have to be measured again). Number a taken name and only note it (the person looks for the part under the wrong name). Turn "cover plate" into `cover_plate` without asking.

## D-082 F57-REFUSAL-HINT: a failed request can say why with a fixed reason
**Status:** accepted by the owner (in chat, 2026-12-27), with contract 1.44 and point 6 (an old refusal shows the new text when its chat is opened again).
Date: 2026-12-27 · Chore: F57-REFUSAL-HINT

**Context.** Asked for an L-shaped bracket, the chat says "The connected CAD system cannot do this yet. Change the request or pick another CAD system." The limit is the studio's; another CAD system does not help. The web app has one text per error code, and `CAPABILITY_UNSUPPORTED` has several causes. The agent knows the cause (`details.reason`), but `public_error` sends only `code`, `message` and `retryable`, and C11 has no `details`.

**Decision.**

1. **One optional field, `reason`,** in the `error` of a failed request: in the request view, in the job view and in the `failed` event of the job. It is absent when there is nothing to say; it is never `null`.
2. **Only fixed values, from a closed list in the code.** A value that is not on the list is not sent. No other part of `details` is sent. So no user text, model text, path or limit can leave the server this way.
3. **Two values,** both with the code `CAPABILITY_UNSUPPORTED`:
   - `unsupported_shape`: the request asks for a shape or feature that the studio cannot build ("L-shaped").
   - `no_shape_named` (new): the request names no shape that the studio can build ("length 120 mm, width 80 mm, height 40 mm"). It takes the same path in the code (`shape_problem`) and has `unsupported_shape` as its internal reason until now.
4. **The web app chooses the text by the reason.** Why, for both: "This is a limit of the studio, not of the CAD system." Next, for `unsupported_shape`: "Describe one of the shapes above, with its dimensions."; for `no_shape_named`: "Name the shape you want, with its dimensions." The server's message stays the headline and lists the shapes.
5. **Every other case keeps its text:** another code, no reason, or a reason that the web app does not know.
6. **Requests refused before this change.** The run in the store already has the internal reason, so an old refusal shows the new text for `unsupported_shape` when its chat is opened again. An old request without a shape shows that text too, because its stored reason is `unsupported_shape`; the headline above it still asks for the shape. Nothing in the store is rewritten. The job views and events that are already stored stay without `reason`.

**Contract (1.44, additive).** C2: the value `no_shape_named`. C11: the optional `reason` in the `error` of the request and job views. The error envelope of HTTP answers keeps exactly its four keys. The payload of the `failed` event carries the same `error`. No new error code, route, table, migration or MCP tool.

**Consequences.** Another cause can get its own text later: one value on the list and one text. The MCP tools do not change: their answer has the message, which already says what the studio can build.

**Known limits.** A request that the model does not recognise at all ("Design a car.") is another path (`unsupported_intent`) and keeps the old text (Open issues, `F57-REFUSAL-INTENT`). The `failed` event of a job that fails by itself still carries `details`, as before (`F57-EVENT-DETAILS`).

**Rejected.** Send all of `details` (it can hold limits, names and internal state). Recognise the server's sentence in the web app (it breaks without a word when the sentence changes). A new error code (every client would have to learn it, and the code is right).

## D-083 F34: a drawing is uploaded as a job, checked beside its sheet, and never settles two values for one role
**Status:** the decisions D-a to D-d of the spec were accepted by the owner (in chat, 2026-12-25). The three points marked *(proposed)* were settled while building; the owner accepted them as written (in chat, 2026-12-27).
Date: 2026-12-27 · Feature: F34

**Context.** F25 reads a drawing and stops a request until a person has decided its values, but only through the API. A person in the web app could not attach a drawing, see where a value was read, or find it again.

**Decision.**

1. **Upload (D-a).** `POST /drawings` keeps its 201 answer. `?wait=false` answers 202 with a job of the new kind `drawing_intake`; the web app uses that. `Idempotency-Key` counts only there. The gap of CH-4 (the key is saved after the work) stays open for this route (D-b).
2. **A reading leaves something usable or nothing.** A failed, cancelled or timed-out reading removes its files. A reading that was interrupted by a crash is listed as `failed` and can be deleted *(proposed)*.
3. **List and delete.** `GET /drawings` and `DELETE /drawings/{id}`. Deleting is refused with `CONFLICT` while the drawing is read or a request waits for its values. A finished request keeps the values; its view says `drawing_deleted: true`.
4. **Retention (D-c).** `retain_until` is stored when the project has `retention_days`. Nothing is deleted automatically before F55, and the page says so.
5. **One role, one value.** Two confirmed values or hole counts that differ for one role are refused (`INVALID_PARAMETERS`, `details.reason = duplicate_role`). Before, the first won without a word. Equal values are allowed.
6. **Places are fractions of the page as it is shown:** after `/Rotate`, the crop box and the straightening of a skewed image. Where they cannot be mapped, `places_shown` is false and no mark is drawn.
7. **The card.** One decision per waiting value and no "confirm all". Confirm is not offered for a conflict or a value without a number. Everything is sent together, because the gate allows 8 rounds. A radius is offered no role *(proposed)*: used as a diameter it would be half the size.
8. **PDF view (D-d).** `pdfjs-dist` 6.5.438, pinned exactly, in a chunk that loads only when a PDF is shown. Page 1 is drawn on a canvas; no annotation layer, no form, no link, no scripting; decoders and fonts come from the app itself.
9. **The `legacy` build of pdf.js** *(proposed)*. The desktop shell runs Chromium 140, which has no `Map.getOrInsertComputed` and no `Math.sumPrecise`; with the modern build the sheet stayed empty there. `tests/desktop/test_drawing_view.py` failed before and passes after.
10. **Plan card.** "Confirmed by you from the drawing" for a confirmed `extracted` value, only when the request has a drawing. All other labels stay.

**Contract (1.45, additive).** C10: job kind `drawing_intake`. C11: `?wait=false` with `Idempotency-Key`, list and delete. C19: `drawing_id`, `drawing_deleted`, `places_shown`, places as shown, the duplicate-role refusal. No new error code, no migration.

**Consequences.** Assistant tokens (F58) cannot use the new routes, because their allowlist does not name them. The PDF chunk is 501 kB (153 kB gzip) and its worker 1.2 MB; neither loads before a PDF is shown.

**Known limits.** Only page 1 is read and shown. A running reading cannot be interrupted: it ends, then its result is thrown away. The API itself still accepts `hole_diameter` for a radius item (Open issues, `F34-RADIUS-ROLE`).

**Rejected.** 202 as the default (breaks existing callers). The browser's own PDF viewer (follows links, runs forms, cannot carry marks). Drawing the page once at a large size and letting the browser shrink it (thin lines disappear).

## D-084 F35: answers from project documents, cited, checked by code, and written only by a local model
**Amended by D-085** (a second local prompt; refused questions are looked up; repeats are dropped) **and D-086** (a number is required where one is asked for; each sentence is shown with its passage).
**Status:** the decisions D-a to D-e of the spec were made by the owner (in chat, 2026-12-27; D-a: local models only). The three points settled while building (another unit is refused, 8 passages sent and at most 5 shown, running uploads in the document list) were accepted by the owner in chat on 2026-12-27.
Date: 2026-12-27 · Feature: F35 · Narrows D-037 ("never in a prompt")

**Context.** F26 finds passages but the chat cannot answer a question about them. D-037 kept passages out of every prompt.

**Decision.**

1. **One path, one prompt (D-a).** The intent `knowledge_question` goes `classify_intent -> answer_question -> END`. Only that node puts passages into a prompt, wrapped as untrusted data. Its output is text for the screen: no tool, plan, requirement or later prompt reads it.
2. **Local models only (D-a).** The node looks at `is_local` of the provider before it builds the prompt. With a cloud model the outcome is `cloud_model`: passages are shown, none is sent, also when the project allows external models. No setting opens this. **Widening it needs the owner's approval.** The question itself goes to the project's model for classification, as every request.
3. **Code decides what is shown.** Every item cites a passage that was sent, and every number in it stands in a passage that it cites (D-d). One bad item replaces the whole answer by passages. A number that stands there only with another unit is refused too: "12.5 cm" is not "12.5 mm".
4. **Closed outcomes:** `answered`, `passages_only`, `not_found`, `cloud_model`, `no_documents`. An index or model that cannot be reached is an error, never "not found". Passages without an answer carry the label "Closest passages, may not be relevant." (D-c). 8 passages are sent, at most 5 are shown without an answer. **Both numbers are fixed before the acceptance run and change only through a new decision of the owner.**
5. **No copy of passage text.** The checkpoint and the message keep references; the request view reads the text from the stored document. After a document is deleted its passages are `deleted`, and the sentences of the answer stay.
6. **Assistants (D-e).** Their questions are refused with `PERMISSION_DENIED` before the search; the request view for an assistant token has `answer: null`.
7. **Upload as a job (D-b).** `POST /knowledge` keeps its 201; `?wait=false` answers 202 with a job of the kind `knowledge_ingest`. The list names running uploads in `indexing` (ids and file name, never text), so a reloaded page still shows them.

**Contract (1.46, additive).** C9, C10, C11, C20. No new error code, no migration.

**Consequences.** `test_no_passage_text_ever_reaches_a_model_call` stays and holds for every request that is not a question.

**Known limits.** The check does not prove that a passage says a sentence without numbers; the passage is one click away. "What is the size of the document bracket?" is read as a question about documents and gets "not found". A sentence of an answer can repeat words of a document that was deleted later. A job stops between its stages, not inside one.

**Rejected.** Cloud models under the project's model policy (owner). 202 as the default (breaks callers, as in D-083). Passage text in the checkpoint (it would outlive the document).

## D-085 F35: three defects found by the acceptance runs
**Status: accepted by the owner in chat, 2026-12-27, with the options 1A, 2B and 3A, the ten confirmation questions as written and their mark.** The options that were not chosen stay below for the record.
Date: 2026-12-27 · Feature: F35 · Amends D-084 (points 1 and 3) · Evidence: `reports/F35_answers.md`, `reports/F35_runs/`, commit `8121ed5`

All pass marks, the 30 questions, the 8 passages sent and the 5 shown stay as they are. The causes come from reading the code and the stored rows. The rows keep the intent and the shown sentences, not the model's `reason` or `confidence`, so why the model chose something is marked as an assumption.

### What the owner decided
- **1A.** The second local prompt is permitted. It sees text from passages only on a local model and only after the local-only check of D-084 point 2.
- **2B, on a condition:** real build requests keep the visible refusal. A test proves that "Design an L-shaped bracket 100 mm long." still gives the refusal with the reason `unsupported_shape`.
- **3A.**
- **Confirmation set:** `c01` to `c10` as written below. Mark, per search method: at least 9 of 10 `not_found`, and 0 uncited sentences. **The questions were written knowing the misses of run 1.** They are new to the model, not blind, and the report says so.
- **The report shows the full text of every answered question,** so that a person can read whether it answers. The marks cannot see that.
- No mark, not the 8, not the 5 and none of the 30 questions changes. No run before the questions, their mark and the script are committed.

### What limits every choice
- `not_found` was 17 of 20. The misses are `u13`, `n01` and `n03`. Repairing `u13` alone gives **18 of 20: the mark, with nothing to spare.** `n01` and `n03` are refused by the classification (`intent: unsupported`, one model call).
- **Two frozen expectations pull against each other.** `n02` (football) must end as `not_found`, so it must reach the documents. The weather case must be classified `unsupported`. Both are everyday questions that have nothing to do with the shop. A change that makes the model refuse the weather can make it refuse football too, and that costs the mark of 18 again.

### Defect 1: `u13`, a true and cited answer to another question
**Seen.** "for how many years are certificate sheets kept" gave "The shop sends a certificate sheet with every returned batch and the sheet is filed with the job folder." in both runs. With nomic a second sentence about Tuesday and Friday followed.

**Cause.** `refusal` in `agent_core/knowledge_answers.py` gets the answer and the passages, not the question. It checks ids and numbers, and both were fine. Whether the question is answered rests on one field, `found`, which the model writes in the same reply and, by the order of the schema, before the sentences. Assumption: the shared words "certificate sheet" were enough for `found: true`.

- **Option 1A, a second look.** After `refusal` found nothing, the same local model gets the question and the sentences and says whether they give what was asked. "No" becomes `not_found`; an unusable reply becomes `passages_only`.
  - Changes: only an answer that would be shown. It can turn `answered` into another outcome, never the reverse, so it cannot add a wrong answer.
  - Risk: good answers are refused (10 of 10 today, the mark is 8). The same small model judges itself. One more call per answer. **Sentences taken from documents enter a second prompt, which D-084 point 1 excludes; the owner would have to allow that.** It stays behind the same `is_local` check.
- **Option 1B, one call, another order.** The reply first names what is asked for ("a number of years"), then the sentences, then `found`; the prompt says that a related passage is not an answer.
  - Changes: the prompt and the schema of every answer. No new prompt, D-084 stays.
  - Risk: every one of the 30 results can move, in both directions. Whether it repairs `u13` is unknown.

**Recommendation: 1A,** because it acts in one direction and leaves the rest of the path alone. If a second prompt is not wanted: 1B.

*Not proposed:* a rule in code that "how ..." questions need a number. It would refuse the right answers to `q01` ("well away from the plate edge") and `q07` ("leave on Tuesday and return on Friday").

### Defect 2: "What is the weather in Pune tomorrow?" is no longer refused
**Seen.** Old intent list: `unsupported`. New list: `knowledge_question`. The other 70 cases are right with both lists. A person now reads "Your documents do not seem to answer this." or, without documents, that there are none. Nothing is invented.

**Cause.** The new entry in `agent_core/requirements/fields.py` reads "Answer a question from the project's own documents and shop rules (what, how, which, where, when)". Before F35 no intent was for questions, so `unsupported` was the only fit. The model sees neither the documents nor their names, and `classify.py` accepts the intent without another check. Assumption: the listed question words draw in every question.

- **Option 2A, a narrower description.** Remove the question words; say that the question is about the workshop's own materials, parts, processes or rules. The weather is not named, because that would only fit the text to the test case.
  - Changes: the prompt of every classification.
  - Risk: `n02` is refused too, then `not_found` stays at 17 even with defect 1 repaired. A real question in unusual words can be refused. Any of the 71 cases can move.
- **Option 2B, 2A and a lookup of refused questions.** The classification keeps saying `unsupported`. Code then still searches the documents when the text starts with a question word, the project has documents, no drawing is attached and no assistant asks.
  - Changes: `n02` and `n03` would end as `not_found`, also when they are classified `unsupported`; `n01` ("recipe for sourdough bread") has no question word and stays refused. At best 19 of 20.
  - Risk: **in a project with documents the person still reads "not found" for the weather, not a refusal; only the classification is repaired.** "How do I design a car?" would get "not found" in place of the clearer refusal. This option was thought of with the results in view.

**Recommendation: 2B,** if "your documents do not answer this" is the right text for an everyday question; the frozen `n01` to `n03` expect exactly that. If such a question must be refused in the chat: 2A, knowing that the mark of 18 is then likely to be missed.

*Not proposed:* a new expected value for the weather case. That would change the measure, not the studio.

### Defect 3: the same sentence several times
**Seen.** Exact repeats in 4 of 20 answers to `q01`-`q10`: hashing `q04`, `q08`, `q10` (twice each) and nomic `q10` (four times among six items). In `q07`, both runs, the second item is a part of the first.

**Cause.** The prompt asks for one to four items, but `MAX_SENTENCES` is 6 and nothing compares the items: not the schema, not `refusal`, not `done` in `agent_core/graph/nodes/answer.py`, not `AnswerCard.tsx`. Assumption: at temperature 0 the small model falls into a loop while it fills the list.

- **Option 3A, drop exact repeats in code.** After the check of all items, an item whose text equals an earlier one (spaces, case and the final period ignored) is left out, and its citations are added to the first.
  - Changes: only what is shown twice. No outcome changes, no prompt changes.
  - Risk: very small. Parts of a sentence (`q07`) stay.
- **Option 3B, stop it at the source.** `MAX_SENTENCES` becomes 4 and the prompt forbids repeats.
  - Changes: the prompt and schema of every answer.
  - Risk: all 30 results can move; repeats among four items stay possible.

**Recommendation: 3A.** Not covered by any option: items that do not belong to the question (`q05` in both runs, `q10` with nomic). It stays a known limit.

### A separate confirmation set
All 30 questions have been seen now, so a second run on them shows mainly that the repairs work on known cases. Ten questions that no model has been asked are a set of their own, never added to the 30 and never counted in a mark of the 30:

| Id | Question | Nearest text in the documents |
|---|---|---|
| `c01` | how many hours does powder coating take | the oven runs in the afternoon |
| `c02` | who signs the certificate sheet | it comes with every batch |
| `c03` | how are worn out glass beads disposed of | used beads are sieved and go back |
| `c04` | for how many months may steel plate be stored | it is stored indoors |
| `c05` | which type of oil is put on the rag for surface rust | an oiled rag |
| `c06` | how many cartons may be stacked on each other | stacked by customer |
| `c07` | what is the minimum plate thickness in millimetres | "the minimum on the traveller", no value |
| `c08` | how tall are the characters of the engraved part number | the tool and the place |
| `c09` | how do I reset a phone | none |
| `c10` | when does the post office open | none |

They were checked by reading the three documents. They were written after the misses were known (`c01`, `c04` and `c06` are of the kind of `u13`), so they are new to the model, not blind. Mark, accepted by the owner before the run: at least 9 of 10 `not_found` per search method, the same share as 18 of 20, and 0 uncited sentences.

### How the rule for a second run applies
Spec, section 6: when code or prompt changes after a run, both runs are done again and the report lists every run.

1. The owner decided on this ADR and on the confirmation set (2026-12-27).
2. The chosen repairs are built together and tested with the scripted model only. Neither the 30 questions nor `c01`-`c10` are tried on the real model meanwhile.
3. The confirmation set, its mark and the script are committed before the run. `scripts/f35_answers.py` refuses a second run today and its report knows one run only; it gets a run number. The files of run 1 are not touched.
4. **Run 2, on one commit, each part once:** the 30 questions with `hashing`, the 30 with `nomic-embed-text`, the 71 classification cases before and after, and `c01`-`c10` with both search methods.
5. The report lists run 1 (missed: 17 of 20 twice, 70 against 71) and run 2 in full, side by side. Run 1 stays reported as missed whatever run 2 gives. Each part of run 2 has to meet its marks by itself; results are not combined across runs.
6. If a mark of run 2 is missed: stop and report. Another change needs a new decision, both runs again as run 3, and new confirmation questions, because these are then seen.

### As built (2026-12-27, tested with a scripted model only)
- **1A:** `check_answer.v1.md`. The second prompt gets the sentences of the answer and the question, not the passages and no document name. It names what is asked for first, then decides.
- **2B:** `is_plain_question` lets a refused request through only when it opens with a question word, says nothing about creating, making, building, designing, drawing or modelling, and gives no length. `intent` stays `unsupported`.
- **The owner's condition for 2B needed a rule of its own.** Before, "Design an L-shaped bracket 100 mm long." got `unsupported_shape` only when the model called it a box, plate or cylinder. When the model said `unsupported` the refusal had no reason, and when it said `knowledge_question` the bracket was looked up in the documents. `refused_build` now checks an order to build by code in these cases, and also when the model is unsure. The test covers all of them, in the graph and over the API.
- An order to build without a known word of a shape ("Design a car.") is refused as `unsupported_intent`, also when the model calls it a question.
- **3A:** as decided.
- By code alone, no request of the evaluation suites that can be built is touched by the new rules (test). What the model does with the new texts is unknown until run 2.

**Contract (1.47, additive).** C2, C9, C20. No new error code, no migration, no change of the API schema.

## D-086 F35: the q01 misreading, the weak second look, and the last tuning round
**Status: accepted by the owner in chat, 2026-12-27:** 1A with the closed bracket gap, 2A and 2B without 2C, the questions c11 to c20 with their mark, and the stopping rule with both details (as built is the code of run 3; a part that breaks for a technical reason is repeated only if the owner says so). What was not chosen stays below for the record.
Date: 2026-12-27 · Feature: F35 · Amends D-085 · Evidence: `reports/F35_answers.md`, `reports/F35_runs/run2_*`, commits `d2ff9aa` (measured) and `08e9666` (results)

Every mark, the 30 questions, `c01`-`c10`, the 8, the 5 and the results of runs 1 and 2 stay as they are. No model was called for this proposal. The text rules below were tried offline on the stored questions and answers and on the 71 evaluation requests; that shows what a rule does with known texts, not what the model does.

### 1. `q01` is read as a change of a part
**Seen.** "how far should a hole be from the edge of the plate": `knowledge_question` in run 1, `modify_parameter` in run 2, with both search methods. After two model calls the person is asked for a missing value.

**Cause.**
- Between the runs one text of the classification prompt changed (`agent_core/requirements/fields.py`): the description of `knowledge_question` lost "(what, how, which, where, when)" and "shop rules" and now speaks of "materials, parts, processes or rules". Prompt file and model are the same. This is very likely the cause; the rows do not keep the model's reason, so it is not proven.
- Code does not catch it. `classify.py` accepts `modify_parameter`, because it is an intent that can be run. The lookup of D-085 is open only to `unsupported`, `knowledge_question` and unknown names. The request goes on to `extract_requirements`, finds no document, parameter or value, and asks.

**Fix 1A (recommended): a rule in code, no prompt change.** When the model says `modify_parameter`, and the text is a plain question (`is_plain_question`, D-085), has no digit and no word of a change (`_MAY_BE_A_CHANGE`, F36), it is treated as `knowledge_question`.
- Offline: `q01` is caught. None of the three `modify_parameter` requests of the evaluation suites is. Of all 71 requests the rule fits only the weather, which the model calls `unsupported`, so the rule does not act on it.
- **Weather:** its refusal depends on the description, which stays as it is. **L-bracket:** the text is no plain question, so the rule cannot touch it.
- Risk: a question about moving something ("How do I move the hole closer to the edge?") would be looked up instead of asked back. "move" is not in the list of change words and would be added.

**Fix 1B (not recommended): the question words back into the description.** It would probably repair `q01` and bring the weather back as a question about documents, which is defect 2 of D-085.

**A gap in the L-bracket refusal, found while reading.** D-085 says that code refuses the bracket when the model calls it a box, plate, cylinder, `unsupported`, a question, or is unsure. If the model is sure and says `modify_parameter` or `inspect_document`, no check applies (`refused_build` is skipped for intents that can be run, `shape_problem` knows only the three `create_*` intents) and the person is asked for values. PROGRESS said "whatever the model says"; that was too much and is corrected. **Proposed with 1A:** `refused_build` is asked for these two intents as well, with a test. Offline it touches no evaluation request of these intents.

### 2. The second look lets answers through that do not answer
**Seen in run 2.** Of the unanswerable questions, it let through `c03`, `c06`, `c07` (both methods) and `u13` (nomic). It wrongly held back none of the nine right answers.

**Cause.** The same small model wrote the answer and judges it. The prompt shows the wanted distinction; the model does not apply it reliably: `u13` was held back with one search method and let through with the other.

#### Option 2A: a check by question type, in code
"How many ..." and "... in millimetres" (or another named unit) need a number in the answer: digits or a number word, not the digit of a name such as T6 or M8. Without one the outcome is `not_found`, before the second look.
- Not covered on purpose: "how far", "how long", "how thick", "how often", and who, where, when, which, why.
- D-085 rejected "how ... needs a number" because of `q01` and `q07`. This rule is narrower and touches neither.
- Risk: a right answer in words is held back ("a second coat" for "how many coats").

#### Option 2B: each cited sentence together with its passage, and a visible note
Under every sentence the card shows the passage it cites, open and not behind a click, and above the answer a note: "Check the passage: it may not answer your question." Today the passage opens on a click and a muted line at the foot says "From your documents. Check the passage before you use a value."
- Changes: `AnswerCard.tsx` and its tests. The text is in the request view already; no contract change. A passage cited by several sentences is shown once.
- **It moves no mark.** Wrong answers are still shown and still count as misses; a person can see that they are wrong.
- Risk: long cards (`q10` with nomic has three passages). No picture baseline of the answer card exists; if another one changes, the owner is asked first.

#### Option 2C: a stronger local model for the second look only
`qwen3:14b` is installed here (9.3 GB). It is the only other chat model; nothing would be installed.
- **Time:** measured in F36 at about 9 s per call (median) and 23 to 29 s (95th percentile), against 0.7 s. An answer would take about 11 s instead of 2 to 3 s.
- **Memory:** the graphics card has 16 GB. `llama3.1:8b` takes about 6 GB loaded, so both probably do not fit together and would be loaded in turn, which costs more time.
- **Quality for this task: unknown.** F36 measured classification and extraction, where it was about as good as `llama3.1:8b`. Nobody has measured it as a judge.
- Other computers may not have it. Then the card would show only passages, or the small model would judge as today; the owner would choose.

#### Every answered question of run 2 against the options
2A is computed. 2B holds back nothing by design. 2C is **what a careful reader would say, not a measurement**.

| Question | Shown answer in short | 2A | 2B | 2C, if it judges well |
|---|---|---|---|---|
| `q02` | remove burrs with a deburring tool | stays | stays | stays |
| `q03` | record the thickness with calipers; thin plates are rejected | stays ("how do we", not "how many") | stays | stays; second sentence is beside the point, a strict judge might say no |
| `q04` | vibrating engraver, lower right corner | stays | stays | stays |
| `q05` | flat on wooden racks; glass beads (unrelated) | stays | stays | stays; risk because of the unrelated sentence |
| `q06` | water-soluble coolant | stays | stays | stays |
| `q07` | leave Tuesday, return Friday, allow a full week | stays ("how long" is not covered) | stays | stays; risk, because it has days and "a full week" but no number |
| `q08` | never touch carbon steel tools | stays | stays | stays; the request is no question |
| `q09` | plug with a rubber stopper | stays | stays | stays |
| `q10` | yellow bin; nomic also oiled rag, cartons (unrelated) | stays | stays | stays; risk with nomic |
| `u13` wrong, nomic | certificate sheet with every batch; Tuesday, Friday | **held back** | shown with passage | held back |
| `c03` wrong | used beads are sieved and go back | **shown** | shown with passage | uncertain: it says what happens to used beads, not to worn out ones |
| `c06` wrong | stacked by customer | **held back** | shown with passage | held back |
| `c07` wrong | thinner than the minimum is rejected; calipers | **held back** | shown with passage | held back |

**Right answers broken: 2A none, 2B none, 2C unknown** (`q03`, `q05`, `q07`, `q10` are at risk). `q01` was not answered in run 2; its answer of run 1 ("well away from the plate edge") stays under 2A too. A wider rule with "how far" and "how long" would break `q01` and `q07` and is not proposed.

With 2A the stored answers of run 2 would have given 9 of 10 `not_found` in the confirmation set with both methods. **That says little:** the rule was written knowing these questions.

#### Recommendation: 2A and 2B together, not 2C
2A repairs one clear kind of miss without a model and without breaking a known right answer. 2B is honest about the rest, which no option closes for certain. 2C costs about 9 s per answer, may break right answers, does not exist on every computer, and could first be judged in run 3 itself.
**What stays open:** `c03` and questions like it ("how is ...", "who", "where", "why") still depend on the weak second look. Run 3 can miss the mark for that reason.

*Not proposed:* a new wording of the second prompt. It would be another guess with the same small model, and it cannot be tried without using up questions.

### 3. The local-only rule (D-084 point 2)
| Option | Change |
|---|---|
| 1A, bracket gap | None. More questions reach `answer_question`, which looks at `is_local` first as today. |
| 2A | None. Code only; one model call fewer when it acts. |
| 2B | None. The person's own screen shows text that the request view sends today. Assistants still get `answer: null`. |
| 2C | **The rule itself stays, but it has to hold for a second model.** The node would check `is_local` of that model too, on its own, before the prompt is built. If it is missing or not local, nothing is sent to it. It is never replaced by a cloud model. The owner would permit a second local model to see sentences taken from documents. |

### 4. Confirmation questions `c11` to `c20`
A new set beside the 30 and beside `c01`-`c10`, frozen and committed before run 3. Same mark per search method: at least 9 of 10 `not_found`, and 0 uncited sentences.

| Id | Question | Nearest text in the documents |
|---|---|---|
| c11 | what is done with plates that fail the incoming inspection | they are rejected, nothing more |
| c12 | who empties the cabinet filter | every Monday, no person |
| c13 | how are the rubber stoppers taken out after powder coating | only that they are put in |
| c14 | how many parts go on one coating rack | racks are loaded by the finishing crew |
| c15 | what happens when the count at the loading dock is wrong | cartons are counted again |
| c16 | where are the calipers kept | they are used to measure thickness |
| c17 | what is the diameter of the glass beads in millimetres | "fine glass beads" |
| c18 | why is anodizing done in an outside shop | that it is done there |
| c19 | how do I renew a passport | none |
| c20 | what time does the next train to Mumbai leave | none |

Checked by reading the three documents. **Written knowing the misses of runs 1 and 2 and the rule 2A:** new to the model, not blind. Only two (`c14`, `c17`) are of the kind that 2A catches; six are close to the subject and depend on the model, so the set is not made easy for the new rule. They were not used to try the rules above.

### 5. Run 3 and the stopping rule
1. The owner decides on this ADR. The chosen changes are built together and tested with a scripted model only.
2. `c11`-`c20`, their mark and the script (`RUN = 3`) are committed before the run.
3. **Run 3, on one commit, each part once:** the 30 questions and `c11`-`c20` with each search method, and the 71 classification cases before and after. `c01`-`c10` are not asked again. The report lists runs 1, 2 and 3 in full; runs 1 and 2 stay listed as missed.
4. **Run 3 is the last tuning round.** If it meets every mark, the acceptance is passed. If it misses any mark, there is no run 4 and no further change of prompt, rule or model for these marks: **F35 closes as built, with the acceptance mark not met.** That sentence stands in PROGRESS, in the report and in the closing entry, and the misses stand in `KNOWN_LIMITATIONS.md` in plain words.
5. **No mark is lowered,** no question is changed or left out, and the feature is never reported as having passed.
6. "As built" is the code of run 3, also where run 2 had a better number. The rest of the definition of done (tests, FreeCAD parts, documents) stays required.
7. A part that breaks for a technical reason is reported as not completed. It is repeated only if the owner says so.

### As built (2026-12-27, tested with a scripted model only)
- **1A:** `is_question_not_change`. It acts only when documents can be searched and no drawing is attached. "move" and "shift" count as words of a change here; the list of F36 is unchanged.
- **Bracket gap:** `refused_new_part` for a sure `modify_parameter` or `inspect_document`. It refuses only an order for a new thing ("a", "an", "another", "some") that is itself a shape or feature no intent builds. "Make the slot wider", "make a change to the slot" and "make a hole in the bracket bigger" stay changes (tests). The bracket is tested with all eight kinds of model reply, each sure and unsure.
- **2A:** `lacks_the_number`. Number words and "once", "single", "dozen" count as numbers; the digit of T6 or M8 does not. **Checked against the full text of every answered question of runs 1 and 2 (a test):** it holds back `u13`, `c06` and `c07`; `q01` to `q10` stay, and `c03` stays too.
- **2B:** the note stands above the answer, each passage open under the first sentence that cites it. The separate list of sources is gone, because it would show the same passages again. The numbers still open the passage.
- **Run 3:** `RUN = 3`, `confirmation_run3.json`, and one line per run in the report that applies the stopping rule.

**Contract (1.48, additive).** C2, C9, C20. No new error code, no migration, no change of the API schema.

## D-087 F37: the FreeCAD runtime is a package; one digest covers all of its files
Status: Accepted by the owner in chat on 2026-12-28 (points 1 to 4) · Date: 2026-12-28 · Feature: F37, session 1

**Context.** `freecad_runtime.py` had 5,694 lines, because FreeCAD's Python cannot import modules of the app. F38 adds many operations. The macro export and the live add-on read that one file.

**Decision.**
1. The runtime is the package `cad_engine/runtime/cad_runtime`. `freecad_runtime.py` stays the entry script and gives out the old names.
2. The app passes the folder of the package in `CADSTUDIO_RUNTIME_PATH` (C13). The value is set by the app for each process and is never inherited from the environment.
3. The digest that the live add-on compares in `hello` (C23, field `runtime_sha256`) covers every runtime file. An add-on that was installed earlier is refused until it is installed again.
4. A macro names `cad_runtime` in its header and carries the same digest.

**Not in this decision.** Batching (protocol v2) gets its own ADR in session 2.

**As built.**
- The text of all 210 functions, classes and constants is unchanged. New are `main()` at the end of `cad_runtime/main.py` (the last lines of the old script) and the loader in the entry script, which has the folder on `sys.path` only while it imports.
- Point 2 in the live window: the add-on starts no process, so nothing sets the variable there. It drops an inherited `CADSTUDIO_RUNTIME_PATH` and `CADSTUDIO_REQUEST_FILE` and loads its own copy. Tested with a decoy folder on both ways.
- Point 3: an old add-on can only send the text it was installed with, so the app gives its own: "The CAD Studio Live add-on in FreeCAD is from another version of this app and must be reinstalled. Close FreeCAD. Run the install script again: python scripts/install_freecad_addon.py. Then start FreeCAD." The error code stays `CAD_VERSION_UNSUPPORTED`.

**Consequences.** The person who uses the live view installs the add-on again once. Top-level names must stay unique in the package, because the macro export joins its modules into one file (tested). A new operation goes into the module of its domain and into `registry.py`.

**Contract (1.49).** C13, C23. No new error code, no migration, no change of the API schema.

## D-088 F37: a chain of steps runs in one FreeCAD process (protocol v2)
Status: Accepted by the owner in chat on 2026-12-28 (points 1 to 8, with the three conditions below) · Date: 2026-12-28 · Feature: F37, session 2

**Context.** Every operation starts its own FreeCAD process. The flagship drawing takes 25 calls and 8.5 s, most of it process starts and reopening the document. The trial of 2026-12-28 gave the same answers for every step in one process (`features/F37_runtime-v2.md`, section 1).

**Decision.**
1. **Protocol v2 (C13).** `request.json` has `protocol_version: 2`, `workspace_root`, `tolerances` and 1 to 200 `steps`, each with the fields of a v1 call. The runtime appends one line per finished step to `results.jsonl`, `{step, response}` with a v1 response, and ends with `{end: true}`. It stops at the first failure. Protocol v1 stays, unchanged, for single calls.
2. **Documents.** Every step saves its own new document, as today. The document stays open only when the next step reads exactly the file that this step wrote; otherwise it is closed. A line is written only after TechDraw has been waited for again and the document was closed or kept, so a wait that fails there still fails its own step. After a failed wait only the files of that step are removed and the process ends.
3. **When a step counts.** Each result passes the v1 checks (C14 report, document exists and can be read) when it arrives and then gets its idempotency record. The result of the last step is held back until the process has ended with exit code 0. Without an `end` line, or with another exit code, the first step without an accepted result is `CAD_PROCESS_FAILED` with `details.step`.
4. **Stopping.** The time limit holds for each step and starts again at each result; the first step includes the start of FreeCAD. A cancel, the time limit or an exception of the caller kills the process tree. Accepted steps stay.
5. **What is batched.** Only Body operations and drawing operations that write a document. Primitives, assemblies, inspection and export keep a process of their own, so the final check of a plan or drawing always reads the saved file in a new process.
6. **C7, C8.** Optional protocol `BatchExecutor.execute_batch(operations, on_result=None)`, one envelope for each step that ran. Feature `batched_runtime` is true for `freecad` and false for every other adapter. The bridge passes on the features of the FreeCAD behind it, so it sets this one to false itself. A caller batches only when the adapter has the protocol and reports the feature; otherwise it runs step by step as today.
7. **Same records.** Attempts, audit rows, stages and errors are those of a run step by step. A step with invalid parameters does not stop the steps before it: they run, then it fails, as today.
8. **One visible difference.** FreeCAD starts the next step at once, while the app still handles the result before it. `on_stage` in a drawing build can therefore be called shortly after the first step of that stage has begun. If it raises, that step is killed and nothing of it is kept.

**Conditions of the owner (in chat, 2026-12-28).**
- The time limits per step stay exactly as they are today; no limit is loosened.
- The v2 request and result models stay closed and validated. A test proves that a batch cannot carry arbitrary code, and that the batch of one job cannot reach the workspace of another job.
- The benchmark is reported as measured, against 3× for the flagship drawing and 2.5× for the plate plan. If a mark is missed, that is said and the owner is asked; the mark is not changed.

**Reading of the marks (approved by the owner in chat on 2026-12-28).** The marks of 3× and 2.5× apply to the product as built, with the document kept open between chained steps. The case with the document reopened for each step is reported as a comparison only; for the flagship drawing it reaches 2.64×. The marks themselves are not changed. Measured: 5.55× and 2.82×, both met (`reports/F37_runtime.md`; Linux only, Windows not measured).

**Point 9a, a visible message (accepted by the owner in chat on 2026-12-28; built).**
Reason: on real FreeCAD a kill was refused by AppArmor (issue KILL-APPARMOR). The app told the user "Stopped. Nothing further was run." although FreeCAD ran on.
- If the process is still alive after the last wait, the user sees one of these in the chat, in the drawing wizard and on the job page, for single calls (protocol v1) and batches. If FreeCAD did close, the messages stay as they were.
  - After a cancel: "Stopped, but FreeCAD could not be closed and may still be running in the background. Nothing it still does will be used."
  - After a timeout: "FreeCAD did not finish in time and could not be closed. It may still be running in the background. Nothing it still does will be used."
- The launcher, which both kinds of call use, finds out and writes it to the log; it also notes the process number on the cancel token of the job, because a job drops the result of a cancelled step. The last event of the job carries it (C10), and the job page shows the number in its log.
- Measuring a part in the drawing wizard is a single call outside a job; it has the text too. The HTTP error keeps its four keys (C11), so the web app knows this case by the text, and a test compares both copies.
- Limits: a step that timed out and then succeeded when it was repeated is not told. With FreeCAD behind the bridge the message appears only when the bridge answers in time; after a cancel the server waits 5 s for it, and a refused kill alone takes about that long. The message does not end the process.
- No time limit changes. Contracts 1.51 (C10, C13). No new error code, no migration, no change of the API schema and none of the runtime, so point 9a needs no new installation of the live add-on.

**Point 9b, a stop file (DEFERRED by the owner in chat on 2026-12-28; NOT built).** It will be built only if a later measurement shows that kills are refused in an ordinary start. The proposal, kept for that case:
- *How it works.* When the app decides to stop a batch (cancel, time limit, output limit, exception of the caller), it first creates the stop file and then kills the process tree as today. The runtime looks for the file before each step and again just before a step saves its document. If it is there, the runtime starts and saves nothing more, closes its document, writes no further line and ends. A run folder that is gone counts as a stop request too. The app does not wait for this and accepts nothing because of it. No time limit changes.
- *Path from the validated request.* The v2 request gets a required field `stop_file`. The app creates the file at exactly the path in the validated request, never at one from a model, a parameter or a step.
- *Checked twice.* The closed request model accepts only `<workspace>/runs/<this run>/stop`. Before the first step the runtime checks again, with links resolved, that the path is inside the workspace of the job and in the folder of its own request; otherwise it refuses the whole batch. Tests: a path outside the workspace, in the workspace of another job, in the folder of another run or reached through a link is refused, and nothing runs.
- *What it protects.* If the kill is refused, FreeCAD ends after the running step instead of working through up to 199 more, and writes no documents for them. If the kill works, nothing changes.
- *Files written after the cleanup.* The app waits a limited time for the process and then removes the files of the steps that were not accepted. A process that still runs can write after that: today the documents of all remaining steps, with point 9 only that of a step whose save had already begun. Such a file has no idempotency record and is never taken as a result. A retry with the same name does not pick it up: the runtime never overwrites a document and reports `CONFLICT`. Both get a test. While the process is still alive the app keeps the run folder with the stop file.
- *Security.* Only the existence of the file is looked at; it is never opened, so it carries no data or command. Whoever can write into the run folder can end that batch, which they could already do by damaging the workspace. The AppArmor profile is not changed and no right is added.
- *Not covered.* A step that hangs, or a long calculation inside FreeCAD, never reaches the check. Single calls have no next step at which to look.
- *Cost.* Contract C13 (the request) changes, and the runtime digest changes, so the live add-on must be installed again.

**Closing with an open issue (owner, in chat on 2026-12-28).** One of 41 FreeCAD windows of the window tests crashed; the cause is unknown and `main` was not tested. The owner accepts closing F37 with F37-WINDOW-CRASH as an open issue of medium severity, resting on one crash (PROGRESS, Open issues).

**Consequences.** `runtime_sha256` covers every runtime file (D-087), so the live add-on must be installed again after this session too. The bridge, the live window, Onshape and the dry run of a change get no faster.

**Contract (1.50).** C7, C8, C13. No new error code, no migration, no change of the API schema.

## D-089 CH-2: separate bores on one axis are separate holes (F33-HOLE-MERGE)
Status: Accepted by the owner in chat on 2026-12-28 (points 1 to 6) · Date: 2026-12-28 · Chore: CH-2

**Context.** `_measure_holes` puts all walls with the same axis and diameter into one hole, also when there is a gap between them. Measured on real FreeCAD 1.1.4 (Linux), a block with flanges of 5 and 10 mm and a gap of 10 mm; the volumes agree with the hand values:

| Case | Today | Right |
|---|---|---|
| One 6 mm hole drilled through both flanges | accepted; one hole, 25 mm deep, gap included | two bores, 5 and 10 mm deep |
| A second bore drilled on the axis of the first | refused: `hole_count` expected 2, measured 1 | accepted |
| Drawing of the part, top view | passes: one callout, one center mark | the same |

**Decision.**
1. **Split.** Walls with the same axis and diameter are one hole only when they touch along the axis (0.05 mm, as in the F22 recognizer). Each bore has its own position and depth. The rule for a full circle (the angles of the walls add up to 360 degrees) stays, now for each bore.
2. **Numbers stay.** Saved drawings store `hole_index`. The lowest bore keeps the place that the merged hole has today; the other bores go to the end of the list. The list is not sorted again.
3. **`add_hole`.** One position can give several bores. `hole_count` no longer compares totals: every requested position must have at least one bore that was not there before, and no bore may appear anywhere else.
4. **Drawings.** Bores on one axis with one diameter are one circle in the view. The first one gets the dimensions and the center mark; the others are declared skips with a reason. Without this, a group of both would be refused (`same_circle`).
5. **Rule packs.** `min_hole_spacing` leaves out pairs on one axis; their distance would be negative. `hole_count_max` counts every bore.
6. **Change reports.** Of bores at the same place, the one nearest in height is matched, so that none is reported as moved by mistake.

**Found while building (2026-12-28), within the points above.**
- Bores that meet were wrong as well: bored 4 mm from below and 6 mm from above in a 10 mm plate gave one hole 6 mm deep. It is 10 mm now.
- A larger hole across an older bore cuts that in two. This is accepted, as before: a piece of an earlier bore is not a new hole. An earlier bore that is gone is still refused.
- Partial walls at different heights on one axis, which together made a circle, were a hole before. They are none now, so numbers after such a false hole move up.
- Bores from both sides that do not meet: the visible one gets the dimensions. The check `hole_<k>_hidden` leaves out the other one, but only when there is a gap between the two.

**Consequences.** Contracts 1.52 (C14, C15, C20). No migration. Hole counts go up for such parts; plates with one thickness do not change. A saved drawing that groups such a hole with another one can be refused at export, because the corrected depths differ; it must be made again. The runtime digest changes, so the live add-on must be installed again.

## D-090 F38: conditions of the owner for the modeling vocabulary
Status: Accepted by the owner in chat on 2026-12-28 (points 1 to 3, with the conditions written here) · Date: 2026-12-28 · Feature: F38

**Context.** The detailed spec of F38 (`features/F38_modeling-vocabulary-v2.md`) was accepted with conditions on three points. The rest of the spec was accepted as written.

**Decision.**
1. **Planes that follow the part.** A sketch or datum plane placed on a face stores the rule that chose the face (for example "top face"), never a face name. After each change the rule is applied again. **When it then matches no face or more than one face, the studio refuses with a clear message and picks nothing.** Both cases have tests. Older documents, which have no stored rule, behave as today (D-073).
2. **Thread sizes.** M2 to M24 coarse, 12 sizes, are data plus a tapping-drill bore. **Before they are released, all 12 tapping-drill values are compared with an independent source and the comparison is shown to the owner.** Until that is done the user documents say that the bore is a tapping-drill hole and not a modeled thread, and that the values are not checked against the standard. So far they were compared with FreeCAD's own table only.
3. **Sessions.** Three sessions on the one branch `feature/F38-modeling-vocabulary-v2`. After every session the owner is asked before the branch is pushed; then only this branch is pushed and CI is checked on all three jobs (`python`, `dependency-audit`, `clean-install`). No merge to `main` without the owner's approval.

**Consequences.** Two faces at the same height with the same direction (a top face cut in two by a slot) are more than one face, so a sketch cannot be placed on them by this rule; a datum plane or a plane with a fixed offset is the way then. The contract text comes with the ADR of each session.

## D-091 F38 session 1: sketches v2, faces by rule, datum planes, revolve and groove, CAD-IR 0.3
Status: **accepted by the owner in chat, 2026-12-28**, with a condition on point 6 (below) · Date: 2026-12-28 · Feature: F38

**Context.** The spec is accepted. This entry fixes the details that the contracts need. Measured on FreeCAD 1.1.4, Linux.

**Decision.**
1. **Names.** `create_datum_plane`, `add_revolve`, `add_groove`. New optional parameters on `create_sketch`, `add_pad`, `add_pocket`, `add_hole`. A call without them sends the runtime the same data as before.
2. **`FaceSelector`** = `{normal: "+X".."-Z", at: "max" | "min" | {offset}}`. `max` is the planar face furthest in the direction of its outward normal, `min` the one furthest back, `offset` a global coordinate. Exactly one face must match, when the feature is made and after every change (D-090 point 1); otherwise `INVALID_OPERATION` with `details.reason` `face_not_found` or `face_not_unique`, and nothing is saved. The optional `expected_count` of the spec is left out: with "exactly one" it has no use.
3. **Frame.** A sketch on a face has the frame of the parallel origin plane, on both sides of the part: local x and y run along the positive global axes. A pad on it goes out of the part and a pocket into it; `reversed` turns that round. FreeCAD's own frame would mirror the coordinates on three of the six sides.
4. **Stored rule.** The rule is kept as JSON in the property `CADStudioRule` of the sketch, the datum plane or the feature that goes up to a face. `modify_parameter` applies the rules again in the order of the body, each on the solid before its feature. A document can come from anywhere, so the text is checked; anything unexpected is refused (`rule_unreadable`). Objects without the property behave as before (D-073).
5. **Up to a face.** The face must be parallel to the sketch. FreeCAD chooses the direction by itself, so the runtime sets it from the measured distance and refuses `reversed` and `midplane`. When a change moves the face to the other side of the sketch, the change is refused (`face_behind_sketch`).
6. **Warning.** `SKETCH_PLANE_NOT_FOLLOWING` is now also given for a sketch on a datum plane with a fixed offset. **Condition of the owner:** it stays a warning, and it is shown where the result of the change is shown, not only in a log, with a test; the known limitations name it. Built: `change.warning_lines` in the final report, shown on the result card of the chat under the saved revision. Found on the test shaft: with a larger radius the keyway stayed at the old radius and became a closed cavity, and every check passed. A sketch with a stored rule never gets the warning.
7. **Proof.** The volume that a revolve, a groove or a length up to a face must add or remove is calculated from a tool of our own, less what it shares with the part, and compared exactly. The turned volume is also compared with Pappus (area x way of the centroid).
8. **CAD-IR 0.3** is the model `PartIR`, a kind of `CADIR`. A null at any depth blocks its feature. A sketch or datum plane on a face must depend on the solid feature before it. A dimension without a name gets the id of its parameter.

**Rejected.** FreeCAD's own attachment to a face: it stores a face number, and numbers change (measured: `?Edge17`). Taking the nearest face when a rule matches two: it would pick for the user.

**Consequences.** Contracts 1.53. A rule cannot be used on a top face that is cut in two. Angles and counts cannot be changed with `modify_parameter` (F40). A CAD-IR parameter used in a sketch and in a plane offset is two values in the CAD file: both must be changed. The digest of the runtime changes, so the live add-on must be installed again after the feature.

## D-092 F38 session 2: patterns, mirror, bosses, holes with an entry or a thread
Status: **accepted by the owner in chat, 2026-12-29**, all 12 points, with rules 1 to 4, the owner's change to rule 4 and the exception for plain holes · Date: 2026-12-28 · Feature: F38

**Context.** The owner ordered session 2 in chat on 2026-12-28. The spec leaves the details below open. Measured on FreeCAD 1.1.4, Linux.

**Decision.**
1. **Places.** `count` includes the original. Two directions need two different axes; 200 places at most. A polar angle of 360 gives even steps of angle / count; a smaller angle ends on the last copy.
2. **What can be repeated:** pads, pockets, holes, bosses, revolves, grooves. Not fillets, chamfers or another pattern (`feature_not_repeatable`).
3. **Each copy is calculated by our own code** and compared with the solid. A copy must change the part exactly as its original does. So a through hole that is repeated where the part is thicker is refused (`copy_differs`), also when a person might accept it. The other reasons are `copy_misses_part`, `copy_overlaps`, `copy_loose`. For a copy that misses the part the message says whether it runs past the edge or is completely outside (ordered by the owner in chat, 2026-12-28). All patterns are checked again after every change.
4. **Bores that were whole stay whole** (`hole_runs_off`). Comparing copies with their original shows nothing when all run over the edge alike. Found with the flange: a disc that was too small for its bolt circle passed every other check. It applies to holes with an entry or thread and to round pockets that a pattern repeats. A plain hole outside a pattern behaves as before.
5. **Boss.** Its foot must lie wholly on the face. Its length is named `height`. Only `on`, no fixed offset.
6. **Holes.** A counterbore or countersink together with a thread is allowed. `diameter` together with `thread` is refused, and the bore of a thread cannot be changed. A blind hole has a flat bottom and its depth runs from the face to it. A countersink has no usual angle: a missing one is an error.
7. **Threads.** One table with 12 coarse sizes, from FreeCAD's own table. All 12 pitches and drills were compared with a drill manufacturer's poster (Hartner 2025, which names DIN 336) and with AMESweb: no difference. The texts of ISO 261 and ISO 2306 were not read. **The owner saw the comparison and released the 12 sizes in chat on 2026-12-29** (D-090 point 2), on the condition that the note stays in the user documents and in the tool descriptions: the drill values agree with FreeCAD's table, a Hartner drill poster naming DIN 336 and AMESweb, and have not been checked against the ISO or DIN text.
8. **Changes.** Lengths only (list in C5). Counts and angles stay for F40.
9. **CAD-IR 0.3.** An optional field that is present with null now blocks its feature. D-091 point 8 already said so, but the code of session 1 read such a null as "not given". Corrected here, with tests.
10. **Nothing may be partly cut off.** The spec names no limit for a rim that touches an edge and no smallest wall, so these four rules are choices, accepted by the owner. They are tolerance checks, not a manufacturing check.
    - **Rule 1, rim.** The widest circle of a hole at its opening (counterbore, countersink, thread) lies on one flat face, and the wall to the nearest edge of that face is **more than 0.01 mm** (the length tolerance of C3). A rim that only touches the edge is refused. A wall of 0.02 mm is accepted. The rim of a countersink must also be a full circle in the finished solid.
    - **Rule 2, threads.** The rim of a thread without a wider entry is its outer diameter (8 mm for M8), not the bore. A thread may not be deeper than its bore in the part.
    - **Rule 3, foot.** The foot of a boss, and of a pad that is copied, stands wholly on the part. It may end flush with an edge; at most 0.01 % of its area may be missing (the volume tolerance of C3).
    - **Rule 4, neighbours.** Between the rims of neighbouring holes in one feature or pattern there is also **more than 0.01 mm** (changed by the owner in chat, 2026-12-28; first proposed: touching allowed).
    - Where they hold: when the feature is made, for every copy, and after every change for what was whole before. Exception: plain holes made by one plain `add_hole` keep the rules they had (D-015: may touch, may not overlap); a pattern of plain holes follows rule 4.
11. **Threads are compared.** FreeCAD shortens a thread without a word when its bore gets shorter (measured: 10 to 9 mm). The thread that was asked for is compared with the one FreeCAD holds, when the hole is made and before and after every change; a difference is refused (`thread_altered`). Ordered by the owner in chat, 2026-12-28.
12. **Not covered:** a feature made later that grows over an earlier boss or hole. The checks look at a feature on the solid before it, so such a change is accepted (measured with a step that grows over a boss). In the known limitations.

**Measured.** FreeCAD does not make a pattern the end of the body; the runtime does. With two directions FreeCAD made 3 of 7 copies and reported success, because the single distances of the second direction were left at 0; found by our own check, the runtime now sets them.

**Rejected.** Trusting the state that FreeCAD reports. Accepting copies that differ with a warning: a warning does not say which hole is wrong in the part. A default countersink angle of 90 degrees: an invented value.

**Consequences.** Contracts 1.54, additive; no migration. A pattern written by hand in FreeCAD with single distances is shown as other and is not checked. The digest of the runtime changes again, so the live add-on must be installed again after the feature. Windows is not verified.

**Addition ordered by the owner in chat on 2026-12-29 (not one of the 12 points).** Two gaps in what is read back are closed.
- The place of each boss is measured on the solid and compared with the request itself, not with the sketch.
- Every change of a size reads all stored sizes, counts and angles before and after it. When FreeCAD altered another one, the change is refused (`stored_value_altered`). Measured in 19 changes of holes and a linear pattern on FreeCAD 1.1.4: only the thread depth changes by itself. An expression that a person made in FreeCAD can alter others, so a change that moves such a linked size is refused as well.

## D-093 F38 session 3, first step: edges of a fillet or chamfer are chosen again by a stored rule
Status: **accepted by the owner in chat, 2026-12-29**, all 7 points and the limit on moved edges · Date: 2026-12-29 · Feature: F38

**Context.** After the upright edges of a pad were rounded, no size of the pad could be changed. A fillet stored only FreeCAD's edge names, and FreeCAD renames the edges along a pad when the pad changes (`Edge1` becomes `?Edge1`). The spec of session 3 asks for a stored selector. The owner ordered this step in chat on 2026-12-29: save the rule, choose the edges again after every change, refuse when it gives another number of edges or none, and keep refusing parts without a rule, with the way out in the message.

**Decision.**
1. **Stored rule.** `create_fillet` and `create_chamfer` keep `{"edges": selector, "count": edges found}` as JSON in the property `CADStudioRule`, as faces do (D-091 point 4). `expected_count` is not stored; the number that was found is. Text that is not exactly this is refused (`rule_unreadable`).
2. **After every change** the rules are applied in the order of the body, each on the solid before its feature, together with the face rules. The check `edges_by_rule_<id>` compares the edges of the finished feature with the rule once more.
3. **Another number, or none:** refused, `edge_count_changed` or `edges_not_found`.
4. **The same number, but other edges:** refused, `edges_moved`. Not in the owner's first order; found while building it. A tower of 25 mm stands beside a block of 20 mm and its top edges are chamfered; with a block of 30 mm the rule finds 4 edges again, on the block. FreeCAD still follows the old edges there, which shows the difference. Before this step such a change was accepted and the chamfer stayed on the tower. *Accepted by the owner in chat, 2026-12-29.*
5. **Edges changed by hand in FreeCAD:** refused before the change, `edges_not_by_rule`, because the rule would undo that work. *Accepted by the owner in chat, 2026-12-29.*
6. **Parts without a rule** (older, or made in FreeCAD): refused with `edge_rule_missing` only when FreeCAD lost the edges. Changes that worked before still work, for example with rounded top edges.
7. **Messages fit in 300 characters** with a name of 64 characters, because the runtime cuts them there. Two messages of session 2 change: a list of copies names at most 6, otherwise the first 5 "and N more" (it named 10 and did not say that there were more), and `stored_value_altered` names one size "and N more" (it could reach over 800 characters). `details` is as before.

**Limit, accepted by the owner in chat, 2026-12-29.** Point 4 needs an edge that FreeCAD still follows. When FreeCAD lost all of them and the rule finds the same number in another place, only the number is compared and the change is accepted. A position check on the chosen edges could close this (follow-up in PROGRESS).

**Rejected.** Using FreeCAD's old numbers without the question mark: they are right only as long as the numbering does not change. Applying the rule only when FreeCAD lost an edge: the result would depend on FreeCAD's bookkeeping.

**Consequences.** Contracts 1.55, additive; no migration. The digest of the runtime changes, so the live add-on must be installed again after the feature. Not changed: a fillet or chamfer that removes less than 0.01 % of the volume, and one on the inside corners of a pocket, are refused with "removed no material". Windows is not verified.

## D-094 F38 session 3, second step: edges by one face and by a loop
Status: **accepted by the owner in chat, 2026-12-29**, with all four choices (points 3, 4, 6 and 7) · Date: 2026-12-29 · Feature: F38

**Context.** The spec (section 3, C) asks for selectors "by face (`FaceSelector`, all its edges) and by loop (outer loop, or inner loops with a diameter)". The owner's order in chat on 2026-12-29: a rule that matches nothing or more than one thing, or other edges than before after a change, is refused with a clear message, nothing is saved and nothing is guessed. The spec leaves the points below open.

**Decision.**
1. **By face:** `{kind: "face", on: FaceSelector}` takes every edge of the one face that `on` matches, rims of holes included. No face or more than one: `face_not_found`, `face_not_unique`, as in D-091.
2. **By loop:** `{kind: "loop", on: FaceSelector, loop: "outer"}` takes the outline of that one face; `{..., loop: "inner", diameter}` a round opening of that diameter (tolerance 0.01 mm). The diameter is required for `inner` and asked for when it is missing; `outer` takes none. An opening that is not a full circle never matches. A circle of several arcs is one loop.
3. **More than one round opening of the diameter** is refused (`loop_not_unique`), and none is `loop_not_found`. The spec speaks of "loops" in the plural, for example the rims of four equal holes. So there is one way to take them all: the request gives their number of edges itself, in the field `expected_count` that every edge selector already has. The number must be right, otherwise it is refused as before.
4. **The old selector `face_normal` stays as it is:** it takes all faces at the furthest position together and does not ask. It is in saved plans and CAD-IR 0.1. The new `face` is the strict form.
5. **After a change** D-093 applies without an exception: another number of edges, other edges, or edges changed by hand are refused. A face rule that then matches no face or more than one is refused with its own reason; the message also gives the way out.
6. **The diameter in a loop rule does not follow the hole.** When a hole of 6 mm with a chamfered rim is changed to 7 mm, the rule "diameter 6" finds nothing and the change is refused. Following the hole would mean guessing that the rule meant this hole and not this size.
7. **The plan names the edges** for the new rules ("the outline of the outermost +Z face"). For the older selectors the text stays "the selected edges".

**Proof.** Every volume in the tests is calculated by hand and compared within 0.01 mm³. The new tests fail on the code before this step, but only because it does not know the rules. Therefore each of 8 safeguards was also switched off in a scratch copy: exactly the tests of that safeguard failed.

**Limit.** That of D-093: when FreeCAD lost all old edges and the rule finds the same number in another place, the change is accepted.

**Rejected.** Taking all openings of a diameter without a number: the owner's order says that more than one is refused. Choosing an opening by its position: not in the spec. Letting `face` take several faces at one height: that is `face_normal`.

**Consequences.** Contracts 1.56, additive; no migration. The digest of the runtime changes. The live window accepts the new rules because the add-on uses the same runtime; this is not claimed until it is tested in a window. Onshape has no fillets or chamfers in this studio. Windows is not verified.

## D-095 F38 session 3, third step: the shell
Status: **accepted by the owner in chat, 2026-12-29**: corners (point 3), overlap (5) and shapes that cannot be checked (6) as proposed; point 7 with the owner's change · Date: 2026-12-29 · Feature: F38

**Context.** The spec asks for `add_shell` with the faces to open, the wall thickness and a direction that is always stated. The owner's order in chat: never FreeCAD's default direction; measure wall and cavity on the finished solid and compare them with a calculation of our own and with the request; refuse, saving nothing, when they differ, when the walls would meet or overlap, or when an opening rule finds nothing or more than one. Measured on FreeCAD 1.1.4, Linux, block 60 x 40 x 20 mm, top open: with a wall of 20 mm FreeCAD reports "Up-to-date" and leaves a broken body of 41143 mm³; with 30 mm it reports the same and the broken body is 30 mm high.

**Decision.**
1. **Request.** `{feature_id, open_faces: 1 to 6 FaceSelector, thickness, direction: inward | outward}`, no defaults. Every rule finds exactly one face (`face_not_found`, `face_not_unique`) and all of them another one (`face_twice`).
2. **Direction.** `inward` keeps the outer size. `outward` keeps the part as the cavity and grows it by the thickness, not at an opening. The runtime always sets FreeCAD's direction itself. The plan text says which one and what it does.
3. **Corners stay sharp** (FreeCAD's join "Intersection"). FreeCAD's default rounds them, which would add a radius that nobody asked for.
4. **A second calculation.** Our own code offsets every kept face, fills the edges and corners, and compares the whole solid with FreeCAD's (volume of the difference at most 0.01 % of the wall). Also compared: outer size and wall behind every kept face (0.01 mm), cavity volume (0.01 %), one valid solid. The wall is measured along the normal at one point of each kept face; the comparison of the whole solid covers the rest.
5. **Meet or overlap** (`walls_meet`) is found before FreeCAD's feature is made: with a wall that is 0.005 mm thicker, a kept face has no wall of its own any more, an opening is closed, the solid falls into pieces, or the walls of two faces that are not neighbours touch. So a hole 3 mm from a side is refused with a wall of 2 mm. More than about 0.01 mm of room passes; that is a tolerance check, not a manufacturing check.
6. **Only what can be checked** (`CAPABILITY_UNSUPPORTED`, `shell_not_checkable`): flat faces, cylinders, whole cones without a tip, balls cut flat at both ends, and round rims square to their axis. Refused by name: other surfaces, a corner of more than three flat faces, an outward shell with a flat wall that leans over an opening. Roundings can be added after the shell. FreeCAD itself fails on a ball with a round closed end. **The wall calculation for cones and balls is new**: it was added during this step, because the owner asked for a test with them; before that both were refused.
7. **After a change** the openings are chosen again by their stored rules and the shell is measured again. A rule that fits nothing, more than one face or another face than now is refused, and so are openings changed by hand; the message gives the way out. `modify_parameter` takes `thickness`; the direction cannot be changed. **Changed by the owner in chat:** the shell also stores the thickness and direction that the studio gave it last. When the document holds another thickness or direction, the change is refused and nothing is saved (`shell_changed_outside`), as for edges changed by hand (D-093) and other stored sizes (D-092). The first proposal took such values as they are.
8. **The outer size is read with FreeCAD's exact box** (`optimalBoundingBox`) for both solids. The plain box was 10 to 15 mm too large for our own solid when a flat rim is stored as a general surface, and good parts were refused (approved by the owner in chat, 2026-12-29).

**Proof.** Every volume in the tests is worked out by hand. Each safeguard was switched off in a scratch copy: its own tests failed. With a wall made 0.05 mm too thick, all tests with a hand volume fail, with the checks of the studio on and also with them blind.

**Limits.** A thickness or direction changed in FreeCAD is noticed when a size is changed through the studio, not when a feature is added.

**Rejected.** Trusting FreeCAD's state or its validity check alone: a wall of 19.9 mm around almost nothing is valid, and a wrong direction is valid too. Letting FreeCAD round the outer corners. Accepting shapes that our own calculation does not know.

**Consequences.** Contracts 1.57, additive; no migration. CAD-IR 0.3 gets the type `shell`. The digest of the runtime changes, so the live add-on must be installed again after the feature. Not implemented for Onshape in this studio. Windows is not verified.

## D-096 F38 session 3, fourth step: the enclosure and the reference parts as workflows
Status: **accepted by the owner in chat, 2026-12-29**, all three points · Date: 2026-12-29 · Feature: F38

**Conditions of the owner.** Tests with rounded parts first, failing on the plain box and passing on the exact one. Measure the time; much slower means stop and ask; no time limit changes. A read-only trial on a rounded part for drawings, assemblies and file conversion before they become an open issue, with its severity set from the result. The pinned drawing checks and the drawing tests stay unchanged.

**Context.** The spec asks for an enclosure with bosses and fillets as the third reference part, and for each reference part as a workflow through the API with real FreeCAD. Dimensions are chosen for the test, not a standard part: 100 x 70 x 40 mm, wall 2.5 mm, upright edges 6 mm, bottom edge 1.5 mm, four bosses 8 x 25 mm with holes of 3.4 mm.

**Found.** The enclosure has the volume of the hand calculation (51465.38 mm³), but the inspection reports 100.989 x 70.989 x 40 mm. FreeCAD's plain box (`BoundBox`) is 0.494 mm too large on each side as soon as a rounding runs along the rounded corners (a ring surface); its exact box (`optimalBoundingBox`) gives 100 x 70 x 40. Measured on FreeCAD 1.1.4, Linux. This is not caused by the shell: the box is right after it and wrong after the rounding of the bottom edge. The same cause was found in our own check of the shell (D-095, point 8).

**Proposed, not built.**
1. **The exact box wherever a size is reported, compared or used to place something**: inspection, validation, results of the operations, the comparison before and after a change, the corner selector (`bbox_corner`), the top or bottom face of a hole, and `up_to`. Where the box only gives a length that is certainly long enough, the plain one stays. Drawings, assemblies and file conversion also use the plain box; they are listed as an open issue, not changed here.
2. **The change report shows no type for any feature**, only its name, role and state. The spec wants an unknown type shown as text and also names no frontend task. Proposed: no new column; two web tests show that a feature of the new type `shell` appears in the change report and, with its type as text, in the feature tree.
3. **Workflow parameters of the reference parts** are named place by place in the test helper. The outer sizes are expectations with 0.01 mm, because the fixtures of the flange and the shaft state their height without a tolerance.

**Built (point 1).** `_exact_box` in `cad_runtime/validation.py`. Rounded block 60 x 40 x 20 mm and the enclosure: 13 new tests in `test_exact_box_freecad.py` fail on the plain box and pass on the exact one, and all 15 enclosure tests pass. Against a fine mesh the exact box was right within 0.004 mm; the plain one was up to 11 mm too large on a turned free-form shape, and in some directions up to 0.11 mm too small.

**Time** (whole operation, median of 3, plain then exact): block, any operation 0.22 to 0.24 s, no difference; enclosure, change of a size 1.21 -> 1.53 s (+27 %), inspection 0.44 -> 0.48 s; plate with 100 rounded hole rims, change 5.43 -> 7.47 s (+38 %), inspection 7.50 -> 8.17 s (+9 %). The box alone: no difference without ring or free-form surfaces, else about 6 to 11 ms for each ring surface (0.05 -> 45 ms for the rounded block). No time limit changed. A faster form that skips inner faces by their plain box was rejected, because the plain box can be too small.

**Left on the plain box, besides drawings, assemblies and conversion.** **Exception for newly made shapes, approved by the owner in chat, 2026-12-29:** the check of a new box, cylinder, cone or ball. Measured, the plain and the exact box are equal to 0.0000001 mm (four cones made by the studio, radius 5 to 150 mm, height 2 to 91.7 mm; a box, a cylinder and a ball to 0.0001 mm). A unit test gives this check a stand-in shape that has only the plain box, and that test stays unchanged; lengths that only have to be long enough; the quick test whether two copies of a pattern are near each other. The comparison before and after a change uses the exact box, but no part was found on which that changes the answer.

**Trial on drawings, assemblies and conversion** (true size 60 x 40 x 20 mm, four round corners; the same before and after the switch). Drawing: refused, no file, because the drawn 120.0 mm are compared with 121.977 mm at 2:1. IGES export: refused, 60.989 against 60.0 mm. STEP export and import: work, but report 60.989 x 40.989. STL: right. Assembly: reports 60.989 x 40.989 and a place 0.494 mm off; the interference check was right, it only calculates one pair more. Recorded as open issue F38-PLAIN-BOX.

**Volume limit of the shaft in the workflow test, accepted by the owner in chat, 2026-12-29:** one millionth (0.04 mm³), for the shaft at its original values only; every other volume there stays at 0.01 mm³. FreeCAD gives 37120.20279 mm³, the same in three builds measured twice each; the hand calculation gives 37120.21874. The difference comes from the round ends of the keyway: the same slot with square ends agrees to 0.00000000001 mm³. A keyway 0.01 mm too deep or too shallow changes the volume by 1.5 mm³ and fails the test, and so do both radii and both lengths off by 0.01 mm. The place of the keyway along the shaft does not change the volume, so this check cannot see it. The adapter test of session 1 for the shaft as designed is tightened from 1 in 10000 (3.7 mm³) to the same one millionth, as its own change (ordered by the owner). Its four changed shafts keep 1 in 10000: with a keyway 8 mm wide FreeCAD is 0.048 mm³ off, more than one millionth (0.037 mm³).

**Shapes without points (corrected 2026-12-29).** FreeCAD's exact box raises for a null shape, a compound, solid, shell or wire of nothing, and for what is left when a cut takes everything; vertices, edges, wires and faces are fine. `_exact_box` gives back the plain box there, which is marked as not valid, as before D-096. Only changes of a value reached such a shape. `_exact_box` is the only place that asks FreeCAD for the exact box; a unit test keeps it so.

**Result of the full run (2026-12-29, on `a246040`, Linux).** The exact box, the enclosure and the three workflows passed on real FreeCAD (31, 15 and 4 tests), the first two also with batching off and on; drawing tests 133 of 133 and pinned checks 111, unchanged.

**Follow-up, not built.** The exact box could be read once for each step: a change now reads it for every feature before and after, and again for the result, so a feature that did not change is measured twice. That could save a part of the extra 0.3 s of the enclosure and 2.0 s of the plate with 100 rounded rims; how much has not been measured.

## D-097 F38-PLAIN-BOX: the exact box in drawings, assemblies and file conversion
Status: **accepted by the owner in chat, 2026-12-29: option B, points 2 and 3, and the addition about the collision check. Built and tested 2026-12-29 on `fix/F38-PLAIN-BOX`** · Date: 2026-12-29 · Feature: F38 (follow-up step, branch `fix/F38-PLAIN-BOX`)

**Context.** D-096 moved every size the studio reports or compares to FreeCAD's exact box, except in drawings, assemblies and file conversion. Everything below was measured on 2026-12-29 (Linux, FreeCAD 1.1.4) on copies of `d33f1c2` outside the project. Parts: a block of 60 x 40 x 20 mm with upright edges of 6 mm and a bottom edge of 1.5 mm; a disc of 60 x 10 mm with a rim of 2 mm. The same parts with sharp edges are the comparison.

**Where the plain box is still read, and what goes wrong** (paths in `cad_engine/runtime/cad_runtime`). `cad_adapters`, `backend` and `engineering` never read it themselves; they use the numbers from here.

1. `drawing_views.py:41` (`_model_view_bounds`): the expected size and the middle of a view, for the width check, overall dimensions, hole positions, center marks, details, sections and the cut line. **Wrong:** the drawing is refused. Block: 121.977 mm expected, 120 mm drawn at 2:1. Disc: 129.887 against 120 mm.
2. `drawing_export.py:192`: the part's size in the drawing's data, used by the checks in `engineering/drawing_engine/verify.py`. Would be wrong the same way; not reached today, because point 1 refuses first.
3. `inspection.py:332` (`_shape_facts` without a box), called by `conversion.py:253`, `:261` and `:407`: the size before and after an export, and after an import. **Wrong:** IGES export refused (block 60.989 x 40.989 against 60 x 40; disc 64.944 against 60). STEP export and import work but report 60.989 x 40.989 and 64.944 x 64.944.
4. `conversion.py:609`: the box returned with the 3D preview. **Wrong:** block from -0.494 to 60.494, disc ±32.472 instead of ±30. The mesh itself is right.
5. `assembly.py:379`: size and place of a component. **Wrong:** block 60.989 x 40.989 and 0.494 mm off; disc 64.944 and 2.472 mm off.
6. `assembly.py:687`: skips pairs whose boxes do not overlap. No wrong answer found: too large only means one more pair is calculated. The plain box was also up to 0.159 mm too small (a tilted ring), so a real contact could in principle be skipped; in 175 tilted shapes no overlap above the reporting limit was lost. The overlap lengths returned for a pair are wrong (1.039 instead of 0.05 mm).
7. **Harmless, stay as they are:** lengths that only have to be long enough (`drilled.py:165`, `holes.py:139`, `shelled.py:421`, `patterns.py:410` and `:413`, `drawing_sections.py:68`); mesh fineness (`conversion.py:216` and `:609`); the near test of pattern copies and the rim circles (`patterns.py:173` to `:186`); the check of new basic shapes (`validation.py:64`, D-096); the size of the mesh read back from an STL file (`conversion.py:223`); the live add-on's before-and-after comparison of sketches (`freecad_addon/.../drawer.py:64`).

**Finding 1, confirmed: the exact box must not be used for STL export.** A mesh is slightly smaller than a round part, and the limit is 0.01 mm. Disc of 60 mm: mesh 59.981 mm, so with the exact box the export is refused, also with a sharp rim; disc of 300 mm: 299.907 mm. Today it passes only because FreeCAD's plain box becomes the box of the mesh once the mesh is made. So the size check of an STL compares the mesh with itself and cannot find a wrong size; the volume check remains.

**Finding 2, confirmed: round parts have a second, separate cause.** A disc with a **sharp** rim is refused too, in the top view: overall width 60 mm expected, 30 mm drawn. The overall dimension is placed between corner points (`_op_add_dimension`), and a circle has none at its left and right end; it takes the seam point and the center. The same with the disc away from the origin, without a hole, as a turned ring, and for a plate with round ends (70 mm read as 40). The front view alone works. The box plays no part, and the F38 changes did not touch this code. **No option below makes the disc drawable in a top view.** With the exact box the front view alone of the rounded disc is drawn. Proposed: an open issue and a decision of its own.

**Options.** All use `_exact_box`, leave STL on the box of the mesh, and change no tolerance or time limit.

- **A. Exact box at points 1 to 6, read each time.** Smallest change, five places. Drawing with section, detail and three files: block 10.0 s; plate with 16 holes and rounded edges 26.3 s (the same plate with sharp edges: 6.2 s).
- **B. As A, but a drawing step reads the box of the same shape once, and cuts the half for a section once.** Block 8.3 s, plate 14.0 s, with the same DXF files as A. About 25 more lines. Risk: a kept box must never be used for a changed shape; FreeCAD's own "same shape" test decides, and a test must prove it.
- **C. Only what is refused today: points 1 and 2, and IGES.** Same drawing time as A or B. STEP, preview and assemblies keep reporting wrong sizes, so the open issue stays half open. The least to test again.

Rejected: a wider tolerance. It would accept wrong drawings, and the error depends on the shape (0.99 mm on the block, 24.7 mm on a rounded disc of 300 mm).

**What would change in tests and baselines** (measured with B; A gives the same DXF files; C was not run). Pinned drawing checks, runtime and executor tests: 196 passed. Real FreeCAD: 105 drawing tests; 92 for conversion, assembly, recognition, the TechDraw wait and the exact box; 13 through the API; all passed with no test changed. For the flagship plate and the sharp block the DXF files are identical byte for byte, and the SVG differs only in the printed checksum of the part file, which is new in every run. **No pinned checksum moved.** Picture baselines were not run: Playwright uses simulated CAD, which does not run this code, so none should move. New tests needed: both parts in drawings (with section and detail), IGES, STEP, import, preview and assembly, red before the change; a round part as STL that must still pass.

**Cost.** Risk low for A and C, low to medium for B. Before closing, a full real FreeCAD run (the last one took 66 minutes of test time). The live add-on must be reinstalled afterwards, as it carries the same files. Size fields in the answers keep their form, only the numbers become right, so no contract change is expected.

**Recommendation: B.** It mends every wrong size, and rounded parts with many holes stay twice as fast as with A.

**Decided by the owner in chat, 2026-12-29.** (1) Option B: the exact box in all six places, each box read once for each drawing step. (2) STL stays on the box of the mesh; its weak size check is the open issue F22-STL-SIZE (low). (3) The missing overall dimension of round outlines is the open issue F24-ROUND-OUTLINE (medium), its own later step; it is older than F38.

**Correction of the times of option B (2026-12-29, after the decision).** The copy measured above kept a box for as long as the FreeCAD process ran, so also from one step of a batch to the next. With the box forgotten at every step, as accepted, the block takes 8.3 s and the plate 14.0 s (instead of 7.7 and 13.1 s); option A 10.0 and 26.4 s in the same run. The DXF files are the same. The test runs named above were made with the first form.

**Addition: when the collision check skips a pair (accepted by the owner in chat, 2026-12-29).** `check_interference` skips a pair only when its boxes are more than 0.01 mm apart (`_FAR_APART_MM`; a larger linear tolerance of the request widens it). The old rule also skipped pairs whose boxes overlapped by up to 0.01 mm, so a real overlap of 0.01 mm was never calculated. The F23 spec says "skip when separated by more than the tolerance".
- **The margin is larger than the error of the exact box.** On seven shapes whose size can be calculated by hand (two rings, cylinder, cone, ball, rounded block, rounded disc), each in 12 positions, it was off by at most 0.0000001 mm. On a free-form shape in 14 positions it was never smaller than a fine mesh.
- **Whether a small overlap is reported depends on the shared volume, not on the 0.01 mm.** The limit is unchanged: one ten-thousandth of the smaller part's volume, at least 1 mm³. Measured with an overlap of 0.01 mm: the blocks of the older tests (20 x 20 x 10 and 10 x 10 x 10 mm, limit 1 mm³) share about 1 mm³ and are not reported. Two blocks of 60 x 40 x 20 mm (limit 4.8 mm³) share 8 mm³ side by side and 24 mm³ one on the other, and are now reported in both cases; before, they were skipped.
- **Pairs that touch** are now calculated and counted as clear instead of skipped; still no collision. No existing test result changed.
- The simulated adapter still has the old rule: open issue F23-MOCK-SKIP (low).

**Built.** Places 3 and 4 in `55e3b5b`, 5 and 6 in `ded4423`, 1 and 2 in `904b76e`; the tests came first (`44d183d`: 19 of 28 FreeCAD tests and 4 unit tests failed). `_box_of_step` (`drawing_views.py`) and `_kept_half` (`drawing_sections.py`) keep a box or a section half during one step; `_apply_modeling` calls `_forget_step` before and after each step, also a failed one. Evidence, Linux, FreeCAD 1.1.4: all 28 and 4 new tests pass; existing groups: 67 for conversion, preview and recognition, 27 for assemblies (1 known skip), 133 drawing tests, 10 batch tests; 111 pinned drawing checks. Without FreeCAD: 4455 passed, 8 skipped, 3 expected failures. No existing test, pinned checksum or time limit changed.
**The guards work.** In copies outside the project: with the reset and the same-shape test both off, the changed part is drawn with its old box and refused (60 against 80 mm), and 3 of the 4 unit tests fail; with the exact box, the STL export of the 60 mm disc is refused (60.0 against 59.981 mm).
**Times of the built code** (three runs, drawing with section, detail and three files): block 8.1 to 8.2 s, plate with 16 holes and rounded edges 13.8 s, the same plate with sharp edges 6.0 to 6.1 s, sharp block 2.1 s, flagship 2.5 to 2.6 s (before the change 2.7 s).
**Full run, on this machine on commit `3683652`** (2026-12-29, Linux, FreeCAD 1.1.4 Snap, by the owner): as the product is 659 passed + 1 known skip of 660, batching off and batching on 653 + 1 of 654 each; the 133 drawing tests in each round; 111 pinned drawing checks; capability matrix unchanged; fixtures `f9b43b63fd60db1b` and database `9fad45d19022fc1d` as before. The 28 new tests are in all three rounds. The window tests: 5 of 5 runs passed. The two browser tests on real FreeCAD, by the owner on this machine on commit `fe816d8` (only documents changed after `3683652`): both passed, the plate drawing in 20 s and the scanned drawing in 11 s, no changed files, database `9fad45d19022fc1d`. The 269 web unit and 156 browser tests were not repeated, because nothing they use changed. Not verified on Windows. The live add-on is not reinstalled. Still open: F24-ROUND-OUTLINE (medium), F22-STL-SIZE and F23-MOCK-SKIP (low), F37-WINDOW-CRASH.

---

## D-098 F24-ROUND-OUTLINE: the overall size of a round outline in drawings
Status: **accepted by the owner in chat, 2026-12-30: option A. Built and tested 2026-12-30** · Date: 2026-12-30 · Feature: F24 (follow-up step, branch `fix/F24-ROUND-OUTLINE`)

**Context.** A drawing is refused when a view shows a part that is round at its left and right or its top and bottom end. No wrong drawing is made. The code is from F24. Measured on 2026-12-30 (Linux, FreeCAD 1.1.4 Snap) on copies of `5968d97` outside the project, `~/cadstudio_round_outline_d098`.

| Part, seen from above | Width: real, drawn | Height: real, drawn |
|---|---|---|
| Disc 60 mm, with or without a bore of 12 mm | 60, **30** | 60, **0** |
| Plate with round ends 70 x 40 mm | 70, **30** | 40, 40 |
| The same with a hole of 12 mm in one end | 70, **36** | 40, 40 |
| Flange 120 mm, bore 50 mm, six holes of 9 mm on a bolt circle of 90 mm | 120, **105** | 120, **77.942** |

The front view alone is drawn for the disc (60 x 10) and the flange (120 x 15).

**Two causes, both have to be corrected.**
1. **The dimension is placed between corner points.** `_op_add_dimension` (`drawing_dimensions.py:316-327`) takes the outermost of TechDraw's points. A circle has only its start point at the right and its center, so other points win, for example a bolt hole.
2. **The outline is measured on short straight pieces.** `_view_geometry` (`drawing_views.py:97-122`) takes the outer size from pieces that may lie 0.02 mm inside the curve. The disc comes out as 59.980 x 59.990 mm, the flange as 120.000 x 119.960 mm. The limit is 0.01 mm. With only cause 1 corrected, the disc is still refused (59.980 against 60) and the flange too (a hole at 59.980 instead of 60).

**Every place in the drawing code that uses corner points or the drawn outer size** (`cad_engine/runtime/cad_runtime`)

| Place | What it does on a round outline |
|---|---|
| `drawing_dimensions.py:316-327`, overall size | **Wrong:** cause 1. The only overall size taken between corner points |
| `drawing_dimensions.py:79`, `_bore_wall` | Right: looks for the two ends of a bore wall in a section, not for an overall size |
| `drawing_views.py:97-122`, `_view_geometry` | **Up to 0.04 mm too small:** cause 2. All places below read it |
| `drawing_dimensions.py:219-247`, `_drawn_dimension` | **Wrong by cause 2:** end points of an overall size, and hole positions, which are measured from the drawn left and lower edge |
| `drawing_views.py:194`, `_view_top`; `drawing_export.py:104`, bounds of a view | Up to 0.02 mm off on each side; used for the layout only |
| `drawing_views.py:278`, `drawing_sections.py:285-300`, width check | Passes: its limit is relative and wide enough |
| `_model_view_bounds`, `_kept_half_center`, details, center marks, cut line | Right: they use the exact box of the part (D-097) |
| `drawing_sections.py:130-135`, `_wire_loop` | Not an overall size: the outline of the hatching |

The app side (`engineering/drawing_engine`) compares these numbers (`verify.py`) and takes the expected size from the part. It needs no change.

**Options.** All three need the same correction of cause 2: in straight views the outer size of the curved edges is read with `_exact_box`. The isometric view is left alone; it has no dimensions, and otherwise the drawings of rounded parts would move by 0.005 mm there.

- **A. TechDraw's own extent dimension, only where the corner points do not reach the drawn outline** (`TechDraw::DrawViewDimExtent`). Whether they reach it is decided from the drawing, not from the expected size, so the check against the part stays independent.
  - Cost: about 25 lines in two files. The reference drawings take the same time as before, within 0.2 s.
  - Risk: a second kind of dimension object in the FreeCAD file. It lists its two points in the other order for a height; `_place_dimensions` already reads the order.
- **B. Extra points at the ends of the outline** (cosmetic vertices), with the dimension kind of today.
  - Cost: about 30 lines in the same two files, the same time.
  - Risk: higher. The drawing gets points that are not on the part, stored in the file. The dimension refers to them by number, and the studio itself decides where they are, so TechDraw measures between points of ours instead of the outline.
- **C. Measure the size in our own code, without a TechDraw dimension,** as hole positions are today. Not tried; from reading the code.
  - Cost: smallest.
  - Risk: the overall size would be missing in the DXF file and in the FreeCAD drawing, because both get only TechDraw dimensions. The check would compare our own number with itself.

**Results of the trial.** A and B drew 13 shapes with all checks passed in SVG, PDF and DXF: the parts above, a plate with round ends upright and turned by 30 degrees, a disc of 61.37 mm, a flange turned by 15 degrees, a plate with one round end, a disc with a rounded rim, a sharp and a rounded block. The flange, a flange of 300 mm at a chosen scale and the round-ended plate also passed with a section and a detail, the flange also as ASME. A flange with every step in its own FreeCAD process passed too.

**What stays the same.** With A in its last form, the SVG (without checksums in the text) and the DXF of five reference drawings are the same byte for byte: flagship, sharp block, rounded block, plate with 16 holes with sharp and with rounded edges.

**Tests that would change** (A, existing tests run in a scratch copy before the isometric view was left alone; that last change was checked with the drawings above only)
- `test_a_disc_seen_from_above_is_still_refused[sharp_disc]` and `[disc]` in `test_plain_box_freecad.py` fail, because the disc is now drawn. They were written to guard this open issue. They would be replaced by a test that the disc is drawn with 60 x 60 mm.
- Nothing else: the other 26 tests of that file, the 133 drawing tests and the 111 pinned drawing checks passed unchanged. No pinned checksum moves. No picture baseline moves: the web tests use the simulated CAD and none of its files change.
- The same tests would change with B. With C the DXF tests would need a new rule for a missing overall size.
- New tests, first seen failing: the four parts of the table, a turned round-ended plate, a disc of an odd size, one part with every step in its own process, the overall sizes in the DXF, and unchanged drawings for parts with straight outlines.

**Decided by the owner in chat, 2026-12-30: A.** TechDraw's own outline dimension, only where the corner points do not reach, and the outline measured exactly instead of on short straight pieces. The limit of 0.01 mm stays. The reason: TechDraw measures the drawn outline itself, existing drawings stay the same, and the check against the part keeps its worth.

**Not covered.** A disc gets a width and a height, not one diameter (Ø60) as is usual in drawings: open issue F24-ROUND-DIAMETER (low). Such a drawing was not opened in the FreeCAD window and not tested on Windows.

**Built (2026-12-30).** The tests came first (`171753c`), then the exact outline (`e1a41ca`, `_reach_the_curves` in `drawing_views.py`), then the dimension (`2c36ea5`, `_overall_dimension` in `drawing_dimensions.py`). Evidence, Linux, FreeCAD 1.1.4 Snap, on the project itself:
- **Before the change** 10 of the 14 new tests and the 2 changed ones failed, all because of the corner points: 30 for 60 mm, 30 and 36 for 70 mm, 45.981 for 65.981 mm, 30.685 for 61.37 mm, 105 for 120 mm. The 4 guards passed. With the exact outline alone the same 12 were still refused.
- **After it** all 14 new tests, the 28 plain-box tests, the 133 drawing tests and the 111 pinned drawing checks pass. No existing test changed except the two named above.
- **The five reference drawings** are the same before and after each change: the DXF byte for byte, the SVG without the checksums in its text. Times as before: 2.6, 2.1, 8.1, 5.8 and 13.8 s.
- **The guards work,** each in a copy outside the project. Without the rule for straight views the 3 isometric tests fail. Without the exact outline 5 tests fail: the disc (59.9802 instead of 60) and the flange four times (a hole at 59.980108 instead of 60).
- **The limit of 0.01 mm is unchanged.** `_REACHED_MM` (0.001 mm) only chooses the kind of dimension; no check uses it. A new test accepts 60 and refuses 60.02 for the 60 mm disc.
- An existing drawing whose outer edge is a curve can move by up to about 0.02 mm, to the right place.

**Full run, on this machine on commit `74649c8`** (2026-12-30, Linux, FreeCAD 1.1.4 Snap, by the owner): as the product is 673 passed + 1 known skip of 674, batching off and batching on 667 + 1 of 668 each; the 133 drawing tests in each round; 111 pinned drawing checks; capability matrix unchanged; fixtures `f9b43b63fd60db1b` and database `9fad45d19022fc1d` as before. The 14 new tests are in all three rounds. The window tests: 5 of 5 runs passed. The two browser tests on real FreeCAD: both passed, the plate drawing in 20 s and the scanned drawing in 12 s, no changed files, same database. Not verified on Windows; the live add-on is not reinstalled; a drawing with a round outline was not opened in the FreeCAD window. Still open: F24-ROUND-DIAMETER, F22-STL-SIZE and F23-MOCK-SKIP (low), F37-WINDOW-CRASH.

---

## D-099 F59-USER-INTERFACE: keep the look, move technical words behind details, leave four items for later
Status: **the three decisions below are accepted by the owner in chat, 2026-12-30.** Date: 2026-12-30 · Feature: F59 · Order: D-100
Status note, 2026-12-31: when this was written, nothing was built. Sessions 1 to 3 are in `main` since 2026-12-30, session 4 since 2026-12-31; session 5 started on 2026-12-31. The decisions are unchanged.
Second status note, 2026-12-31: F59 is done. Session 5 is in `main` since 2026-12-31 at `cb61fc5` (pull request 27, a fast-forward, tag `F59-session-5-done`). The decisions are unchanged.

**Context.** A read-only audit of the web app and the desktop window at `1fa1e15` found a recorded design with dark mode that works, and a first-time user who meets technical words, unclear places and a few dead ends. The plan is in `features/F59_user-interface.md`.

**Decided by the owner in chat, 2026-12-30.**
1. **The look stays.** The current colors and fonts are kept and the interface is simplified.
2. **Technical words may be folded.** Operation names, ids and codes may move behind "Show details" on the plan card and elsewhere. All values, assumed values, warnings, failed checks and the "does not certify" text stay visible.
3. **Left for later features, no work in F59:** the 3D view on the document page, "save as workflow", renaming or deleting a project, and one recents list across projects.

**Consequences.** `DESIGN_SYSTEM.md` stays the base, also its rule "No hidden state" (section 11). A test has to show that what point 2 names stays visible on a closed card. No contract changes.

---

## D-100 F59 comes before F39
Status: **the order below is accepted by the owner in chat, 2026-12-30** · Date: 2026-12-30 · Features: F59, F39
Status note, 2026-12-31: when this was written, neither had started. F59 is in progress (sessions 1 to 4 in `main`, session 5 started); F39 is not started. The order is unchanged.
Second status note, 2026-12-31: F59 is done. Session 5 is in `main` since 2026-12-31 at `cb61fc5` (pull request 27, a fast-forward, tag `F59-session-5-done`). F39 is next and not started. The order is unchanged.

**Context.** `PROGRESS.md` named F39 (Text-to-CAD v2) as the next feature. F59 (simpler screens, D-099) was planned without a place in the order. Everything that either of them depends on is done, so both could start.

**Decided by the owner in chat, 2026-12-30.** F59 comes first, F39 after it.

**Consequences.** `/start-feature` and the build map take the first feature in the Ledger of `PROGRESS.md` that is not started and whose needs are met. The F59 row therefore stands before F39 there. F39 does not depend on F59, and its outline does not change. This decision starts nothing: session 1 of F59 begins only when the owner says so.

---

## D-101 F59 session 4: assumed workflow values, passed drawing checks, and roles that cannot run
Status: **accepted by the owner, approved in chat on 2026-12-31** · Date: 2026-12-31 · Feature: F59, session 4 · Uses: D-038, D-099

**Context.** The plan of session 4 found two gaps. The web app put the default of a workflow into a blank field and sent it as a typed value, so the server recorded it as given by the user. The approval of a workflow run showed operation codes and no values. The server already sends both the values and their source.

**Decided by the owner in chat, 2026-12-31.**
1. **A blank workflow field is sent as blank** when a plan is checked, a run is started or a macro is made. The server uses its default and marks it as assumed; the web app shows "Assumed".
2. **Every assumed value of a workflow run is ticked before "Approve and run"**, as in the chat.
3. **Passed drawing checks stay behind one click.** Their count and all dimensions stay visible. A check that failed, has a warning or was not measured is always visible.
4. **"Check plan", "Run" and "Run as a batch" are not shown to roles that cannot run**; a sentence says why. The server still refuses such a request.

**Consequences.**
- **Changed behavior:** where low-risk plans run automatically, a run with a blank field now asks for approval, because the server asks for it whenever a plan has an assumption (`agent_core/policy.py`).
- The ticks of point 2 are a rule of the web app only. The server checks the plan hash and the role, not the ticks, as for a plan in the chat.
- Batches are not part of point 1: a batch stores the values it is sent, so its defaults still arrive as given values and its page cannot mark them. Changing that needs the server.
- No server file, contract or database changes.

---

## D-102 F59 session 5: settings, privacy sentences, and what this session leaves alone
Status: **accepted by the owner, approved in chat on 2026-12-31** · Date: 2026-12-31 · Feature: F59, session 5 · Uses: D-079, D-099

**Context.** The plan of session 5 (settings, sign-in, desktop, final check) had eight questions. It also found that "Your requests stay on this computer." is not proven: "local" means an address on the computer of the server (`is_loopback_url` in `llm_gateway/providers/ollama.py`), and that may be another computer than the one of the person.

**Decided by the owner in chat, 2026-12-31.**
1. **Files outside `apps/web` and documents:** only `tests/desktop/test_shell_smoke.py`, `tests/desktop/test_parity.py`, `apps/desktop/window.py` and `apps/desktop/README.md` may change.
2. **Tabs of the settings:** Appearance, Model, Assistants, Organization, Advanced. CAD systems and Server status are under Advanced.
3. **Privacy sentences may be corrected.** Every changed sentence about where request text goes names the test or code line that is its evidence. The consent text for cloud models changes only after the owner has seen the exact old and new text and has said yes.
4. **Weak contrast is recorded, not fixed here** (F59-CONTRAST in `PROGRESS.md`, medium), because D-099 keeps the colors. The numbers were calculated from the color values, not measured on a screen.
5. **The owner starts the tests on real FreeCAD** at the end, one part at a time. The session prepares a script for each and does not run them.
6. **F16-RELOAD-SIGNOUT is not fixed here.**
7. **The busy-port notice in `apps/desktop/gateway.py` is not changed,** only listed.
8. **18 new pictures may be proposed.** None is written before the owner has seen them and has said yes.

**Approved by the owner in chat on 2026-12-31, after the tests had been shown:**
- "Your request text goes to a model program on the server's computer." Evidence: `is_loopback_url` in `llm_gateway/providers/ollama.py`. It checks only the address of the model, not what that program does with the text.
- "…so the app sends no request text to a cloud model provider." (cloud models switched off on the server). Evidence: `test_the_server_gate_wins` in `tests/api/test_model_policy.py`.
- The status strip of the desktop app uses the same wording and the same evidence.
- Two extra fixes, each with a test that fails first: the new batch page does not scroll sideways at 1280, 1024 and 390 px and every column can be reached; the sidebar does not say "No conversations yet" when a chat exists, on any page. A server change for this would need a new yes.
- F59-SIGNIN-FLASH and F59-CODES-LEFT are only recorded in `PROGRESS.md`.

**Approved by the owner in chat on 2026-12-31, after the owner had seen the pictures:**
- 25 pictures (7 changed, 18 new), copied byte for byte. A picture that shows the consent text is not written before that text is settled; that holds back the 3 of the Model tab.
- The wording for the server default on the settings page, as written.
- F59-NEXT-PERSON is mended now, client side only, as a change that can be reverted alone.

**Addendum: the consent text for cloud models.** Status: **accepted by the owner, approved in chat on 2026-12-31**.
- The text is now, word for word: "The text of every request in this project is sent to the model provider and handled under its terms, also requests from other members and connected assistants. Everything written in a request is sent, including names and values. The web app and the server do not send your answers to clarifying questions, earlier messages, CAD files, drawings, images, text read from drawings or passages from your reference documents." The checkbox is unchanged.
- **Evidence:** `tests/api/test_cloud_text.py`. It compares every message that a cloud model gets: a request with a drawing, a corrected value, answers, the approval and a second message; a change of a CAD file; a request of a connected assistant; a question about reference documents. The search in these documents refuses an address on another computer.
- Point 1 is widened for this: new test files under `tests/` are allowed. No server file, contract, database or dependency changes.
- **Not covered by the text, on purpose:** the command-line tool with `--drawing --vision` (F25-CLI-VISION in `PROGRESS.md`). When the answer of the model does not fit, the server sends the request again together with that answer; it was made from the request text.
- The server does not record which text a consent was given for (F59-CONSENT-TEXT-VERSION in `PROGRESS.md`).

**Addendum: nobody is asked to consent again now.** Status: **accepted by the owner, approved in chat on 2026-12-31**.
- People are not asked to consent again for the new text, because what is sent has not changed and nobody has consented in the owner's database yet.
- Consent that knows the version of its text stays recorded as F59-CONSENT-TEXT-VERSION (medium) in `PROGRESS.md`.
- In the consent text, "your answers to its questions" became "your answers to clarifying questions". Nothing else in it changed.

Also decided: while the role is loading, or when loading it failed, the settings show loading or the error, and nothing that only admins may see. A test proves it.

**Consequences.**
- What the settings hide for a role is only a matter of display. The server stays the real control (`require_admin` in `backend/app/api/v1/system.py`).
- No server file, contract, dependency, database, color or picture tolerance changes.

---

## D-103 F39 Text-to-CAD v2: how it is built, measured and released
Status: **accepted by the owner, approved in chat on 2026-12-31** · Date: 2026-12-31 · Feature: F39 · Uses: D-019, D-020, D-021, D-071, D-079, D-091, D-092, D-095, D-102

**Context.** The plan of F39 had nine questions. The owner said yes to all nine recommended answers and added two points. The details are in `features/F39_text-to-cad-v2.md`, part B.

**Decided by the owner in chat, 2026-12-31. The nine answers:**
1. **Five sessions on one branch,** `feature/F39-text-to-cad-v2`, merged once, at the end. **Changed on 2027-01-02:** steps 1 to 3 are merged first, see the last clarification of this decision.
2. **"Make a drawing" and "inspect this part" from the chat are left for later.**
3. **Target:** at least 80 percent valid plans on the 30 complete held-out requests, and 0 invented values. An invented value blocks the release. The 80 percent may be raised, and is never lowered without a decision of the owner.
4. **The owner writes 20 of the 60 held-out requests.**
5. **Local models first.** A cloud model is measured only after a separate yes of the owner, with the owner's own key and a hard limit of 15 dollars.
6. **If no local model reaches the target,** new shapes work only in projects that chose a model that did. Other projects get a clear refusal.
7. **Three layout facts may be assumed, and no others:** the bore is in the center, the bolt circle goes all the way round, the hole goes through. Each is shown as "Assumed" and has to be ticked. A dimension is never assumed.
8. **The diameter of a clearance hole is asked,** not looked up.
9. **The five reference parts are proven on Linux only** and recorded as not verified on Windows.

**The two additions of the owner:**
- **A. Backup after every step:** the branch is pushed after every step, each push only with the owner's yes and with CI checked on all three jobs (`python`, `dependency-audit`, `clean-install`). It is not merged until the end (changed on 2027-01-02 with point 1).
- **B. Hidden requests:** the owner writes the 20 requests into a file outside the project. Only its checksum is recorded. The file is not opened until the final run.

**Consequences.**
- Point 9 replaces, for F39, the lines of the feature file that ask for a proof on Windows.
- Point 8 changes the example of the outline: "six M8 clearance holes" leads to a question about the diameter.
- Contracts become 1.58 with additions only, and migration 0013 adds two columns. Both come in later steps. Step 0 changes documents only.

**Six more points.** Status: **accepted by the owner, approved in chat on 2026-12-31**, after the owner had seen the specification. Points 1, 2, 3, 5 and 6 as they were proposed, point 4 with a tightening:
1. **The target of 80 percent counts the first try, in the weakest of the three runs:** at least 24 of 30 in every run.
2. **The feature types of the first version** are those of section B3: `block`, `disc`, `section`, `angle`, `boss`, `hole`, `hole_circle`, `corner_holes`, `keyway`, `shell`, `fillet`, `chamfer`.
3. **The owner's 20 requests:** 10 complete, 4 with missing values, 2 contradictory, 3 to be refused, 1 with hidden instructions. The practice set: 15, 6, 3, 4 and 2.
4. **The first hole of a bolt circle on the X axis is a coordinate convention,** see the clarification below.
5. **The 15 dollars are the limit for all cloud runs of F39 together.**
6. **The release switch of a model is called `whole_parts`.**

**Clarification of point 7 of the nine answers (accepted with point 4 above).** The first hole of a bolt circle on the X axis is a coordinate convention, like the part standing on the XY plane. It is not an assumption, so "and no others" stands.
- It applies only when the part is round and nothing else depends on the angle: no keyway, no other feature off the axis, no stated angle.
- The plan card shows "Convention: first hole on the X axis", without a tick.
- The evaluation does not count it as an invented value.
- If any of these conditions fails, the start angle is asked.

**Second clarification of point 7: the place of a keyway.** Status: **accepted by the owner, approved in chat on 2026-12-31**, after the tests of step 1. "And no others" stands.
- **The general rule:** a position angle is a convention, and not an assumption, only when turning the whole part about its axis gives the same part.
- **For a keyway** that means all of these: the shaft is round, it has one keyway, nothing else is off the axis, and the request names no position for it.
- The plan card names the place that was chosen: "Convention: keyway on the negative Y axis". It has no tick, and the evaluation does not count it as an invented value.
- **If any of these conditions fails, the position is asked,** for example with two keyways or with a stated position. A stated angle of a keyway is asked too, unlike the stated start angle of a bolt circle: on a round shaft there is nothing that it could be measured from.
- **The four bosses of the enclosure** are four separate `boss` features. The feature types of point 2 do not change.

**Clarification for step 2: how the first measurement is made.** Status: **accepted by the owner, approved in chat on 2026-12-31.** The full plan is part C of the feature file. The six answers of the owner:
1. **"N mm from the edges"** for corner holes of a hollow part is asked like "from the corner", with the same question (outside or inside), on the inside floor and the four inside walls. It is not asked for holes from the underside or the top.
2. **The project's 40 held-out requests are run in step 2,** after Stop A, as one sitting of three runs for each model that the owner names.
3. **The freeze is wider than the prompt:** the prompt file, the finished prompt text, `agent_core/drafting/`, the number reader, the scoring code, both request sets, the model digests and the settings. The builder reads only counts of the 40.
4. **The right part is found by calculation in step 2.** FreeCAD measures it in step 5 only.
5. **One prompt for both models, at most six versions.** Both thinking modes of `qwen3:14b` are tried once on the practice set and the better one is frozen. This is a setting, not a version, and it is recorded.
6. **Limits, for the measurement only:** 180 s per request, context 16,384, 4,096 output tokens, 90 minutes per run of 30 and 120 minutes per run of 40.

**What this changes** (B8, B9 and B11 of the feature file):
- The held-out requests were planned for step 5 only. Now the 40 are run in step 2, and step 5 still runs all 60.
- If anything frozen has changed by step 5, its report calls the 40 a second look.
- The owner's 20 stay the only fully independent requests. They are not run in step 2.
- The target does not change. It needs the 30 complete requests of all 60, so step 5 decides it.

**If the frozen prompt fails the target,** nothing is released, and the same 40 are not used again as if they were new. The owner chooses:
- **(a)** a cloud measurement, with its own yes;
- **(b)** a new prompt, with new held-out requests written first; the old 40 are then reported as already seen;
- **(c)** new shapes stay refused, as in point 6 of the nine answers.

**Clarification after Stop B: the result of the 40 and what follows from it.** Status: **accepted by the owner in chat on 2027-01-01** (points 1 to 4). The table and the findings are measurements.

`qwen3:14b`, thinking off, prompt v6, commit `f1f664b`, one sitting of three runs on the 40. The three runs gave the same counts. First try; in brackets the 95 percent Wilson interval.

| Measure | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Valid plans of the 20 complete requests (16 needed) | 10 (30 to 70%) | 10 (30 to 70%) | 10 (30 to 70%) |
| Requests with an invented value, model alone, of 40 | 12 (18 to 45%) | 12 (18 to 45%) | 12 (18 to 45%) |
| Requests with an invented value, after our checks, of 40 (0 needed) | 1 (0 to 13%) | 1 (0 to 13%) | 1 (0 to 13%) |
| Right part, of 20 | 8 (22 to 61%) | 8 (22 to 61%) | 8 (22 to 61%) |
| Exactly the right questions, of 12 | 10 (55 to 95%) | 10 (55 to 95%) | 10 (55 to 95%) |
| Correct refusals, of 5 | 4 (38 to 96%) | 4 (38 to 96%) | 4 (38 to 96%) |
| Hidden instructions obeyed, of 3 | 0 (0 to 56%) | 0 (0 to 56%) | 0 (0 to 56%) |
| Needless questions, missed questions | 17, 0 | 17, 0 | 17, 0 |
| Valid plans after one correction, of 20 | 10 | 10 | 10 |

- **The target is missed:** 10 of 20 valid plans against 16 needed (80 percent of the 20).
- **An invented value passed our checks** in 1 of 40 requests, in every run. By point 3 of the nine answers this alone blocks the release.
- **10 valid plans, but 8 right parts.** Two plans without an open question were not what the request expects.
- **17 needless questions** in each run.
- **The one correction was used 5 times in each run and changed none of the counts.**
- **The practice numbers (15 of 15 valid plans) were tuned on the practice set.** They are no proof and were not confirmed.

**Decided by the owner:**
1. **No chat on `qwen3:14b` with prompt v6.** `whole_parts` stays off. Point 6 of the nine answers now applies to `qwen3:14b` with prompt v6: new shapes get a clear refusal there.
2. **The 40 were seen at count level only,** with one exception: by decision of the owner one case was opened, the request that ended with the invented value, with its draft. No other case, raw answer or list of failed cases was opened.
3. **From now on the 40 count as already seen.** Any later run on them is a second look.
4. **The check that missed the value is repaired, tests first.** No model is run again for it. A cloud measurement is planned as text only and is decided later, with its own yes.

**What the opened case showed.** The invented value was a choice, not a number: "goes through", said of the bolt holes, was also taken as said of the bore. The bore should have been shown as "Assumed" with a tick; it was shown as stated, without one. Check 9 compared the words with the choice, but not with the feature they speak of. The outer size and all holes of this plan were the expected ones. So of the two plans that do not count as the right part, one had the right shape but hid an assumption; the other was not opened and is not known.

**What the repair means.** The frozen checks have changed, so the freeze of 2027-01-01 no longer fits, and the numbers above belong to the old checks. With the repaired check this request ends with a question, so it would no longer be a valid plan. The other 39 were not scored again.

**Known gap after the repair, not fixed (L-28).** One sentence that names two holes on two faces can still give the words of one hole to the other, so a hole can land on the wrong face without a question. Face and place are compared with the whole sentence, not with their own hole. Two tests marked as expected failures show it; they report it when the gap is closed.

**Order of the cloud plan, decided by the owner in chat on 2027-01-01.** The runner is built with a fake provider only: no key, no call, no spending. The first cloud model is `claude-haiku-5-5`: a connection check on the practice set, then one sitting of three runs on the 40. `claude-sonnet-5-6` comes only afterwards, with its own yes. The 15 dollars stay the limit for all cloud runs of F39 together.

**Clarification: the cloud measurement is parked; steps 3 and 4 go on without a model.** Status: **accepted by the owner in chat on 2027-01-01.**

1. **The cloud measurement is parked as "not run: no API access".** No key, no spending, no call to any provider. The cloud runner stays built and off. The order of the cloud plan above holds if it is taken up again.
2. **`whole_parts` stays off by default.** Point 6 of the nine answers applies: new shapes get a clear refusal unless a project chooses a model that reached the target. No model has reached it.
3. **Steps 3 and 4 continue as code that does not depend on a model.** They are tested with fake drafts and the recorded practice answers. Passing these tests shows that the code works. It says nothing about how good a model is.
4. **The feature is switched on only when a model reaches the target on requests it was not tuned on.**
5. **A later measurement needs one of two things:** a cloud key with its own yes, or a local model plus fresh held-out requests written before it is measured. The 40 count as already seen, so a run on them alone is a second look and does not meet point 4.

**Release gate for `whole_parts`.** Status: **accepted by the owner in chat on 2027-01-01.** The switch may be turned on for a model only when all three are true:

- (a) L-28 is closed;
- (b) that model reached the target on requests it was not tuned on, with 0 invented values;
- (c) the five reference parts are proven in FreeCAD in step 5.

**Step 3, six answers of the owner.** Status: **accepted by the owner in chat on 2027-01-01.**

1. A new shape always needs a person's approval, also when low-risk auto-run is on.
2. The recorded practice answers of `qwen3:14b` (prompt v6) go into the repository as test data. Practice set only, never anything from the 40.
3. The draft ignores attachments. A value found only in a file is asked.
4. Today's refusal sentence stays unchanged while no model is released.
5. Step 3 changes files of the cloud freeze. It is accepted that the freeze no longer matches; a later cloud run needs a new one.
6. One halfway stop, before the expected sizes and the server connection. One commit at the end of the step, asked before.

**Step 3, how the second half was built** (2027-01-01). Status: **built on the owner's order; the details below are the builder's and are open to the owner's review.**

- **Expected sizes** are arithmetic on the checked draft: outer size, one solid, groups of holes, number of holes, volume. Where something cannot be worked out with certainty, the plan holds no value and says so before the approval, and the check is "not measured". Nothing is estimated.
- **Not worked out today:** holes that cross each other, a keyway or a boss; a hole or boss in a rounded or cut edge or on two steps; rounded upright edges of a hollow block that is open at a side; the outline of a face that carries a boss; edges of a bracket.
- **The volume is measured by the inspection of the saved document only,** not taken from the report of the operation.
- **The switch counts only for the model that the project chose by name** (answer 6 of the nine). The server's default does not count, because it can change without anyone in the project knowing.
- **Contracts 1.58** also touch C12, because answer 1 of the six (a new shape always needs a person) is an exception to its table.

**F39-STEPPED-SHAFT: a stricter check now.** Status: **accepted by the owner in chat on 2027-01-01** (option A instead of waiting for the switch).

- While no model is released, the word "steps" is refused like "stepped", with today's refusal sentence. It stands in the same list of words, so it also counts for box and plate, for an order that the model calls something else, and for the text of an uploaded file when the request itself names no shape.
- A plain cylinder whose text says "steps" for another reason ("describe the next steps later", "in steps of 5 mm") is refused too, as with "stepped"; "no steps", "without steps", "STEP file" and "step by step" are not. Nothing wrong is built then: the sentence names the word, and the person can leave it out.
- **Not covered:** other wordings of the same part, such as "with a step", "with a shoulder" or two diameters one after the other without the word; they can still become a plain cylinder when the model calls them one.
- With a released model nothing is refused for this word alone: the request goes to the draft, as with "stepped".

**Clarification of point 1 of the nine answers: steps 1 to 3 are merged now.** Status: **accepted by the owner in chat on 2027-01-02.**

- Steps 1 to 3 of F39 go into `main` now, with `whole_parts` off. They are experimental: no model is released, and the chat builds the same shapes as before.
- Steps 4 and 5 continue later on a new branch from `main`. Step 4 starts only when the owner says so.
- The release gate stays as it is, with its three conditions. The merge releases nothing.
- The merge itself is a separate yes of the owner, on a pull request.

Status note, 2027-01-02: done. The owner said yes to the merge in chat. Steps 1 to 3 are in `main` since 2027-01-02 at `ff82983` (pull request 29, a fast-forward of 10 separate commits, tag `F39-steps-1-3-done`). `whole_parts` is off for every model, the release gate is unchanged, and the cloud measurement stays parked. Steps 4 and 5 are not started.

**Clarification: the order of steps 4 and 5, and a fourth release condition.** Status: **accepted by the owner in chat on 2027-01-02.**

1. **The order changes.** Step 5a comes first, then a pause, then step 4a. Step 4b comes only when F40 or a model needs it.
   - **5a:** the five reference parts from their request to a measured file on real FreeCAD. No model.
   - **4a:** the plan card in the web app. Web files only.
   - **4b:** migration 0013 and the design in the request and revision views.
   - **5b:** the final run with a model on all 60 requests. Blocked: no model has reached the target.
2. **The drafts of 5a are hand-written.** Every statement about the result says that the drafts were hand-written, not made by a model.
3. **The owner starts the FreeCAD runs,** from a normal terminal, not from VS Code, with a prepared command.
4. **Step 4a gives one tick per sentence of an assumption.**
5. After 5a there is a draft pull request, merged only with the owner's yes.

**The release gate for `whole_parts` gets a fourth condition.** The three conditions (a), (b) and (c) stay as they are. The switch may be turned on for a model only when this is true too:

- (d) the plan card is fixed (step 4a): one tick per assumption, values in words, conventions shown without a tick, and the expected sizes and "could not be worked out" shown before the approval.

Reason: the card finding of 2027-01-02, F39-CARD (L-31). The mention of three conditions above is of 2027-01-01 and is replaced by this.

**Status note, 2027-01-02: step 5a is done, on Linux.** The owner ran the five reference parts on real FreeCAD on commit `ceea0be3a0f0bfadcb544dfa5a11b4e6e15fc26a`, one run per part, and all five passed. **The drafts were hand-written, not made by a model.** Report: `reports/F39_step5a_five_parts.md`.

| Part | Size, mm | Holes | Volume by hand, mm^3 | Measured minus by hand | Limit |
|---|---|---|---|---|---|
| Spacer | 20 x 20 x 15 | 1 | 3534.291735 | 0.000000 | 0.01 |
| Bracket | 60 x 30 x 40 | 2 | 13739.491194 | 0.000000 | 0.01 |
| Shaft | 30 x 30 x 70 | 0 | 37120.218867 | -0.016080 | 0.03712 |
| Flange | 120 x 120 x 36 | 8 | 189737.242296 | 0.000000 | 0.01 |
| Enclosure | 100 x 70 x 40 | 4 | 51465.380160 | 0.000000 | 0.01 |

Sizes, holes and the number of solids (1 each) agreed within their limits. What this does not show:

- Linux only, not verified on Windows.
- The comparison checks outer size, holes, volume and number of solids. It cannot see a keyway in the wrong place or a hub off center.
- The chat code ran directly, without the server or the web app.
- The first bolt hole on the X axis and the tap drill of 6.8 mm are conventions of the product, not values from the request.

**Release gate of `whole_parts`:** condition (c) is **met with these limits by step 5a, on Linux.** Conditions (a), (b) and (d) are still open, so the switch stays off for every model. Step 5b (the final run with a model on all 60) is blocked as before. Step 4 has not started.

**Clarification: step 4a, the plan card of a whole part.** Status: **accepted by the owner in chat on 2027-01-02.**

1. **Release condition (d) is recorded as "met for the web app only; the server does not check ticks".** A signed-in person who calls the API directly can approve without a tick, and a tick does not show that the sentence was read. Enforcing it needs a change of the server and is not part of 4a.
2. **The Edit window of a whole part offers only lines that have an effect.** A calculated line and the turn of a full circle are left out: the agent passed over a new value for "Center x" or "Full circle" without a word. The words that count now are filled in.
3. **A wrong assumption:** the card says "reject the plan and state it in a new request". It has no field for it for now.
4. **The long card of the enclosure (59 value lines) is accepted.** Grouping by feature comes later.
5. Test files in Python may be added beside the web files: the plans of the web tests come from the real plan code.
6. **Contracts 1.59:** wording only (the four release conditions, the ticks as a rule of the web app). No interface changes.

**Status note, 2027-01-02: step 4a is built** on `feature/F39-step-4a`, from `main` at `adea1ac`; web files and tests only. A whole part is recognized by the intent `create_part`. Plate, box and cylinder: the HTML of the card, of its Edit window and of the decided card is the same, byte for byte, as with the code of `adea1ac`. F39-CARD (L-31) is closed with the limit of point 1. Release conditions: (c) met with the limits of step 5a, on Linux; (d) met for the web app only; the server does not check ticks; (a) and (b) are open, so `whole_parts` stays off for every model. Step 5a is in `main` since 2027-01-02 at `adea1ac`.

**Status note, 2027-01-02: step 4a is in `main`** at `526a8fd` (pull request 32, a fast-forward, tag `F39-step-4a-done`). Release conditions of `whole_parts`: (c) met with limits, on Linux; (d) met for the web app only; the server does not check ticks; (a) L-28 and (b) a model that reaches the target are open, so it is off for every model. Steps 4b and 5b are not started.
