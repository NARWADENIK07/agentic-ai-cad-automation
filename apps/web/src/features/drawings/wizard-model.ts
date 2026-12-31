/** Pure helpers for the create wizard (F33 web step 4). No React, no network. No value is ever filled in for a person. */
import type { DrawingOptions, DrawingRequest, Projection, Proposal, Standard, ViewRequest } from "../../services/drawing-create-api";
import type { ApiError } from "../../services/api";
import type { JobEvent } from "../../services/chat-api";
import { PROCESS_LEFT_AFTER_TIMEOUT, processLeftText } from "../../services/process-left";
import { revisionTag } from "../artifacts/model";
import { PROJECTION_LABEL, fieldLabel } from "./model";

export const STEPS = ["Part revision", "Standard and projection", "Sheet and scale", "Views", "Title block and notes", "Summary"] as const;
export const DIRECTIONS = ["front", "top", "left", "right", "isometric"] as const;
export type Direction = (typeof DIRECTIONS)[number];
/** The server reads these from the part, so a person is not asked for them. */
export const FILLED_BY_SERVER = new Set(["source_revision", "source_part", "source_sha256"]);
export const NOT_SPECIFIED = "Not specified";

export interface Form {
  revision: string;
  standard: Standard;
  /** `null` until a person or the suggestion of the server has set it. */
  projection: Projection | null;
  sheet: string;
  scale: "auto" | number;
  directions: Direction[];
  /** `null`: the app's proposal, until the person changes it. */
  hidden: boolean | null;
  /** Keys (`proposalKey`) of the proposed sections and details a person has checked. */
  picked: string[];
  /** Radius of the enlarged area, as typed, per detail. */
  radius: Record<string, string>;
  drawingName: string | null;
  fields: Record<string, string>;
  notes: string[];
}

export const emptyForm = (revision: string): Form => ({
  revision, standard: "ISO", projection: null, sheet: "A3", scale: "auto", directions: ["front", "top", "left", "isometric"],
  hidden: null, picked: [], radius: {}, drawingName: null, fields: {}, notes: [],
});

export const projectionOf = (form: Form, options: DrawingOptions): Projection => {
  const standard = options.standards.find((s) => s.id === form.standard);
  if (form.projection && standard?.projections.includes(form.projection)) return form.projection;
  return standard?.suggested_projection ?? "third_angle";
};

/** Stays the same when the sheet or the standard changes, so a choice is kept when the options are read again. */
export const proposalKey = (p: Proposal): string => [p.kind, p.feature ?? "", (p.params.cut as { axis?: string } | undefined)?.axis ?? p.params.direction ?? ""].join(":");

/** Sections and details to list. A proposed plain view is one of the views above them, shown there with its reason. */
export const extraProposals = (o: DrawingOptions): Proposal[] => o.proposed.proposals.filter((p) => p.kind === "section" || p.kind === "detail");
export const viewReason = (o: DrawingOptions, direction: string): string | null => o.proposed.proposals.find((p) => p.kind === "view" && p.params.direction === direction)?.reason ?? null;
export const hiddenProposal = (o: DrawingOptions): Proposal | undefined => o.proposed.proposals.find((p) => p.kind === "hidden_lines");
export const showsHidden = (form: Form, o: DrawingOptions): boolean => form.hidden ?? hiddenProposal(o)?.params.default === true;

/** Why a proposal cannot be checked now, or `null`. */
export function blockedBy(p: Proposal, form: Form): string | null {
  if (p.status === "needs_input") return `Needs: ${p.missing.map((m) => fieldLabel(m.replaceAll(".", " ")).toLowerCase()).join(", ") || "more input"}`;
  if (p.base_view && !form.directions.includes(p.base_view as Direction)) return `Needs the ${p.base_view} view`;
  return null;
}

/** The checked proposals that can be drawn, in the order of the list. */
export const chosen = (form: Form, o: DrawingOptions): Proposal[] => extraProposals(o).filter((p) => form.picked.includes(proposalKey(p)) && blockedBy(p, form) === null);

/** A reason of the server as a sentence of its own. One that starts with an id, such as `hole_2`, stays as it is. */
export const sentence = (text: string): string => (/^[a-z]+_/.test(text) ? text : text.charAt(0).toUpperCase() + text.slice(1));

/** A note is one line of the sheet: a line break that is typed or pasted becomes a space. */
export const oneLine = (text: string): string => text.replace(/\s*[\r\n]+\s*/g, " ");

export function parseLength(text: string | undefined): number | null {
  const clean = (text ?? "").trim().replace(",", ".");
  return /^\d+(\.\d+)?$/.test(clean) && Number(clean) > 0 ? Number(clean) : null;
}

export function buildViews(form: Form, o: DrawingOptions): ViewRequest[] {
  const hidden = showsHidden(form, o);
  const views: ViewRequest[] = DIRECTIONS.filter((d) => form.directions.includes(d)).map((d) => ({
    id: d, kind: d === "isometric" ? "isometric" : "orthographic", direction: d, show_hidden: hidden && d !== "isometric",
  }));
  chosen(form, o).forEach((p, i) => {
    const label = String.fromCharCode(65 + i);
    const common = { show_hidden: false, base_view: p.base_view!, label };
    if (p.kind === "section") views.push({ id: `sec_${label.toLowerCase()}`, kind: "section", ...common, cut: p.params.cut as { axis: string; feature: string } });
    else views.push({ id: `det_${label.toLowerCase()}`, kind: "detail", ...common, anchor: String(p.params.anchor), scale: Number(p.params.scale), radius_mm: parseLength(form.radius[proposalKey(p)])! });
  });
  return views;
}

export const askedFields = (o: DrawingOptions) => ({
  required: o.title_block.required.filter((f) => !FILLED_BY_SERVER.has(f)),
  optional: o.title_block.optional.filter((f) => !FILLED_BY_SERVER.has(f) && f !== "general_tolerance"),
});

/** What is wrong in a step, by the id of the field. Empty: the step is complete. */
export function problems(step: number, form: Form, o: DrawingOptions): Record<string, string> {
  const out: Record<string, string> = {};
  if (step === 3) {
    if (form.directions.length === 0) out.views = "Choose at least one view.";
    for (const p of chosen(form, o)) {
      if (p.kind === "detail" && parseLength(form.radius[proposalKey(p)]) === null) out[`radius:${proposalKey(p)}`] = "Enter the radius in mm, a number above 0.";
    }
    if (buildViews(form, o).length > 12) out.views = "A sheet can have at most 12 views.";
  }
  if (step === 4) {
    for (const f of askedFields(o).required) if (!form.fields[f]?.trim()) out[f] = `${fieldLabel(f)} is required.`;
    form.notes.forEach((n, i) => { if (!n.trim()) out[`note:${i}`] = "Write the note or remove it."; });
  }
  if (step === 5 && !(form.drawingName ?? o.drawing_name).trim()) out.drawing_name = "The drawing needs a name.";
  return out;
}

export const firstBadStep = (form: Form, o: DrawingOptions): number => STEPS.findIndex((_, i) => Object.keys(problems(i, form, o)).length > 0);

export function buildRequest(form: Form, o: DrawingOptions): DrawingRequest {
  const fields: Record<string, string> = { general_tolerance: form.fields.general_tolerance ?? NOT_SPECIFIED };
  for (const f of [...askedFields(o).required, ...askedFields(o).optional]) if (form.fields[f]?.trim()) fields[f] = form.fields[f].trim();
  return {
    drawing_name: (form.drawingName ?? o.drawing_name).trim(), revision_id: form.revision, standard: form.standard, projection: projectionOf(form, o),
    sheet: form.sheet, scale: form.scale, views: buildViews(form, o), title_block: fields, notes: form.notes.map((n) => n.trim()),
  };
}

export const sizeText = (size: [number, number, number] | null): string | null => (size ? `${size.map((n) => Number(n.toFixed(2))).join(" × ")} mm` : null);

/** What a sheet leaves out of a part with many holes, or `null`. */
export function holeWarning(part: DrawingOptions["part"]): string | null {
  const lines = [];
  if (part.hole_count > part.holes_dimensioned_max) lines.push(`The part has ${part.hole_count} holes. A drawing gives dimensions for at most ${part.holes_dimensioned_max} holes. The page of the drawing lists the ones without dimensions.`);
  if (part.holes_truncated) lines.push(`Only ${part.holes_truncated.measured} of ${part.holes_truncated.total} holes were measured for the side they open to.`);
  return lines.join(" ") || null;
}

export function summaryRows(form: Form, o: DrawingOptions): [string, string][] {
  const views = buildViews(form, o).map((v) => (v.label ? `${v.kind} ${v.label}` : v.direction!));
  const scale = o.scales.find((s) => typeof s === "object" && s.value === form.scale);
  return [
    ["Part", `${o.source.document}, revision ${revisionTag(o.source.revision_number)}`],
    ["Standard", `${form.standard}, ${PROJECTION_LABEL[projectionOf(form, o)]} projection`],
    ["Sheet", `${form.sheet}, scale ${typeof scale === "object" ? scale.label : "chosen by the app"}`],
    ["Views", views.join(", ")],
    ["Hidden edges", showsHidden(form, o) ? "Shown" : "Not shown"],
    ["General tolerance", form.fields.general_tolerance ?? NOT_SPECIFIED],
    ["Notes", form.notes.map((n, i) => `${i + 1}. ${n.trim()}`).join("\n") || "None"],
  ];
}

/** 429 and 504 of a request that measures the part have a text of their own. */
export const measuringText = (e: ApiError): string | null => (e.status === 429 ? "Other parts are being measured right now." : e.message === PROCESS_LEFT_AFTER_TIMEOUT ? e.message : e.status === 504 ? "Measuring the part took too long and was stopped." : null);

const STAGE_LABEL: Record<string, string> = {
  source: "Reading the part", layout: "Planning the sheet", sheet: "Making the sheet", views: "Drawing the views", sections: "Cutting the sections", details: "Drawing the details",
  dimensions: "Adding the dimensions", annotations: "Adding center marks and notes", title_block: "Filling the title block", export: "Checking the drawing", save: "Saving",
};

export interface Progress { state: "waiting" | "running" | "completed" | "failed" | "cancelled"; text: string; step: number; steps: number }
export const WAITING: Progress = { state: "waiting", text: "Waiting for a free worker", step: 0, steps: 0 };

export function onEvent(now: Progress, e: Pick<JobEvent, "type" | "payload">): Progress {
  if (e.type === "progress" && typeof e.payload.step === "number") {
    const node = String(e.payload.node ?? "");
    return { state: "running", text: STAGE_LABEL[node] ?? fieldLabel(node), step: e.payload.step, steps: Number(e.payload.steps) };
  }
  if (e.type === "completed") return { ...now, state: "completed", text: "The drawing is saved." };
  if (e.type === "cancelled") return { ...now, state: "cancelled", text: processLeftText(e.payload) ?? "Cancelled. No drawing was saved." };
  if (e.type === "failed") return { ...now, state: "failed", text: String((e.payload.error as { message?: string } | undefined)?.message ?? "The drawing could not be made.") };
  return now;
}
