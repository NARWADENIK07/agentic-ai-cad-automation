/** Pure helpers for the impact report (F21). No React, no network. Lengths mm, volumes mm3. */
import type { ImpactFeature, ImpactReportData, ParameterChange } from "../../services/chat-api";

const mm = (v: number): string => `${v.toFixed(2)} mm`;
const mm3 = (v: number): string => `${v.toFixed(1)} mm³`;

export const STATUS_LABEL: Record<string, string> = {
  draft: "Draft", analyzed: "Waiting for approval", approved: "Approved", applied: "Applied", rejected: "Rejected", stale: "Out of date", failed: "Failed", unchanged: "Nothing to change",
};

/** `holes_sketch.diameter: 8.00 mm → 10.00 mm`; the old value is omitted when it is not known. */
function lineOf(c: ParameterChange): string {
  const name = `${c.feature_id}.${c.parameter}`;
  return c.old_mm === null ? `${name}: ${mm(c.new_mm)}` : `${name}: ${mm(c.old_mm)} → ${mm(c.new_mm)}`;
}

/** Every change of a report. A stored report of version 1 has only `change`. */
export function changesOf(report: { change: ParameterChange; changes?: ParameterChange[] }): ParameterChange[] {
  return report.changes?.length ? report.changes : [report.change];
}

/** One line per change of the report. */
export const changeLines = (report: ImpactReportData): string[] => changesOf(report).map(lineOf);

/** The first change; for a report with one change it is the whole change. */
export const changeLine = (report: ImpactReportData): string => changeLines(report)[0]!;

export interface Row { label: string; before: string; after: string; changed: boolean }

const size = (v: number[] | null): string => (v ? v.map((n) => n.toFixed(2)).join(" × ") + " mm" : "—");

/** Rows of the before/after table: bounding box, volume (with a signed difference). */
export function geometryRows(report: ImpactReportData): Row[] {
  const g = report.geometry;
  if (!g) return [];
  const v = g.volume_mm3;
  const delta = v.delta === null ? "" : ` (${v.delta >= 0 ? "+" : "−"}${Math.abs(v.delta).toFixed(1)} mm³)`;
  return [
    { label: "Bounding box", before: size(g.bounding_box_mm.before), after: size(g.bounding_box_mm.after), changed: g.bounding_box_mm.changed },
    { label: "Volume", before: v.before === null ? "—" : mm3(v.before), after: (v.after === null ? "—" : mm3(v.after)) + delta, changed: v.delta !== null && Math.abs(v.delta) > 1e-6 },
  ];
}

const HOLE_FLAG: Record<string, string> = { resized: "Size changed", moved: "Moved", lost: "No longer present", new: "New" };

export interface HoleRow { label: string; before: string; after: string; note: string }

export function holeRows(report: ImpactReportData): HoleRow[] {
  const at = (h: { diameter_mm: number; center_mm: number[] } | null): string => (h ? `Ø ${mm(h.diameter_mm)} at (${h.center_mm[0]!.toFixed(1)}, ${h.center_mm[1]!.toFixed(1)})` : "—");
  return (report.geometry?.holes ?? []).map((h, i) => ({
    label: `Hole ${i + 1}`, before: at(h.before), after: at(h.after), note: h.flags.map((f) => HOLE_FLAG[f] ?? f).join(", ") || "Unchanged",
  }));
}

const FLAG: Record<string, string> = { failed: "Failed", state_changed: "State changed", missing_after: "Missing in the result", not_evaluated: "Not evaluated" };

export interface FeatureRow { id: string; role: string; before: string; after: string; result: string; bad: boolean; /** Has a flag or an error, so it is never folded (F59, rule 3). */ look: boolean }

export function featureRows(report: ImpactReportData): FeatureRow[] {
  const state = (s: string | null): string => (s === null ? "—" : s === "valid" ? "Valid" : s === "error" ? "Error" : s);
  return report.affected_features.map((f: ImpactFeature) => ({
    id: f.id,
    role: f.relation === "edited" ? "Changed here" : "Depends on it",
    before: state(f.state_before),
    after: state(f.state_after),
    result: f.flags.length ? f.flags.map((x) => FLAG[x] ?? x).join(", ") : f.changed ? "Values changed" : "Unchanged",
    bad: f.flags.some((x) => x === "failed" || x === "missing_after"),
    look: f.flags.length > 0 || f.state_after !== "valid",
  }));
}

const WARNING: Record<string, string> = {
  HOLE_LOST: "A hole of the current revision is no longer in the result.",
  SKETCH_PLANE_NOT_FOLLOWING: "Holes and cuts stay where they were. They may no longer go through the part, or may end up inside it as a closed cavity: check the result.",
};

export function warningLines(report: ImpactReportData): string[] {
  return report.warnings.map((w) => {
    const text = w.code && WARNING[w.code];
    // This one names the sketch that stays behind.
    if (text && w.code === "SKETCH_PLANE_NOT_FOLLOWING" && w.message) return `${text} ${w.message}`;
    return text || w.message || w.code || "Warning";
  });
}

const KIND: Record<string, string> = {
  features: "Features", assemblies: "Assemblies", drawings: "Drawings", exports: "Existing exports", references_in_other_documents: "References in other documents",
};

export interface Downstream { kind: string; is: string; analyzed: boolean; text: string }

/** One line per downstream kind. A kind that was not analyzed carries its reason and is never shown as "none". */
export function downstreamRows(report: ImpactReportData): Downstream[] {
  return report.downstream.map((d) => ({
    kind: KIND[d.kind] ?? d.kind,
    is: d.kind,
    analyzed: d.status === "analyzed",
    text: d.status === "analyzed" ? (d.items.length ? d.items.join(", ") : "Nothing found") : d.reason || "No reason was given.",
  }));
}

export function outcomeLine(report: ImpactReportData): string {
  if (report.outcome === "unchanged") return report.warnings.find((w) => w.code === "NOTHING_TO_CHANGE")?.message ?? "Nothing to change.";
  return report.outcome === "ok" ? "The change works on a copy of the current revision." : `The change cannot be applied: ${report.error?.message ?? "the dry run failed."}`;
}
