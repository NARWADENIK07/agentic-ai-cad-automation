// Pure helpers for conversion wording (F22). The server owns the limits (they come back with every
// import and export); the short texts here are only for choosing a format before anything has run,
// and a test keeps them honest (no promise of feature history, STL marked approximate).

export type ImportFormat = "fcstd" | "step" | "iges";
export type ExportFormat = "STEP" | "IGES" | "STL";

export const IMPORT_ACCEPT = ".FCStd,.fcstd,.step,.stp,.iges,.igs";

export function importFormatOf(fileName: string): ImportFormat | null {
  const ext = fileName.toLowerCase().split(".").pop() ?? "";
  if (ext === "fcstd") return "fcstd";
  if (ext === "step" || ext === "stp") return "step";
  if (ext === "iges" || ext === "igs") return "iges";
  return null;
}

export const GEOMETRY_ONLY_NOTE =
  "STEP and IGES carry the shape, not how it was built. The document is imported as geometry only: no feature history, sketches or parameters. Features shown for it are recognized from the shape, not the original design.";

export const EXPORT_CHOICES: { format: ExportFormat; label: string; summary: string }[] = [
  { format: "STEP", label: "STEP", summary: "Exact solid geometry, no feature history." },
  { format: "IGES", label: "IGES", summary: "Surfaces rather than a solid, no feature history; prefer STEP." },
  { format: "STL", label: "STL", summary: "Approximate triangle mesh, volume only approximately preserved; export only." },
];

export interface Provenance { feature_history?: string; source_format?: string }
export interface RecognizedFeature {
  id: string; type: string; origin: string; confidence: "high" | "low"; fit_residual_mm: number;
  diameter_mm?: number; length_mm?: number; notes?: string[]; axis_ambiguous?: boolean;
}
export interface Recognized {
  status?: string; features: RecognizedFeature[]; note?: string;
  unrecognized?: { face_count: number; by_surface: Record<string, number> };
}

export const isGeometryOnly = (p: Provenance | null | undefined): boolean => p?.feature_history === "none";

export function recognizedRows(r: Recognized | null | undefined): string[] {
  if (!r) return [];
  return r.features.map((f) => {
    const size = f.type === "hole" ? ` ⌀${f.diameter_mm} mm` : f.type === "extrusion" ? ` ${f.length_mm} mm long` : "";
    const caveat = f.confidence === "low" ? " (low confidence)" : "";
    return `${f.type[0]!.toUpperCase()}${f.type.slice(1)}${size}${caveat}`;
  });
}

export function unrecognizedLine(r: Recognized | null | undefined): string | null {
  const u = r?.unrecognized;
  if (!u || !u.face_count) return null;
  const parts = Object.entries(u.by_surface).map(([k, v]) => `${k} ${v}`).join(", ");
  return `${u.face_count} faces were not recognized (${parts}).`;
}

export interface RoundTrip {
  status: "pass" | "fail"; exact: boolean; mesh: boolean;
  before: { size_mm: number[]; volume_mm3: number; solid_count: number };
  after: { size_mm: number[]; volume_mm3: number; solid_count: number };
}

export function roundTripLine(rt: RoundTrip): string {
  const dv = rt.after.volume_mm3 - rt.before.volume_mm3;
  const pct = rt.before.volume_mm3 ? (Math.abs(dv) / rt.before.volume_mm3) * 100 : 0;
  const kind = rt.mesh ? "Approximate (mesh)" : "Re-read check";
  return `${kind}: ${rt.status === "pass" ? "passed" : "failed"} — ${rt.after.solid_count} solid, volume differs by ${pct.toFixed(3)} %.`;
}
