/** Pure logic for the automation screens (F27): value checks, the item table, who may confirm, labels. No React, no network. */
import { formatQuantity } from "../chat/model";
import { formatWhen } from "../workspace/model";
import type { BatchState, BatchView, ItemState, WorkflowParam } from "../../services/automation-api";

export const MAX_ITEMS = 200;

/** Engineers run workflows and create batches; only reviewers, admins and owners confirm one (ADR D-038 D-2). The server checks too. */
export const canRunWorkflow = (role: string | null | undefined): boolean => ["engineer", "admin", "owner"].includes(role ?? "");
export const canConfirmBatch = (role: string | null | undefined): boolean => ["reviewer", "admin", "owner"].includes(role ?? "");

export const CANNOT_RUN = "Your role can look at workflows but not run them. Ask an engineer or an admin.";
/** Said on every run and batch. Never folded (F59, rule 3). */
export const NOT_CERTIFIED = "Geometric checks only. This does not certify the design.";
const RESULT: Record<string, string> = { pass: "Checks passed", warn: "Checks have a warning", fail: "Checks failed", unmeasured: "Not measured", none: "Not validated" };
/** The result of the checks in words. One we do not know stays as it is. */
export const resultText = (status: string | null | undefined): string => (Object.hasOwn(RESULT, status ?? "none") ? RESULT[status ?? "none"]! : status!);

/** Two decimals as in the chat, but never a rounded number: a person approves what will be built. */
export function exactQuantity(value: number | null, unit: string | null): string {
  if (value !== null && Number(value.toFixed(2)) !== value) return unit && unit !== "count" ? `${value} ${unit}` : String(value);
  return formatQuantity(value, unit ?? "");
}

export interface Checked {
  values: Record<string, number>;
  errors: Record<string, string>;
}

/** Turn typed text into numbers. A blank field uses the workflow's own default; with none it is an error (nothing is invented). */
export function checkValues(params: WorkflowParam[], raw: Record<string, string>): Checked {
  const values: Record<string, number> = {};
  const errors: Record<string, string> = {};
  for (const p of params) {
    const text = (raw[p.id] ?? "").trim();
    if (text === "") {
      if (p.default === null) errors[p.id] = "Needed to continue.";
      else values[p.id] = p.default;
      continue;
    }
    const n = Number(text.replace(",", "."));
    if (!Number.isFinite(n)) errors[p.id] = "Enter a number.";
    else if (p.min !== null && n < p.min) errors[p.id] = `At least ${p.min}${p.unit ? ` ${p.unit}` : ""}.`;
    else if (p.max !== null && n > p.max) errors[p.id] = `At most ${p.max}${p.unit ? ` ${p.unit}` : ""}.`;
    else values[p.id] = n;
  }
  return { values, errors };
}

/** Only what a person typed, for a plan or a run: the server fills a blank one with its default and marks it as assumed (D-101). */
export const typedValues = (checked: Checked, raw: Record<string, string>): Record<string, number> =>
  Object.fromEntries(Object.entries(checked.values).filter(([id]) => (raw[id] ?? "").trim() !== ""));

export const bounds = (p: WorkflowParam): string => {
  const unit = p.unit ? ` ${p.unit}` : "";
  const lo = p.min === null ? "" : `${p.min}`;
  const hi = p.max === null ? "" : `${p.max}`;
  return lo || hi ? `${lo}–${hi}${unit}` : unit.trim();
};

export interface ParsedTable {
  rows: Record<string, string>[];
  error: string | null;
}

/** A pasted table (tab, comma or semicolon separated). The first line names parameter ids; unknown columns are refused. */
export function parseTable(text: string, params: WorkflowParam[]): ParsedTable {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (lines.length < 2) return { rows: [], error: "Paste a header line with parameter ids and at least one row." };
  const split = (l: string) => l.split(/\t|;|,(?!\d{3}\b)/).map((c) => c.trim());
  const header = split(lines[0]!);
  const known = new Set(params.map((p) => p.id));
  const bad = header.find((h) => !known.has(h));
  if (bad !== undefined) return { rows: [], error: `“${bad}” is not a parameter of this workflow.` };
  if (new Set(header).size !== header.length) return { rows: [], error: "A column appears twice." };
  if (lines.length - 1 > MAX_ITEMS) return { rows: [], error: `A batch has at most ${MAX_ITEMS} items.` };
  const rows: Record<string, string>[] = [];
  for (const [i, line] of lines.slice(1).entries()) {
    const cells = split(line);
    if (cells.length !== header.length) return { rows: [], error: `Row ${i + 1} has ${cells.length} values, the header has ${header.length}.` };
    rows.push(Object.fromEntries(header.map((h, k) => [h, cells[k]!])));
  }
  return { rows, error: null };
}

export interface CheckedItems {
  items: { values: Record<string, number> }[];
  /** Row index (0-based) to parameter id to message. */
  errors: Record<number, Record<string, string>>;
  ok: boolean;
}

export function checkItems(params: WorkflowParam[], rows: Record<string, string>[]): CheckedItems {
  const items: { values: Record<string, number> }[] = [];
  const errors: Record<number, Record<string, string>> = {};
  rows.forEach((row, i) => {
    const c = checkValues(params, row);
    items.push({ values: c.values });
    if (Object.keys(c.errors).length) errors[i] = c.errors;
  });
  return { items, errors, ok: rows.length >= 1 && rows.length <= MAX_ITEMS && Object.keys(errors).length === 0 };
}

export const BATCH_LABEL: Record<BatchState, string> = {
  awaiting_confirmation: "Waiting for confirmation",
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  completed_with_errors: "Completed with errors",
  failed: "Failed",
  cancelled: "Cancelled",
};
export const BATCH_TONE: Record<BatchState, "neutral" | "selected" | "warning" | "success" | "danger"> = {
  awaiting_confirmation: "warning",
  queued: "neutral",
  running: "selected",
  completed: "success",
  completed_with_errors: "warning",
  failed: "danger",
  cancelled: "neutral",
};
export const ITEM_LABEL: Record<ItemState, string> = { queued: "Queued", running: "Running", completed: "Completed", failed: "Failed", cancelled: "Cancelled", skipped: "Skipped" };
export const ITEM_TONE: Record<ItemState, "neutral" | "selected" | "warning" | "success" | "danger"> = {
  queued: "neutral", running: "selected", completed: "success", failed: "danger", cancelled: "neutral", skipped: "neutral",
};

const OPEN: ReadonlySet<BatchState> = new Set<BatchState>(["awaiting_confirmation", "queued", "running"]);
export const batchOpen = (s: BatchState): boolean => OPEN.has(s);
/** Polling is only needed once the batch has been confirmed and until it finishes. */
export const batchLive = (s: BatchState): boolean => s === "queued" || s === "running";

/** "3 of 5 finished · 1 failed" from the per-item counts. */
export function progressLine(b: Pick<BatchView, "counts" | "item_count">): string {
  const c = b.counts;
  if (!c || !b.item_count) return "";
  const done = c.completed + c.failed + c.cancelled + c.skipped;
  const parts = [`${done} of ${b.item_count} finished`];
  if (c.failed) parts.push(`${c.failed} failed`);
  if (c.skipped) parts.push(`${c.skipped} skipped`);
  if (c.cancelled) parts.push(`${c.cancelled} cancelled`);
  return parts.join(" · ");
}

/** The confirm button stays disabled until the exact item count is typed. */
export const countMatches = (typed: string, itemCount: number): boolean => /^\d+$/.test(typed.trim()) && Number(typed.trim()) === itemCount;

/** Local date-time input value to an ISO time with a zone, or `null` when blank or not a time. */
export function runAtIso(local: string): string | null {
  if (!local) return null;
  const t = new Date(local);
  return Number.isNaN(t.getTime()) ? null : t.toISOString();
}

/** A batch by the name of its workflow. Without one (deleted, not loaded) by its date. */
export const batchName = (workflow: string | undefined, createdAt: string): string => workflow ?? `Batch from ${formatWhen(createdAt)}`;

/** `Plate length 120.00 mm · …`. A value whose parameter is not known keeps its id, without a unit. One that is not stored at all gets the default of the workflow when it runs, so it is shown as assumed. */
export function valueLine(values: Record<string, number>, params: WorkflowParam[]): string {
  const stored = Object.entries(values).map(([id, v]) => {
    const p = params.find((x) => x.id === id);
    return p ? `${p.label} ${exactQuantity(v, p.unit)}` : `${id} ${v}`;
  });
  const assumed = params.filter((p) => !Object.hasOwn(values, p.id) && p.default !== null).map((p) => `${p.label} ${exactQuantity(p.default, p.unit)} (assumed default)`);
  return [...stored, ...assumed].join(" · ");
}

export function download(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
