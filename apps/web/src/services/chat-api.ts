/** Calls and shapes the chat workspace uses. The API returns plain JSON for requests (no OpenAPI model), so the shapes are written here. */
import { request, requestAll } from "./api";
import type { Decision, DrawingGate } from "./intake-api";
import type { Answer } from "./knowledge-api";

export interface Question {
  field: string;
  question: string;
  choices: string[];
}

export type Source = "user" | "extracted" | "derived" | "default";

export interface PlanParameter {
  id: string;
  name: string;
  value: number | null;
  unit: string;
  source: Source;
  confirmed: boolean;
  /** Said in words ("in the center"); then `value` is null (F39). */
  text?: string;
}

export interface PlanStep {
  step: number;
  feature_id: string;
  operation: string;
  operation_id: string;
  description: string;
  translation: string;
  params: Record<string, unknown>;
}

export interface Expectation {
  id: string;
  type: string;
  expected: number | null;
  unit: string | null;
  tolerance: number | null;
}

/** F21 impact report (CONTRACTS C18). Lengths mm, volumes mm3. */
export interface ImpactFeature { id: string; type: string; relation: "edited" | "downstream"; state_before: string | null; state_after: string | null; changed: boolean; flags: string[] }
export interface ImpactHole { diameter_mm: number; center_mm: number[] }
export interface ParameterChange { feature_id: string; parameter: string; old_mm: number | null; new_mm: number }
export interface ImpactReportData {
  report_version: number;
  document: string;
  base_revision_id: string | null;
  /** The first change; `changes` (report version 2) lists all of them. */
  change: ParameterChange;
  changes?: ParameterChange[];
  outcome: "ok" | "failed" | "unchanged";
  error: { code: string; message: string; retryable?: boolean } | null;
  affected_features: ImpactFeature[];
  geometry: {
    bounding_box_mm: { before: number[] | null; after: number[] | null; changed: boolean };
    volume_mm3: { before: number | null; after: number | null; delta: number | null };
    holes: { before: ImpactHole | null; after: ImpactHole | null; flags: string[] }[];
  } | null;
  validation: { status: string; checks: unknown[] } | null;
  warnings: { code?: string; message?: string }[];
  downstream: { kind: string; status: "analyzed" | "not_analyzed"; reason: string; items: string[] }[];
  report_hash: string;
}

export interface PlanChange { change_id: string; report_hash: string; report: ImpactReportData }

export interface Plan {
  /** Present when the plan modifies an existing document (F21): the reviewed impact report. */
  change?: PlanChange;
  plan_id: string;
  /** `create_part` is a whole part (F39). */
  intent?: string;
  document_name: string;
  risk: "read" | "low" | "modify" | "high";
  summary: string;
  parameters: PlanParameter[];
  steps: PlanStep[];
  expectations: Expectation[];
  expected_outputs: string[];
  assumptions: string[];
  /** Rules of the product, such as where the first hole of a circle lies: shown, never ticked (F39). */
  conventions?: string[];
  limitations: string[];
}

export interface Policy {
  risk: string;
  approval_required: boolean;
  explicit_confirmation: boolean;
  reasons: string[];
}

export interface Approval {
  plan: Plan;
  plan_hash: string;
  policy: Policy | null;
}

export type CheckValue = number | number[] | string | boolean | null;

export interface Check {
  id: string;
  /** Numbers, point lists, and (for feature-state and shape checks from a real CAD run) text or true/false. */
  expected: CheckValue;
  measured: CheckValue;
  status: "pass" | "fail" | "warn" | "unmeasured";
}

export interface Validation {
  source: string;
  status: "pass" | "fail" | "warn";
  checks: Check[];
}

/** An artifact of a finished request (F12, F17). `preview_url` is set on a preview mesh and on the file it was made from. */
export interface ArtifactView {
  id: string;
  kind: "native_revision" | "step" | "preview_mesh" | string;
  format: string | null;
  sha256: string;
  size_bytes: number;
  revision_id: string | null;
  download_url: string;
  preview_url: string | null;
  source_artifact_id: string | null;
  triangle_count: number | null;
  bounds_mm: { min: number[]; max: number[] } | null;
  units: string | null;
  up_axis: string | null;
}

export interface InspectedFeature {
  id: string;
  type: string;
  state: string;
  message?: string;
  upstream?: string[];
  parameters?: Record<string, unknown>;
}

/** C15 facts of the final re-inspection that the report carries (F17). */
export interface Inspection {
  body?: { id?: string; tip?: string; solid_count?: number; volume_mm3?: number; bounding_box_mm?: { min: number[]; max: number[]; size: number[] } | null; holes?: { diameter_mm: number; center_mm: number[]; depth_mm: number }[] };
  features?: InspectedFeature[];
}

export interface RevisionView {
  id: string;
  number: number;
  parent_revision_id: string | null;
  sha256: string;
  size_bytes: number;
  kind: string;
  validation_status: string | null;
  change_request_id?: string | null;
  actor: string;
  created_at: string;
}

export interface Report {
  outcome: string;
  status: string;
  requested: string;
  plan: { plan_id: string | null; summary: string | null; steps: string[] };
  executed: { step: number; operation: string; operation_id: string; attempt: number }[];
  attempts: number;
  validated: Validation[];
  revision: { revision_id: string; number: number } | null;
  limitations: string[];
  error: { code: string; message: string } | null;
  disclaimer: string;
  inspection?: Inspection | null;
  change?: { change_id: string; status: string; document: string | null; change: ParameterChange | null; changes?: ParameterChange[]; affected_features: string[]; volume_delta_mm3: number | null; warnings: string[]; /** The same warnings in words (D-091). Absent in reports made before F38. */ warning_lines?: string[]; not_analyzed: string[] } | null;
}

export interface PublicError {
  code: string;
  message: string;
  retryable: boolean;
  correlation_id?: string | null;
  /** A fixed word that tells apart cases of one code (C11, D-082). Absent when there is nothing to say. */
  reason?: string;
}

export type JobStatus = "queued" | "started" | "approval_required" | "needs_clarification" | "completed" | "failed" | "cancelled";

export interface RequestView {
  id: string;
  conversation_id?: string;
  text?: string;
  status: string;
  awaiting: "approval" | "clarification" | "drawing_confirmation" | null;
  questions: Question[];
  /** The values read from the attached drawing that a person must decide (C19). */
  drawing_confirmation?: DrawingGate | null;
  drawing_id?: string | null;
  drawing_deleted?: boolean;
  approval: Approval | null;
  plan: Plan | null;
  report: Report | null;
  /** The answer to a question about the project's documents (F35). */
  answer?: Answer | null;
  artifacts?: ArtifactView[];
  /** The assistant that proposed the request (F58); null when a person did. */
  proposed_by?: { kind: "assistant"; id: string; name: string } | null;
  /** The model that answered (F36); null when none was called. */
  model?: { id: string; provider: string; is_local: boolean; calls: number; cost_usd: number } | null;
  error: PublicError | null;
  job_id: string | null;
  job_status: JobStatus | null;
}

export interface Accepted {
  id: string;
  conversation_id?: string;
  job_id: string;
}

export interface RequestListItem {
  id: string;
  conversation_id: string;
  title: string;
  text: string;
  created_at: string;
}

export type EventType = "queued" | "started" | "progress" | "approval_required" | "validation_started" | "completed" | "failed" | "cancelled";

export interface JobEvent {
  job_id: string;
  sequence: number;
  type: EventType;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface Project {
  id: string;
  name: string;
}

export interface Diagnostics {
  adapters: string[];
  default_adapter: string | null;
  model: { id: string; is_local: boolean } | null;
}

export const LIVE_ADAPTER = "freecad_live";

/** `freecad_live` in `GET /adapters` (F57): `enabled` when the server switched the live view on, `reason` when it cannot draw now. */
export interface LiveView {
  enabled: boolean;
  available: boolean;
  reason: string | null;
}

const P = (id: string) => `/projects/${id}`;

export const chatApi = {
  revisions: (project: string, document: string) =>
    request<{ items: RevisionView[] }>("GET", `${P(project)}/documents/${encodeURIComponent(document)}/revisions?limit=200`).then((r) => r.items),
  /** Open a saved version in the FreeCAD window, in a tab of its own (D-077). Nothing in the project changes. */
  showRevision: (project: string, document: string, revision: string) =>
    request<{ document: string; number: number; shown: "new_tab" | "already_open" | "same_tab" }>("POST", `${P(project)}/documents/${encodeURIComponent(document)}/revisions/${revision}/show`),
  projects: () => request<{ items: Project[] }>("GET", "/projects?limit=200").then((r) => r.items),
  createProject: (name: string) => request<Project>("POST", "/projects", { body: { name } }),
  diagnostics: () => request<Diagnostics>("GET", "/diagnostics"),
  liveView: () =>
    request<{ items: { id: string; enabled?: boolean; available?: boolean; reason?: string }[] }>("GET", "/adapters").then((r): LiveView => {
      const row = r.items.find((a) => a.id === LIVE_ADAPTER);
      return { enabled: row?.enabled ?? false, available: row?.available ?? false, reason: row?.reason ?? null };
    }),
  create: (project: string, text: string, conversationId: string | null, key: string, adapterId?: string, drawingId?: string) =>
    request<Accepted>("POST", `${P(project)}/requests`, {
      body: { text, ...(conversationId ? { conversation_id: conversationId } : {}), ...(adapterId ? { adapter_id: adapterId } : {}), ...(drawingId ? { drawing_id: drawingId } : {}) },
      idempotencyKey: key,
    }),
  list: (project: string) => requestAll<RequestListItem>(`${P(project)}/requests`),
  get: (project: string, id: string) => request<RequestView>("GET", `${P(project)}/requests/${id}`),
  clarify: (project: string, id: string, answers: Record<string, string> | null) =>
    request<Accepted>("POST", `${P(project)}/requests/${id}/clarifications`, { body: { answers } }),
  /** `null` cancels the request. `unit` is the person's statement of the sheet's unit. */
  confirmDrawing: (project: string, id: string, confirmations: Decision[] | null, unit?: "mm" | "in") =>
    request<Accepted>("POST", `${P(project)}/requests/${id}/drawing-confirmations`, { body: { confirmations, ...(unit ? { unit } : {}) } }),
  approve: (project: string, id: string, planHash: string) =>
    request<Accepted>("POST", `${P(project)}/requests/${id}/approve`, { body: { plan_hash: planHash } }),
  reject: (project: string, id: string) => request<Accepted>("POST", `${P(project)}/requests/${id}/reject`, { body: {} }),
  edit: (project: string, id: string, answers: Record<string, string>) =>
    request<Accepted>("POST", `${P(project)}/requests/${id}/edit`, { body: { answers } }),
  cancel: (project: string, jobId: string) => request<unknown>("POST", `${P(project)}/jobs/${jobId}/cancel`, { body: {} }),
  events: (project: string, jobId: string, after: number) =>
    request<{ items: JobEvent[] }>("GET", `${P(project)}/jobs/${jobId}/events?after=${after}`).then((r) => r.items),
};
