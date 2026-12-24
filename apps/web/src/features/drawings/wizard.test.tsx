import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type DocumentRow, type ProjectRow, type Rev } from "../../services/admin-api";
import type { JobEvent } from "../../services/chat-api";
import { drawingCreateApi, type DrawingOptions, type Proposal } from "../../services/drawing-create-api";
import { DocumentPage } from "../workspace/DocumentPage";
import { DrawingWizardPage } from "./DrawingWizard";
import { WAITING, blockedBy, buildRequest, buildViews, emptyForm, holeWarning, onEvent, oneLine, parseLength, problems, projectionOf, proposalKey, sentence } from "./wizard-model";

type Follow = { jobId: string; onEvent: (e: JobEvent) => void };
const follow = vi.hoisted(() => ({ calls: [] as unknown[] }));
vi.mock("../../services/job-stream", () => ({ followJob: (o: unknown) => { follow.calls.push(o); return { close: () => {} }; } }));

const section: Proposal = { kind: "section", status: "proposed", reason: "blind hole diameter 6 mm", feature: "hole_1", base_view: "top", params: { cut: { axis: "y", feature: "hole_1" } }, missing: [] };
const detail: Proposal = { kind: "detail", status: "proposed", reason: "hole_2 is 1.50 mm at this sheet scale", feature: "hole_2", base_view: "top", params: { anchor: "hole_2", scale: 5, label: "5:1" }, missing: [] };
const needs: Proposal = { kind: "section", status: "needs_input", reason: "counterbores are not reported", feature: null, base_view: null, params: {}, missing: ["pocket_position"] };
const hidden: Proposal = { kind: "hidden_lines", status: "proposed", reason: "hidden lines off by default", feature: null, base_view: null, params: { default: false }, missing: [] };

const options = (over: Partial<DrawingOptions> = {}): DrawingOptions => ({
  source: { document: "plate", revision_id: "rev_2", revision_number: 2, sha256: "a" }, adapter_id: "mock",
  part: { size_mm: [120, 80, 10], solid_count: 1, hole_count: 4, holes_dimensioned_max: 32, holes_truncated: null },
  standards: [{ id: "ISO", projections: ["first_angle", "third_angle"], suggested_projection: "first_angle" }, { id: "ASME", projections: ["third_angle"], suggested_projection: "third_angle" }],
  sheets: [{ id: "A4", width_mm: 297, height_mm: 210 }, { id: "A3", width_mm: 420, height_mm: 297 }],
  scales: ["auto", { value: 0.5, label: "1:2" }, { value: 1, label: "1:1" }],
  title_block: { required: ["title", "date_of_issue"], optional: ["general_tolerance", "material", "source_revision"], general_tolerances: ["ISO 2768-m", "Not specified"], max_length: 120 },
  notes: { max_count: 2, max_length: 200 },
  proposed: { standard: "ISO", sheet: "A3", scale: { value: 1, label: "1:1" }, views: [], proposals: [section, detail, needs, hidden] },
  drawing_name: "plate_drw", ...over,
});
const rev = (n: number): Rev => ({ id: `rev_${n}`, number: n, parent_revision_id: null, sha256: "a", size_bytes: 1, kind: "initial", adapter_id: "mock", operation_ids: [], validation_status: "pass", actor: "u", created_at: "2026-12-24T10:00:00+00:00" });
const part = { id: "d", name: "plate", document_type: "part", source_document: null, adapter_id: "mock", head_revision_id: "rev_2", revision_count: 2, created_at: "" } as DocumentRow;
const event = (type: JobEvent["type"], payload: Record<string, unknown> = {}): JobEvent => ({ job_id: "job_1", sequence: 1, type, timestamp: "", payload });
const role = (r: string) => vi.spyOn(adminApi, "project").mockResolvedValue({ id: "p", name: "Plates", role: r } as unknown as ProjectRow);

beforeEach(() => {
  follow.calls = [];
  role("engineer");
  vi.spyOn(adminApi, "document").mockResolvedValue(part);
  vi.spyOn(adminApi, "revisions").mockResolvedValue([rev(1), rev(2)]);
  vi.spyOn(adminApi, "cancelJob").mockResolvedValue({} as never);
  vi.spyOn(drawingCreateApi, "options").mockResolvedValue(options());
  vi.spyOn(drawingCreateApi, "create").mockResolvedValue({ job_id: "job_1", drawing_name: "plate_drw" });
});
afterEach(() => { vi.restoreAllMocks(); });

const show = () => render(
  <MemoryRouter initialEntries={["/projects/p/documents/plate/drawing/new"]}><ToastProvider>
    <Routes><Route path="projects/:projectId/documents/:name/drawing/new" element={<DrawingWizardPage />} /><Route path="projects/:projectId/documents/:name" element={<p>Opened</p>} /></Routes>
  </ToastProvider></MemoryRouter>);
const next = async () => { const b = await screen.findByRole("button", { name: "Next" }); await waitFor(() => expect(b).toBeEnabled()); await userEvent.click(b); };
const heading = (name: RegExp) => screen.findByRole("heading", { name });
async function toSummary() {
  show();
  for (let i = 0; i < 4; i++) await next();
  await userEvent.type(screen.getByLabelText("Title (required)"), "Mounting plate");
  await userEvent.type(screen.getByLabelText("Date of issue (required)"), "2026-12-24");
  await next();
  await heading(/Summary/);
}

describe("wizard model", () => {
  const o = options();
  const form = emptyForm("rev_2");
  it("suggests first-angle for ISO and allows only third-angle for ASME", () => {
    expect(projectionOf(form, o)).toBe("first_angle");
    expect(projectionOf({ ...form, projection: "third_angle" }, o)).toBe("third_angle");
    expect(projectionOf({ ...form, standard: "ASME", projection: "first_angle" }, o)).toBe("third_angle");
  });
  it("names what a proposal needs, and does not draw it", () => {
    expect(blockedBy(needs, form)).toBe("Needs: pocket position");
    expect(blockedBy(section, { ...form, directions: ["front"] })).toBe("Needs the top view");
    expect(blockedBy(section, form)).toBeNull();
    const views = buildViews({ ...form, directions: ["front"], picked: [proposalKey(section), proposalKey(needs)] }, o);
    expect(views.map((v) => v.id)).toEqual(["front"]);
  });
  it("letters sections and details in order, and takes the radius only from the person", () => {
    const picked = { ...form, picked: [proposalKey(detail), proposalKey(section)] };
    expect(problems(3, picked, o)).toEqual({ [`radius:${proposalKey(detail)}`]: "Enter the radius in mm, a number above 0." });
    const views = buildViews({ ...picked, radius: { [proposalKey(detail)]: "4,5" } }, o).slice(4);
    expect(views).toEqual([
      { id: "sec_a", kind: "section", show_hidden: false, base_view: "top", label: "A", cut: { axis: "y", feature: "hole_1" } },
      { id: "det_b", kind: "detail", show_hidden: false, base_view: "top", label: "B", anchor: "hole_2", scale: 5, radius_mm: 4.5 },
    ]);
  });
  it("reads a length only when it is a number above 0", () => {
    expect(["4", "4,5", " 0.5 "].map(parseLength)).toEqual([4, 4.5, 0.5]);
    expect(["", "0", "-1", "1e3", "4 mm", undefined].map(parseLength)).toEqual([null, null, null, null, null, null]);
  });
  it("does not ask for or send what the server fills in, and leaves empty fields out", () => {
    const request = buildRequest({ ...form, fields: { title: " Plate ", material: "  ", source_revision: "x" } }, o);
    expect(request.title_block).toEqual({ general_tolerance: "Not specified", title: "Plate" });
  });
  it("warns of holes a sheet leaves out", () => {
    expect(holeWarning(o.part)).toBeNull();
    expect(holeWarning({ ...o.part, hole_count: 40, holes_truncated: { field: "visible_from", measured: 32, total: 40 } })).toBe("The part has 40 holes. A drawing gives dimensions for at most 32 holes. The page of the drawing lists the ones without dimensions. Only 32 of 40 holes were measured for the side they open to.");
  });
  it("writes a reason as a sentence, but leaves an id alone, and keeps a note on one line", () => {
    expect(sentence("hidden lines off by default")).toBe("Hidden lines off by default");
    expect(sentence("hole_2 is 1.50 mm")).toBe("hole_2 is 1.50 mm");
    expect(oneLine("Remove burrs \r\n and sharp edges.\n")).toBe("Remove burrs and sharp edges. ");
  });
  it("turns job events into words", () => {
    expect(onEvent(WAITING, event("progress", { node: "views", step: 4, steps: 11 }))).toEqual({ state: "running", text: "Drawing the views", step: 4, steps: 11 });
    expect(onEvent(WAITING, event("failed", { error: { message: "No room." } }))).toMatchObject({ state: "failed", text: "No room." });
    expect(onEvent(WAITING, event("cancelled"))).toMatchObject({ state: "cancelled" });
  });
});

describe("wizard", () => {
  it.each([["viewer", false], ["reviewer", false], ["engineer", true], ["admin", true], ["owner", true]] as const)("%s: may create a drawing: %s", async (name, may) => {
    role(name);
    vi.spyOn(adminApi, "inspect").mockResolvedValue({} as never);
    vi.spyOn(adminApi, "documents").mockResolvedValue([]);
    vi.spyOn(adminApi, "diff").mockRejectedValue(new ApiError(404, "NOT_FOUND", "none"));
    const page = render(<MemoryRouter initialEntries={["/projects/p/documents/plate"]}><ToastProvider><Routes><Route path="projects/:projectId/documents/:name" element={<DocumentPage />} /></Routes></ToastProvider></MemoryRouter>);
    await screen.findByRole("table", { name: "Revisions" });
    if (may) expect(await screen.findByRole("link", { name: "Create drawing" })).toHaveAttribute("href", "/projects/p/documents/plate/drawing/new");
    else expect(screen.queryByRole("link", { name: "Create drawing" })).toBeNull();
    page.unmount();
    show(); // the address typed by hand
    if (may) expect(await screen.findByTestId("wizard")).toBeInTheDocument();
    else {
      expect(await screen.findByTestId("empty")).toHaveTextContent("Your role can look at drawings but not create them");
      expect(drawingCreateApi.options).not.toHaveBeenCalled();
    }
  });
  it("sends exactly what was chosen, once, and opens the drawing when it is done", async () => {
    show();
    expect(await screen.findByRole("list", { name: "Measured on the part" })).toHaveTextContent("Size 120 × 80 × 10 mm4 holes");
    await next();
    expect(await heading(/Step 2 of 6 Standard and projection/)).toHaveFocus();
    expect(screen.getByRole("radio", { name: "First-angle (suggested)" })).toBeChecked();
    await next();
    expect(screen.getByText(/fit on A3 at 1:1/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Scale"), "0.5");
    await next();
    expect(["Front", "Top", "Left", "Isometric"].map((n) => (screen.getByRole("checkbox", { name: n }) as HTMLInputElement).checked)).toEqual([true, true, true, true]);
    expect(screen.getByRole("checkbox", { name: "Right" })).not.toBeChecked();
    for (const c of screen.getAllByRole("checkbox", { name: /^(Section|Detail)/ })) expect(c).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Section" })).toBeDisabled();
    expect(screen.getByText("Needs: pocket position.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Section of hole_1" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Detail of hole_2" }));
    await next();
    const radius = screen.getByLabelText(/Radius of the enlarged area/);
    await waitFor(() => expect(radius).toHaveFocus());
    expect(radius).toHaveAccessibleDescription("Enter the radius in mm, a number above 0.");
    await userEvent.type(radius, "4");
    await next();
    await next();
    expect(screen.getByLabelText("Title (required)")).toHaveAccessibleDescription("Title is required.");
    expect(screen.getByLabelText("General tolerance")).toHaveValue("Not specified");
    await userEvent.type(screen.getByLabelText("Title (required)"), "<b>Plate</b>");
    await userEvent.type(screen.getByLabelText("Date of issue (required)"), "2026-12-24");
    await userEvent.click(screen.getByRole("button", { name: "Add a note" }));
    await userEvent.type(screen.getByLabelText("Note 1"), "Remove burrs.");
    await next();
    expect(screen.getByRole("table", { name: "Summary" })).toHaveTextContent("front, top, left, isometric, section A, detail B");
    expect(screen.getByRole("table", { name: "Summary" })).toHaveTextContent("<b>Plate</b>");
    expect(screen.getByRole("table", { name: "Summary" })).toHaveTextContent("1. Remove burrs.");
    await userEvent.dblClick(screen.getByRole("button", { name: "Create drawing" }));
    expect(drawingCreateApi.create).toHaveBeenCalledTimes(1);
    const [project, part, body, key] = vi.mocked(drawingCreateApi.create).mock.calls[0]!;
    expect([project, part]).toEqual(["p", "plate"]);
    expect(key).toMatch(/^[0-9a-f-]{36}$/);
    const plain = (d: string) => ({ id: d, kind: d === "isometric" ? "isometric" : "orthographic", direction: d, show_hidden: false });
    expect(body).toEqual({
      drawing_name: "plate_drw", revision_id: "rev_2", standard: "ISO", projection: "first_angle", sheet: "A3", scale: 0.5,
      views: [...["front", "top", "left", "isometric"].map(plain),
        { id: "sec_a", kind: "section", show_hidden: false, base_view: "top", label: "A", cut: { axis: "y", feature: "hole_1" } },
        { id: "det_b", kind: "detail", show_hidden: false, base_view: "top", label: "B", anchor: "hole_2", scale: 5, radius_mm: 4 }],
      title_block: { general_tolerance: "Not specified", title: "<b>Plate</b>", date_of_issue: "2026-12-24" }, notes: ["Remove burrs."],
    });
    const stream = follow.calls[0] as Follow;
    act(() => stream.onEvent(event("progress", { node: "views", step: 4, steps: 11 })));
    expect(screen.getByTestId("wizard-progress")).toHaveTextContent("Step 4 of 11: Drawing the views");
    expect(screen.getByTestId("wizard-progress")).toHaveTextContent("If you leave this page, the drawing will still be made.");
    act(() => stream.onEvent(event("completed", { document: "plate_drw" })));
    expect(await screen.findByText("Opened")).toBeInTheDocument();
  });
  it("shows an error only for a field that was wrong when Next was pressed", async () => {
    show();
    await next(); await next(); await next();
    await userEvent.click(screen.getByRole("checkbox", { name: "Detail of hole_2" }));
    expect(screen.getByLabelText(/Radius of the enlarged area/)).not.toHaveAttribute("aria-invalid");
    await userEvent.click(screen.getByRole("checkbox", { name: "Detail of hole_2" }));
    await next();
    const wrong = () => [...document.querySelectorAll('[aria-invalid="true"]')].map((e) => e.id);
    expect(wrong()).toEqual([]);
    await next();
    expect(wrong()).toEqual(["in-title", "in-date-of-issue"]);
    await userEvent.click(screen.getByRole("button", { name: "Add a note" })); // after a failed Next: not judged yet
    expect(screen.getByLabelText("Note 1").tagName).toBe("TEXTAREA");
    expect(wrong()).toEqual(["in-title", "in-date-of-issue"]);
    await next();
    expect(wrong()).toEqual(["in-title", "in-date-of-issue", "in-note-0"]);
    await userEvent.click(screen.getByRole("button", { name: "Remove note 1" }));
    await userEvent.click(screen.getByRole("button", { name: "Add a note" }));
    expect(wrong()).toEqual(["in-title", "in-date-of-issue"]);
  });
  it("reads the options again for another revision, standard or sheet", async () => {
    show();
    await screen.findByRole("list", { name: "Measured on the part" });
    await userEvent.selectOptions(screen.getByLabelText("Part revision to draw"), "rev_1");
    await next();
    await userEvent.click(screen.getByRole("radio", { name: "ASME" }));
    expect(screen.queryByRole("radio", { name: /First-angle/ })).toBeNull();
    expect(screen.getByRole("radio", { name: "Third-angle" })).toBeChecked();
    await next();
    await userEvent.selectOptions(screen.getByLabelText("Sheet"), "A4");
    await waitFor(() => expect(vi.mocked(drawingCreateApi.options).mock.calls.map((c) => Object.values(c[2]).join(" "))).toEqual(["rev_2 ISO A3", "rev_1 ISO A3", "rev_1 ASME A3", "rev_1 ASME A4"]));
  });
  it.each([
    [429, "RATE_LIMITED", "Other parts are being measured right now. Your entries are kept."],
    [504, "EXECUTION_TIMEOUT", "Measuring the part took too long and was stopped. Your entries are kept."],
  ])("%i: says what happened, keeps the entries, and Retry works", async (status, code, text) => {
    show();
    await next();
    await next();
    await userEvent.selectOptions(screen.getByLabelText("Scale"), "0.5");
    vi.mocked(drawingCreateApi.options).mockRejectedValueOnce(new ApiError(status, code, "Server text.", true));
    await userEvent.selectOptions(screen.getByLabelText("Sheet"), "A4");
    expect(await screen.findByTestId("options-error")).toHaveTextContent(text);
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
    const before = vi.mocked(drawingCreateApi.options).mock.calls.length;
    await new Promise((r) => setTimeout(r, 50));
    expect(drawingCreateApi.options).toHaveBeenCalledTimes(before); // never by itself
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByTestId("options-error")).toBeNull());
    expect(screen.getByLabelText("Sheet")).toHaveValue("A4");
    expect(screen.getByLabelText("Scale")).toHaveValue("0.5");
  });
  it("a refused part shows the server's reason and no way on", async () => {
    vi.mocked(drawingCreateApi.options).mockRejectedValue(new ApiError(422, "INVALID_PARAMETERS", "The document holds more than one solid; they are not merged."));
    show();
    const alert = await screen.findByTestId("options-error");
    expect(alert.textContent).toBe("The document holds more than one solid; they are not merged.");
    for (const name of ["Next", "Create drawing", "Retry"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("list", { name: "Measured on the part" })).toBeNull();
  });
  it("keeps the entries when the drawing fails, and a new try has a new key", async () => {
    await toSummary();
    await userEvent.click(screen.getByRole("button", { name: "Create drawing" }));
    const message = "The view 'front' does not fit on the sheet. Choose a smaller scale or a larger sheet.";
    act(() => (follow.calls[0] as Follow).onEvent(event("failed", { error: { message } })));
    expect(screen.getByRole("alert")).toHaveTextContent(message);
    expect(screen.getByRole("table", { name: "Summary" })).toHaveTextContent("Mounting plate");
    await userEvent.click(screen.getByRole("button", { name: "Create drawing" }));
    const [a, b] = vi.mocked(drawingCreateApi.create).mock.calls.map((c) => c[3]);
    expect(a).not.toBe(b);
  });
  it("keeps the key when the answer was lost, and takes a new one when the request changed", async () => {
    vi.mocked(drawingCreateApi.create).mockRejectedValue(new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond.", true));
    await toSummary();
    const create = screen.getByRole("button", { name: "Create drawing" });
    await userEvent.click(create);
    expect(await screen.findByRole("alert")).toHaveTextContent("The server did not respond.");
    await userEvent.click(create);
    await userEvent.type(screen.getByLabelText("Name of the drawing (required)"), "2");
    await userEvent.click(create);
    const [first, again, changed] = vi.mocked(drawingCreateApi.create).mock.calls.map((c) => c[3]);
    expect(again).toBe(first);
    expect(changed).not.toBe(first);
  });
  it("cancels the job and says that nothing was saved", async () => {
    await toSummary();
    await userEvent.click(screen.getByRole("button", { name: "Create drawing" }));
    const panel = await screen.findByTestId("wizard-progress");
    await userEvent.click(within(panel).getByRole("button", { name: "Cancel" }));
    expect(adminApi.cancelJob).toHaveBeenCalledWith("p", "job_1");
    act(() => (follow.calls[0] as Follow).onEvent(event("cancelled", { reason: "cancelled_by_user" })));
    expect(panel).toHaveTextContent("Cancelled. No drawing was saved.");
    expect(screen.getByRole("button", { name: "Create drawing" })).toBeEnabled();
  });
});
