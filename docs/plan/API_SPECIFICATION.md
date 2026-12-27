# API specification

Deliverable F of the v2 blueprint. Section 3 is the **existing** API (92 operations), generated from `docs/openapi.json` (`0.1.0-beta.1`) with permissions checked against `backend/app/services/*`. Section 4 lists **planned** endpoints by feature. Nothing in section 4 is implemented; each feature writes its routes, regenerates `docs/openapi.json` and `apps/web/src/services/api-schema.ts`, and adds an ADR for contract changes (C11).

## 1. Conventions (C11, as built)

| Topic | Rule |
|---|---|
| Base path and versioning | `/api/v1`. Additive changes (new routes, new optional fields, new enum values that clients may ignore) stay in v1. A breaking change needs `/api/v2` for the affected routes, both versions served for at least one minor release, and a deprecation note in the changelog. `docs/openapi.json` is generated (`scripts/export_openapi.py`) and checked by `tests/api/test_openapi.py`. |
| Format | JSON only, except raw file uploads (`application/octet-stream`) and downloads. |
| Authentication | `Authorization: Bearer <access token>` on every route except `GET /health`, `POST /auth/register`, `/auth/login`, `/auth/refresh`. Local mode (`CADSTUDIO_AUTH_MODE=local`) lets loopback clients in without a token. WebSockets take the token in the `Authorization` header of the upgrade request, or (browsers) as a first message `{"token": …}` within 5 seconds; a token is never accepted in the URL. |
| Authorisation | Role → action table (`backend/app/auth/permissions.py`). Non-members get `NOT_FOUND` for another organisation's project; members without the action get `PERMISSION_DENIED`. |
| Error envelope | `{"error": {"code", "message", "correlation_id", "retryable"}}` with the C2 code's fixed HTTP status. No `details` in public bodies (a known limit for batches, F27 row). |
| Pagination | `?limit=1..200 (default 50)&cursor=` → `{"items": [], "next_cursor": null}`. |
| Idempotency | `Idempotency-Key` (1–128 chars, `A-Za-z0-9._:-`) on request, job and upload creation; replay answers 200 with `Idempotent-Replay: true`; same key with another body is `CONFLICT`. |
| Correlation | `X-Correlation-ID` accepted when it matches `[A-Za-z0-9._-]{8,64}`, else generated; always returned. |
| Long operations | 202 with a `job_id`; progress through `GET .../jobs/{job_id}/events?after=` or WebSocket `/api/v1/ws/jobs/{job_id}?after=` (C10). v2 moves remaining synchronous heavy routes to jobs (F33 drawings, F34 intake, F35 knowledge). |
| Rate limits | Auth routes today (per process). Shared limits in F55. |

### 1.1 Error codes and HTTP statuses (`common/errors.py`)

| Code | HTTP | Retryable | Typical use |
|---|---:|---|---|
| `UNKNOWN_OPERATION` | 404 | no | Unregistered operation |
| `INVALID_OPERATION` | 400 | no | Selector matched nothing |
| `INVALID_PARAMETERS`, `MISSING_REQUIRED_PARAMETER` | 422 | no | Schema failures |
| `CLARIFICATION_REQUIRED`, `PLAN_INVALID`, `CAD_IR_INVALID` | 422 | no | Agent stops for input or invalid IR |
| `ADAPTER_NOT_FOUND` | 404 | no | Unknown adapter |
| `CAPABILITY_UNSUPPORTED` | 422 | no | Operation not available on this adapter or version |
| `CAD_NOT_INSTALLED`, `CAD_VERSION_UNSUPPORTED`, `LICENSE_UNAVAILABLE` | 503 | no | Environment problems |
| `SESSION_UNAVAILABLE` | 503 | yes | Adapter not connected |
| `CAD_PROCESS_FAILED`, `EXECUTION_FAILED` | 500 | no | CAD failure |
| `EXECUTION_TIMEOUT` | 504 | yes | CAD call timed out |
| `DOCUMENT_NOT_FOUND` | 404 | no | Unknown document |
| `DOCUMENT_LOCKED` | 423 | no | Revision store lock |
| `GEOMETRY_VALIDATION_FAILED`, `VALIDATION_FAILED` | 422 | no | Independent checks failed |
| `IMPORT_FAILED`, `EXPORT_UNSUPPORTED` | 422 | no | Conversion problems |
| `EXPORT_FAILED` | 500 | no | Export re-read failed |
| `APPROVAL_REQUIRED` | 409 | no | Plan hash mismatch |
| `AUTHENTICATION_REQUIRED` | 401 | no | Missing or bad token |
| `PERMISSION_DENIED` | 403 | no | Role lacks the action; external transfer not allowed |
| `LLM_UNAVAILABLE` | 503 | yes (transient) | Provider down |
| `LLM_OUTPUT_INVALID` | 502 | no | No valid answer after repair |
| `NOT_FOUND` | 404 | no | Generic |
| `CONFLICT` | 409 | no | Idempotency mismatch, stale base revision |
| `RATE_LIMITED` | 429 | yes | Limits; F36 adds `budget_exceeded` |
| `INTERNAL_ERROR` | 500 | no | Unexpected |

Standard error set for project routes: 401, 403, 404, 422; plus 409 on idempotent creates and stale bases, 429 on auth, 503 when the CAD environment is missing.

## 2. Roles

| Role | Actions |
|---|---|
| viewer | read actions only (`project.read`, `document.read`, `document.download`, `request.read`, `artifact.download`, `job.read`, `member.read`, `change.read`, `knowledge.read`, `workflow.read`) |
| reviewer | viewer + `request.approve`, `request.reject`, `audit.read`, `change.decide`, `batch.confirm` |
| engineer | reviewer − `batch.confirm` + `project.create`, `document.import`, `request.create`, `request.clarify`, `request.edit`, `job.cancel`, `document.rollback`, `change.create`, `knowledge.write`, `workflow.write`, `workflow.run` |
| admin, owner | every action |

## 3. Existing endpoints (generated, 92 operations)

Columns: method, path, purpose, request schema, success response, authentication, permission, tests. Errors follow §1.1. Request and response schema names refer to `docs/openapi.json` components.

| Method | Path | Purpose | Request | Response | Auth | Permission | Tests |
|---|---|---|---|---|---|---|---|
| GET | `/api/v1/adapters` | List Adapters | — | 200 JSON | Bearer | authenticated | tests/api/test_conventions.py |
| GET | `/api/v1/adapters/{adapter_id}/capabilities` | Adapter Capabilities | — | 200 JSON | Bearer | authenticated | tests/api/test_conventions.py |
| POST | `/api/v1/auth/login` | Login | Credentials | 200 JSON | none | — | tests/api/test_auth.py |
| POST | `/api/v1/auth/logout` | Logout | — | — | Bearer | authenticated | tests/api/test_auth.py |
| GET | `/api/v1/auth/me` | Me | — | 200 JSON | Bearer | authenticated | tests/api/test_auth.py |
| POST | `/api/v1/auth/refresh` | Refresh | RefreshBody | 200 JSON | none | — | tests/api/test_auth.py |
| POST | `/api/v1/auth/register` | Register | Registration | 201 JSON | none | — | tests/api/test_auth.py |
| GET | `/api/v1/bridge/devices` | List Devices | — | 200 JSON | Bearer | authenticated (own devices only) | tests/bridge/ |
| DELETE | `/api/v1/bridge/devices/{device_id}` | Revoke Device | — | — | Bearer | authenticated (own devices only) | tests/bridge/ |
| POST | `/api/v1/bridge/pair` | Pair | PairBody | 201 JSON | Bearer | authenticated (own devices only) | tests/bridge/ |
| POST | `/api/v1/bridge/pairings` | Create Pairing | — | 201 JSON | Bearer | authenticated (own devices only) | tests/bridge/ |
| GET | `/api/v1/bridge/sessions` | List Sessions | — | 200 JSON | Bearer | authenticated (own devices only) | tests/bridge/ |
| GET | `/api/v1/diagnostics` | Diagnostics | — | 200 JSON | Bearer | authenticated | tests/api/test_project_screens_api.py |
| GET | `/api/v1/diagnostics/environment` | Environment | — | 200 JSON | Bearer | member.manage (admin, owner) | tests/api/test_project_screens_api.py |
| GET | `/api/v1/health` | Health | — | 200 JSON | none | — | tests/api/test_conventions.py |
| GET | `/api/v1/organization` | Get Organization | — | 200 JSON | Bearer | member.read | tests/api/test_project_screens_api.py |
| POST | `/api/v1/organization/members` | Add Member | MemberAdd | 201 JSON | Bearer | member.manage | tests/api/test_project_screens_api.py |
| PATCH | `/api/v1/organization/members/{user_id}` | Set Member Role | MemberRole | 200 JSON | Bearer | member.manage | tests/api/test_project_screens_api.py |
| GET | `/api/v1/projects` | List Projects | — | 200 JSON | Bearer | project.read (own memberships) | tests/api/test_flow.py, test_project_screens_api.py |
| POST | `/api/v1/projects` | Create Project | ProjectCreate | 201 JSON | Bearer | project.create | tests/api/test_flow.py, test_project_screens_api.py |
| GET | `/api/v1/projects/{project_id}` | Get Project | — | 200 JSON | Bearer | project.read | tests/api/test_flow.py, test_project_screens_api.py |
| GET | `/api/v1/projects/{project_id}/audit` | List Audit | — | 200 JSON | Bearer | audit.read | tests/api/test_project_screens_api.py |
| GET | `/api/v1/projects/{project_id}/batches` | List Batches | — | 200 JSON | Bearer | workflow.read | tests/api/test_batches_api.py |
| POST | `/api/v1/projects/{project_id}/batches` | Create Batch | BatchCreate | 201 JSON | Bearer | workflow.run | tests/api/test_batches_api.py |
| GET | `/api/v1/projects/{project_id}/batches/{batch_id}` | Get Batch | — | 200 JSON | Bearer | workflow.read | tests/api/test_batches_api.py |
| POST | `/api/v1/projects/{project_id}/batches/{batch_id}/cancel` | Cancel Batch | — | 200 JSON | Bearer | job.cancel | tests/api/test_batches_api.py |
| POST | `/api/v1/projects/{project_id}/batches/{batch_id}/confirm` | Confirm Batch | BatchConfirm | 202 JSON | Bearer | batch.confirm | tests/api/test_batches_api.py |
| GET | `/api/v1/projects/{project_id}/changes` | List Changes | — | 200 JSON | Bearer | change.read | tests/api/test_changes.py |
| POST | `/api/v1/projects/{project_id}/changes` | Create Change | ChangeCreate | 201 JSON | Bearer | change.create | tests/api/test_changes.py |
| GET | `/api/v1/projects/{project_id}/changes/{change_id}` | Get Change | — | 200 JSON | Bearer | change.read | tests/api/test_changes.py |
| POST | `/api/v1/projects/{project_id}/changes/{change_id}/approve` | Approve Change | ChangeApprove | 200 JSON | Bearer | change.decide | tests/api/test_changes.py |
| POST | `/api/v1/projects/{project_id}/changes/{change_id}/reject` | Reject Change | ChangeReject | 200 JSON | Bearer | change.decide | tests/api/test_changes.py |
| GET | `/api/v1/projects/{project_id}/documents` | List Documents | — | 200 JSON | Bearer | document.read | tests/api/test_documents.py, test_conversion.py |
| GET | `/api/v1/projects/{project_id}/documents/{name}` | Get Document | — | 200 JSON | Bearer | document.read | tests/api/test_documents.py, test_conversion.py |
| POST | `/api/v1/projects/{project_id}/documents/{name}/export` | Export Document | ExportBody | 200 JSON | Bearer | document.download | tests/api/test_documents.py, test_conversion.py |
| GET | `/api/v1/projects/{project_id}/documents/{name}/exports/{export_id}/download` | Download Export | — | 200 JSON | Bearer | document.download | tests/api/test_documents.py, test_conversion.py |
| POST | `/api/v1/projects/{project_id}/documents/{name}/import` | Import Document | — | 201 JSON | Bearer | document.import | tests/api/test_documents.py, test_conversion.py |
| GET | `/api/v1/projects/{project_id}/documents/{name}/inspect` | Inspect Document | — | 200 JSON | Bearer | document.read | tests/api/test_documents.py, test_conversion.py |
| GET | `/api/v1/projects/{project_id}/documents/{name}/revisions` | List Revisions | — | 200 JSON | Bearer | document.read | tests/api/test_documents.py, test_conversion.py |
| GET | `/api/v1/projects/{project_id}/documents/{name}/revisions/diff` | Diff Revisions | — | 200 JSON | Bearer | document.read | tests/api/test_documents.py, test_conversion.py |
| GET | `/api/v1/projects/{project_id}/documents/{name}/revisions/{revision_id}/download` | Download Revision | — | 200 JSON | Bearer | document.download | tests/api/test_documents.py, test_conversion.py |
| POST | `/api/v1/projects/{project_id}/documents/{name}/revisions/{revision_id}/rollback` | Rollback Revision | RollbackBody | 201 JSON | Bearer | document.rollback | tests/api/test_documents.py, test_conversion.py |
| POST | `/api/v1/projects/{project_id}/drawings` | Upload Drawing | — | 201 JSON | Bearer | request.create | tests/api/test_drawings_api.py |
| GET | `/api/v1/projects/{project_id}/drawings` | List Drawings | — | 200 JSON | Bearer | request.read | tests/api/test_drawing_uploads.py |
| DELETE | `/api/v1/projects/{project_id}/drawings/{drawing_id}` | Delete Drawing | — | 204 | Bearer | request.create | tests/api/test_drawing_uploads.py |
| GET | `/api/v1/projects/{project_id}/drawings/{drawing_id}` | Get Drawing | — | 200 JSON | Bearer | request.read | tests/api/test_drawings_api.py |
| GET | `/api/v1/projects/{project_id}/drawings/{drawing_id}/source` | Drawing Source | — | 200 JSON | Bearer | request.read | tests/api/test_drawings_api.py |
| GET | `/api/v1/projects/{project_id}/jobs` | List Jobs | — | 200 JSON | Bearer | job.read | tests/api/test_jobs.py |
| POST | `/api/v1/projects/{project_id}/jobs` | Create Job | JobCreate | 202 JSON | Bearer | request.create | tests/api/test_jobs.py |
| GET | `/api/v1/projects/{project_id}/jobs/{job_id}` | Get Job | — | 200 JSON | Bearer | job.read | tests/api/test_jobs.py |
| POST | `/api/v1/projects/{project_id}/jobs/{job_id}/cancel` | Cancel Job | — | 200 JSON | Bearer | job.cancel | tests/api/test_jobs.py |
| GET | `/api/v1/projects/{project_id}/jobs/{job_id}/events` | Job Events | — | 200 JSON | Bearer | job.read | tests/api/test_jobs.py |
| GET | `/api/v1/projects/{project_id}/knowledge` | List Knowledge | — | 200 JSON | Bearer | knowledge.read | tests/api/test_knowledge_api.py |
| POST | `/api/v1/projects/{project_id}/knowledge` | Add Knowledge | — | 201 JSON | Bearer | knowledge.write | tests/api/test_knowledge_api.py |
| POST | `/api/v1/projects/{project_id}/knowledge/search` | Search Knowledge | KnowledgeSearch | 200 JSON | Bearer | knowledge.read | tests/api/test_knowledge_api.py |
| DELETE | `/api/v1/projects/{project_id}/knowledge/{document_id}` | Delete Knowledge | — | 200 JSON | Bearer | knowledge.write | tests/api/test_knowledge_api.py |
| GET | `/api/v1/projects/{project_id}/knowledge/{document_id}` | Get Knowledge | — | 200 JSON | Bearer | knowledge.read | tests/api/test_knowledge_api.py |
| GET | `/api/v1/projects/{project_id}/knowledge/{document_id}/chunks` | Knowledge Chunks | — | 200 JSON | Bearer | knowledge.read | tests/api/test_knowledge_api.py |
| GET | `/api/v1/projects/{project_id}/requests` | List Requests | — | 200 JSON | Bearer | request.read | tests/api/test_flow.py, test_preview.py |
| POST | `/api/v1/projects/{project_id}/requests` | Create Request | RequestCreate | 202 JSON | Bearer | request.create | tests/api/test_flow.py, test_preview.py |
| GET | `/api/v1/projects/{project_id}/requests/{request_id}` | Get Request | — | 200 JSON | Bearer | request.read | tests/api/test_flow.py, test_preview.py |
| POST | `/api/v1/projects/{project_id}/requests/{request_id}/approve` | Approve | ApprovalBody | 202 JSON | Bearer | request.approve | tests/api/test_flow.py, test_preview.py |
| GET | `/api/v1/projects/{project_id}/requests/{request_id}/artifacts` | List Artifacts | — | 200 JSON | Bearer | request.read | tests/api/test_flow.py, test_preview.py |
| GET | `/api/v1/projects/{project_id}/requests/{request_id}/artifacts/{artifact_id}/download` | Download Artifact | — | 200 JSON | Bearer | artifact.download | tests/api/test_flow.py, test_preview.py |
| GET | `/api/v1/projects/{project_id}/requests/{request_id}/artifacts/{artifact_id}/preview` | Preview Artifact | — | 200 JSON | Bearer | artifact.download | tests/api/test_flow.py, test_preview.py |
| POST | `/api/v1/projects/{project_id}/requests/{request_id}/clarifications` | Answer Clarifications | ClarificationAnswers | 202 JSON | Bearer | request.clarify | tests/api/test_flow.py, test_preview.py |
| POST | `/api/v1/projects/{project_id}/requests/{request_id}/drawing-confirmations` | Confirm Drawing | DrawingConfirmations | 202 JSON | Bearer | request.clarify | tests/api/test_flow.py, test_preview.py |
| POST | `/api/v1/projects/{project_id}/requests/{request_id}/edit` | Edit | EditBody | 202 JSON | Bearer | request.edit | tests/api/test_flow.py, test_preview.py |
| GET | `/api/v1/projects/{project_id}/requests/{request_id}/plan` | Get Plan | — | 200 JSON | Bearer | request.read | tests/api/test_flow.py, test_preview.py |
| POST | `/api/v1/projects/{project_id}/requests/{request_id}/reject` | Reject | RejectBody | 202 JSON | Bearer | request.reject | tests/api/test_flow.py, test_preview.py |
| GET | `/api/v1/projects/{project_id}/rule-packs` | List Rule Packs | — | 200 JSON | Bearer | knowledge.read | tests/api/test_knowledge_api.py |
| POST | `/api/v1/projects/{project_id}/rule-packs` | Add Rule Pack | — | 201 JSON | Bearer | knowledge.write | tests/api/test_knowledge_api.py |
| POST | `/api/v1/projects/{project_id}/rule-packs/{rule_pack_id}/deactivate` | Deactivate Rule Pack | — | 200 JSON | Bearer | knowledge.write | tests/api/test_knowledge_api.py |
| GET | `/api/v1/projects/{project_id}/workflow-runs/{job_id}` | Get Run | — | 200 JSON | Bearer | job.read | tests/api/test_workflow_runs.py |
| POST | `/api/v1/projects/{project_id}/workflow-runs/{job_id}/approve` | Approve Run | WorkflowDecision | 202 JSON | Bearer | request.approve | tests/api/test_workflow_runs.py |
| POST | `/api/v1/projects/{project_id}/workflow-runs/{job_id}/reject` | Reject Run | WorkflowDecision | 202 JSON | Bearer | request.reject | tests/api/test_workflow_runs.py |
| GET | `/api/v1/projects/{project_id}/workflows` | List Workflows | — | 200 JSON | Bearer | workflow.read | tests/api/test_workflows_api.py |
| POST | `/api/v1/projects/{project_id}/workflows` | Create Workflow | WorkflowCreate | 201 JSON | Bearer | workflow.write | tests/api/test_workflows_api.py |
| POST | `/api/v1/projects/{project_id}/workflows/import` | Import Workflow | — | 201 JSON | Bearer | workflow.write | tests/api/test_workflows_api.py |
| DELETE | `/api/v1/projects/{project_id}/workflows/{workflow_id}` | Delete Workflow | — | — | Bearer | workflow.write | tests/api/test_workflows_api.py |
| GET | `/api/v1/projects/{project_id}/workflows/{workflow_id}` | Get Workflow | — | 200 JSON | Bearer | workflow.read | tests/api/test_workflows_api.py |
| PUT | `/api/v1/projects/{project_id}/workflows/{workflow_id}` | Update Workflow | WorkflowUpdate | 200 JSON | Bearer | workflow.write | tests/api/test_workflows_api.py |
| POST | `/api/v1/projects/{project_id}/workflows/{workflow_id}/dry-run` | Dry Run | WorkflowValues | 200 JSON | Bearer | workflow.run | tests/api/test_workflows_api.py |
| POST | `/api/v1/projects/{project_id}/workflows/{workflow_id}/export` | Export Workflow | — | 200 JSON | Bearer | workflow.read | tests/api/test_workflows_api.py |
| POST | `/api/v1/projects/{project_id}/workflows/{workflow_id}/macro` | Macro | WorkflowValues | 200 JSON | Bearer | workflow.read | tests/api/test_workflows_api.py |
| POST | `/api/v1/projects/{project_id}/workflows/{workflow_id}/runs` | Start Run | WorkflowRunBody | 202 JSON | Bearer | workflow.run | tests/api/test_workflows_api.py |
| GET | `/document-actions` | Get Document Actions | — | 200 JSON | local mode, loopback only | — | tests/test_api.py |
| GET | `/documents` | Get Documents | — | 200 JSON | local mode, loopback only | — | tests/test_api.py |
| GET | `/documents/inspect` | Inspect Document | — | 200 JSON | local mode, loopback only | — | tests/test_api.py |
| POST | `/documents/pad` | Append Pad | AppendPadOperation | 200 JSON | local mode, loopback only | — | tests/test_api.py |
| POST | `/documents/pocket` | Append Pocket | CreatePocketOperation | 200 JSON | local mode, loopback only | — | tests/test_api.py |
| GET | `/health` | Health Check | — | 200 JSON | local mode, loopback only | — | tests/test_api.py |
| POST | `/models` | Create Model | CreateBoxOperation, CreateConeOperation, CreateCylinderOperation, CreatePadOperation, CreatePocketOperation, CreateSketchOperation, CreateSphereOperation | 200 JSON | local mode, loopback only | — | tests/test_api.py |
| GET | `/operations` | Get Operations | — | 200 JSON | local mode, loopback only | — | tests/test_api.py |

The eight non-`/api/v1` routes are the legacy local-mode API (F12 kept them; loopback only; L-03). They are removed in the legacy-removal chore after F37.

WebSocket: `/api/v1/ws/jobs/{job_id}?after=<sequence>` streams C10 events (`job.read`); token as described in §1. Bridge socket: `/api/v1/bridge/connect` (device secret, C16).

## 4. Planned endpoints by feature

Each row: method, path, purpose, request → response, permission, main errors, dependencies, tests. All are project-scoped unless the path says otherwise, authenticated with Bearer tokens, and use the envelope, pagination and idempotency rules above.

### F33 CAD-to-Drawing workspace (detailed spec in `features/F33_drawing-workspace.md`)

| Method | Path | Purpose | Request → Response | Permission | Errors | Tests |
|---|---|---|---|---|---|---|
| GET | `/projects/{pid}/documents/{name}/drawing-options` | Allowed standards, projections, sheets, scales, views, proposed sections and details | `?revision=` → `DrawingOptions` | `document.read` | 404, 422 (not a part), 503 (CAD version) | `test_drawing_sheets_api.py` |
| POST | `/projects/{pid}/documents/{name}/drawing-sheets` | Create a drawing document | `DrawingSpecRequest` → 202 `{job_id, drawing_name}` | `drawing.create` (new) | 404, 409, 422, 503 | same + `-m freecad` flow |
| GET | `/projects/{pid}/documents/{drawing}/sheet` | Drawing model of a revision | `?revision=` → `DrawingSheet` | `document.read` | 404 | same |
| GET | `/projects/{pid}/documents/{drawing}/sheet/preview.svg` | Stored preview | → `image/svg+xml` with restrictive CSP | `document.read` | 404 | same + security |
| PUT | `/projects/{pid}/documents/{drawing}/layout` | Apply a layout patch | `LayoutPatch {base_revision_id, …}` → 202 `{job_id}` | `drawing.edit` (new) | 409 stale base, 422 overlap/outside | same |
| POST | `/projects/{pid}/documents/{drawing}/export` | Existing route, drawing formats | `{format}` = `PDF`, `SVG`, `DXF` or `FCStd` → `{export_id, download_url, sha256, size_bytes, checks, limits}` | `document.download` | 422, 500 | same |

### F34 Drawing-to-CAD workspace

Existing and reused without change: `GET .../drawings/{drawing_id}`, `GET .../drawings/{drawing_id}/source`, `POST .../requests/{request_id}/drawing-confirmations`. List and delete are new. **Built on 2026-12-27 (D-083).**

| Method | Path | Purpose | Permission |
|---|---|---|---|
| POST | `/projects/{pid}/drawings` | Existing route, 201 as before. `?wait=false`: 202 + job, with `Idempotency-Key` | `request.create` |
| GET | `/projects/{pid}/drawings` | New: list uploaded drawings with status | `request.read` |
| DELETE | `/projects/{pid}/drawings/{drawing_id}` | New: delete a drawing; 409 while it is in use | `request.create` |

### F35 Knowledge workspace

Existing and reused without change: list, get, chunks, delete and search under `/knowledge`, and the `/rule-packs` routes (section 3). The answer path is new.

| Method | Path | Purpose | Permission |
|---|---|---|---|
| POST | `/projects/{pid}/knowledge` | Existing route (201 today). Becomes 202 + job (`?wait=true` keeps sync) | `knowledge.write` |
| — | `/projects/{pid}/requests` | `knowledge_question` answers come through the existing request flow with a `citations` field in the request view | `request.create` |

### F36 LLM providers and evaluation

| Method | Path | Purpose | Permission |
|---|---|---|---|
| GET, PUT | `/projects/{pid}/settings/models` | Model policy (consent, provider, model, budgets) | admin, owner (`project.settings`, new) |
| GET | `/projects/{pid}/usage?from=&to=` | Token and cost usage | `audit.read` |

### F37 Runtime v2

No routes. `GET /adapters/{id}/capabilities` reports `batched_runtime`.

### F38 Modeling vocabulary v2

No routes. Capabilities list the new operations.

### F39 Text-to-CAD v2

Request and revision views gain `design_ir` (additive). New intents flow through `POST /projects/{pid}/requests`.

### F40 Natural-language modification v2

`POST /projects/{pid}/changes` accepts `ir_patch` (additive); the impact report gains a feature diff.

### F41 STEP reconstruction

| Method | Path | Purpose | Permission |
|---|---|---|---|
| POST | `/projects/{pid}/documents/{name}/reconstruct` | Start reconstruction (202) | `document.import` |
| GET | `/projects/{pid}/documents/{name}/reconstruction` | Proposed features, confidence, equivalence result | `document.read` |
| POST | `/projects/{pid}/documents/{name}/reconstruction/accept` | Promote the parametric rebuild (202) | `document.import` |

### F42 Drawing and sketch to CAD v2

C19 interpretation v2 fields on the existing drawing routes (additive).

### F43 Assembly workspace

| Method | Path | Purpose | Permission |
|---|---|---|---|
| POST | `/projects/{pid}/assemblies` | Create an assembly from an AssemblyIR (202) | `assembly.create` (new) |
| GET | `/projects/{pid}/documents/{asm}/assembly` | Components, joints, checks, DoF summary | `document.read` |
| GET | `/projects/{pid}/documents/{name}/where-used` | Dependants from `revision_links` | `document.read` |

### F44 Materials

| Method | Path | Purpose | Permission |
|---|---|---|---|
| GET | `/materials` | Built-in and organisation materials | authenticated |
| POST | `/organization/materials` | Add an organisation material (with source) | `member.manage` |
| PUT | `/projects/{pid}/documents/{name}/material` | Assign (202, new revision) | `document.edit` (new) |

### F45 Parameters and equations

| Method | Path | Purpose | Permission |
|---|---|---|---|
| GET | `/projects/{pid}/documents/{name}/parameters` | Parameters, expressions, evaluated values, tolerances | `document.read` |
| — | `POST /projects/{pid}/changes` | Edits go through change requests with `ir_patch` | `change.create` |

### F46 BOM and exploded views

| Method | Path | Purpose | Permission |
|---|---|---|---|
| GET | `/projects/{pid}/documents/{asm}/bom?format=` (`json`, `csv`, `xlsx`) | BOM snapshot or export | `document.read` / `document.download` |
| POST | `/projects/{pid}/documents/{asm}/exploded-views` | Create an exploded view (202) | `assembly.create` |

### F47 Assembly modification and drawings

| Method | Path | Purpose | Permission |
|---|---|---|---|
| POST | `/projects/{pid}/documents/{asm}/assembly-changes` | Replace, re-link, change joints (202, high risk, typed confirmation) | `change.create`; apply needs `change.decide` |
| POST | `/projects/{pid}/documents/{asm}/drawing-sheets` | F33 route accepts assemblies | `drawing.create` |

### F48 Revision comparison v2

`GET /projects/{pid}/documents/{name}/revisions/diff?a=&b=&mode=parameters|geometry|drawing` (geometry returns 202 with a job when not cached; `document.read`).

### F49 Change management v2

| Method | Path | Purpose | Permission |
|---|---|---|---|
| POST | `/projects/{pid}/changes` | Accepts several items | `change.create` |
| POST | `/projects/{pid}/changes/{cid}/reviews` | Reviewer decision with comment | `change.decide` |
| POST | `/projects/{pid}/documents/{name}/revisions/{rid}/release` | Mark released | `change.decide` |

### F50 AI-authored automations

C21 step kinds `drawing_build` and `export` (additive); workflows drafted through `POST /requests` (`create_workflow` intent).

### F51 Desktop v2

No new server routes; pairing routes exist.

### F52 Live CAD Agent

C16 frames `live_plan`, `live_apply_result`, `live_save` on the bridge socket; `GET /bridge/sessions?kind=live`.

### F53 Multi-CAD verification

No routes.

### F54 Team collaboration

| Method | Path | Purpose | Permission |
|---|---|---|---|
| POST | `/organization/invitations` | Invite by e-mail (or return a link) | `member.manage` |
| POST | `/auth/invitations/{token}/accept` | Accept (no bearer token) | none |
| POST | `/auth/password-reset` and `/auth/password-reset/{token}` | Request and complete a reset | none (rate limited) |
| GET, PUT, DELETE | `/projects/{pid}/members[/{uid}]` | Project memberships | `member.manage` |
| GET, POST | `/projects/{pid}/comments` | Comments on a target | `project.read` / `comment.write` (new) |
| POST | `/projects/{pid}/comments/{cid}/resolve` | Resolve | `comment.write` |
| GET | `/notifications`, POST `/notifications/{id}/read` | In-app notifications | authenticated |

### F55 Production platform

No new routes; job views gain `attempts` and `worker_id`.

### F56 Observability and hardening

| Method | Path | Purpose | Permission |
|---|---|---|---|
| GET | `/metrics` | Prometheus metrics | scrape token (not a user token) |
| POST | `/auth/mfa/setup`, `/auth/mfa/verify` | TOTP enrolment and verification | authenticated |
| — | `/auth/refresh` | Refresh token moves to an httpOnly cookie | none |

## 5. Testing rules for every new endpoint

1. Added to the all-routes authentication test and the envelope test.
2. Role matrix test (viewer, reviewer, engineer, admin) and a cross-organisation `NOT_FOUND` test with real ids.
3. Idempotency replay and mismatch tests for creates.
4. OpenAPI regenerated; `api-schema.ts` regenerated; `test_openapi.py` passes.
5. One test on real FreeCAD for any route that runs CAD (`-m freecad`).
