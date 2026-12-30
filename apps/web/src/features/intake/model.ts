/** Pure state of the confirmation card (F34). No React, no network. Values are sent in millimetres. */
import type { Decision, DrawingGate, DrawingItem, PlateField } from "../../services/intake-api";

export const MM_PER_INCH = 25.4;

export const FIELD_LABEL: Record<PlateField, string> = {
  plate_length: "Plate length",
  plate_width: "Plate width",
  plate_thickness: "Plate thickness",
  hole_diameter: "Hole diameter",
};

/** What a value may be used for. A radius has no role: taken as a diameter it would be half the size. */
export const ROLES: Record<DrawingItem["kind"], PlateField[]> = {
  length: ["plate_length", "plate_width", "plate_thickness", "hole_diameter"],
  diameter: ["hole_diameter"],
  radius: [],
};

const REASON: Record<string, string> = {
  low_confidence: "The text was hard to read",
  diameter_symbol_suspected: "The diameter sign may be missing",
  merged_labels: "Two labels may have been read as one",
  stray_glyph: "An extra character was read",
  unit_unknown: "The unit is not known",
  role_guess: "What this value is for is a guess",
  role_proposed: "What this value is for was proposed by a model",
  duplicate_role: "Another value was read for the same dimension",
};
export const reasonText = (reason: string): string => REASON[reason] ?? "Check this value on the drawing";

export type Unit = "mm" | "in";
export type Choice = "accept" | "correct" | "reject";

/** What the person has entered for one value. `field` undefined: as read. `value`: typed text, in the sheet's unit. */
export interface Draft {
  choice?: Choice;
  value?: string;
  field?: PlateField;
}
export type Drafts = Readonly<Record<string, Draft>>;

export const mm = (value: number): string => `${value.toFixed(2)} mm`;

/** `Ø 6.00 mm`, `R 4.00 mm`, `80.00 mm`. */
export const sizeOf = (item: DrawingItem, value: number): string => `${item.kind === "diameter" ? "Ø " : item.kind === "radius" ? "R " : ""}${mm(value)}`;

/** A value for the closed line of the other values: its size, or what was read when it has no number. */
export const readAs = (item: DrawingItem): string => (item.value_mm === null ? `“${item.raw_text}” (no value)` : sizeOf(item, item.value_mm));

/** The sheet's own unit; millimetres while the sheet does not say. */
export const entryUnit = (gate: DrawingGate): Unit => gate.source.unit ?? "mm";

/** The unit comes first when values wait for it: without it they have no size. */
export const needsUnit = (gate: DrawingGate): boolean =>
  gate.source.unit === null && gate.items.some((i) => i.status !== "rejected" && i.reasons.includes("unit_unknown"));

export function split(gate: DrawingGate): { pending: DrawingItem[]; others: DrawingItem[] } {
  const waiting = new Set(gate.pending.map((p) => p.item_id));
  return {
    pending: gate.items.filter((i) => waiting.has(i.id)),
    others: gate.items.filter((i) => !waiting.has(i.id) && i.status !== "rejected"),
  };
}

/** Confirm is not offered for a value that contradicts another one or has no number. */
export const canAccept = (item: DrawingItem): boolean => item.value_mm !== null && item.status !== "conflict" && item.status !== "rejected";

/** Typed text as millimetres, or null when it is not one plain positive number. */
export function toMm(text: string | undefined, unit: Unit): number | null {
  const typed = (text ?? "").trim();
  if (!/^\d+(\.\d+)?$/.test(typed)) return null;
  const value = Number(typed) * (unit === "in" ? MM_PER_INCH : 1);
  return Number.isFinite(value) && value > 0 ? value : null;
}

export const roleOf = (item: DrawingItem, draft: Draft | undefined): PlateField | null => draft?.field ?? item.field;

/** The decision a draft stands for, or null while it is not complete. A value outside `pending` is decided by giving it a role. */
function decide(item: DrawingItem, draft: Draft | undefined, unit: Unit, pending: boolean): Decision | null {
  if (!draft) return null;
  const field = draft.field && draft.field !== item.field ? { field: draft.field } : {};
  if (!pending) return draft.field && canAccept(item) ? { item_id: item.id, action: "accept", ...field } : null;
  if (draft.choice === "reject") return { item_id: item.id, action: "reject" };
  if (draft.choice === "accept") return canAccept(item) ? { item_id: item.id, action: "accept", ...field } : null;
  if (draft.choice === "correct") {
    const value = toMm(draft.value, unit);
    return value === null ? null : { item_id: item.id, action: "correct", value_mm: value, ...field };
  }
  return null;
}

export interface Duplicate {
  field: PlateField;
  texts: string[];
}

export interface CardState {
  decisions: Decision[];
  undecided: number;
  /** Roles with two different values: the server refuses them, so the card says it first. */
  duplicates: Duplicate[];
  canSend: boolean;
}

export function evaluate(gate: DrawingGate, drafts: Drafts): CardState {
  const unit = entryUnit(gate);
  const { pending, others } = split(gate);
  const decisions: Decision[] = [];
  let undecided = 0;
  for (const item of pending) {
    const d = decide(item, drafts[item.id], unit, true);
    if (d) decisions.push(d);
    else undecided += 1;
  }
  for (const item of others) {
    const d = decide(item, drafts[item.id], unit, false);
    if (d) decisions.push(d);
  }
  const made = new Map(decisions.map((d) => [d.item_id, d]));
  const used = new Map<PlateField, { value: number; count: number | null; text: string }[]>();
  for (const item of gate.items) {
    const d = made.get(item.id);
    if (d ? d.action === "reject" : !item.confirmed) continue;
    const field = d?.field ?? item.field;
    const value = d?.value_mm ?? item.value_mm;
    if (field === null || value === null) continue;
    used.set(field, [...(used.get(field) ?? []), { value, count: item.count, text: item.raw_text }]);
  }
  const duplicates: Duplicate[] = [];
  for (const [field, all] of used) {
    const first = all[0]!;
    const counts = new Set(all.map((u) => u.count).filter((c) => c !== null));
    if (counts.size > 1 || all.some((u) => Math.abs(u.value - first.value) > 1e-6)) duplicates.push({ field, texts: all.map((u) => u.text) });
  }
  return { decisions, undecided, duplicates, canSend: undecided === 0 && duplicates.length === 0 && !needsUnit(gate) };
}

/** What was sent, in words, for the closed card. */
export function summary(gate: DrawingGate, decisions: Decision[]): string[] {
  const byId = new Map(gate.items.map((i) => [i.id, i]));
  return decisions.flatMap((d) => {
    const item = byId.get(d.item_id);
    if (!item) return [];
    const field = d.field ?? item.field;
    const name = field ? FIELD_LABEL[field] : `“${item.raw_text}”`;
    if (d.action === "reject") return [`${name}: “${item.raw_text}” rejected by you`];
    return [`${name}: ${mm(d.value_mm ?? item.value_mm ?? 0)}, ${d.action === "correct" ? "entered" : "confirmed"} by you`];
  });
}
