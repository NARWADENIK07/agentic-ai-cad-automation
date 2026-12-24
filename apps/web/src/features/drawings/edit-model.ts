/** Pure helpers for the layout editor (F33 web step 5). No React, no network. Sheet mm, origin at the lower-left corner. */
import type { LayoutPatch, Sheet } from "../../services/drawings-api";
import { fieldLabel, viewName } from "./model";
import { FILLED_BY_SERVER, NOT_SPECIFIED } from "./wizard-model";

/** The same numbers as `engineering/drawing_engine`; `tests/unit/test_web_drawing_constants.py` compares them. */
export const SHEET_MM: Record<string, [number, number]> = { A4: [297, 210], A3: [420, 297], A2: [594, 420], A1: [841, 594], A0: [1189, 841] };
export const SCALE_LABELS = ["10:1", "5:1", "2:1", "1:1", "1:2", "1:5", "1:10", "1:20", "1:50", "1:100", "1:200"];
export const TOLERANCES = ["ISO 2768-f", "ISO 2768-m", "ISO 2768-c", "ISO 2768-v", "Not specified"];
export const MAX_NOTES = 10;
export const MAX_NOTE_LENGTH = 200;
export const MAX_FIELD_LENGTH = 120;
export const SNAP_MM = 5;
const EPS = 1e-6;

type Point = [number, number];
type Box = [number, number, number, number];

/**
 * Only what the person changed. The sheet stays apart, so after a conflict the newer revision is loaded and the same
 * edits lie on top of it. `"auto"`: the app places the view.
 */
export interface Edits {
  positions: Record<string, { x?: string; y?: string } | "auto">;
  scale: string | null;
  visible: Record<string, boolean>;
  fields: Record<string, string>;
  notes: string[] | null;
}
export const NO_EDITS: Edits = { positions: {}, scale: null, visible: {}, fields: {}, notes: null };

export interface ViewRow { id: string; name: string; base: string | null; onSheet: boolean; center: Point | null; size: Point | null; room: { left: number; bottom: number; right: number; top: number } | null }

/** The views of the sheet, then the ones an earlier revision had (`earlier`: newest first), which can be shown again. */
export function viewRows(sheet: Sheet, earlier: Sheet[]): ViewRow[] {
  const rows = new Map<string, ViewRow>();
  for (const s of [sheet, ...earlier]) {
    for (const v of s.requested_views) {
      if (rows.has(v.id)) continue;
      const frame = s === sheet ? sheet.layout_frames?.[v.id] : undefined;
      rows.set(v.id, { id: v.id, name: fieldLabel(viewName(v)), base: v.base_view ?? null, onSheet: s === sheet, center: (s === sheet && sheet.layout[v.id]) || null, size: frame?.size_mm ?? null, room: frame?.room_mm ?? null });
    }
  }
  return [...rows.values()];
}

export const mm = (n: number): string => String(Number(n.toFixed(2)));
export function parseMm(text: string | undefined): number | null {
  const clean = (text ?? "").trim().replace(",", ".");
  return /^-?\d+(\.\d+)?$/.test(clean) ? Number(clean) : null;
}

export const isShown = (row: ViewRow, e: Edits): boolean => e.visible[row.id] ?? row.onSheet;
export const isAuto = (row: ViewRow, e: Edits): boolean => e.positions[row.id] === "auto" || (row.center === null && e.positions[row.id] === undefined);

/** The text of a coordinate field: what was typed, else where the view is. */
export function coordinate(row: ViewRow, e: Edits, axis: "x" | "y"): string {
  const edit = e.positions[row.id];
  if (edit === "auto") return "";
  return edit?.[axis] ?? (row.center ? mm(row.center[axis === "x" ? 0 : 1]) : "");
}

/** Where the view goes; `null` when the app places it or a field holds no number. An untouched coordinate keeps its exact value. */
export function centerOf(row: ViewRow, e: Edits): Point | null {
  if (isAuto(row, e)) return null;
  const one = (axis: "x" | "y", i: 0 | 1): number | null => {
    const typed = parseMm(coordinate(row, e, axis));
    return typed !== null && row.center && typed === Number(mm(row.center[i])) ? row.center[i] : typed;
  };
  const x = one("x", 0), y = one("y", 1);
  return x === null || y === null ? null : [x, y];
}
const moved = (row: ViewRow, e: Edits): boolean => {
  if (isAuto(row, e)) return row.center !== null;
  const to = centerOf(row, e);
  return to !== null && (row.center === null || to[0] !== row.center[0] || to[1] !== row.center[1]);
};

export const snap = (n: number): number => Math.round(n / SNAP_MM) * SNAP_MM;
/** The new center after a key, or `null` when the key is not ours: 5 mm, with Shift 1 mm. */
export function nudge(center: Point, key: string, shift: boolean): Point | null {
  const step = shift ? 1 : SNAP_MM;
  const by: Record<string, Point> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
  return by[key] ? [center[0] + by[key][0], center[1] + by[key][1]] : null;
}
export const at = ([x, y]: Point): { x: string; y: string } => ({ x: mm(x), y: mm(y) });

export const newScale = (sheet: Sheet, e: Edits): string | null => (e.scale !== null && e.scale !== sheet.scale.drawn ? e.scale : null);
export const ratio = (label: string): number => { const [drawn, real] = label.split(":").map(Number); return drawn! / real!; };
export const notesOf = (sheet: Sheet, e: Edits): string[] => e.notes ?? sheet.notes;
const notesChanged = (sheet: Sheet, e: Edits): boolean => e.notes !== null && JSON.stringify(e.notes.map((n) => n.trim())) !== JSON.stringify(sheet.notes);

/** The size of a view changes with the scale, and only the server knows the new one. */
export const canJudge = (sheet: Sheet, e: Edits): boolean => newScale(sheet, e) === null && !!sheet.layout_frames && !!sheet.layout_area;

const around = ([x, y]: Point, [w, h]: Point, r = { left: 0, bottom: 0, right: 0, top: 0 }): Box => [x - w / 2 - r.left, y - h / 2 - r.bottom, x + w / 2 + r.right, y + h / 2 + r.top];

/** What the server would refuse, per view, by its rules (`sheet_layout._check_final`). It still decides itself. */
export function marks(sheet: Sheet, rows: ViewRow[], e: Edits): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  if (!canJudge(sheet, e)) return out;
  const placed = rows.filter((r) => isShown(r, e) && r.size && centerOf(r, e)).map((r) => ({ row: r, center: centerOf(r, e)! }));
  const add = (id: string, text: string) => { (out[id] ??= []).push(text); };
  const area = sheet.layout_area!;
  // More or fewer notes change the area for views.
  const sameArea = notesOf(sheet, e).length === sheet.notes.length;
  placed.forEach(({ row, center }, i) => {
    const b = around(center, row.size!, row.room!);
    if (sameArea && (b[0] < area[0] - EPS || b[1] < area[1] - EPS || b[2] > area[2] + EPS || b[3] > area[3] + EPS)) add(row.id, "Too close to the edge of the sheet or to its title block or notes");
    const mine = around(center, row.size!);
    for (const other of placed.slice(i + 1)) {
      const o = around(other.center, other.row.size!);
      if (mine[0] < o[2] - EPS && o[0] < mine[2] - EPS && mine[1] < o[3] - EPS && o[1] < mine[3] - EPS) { add(row.id, `Overlaps ${other.row.name}`); add(other.row.id, `Overlaps ${row.name}`); }
    }
  });
  return out;
}

/** The sheet lists only the fields that were filled in, so the optional ones are always offered. */
export const OPTIONAL_FIELDS = ["approved_by", "material"];
export const editableFields = (sheet: Sheet): string[] =>
  [...new Set([...Object.keys(sheet.title_block), ...sheet.title_block_unfilled, ...OPTIONAL_FIELDS])].filter((f) => !FILLED_BY_SERVER.has(f) && f !== "general_tolerance");
export const fieldValue = (sheet: Sheet, e: Edits, f: string): string => e.fields[f] ?? sheet.title_block[f] ?? (f === "general_tolerance" ? NOT_SPECIFIED : "");
const changedFields = (sheet: Sheet, e: Edits): string[] => Object.keys(e.fields).filter((f) => e.fields[f]!.trim() !== fieldValue(sheet, NO_EDITS, f));

/** What must be put right before Apply, by the id of the field. */
export function editProblems(sheet: Sheet, rows: ViewRow[], e: Edits): Record<string, string> {
  const out: Record<string, string> = {};
  const shown = new Set(rows.filter((r) => isShown(r, e)).map((r) => r.id));
  if (shown.size === 0) out.views = "At least one view must stay on the sheet.";
  for (const r of rows) {
    if (!shown.has(r.id)) continue;
    if (r.base && !shown.has(r.base)) out[`show:${r.id}`] = `${r.name} is taken from the ${r.base} view. Show or hide both.`;
    if (!isAuto(r, e)) for (const axis of ["x", "y"] as const) if (parseMm(coordinate(r, e, axis)) === null) out[`${axis}:${r.id}`] = "Enter a number in mm.";
  }
  notesOf(sheet, e).forEach((n, i) => { if (!n.trim()) out[`note:${i}`] = "Write the note or remove it."; });
  return out;
}

/** Only what changed. A view that is hidden, or not on the sheet any more, takes no position. */
export function buildPatch(sheet: Sheet, rows: ViewRow[], e: Edits): LayoutPatch {
  const patch: LayoutPatch = { base_revision_id: sheet.revision.id };
  const positions = rows.filter((r) => isShown(r, e) && moved(r, e)).map((r) => [r.id, centerOf(r, e)] as const);
  if (positions.length) patch.positions = Object.fromEntries(positions);
  const visible = rows.filter((r) => isShown(r, e) !== r.onSheet).map((r) => [r.id, isShown(r, e)] as const);
  if (visible.length) patch.visible = Object.fromEntries(visible);
  const scale = newScale(sheet, e);
  if (scale) patch.scale = ratio(scale);
  const fields = changedFields(sheet, e);
  if (fields.length) patch.title_block = Object.fromEntries(fields.map((f) => [f, e.fields[f]!.trim()]));
  if (notesChanged(sheet, e)) patch.notes = e.notes!.map((n) => n.trim());
  return patch;
}

const place = (p: Point): string => `x ${mm(p[0])}, y ${mm(p[1])}`;
/** The same changes in words, shown before Apply. */
export function changeList(sheet: Sheet, rows: ViewRow[], e: Edits): string[] {
  const out: string[] = [];
  for (const r of rows) {
    const shown = isShown(r, e);
    if (shown !== r.onSheet) out.push(shown ? `${r.name}: shown again` : `${r.name}: hidden`);
    if (!shown || !moved(r, e)) continue;
    const to = centerOf(r, e);
    out.push(to ? `${r.name}: ${r.center ? `from ${place(r.center)} ` : ""}to ${place(to)}` : `${r.name}: placed by the app`);
  }
  const scale = newScale(sheet, e);
  if (scale) out.push(`Scale: from ${sheet.scale.drawn} to ${scale}`);
  for (const f of changedFields(sheet, e)) {
    const [was, now] = [fieldValue(sheet, NO_EDITS, f), e.fields[f]!.trim()];
    out.push(`${fieldLabel(f)}: ${!now ? `emptied (was "${was}")` : was ? `from "${was}" to "${now}"` : `"${now}" (was empty)`}`);
  }
  if (notesChanged(sheet, e)) out.push(e.notes!.length ? `Notes: replaced by ${e.notes!.length === 1 ? "this note" : `these ${e.notes!.length} notes`}: ${e.notes!.map((n) => `"${n.trim()}"`).join(", ")}` : "Notes: all removed");
  return out;
}
