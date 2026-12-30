import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import type { Approval, JobEvent, Plan, RequestView } from "../../services/chat-api";
import { ApiError } from "../../services/api";
import { useAuth } from "../../stores/auth";
import { settled, useChat } from "../../stores/chat";
import { Composer } from "./Composer";
import { PlanCard } from "./PlanCard";
import { assumedIds, buildOperations, canApprove, formatQuantity, paramLines, provenance } from "./model";

const hoisted = vi.hoisted(() => ({ onEvent: null as null | ((e: unknown) => void), view: null as unknown, calls: [] as string[], approveError: null as unknown, live: null as unknown }));

vi.mock("../../services/job-stream", () => ({
  followJob: (o: { onEvent: (e: unknown) => void }) => {
    hoisted.onEvent = o.onEvent;
    return { close: () => undefined };
  },
}));
vi.mock("../../services/chat-api", async (orig) => {
  const real = await orig<typeof import("../../services/chat-api")>();
  const note = (name: string) => (...a: unknown[]) => { hoisted.calls.push(`${name}:${a.slice(2).map((x) => JSON.stringify(x)).join(",")}`); return Promise.resolve({ id: "req_1", conversation_id: "conv_1", job_id: "job_1" }); };
  return {
    ...real,
    chatApi: {
      projects: () => Promise.resolve([{ id: "proj_1", name: "P" }]),
      createProject: () => Promise.resolve({ id: "proj_1", name: "P" }),
      diagnostics: () => Promise.resolve({ adapters: ["mock"], default_adapter: "mock", model: { id: "m", is_local: true } }),
      liveView: () => (hoisted.live ? Promise.resolve(hoisted.live) : Promise.reject(new Error("no answer"))),
      list: () => Promise.resolve([]),
      events: () => Promise.resolve([]),
      get: () => Promise.resolve(hoisted.view),
      create: note("create"), clarify: note("clarify"),
      approve: (...a: unknown[]) => (hoisted.approveError ? Promise.reject(hoisted.approveError) : note("approve")(...a)), reject: note("reject"), edit: note("edit"), cancel: note("cancel"),
    },
  };
});

const plan = (over: Partial<Plan> = {}): Plan => ({
  plan_id: "plan_1", document_name: "mounting_plate", risk: "low", summary: "Create new part 'mounting_plate' in 2 steps.",
  parameters: [
    { id: "plate_length", name: "Plate length", value: 120, unit: "mm", source: "user", confirmed: true },
    { id: "hole_edge_offset", name: "Hole offset from the edges", value: 10, unit: "mm", source: "default", confirmed: false },
  ],
  steps: [
    { step: 0, feature_id: "base_sketch", operation: "create_sketch", operation_id: "op_1", description: "Sketch a rectangle.", translation: "native", params: { plane: "XY", length: { value: 10, unit: "mm" } } },
    { step: 1, feature_id: "base_pad", operation: "add_pad", operation_id: "op_2", description: "Pad it.", translation: "translated", params: { sketch_id: "base_sketch" } },
  ],
  expectations: [], expected_outputs: [], assumptions: [], limitations: [], ...over,
});
const approval = (p: Plan, explicit = false): Approval => ({ plan: p, plan_hash: "hash1", policy: { risk: p.risk, approval_required: true, explicit_confirmation: explicit, reasons: [] } });
const view = (over: Partial<RequestView>): RequestView => ({
  id: "req_1", status: "x", awaiting: null, questions: [], approval: null, plan: null, report: null, error: null, job_id: "job_1", job_status: "started", ...over,
});
const ev = (sequence: number, type: JobEvent["type"], payload: Record<string, unknown> = {}): JobEvent => ({ job_id: "job_1", sequence, type, timestamp: `2026-12-15T10:00:0${sequence}Z`, payload });
const deliver = async (...events: JobEvent[]) => { for (const e of events) hoisted.onEvent?.(e); await settled(); };

describe("model helpers", () => {
  it("shows value and unit, and a default or unconfirmed value as Assumed", () => {
    expect(formatQuantity(120, "mm")).toBe("120.00 mm");
    expect(formatQuantity(4, "count")).toBe("4");
    const p = plan();
    expect(provenance(p.parameters[0]!)).toMatchObject({ label: "You specified", assumed: false });
    expect(provenance(p.parameters[1]!)).toMatchObject({ label: "Assumed", assumed: true });
    expect(provenance({ ...p.parameters[0]!, confirmed: false }).assumed).toBe(true);
    expect(assumedIds(p)).toEqual(["hole_edge_offset"]);
    expect(canApprove(p, new Set())).toBe(false);
    expect(canApprove(p, new Set(["hole_edge_offset"]))).toBe(true);
  });
  it("flattens operation parameters with units", () => {
    expect(paramLines({ plane: "XY", length: { value: 10, unit: "mm" }, geometry: [1, 2] })).toEqual(["plane: XY", "length: 10.00 mm", "geometry: 2 items"]);
  });
  it("marks the step after the executed ones as failed when the report has an error", () => {
    const ops = buildOperations({ executed: [{ step: 0, operation: "create_sketch", operation_id: "o", attempt: 1 }], error: { code: "EXECUTION_FAILED", message: "x" } } as never, plan());
    expect(ops.map((o) => o.status)).toEqual(["done", "failed"]);
  });
});

describe("plan card", () => {
  const setup = (p: Plan, explicit = false) => {
    const fns = { onApprove: vi.fn(), onReject: vi.fn(), onEdit: vi.fn() };
    render(<ToastProvider><PlanCard item={{ id: "plan-1", kind: "plan", requestId: "req_1", approval: approval(p, explicit), decision: "pending" }} {...fns} /></ToastProvider>);
    return fns;
  };
  it("keeps Approve disabled while a parameter is assumed, enables it after the user confirms", async () => {
    const fns = setup(plan());
    const approve = screen.getByRole("button", { name: "Approve and run" });
    expect(approve).toBeDisabled();
    expect(screen.getByText("Assumed")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: /Confirm hole offset from the edges 10.00 mm/ }));
    expect(approve).toBeEnabled();
    await userEvent.click(approve);
    expect(fns.onApprove).toHaveBeenCalledOnce();
  });
  it("is enabled at once when nothing is assumed", () => {
    setup(plan({ parameters: plan().parameters.slice(0, 1) }));
    expect(screen.getByRole("button", { name: "Approve and run" })).toBeEnabled();
  });
  it("asks for the document name before a high-risk approval", async () => {
    const fns = setup(plan({ risk: "high", parameters: [] }), true);
    await userEvent.click(screen.getByRole("button", { name: "Approve and run" }));
    const dialog = screen.getByRole("dialog");
    const confirm = screen.getAllByRole("button", { name: "Approve and run" }).at(-1)!;
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Document name"), "mounting_plate");
    expect(dialog).toBeInTheDocument();
    await userEvent.click(confirm);
    expect(fns.onApprove).toHaveBeenCalledOnce();
  });
  it("edit sends only changed values, keyed by parameter id", async () => {
    const fns = setup(plan({ parameters: plan().parameters.slice(0, 1) }));
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    const field = screen.getByLabelText("Plate length");
    await userEvent.clear(field);
    await userEvent.type(field, "150 mm");
    await userEvent.click(screen.getByRole("button", { name: "Build new plan" }));
    expect(fns.onEdit).toHaveBeenCalledWith({ plate_length: "150 mm" });
  });
});

describe("chat store", () => {
  beforeEach(() => { useChat.getState().reset(); hoisted.calls.length = 0; hoisted.view = null; localStorage.clear(); });

  it("builds the flagship conversation from events and views, and applies each event once", async () => {
    await useChat.getState().send("Create a plate");
    expect(hoisted.calls[0]).toContain("create:");
    const kinds = () => useChat.getState().items.map((i) => i.kind);
    await deliver(ev(1, "queued"), ev(2, "started"), ev(3, "progress", { node: "classify_intent", status: "classified" }));
    expect(kinds()).toEqual(["user", "steps"]);

    hoisted.view = view({ awaiting: "clarification", questions: [{ field: "hole_edge_offset", question: "How far?", choices: [] }], job_status: "needs_clarification" });
    const pause = ev(4, "progress", { phase: "clarification_required", fields: ["hole_edge_offset"] });
    await deliver(pause, pause); // a replayed event must not add a second card
    expect(kinds()).toEqual(["user", "steps", "clarification"]);
    expect(useChat.getState().run).toBe("waiting");

    await useChat.getState().answer({ hole_edge_offset: "10 mm" });
    expect(hoisted.calls.at(-1)).toContain('clarify:{"hole_edge_offset":"10 mm"}');
    hoisted.view = view({ awaiting: "approval", approval: approval(plan({ parameters: [] })), plan: plan({ parameters: [] }), job_status: "approval_required" });
    await deliver(ev(5, "progress", { phase: "resumed" }), ev(6, "approval_required", { plan_hash: "hash1" }));
    expect(kinds()).toEqual(["user", "steps", "clarification", "steps", "plan"]);

    await useChat.getState().approve();
    expect(hoisted.calls.at(-1)).toContain('approve:"hash1"');
    expect(useChat.getState().notice).toBe("Approved");
    hoisted.view = view({ status: "completed", job_status: "completed", plan: plan({ parameters: [] }), report: {
      outcome: "Completed and validated.", status: "completed", requested: "", plan: { plan_id: "p", summary: "", steps: [] },
      executed: [{ step: 0, operation: "create_sketch", operation_id: "o", attempt: 1 }, { step: 1, operation: "add_pad", operation_id: "o2", attempt: 1 }],
      attempts: 2, validated: [{ source: "plan_expectations", status: "pass", checks: [{ id: "exp_bbox_x", expected: 120, measured: 120, status: "pass" }] }],
      revision: null, limitations: [], error: null, disclaimer: "",
    } });
    await deliver(ev(7, "progress", { phase: "resumed" }), ev(8, "validation_started"), ev(9, "completed", { request_status: "completed" }));
    const s = useChat.getState();
    expect(s.items.map((i) => i.kind).slice(-3)).toEqual(["steps", "assistant", "validation"]);
    const steps = s.items.filter((i) => i.kind === "steps").at(-1);
    expect(steps && steps.kind === "steps" && steps.operations.map((o) => o.status)).toEqual(["done", "done"]);
    expect(s.run).toBe("idle");
    expect(s.announcement).toMatch(/finished/);
  });

  it("a change that changes nothing is a plain answer: no plan, no checks, no error, no revision (D-074)", async () => {
    const text = "Nothing to change: the thickness of plate is already 12 mm. No new revision was saved.";
    await useChat.getState().send("Make the plate 12 mm thick");
    hoisted.view = view({ status: "completed", job_status: "completed", report: {
      outcome: text, status: "completed", requested: "", plan: { plan_id: "", summary: "", steps: [] }, executed: [], attempts: 0, validated: [],
      change: { change_id: "chg_1", status: "unchanged", document: "plate", change: { feature_id: "base_pad", parameter: "length", old_mm: 12, new_mm: 12 }, affected_features: [], volume_delta_mm3: 0, warnings: ["NOTHING_TO_CHANGE"], not_analyzed: [] },
      revision: null, limitations: [], error: null, disclaimer: "",
    } });
    await deliver(ev(1, "queued"), ev(2, "completed", { request_status: "completed" }));
    const { items, run } = useChat.getState();
    expect(items.filter((i) => i.kind !== "steps").map((i) => i.kind)).toEqual(["user", "assistant"]);
    expect(items.at(-1)).toMatchObject({ kind: "assistant", text });
    expect(run).toBe("idle");
  });

  it("a failed job becomes an error card with a retry for a retryable error", async () => {
    await useChat.getState().send("Create a plate");
    hoisted.view = view({ job_status: "failed" });
    await deliver(ev(1, "queued"), ev(2, "failed", { error: { code: "EXECUTION_TIMEOUT", message: "FreeCAD did not respond within 60 s.", retryable: true } }));
    const card = useChat.getState().items.at(-1);
    expect(card).toMatchObject({ kind: "error", retryText: "Create a plate" });
    await waitFor(() => expect(useChat.getState().run).toBe("idle"));
  });

  it("a refused approval of a changed plan shows the new plan and an error, and never runs the old one", async () => {
    await useChat.getState().send("Create a plate");
    hoisted.view = view({ awaiting: "approval", approval: approval(plan({ parameters: [] })), job_status: "approval_required" });
    await deliver(ev(1, "queued"), ev(2, "approval_required", { plan_hash: "hash1" }));
    hoisted.approveError = new ApiError(409, "APPROVAL_REQUIRED", "The plan changed since you saw it; review the current plan.");
    hoisted.view = view({ awaiting: "approval", approval: { ...approval(plan({ parameters: [], summary: "New plan" })), plan_hash: "hash2" }, job_status: "approval_required" });
    await useChat.getState().approve();
    hoisted.approveError = null;
    const items = useChat.getState().items;
    expect(items.filter((i) => i.kind === "plan").map((i) => i.kind === "plan" && i.decision)).toEqual(["edited", "pending"]);
    expect(items.at(-1)).toMatchObject({ kind: "error", error: { code: "APPROVAL_REQUIRED" } });
  });

  it("Stop calls cancel on the job and the cancelled event ends the run", async () => {
    await useChat.getState().send("Create a plate");
    await deliver(ev(1, "queued"));
    await useChat.getState().stop();
    expect(hoisted.calls.at(-1)).toMatch(/^cancel/);
    await deliver(ev(2, "cancelled", { reason: "cancelled_by_user" }));
    expect(useChat.getState().run).toBe("idle");
    expect(useChat.getState().items.at(-1)).toMatchObject({ kind: "assistant", text: "Stopped. Nothing further was run." });
  });
});

describe("formatCheckValue with values from a real CAD run", () => {
  it("shows text and true/false checks without throwing", async () => {
    const { formatCheckValue } = await import("./model");
    expect(formatCheckValue("valid")).toBe("valid");
    expect(formatCheckValue(true)).toBe("yes");
    expect(formatCheckValue(false)).toBe("no");
    expect(formatCheckValue(120)).toBe("120");
    expect(formatCheckValue(8.123)).toBe("8.12");
    expect(formatCheckValue([10, 70])).toBe("(10.00, 70.00)");
    expect(formatCheckValue(null)).toBe("—");
  });
});

describe("draw in my FreeCAD window", () => {
  const NAME = "Draw in my FreeCAD window";
  const as = (id: string) => useAuth.setState({ profile: { id } as never });
  const send = async () => {
    await userEvent.type(screen.getByLabelText("Describe a part or a change"), "a box{Enter}");
    await waitFor(() => expect(hoisted.calls.some((c) => c.startsWith("create:"))).toBe(true));
    return hoisted.calls.find((c) => c.startsWith("create:"));
  };
  beforeEach(() => {
    localStorage.clear();
    hoisted.calls = [];
    hoisted.live = null;
    useChat.getState().reset();
    useChat.setState({ projectId: "proj_1", adapter: "mock", live: null, drawLive: false });
    as("usr_a");
  });

  it("is absent when the server has not switched the live view on, and the default CAD system is used", async () => {
    hoisted.live = { enabled: false, available: false, reason: "The live view is not switched on for this server." };
    render(<MemoryRouter><Composer /></MemoryRouter>);
    await waitFor(() => expect(useChat.getState().live).not.toBeNull());
    expect(screen.queryByRole("switch")).toBeNull();
    expect(await send()).toContain('"mock"');
  });

  it("is off with the reason while FreeCAD is closed, also when the user had chosen it", async () => {
    localStorage.setItem("cadstudio.drawLive.usr_a", "on");
    hoisted.live = { enabled: true, available: false, reason: "Start FreeCAD with the CAD Studio Live add-on." };
    render(<MemoryRouter><Composer /></MemoryRouter>);
    const toggle = await screen.findByRole("switch", { name: NAME });
    expect(toggle).toBeDisabled();
    expect(toggle).not.toBeChecked();
    expect(toggle).toHaveAccessibleDescription("Start FreeCAD with the CAD Studio Live add-on.");
    expect(await send()).toContain('"mock"');
  });

  it("comes on when the user returns from FreeCAD, and the request goes to the window", async () => {
    localStorage.setItem("cadstudio.drawLive.usr_a", "on");
    hoisted.live = { enabled: true, available: false, reason: "Start FreeCAD with the CAD Studio Live add-on." };
    render(<MemoryRouter><Composer /></MemoryRouter>);
    await screen.findByRole("switch", { name: NAME });
    hoisted.live = { enabled: true, available: true, reason: null };
    window.dispatchEvent(new Event("focus"));
    await waitFor(() => expect(screen.getByRole("switch", { name: NAME })).toBeChecked());
    expect(await send()).toContain('"freecad_live"');
  });

  it("starts off and is remembered for this user only", async () => {
    hoisted.live = { enabled: true, available: true, reason: null };
    const { unmount } = render(<MemoryRouter><Composer /></MemoryRouter>);
    const toggle = await screen.findByRole("switch", { name: NAME });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    expect(toggle).toBeChecked();
    unmount();
    as("usr_b");
    const other = render(<MemoryRouter><Composer /></MemoryRouter>);
    await waitFor(() => expect(screen.getByRole("switch", { name: NAME })).not.toBeChecked());
    other.unmount();
    as("usr_a");
    render(<MemoryRouter><Composer /></MemoryRouter>);
    await waitFor(() => expect(screen.getByRole("switch", { name: NAME })).toBeChecked());
  });
});
