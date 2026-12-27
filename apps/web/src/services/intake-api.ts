/** Uploaded drawings (CONTRACTS C19, F34): upload as a job, list, delete, and the original file. */
import { request, requestBytes, requestUpload } from "./api";

export type ItemKind = "length" | "diameter" | "radius";
export type PlateField = "plate_length" | "plate_width" | "plate_thickness" | "hole_diameter";

/** One value read from the sheet. `x y w h` are fractions of the page as shown, `y` from the top. */
export interface DrawingItem {
  id: string;
  kind: ItemKind;
  raw_text: string;
  value_mm: number | null;
  count: number | null;
  page: number;
  x: number;
  y: number;
  w: number;
  h: number;
  confidence: number;
  source: "pdf_text" | "ocr";
  status: "ok" | "uncertain" | "conflict" | "rejected";
  reasons: string[];
  candidates: { kind?: string; value_mm?: number }[];
  field: PlateField | null;
  critical: boolean;
  confirmed: boolean;
}

/** `drawing_confirmation` of a request view: what a person has to decide before anything is planned. */
export interface DrawingGate {
  source: { name: string; sha256: string; pages: number; unit: "mm" | "in" | null };
  items: DrawingItem[];
  pending: { item_id: string }[];
  notes: string[];
  notice: string | null;
  /** False when the places cannot be marked on the page as shown. Absent in answers from before F34. */
  places_shown?: boolean;
}

export interface Decision {
  item_id: string;
  action: "accept" | "correct" | "reject";
  value_mm?: number;
  field?: PlateField;
}

export interface UploadedDrawing {
  id: string;
  name: string;
  kind: "pdf" | "png" | "jpeg";
  status: "reading" | "ready" | "failed";
  size_bytes: number;
  uploaded_at: string;
  unit: string | null;
  value_count: number | null;
  job_id: string | null;
}

export interface DrawingPage {
  items: UploadedDrawing[];
  next_cursor: string | null;
  retention_days: number | null;
}

const P = (project: string) => `/projects/${project}/drawings`;
/** The only types the page ever shows; the answer's own type is not trusted beyond this list. */
const SHOWN = new Set(["application/pdf", "image/png", "image/jpeg"]);

export const intakeApi = {
  upload: (project: string, file: File, key: string) =>
    requestUpload<{ drawing_id: string; job_id: string }>(`${P(project)}?wait=false&filename=${encodeURIComponent(file.name.slice(-200))}`, file, key),
  list: (project: string, cursor?: string) => request<DrawingPage>("GET", `${P(project)}?limit=20${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
  remove: (project: string, id: string) => request<void>("DELETE", `${P(project)}/${id}`),
  source: async (project: string, id: string): Promise<{ bytes: ArrayBuffer; type: string }> => {
    const { bytes, headers } = await requestBytes(`/api/v1${P(project)}/${id}/source`);
    const type = (headers.get("content-type") ?? "").split(";")[0]!.trim();
    if (!SHOWN.has(type)) throw new Error("not a drawing");
    return { bytes, type };
  },
};
