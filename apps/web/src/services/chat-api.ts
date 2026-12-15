/** Calls and shapes the chat workspace uses. The API returns plain JSON for requests (no OpenAPI model), so the shapes are written here. */
import { request } from "./api";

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

export interface Plan {
  plan_id: string;
  document_name: string;
  risk: "read" | "low" | "modify" | "high";
  summary: string;
  parameters: PlanParameter[];
  steps: PlanStep[];
  expectations: Expectation[];
  expected_outputs: string[];
  assumptions: string[];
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

export interface Check {
  id: string;
  expected: number | number[] | null;
  measured: number | number[] | null;
  status: "pass" | "fail" | "warn" | "unmeasured";
}

export interface Validation {
  source: string;
  status: "pass" | "fail" | "warn";
  checks: Check[];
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
}

export interface PublicError {
  code: string;
  message: string;
  retryable: boolean;
  correlation_id?: string | null;
}

export type JobStatus = "queued" | "started" | "approval_required" | "needs_clarification" | "completed" | "failed" | "cancelled";

export interface RequestView {
  id: string;
  conversation_id?: string;
  text?: string;
  status: string;
  awaiting: "approval" | "clarification" | null;
  questions: Question[];
  approval: Approval | null;
  plan: Plan | null;
  report: Report | null;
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

const P = (id: string) => `/projects/${id}`;

export const chatApi = {
  projects: () => request<{ items: Project[] }>("GET", "/projects?limit=200").then((r) => r.items),
  createProject: (name: string) => request<Project>("POST", "/projects", { body: { name } }),
  diagnostics: () => request<Diagnostics>("GET", "/diagnostics"),
  create: (project: string, text: string, conversationId: string | null, key: string, adapterId?: string) =>
    request<Accepted>("POST", `${P(project)}/requests`, {
      body: { text, ...(conversationId ? { conversation_id: conversationId } : {}), ...(adapterId ? { adapter_id: adapterId } : {}) },
      idempotencyKey: key,
    }),
  list: (project: string) => request<{ items: RequestListItem[] }>("GET", `${P(project)}/requests?limit=200`).then((r) => r.items),
  get: (project: string, id: string) => request<RequestView>("GET", `${P(project)}/requests/${id}`),
  clarify: (project: string, id: string, answers: Record<string, string> | null) =>
    request<Accepted>("POST", `${P(project)}/requests/${id}/clarifications`, { body: { answers } }),
  approve: (project: string, id: string, planHash: string) =>
    request<Accepted>("POST", `${P(project)}/requests/${id}/approve`, { body: { plan_hash: planHash } }),
  reject: (project: string, id: string) => request<Accepted>("POST", `${P(project)}/requests/${id}/reject`, { body: {} }),
  edit: (project: string, id: string, answers: Record<string, string>) =>
    request<Accepted>("POST", `${P(project)}/requests/${id}/edit`, { body: { answers } }),
  cancel: (project: string, jobId: string) => request<unknown>("POST", `${P(project)}/jobs/${jobId}/cancel`, { body: {} }),
  events: (project: string, jobId: string, after: number) =>
    request<{ items: JobEvent[] }>("GET", `${P(project)}/jobs/${jobId}/events?after=${after}`).then((r) => r.items),
};
