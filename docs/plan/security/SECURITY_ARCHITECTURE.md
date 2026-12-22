# Security architecture

Deliverable I of the v2 blueprint. Threats, assets and the F30 review stay in `THREAT_MODEL.md`; residual risks in `KNOWN_LIMITATIONS.md` (L-01–L-22); the release gate in `RELEASE_GATE.md`. This file describes the **controls** as built and the controls v2 adds, area by area, with the feature that delivers each.

## 1. Control map

| Area | As built (evidence) | v2 addition | Feature |
|---|---|---|---|
| Authentication | argon2id passwords; JWT HS256 access tokens; rotating refresh tokens with reuse detection; rate limits on auth routes; local mode for loopback (D-025) | Invitations and password reset with hashed single-use tokens; httpOnly refresh cookie; asymmetric signing keys (EdDSA or RS256) with rotation; optional TOTP MFA; SSO later | F54, F56 |
| Authorisation / RBAC | Five roles, action table, service gate, non-members see `NOT_FOUND`; all routes authenticated; cross-organisation tests with real ids (F14, F30) | Project memberships (downward only); new actions per feature (`drawing.create`, `drawing.edit`, `assembly.create`, `document.edit`, `comment.write`, `project.settings`); approver-differs policy | F33–F54, F49 |
| File security | Upload size limits while streaming; zip header checks for `.FCStd` and `.docx`; document-name rules including Windows device names; path confinement; image size read before decoding; checksums on revisions and exports (F30-04, -07, -08) | Preview SVG served with restrictive CSP and `nosniff`; storage interface with signed, short-lived download URLs on S3; retention and purge jobs; DXF and PDF re-read before serving | F33, F55, F56 |
| CAD process isolation | Separate process per call; environment allowlist (F30-01); bounded output (F30-02); timeouts; process-tree kill; workspace under the user's home | Protocol v2 keeps isolation per job; `cad_runtime` has no `eval`/`exec` (scanned in CI); Live add-on executes only registered handlers | F37, F52 |
| AI tool restrictions | Structured operations only; registry allowlist; schema validation of every model answer; plan-hash approval; confirmation gate for extracted values; delimited untrusted content; privacy gate for external providers | Per-project consent and budgets for cloud models; only text and structured summaries leave the machine by default (never CAD files); usage ledger; injection suite against real models; citation validator for answers | F36, F35, F39 |
| Secret management | Secrets from environment; log redaction of known shapes (L-02); CAD processes get no server secrets | Desktop app stores provider keys in the OS credential store; Docker secrets for servers; key rotation runbook | F51, F56 |
| Audit trails | `audit_logs`, `auth_events`, job events, approvals, operations, validation reports; append-only by convention (L-12) | Hash chain (`prev_hash`, `entry_hash`) with a verifier; `llm_calls`; `live_transactions`; change reviews | F36, F49, F52, F56 |
| Data encryption | None in the app; TLS expected at a reverse proxy | Caddy TLS in the team topology; encryption at rest delegated to disk/database encryption and S3 server-side encryption (documented); MFA secrets encrypted with a server key | F55, F56 |
| Backup | None | Nightly `pg_dump` plus storage sync; tested restore drill; desktop data folder backup guidance | F56 |
| Recovery | Restart reconciliation for paused jobs; running jobs fail with `worker_lost` | Durable worker leases and requeue policy | F55 |
| Job cancellation | Cooperative between nodes; process-tree kill during CAD calls (F13) | Cancellation within protocol v2 batches keeps finished steps | F37 |
| Failure handling | C1 envelopes; safe messages; stack traces only in protected logs | Trace ids in logs; alerts in the ops profile | F56 |
| Rate limiting | Auth routes, per process (L-08) | Shared PostgreSQL limiter; budgets for model calls; invite and reset limits | F55, F36, F54 |

## 2. New threats introduced by v2 and their controls

| Threat | Introduced by | Control |
|---|---|---|
| Engineering data sent to a cloud model provider | F36, F39, F42 | Off by default; project admin consent naming the provider; text only by default; budgets; usage ledger; consent shown in the UI |
| Prompt injection through drawings, sketches, photos, knowledge | F35, F42 | Confirmation gate for every extracted value; citations validated; schema-only outputs; injection suites extended to vision inputs |
| A FreeCAD add-on running with the user's privileges | F52 | Registered handlers only; no code from the model; schema validation before each call; transaction per plan; refuses on document change; pairing with device secrets; add-on source auditable in the repo |
| Malicious content in previews (SVG) | F33 | Served as images with CSP `default-src 'none'`; never inserted as HTML; text escaped in SVG and PDF writers |
| Invitation and reset abuse, user enumeration | F54 | Hashed single-use tokens with expiry; uniform responses; rate limits |
| IDOR on comments and memberships | F54 | Scope-only repositories; cross-project tests |
| Object storage leakage | F55 | Private buckets; signed URLs with short expiry; checksums |
| Supply chain (new dependencies: pdf.js, openpyxl, OTel, provider SDKs) | F34, F46, F56, F36 | Rule 12 (dependency only when the feature needs it); pinned versions; `pip-audit` and `npm audit` in CI |

## 3. Security gates per feature

Each feature's Definition of done includes: role tests for new actions; cross-organisation tests for new routes; any new untrusted input added to the injection fixtures; no secrets in logs (redaction test for new log fields); dependency audit if dependencies changed; `KNOWN_LIMITATIONS.md` updated with any residual risk. F56 closes or narrows L-09, L-12 and L-22 with evidence. An external penetration test is recommended before any public, multi-tenant launch (outside the repository's scope).
