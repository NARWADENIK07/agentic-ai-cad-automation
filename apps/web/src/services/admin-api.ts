/** Calls for the project, document, revision, job, audit, settings and organization screens (F18). Shapes: docs/openapi.json. */
import type { Recognized, RoundTrip } from "../features/conversion/model";
import { request, requestAll, requestUpload } from "./api";
import type { ImpactReportData, JobEvent, RequestListItem } from "./chat-api";

export type Role = "owner" | "admin" | "engineer" | "reviewer" | "viewer";

export interface ProjectRow {
  id: string;
  name: string;
  description: string;
  organization_id?: string;
  created_at: string;
  role: Role | null;
  /** The model that answers in this project; only on the single-project call. */
  model?: { id: string; is_local: boolean } | null;
}

export interface DocumentRow {
  id: string;
  name: string;
  document_type: "part" | "drawing" | "assembly" | "unknown";
  /** The part a drawing was made from; null for every other document. */
  source_document: string | null;
  adapter_id: string | null;
  head_revision_id: string | null;
  revision_count: number;
  created_at: string;
  role?: Role;
}

export interface Rev {
  id: string;
  number: number;
  parent_revision_id: string | null;
  sha256: string;
  size_bytes: number;
  kind: "initial" | "promote" | "rollback" | "overwrite";
  adapter_id: string | null;
  operation_ids: string[];
  validation_status: string;
  change_request_id?: string | null;
  actor: string;
  created_at: string;
}

/** A change request with its latest impact report (F21). */
export interface ChangeView {
  id: string;
  document: string | null;
  status: "draft" | "analyzed" | "approved" | "rejected" | "applied" | "stale" | "failed" | "unchanged";
  base_revision_id: string | null;
  result_revision_id: string | null;
  created_by: string;
  created_at: string;
  decided_by: string | null;
  decided_at: string | null;
  error: { code: string; message: string } | null;
  report: ImpactReportData | null;
  report_hash: string | null;
  approvable: boolean;
}

export interface CheckSide {
  expected: unknown;
  measured: unknown;
  status: string | null;
}

export interface Diff {
  document: string;
  from: Rev;
  to: Rev;
  metadata: {
    size_bytes: { from: number; to: number };
    validation_status: { from: string; to: string };
    operations_added: string[];
    operations_removed: string[];
  };
  checks: { id: string; unit: string | null; changed: boolean; from: CheckSide | null; to: CheckSide | null }[];
  parameters: "not_recorded" | Record<string, unknown>;
}

export type JobState = "queued" | "started" | "approval_required" | "needs_clarification" | "completed" | "failed" | "cancelled";

export interface JobRow {
  id: string;
  /** Null for a job that did not start in a chat. */
  request_id: string | null;
  kind: string;
  status: JobState;
  cancel_requested: boolean;
  result?: Record<string, unknown> | null;
  error: { code: string; message: string; retryable: boolean } | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface AuditRow {
  id: string;
  timestamp: string;
  kind: string;
  actor: string;
  request_id: string | null;
  data: Record<string, unknown>;
}

export interface Member {
  user_id: string;
  email: string;
  display_name: string;
  role: Role;
  joined_at: string;
}

export interface OrgView {
  id: string;
  name: string;
  role: Role;
  roles: Role[];
  members: Member[];
}

export interface EnvCheck {
  id: string;
  name: string;
  status: "PASS" | "WARN" | "FAIL" | string;
  required?: boolean;
  version?: string;
  executable?: string;
  message?: string;
}

export interface EnvReport {
  status: string;
  failed_checks: number;
  warning_checks: number;
  checks: EnvCheck[];
}

export interface Capabilities {
  adapter_id: string;
  adapter_version: string;
  cad_version: string;
  operations: Record<string, string>;
  features: Record<string, unknown>;
  formats: { export: string[]; import: string[] };
  reasons: Record<string, string>;
}

export interface AdapterRow {
  id: string;
  default: boolean;
  known: boolean;
  /** Only for systems that can be away: the open FreeCAD window, Onshape and the bridge. */
  enabled?: boolean;
  available?: boolean;
  reason?: string;
}

export interface Health {
  status: string;
  database?: string;
  adapters: string[];
  default_adapter: string | null;
  model: { id: string; is_local: boolean } | null;
}

const P = (id: string) => `/projects/${encodeURIComponent(id)}`;
const D = (id: string, name: string) => `${P(id)}/documents/${encodeURIComponent(name)}`;
export interface ImportResult {
  document: string;
  provenance?: { feature_history?: string; source_format?: string };
  recognized?: Recognized | null;
  limits?: { keeps: string[]; loses: string[] };
}
export interface InspectView {
  document: string;
  provenance?: { feature_history?: string; source_format?: string };
  recognized?: Recognized | null;
}
export interface ExportResult {
  format: "STEP" | "IGES" | "STL";
  sha256: string;
  size_bytes: number;
  download_url: string;
  round_trip: RoundTrip;
  limits: { keeps: string[]; loses: string[]; exact: boolean; mesh: boolean; summary: string };
}

const items = <T,>(p: Promise<{ items: T[]; next_cursor?: string | null }>) => p.then((r) => r.items);

export interface ModelPolicy {
  allow_external: boolean;
  provider: string | null; // null: the server's default
  max_output_tokens: number | null;
  daily_budget_usd: number | null;
}

export interface ModelChoice {
  name: string;
  model: string;
  is_local: boolean;
  configured: boolean; // the server has a key, or needs none
  selectable: boolean; // false: no price, so no budget can be kept
  max_output_tokens: number | null;
  price: { input_usd_per_mtok: number; output_usd_per_mtok: number; as_of: string } | null;
}

export interface ModelSettings {
  policy: ModelPolicy;
  effective: { provider: string; model: string; is_local: boolean } | null;
  server_default: { provider: string; model: string; is_local: boolean };
  external_allowed_by_server: boolean;
  choices: ModelChoice[];
  spent_today_usd: number;
  updated_by: string | null;
  updated_at: string | null;
}

export interface UsageRow {
  day: string;
  provider: string;
  model: string;
  is_local: boolean;
  calls: number;
  failed_calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface Usage {
  from: string;
  to: string;
  items: UsageRow[];
  total: { calls: number; failed_calls: number; input_tokens: number; output_tokens: number; cost_usd: number };
}

/** An assistant token (F58): a program that may propose, never approve. */
export interface AssistantToken {
  id: string;
  name: string;
  organization_id: string;
  status: "active" | "expired" | "revoked";
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
}

/** The answer of the creation: the only one that holds the token. */
export interface NewAssistantToken extends AssistantToken {
  token: string;
}

export const adminApi = {
  assistantTokens: () => items(request<{ items: AssistantToken[] }>("GET", "/assistant-tokens")),
  createAssistantToken: (name: string, organizationId?: string) =>
    request<NewAssistantToken>("POST", "/assistant-tokens", { body: { name, ...(organizationId ? { organization_id: organizationId } : {}) } }),
  revokeAssistantToken: (id: string) => request<void>("DELETE", `/assistant-tokens/${encodeURIComponent(id)}`),
  modelSettings: (id: string) => request<ModelSettings>("GET", `${P(id)}/settings/models`),
  saveModelSettings: (id: string, policy: ModelPolicy) => request<ModelSettings>("PUT", `${P(id)}/settings/models`, { body: policy }),
  usage: (id: string) => request<Usage>("GET", `${P(id)}/usage`),
  projects: () => items(request<{ items: ProjectRow[] }>("GET", "/projects?limit=200")),
  createProject: (name: string, description = "") => request<ProjectRow>("POST", "/projects", { body: { name, description } }),
  project: (id: string) => request<ProjectRow>("GET", P(id)),
  documents: (id: string) => items(request<{ items: DocumentRow[] }>("GET", `${P(id)}/documents?limit=200`)),
  document: (id: string, name: string) => request<DocumentRow>("GET", D(id, name)),
  change: (id: string, changeId: string) => request<ChangeView>("GET", `${P(id)}/changes/${encodeURIComponent(changeId)}`),
  importDocument: (id: string, name: string, file: Blob, format: "fcstd" | "step" | "iges" = "fcstd") =>
    requestUpload<ImportResult>(`${D(id, name)}/import${format === "fcstd" ? "" : `?format=${format}`}`, file),
  inspect: (id: string, name: string) => request<InspectView>("GET", `${D(id, name)}/inspect`),
  exportDocument: (id: string, name: string, format: "STEP" | "IGES" | "STL") =>
    request<ExportResult>("POST", `${D(id, name)}/export`, { body: { format } }),
  revisions: (id: string, name: string) => items(request<{ items: Rev[] }>("GET", `${D(id, name)}/revisions?limit=200`)),
  diff: (id: string, name: string, from: string, to: string) =>
    request<Diff>("GET", `${D(id, name)}/revisions/diff?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`),
  rollback: (id: string, name: string, revision: string, confirmName: string, key: string) =>
    request<{ document: string; revision: { revision_id: string; number: number } }>("POST", `${D(id, name)}/revisions/${revision}/rollback`, {
      body: { confirm_name: confirmName },
      idempotencyKey: key,
    }),
  downloadUrl: (id: string, name: string, revision: string) => `/api/v1${D(id, name)}/revisions/${revision}/download`,
  jobs: (id: string) => requestAll<JobRow>(`${P(id)}/jobs`),
  requests: (id: string) => requestAll<RequestListItem>(`${P(id)}/requests`),
  request: (id: string, requestId: string) => request<RequestListItem>("GET", `${P(id)}/requests/${encodeURIComponent(requestId)}`),
  job: (id: string, job: string) => request<JobRow>("GET", `${P(id)}/jobs/${job}`),
  jobEvents: (id: string, job: string, after = 0) => items(request<{ items: JobEvent[] }>("GET", `${P(id)}/jobs/${job}/events?after=${after}`)),
  cancelJob: (id: string, job: string) => request<JobRow>("POST", `${P(id)}/jobs/${job}/cancel`, { body: {} }),
  audit: (id: string, query: Record<string, string>, cursor?: string | null, limit = 50) => {
    const q = new URLSearchParams({ limit: String(limit), ...Object.fromEntries(Object.entries(query).filter(([, v]) => v)) });
    if (cursor) q.set("cursor", cursor);
    return request<{ items: AuditRow[]; next_cursor: string | null }>("GET", `${P(id)}/audit?${q}`);
  },
  organization: () => request<OrgView>("GET", "/organization"),
  addMember: (email: string, role: Role) => request<OrgView>("POST", "/organization/members", { body: { email, role } }),
  setRole: (userId: string, role: Role) => request<OrgView>("PATCH", `/organization/members/${encodeURIComponent(userId)}`, { body: { role } }),
  health: () => request<Health>("GET", "/diagnostics"),
  environment: () => request<EnvReport>("GET", "/diagnostics/environment"),
  adapters: () => items(request<{ items: AdapterRow[] }>("GET", "/adapters")),
  capabilities: (id: string) => request<Capabilities>("GET", `/adapters/${encodeURIComponent(id)}/capabilities`),
};
