import type { ArtifactView, Check, Inspection, Report } from "../../services/chat-api";

/** `120.00 mm`: dimension text is always value, space, unit, in mono (DESIGN_SYSTEM section 6). */
export const mm = (value: number): string => `${value.toFixed(2)} mm`;

export interface Size {
  x: number;
  y: number;
  z: number;
}

/** Size of the model in mm: the re-inspected body first, else the preview mesh bounds. Null when neither is known. */
export function modelSize(report: Report | null, preview: ArtifactView | null): { size: Size; source: "inspection" | "preview mesh" } | null {
  const box = report?.inspection?.body?.bounding_box_mm;
  if (box && box.size.length === 3) return { size: { x: box.size[0]!, y: box.size[1]!, z: box.size[2]! }, source: "inspection" };
  const b = preview?.bounds_mm;
  if (b) return { size: { x: b.max[0]! - b.min[0]!, y: b.max[1]! - b.min[1]!, z: b.max[2]! - b.min[2]! }, source: "preview mesh" };
  return null;
}

export const sizeText = (size: Size): string => `${size.x.toFixed(2)} × ${size.y.toFixed(2)} × ${size.z.toFixed(2)} mm`;

/** One sentence that carries what the viewer shows, for people who cannot use it. */
export function textAlternative(report: Report | null, preview: ArtifactView | null): string {
  const found = modelSize(report, preview);
  const body = report?.inspection?.body;
  const parts: string[] = [];
  if (found) parts.push(`Size ${sizeText(found.size)} (from ${found.source})`);
  if (body?.solid_count !== undefined) parts.push(body.solid_count === 1 ? "one solid" : `${body.solid_count} solids`);
  if (body?.holes) parts.push(`${body.holes.length} hole${body.holes.length === 1 ? "" : "s"}`);
  if (body?.volume_mm3) parts.push(`volume ${Math.round(body.volume_mm3).toLocaleString("en-US")} mm³`);
  return parts.length ? `${parts.join(" · ")}.` : "No size was measured for this result.";
}

export interface Summary {
  pass: number;
  fail: number;
  warn: number;
  unmeasured: number;
  total: number;
}

export function summarize(checks: Pick<Check, "status">[]): Summary {
  const count = (s: string) => checks.filter((c) => c.status === s).length;
  return { pass: count("pass"), fail: count("fail"), warn: count("warn"), unmeasured: count("unmeasured"), total: checks.length };
}

export const FILE_LABEL: Record<string, string> = {
  native_revision: "Editable CAD file",
  step: "STEP export",
  preview_mesh: "Preview mesh",
};

export function fileLabel(a: ArtifactView): string {
  return FILE_LABEL[a.kind] ?? a.kind.replace(/_/g, " ");
}

export function fileName(a: ArtifactView, documentName: string | null): string {
  const base = documentName ?? a.id;
  const ext = a.kind === "native_revision" ? "FCStd" : (a.format ?? "bin").toLowerCase();
  return `${base}.${ext}`;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} kB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Features in Body order with what they build on, for the tree. */
export function treeRows(inspection: Inspection | null | undefined): { id: string; type: string; state: string; message: string; upstream: string[]; detail: string }[] {
  return (inspection?.features ?? []).map((f) => ({
    id: f.id,
    type: f.type,
    state: f.state,
    message: f.message ?? "",
    upstream: f.upstream ?? [],
    detail: featureDetail(f.parameters),
  }));
}

function featureDetail(p: Record<string, unknown> | undefined): string {
  if (!p) return "";
  const pick: [string, string][] = [["length_mm", "length"], ["depth_mm", "depth"], ["radius_mm", "radius"], ["size_mm", "size"], ["plane", "plane"]];
  return pick
    .filter(([k]) => p[k] !== undefined)
    .map(([k, label]) => `${label} ${typeof p[k] === "number" ? mm(p[k] as number) : String(p[k])}`)
    .join(" · ");
}

export const revisionTag = (n: number): string => `r${String(n).padStart(4, "0")}`;
