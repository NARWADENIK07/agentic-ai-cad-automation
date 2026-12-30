import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import type { JobEvent, RequestView } from "../../services/chat-api";
import type { DrawingGate, DrawingItem, UploadedDrawing } from "../../services/intake-api";
import { useAttachment } from "../../stores/attachment";
import { settled, useChat } from "../../stores/chat";
import { Composer, DRAWING_REQUEST } from "../chat/Composer";
import { provenance, type ChatItem } from "../chat/model";
import { PlanCard } from "../chat/PlanCard";
import { ConfirmationCard } from "./ConfirmationCard";
import { evaluate, needsUnit, summary, toMm } from "./model";
import { UploadedDrawings } from "./UploadedDrawings";

const h = vi.hoisted(() => ({
  streams: [] as { jobId: string; onEvent: (e: unknown) => void }[], calls: [] as unknown[][], view: null as unknown,
  list: [] as unknown[], retention: null as number | null, uploadError: null as unknown, removeError: null as unknown, confirmError: null as unknown, createError: null as unknown, requests: [] as unknown[],
}));
vi.mock("../../services/job-stream", () => ({ followJob: (o: { jobId: string; onEvent: (e: unknown) => void }) => { h.streams.push(o); return { close: () => undefined }; } }));
vi.mock("../../services/intake-api", async (orig) => ({
  ...(await orig<typeof import("../../services/intake-api")>()),
  intakeApi: {
    upload: (...a: unknown[]) => { h.calls.push(["upload", ...a]); return h.uploadError ? Promise.reject(h.uploadError) : Promise.resolve({ drawing_id: "art_1", job_id: "job_read" }); },
    list: () => Promise.resolve({ items: h.list, next_cursor: null, retention_days: h.retention }),
    remove: (...a: unknown[]) => { h.calls.push(["remove", ...a]); return h.removeError ? Promise.reject(h.removeError) : Promise.resolve(); },
    source: () => Promise.reject(new Error("no file in this test")),
  },
}));
vi.mock("../../services/chat-api", async (orig) => {
  const real = await orig<typeof import("../../services/chat-api")>();
  const note = (name: string, error?: () => unknown) => (...a: unknown[]) => { h.calls.push([name, ...a]); const e = error?.(); return e ? Promise.reject(e) : Promise.resolve({ id: "req_1", conversation_id: "conv_1", job_id: "job_1" }); };
  return { ...real, chatApi: {
    projects: () => Promise.resolve([{ id: "proj_1", name: "P" }]), diagnostics: () => Promise.resolve({ adapters: ["mock"], default_adapter: "mock", model: null }), liveView: () => Promise.reject(new Error("off")),
    list: () => Promise.resolve(h.requests), events: () => Promise.resolve([]), get: () => Promise.resolve(h.view),
    create: note("create", () => h.createError), confirmDrawing: note("confirmDrawing", () => h.confirmError), cancel: note("cancel"),
  } };
});

const item = (id: string, over: Partial<DrawingItem> = {}): DrawingItem => ({
  id, kind: "length", raw_text: "120", value_mm: 120, count: null, page: 1, x: 0.1, y: 0.1, w: 0.1, h: 0.05, confidence: 1, source: "pdf_text", status: "ok", reasons: [], candidates: [], field: null, critical: false, confirmed: false, ...over,
});
const LENGTH = item("a", { field: "plate_length", critical: true, reasons: ["role_guess"] });
const HOLE = item("b", { kind: "diameter", raw_text: "4x Ø6", value_mm: 6, count: 4, field: "hole_diameter", critical: true });
const CLASH = item("c", { raw_text: "8O", value_mm: null, status: "conflict", reasons: ["stray_glyph"] });
const OTHER = item("d", { raw_text: "80.00", value_mm: 80 });
const RADIUS = item("e", { kind: "radius", raw_text: "R4", value_mm: 4 });
const gate = (items: DrawingItem[], pending: string[], over: Partial<DrawingGate> = {}): DrawingGate => ({ source: { name: "plate.pdf", sha256: "x", pages: 1, unit: "mm" }, items, pending: pending.map((item_id) => ({ item_id })), notes: [], notice: null, places_shown: true, ...over });
const FULL = gate([LENGTH, HOLE, CLASH, OTHER, RADIUS], ["a", "b", "c"]);

describe("card state", () => {
  it("cannot be sent before every waiting value has its own decision", () => {
    expect(evaluate(FULL, {})).toMatchObject({ undecided: 3, canSend: false, decisions: [] });
    expect(evaluate(FULL, { a: { choice: "accept" }, b: { choice: "accept" } })).toMatchObject({ undecided: 1, canSend: false });
    const done = evaluate(FULL, { a: { choice: "accept" }, b: { choice: "correct", value: "6.5" }, c: { choice: "reject" } });
    expect(done).toMatchObject({ undecided: 0, canSend: true });
    expect(done.decisions).toEqual([{ item_id: "a", action: "accept" }, { item_id: "b", action: "correct", value_mm: 6.5 }, { item_id: "c", action: "reject" }]);
  });
  it("does not accept a conflict or a value without a number", () => {
    expect(evaluate(FULL, { a: { choice: "accept" }, b: { choice: "accept" }, c: { choice: "accept" } })).toMatchObject({ undecided: 1, canSend: false });
  });
  it("takes an edit only as one positive number and turns inches into millimetres", () => {
    for (const bad of ["", " ", "0", "-3", "12,5", "1e3", "12 mm", "Infinity", "0x10"]) expect(toMm(bad, "mm")).toBeNull();
    expect(toMm(" 12.5 ", "mm")).toBe(12.5);
    expect(toMm("0.5", "in")).toBeCloseTo(12.7, 9);
    const inches = gate([LENGTH], ["a"], { source: { ...FULL.source, unit: "in" } });
    expect(evaluate(inches, { a: { choice: "correct", value: "2" } }).decisions[0]!.value_mm).toBeCloseTo(50.8, 9);
  });
  it("uses another value only when the person says what it is", () => {
    const g = gate([LENGTH, OTHER, RADIUS], ["a"]);
    expect(evaluate(g, { a: { choice: "accept" } }).decisions).toHaveLength(1);
    expect(evaluate(g, { a: { choice: "accept" }, d: { field: "plate_width" } }).decisions[1]).toEqual({ item_id: "d", action: "accept", field: "plate_width" });
  });
  it("names two different values for one role and allows equal ones", () => {
    const g = gate([LENGTH, OTHER], ["a"]);
    const two = evaluate(g, { a: { choice: "accept" }, d: { field: "plate_length" } });
    expect(two.duplicates).toEqual([{ field: "plate_length", texts: ["120", "80.00"] }]);
    expect(two.canSend).toBe(false);
    expect(evaluate(g, { a: { choice: "reject" }, d: { field: "plate_length" } }).canSend).toBe(true);
    const same = gate([LENGTH, item("d", { raw_text: "120.0" })], ["a"]);
    expect(evaluate(same, { a: { choice: "accept" }, d: { field: "plate_length" } }).canSend).toBe(true);
    const counts = gate([HOLE, { ...HOLE, id: "f", raw_text: "2x Ø6", count: 2 }], ["b", "f"]);
    expect(evaluate(counts, { b: { choice: "accept" }, f: { choice: "accept" } }).canSend).toBe(false);
  });
  it("asks for the unit first when values wait for it", () => {
    const g = gate([item("a", { value_mm: null, status: "uncertain", reasons: ["unit_unknown"] })], ["a"], { source: { ...FULL.source, unit: null } });
    expect(needsUnit(g)).toBe(true);
    expect(evaluate(g, { a: { choice: "reject" } }).canSend).toBe(false);
    expect(needsUnit(FULL)).toBe(false);
  });
  it("says in words what was sent", () => {
    expect(summary(FULL, [{ item_id: "a", action: "accept" }, { item_id: "b", action: "correct", value_mm: 6.5 }, { item_id: "c", action: "reject" }])).toEqual([
      "Plate length: 120.00 mm, confirmed by you", "Hole diameter: 6.50 mm, entered by you", "“8O”: “8O” rejected by you",
    ]);
  });
});

const card = (g: DrawingGate, over: Partial<Extract<ChatItem, { kind: "drawing" }>> = {}): Extract<ChatItem, { kind: "drawing" }> => ({ id: "drawing-req_1", kind: "drawing", requestId: "req_1", drawingId: "art_1", deleted: false, gate: g, state: "open", sent: null, ...over });
const show = (g: DrawingGate, over = {}) => {
  const fns = { onUnit: vi.fn(), onDecide: vi.fn(), onCancel: vi.fn() };
  const ui = (x: DrawingGate) => <ConfirmationCard item={card(x, over)} projectId="proj_1" {...fns} />;
  const view = render(ui(g));
  return { ...fns, again: (x: DrawingGate) => view.rerender(ui(x)) };
};
const decide = (n: number, name: string) => userEvent.click(within(screen.getByRole("radiogroup", { name: `Decision about value ${n}` })).getByRole("radio", { name }));

describe("confirmation card", () => {
  it("offers one decision per value, no confirm for a conflict, and no way to confirm all", async () => {
    const { onDecide } = show(FULL);
    const go = screen.getByRole("button", { name: "Continue" });
    expect(go).toBeDisabled();
    expect(screen.queryByRole("button", { name: /all/i })).toBeNull();
    expect(within(screen.getByRole("radiogroup", { name: "Decision about value 3" })).queryByRole("radio", { name: "Confirm" })).toBeNull();
    await decide(1, "Confirm");
    await decide(2, "Confirm");
    expect(go).toBeDisabled();
    expect(screen.getByText("1 value still needs a decision.")).toBeInTheDocument();
    await decide(3, "Reject");
    await userEvent.click(go);
    expect(onDecide).toHaveBeenCalledWith([{ item_id: "a", action: "accept" }, { item_id: "b", action: "accept" }, { item_id: "c", action: "reject" }]);
  });
  it("keeps what was entered when the server refuses, and shows its reason", async () => {
    const { again } = show(FULL);
    await decide(2, "Edit");
    await userEvent.type(screen.getByLabelText("Right value (mm)"), "6.5");
    again({ ...FULL, notice: "Two different values are confirmed." });
    expect(screen.getByRole("alert")).toHaveTextContent("Two different values are confirmed.");
    expect(screen.getByLabelText("Right value (mm)")).toHaveValue("6.5");
  });
  it("asks for the unit alone, first", async () => {
    const { onUnit } = show(gate([item("a", { value_mm: null, status: "uncertain", reasons: ["unit_unknown"] })], ["a"], { source: { ...FULL.source, unit: null } }));
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Inches (in)" }));
    expect(onUnit).toHaveBeenCalledWith("in");
  });
  it("shows text from the sheet as text, and says when the original cannot be shown or marked", async () => {
    const { container } = render(<ConfirmationCard item={card(gate([item("a", { raw_text: "<img src=x onerror=alert(1)>", critical: true })], ["a"], { places_shown: false }))} projectId="proj_1" onUnit={vi.fn()} onDecide={vi.fn()} onCancel={vi.fn()} />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(/<img src=x/)).toBeInTheDocument();
    expect(screen.getByText("The places of the values cannot be marked on this page.")).toBeInTheDocument();
    expect(await screen.findByText(/The original drawing cannot be shown here/)).toBeInTheDocument();
    expect(screen.getByRole("radiogroup")).toBeInTheDocument();
  });
  it("offers a radius no role and a diameter only the hole", () => {
    show(FULL);
    const roles = (n: number) => within(screen.getByRole("radiogroup", { name: `Decision about value ${n}` }).closest("li")!).getByRole("combobox");
    expect(within(roles(2)).getAllByRole("option").map((o) => o.textContent)).toEqual(["Hole diameter"]);
    expect(screen.getByText("“R4”").closest("li")!.querySelector("select")).toBeNull();
  });
});

const ev = (sequence: number, type: JobEvent["type"], payload: Record<string, unknown> = {}): JobEvent => ({ job_id: "job_1", sequence, type, timestamp: `2026-12-27T10:00:0${sequence}Z`, payload });
const reading = (e: JobEvent) => h.streams.filter((s) => s.jobId === "job_read").at(-1)!.onEvent(e);
const request = async (...events: JobEvent[]) => { for (const e of events) h.streams.filter((s) => s.jobId === "job_1").at(-1)!.onEvent(e); await settled(); };
const view = (over: Partial<RequestView>): RequestView => ({ id: "req_1", status: "x", awaiting: null, questions: [], approval: null, plan: null, report: null, error: null, job_id: "job_1", job_status: "started", drawing_id: "art_1", drawing_deleted: false, ...over });
const PDF = () => new File(["%PDF-"], "plate.pdf", { type: "application/pdf" });
const called = (name: string) => h.calls.filter((c) => c[0] === name);

beforeEach(() => {
  Object.assign(h, { streams: [], calls: [], view: null, list: [], retention: null, uploadError: null, removeError: null, confirmError: null, createError: null, requests: [] });
  useAttachment.getState().clear();
  useChat.getState().reset();
});

describe("composer with a drawing", () => {
  it("blocks Send while the drawing is read, then fills the message and sends the drawing once", async () => {
    render(<MemoryRouter><Composer /></MemoryRouter>);
    await userEvent.upload(screen.getByTestId("drawing-file"), PDF());
    await waitFor(() => expect(screen.getByTestId("attached")).toHaveTextContent("Reading…"));
    await userEvent.type(screen.getByLabelText("Describe a part or a change"), "x{Enter}");
    expect(called("create")).toHaveLength(0);
    await userEvent.clear(screen.getByLabelText("Describe a part or a change"));
    reading(ev(3, "completed", { value_count: 13 }));
    await waitFor(() => expect(screen.getByTestId("attached")).toHaveTextContent("13 values found"));
    expect(screen.getByLabelText("Describe a part or a change")).toHaveValue(DRAWING_REQUEST);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(called("create")).toHaveLength(1));
    expect(called("create")[0]!.at(-1)).toBe("art_1");
    expect(screen.queryByTestId("attached")).toBeNull();
    expect(useChat.getState().items[0]).toMatchObject({ kind: "user", drawing: { id: "art_1", name: "plate.pdf" } });
  });
  it("shows why a drawing was not read and does not send without it until it is removed", async () => {
    render(<MemoryRouter><Composer /></MemoryRouter>);
    await userEvent.upload(screen.getByTestId("drawing-file"), PDF());
    await waitFor(() => expect(h.streams).toHaveLength(1));
    reading(ev(2, "failed", { error: { code: "INVALID_PARAMETERS", message: "The PDF could not be read.", retryable: false } }));
    await waitFor(() => expect(screen.getByTestId("attached")).toHaveTextContent("The PDF could not be read."));
    await userEvent.type(screen.getByLabelText("Describe a part or a change"), "make it");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Remove plate.pdf" }));
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });
  it("shows a refused upload and refuses a large file without sending it", async () => {
    h.uploadError = new ApiError(403, "PERMISSION_DENIED", "Your role does not allow this.");
    render(<MemoryRouter><Composer /></MemoryRouter>);
    await userEvent.upload(screen.getByTestId("drawing-file"), PDF());
    await waitFor(() => expect(screen.getByTestId("attached")).toHaveTextContent("Your role does not allow this."));
    const big = PDF();
    Object.defineProperty(big, "size", { value: 21 * 1024 * 1024 });
    await userEvent.upload(screen.getByTestId("drawing-file"), big);
    await waitFor(() => expect(screen.getByTestId("attached")).toHaveTextContent("larger than 20 MiB"));
    expect(called("upload")).toHaveLength(1);
  });
  it("says Stopping until the reading has ended", async () => {
    render(<MemoryRouter><Composer /></MemoryRouter>);
    await userEvent.upload(screen.getByTestId("drawing-file"), PDF());
    await waitFor(() => expect(screen.getByTestId("attached")).toHaveTextContent("Reading…"));
    await userEvent.click(screen.getByRole("button", { name: "Remove plate.pdf" }));
    expect(screen.getByTestId("attached")).toHaveTextContent("Stopping…");
    expect(called("cancel")[0]!.slice(1)).toEqual(["proj_1", "job_read"]);
    reading(ev(3, "cancelled"));
    await waitFor(() => expect(screen.queryByTestId("attached")).toBeNull());
  });
  it("sends the same drawing again when a failed request is retried", async () => {
    await useAttachment.getState().attach(PDF(), () => Promise.resolve("proj_1"));
    reading(ev(3, "completed", { value_count: 1 }));
    h.createError = new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond.", true);
    await useChat.getState().send("make it");
    h.createError = null;
    await useChat.getState().retry();
    expect(called("create").map((c) => c.at(-1))).toEqual(["art_1", "art_1"]);
  });
});

describe("chat with a drawing", () => {
  const ask = async () => {
    await useAttachment.getState().attach(PDF(), () => Promise.resolve("proj_1"));
    reading(ev(3, "completed", { value_count: 5 }));
    await useChat.getState().send("make it");
    h.view = view({ awaiting: "drawing_confirmation", drawing_confirmation: FULL });
    await request(ev(1, "queued"), ev(2, "started"), ev(3, "progress", { phase: "drawing_confirmation_required", items: ["a"] }));
  };
  const cards = () => useChat.getState().items.filter((i) => i.kind === "drawing");

  it("shows one card, sends the decisions, and shows a refusal on the same card", async () => {
    await ask();
    expect(cards()).toHaveLength(1);
    expect(useChat.getState()).toMatchObject({ run: "waiting", announcement: "Check the values read from the drawing." });
    await useChat.getState().decideDrawing([{ item_id: "a", action: "accept" }]);
    expect(called("confirmDrawing")[0]!.slice(1)).toEqual(["proj_1", "req_1", [{ item_id: "a", action: "accept" }], undefined]);
    expect(cards()[0]).toMatchObject({ state: "sent" });
    h.view = view({ awaiting: "drawing_confirmation", drawing_confirmation: { ...FULL, notice: "Refused." } });
    await request(ev(4, "progress", { phase: "resumed" }), ev(5, "progress", { phase: "drawing_confirmation_required" }));
    expect(cards()).toHaveLength(1);
    expect(cards()[0]).toMatchObject({ id: "drawing-req_1", state: "open", gate: { notice: "Refused." } });
    expect(useChat.getState().items.at(-1)!.kind).toBe("drawing");
  });
  it("opens the card again when the decision did not reach the server", async () => {
    await ask();
    h.confirmError = new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond.", true);
    await useChat.getState().decideDrawing([]);
    expect(cards()[0]).toMatchObject({ state: "open" });
  });
  it("shows the waiting card again from the history", async () => {
    h.requests = [{ id: "req_1", conversation_id: "conv_1", title: "t", text: "make it", created_at: "2026-12-27" }];
    h.view = view({ text: "make it", awaiting: "drawing_confirmation", job_status: "needs_clarification", drawing_confirmation: FULL });
    await useChat.getState().open("conv_1");
    expect(useChat.getState().items.map((i) => i.kind)).toEqual(["user", "drawing"]);
    expect(useChat.getState()).toMatchObject({ run: "waiting" });
    expect(cards()[0]).toMatchObject({ drawingId: "art_1", state: "open" });
  });
});

describe("other values of the drawing (F59 session 2)", () => {
  it("names them on the closed line, with their problem when they have no number", () => {
    const noNumber = item("f", { raw_text: "1O.5", value_mm: null });
    render(<ConfirmationCard item={{ id: "drawing-1", kind: "drawing", requestId: "r", drawingId: null, deleted: false, gate: gate([LENGTH, OTHER, RADIUS, noNumber], ["a"]), state: "open", sent: null } as unknown as Extract<ChatItem, { kind: "drawing" }>} projectId="p" onUnit={vi.fn()} onDecide={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText("Other values read (3), not used: 80.00 mm, R 4.00 mm, “1O.5” (no value)")).toBeVisible();
  });
});

describe("plan from a drawing", () => {
  const p = { id: "plate_length", name: "Plate length", value: 120, unit: "mm", source: "extracted" as const, confirmed: true };
  it("says that the person confirmed the value, only for a drawing and only when confirmed", () => {
    expect(provenance(p, true).label).toBe("Confirmed by you from the drawing");
    expect(provenance(p).label).toBe("Extracted from your message");
    expect(provenance({ ...p, confirmed: false }, true)).toMatchObject({ label: "Assumed", assumed: true });
  });
  it("says when the original was deleted", () => {
    const plan = { plan_id: "p", document_name: "plate", risk: "low" as const, summary: "s", parameters: [p], steps: [], expectations: [], expected_outputs: [], assumptions: [], limitations: [] };
    render(<ToastProvider><PlanCard item={{ id: "x", kind: "plan", requestId: "r", approval: { plan, plan_hash: "h", policy: null }, decision: "approved", drawing: { id: "art_1", name: "plate.pdf", deleted: true } }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} /></ToastProvider>);
    expect(screen.getByTestId("plan-drawing")).toHaveTextContent("From the drawing plate.pdf (original deleted)");
  });
});

describe("uploaded drawings on the project page", () => {
  const row = (over: Partial<UploadedDrawing> = {}): UploadedDrawing => ({ id: "art_1", name: "plate.pdf", kind: "pdf", status: "ready", size_bytes: 1, uploaded_at: "2026-12-27T10:00:00Z", unit: "mm", value_count: 13, job_id: null, ...over });
  const open = (role: string) => render(<ToastProvider><UploadedDrawings projectId="proj_1" role={role} /></ToastProvider>);
  it("invites to attach one when there is none", async () => {
    open("owner");
    expect(await screen.findByText(/No uploaded drawings/)).toBeInTheDocument();
    expect(screen.queryByText(/Retention/)).toBeNull();
  });
  it("deletes only after a question, and shows why it was refused", async () => {
    h.list = [row(), row({ id: "art_2", name: "cut.png", status: "failed", value_count: null })];
    h.retention = 30;
    h.removeError = new ApiError(409, "CONFLICT", "A request still uses this drawing.");
    open("engineer");
    expect(await screen.findByText("Retention setting: 30 days (not deleted automatically yet)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open cut.png" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Delete plate.pdf" }));
    expect(called("remove")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Delete drawing" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A request still uses this drawing.");
    h.removeError = null;
    await userEvent.click(screen.getByRole("button", { name: "Delete drawing" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(called("remove").at(-1)!.slice(1)).toEqual(["proj_1", "art_1"]);
  });
  it("does not offer Delete to a viewer", async () => {
    h.list = [row()];
    open("viewer");
    expect(await screen.findByRole("button", { name: "Open plate.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete plate.pdf" })).toBeNull();
  });
});

describe("the PDF library", () => {
  it("is pinned to one version that has the fixes of 6.2.108", () => {
    const wanted = (JSON.parse(readFileSync("package.json", "utf8")) as { dependencies: Record<string, string> }).dependencies["pdfjs-dist"]!;
    const locked = (JSON.parse(readFileSync("package-lock.json", "utf8")) as { packages: Record<string, { version: string }> }).packages["node_modules/pdfjs-dist"]!.version;
    expect(wanted).toMatch(/^\d+\.\d+\.\d+$/);
    expect(locked).toBe(wanted);
    const [major, minor, patch] = wanted.split(".").map(Number) as [number, number, number];
    expect(major * 1e6 + minor * 1e3 + patch).toBeGreaterThanOrEqual(6_002_108);
  });
  it("runs no code from a string", () => {
    for (const file of ["pdf.mjs", "pdf.worker.min.mjs"]) expect(readFileSync(`node_modules/pdfjs-dist/legacy/build/${file}`, "utf8")).not.toMatch(/\beval\(|new Function\(/);
  });
});
