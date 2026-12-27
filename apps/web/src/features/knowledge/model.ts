/** Pure helpers for documents, answers and rule packs (F35). No React, no network. */
import type { Answer, AnswerOutcome, AnswerPassage, Place, Rule, RuleLimit } from "../../services/knowledge-api";

export const KNOWLEDGE_ACCEPT = ".pdf,.docx,.md,.markdown,.txt";
export const PASSAGES_LABEL = "Closest passages, may not be relevant.";
export const ANSWER_NOTE = "Check the passage: it may not answer your question.";
export const ANSWER_FOOTER = "From your documents. Check the passage before you use a value.";

export const KIND_NAME: Record<string, string> = { pdf: "PDF", docx: "Word", markdown: "Markdown", text: "Text" };

/** The first line of an answer that has no sentences of its own. `answered` is only announced, its sentences are shown. */
export const OUTCOME_TEXT: Record<AnswerOutcome, string> = {
  answered: "The answer from your documents is ready.",
  passages_only: "I could not write an answer that cites your documents. These are the closest passages.",
  not_found: "Your documents do not seem to answer this.",
  cloud_model: "Your documents are not sent to a cloud provider, so no answer was written. These are the closest passages.",
  no_documents: "This project has no documents yet.",
};

export function leadOf(answer: Answer): string {
  if (answer.outcome === "cloud_model" && answer.passages.length === 0) return "Your documents are not sent to a cloud provider, so no answer was written. No passage was found.";
  return OUTCOME_TEXT[answer.outcome];
}

/** `page 3 · Holes › Edge distance`, or an empty text when the document has neither. */
export function placeOf(p: Place): string {
  return [p.page === null ? "" : `page ${p.page}`, p.heading_path.join(" › ")].filter(Boolean).join(" · ");
}

export interface Source {
  number: number;
  passage: AnswerPassage;
}

/** The cited passages, numbered from 1 in the order in which the sentences cite them. */
export function sourcesOf(answer: Answer): Source[] {
  const ids = [...new Set(answer.sentences.flatMap((s) => s.citations))];
  return ids.flatMap((id) => answer.passages.filter((p) => p.id === id).slice(0, 1)).map((passage, i) => ({ number: i + 1, passage }));
}

/** The sentences in order, each with the sources that no earlier sentence cites (D-086): every passage is shown once. */
export function withPassages(answer: Answer): { text: string; cites: Source[]; opens: Source[] }[] {
  const sources = sourcesOf(answer);
  const seen = new Set<string>();
  return answer.sentences.map((s) => {
    const cites = sources.filter((x) => s.citations.includes(x.passage.id));
    const opens = cites.filter((x) => !seen.has(x.passage.id));
    opens.forEach((x) => seen.add(x.passage.id));
    return { text: s.text, cites, opens };
  });
}

const limit = (v: RuleLimit): string =>
  v === null ? "" : typeof v === "number" ? String(v) : "value" in v ? `${v.value} ${v.unit}` : `${v.factor_of_hole_diameter} × hole diameter`;

const CHECK: Record<string, string> = {
  min_hole_edge_distance: "Hole to edge",
  min_hole_spacing: "Between holes",
  hole_diameter_range: "Hole diameter",
  thickness_range: "Thickness",
  bbox_max: "Largest size",
  hole_count_max: "Number of holes",
};

/** `Hole diameter: at least 4 mm, at most 20 mm`. Units stay as the pack writes them. */
export function ruleText(rule: Rule): string {
  const sides = Object.entries(rule.params)
    .filter(([, v]) => v !== null)
    .map(([k, v]) => (k === "min" ? `at least ${limit(v)}` : k === "max" ? `at most ${limit(v)}` : `${k.toUpperCase()} ${limit(v)}`));
  return `${CHECK[rule.check] ?? rule.check.replace(/_/g, " ")}: ${sides.join(", ")}`;
}
