# Database design

Deliverable E of the v2 blueprint. Section 2 documents the **29 tables that exist** (`backend/app/database/models.py`, migrations `0001`–`0008`). Section 4 specifies the **planned** tables and columns by feature. No migration is written in this planning stage; each feature writes its own.

## 1. Conventions (existing, kept)

| Convention | Rule | Why |
|---|---|---|
| Identifiers | Prefixed strings `usr_ org_ proj_ doc_ rev_ conv_ req_ plan_ op_ job_ art_ chg_ imp_ aud_ wf_ bat_` (C4), `String(48)`; integer surrogate keys only for append-only child rows | Readable in logs; safe to expose |
| Time | UTC ISO-8601 strings, `String(40)` | Portable across SQLite and PostgreSQL; sorts lexically. Keep for compatibility; a move to `timestamptz` is a later ADR if PostgreSQL-only queries need it |
| Project scoping | Every project-owned row has `project_id` FK (`_project_fk`), registered in `SCOPED_TABLES`; repositories filter by scope only | Tenant isolation by construction (F11, F14) |
| Soft delete | `deleted_at` on users, organisations, projects, documents, conversations, knowledge, workflows | Audit and recovery |
| JSON | Plans, reports, payloads, IR stored as JSON (`JSONB` on PostgreSQL) | Shapes are versioned by contracts, not columns |
| Files | Revision files live in the revision store; the row holds `storage_key`, `sha256`, `size_bytes` | Large binaries out of the database (D-022) |
| Append-only | `audit_logs`, `auth_events`, `job_events`, `approvals`, `cad_operations` are never updated | Evidence; tamper evidence added in F56 |

## 2. Existing schema

### 2.1 Entity relationship diagram (existing)

```mermaid
erDiagram
  organizations ||--o{ memberships : has
  users ||--o{ memberships : holds
  organizations ||--o{ projects : owns
  users ||--o{ auth_sessions : has
  users ||--o{ bridge_devices : pairs
  users ||--o{ bridge_pairings : starts
  bridge_devices ||--o{ bridge_sessions : opens
  projects ||--o{ cad_documents : contains
  cad_documents ||--o{ cad_revisions : versions
  cad_documents |o--o| cad_revisions : head
  projects ||--o{ conversations : has
  conversations ||--o{ messages : has
  conversations ||--o{ agent_requests : has
  agent_requests ||--o{ execution_plans : "request_id (no FK)"
  agent_requests ||--o{ approvals : "request_id (no FK)"
  agent_requests ||--o{ cad_operations : "request_id (no FK)"
  agent_requests ||--o{ validation_reports : "request_id (no FK)"
  cad_revisions |o--o{ validation_reports : validates
  projects ||--o{ execution_jobs : runs
  execution_jobs ||--o{ job_events : emits
  projects ||--o{ audit_logs : records
  cad_documents |o--o{ change_requests : targets
  change_requests ||--o{ impact_reports : has
  cad_revisions }o--o| change_requests : "change_request_id"
  projects ||--o{ knowledge_documents : has
  projects ||--o{ rule_packs : has
  projects ||--o{ idempotency_records : has
  projects ||--o{ workflows : has
  projects ||--o{ batch_runs : has
  batch_runs ||--o{ batch_items : has
```

### 2.2 Tables

| Group | Table | Purpose | Key columns | Keys, constraints, indexes |
|---|---|---|---|---|
| Identity | `users` | Accounts | email, display_name, password_hash (argon2id), deleted_at | PK id; UNIQUE email |
| | `auth_sessions` | Refresh-token sessions | user_id, refresh_hash, previous_refresh_hash, expires_at, revoked_at, revoked_reason | PK; FK users; UNIQUE refresh_hash |
| | `auth_events` | Auth and bridge security events | kind, user_id, on_project, client, data | PK `aud_`; indexes kind, user_id |
| Organisation | `organizations` | Tenants | name, deleted_at | PK |
| | `memberships` | User role in an organisation | organization_id, user_id, role (`owner admin engineer reviewer viewer`) | UNIQUE (organization_id, user_id) |
| Bridge | `bridge_pairings` | One-time pairing codes | user_id, code_hash, expires_at, used_at, device_id | UNIQUE code_hash |
| | `bridge_devices` | Paired machines | user_id, name, platform, secret_hash, expires_at, revoked_at, last_seen_at, info | UNIQUE secret_hash |
| | `bridge_sessions` | Connections | device_id, user_id, started_at, ended_at, end_reason | FK devices, users |
| Projects | `projects` | Work containers | organization_id, name, description, created_by, retention_days | FK organizations |
| | `cad_documents` | Named documents in a project | name, adapter_id, head_revision_id | UNIQUE (project_id, name) |
| | `cad_revisions` | Immutable revisions | document_id, number, parent_revision_id, storage_key, sha256, size_bytes, kind, adapter and version, operation_ids, validation_status and report, rolled_back_to, change_request_id, actor | UNIQUE (document_id, number) |
| Agent | `conversations` | Chat threads | title, created_by | FK project |
| | `messages` | Chat messages | conversation_id, role, content, data, retain_until | FK conversations |
| | `agent_requests` | One agent run | conversation_id, adapter_id, created_by | FK conversations |
| | `execution_plans` | Plans shown for approval | request_id, plan_hash, plan | index request_id |
| | `approvals` | Decisions on a plan hash | request_id, plan_hash, decision, actor, reason | append-only |
| | `cad_operations` | Each operation attempt | request_id, operation_id, step, feature_id, operation, attempt, ok, error, validation_status | UNIQUE (request_id, operation_id, attempt) |
| | `validation_reports` | Validation results | request_id, revision_id, status, report | FK revisions |
| Jobs | `execution_jobs` | Background jobs | request_id, status, kind, command, result, error, timeout, cancel_requested, worker_id, started/finished, not_before, idempotency_key | UNIQUE (project_id, idempotency_key) |
| | `job_events` | Ordered job events (C10) | job_id, sequence, type, payload, retain_until | UNIQUE (job_id, sequence) |
| Audit | `audit_logs` | Project audit trail | request_id, kind, actor, data, retain_until | index (project_id, request_id) |
| Changes | `change_requests` | Parameter change requests (F21) | document_id, status, request, base/result revision, decided_by/at, error | FK documents |
| | `impact_reports` | Hash-protected impact reports | change_request_id, report, report_hash | FK change_requests |
| Knowledge | `knowledge_documents` | Uploaded knowledge files | name, kind, size, sha256, chunk_count, embedder_id, status | FK project |
| | `rule_packs` | Versioned rule packs | pack_id, version, sha256, rule_count, active | index pack_id |
| API | `idempotency_records` | Replay protection | scope, key, fingerprint, resource_id, response | UNIQUE (project_id, scope, key) |
| Automation | `workflows` | Versioned workflow definitions | id, version, name, origin, definition, content_hash, source_request_id | UNIQUE (project_id, id, version) |
| | `batch_runs` | Confirmed batch runs | workflow_id/version, status, stop_on_first_failure, batch_hash, job_id, confirmed_by/at | FK project |
| | `batch_items` | Batch rows | batch_id, idx, values, plan, plan_hash, document_name, status, revision_id, validation_status, error | UNIQUE (batch_id, idx) |

### 2.3 Observations

- Several references are plain strings without foreign keys (`execution_plans.request_id`, `approvals.request_id`, `cad_revisions.parent_revision_id`, `batch_items.revision_id`). This was deliberate for append-only evidence (D-022). New tables in v2 use real foreign keys unless the row is evidence that must survive deletion of its parent.
- Exports are files with JSON sidecars (`backend/app/services/conversion.py`), not rows. That is enough today; F55 moves them behind the storage interface.
- Parameters are not stored per revision (F18 row); v2 stores the design IR on the revision (F39).

## 3. Revision history model

```
cad_documents (name, type) ──head──► cad_revisions r3 ──parent──► r2 ──parent──► r1
                                        │ storage_key → revision store file (sha256)
                                        │ design_ir (F39)       provenance (F41)
                                        │ lifecycle_state (F49)
                                        └─ revision_links (F33) ──► part revision it depends on
```

A revision is never modified. Rollback creates a new revision whose content equals an older one (`rolled_back_to`). Drawings and assemblies are documents with their own revisions that **link** to the exact part revisions they were made from, with the part's sha256, so impact analysis (F49) can find every dependant.

## 4. Planned schema changes by feature

All new tables are project-scoped (`project_id` FK, registered in `SCOPED_TABLES`) unless stated. Types are written for PostgreSQL; SQLite uses the SQLAlchemy equivalents.

### F33 Drawing workspace (migration `0009_drawing_sheets`): BUILT 2026-12-23

| Change | Columns and types | Keys and indexes | Why |
|---|---|---|---|
| `cad_documents.document_type` | `VARCHAR(16) NOT NULL DEFAULT 'unknown'`, CHECK in (`part`,`drawing`,`assembly`,`unknown`) | existing rows `unknown` (D-051) | The UI and services must tell drawings from parts |
| `drawing_specs` (new) | `id VARCHAR(48)` (`drw_`), `project_id`, `document_id`, `revision_id`, `source_document_id`, `source_revision_id`, `source_sha256 CHAR(64)`, `standard VARCHAR(8)`, `projection VARCHAR(16)`, `sheet VARCHAR(16)`, `scale_text VARCHAR(16)`, `spec JSONB`, `spec_hash CHAR(64)`, `created_by VARCHAR(64)`, `created_at VARCHAR(40)` | PK id; FK documents, revisions; UNIQUE revision_id; INDEX (project_id, source_document_id) | Reproducible drawings: the exact spec that produced each drawing revision |
| `revision_links` (new) | `id BIGINT` identity, `project_id`, `revision_id`, `target_revision_id`, `kind VARCHAR(24)` (`drawing_of`, later `component_of`), `target_sha256 CHAR(64)`, `created_at` | PK id; FK both revisions; UNIQUE (revision_id, target_revision_id, kind); INDEX target_revision_id | Where-used queries for drawings and assemblies |

### F36 LLM providers (migration `0010_llm_usage`)

| Table | Columns | Keys | Why |
|---|---|---|---|
| `project_settings` | `project_id` PK/FK, `llm_policy JSONB` (allow_external, provider, model, max_tokens_per_request, daily_budget_microusd), `updated_by`, `updated_at` | PK project_id | Consent and budgets per project |
| `llm_calls` | `id VARCHAR(48)`, `project_id`, `request_id VARCHAR(48) NULL`, `provider`, `model`, `prompt_id`, `prompt_version`, `input_tokens INT`, `output_tokens INT`, `cost_microusd BIGINT`, `latency_ms INT`, `outcome VARCHAR(16)`, `created_at` | PK; INDEX (project_id, created_at) | Usage, cost and budget enforcement; evidence for evaluations |

### F39 Text-to-CAD v2 (migration `0011_design_ir`)

`cad_revisions.design_ir JSONB NULL`, `cad_revisions.design_ir_hash CHAR(64) NULL`. Why: parameter diffs, language edits and reconstruction need the design intent of each revision.

### F41 Reconstruction (migration `0012_provenance`)

`cad_revisions.provenance VARCHAR(16) NOT NULL DEFAULT 'native'` CHECK in (`native`,`imported`,`reconstructed`), backfilled from `validation_report`. Why: honest labels without parsing JSON.

### F44 Materials (migration `0013_materials`)

| Table | Columns | Keys | Why |
|---|---|---|---|
| `materials` (organisation-scoped, not project-scoped) | `id` (`mat_`), `organization_id NULL` (NULL = built-in), `name`, `designation`, `category`, `density_kg_m3 NUMERIC(10,3)`, `properties JSONB` (each property with unit and source), `source_citation TEXT NOT NULL`, `version INT`, `created_at`, `deprecated_at` | PK; UNIQUE (organization_id, designation, version) | Cited material library |
| `material_assignments` | `id`, `project_id`, `document_id`, `revision_id`, `material_id`, `assigned_by`, `assigned_at` | FK all; UNIQUE revision_id | Which revision uses which material |

### F46 BOM (migration `0014_bom`)

`bom_snapshots`: `id` (`bom_`), `project_id`, `assembly_revision_id` FK UNIQUE, `rows JSONB`, `totals JSONB`, `hash CHAR(64)`, `created_at`. Why: a BOM is evidence of a released assembly; recomputing later could differ if materials change.

### F49 Change management v2 (migration `0015_ecm`)

| Change | Columns | Why |
|---|---|---|
| `change_requests` | add `title VARCHAR(200)`, `description TEXT`, `priority VARCHAR(8)` | Multi-document ECRs |
| `change_request_items` (new) | `id`, `project_id`, `change_request_id` FK, `document_id` FK, `base_revision_id`, `result_revision_id`, `kind VARCHAR(16)` | One change across several documents |
| `change_reviews` (new) | `id`, `project_id`, `change_request_id` FK, `reviewer VARCHAR(64)`, `decision VARCHAR(16)`, `comment TEXT`, `created_at`; CHECK enforced in the service when the policy requires reviewer ≠ creator | Review evidence (L-10) |
| `cad_revisions.lifecycle_state` | `VARCHAR(16) NOT NULL DEFAULT 'draft'` (`draft in_review released obsolete`) | Released revisions are immutable references |

### F52 Live CAD Agent (migration `0016_live`)

`bridge_sessions.kind VARCHAR(8) NOT NULL DEFAULT 'bridge'` (`bridge`,`live`); `live_transactions`: `id`, `project_id`, `session_id` FK, `request_id`, `plan_hash CHAR(64)`, `applied_at`, `undone_at NULL`, `revision_id NULL`. Why: audit of what the add-on applied and whether it was undone or saved.

### F54 Team collaboration (migration `0017_collaboration`)

| Table | Columns | Keys | Why |
|---|---|---|---|
| `invitations` (organisation-scoped) | `id` (`inv_`), `organization_id`, `email`, `role`, `token_hash CHAR(64)`, `invited_by`, `expires_at`, `accepted_at`, `revoked_at` | UNIQUE token_hash; INDEX (organization_id, email) | Joining without database edits (L-11) |
| `password_resets` | `id`, `user_id` FK, `token_hash` UNIQUE, `expires_at`, `used_at` | | Self-service reset |
| `project_memberships` | `id`, `project_id`, `user_id`, `role`, `created_at` | UNIQUE (project_id, user_id) | Narrow access per project (downward only) |
| `comments` | `id` (`cmt_`), `project_id`, `target_kind`, `target_id`, `revision_id NULL`, `anchor JSONB`, `body TEXT`, `author`, `created_at`, `resolved_at`, `deleted_at` | INDEX (project_id, target_kind, target_id) | Reviews on revisions and drawings |
| `notifications` (user-scoped) | `id`, `user_id`, `kind`, `payload JSONB`, `created_at`, `read_at` | INDEX (user_id, read_at) | In-app notifications |

### F55 Production platform (migration `0018_workers`)

`execution_jobs` add `lease_expires_at VARCHAR(40) NULL`, `heartbeat_at VARCHAR(40) NULL`, `attempts INT NOT NULL DEFAULT 0`; partial index on (`status`, `not_before`) where status = `queued` (PostgreSQL). New `rate_limit_buckets` (`key VARCHAR(200)`, `window_start VARCHAR(40)`, `count INT`; PK (key, window_start)). Why: durable multi-worker queue and shared limits (L-08).

### F56 Hardening v2 (migration `0019_audit_chain`)

`audit_logs` and `auth_events` add `prev_hash CHAR(64)`, `entry_hash CHAR(64)`; `users` add `mfa_secret_encrypted TEXT NULL`. Why: tamper evidence (L-12) and MFA.

## 5. Entity relationship diagram (planned additions)

```mermaid
erDiagram
  cad_revisions ||--o{ revision_links : "depends on (F33)"
  cad_revisions ||--o| drawing_specs : "produced by (F33)"
  projects ||--o| project_settings : "F36"
  projects ||--o{ llm_calls : "F36"
  organizations ||--o{ materials : "F44"
  cad_revisions ||--o| material_assignments : "F44"
  materials ||--o{ material_assignments : "F44"
  cad_revisions ||--o| bom_snapshots : "F46"
  change_requests ||--o{ change_request_items : "F49"
  change_requests ||--o{ change_reviews : "F49"
  bridge_sessions ||--o{ live_transactions : "F52"
  organizations ||--o{ invitations : "F54"
  users ||--o{ password_resets : "F54"
  projects ||--o{ project_memberships : "F54"
  users ||--o{ project_memberships : "F54"
  projects ||--o{ comments : "F54"
  users ||--o{ notifications : "F54"
```

## 6. Migration rules

1. One migration per feature, numbered after the last (`0009` …); additive where possible; a working `downgrade`.
2. Backfills inside the migration for new NOT NULL columns; large backfills as a separate script.
3. Run on SQLite in the default suite and on PostgreSQL 16 in `-m integration` (CI job in F55).
4. Renames and type changes need an ADR and a compatibility window.
5. Desktop installs migrate a copy first and keep the old file until the app starts cleanly (F51).

## 7. Retention and purge

`retain_until` exists on `messages`, `job_events`, `audit_logs` but nothing sets or purges it (F11 row). F55 adds the purge job and sets values from `projects.retention_days`; audit rows keep their hash chain intact by purging only whole closed ranges (F56).
