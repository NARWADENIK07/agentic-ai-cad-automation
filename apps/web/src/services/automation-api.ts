/** Calls for workflows, workflow runs and batches (F27). Shapes: docs/openapi.json, CONTRACTS C21. */
import { request, requestText, requestUpload } from "./api";

export interface WorkflowParam {
  id: string;
  label: string;
  kind: string;
  unit: string | null;
  default: number | null;
  min: number | null;
  max: number | null;
}

export interface WorkflowRow {
  id: string;
  version: number;
  name: string;
  description: string;
  origin: string;
  content_hash: string;
  created_by: string;
  created_at: string;
  parameters: WorkflowParam[];
  step_count: number;
  operations: string[];
  limitations: string[];
}

export interface DryRun {
  workflow_id: string;
  version: number;
  plan: { document_name: string; steps: { id: string; operation: string }[] };
  plan_hash: string;
  policy: { risk: string; approval_required: boolean; reasons: string[] };
  can_run: boolean;
  problem: { code: string; message: string } | null;
}

export interface RunView {
  id: string;
  kind: string;
  status: "queued" | "started" | "approval_required" | "needs_clarification" | "completed" | "failed" | "cancelled";
  workflow_id: string | null;
  workflow_version: number | null;
  document: string | null;
  not_before: string | null;
  approval: { plan: { document_name: string; steps: { id: string; operation: string }[] }; plan_hash: string; policy?: { risk: string; reasons: string[] } } | null;
  result: { validation_status?: string; revision_id?: string; document?: string } | null;
  error: { code: string; message: string; retryable: boolean } | null;
}

export type BatchState = "awaiting_confirmation" | "queued" | "running" | "completed" | "completed_with_errors" | "failed" | "cancelled";
export type ItemState = "queued" | "running" | "completed" | "failed" | "cancelled" | "skipped";

export interface BatchItemView {
  index: number;
  values: Record<string, number>;
  document: string;
  status: ItemState;
  revision_id: string | null;
  validation_status: string | null;
  error: { code: string; message: string; retryable: boolean } | null;
}

export interface BatchView {
  id: string;
  workflow_id: string;
  workflow_version: number;
  status: BatchState;
  batch_hash: string;
  stop_on_first_failure: boolean;
  run_at: string | null;
  job_id: string | null;
  created_by: string;
  created_at: string;
  confirmed_by: string | null;
  finished_at: string | null;
  item_count?: number;
  counts?: Record<ItemState, number>;
  items?: BatchItemView[];
}

const P = (id: string) => `/projects/${encodeURIComponent(id)}`;
const W = (id: string, wid: string) => `${P(id)}/workflows/${encodeURIComponent(wid)}`;
const items = <T,>(p: Promise<{ items: T[] }>) => p.then((r) => r.items);

export const automationApi = {
  workflows: (id: string) => items(request<{ items: WorkflowRow[] }>("GET", `${P(id)}/workflows?limit=200`)),
  workflow: (id: string, wid: string) => request<WorkflowRow>("GET", W(id, wid)),
  importWorkflow: (id: string, text: string) => requestUpload<WorkflowRow>(`${P(id)}/workflows/import`, new Blob([text], { type: "application/json" })),
  exportWorkflow: (id: string, wid: string) => requestText("POST", `${W(id, wid)}/export`),
  macro: (id: string, wid: string, values: Record<string, number>, documentName?: string) =>
    requestText("POST", `${W(id, wid)}/macro`, { values, ...(documentName ? { document_name: documentName } : {}) }),
  dryRun: (id: string, wid: string, values: Record<string, number>, documentName?: string) =>
    request<DryRun>("POST", `${W(id, wid)}/dry-run`, { body: { values, ...(documentName ? { document_name: documentName } : {}) } }),
  run: (id: string, wid: string, values: Record<string, number>, documentName?: string, key?: string) =>
    request<{ job_id: string; workflow_id: string }>("POST", `${W(id, wid)}/runs`, { body: { values, ...(documentName ? { document_name: documentName } : {}) }, idempotencyKey: key }),
  runView: (id: string, job: string) => request<RunView>("GET", `${P(id)}/workflow-runs/${encodeURIComponent(job)}`),
  decide: (id: string, job: string, approve: boolean, planHash?: string) =>
    request<RunView>("POST", `${P(id)}/workflow-runs/${encodeURIComponent(job)}/${approve ? "approve" : "reject"}`, { body: approve ? { plan_hash: planHash } : {} }),
  batches: (id: string) => items(request<{ items: BatchView[] }>("GET", `${P(id)}/batches?limit=200`)),
  batch: (id: string, bid: string) => request<BatchView>("GET", `${P(id)}/batches/${encodeURIComponent(bid)}`),
  createBatch: (id: string, body: { workflow_id: string; items: { values: Record<string, number> }[]; stop_on_first_failure: boolean; document_prefix?: string; run_at?: string }, key: string) =>
    request<BatchView>("POST", `${P(id)}/batches`, { body, idempotencyKey: key }),
  confirmBatch: (id: string, bid: string, batchHash: string, count: number) =>
    request<BatchView>("POST", `${P(id)}/batches/${encodeURIComponent(bid)}/confirm`, { body: { batch_hash: batchHash, confirm_item_count: count } }),
  cancelBatch: (id: string, bid: string) => request<BatchView>("POST", `${P(id)}/batches/${encodeURIComponent(bid)}/cancel`, { body: {} }),
};
