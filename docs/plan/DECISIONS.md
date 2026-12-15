# DECISIONS — architecture decision records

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

