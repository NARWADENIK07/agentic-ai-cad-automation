/** Calls for making a drawing of a part (F33 web step 4). Types by hand from CONTRACTS C22, as in `drawings-api.ts`. */
import { request } from "./api";

export type Standard = "ISO" | "ASME";
export type Projection = "first_angle" | "third_angle";

export interface Proposal {
  kind: "view" | "section" | "detail" | "hidden_lines";
  status: "proposed" | "needs_input";
  reason: string;
  feature: string | null;
  base_view: string | null;
  params: Record<string, unknown>;
  missing: string[];
}

export interface DrawingOptions {
  source: { document: string; revision_id: string; revision_number: number; sha256: string };
  adapter_id: string;
  part: { size_mm: [number, number, number] | null; solid_count: number; hole_count: number; holes_dimensioned_max: number; holes_truncated: { field: string; measured: number; total: number } | null };
  standards: { id: Standard; projections: Projection[]; suggested_projection: Projection }[];
  sheets: { id: string; width_mm: number; height_mm: number }[];
  scales: ("auto" | { value: number; label: string })[];
  title_block: { required: string[]; optional: string[]; general_tolerances: string[]; max_length: number };
  notes: { max_count: number; max_length: number };
  proposed: { standard: Standard; sheet: string; scale: { value: number; label: string } | null; views: { id: string; kind: string; direction: string; show_hidden: boolean }[]; proposals: Proposal[] };
  drawing_name: string;
}

export interface ViewRequest {
  id: string;
  kind: "orthographic" | "isometric" | "section" | "detail";
  show_hidden: boolean;
  direction?: string;
  base_view?: string;
  cut?: { axis: string; feature: string };
  anchor?: string;
  radius_mm?: number;
  scale?: number;
  label?: string;
}

export interface DrawingRequest {
  drawing_name: string;
  revision_id: string;
  standard: Standard;
  projection: Projection;
  sheet: string;
  scale: "auto" | number;
  views: ViewRequest[];
  title_block: Record<string, string>;
  notes: string[];
}

const D = (project: string, name: string) => `/projects/${encodeURIComponent(project)}/documents/${encodeURIComponent(name)}`;

export const drawingCreateApi = {
  options: (project: string, name: string, q: { revision: string; standard: Standard; sheet: string }) =>
    request<DrawingOptions>("GET", `${D(project, name)}/drawing-options?${new URLSearchParams(q).toString()}`),
  create: (project: string, name: string, body: DrawingRequest, key: string) =>
    request<{ job_id: string; drawing_name: string }>("POST", `${D(project, name)}/drawing-sheets`, { body, idempotencyKey: key }),
};
