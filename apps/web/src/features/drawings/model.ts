/** Pure helpers for the drawing page (F33). No React, no network. */
import type { DrawingFormat, Sheet, SheetCheck } from "../../services/drawings-api";
import { revisionTag } from "../artifacts/model";

export const PROJECTION_LABEL: Record<string, string> = { first_angle: "First-angle", third_angle: "Third-angle" };
/** Said wherever checks of a drawing are shown. Never folded (F59, rule 3). */
export const NOT_CERTIFIED = "Geometric checks only. This does not certify the drawing or the design.";
export const SOURCE_LABEL: Record<string, string> = { measured: "Measured on the part", feature_parameter: "Feature parameter", derived: "Derived" };

const ORDER: Record<string, number> = { fail: 0, warn: 1, unmeasured: 2, pass: 3 };

/** Failed and warning checks first, then not measured, then passed. A status we do not know comes first. */
export function orderChecks(checks: SheetCheck[]): SheetCheck[] {
  return checks.map((c, i) => [c, i] as const).sort(([a, i], [b, j]) => (ORDER[a.status] ?? -1) - (ORDER[b.status] ?? -1) || i - j).map(([c]) => c);
}

export function checkSummary(checks: SheetCheck[]): string {
  if (checks.length === 0) return "No checks are stored for this revision.";
  const count = (s: string) => checks.filter((c) => c.status === s).length;
  const parts = [`Checks of the drawing: ${count("pass")} of ${checks.length} passed`];
  if (count("fail")) parts.push(`${count("fail")} failed`);
  if (count("warn")) parts.push(`${count("warn")} with a warning`);
  if (count("unmeasured")) parts.push(`${count("unmeasured")} not measured`);
  return `${parts.join(", ")}.`;
}

/** A warning ends with `Ids: a, b.` when it is about many things. The page shows them on request. */
export function splitIds(message: string): { text: string; ids: string | null } {
  const at = message.lastIndexOf(" Ids: ");
  return at < 0 ? { text: message, ids: null } : { text: message.slice(0, at), ids: message.slice(at + 6).replace(/\.$/, "") };
}

/** The stored reason for a missing dimension, in plain words. An unknown one stays as it is. */
export function skipReason(reason: string): string {
  const limit = /^not_dimensioned: more than (\d+) holes$/.exec(reason);
  if (limit) return `A drawing gives dimensions for at most ${limit[1]} holes.`;
  const group = /^no callout: (\d+) more hole\(s\) like these (\d+) /.exec(reason);
  if (group) return `${group[2]} equal holes without their diameter: ${group[1]} more like them have no dimensions, so the count would be wrong.`;
  return reason;
}

/** A check value as text. Objects (for example the sides of the arrangement check) are written out. */
export function valueText(value: unknown, unit: string | null): string {
  if (value === null || value === undefined) return "not measured";
  let text: string;
  if (typeof value === "number") text = String(Number(value.toFixed(4)));
  else if (Array.isArray(value)) text = value.length ? value.map((v) => valueText(v, null)).join(", ") : "none";
  else if (typeof value === "object") text = Object.entries(value).map(([k, v]) => `${k}: ${valueText(v, null)}`).join(", ") || "none";
  else if (typeof value === "boolean") text = value ? "yes" : "no";
  else text = String(value);
  return unit ? `${text} ${unit}` : text;
}

/** What each format is for. What one lacks is said only by the server, after the export (D-101). */
export const EXPORT_FORMATS: { format: DrawingFormat; summary: string }[] = [
  { format: "PDF", summary: "The whole sheet, to print or send." },
  { format: "SVG", summary: "The whole sheet as a vector image." },
  { format: "DXF", summary: "For other CAD programs." },
  { format: "FCStd", summary: "The FreeCAD document of this drawing." },
];

/** `plate_drw_r0002.pdf`: the revision is in the name, because an older one can be exported too. */
export const exportFileName = (sheet: Pick<Sheet, "document" | "revision">, format: DrawingFormat): string =>
  `${sheet.document}_${revisionTag(sheet.revision.number)}.${format === "FCStd" ? "FCStd" : format.toLowerCase()}`;

export function staleText(sheet: Pick<Sheet, "stale" | "stale_reason" | "source">): string | null {
  if (!sheet.stale) return null;
  if (sheet.stale_reason === "source_missing") return `The part ${sheet.source.document} no longer exists. This drawing shows the part as it was when the drawing was made.`;
  return `The part ${sheet.source.document} changed after this drawing was made. The drawing still shows the old part.`;
}

export const viewName = (v: Sheet["requested_views"][number]): string => (v.label ? `${v.kind} ${v.label}` : (v.direction ?? v.kind));

/** What a person who cannot see the image needs to know about it. */
export function previewAlt(sheet: Sheet): string {
  const drawn = new Set(sheet.views.map((v) => v.id));
  const names = sheet.requested_views.filter((v) => drawn.has(v.id)).map(viewName);
  return `Drawing ${sheet.document}: sheet ${sheet.sheet}, scale ${sheet.scale.drawn}, ${PROJECTION_LABEL[sheet.projection] ?? sheet.projection} projection. Views: ${names.join(", ")}.`;
}

export const fieldLabel = (id: string): string => {
  const text = id.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** The bytes as a `data:` address. An image from it can never run with the app's origin, not even in its own tab. */
export function svgDataUrl(bytes: ArrayBuffer): string {
  const raw = new Uint8Array(bytes);
  let text = "";
  for (let i = 0; i < raw.length; i += 0x8000) text += String.fromCharCode(...raw.subarray(i, i + 0x8000));
  return `data:image/svg+xml;base64,${btoa(text)}`;
}

export type Integrity = "match" | "mismatch" | "unchecked";

/**
 * Compares the bytes with the checksum the server sent. This finds bytes damaged on the way. It does not protect
 * against a lying server: the same server sends both. `unchecked` when the browser cannot compute it (a page without
 * HTTPS that is not on this computer).
 */
export async function checkBytes(bytes: ArrayBuffer, sha256: string | null): Promise<Integrity> {
  if (!sha256) return "mismatch";
  if (!globalThis.crypto?.subtle) return "unchecked";
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new Uint8Array(bytes)));
  return Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("") === sha256.toLowerCase() ? "match" : "mismatch";
}

export interface ViewBox { zoom: number; x: number; y: number }
export const FIT: ViewBox = { zoom: 1, x: 0, y: 0 };
export const ZOOM_MAX = 8;
const PAN_PX = 40;

export function zoomBy(v: ViewBox, factor: number): ViewBox {
  const zoom = Math.min(ZOOM_MAX, Math.max(1, v.zoom * factor));
  if (zoom === 1) return FIT;
  return { zoom, x: (v.x * zoom) / v.zoom, y: (v.y * zoom) / v.zoom };
}

/** Moves the image; at least a part of it always stays in the frame. */
export function panBy(v: ViewBox, dx: number, dy: number, size: { width: number; height: number }): ViewBox {
  const limit = (side: number) => (side * (v.zoom - 1)) / 2;
  const clamp = (n: number, max: number) => (max === 0 ? 0 : Math.min(max, Math.max(-max, n)));
  return { zoom: v.zoom, x: clamp(v.x + dx, limit(size.width)), y: clamp(v.y + dy, limit(size.height)) };
}

/** The view after a key, or null when the key is not ours. Arrows move what you look at, so the image goes the other way. */
export function onKey(v: ViewBox, key: string, size: { width: number; height: number }): ViewBox | null {
  switch (key) {
    case "+": case "=": return zoomBy(v, 1.25);
    case "-": return zoomBy(v, 0.8);
    case "f": case "F": return FIT;
    case "ArrowLeft": return panBy(v, PAN_PX, 0, size);
    case "ArrowRight": return panBy(v, -PAN_PX, 0, size);
    case "ArrowUp": return panBy(v, 0, PAN_PX, size);
    case "ArrowDown": return panBy(v, 0, -PAN_PX, size);
    default: return null;
  }
}
