/** What a job is called and where it came from (F59). Ids are never the name. */
import type { JobRow } from "../../services/admin-api";
import type { JobEvent, RequestListItem } from "../../services/chat-api";
import { processLeftText } from "../../services/process-left";
import { NODE_LABEL } from "../chat/model";
import { WAITING, onEvent } from "../drawings/wizard-model";
import { formatWhen } from "./model";

export type NamedRequest = Pick<RequestListItem, "id" | "conversation_id" | "title" | "text">;

const FROM_CHAT = "agent_request";
const KIND_NAME: Record<string, string> = {
  drawing_build: "Create or change a drawing",
  drawing_intake: "Read an uploaded drawing",
  knowledge_ingest: "Read a reference document",
  workflow_run: "Workflow run",
  batch_run: "Batch run",
};
const LONGEST = 80;

export const shorten = (text: string): string => {
  const line = text.replace(/\s+/g, " ").trim();
  return line.length > LONGEST ? `${line.slice(0, LONGEST).trimEnd()}…` : line;
};

export const fromChat = (job: Pick<JobRow, "kind">): boolean => job.kind === FROM_CHAT;

/** The text of the job's own request; the title of the conversation only when there is no text. */
export function jobName(job: Pick<JobRow, "kind" | "created_at">, request: NamedRequest | null | undefined): string {
  const text = request ? request.text.trim() || request.title.trim() : "";
  if (text) return shorten(text);
  return fromChat(job) ? `Request from ${formatWhen(job.created_at)}` : KIND_NAME[job.kind] ?? `Job: ${job.kind}`;
}

/** The conversation, in the project of the job: another project may be the current one. */
export const conversationLink = (projectId: string, request: NamedRequest | null | undefined): string | null =>
  request?.conversation_id ? `/c/${encodeURIComponent(request.conversation_id)}?project=${encodeURIComponent(projectId)}` : null;

const PHASE_LABEL: Record<string, string> = {
  resumed: "Continued after a restart",
  clarification_required: "Asked a question",
  drawing_confirmation_required: "Waiting for the values of the drawing to be confirmed",
};
const TYPE_LABEL: Record<string, string> = { queued: "Queued", started: "Started", approval_required: "Waiting for approval", validation_started: "Checking the result", completed: "Completed" };

/** One event of a job in words. Something the app does not know stays readable, never left out. */
export function eventText(e: JobEvent): string {
  const p = e.payload;
  const left = p.process_left === true ? ` (process ${String(p.process_id)})` : "";
  if (e.type === "failed") return `Failed: ${String((p.error as { message?: string } | undefined)?.message ?? "no reason was recorded")}${left}`;
  if (e.type === "cancelled") return `Cancelled${processLeftText(p) ? `: ${processLeftText(p)}` : p.reason === "cancelled_by_user" ? " by a person" : p.reason ? `: ${String(p.reason).replace(/_/g, " ")}` : ""}${left}`;
  if (e.type !== "progress") return TYPE_LABEL[e.type] ?? String(e.type).replace(/_/g, " ");
  if (typeof p.step === "number") return `${onEvent(WAITING, e).text} (step ${p.step} of ${String(p.steps)})`;
  if (p.phase === "batch_item") return `Part ${Number(p.index) + 1} of ${String(p.total)}${p.document ? ` (${String(p.document)})` : ""}: ${String(p.status).replace(/_/g, " ")}`;
  const what = String(p.node ?? p.phase ?? "progress");
  return NODE_LABEL[what] ?? PHASE_LABEL[what] ?? what.replace(/_/g, " ");
}
