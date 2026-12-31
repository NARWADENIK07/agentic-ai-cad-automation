import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import type { JobEvent, RequestView } from "../../services/chat-api";
import type { Answer, AnswerPassage, RulePack } from "../../services/knowledge-api";
import { settled, useChat } from "../../stores/chat";
import { AnswerCard } from "../chat/AnswerCard";
import { KnowledgePage } from "./KnowledgePage";
import { leadOf, placeOf, ruleText, sourcesOf } from "./model";

const h = vi.hoisted(() => ({
  role: "owner", list: { items: [], indexing: [] } as { items: unknown[]; indexing: unknown[] }, packs: [] as unknown[], jobs: {} as Record<string, unknown>, calls: [] as unknown[][],
  uploadError: null as unknown, search: null as unknown, pages: [] as unknown[], onEvent: null as null | ((e: unknown) => void), view: null as unknown, requests: [] as unknown[],
}));
vi.mock("../../services/knowledge-api", async (orig) => ({
  ...(await orig<typeof import("../../services/knowledge-api")>()),
  knowledgeApi: {
    list: () => Promise.resolve(h.list),
    upload: (_p: string, f: File) => { h.calls.push(["upload", f.name]); return h.uploadError ? Promise.reject(h.uploadError) : Promise.resolve({ document_id: "art_new", job_id: "job_new" }); },
    remove: (...a: unknown[]) => { h.calls.push(["remove", ...a]); return Promise.resolve({}); },
    passages: (_p: string, _d: string, cursor?: string) => { h.calls.push(["passages", cursor]); return Promise.resolve(h.pages[cursor ? 1 : 0]); },
    search: () => (h.search instanceof Error ? Promise.reject(h.search) : Promise.resolve(h.search)),
    rulePacks: () => Promise.resolve(h.packs),
    addRulePack: (_p: string, f: File) => { h.calls.push(["addRulePack", f.name]); return Promise.reject(new ApiError(409, "CONFLICT", "A rule pack with this id needs a higher version number.")); },
    deactivateRulePack: (...a: unknown[]) => { h.calls.push(["deactivate", ...a]); return Promise.resolve({}); },
  },
}));
vi.mock("../../services/admin-api", async (orig) => ({
  ...(await orig<typeof import("../../services/admin-api")>()),
  adminApi: { project: () => Promise.resolve({ id: "proj_1", name: "Plates", role: h.role }), job: (_p: string, j: string) => Promise.resolve(h.jobs[j]) },
}));
vi.mock("../../services/job-stream", () => ({ followJob: (o: { onEvent: (e: unknown) => void }) => { h.onEvent = o.onEvent; return { close: () => undefined }; } }));
vi.mock("../../services/chat-api", async (orig) => ({
  ...(await orig<typeof import("../../services/chat-api")>()),
  chatApi: { projects: () => Promise.resolve([{ id: "proj_1", name: "P" }]), list: () => Promise.resolve(h.requests), events: () => Promise.resolve([]), get: () => Promise.resolve(h.view), create: () => Promise.resolve({ id: "req_1", conversation_id: "conv_1", job_id: "job_1" }) },
}));

const passage = (id: string, over: Partial<AnswerPassage> = {}): AnswerPassage => ({ id, document_id: "art_1", document_name: "shop_rules.md", chunk_id: `c-${id}`, page: null, heading_path: ["Burrs"], text: `Text of ${id}`, deleted: false, ...over });
const answer = (over: Partial<Answer> = {}): Answer => ({ outcome: "answered", sentences: [{ text: "Use a tool.", citations: ["P4", "P2"] }, { text: "Then assemble.", citations: ["P2"] }], passages: [passage("P2", { page: 3 }), passage("P4")], note: null, ...over });
const DOC = { id: "art_1", name: "shop_rules.md", kind: "markdown", size_bytes: 10, chunk_count: 2, created_at: "2026-12-27T10:00:00Z" };
const PACK: RulePack = { id: "rp_1", pack_id: "p", version: 2, active: true, created_at: "", rule_count: 1, note: "", integrity_ok: true, title: "My rules", rules: [{ id: "r", title: "Edge", check: "min_hole_edge_distance", params: { min: { factor_of_hole_diameter: 1.5 } }, severity: "fail" }] };

const showPage = () => render(<ToastProvider><MemoryRouter initialEntries={["/projects/proj_1/knowledge"]}><Routes><Route path="/projects/:projectId/knowledge" element={<KnowledgePage />} /></Routes></MemoryRouter></ToastProvider>);
const showCard = (a: Answer) => render(<MemoryRouter><AnswerCard answer={a} projectId="proj_1" /></MemoryRouter>);
const docs = () => screen.findByRole("region", { name: "Reference documents" });

beforeEach(() => {
  Object.assign(h, { role: "owner", list: { items: [DOC], indexing: [] }, packs: [], jobs: {}, calls: [], uploadError: null, search: null, pages: [], view: null, requests: [] });
  useChat.getState().reset();
});

describe("helpers", () => {
  it("numbers sources in the order they are cited and says where a passage is", () => {
    expect(sourcesOf(answer()).map((s) => [s.number, s.passage.id])).toEqual([[1, "P4"], [2, "P2"]]);
    expect(placeOf(passage("P1", { page: 3, heading_path: ["Holes", "Edge"] }))).toBe("page 3 · Holes › Edge");
    expect(placeOf({ page: null, heading_path: [] })).toBe("");
  });
  it("writes limits with the units of the pack", () => {
    const rule = (check: string, params: object) => ({ id: "r", title: "", check, params: params as never, severity: "warn" });
    expect(ruleText(rule("hole_diameter_range", { min: { value: 4, unit: "mm" }, max: { value: 0.5, unit: "in" } }))).toBe("Hole diameter: at least 4 mm, at most 0.5 in");
    expect(ruleText(rule("min_hole_edge_distance", { min: { factor_of_hole_diameter: 1.5 } }))).toBe("Hole to edge: at least 1.5 × hole diameter");
    expect(ruleText(rule("bbox_max", { x: { value: 150, unit: "mm" }, y: null, z: null }))).toBe("Largest size: X 150 mm");
    expect(ruleText(rule("hole_count_max", { max: 6 }))).toBe("Number of holes: at most 6");
  });
});

describe("answer card", () => {
  it("shows every sentence with its citations, and a citation opens the passage", async () => {
    showCard(answer());
    const first = screen.getByText(/Use a tool/).closest("p")!;
    expect(within(first).getAllByRole("button").map((b) => b.textContent)).toEqual(["1", "2"]);
    expect(screen.getByText(/Check the passage before you use a value/)).toBeInTheDocument();
    await userEvent.click(within(first).getByRole("button", { name: "Source 2: shop_rules.md, page 3 · Burrs" }));
    expect(within(screen.getByRole("dialog", { name: "shop_rules.md" })).getByText("Text of P2")).toBeInTheDocument();
  });
  it("shows every passage once, open, under the first sentence that cites it, with a note to check it", () => {
    showCard(answer());
    expect(screen.getByText("Check the passage: it may not answer your question.")).toBeInTheDocument();
    const under = (text: RegExp) => within(screen.getByText(text).closest("div")!).queryAllByRole("figure").map((f) => f.querySelector("blockquote")?.textContent);
    expect(under(/Use a tool/)).toEqual(["Text of P4", "Text of P2"]);
    expect(under(/Then assemble/)).toEqual([]);
    expect(within(screen.getByText(/Then assemble/).closest("p")!).getByRole("button", { name: /^Source 2/ })).toBeInTheDocument();
  });
  it("folds the closest passages when the documents do not answer", () => {
    showCard(answer({ outcome: "not_found", sentences: [], note: "x" }));
    expect(screen.getByText("Your documents do not seem to answer this.")).toBeInTheDocument();
    expect(screen.getByText("Closest passages, may not be relevant.").closest("details")).not.toHaveAttribute("open");
    expect(screen.queryByText(/Check the passage/)).toBeNull();
  });
  it("says that nothing went to a cloud model, with and without passages", () => {
    const { unmount } = showCard(answer({ outcome: "cloud_model", sentences: [] }));
    expect(screen.getByText(/^Your documents are not sent to a cloud provider, so no answer was written\. These/)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Closest passages" }).closest("details")).toBeNull();
    unmount();
    expect(leadOf(answer({ outcome: "cloud_model", sentences: [], passages: [] }))).toMatch(/No passage was found\.$/);
  });
  it("names an answer that was not written, and links to Knowledge when there are no documents", () => {
    const { unmount } = showCard(answer({ outcome: "passages_only", sentences: [] }));
    expect(screen.getByText(/could not write an answer that cites your documents/)).toBeInTheDocument();
    unmount();
    showCard(answer({ outcome: "no_documents", sentences: [], passages: [] }));
    expect(screen.getByRole("link")).toHaveAttribute("href", "/projects/proj_1/knowledge");
  });
  it("keeps the sentences of a deleted document and says that the passage is gone", async () => {
    showCard(answer({ passages: [passage("P2", { text: null, deleted: true }), passage("P4", { text: null, deleted: true })] }));
    expect(screen.getAllByText("Document deleted.")).toHaveLength(2);
    await userEvent.click(screen.getAllByRole("button", { name: /^Source 1/ })[0]!);
    expect(screen.getByRole("dialog")).toHaveTextContent("This document was deleted");
  });
  it("shows markup in a document or an answer as text", () => {
    const evil = "<img src=x onerror=alert(1)>";
    const { container } = showCard(answer({ outcome: "passages_only", sentences: [], passages: [passage("P1", { text: evil, document_name: evil })] }));
    expect(screen.getAllByText(evil)).toHaveLength(2);
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("chat", () => {
  const view = (over: Partial<RequestView>): RequestView => ({ id: "req_1", conversation_id: "conv_1", text: "what about burrs?", status: "completed", awaiting: null, questions: [], approval: null, plan: null, report: null, error: null, job_id: "job_1", job_status: "completed", ...over });
  const ev = (sequence: number, type: JobEvent["type"], payload = {}): JobEvent => ({ job_id: "job_1", sequence, type, timestamp: "2026-12-27T10:00:00Z", payload });
  it("shows a live answer once and announces it, not a validation", async () => {
    h.view = view({ answer: answer() });
    await useChat.getState().send("what about burrs?");
    for (const e of [ev(1, "started"), ev(2, "progress", { node: "answer_question" }), ev(3, "completed"), ev(3, "completed")]) h.onEvent?.(e);
    await settled();
    const s = useChat.getState();
    expect(s.items.map((i) => i.kind)).toEqual(["user", "steps", "answer"]);
    expect(s.items[1]).toMatchObject({ live: false, nodes: [{ label: "Looked in your documents" }] });
    expect(s.announcement).toBe("The answer from your documents is ready.");
    expect(s.run).toBe("idle");
  });
  it("shows the answer again in a reopened chat", async () => {
    h.requests = [{ id: "req_1", conversation_id: "conv_1", title: "", text: "", created_at: "" }];
    h.view = view({ answer: answer({ outcome: "not_found", sentences: [] }) });
    await useChat.getState().open("conv_1");
    expect(useChat.getState().items.map((i) => i.kind)).toEqual(["user", "answer"]);
  });
});

describe("knowledge page", () => {
  const choose = (testId: string, ...files: File[]) => fireEvent.change(screen.getByTestId(testId), { target: { files } });
  it("lists running uploads by name only, and says why one failed", async () => {
    h.list = { items: [DOC], indexing: [{ document_id: "art_2", job_id: "job_2", name: "scan.pdf" }] };
    h.jobs.job_2 = { status: "failed", error: { message: "The file has no text." } };
    showPage();
    const row = (await screen.findByRole("rowheader", { name: "scan.pdf" })).closest("tr")!;
    expect(row).toHaveTextContent("scan.pdfIndexing—");
    expect(within(row).queryByRole("button")).toBeNull();
    h.list = { items: [DOC], indexing: [] };
    expect(await screen.findByRole("alert", {}, { timeout: 4000 })).toHaveTextContent("scan.pdf was not added. The file has no text.");
    expect(screen.queryByRole("rowheader", { name: "scan.pdf" })).toBeNull();
  });
  it("shows a document once when it is ready but its job has not ended, and keeps checking", async () => {
    h.list = { items: [DOC], indexing: [{ document_id: DOC.id, job_id: "job_1", name: DOC.name }] };
    h.jobs.job_1 = { status: "completed" };
    showPage();
    const rows = await screen.findAllByRole("rowheader", { name: DOC.name });
    expect(rows.map((r) => r.closest("tr")!.textContent)).toEqual([expect.stringContaining("Ready")]);
    h.list = { items: [{ ...DOC, chunk_count: 3 }], indexing: [] };
    expect(await screen.findByText("Markdown, 3 passages", {}, { timeout: 4000 })).toBeInTheDocument();
  });
  it("uploads each file and names the one the server refuses", async () => {
    h.uploadError = new ApiError(409, "CONFLICT", "This file is already in the project's knowledge.");
    showPage();
    await screen.findByRole("button", { name: "Add documents" });
    choose("knowledge-file", new File(["a"], "a.md"), new File(["b"], "b.md"));
    await waitFor(() => expect(screen.getAllByRole("alert")).toHaveLength(2));
    expect(screen.getAllByRole("alert")[1]).toHaveTextContent("b.md was not added. This file is already in the project's knowledge.");
    expect(h.calls).toEqual([["upload", "a.md"], ["upload", "b.md"]]);
  });
  it("deletes only after a confirmation", async () => {
    showPage();
    await userEvent.click(await screen.findByRole("button", { name: "Delete shop_rules.md" }));
    expect(h.calls).toEqual([]);
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete document" }));
    await waitFor(() => expect(h.calls).toEqual([["remove", "proj_1", "art_1"]]));
  });
  it("pages through the passages of a document", async () => {
    const row = (n: number) => ({ chunk_id: `c${n}`, ordinal: n, text: `Passage ${n}`, page: n, heading_path: [] });
    h.pages = [{ items: [row(1)], next_cursor: "1" }, { items: [row(2)], next_cursor: null }];
    showPage();
    await userEvent.click(await screen.findByRole("button", { name: "Show passages of shop_rules.md" }));
    await userEvent.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByText("Passage 2")).toBeInTheDocument();
    expect(screen.getByText("Passage 1")).toBeInTheDocument();
    expect(screen.getByText("2 of 2 passages")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });
  it("searches without showing a score, and drops passages that share nothing", async () => {
    const hit = (n: number, score: number) => ({ chunk_id: `c${n}`, score, text: `Found ${n}`, citation: { document_id: "art_1", document_name: "shop_rules.md", page: null, heading_path: [] } });
    h.search = { hits: [hit(1, 0.4321), hit(2, 0)], note: "" };
    showPage();
    await userEvent.type(await screen.findByLabelText("Words or a question"), "burrs{Enter}");
    expect(await screen.findByText("Found 1")).toBeInTheDocument();
    expect(screen.getByText("Closest passages, may not be relevant.")).toBeInTheDocument();
    expect(screen.queryByText("Found 2")).toBeNull();
    expect(document.body.textContent).not.toMatch(/0\.43|43 ?%|score/i);
  });
  it("shows a search that fails as an error, not as an empty result", async () => {
    h.search = new ApiError(503, "LLM_UNAVAILABLE", "The embedding model is not reachable.");
    showPage();
    await userEvent.type(await screen.findByLabelText("Words or a question"), "burrs{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("not reachable");
    expect(screen.queryByText("No passage was found.")).toBeNull();
  });
  it("lists rules, deactivates after a confirmation and shows a refused upload", async () => {
    h.packs = [PACK, { ...PACK, id: "rp_0", version: 1, active: false }];
    showPage();
    expect((await screen.findAllByText(/at least 1.5 × hole diameter · saves nothing when missed/)).length).toBe(2);
    expect(screen.getAllByRole("button", { name: /^Deactivate/ })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Deactivate My rules version 2" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Deactivate" }));
    await waitFor(() => expect(h.calls).toEqual([["deactivate", "proj_1", "rp_1"]]));
    choose("rule-pack-file", new File(["x"], "pack.yaml"));
    expect(await screen.findByText("A rule pack with this id needs a higher version number.")).toBeInTheDocument();
  });
  // F59 session 4: a limit is a value, so it is never folded. `toBeVisible`, because `findByText` also finds folded text.
  it("shows every limit of a rule pack without a click, also of one that is not active", async () => {
    h.packs = [PACK, { ...PACK, id: "rp_0", version: 1, active: false }];
    showPage();
    const limits = await screen.findAllByText(/at least 1.5 × hole diameter/);
    expect(limits).toHaveLength(2);
    for (const limit of limits) expect(limit).toBeVisible();
    expect(screen.getAllByText(/A pass does not mean that the part is safe or meets a standard/)[0]).toBeVisible();
  });
  it("says that the rules cannot be shown when the stored file was changed", async () => {
    h.packs = [{ ...PACK, integrity_ok: false, rules: null }];
    showPage();
    expect(await screen.findByText(/The stored file was changed outside the app/)).toBeVisible();
  });
  it("names a running upload in plain words, and the file types also when there are documents", async () => {
    h.list = { items: [DOC], indexing: [{ document_id: "art_new", job_id: "job_new", name: "scan.pdf" }] };
    h.jobs = { job_new: { status: "running" } };
    showPage();
    const box = within(await docs());
    expect(await box.findByText(/the file is being read/)).toBeVisible();
    expect(box.getByText(/PDF, Word, Markdown or text files, up to 20 MB each/)).toBeVisible();
  });
  it("shows a viewer everything and no way to change it", async () => {
    h.role = "viewer";
    h.packs = [PACK];
    showPage();
    expect(await screen.findByRole("button", { name: "Show passages of shop_rules.md" })).toBeInTheDocument();
    await screen.findByText(/My rules/);
    expect(screen.queryByRole("button", { name: /Delete|Add|Deactivate/ })).toBeNull();
    expect(screen.queryByTestId("knowledge-file")).toBeNull();
  });
  it("tells an empty project what to add", async () => {
    h.list = { items: [], indexing: [] };
    showPage();
    expect(within(await docs()).getByText(/No documents yet\. Add PDF/)).toBeInTheDocument();
  });
});
