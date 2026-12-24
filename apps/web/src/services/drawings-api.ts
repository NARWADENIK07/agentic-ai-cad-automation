/**
 * Calls for drawing sheets (F33). The types are written by hand from CONTRACTS C15 and C22: the routes declare no
 * response models, so `api-schema.ts` does not describe them (open issue F33-RESPONSE-MODELS).
 */
import { request, requestBytes } from "./api";
import type { Rev } from "./admin-api";

export type CheckStatus = "pass" | "fail" | "warn" | "unmeasured";

export interface SheetCheck {
  id: string;
  expected: unknown;
  measured: unknown;
  unit: string | null;
  status: CheckStatus | string;
  message?: string;
}

export interface SheetDimension {
  id: string;
  view: string;
  kind: string;
  value_mm: number;
  source: "measured" | "feature_parameter" | "derived" | string;
  text: string;
}

export interface Sheet {
  document: string;
  revision: Rev;
  is_head: boolean;
  source: { document: string; revision_id: string; sha256: string; current_revision_id: string | null };
  stale: boolean;
  stale_reason: "source_changed" | "source_missing" | null;
  standard: "ISO" | "ASME";
  projection: "first_angle" | "third_angle";
  sheet: string;
  scale: { requested: "auto" | number; drawn: string };
  requested_views: { id: string; kind: string; direction?: string | null; label?: string | null; base_view?: string | null }[];
  views: { id: string }[];
  dimensions: SheetDimension[];
  skipped: { id: string; reason: string }[];
  /** View id to its center, sheet mm from the lower-left corner. */
  layout: Record<string, [number, number]>;
  /** `null` for a drawing saved before contracts 1.26. */
  layout_frames: Record<string, { size_mm: [number, number]; room_mm: { left: number; bottom: number; right: number; top: number } }> | null;
  layout_area: [number, number, number, number] | null;
  title_block: Record<string, string>;
  title_block_unfilled: string[];
  notes: string[];
  validation: { status: string; checks: SheetCheck[] };
  warnings: { code: string; message: string }[];
  preview_url: string;
}

export type DrawingFormat = "PDF" | "SVG" | "DXF" | "FCStd";

export interface DrawingExportResult {
  document: string;
  revision_id: string;
  format: DrawingFormat;
  sha256: string;
  size_bytes: number;
  validation: { status: string; checks: SheetCheck[] };
  limits: { loses: string[]; summary: string };
  warnings: { code: string; message: string }[];
  stale: boolean;
  stale_reason: Sheet["stale_reason"];
  download_url: string;
}

/** C22 `LayoutPatch`: only what changes. A position of `null` lets the app place the view. */
export interface LayoutPatch {
  base_revision_id: string;
  positions?: Record<string, [number, number] | null>;
  scale?: number;
  visible?: Record<string, boolean>;
  title_block?: Record<string, string>;
  notes?: string[];
}

export interface LayoutAccepted { job_id: string; drawing_name: string; base_revision_id: string; placed_again: string[]; warnings: { code: string; message: string }[] }

export const drawingsApi = {
  sheet: (project: string, name: string, revision?: string) =>
    request<Sheet>("GET", `/projects/${encodeURIComponent(project)}/documents/${encodeURIComponent(name)}/sheet${revision ? `?revision=${encodeURIComponent(revision)}` : ""}`),
  /** Makes the file on the server. The same `key` gives the same export again. */
  export: (project: string, name: string, format: DrawingFormat, revision: string, key: string) =>
    request<DrawingExportResult>("POST", `/projects/${encodeURIComponent(project)}/documents/${encodeURIComponent(name)}/export`, { body: { format, revision_id: revision }, idempotencyKey: key }),
  /** Starts the job that saves the change as a new revision. 409 when `base_revision_id` is not current. */
  changeLayout: (project: string, name: string, patch: LayoutPatch, key: string) =>
    request<LayoutAccepted>("PUT", `/projects/${encodeURIComponent(project)}/documents/${encodeURIComponent(name)}/layout`, { body: patch, idempotencyKey: key }),
  exportBytes: async (url: string) => (await requestBytes(url)).bytes,
  /** The stored preview's bytes and the checksum the server sent with them. */
  preview: async (url: string) => {
    const { bytes, headers } = await requestBytes(url);
    return { bytes, sha256: headers.get("X-Preview-Sha256") };
  },
};
