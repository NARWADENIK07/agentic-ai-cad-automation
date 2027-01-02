/** Pure helpers and types for the chat workspace. No React, no network. */
import type { Decision, DrawingGate } from "../../services/intake-api";
import type { Answer } from "../../services/knowledge-api";
import type { Check, Plan, PlanParameter, PlanStep, PublicError, Question, Report, Approval } from "../../services/chat-api";
import { valuesLeftOut } from "./step-values";

export interface StepNode {
  key: string;
  label: string;
  at: string;
}

export interface Operation {
  step: number;
  operation: string;
  description: string;
  params: string[];
  /** Values that the description leaves out; they stay visible (F59). */
  values: string[];
  status: "done" | "failed" | "not_run";
  attempts: number;
}

/** The drawing a request was sent with (F34). */
export interface AttachedDrawing {
  id: string;
  name: string;
  deleted: boolean;
}

export type ChatItem =
  | { id: string; kind: "user"; text: string; drawing?: AttachedDrawing | null }
  | { id: string; kind: "drawing"; requestId: string; drawingId: string | null; deleted: boolean; gate: DrawingGate; state: "open" | "busy" | "sent" | "cancelled"; sent: Decision[] | null }
  | { id: string; kind: "assistant"; text: string; animate: boolean }
  | { id: string; kind: "steps"; nodes: StepNode[]; operations: Operation[]; open: boolean; startedAt: string; endedAt: string | null; live: boolean }
  | { id: string; kind: "clarification"; requestId: string; questions: Question[]; answered: Record<string, string> | null }
  | { id: string; kind: "plan"; requestId: string; proposedBy?: string | null; approval: Approval; decision: "pending" | "approved" | "rejected" | "edited"; drawing?: AttachedDrawing | null }
  | { id: string; kind: "validation"; report: Report; tolerances: Record<string, { tolerance: number; unit: string | null }> }
  | { id: string; kind: "answer"; answer: Answer }
  | { id: string; kind: "error"; error: PublicError; retryText: string | null };

/** Labels for the graph nodes shown in the tool-step row. */
export const NODE_LABEL: Record<string, string> = {
  classify_intent: "Read the request",
  answer_question: "Looked in your documents",
  confirm_drawing: "Took over your decisions about the drawing",
  extract_requirements: "Extracted the dimensions",
  validate_requirements: "Checked what is missing",
  clarify: "Asked a question",
  build_cad_ir: "Built the design model",
  plan: "Wrote the plan",
  capability_check: "Checked the CAD system supports it",
  policy_check: "Checked whether approval is needed",
  approval: "Waited for approval",
  execute: "Ran the operations",
  recover: "Retried a step",
  inspect: "Inspected the result",
  validate_model: "Measured the result",
  artifacts: "Saved the revision",
  report: "Wrote the report",
};

export const RISK_LABEL = { read: "Reads only", low: "Low risk", modify: "Changes an existing document", high: "High risk" } as const;

const QUESTION_LEAD = "I need one more thing to continue.";

export const COPY = {
  clarifyLead: (n: number) => (n === 1 ? QUESTION_LEAD : `I need ${n} more things to continue.`),
  checkDrawing: "Check the values read from the drawing.",
  planReady: "The plan is ready. Review it, then approve it to run.",
  stopped: "Stopped. Nothing further was run.",
  rejected: "Rejected. Nothing was run.",
  cancelledClarify: "Cancelled. Nothing was run.",
  nothingLoaded: "No message of this conversation could be loaded. It may belong to another project, or the project has more requests than the server lists.",
};

/** `120.00 mm`: value and unit, always (DESIGN_SYSTEM section 6). Counts have no unit. */
export function formatQuantity(value: number | null, unit: string): string {
  if (value === null) return "not set";
  const text = unit === "" || unit === "count" ? String(value) : value.toFixed(2);
  return unit && unit !== "count" ? `${text} ${unit}` : text;
}

type Quantity = { value: number; unit: string };
const isQuantity = (v: unknown): v is Quantity =>
  typeof v === "object" && v !== null && typeof (v as Quantity).value === "number" && typeof (v as Quantity).unit === "string";

/** One flat `key: value` line per parameter of an operation; nested shapes are summarised, never dumped. */
export function paramLines(params: Record<string, unknown>): string[] {
  const lines: string[] = [];
  for (const [key, v] of Object.entries(params)) {
    if (v === null || v === undefined) continue;
    if (isQuantity(v)) lines.push(`${key}: ${formatQuantity(v.value, v.unit)}`);
    else if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") lines.push(`${key}: ${String(v)}`);
    else if (Array.isArray(v)) lines.push(`${key}: ${v.length} ${v.length === 1 ? "item" : "items"}`);
    else if (typeof v === "object") {
      const inner = Object.entries(v as Record<string, unknown>).filter(([, x]) => typeof x === "string" || typeof x === "number");
      lines.push(`${key}: ${inner.map(([k, x]) => `${k} ${String(x)}`).join(", ") || "set"}`);
    }
  }
  return lines;
}

export type Provenance = { label: string; tone: "neutral" | "warning"; assumed: boolean };

/** The provenance chip of a parameter (DESIGN_SYSTEM section 6). An unconfirmed parameter is never shown as user-given. */
export function provenance(p: PlanParameter, fromDrawing = false): Provenance {
  if (p.source === "default" || !p.confirmed) return { label: "Assumed", tone: "warning", assumed: true };
  if (p.source === "user") return { label: "You specified", tone: "neutral", assumed: false };
  if (p.source === "extracted" && fromDrawing) return { label: "Confirmed by you from the drawing", tone: "neutral", assumed: false };
  if (p.source === "extracted") return { label: "Extracted from your message", tone: "neutral", assumed: false };
  return { label: "Derived", tone: "neutral", assumed: false };
}

/** Parameter ids that must be confirmed by the user before Approve is enabled. */
export function assumedIds(plan: Plan): string[] {
  return plan.parameters.filter((p) => provenance(p).assumed).map((p) => p.id);
}

/** Approve is allowed when every assumed parameter has been confirmed in the card. */
export function canApprove(plan: Plan, confirmed: ReadonlySet<string>): boolean {
  return assumedIds(plan).every((id) => confirmed.has(id));
}

/** A new shape that came from a draft (F39). Plates, boxes and cylinders have intents of their own. */
export const isWholePart = (plan: Plan): boolean => plan.intent === "create_part";

/** What the card asks a person to tick: the ids of assumed values, or for a whole part each sentence of an assumption by its place. */
export function requiredTicks(plan: Plan): string[] {
  return isWholePart(plan) && plan.assumptions.length > 0 ? plan.assumptions.map((_, i) => `assumption-${i}`) : assumedIds(plan);
}

/** What a line of the plan says: a number with its unit, or the person's words. */
export const shownValue = (p: PlanParameter): string => (p.value === null && p.text ? p.text : formatQuantity(p.value, p.unit));

/** Lines that the Edit window offers. In a whole part a calculated line, and the turn of a full circle, would be passed over by the agent without a word. */
export function editable(plan: Plan): PlanParameter[] {
  return isWholePart(plan) ? plan.parameters.filter((p) => p.source !== "derived" && !p.id.endsWith("_full_circle")) : plan.parameters;
}

/** Operations of a finished run, joined with the plan steps for the timeline. */
export function buildOperations(report: Report | null, plan: Plan | null): Operation[] {
  const steps: PlanStep[] = plan?.steps ?? [];
  const failedStep = report?.error ? report.executed.length : -1;
  // A change is applied as a whole by the change service, so it is not in `executed` (CH-8-RAN-LABEL).
  const applied = report?.change?.status === "applied";
  const done = new Map<number, { operation: string; attempts: number }>();
  for (const e of report?.executed ?? []) done.set(e.step, { operation: e.operation, attempts: e.attempt });
  const rows: Operation[] = steps.map((s) => ({
    step: s.step,
    operation: s.operation,
    description: s.description,
    params: paramLines(s.params),
    values: valuesLeftOut(s, steps),
    status: applied || done.has(s.step) ? "done" : s.step === failedStep ? "failed" : "not_run",
    attempts: done.get(s.step)?.attempts ?? 0,
  }));
  if (rows.length === 0 && report) {
    return report.executed.map((e, i) => ({ step: e.step, operation: e.operation, description: report.plan.steps[i] ?? e.operation, params: [], values: [], status: "done", attempts: e.attempt }));
  }
  return rows;
}

export function durationSeconds(from: string, to: string | null): number | null {
  if (!to) return null;
  const ms = Date.parse(to) - Date.parse(from);
  return Number.isFinite(ms) && ms >= 0 ? ms / 1000 : null;
}

export function stepsSummary(item: Extract<ChatItem, { kind: "steps" }>): string {
  const all = item.operations.length;
  if (all > 0) {
    const ran = item.operations.filter((o) => o.status === "done").length;
    const word = (n: number, one: string) => (n === 1 ? one : `${one}s`);
    if (isChange(item.operations)) return ran === all ? `Applied ${ran} ${word(ran, "change")}` : `The ${word(all, "change")} ${all === 1 ? "was" : "were"} not applied`;
    return ran === all ? `${ran} ${word(ran, "step")} done` : `${ran} of ${all} steps done`;
  }
  if (item.live) return "Working…";
  return `${item.nodes.length} ${item.nodes.length === 1 ? "step" : "steps"}`;
}

/** The change service applies all changes together or none, so no single one of them is to blame. */
const isChange = (operations: Operation[]): boolean => operations.every((o) => o.operation === "modify_parameter");

/** The failed step in words, for the closed row. */
export function failedStep(operations: Operation[]): string | null {
  const i = isChange(operations) ? -1 : operations.findIndex((o) => o.status === "failed");
  return i < 0 ? null : `Step ${i + 1} failed: ${operations[i]!.description}`;
}

const num = (n: number): string => (Number.isInteger(n) ? String(n) : n.toFixed(2));
const fmt = (v: Check["expected"]): string =>
  v === null || v === undefined ? "—"
  : Array.isArray(v) ? `(${v.map((n) => (typeof n === "number" ? n.toFixed(2) : String(n))).join(", ")})`
  : typeof v === "number" ? num(v)
  : typeof v === "boolean" ? (v ? "yes" : "no")
  : String(v);
export const formatCheckValue = fmt;

export function checkLabel(id: string): string {
  const known: Record<string, string> = {
    exp_bbox_x: "Length (X)", exp_bbox_y: "Width (Y)", exp_bbox_z: "Height (Z)", exp_solid_count: "Solid count",
    exp_hole_count: "Hole count", exp_hole_diameter: "Hole diameter", mock_recorded: "Operations recorded",
  };
  const hit = known[id] ?? known[`exp_${id}`];
  if (hit) return hit;
  const hole = /^hole_(\d+)_center$/.exec(id);
  if (hole) return `Hole ${hole[1]} center`;
  return id.replace(/^exp_/, "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/** Why a code failed, in one line, and what to do next (DESIGN_SYSTEM section 8). The server's message stays the headline. */
export const ERROR_HELP: Record<string, { why: string; next: string }> = {
  RATE_LIMITED: { why: "A limit of this project or server is reached.", next: "Wait until it starts again, or ask a project admin." },
  LLM_UNAVAILABLE: { why: "The model did not answer.", next: "Check that the model server is running, then retry." },
  LLM_OUTPUT_INVALID: { why: "The model answered in a form the app cannot use.", next: "Retry, or rephrase the request with explicit dimensions." },
  SESSION_UNAVAILABLE: { why: "The CAD system is not connected.", next: "Start it, then retry." },
  EXECUTION_TIMEOUT: { why: "A CAD step took longer than its time limit.", next: "Retry. If it repeats, simplify the part." },
  EXECUTION_FAILED: { why: "A CAD step failed.", next: "Review the plan, then retry." },
  CAPABILITY_UNSUPPORTED: { why: "The connected CAD system cannot do this yet.", next: "Change the request or pick another CAD system." },
  APPROVAL_REQUIRED: { why: "The plan changed after you saw it.", next: "Review the new plan, then approve it." },
  VALIDATION_FAILED: { why: "The result did not match the plan.", next: "Review the checks, then edit the plan." },
  PERMISSION_DENIED: { why: "Your role does not allow this.", next: "Ask a project owner for access." },
  AUTHENTICATION_REQUIRED: { why: "Your session ended.", next: "Sign in again." },
};

/** Cases of `CAPABILITY_UNSUPPORTED` that are the studio's limit; another CAD system would not help (D-082). */
const STUDIO_LIMIT = "This is a limit of the studio, not of the CAD system.";
const SHAPE_HELP = new Map([
  ["unsupported_shape", { why: STUDIO_LIMIT, next: "Describe one of the shapes above, with its dimensions." }],
  ["no_shape_named", { why: STUDIO_LIMIT, next: "Name the shape you want, with its dimensions." }],
]);

export function errorHelp(error: PublicError): { why: string; next: string } {
  const shape = error.code === "CAPABILITY_UNSUPPORTED" ? SHAPE_HELP.get(error.reason ?? "") : undefined;
  return shape ?? ERROR_HELP[error.code] ?? { why: "The app has no explanation for this error.", next: error.retryable ? "Retry in a moment." : "Change the request, then try again." };
}

/** Tolerance by check id, from the plan's expectations (the report itself does not carry it). */
export function tolerancesOf(plan: Plan | null): Record<string, { tolerance: number; unit: string | null }> {
  const out: Record<string, { tolerance: number; unit: string | null }> = {};
  for (const e of plan?.expectations ?? []) if (e.tolerance !== null) out[e.id] = { tolerance: e.tolerance, unit: e.unit };
  return out;
}

/** Step ids this step builds on: any string parameter that names an earlier feature. */
export function dependsOn(step: PlanStep, steps: PlanStep[]): string[] {
  const ids = new Set(steps.filter((s) => s.step < step.step).map((s) => s.feature_id));
  return [...new Set(Object.values(step.params).filter((v): v is string => typeof v === "string" && ids.has(v)))];
}

/** The CAD system by name; one the app does not know keeps its id. */
const ADAPTER_LABEL: Record<string, string> = { freecad: "FreeCAD", freecad_live: "Open FreeCAD window", bridge: "CAD bridge on your computer", onshape: "Onshape", mock: "Simulated CAD" };
export const adapterLabel = (id: string): string => ADAPTER_LABEL[id] ?? id;

export const humanize = (s: string): string => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
