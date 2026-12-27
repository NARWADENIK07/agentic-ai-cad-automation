/** Project documents and rule packs (CONTRACTS C20, F26, F35). Passage text is data from uploaded files: show it as text only. */
import { request, requestUpload } from "./api";

export interface KnowledgeDocument {
  id: string;
  name: string;
  kind: "pdf" | "docx" | "markdown" | "text";
  size_bytes: number;
  chunk_count: number;
  created_at: string;
}

/** An upload whose job has not ended: ids and the file name, no text. */
export interface Indexing {
  document_id: string;
  job_id: string;
  name: string;
}

export interface DocumentList {
  items: KnowledgeDocument[];
  indexing: Indexing[];
}

/** Where a passage stands in its document. */
export interface Place {
  page: number | null;
  heading_path: string[];
}

export interface StoredPassage extends Place {
  chunk_id: string;
  ordinal: number;
  text: string;
}

/** A search hit. The API also sends a similarity score; it is only used to drop passages that share nothing. */
export interface SearchHit {
  chunk_id: string;
  score: number;
  text: string;
  citation: Place & { document_id: string; document_name: string };
}

export interface SearchResult {
  hits: SearchHit[];
  note: string;
  not_searched?: string[];
}

export interface Quantity {
  value: number;
  unit: string;
}
export type RuleLimit = Quantity | { factor_of_hole_diameter: number } | number | null;

export interface Rule {
  id: string;
  title: string;
  check: string;
  params: Record<string, RuleLimit>;
  severity: string;
}

export interface RulePack {
  id: string;
  pack_id: string;
  version: number;
  active: boolean;
  created_at: string;
  rule_count: number;
  note: string;
  /** False when the stored file does not match its checksum; then title and rules are missing. */
  integrity_ok: boolean;
  title?: string;
  rules?: Rule[];
}

/** `answer` of a request view (F35). */
export type AnswerOutcome = "answered" | "passages_only" | "not_found" | "cloud_model" | "no_documents";

export interface AnswerPassage extends Place {
  id: string;
  document_id: string;
  document_name: string;
  chunk_id: string;
  /** `null` when the document was deleted. */
  text: string | null;
  deleted: boolean;
}

export interface Answer {
  outcome: AnswerOutcome;
  sentences: { text: string; citations: string[] }[];
  passages: AnswerPassage[];
  note: string | null;
}

const P = (project: string) => `/projects/${project}`;
const PAGE = 50;
type Listed = DocumentList & { next_cursor: string | null };

export const knowledgeApi = {
  /** Every document; a project holds at most 200. */
  list: async (project: string): Promise<DocumentList> => {
    const first = await request<Listed>("GET", `${P(project)}/knowledge?limit=${PAGE}`);
    const items = [...first.items];
    for (let cursor = first.next_cursor; cursor; ) {
      const next = await request<Listed>("GET", `${P(project)}/knowledge?limit=${PAGE}&cursor=${encodeURIComponent(cursor)}`);
      items.push(...next.items);
      cursor = next.next_cursor;
    }
    return { items, indexing: first.indexing };
  },
  upload: (project: string, file: File, key: string) =>
    requestUpload<{ document_id: string; job_id: string }>(`${P(project)}/knowledge?wait=false&filename=${encodeURIComponent(file.name.slice(-200))}`, file, key),
  remove: (project: string, id: string) => request<unknown>("DELETE", `${P(project)}/knowledge/${id}`),
  passages: (project: string, id: string, cursor?: string) =>
    request<{ items: StoredPassage[]; next_cursor: string | null }>("GET", `${P(project)}/knowledge/${id}/chunks?limit=20${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
  search: (project: string, query: string) => request<SearchResult>("POST", `${P(project)}/knowledge/search`, { body: { query, k: 5 } }),
  rulePacks: async (project: string) => (await request<{ items: RulePack[] }>("GET", `${P(project)}/rule-packs`)).items,
  addRulePack: (project: string, file: File, key: string) => requestUpload<RulePack>(`${P(project)}/rule-packs`, file, key),
  deactivateRulePack: (project: string, id: string) => request<RulePack>("POST", `${P(project)}/rule-packs/${id}/deactivate`, { body: {} }),
};
