/** The audit log in words (F59). What the app does not know stays visible with its code; only ids, hashes and codes are folded. */
import { ERROR_HELP, humanize } from "../chat/model";

/** Every event the server writes for a project, as the filter names it. */
export const EVENT_LABEL: Record<string, string> = {
  request_proposed: "An assistant proposed a request",
  assistant_answered: "An assistant answered a question",
  plan_created: "Wrote a plan",
  policy_decided: "Checked whether approval is needed",
  approval_requested: "Asked for approval",
  approval_decided: "Decided about a plan",
  operation_attempt: "Ran a step",
  recovery_decision: "Decided whether to retry a step",
  validation: "Checked the result",
  artifact: "Saved a file",
  revision_promoted: "Saved a revision",
  run_finished: "Finished a run",
  change_applied: "Applied a change from a chat",
  "change.create": "Measured a change",
  "change.approve": "Approved a change",
  "change.apply": "Applied a change",
  "change.reject": "Rejected a change",
  "change.stale": "A change was out of date",
  "change.failed": "A change failed",
  "document.import_geometry": "Imported geometry",
  "document.export": "Exported a document",
  "document.rollback": "Rolled back a document",
  "drawing.created": "Created a drawing",
  "drawing.layout_applied": "Changed a drawing",
  "drawing.exported": "Exported a drawing",
  "drawing_upload.deleted": "Deleted an uploaded drawing",
  "knowledge.added": "Added a reference document",
  "knowledge.removed": "Removed a reference document",
  "knowledge.searched": "Searched the reference documents",
  "knowledge.hinted": "Used the reference documents for a hint",
  "rules.added": "Added a rule pack",
  "rules.deactivated": "Switched off a rule pack",
  model_policy_changed: "Changed the model settings",
  workflow_created: "Created a workflow",
  workflow_edited: "Edited a workflow",
  workflow_deleted: "Deleted a workflow",
  workflow_imported: "Imported a workflow",
  workflow_macro_exported: "Exported a workflow as a macro",
  workflow_run: "Started a workflow",
  workflow_run_approve: "Approved a workflow run",
  workflow_run_reject: "Rejected a workflow run",
  batch_created: "Prepared a batch",
  batch_confirmed: "Started a batch",
  batch_cancelled: "Cancelled a batch",
};

export const isKnownEvent = (kind: string): boolean => Object.hasOwn(EVENT_LABEL, kind);

const CHECK_WORD: Record<string, string> = { pass: "Pass", fail: "Fail", warn: "Warning", unmeasured: "Not measured", none: "Not validated" };
const DECISION: Record<string, string> = { approved: "Approved a plan", rejected: "Rejected a plan", edit: "Changed a plan before approval", auto_approved: "Plan approved automatically by the rules" };

/** What happened, in one sentence. A failure is always said here, never only in the values. */
export function eventTitle(kind: string, data: Record<string, unknown>): string {
  if (!isKnownEvent(kind)) return `Other: ${kind}`;
  if (kind === "approval_decided") return DECISION[String(data.decision)] ?? `Decided about a plan: ${String(data.decision)}`;
  if (kind === "operation_attempt" && data.ok === false) return "A step failed";
  if (kind === "run_finished" && data.status !== "completed") return data.status === "failed" ? "A run failed" : `A run ended: ${String(data.status).replace(/_/g, " ")}`;
  if (kind === "validation") return `Checked the result: ${CHECK_WORD[String(data.status)] ?? String(data.status)}`;
  return EVENT_LABEL[kind]!;
}

export interface Fact { label: string; value: string }

const FIELD: Record<string, string> = { new_value_mm: "New value (mm)", size_bytes: "Size (bytes)", validation_status: "Check result", ok: "Worked", number: "Revision number", rolled_back_to_number: "Back to revision number", new_number: "New revision number", hits: "Places found", feature_id: "Feature", message: "Message", retryable: "Can be retried" };
const ID_KEY = /(^|_)(id|ids|hash|sha256)$/;
const NOT_AN_ID = new Set(["feature_id", "pack_id"]); // names a person reads
const ID_VALUE = /^(?:[a-z]+_[0-9a-f]{32}|[0-9a-f]{64})$/;
const CODE = /^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$/;

const last = (path: string[]) => path[path.length - 1]!;
const word = (path: string[], v: unknown): string =>
  typeof v === "boolean" ? (v ? "yes" : "no") : /status$/.test(last(path)) && CHECK_WORD[String(v)] ? CHECK_WORD[String(v)]! : String(v);
const labelOf = (path: string[]): string => {
  const text = FIELD[last(path)] ?? humanize(last(path));
  if (path.length === 2 && path[0] === "error") return text;
  return path.length > 1 ? `${path.slice(0, -1).map(humanize).join(", ")}: ${text}` : text;
};

/** A plan is long and the chat shows it whole: here its size, its values, and everything that was assumed or is limited. The rest is in the details. */
function planFacts(plan: Record<string, unknown>): Fact[] {
  const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
  const values = (list(plan.parameters) as { name: string; value: number | null; unit: string; source: string; confirmed: boolean }[])
    .map((p) => `${humanize(p.name)} ${p.value ?? "not set"}${p.value !== null && p.unit && p.unit !== "count" ? ` ${p.unit}` : ""}${p.source === "default" || !p.confirmed ? " (assumed)" : ""}`);
  return [
    { label: "Document", value: String(plan.document_name ?? "") },
    { label: "Plan", value: String(plan.summary ?? "") },
    { label: "Steps", value: String(list(plan.steps).length) },
    { label: "Values", value: values.join(", ") },
    { label: "Assumptions", value: list(plan.assumptions).join("; ") },
    { label: "Limitations", value: list(plan.limitations).join("; ") },
  ].filter((f) => f.value);
}

/** The values of an event: `shown` without a click, `folded` for ids, hashes, codes, empty values and what the sentence already says. */
export function eventFacts(kind: string, data: Record<string, unknown>): { shown: Fact[]; folded: Fact[] } {
  const shown: Fact[] = [];
  const folded: Fact[] = [];
  const said = isKnownEvent(kind) ? { approval_decided: "decision", operation_attempt: "ok", run_finished: "status", validation: "status" }[kind] : undefined;
  const add = (path: string[], v: unknown, hide: boolean): void => {
    const key = last(path);
    const fact = { label: labelOf(path), value: word(path, v) };
    if (v === null || v === undefined || v === "") folded.push({ ...fact, value: "empty" });
    else if (Array.isArray(v) && v.every((x) => typeof x !== "object" || x === null)) {
      const ids = (ID_KEY.test(key) && !NOT_AN_ID.has(key)) || (v.length > 0 && v.every((x) => ID_VALUE.test(String(x))));
      (hide || ids || v.length === 0 ? folded : shown).push({ ...fact, value: v.length ? v.join(", ") : "none" });
    } else if (typeof v === "object") {
      const inner = Array.isArray(v) ? v.map((x, i) => [String(i + 1), x] as const) : Object.entries(v);
      if (inner.length === 0) folded.push({ ...fact, value: "none" });
      for (const [k, x] of inner) add([...path, k], x, hide);
    } else if (typeof v === "string" && CODE.test(v) && (/code$/.test(key) || ERROR_HELP[v])) {
      if (ERROR_HELP[v] && !hide) shown.push({ label: "Reason", value: ERROR_HELP[v].why });
      folded.push(fact);
    } else (hide || (path.length === 1 && key === said) || (ID_KEY.test(key) && !NOT_AN_ID.has(key)) || ID_VALUE.test(String(v)) ? folded : shown).push(fact);
  };
  for (const [key, v] of Object.entries(data)) {
    const plan = kind === "plan_created" && key === "plan" && typeof v === "object" && v !== null && !Array.isArray(v);
    if (plan) shown.push(...planFacts(v as Record<string, unknown>));
    add([key], v, plan);
  }
  return { shown, folded };
}
