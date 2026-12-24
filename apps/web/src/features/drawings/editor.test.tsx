import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createHash } from "node:crypto";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type DocumentRow, type ProjectRow, type Rev } from "../../services/admin-api";
import type { JobEvent } from "../../services/chat-api";
import { drawingsApi, type LayoutPatch, type Sheet } from "../../services/drawings-api";
import { DocumentPage } from "../workspace/DocumentPage";
import { DrawingEditorPage } from "./DrawingEditor";
import { NO_EDITS, buildPatch, changeList, editProblems, marks, nudge, parseMm, ratio, snap, viewRows, type Edits } from "./edit-model";

type Follow = { jobId: string; onEvent: (e: JobEvent) => void };
const follow = vi.hoisted(() => ({ calls: [] as unknown[] }));
vi.mock("../../services/job-stream", () => ({ followJob: (o: unknown) => { follow.calls.push(o); return { close: () => {} }; } }));

const SVG = '<svg xmlns="http://www.w3.org/2000/svg"><script>window.__ran = 1</script></svg>';
const bytes = new Uint8Array(new TextEncoder().encode(SVG)).buffer;
const rev = (n: number): Rev => ({ id: `rev_${n}`, number: n, parent_revision_id: null, sha256: "a", size_bytes: 1, kind: "initial", adapter_id: "mock", operation_ids: [], validation_status: "pass", actor: "u", created_at: "2026-12-24T10:00:00+00:00" });
const room = { left: 20, bottom: 20, right: 5, top: 5 };
const view = (id: string, extra: object = {}) => ({ id, kind: "orthographic", direction: id, ...extra });
const sheet = (over: Partial<Sheet> = {}): Sheet => ({
  document: "plate_drw", revision: rev(2), is_head: true, source: { document: "plate", revision_id: "rev_p", sha256: "b", current_revision_id: "rev_p" },
  stale: false, stale_reason: null, standard: "ISO", projection: "first_angle", sheet: "A3", scale: { requested: "auto", drawn: "1:1" },
  requested_views: [view("front"), view("top"), { id: "sec_a", kind: "section", label: "A", base_view: "top" }], views: [{ id: "front" }, { id: "top" }, { id: "sec_a" }],
  layout: { front: [100.123456, 200], top: [100.123456, 120], sec_a: [300, 120] },
  layout_frames: { front: { size_mm: [120, 10], room_mm: room }, top: { size_mm: [120, 80], room_mm: room }, sec_a: { size_mm: [80, 10], room_mm: room } },
  layout_area: [10, 30, 410, 287], dimensions: [], skipped: [], title_block: { title: "Plate", revision: "A", general_tolerance: "Not specified" }, title_block_unfilled: ["approved_by"],
  notes: ["Remove burrs."], validation: { status: "pass", checks: [] }, warnings: [], preview_url: "/api/v1/projects/p/documents/plate_drw/sheet/preview.svg?revision=rev_2", ...over,
});
const old = sheet({ revision: rev(1), requested_views: [...sheet().requested_views, { id: "iso", kind: "isometric", direction: "isometric" }] });
const event = (type: JobEvent["type"], payload: Record<string, unknown> = {}): JobEvent => ({ job_id: "job_1", sequence: 1, type, timestamp: "", payload });
const role = (r: string) => vi.spyOn(adminApi, "project").mockResolvedValue({ id: "p", name: "Plates", role: r } as unknown as ProjectRow);
let narrow = false;

beforeEach(() => {
  follow.calls = [];
  narrow = false;
  HTMLElement.prototype.setPointerCapture = () => {}; // jsdom has no pointer to capture
  role("engineer");
  vi.spyOn(window, "matchMedia").mockImplementation((q) => ({ matches: q.includes("max-width") && narrow, media: q, addEventListener: () => {}, removeEventListener: () => {} }) as unknown as MediaQueryList);
  vi.spyOn(adminApi, "revisions").mockResolvedValue([rev(1), rev(2)]);
  vi.spyOn(adminApi, "cancelJob").mockResolvedValue({} as never);
  vi.spyOn(drawingsApi, "sheet").mockImplementation(async (_p, _n, id) => (id === "rev_1" ? old : sheet()));
  vi.spyOn(drawingsApi, "preview").mockResolvedValue({ bytes, sha256: createHash("sha256").update(SVG).digest("hex") });
  vi.spyOn(drawingsApi, "changeLayout").mockResolvedValue({ job_id: "job_1", drawing_name: "plate_drw", base_revision_id: "rev_2", placed_again: [], warnings: [] });
});
afterEach(() => { vi.restoreAllMocks(); });

const show = () => render(
  <MemoryRouter initialEntries={["/projects/p/documents/plate_drw/drawing/edit"]}><ToastProvider>
    <Routes><Route path="projects/:projectId/documents/:name/drawing/edit" element={<DrawingEditorPage />} /><Route path="projects/:projectId/documents/:name" element={<p>Opened</p>} /></Routes>
  </ToastProvider></MemoryRouter>);
const frame = (name: string) => screen.findByRole("button", { name: new RegExp(`^Move ${name}`) });
const x = (name: string) => screen.getByLabelText(`${name} x (mm)`) as HTMLInputElement;
const retype = async (field: HTMLElement, text: string) => { await userEvent.clear(field); if (text) await userEvent.type(field, text); };
const press = (name: string) => userEvent.click(screen.getByRole("button", { name }));
const sent = (n = 0): LayoutPatch => vi.mocked(drawingsApi.changeLayout).mock.calls[n]![2];
const changes = () => screen.getByRole("list", { name: "Your changes" });

describe("editor model", () => {
  const s = sheet();
  const rows = viewRows(s, [old]);
  const edit = (over: Partial<Edits>): Edits => ({ ...NO_EDITS, ...over });
  it("snaps, moves with keys, and reads numbers", () => {
    expect([snap(102.4), snap(102.6), snap(-3)]).toEqual([100, 105, -5]);
    expect(nudge([100, 50], "ArrowUp", false)).toEqual([100, 55]);
    expect(nudge([100, 50], "ArrowLeft", true)).toEqual([99, 50]);
    expect(nudge([100, 50], "a", false)).toBeNull();
    expect(["12,5", " -3 ", "", "1e3", "5 mm"].map(parseMm)).toEqual([12.5, -3, null, null, null]);
    expect(ratio("1:2")).toBe(0.5);
  });
  it("lists the views of the sheet, then the ones hidden earlier", () => {
    expect(rows.map((r) => [r.id, r.name, r.onSheet])).toEqual([["front", "Front", true], ["top", "Top", true], ["sec_a", "Section A", true], ["iso", "Isometric", false]]);
  });
  it("sends only what changed, and an untouched coordinate exactly", () => {
    expect(buildPatch(s, rows, NO_EDITS)).toEqual({ base_revision_id: "rev_2" });
    expect(buildPatch(s, rows, edit({ positions: { front: { y: "205" }, top: { x: "100.12" }, sec_a: "auto" } }))).toEqual({ base_revision_id: "rev_2", positions: { front: [100.123456, 205], sec_a: null } });
    const all = edit({ scale: "1:2", visible: { sec_a: false, iso: true }, positions: { sec_a: { x: "1" } }, fields: { material: " S235 ", title: "Plate" }, notes: [] });
    expect(buildPatch(s, rows, all)).toEqual({ base_revision_id: "rev_2", scale: 0.5, visible: { sec_a: false, iso: true }, title_block: { material: "S235" }, notes: [] });
    expect(changeList(s, rows, all)).toEqual(["Section A: hidden", "Isometric: shown again", "Scale: from 1:1 to 1:2", 'Material: from empty to "S235"', "Notes: all removed"]);
    expect(changeList(s, rows, edit({ fields: { title: "Bar", revision: "" } }))).toEqual(['Title: from "Plate" to "Bar"', 'Revision: emptied (was "A")']);
  });
  it("marks overlap and too close to the edge by the rules of the server", () => {
    expect(marks(s, rows, NO_EDITS)).toEqual({});
    expect(marks(s, rows, edit({ positions: { front: { y: "150" } } }))).toEqual({ front: ["Overlaps Top"], top: ["Overlaps Front"] });
    // touching is no overlap: 120 + 80/2 + 10/2 = 165
    expect(marks(s, rows, edit({ positions: { front: { y: "165" } } }))).toEqual({});
    expect(marks(s, rows, edit({ positions: { top: { x: "89" } } }))).toEqual({ top: [expect.stringContaining("Too close to the edge")] });
    expect(marks(s, rows, edit({ positions: { top: { x: "90" } } }))).toEqual({}); // 90 - 60 - 20 is the edge itself
    expect(marks(s, rows, edit({ scale: "1:2", positions: { front: { y: "150" } } }))).toEqual({}); // only the server can judge
    expect(marks(s, rows, edit({ notes: ["a", "b"], positions: { top: { x: "89" } } }))).toEqual({});
  });
  it("finds what must be put right first", () => {
    expect(editProblems(s, rows, NO_EDITS)).toEqual({});
    expect(editProblems(s, rows, edit({ visible: { top: false } }))).toEqual({ "show:sec_a": "Section A is taken from the top view. Show or hide both." });
    expect(editProblems(s, rows, edit({ visible: { front: false, top: false, sec_a: false } }))).toEqual({ views: "At least one view must stay on the sheet." });
    expect(editProblems(s, rows, edit({ positions: { front: { x: "abc" } }, notes: [" "] }))).toEqual({ "x:front": "Enter a number in mm.", "note:0": "Write the note or remove it." });
  });
});

describe("editor", () => {
  it.each([["viewer", false], ["reviewer", false], ["engineer", true], ["admin", true], ["owner", true]] as const)("%s: may edit a drawing: %s", async (name, may) => {
    role(name);
    vi.spyOn(adminApi, "document").mockResolvedValue({ id: "d", name: "plate_drw", document_type: "drawing", source_document: "plate", adapter_id: "mock", head_revision_id: "rev_2", revision_count: 2, created_at: "" } as DocumentRow);
    vi.spyOn(adminApi, "documents").mockResolvedValue([]);
    vi.spyOn(adminApi, "diff").mockRejectedValue(new ApiError(404, "NOT_FOUND", "none"));
    const page = render(<MemoryRouter initialEntries={["/projects/p/documents/plate_drw"]}><ToastProvider><Routes><Route path="projects/:projectId/documents/:name" element={<DocumentPage />} /></Routes></ToastProvider></MemoryRouter>);
    await screen.findByRole("table", { name: "Revisions" });
    expect(await screen.findByText(/each change to the drawing makes a new one/)).toBeInTheDocument();
    expect(screen.queryByText(/in a chat/)).toBeNull();
    if (may) expect(await screen.findByRole("link", { name: "Edit drawing" })).toHaveAttribute("href", "/projects/p/documents/plate_drw/drawing/edit");
    else expect(screen.queryByRole("link", { name: "Edit drawing" })).toBeNull();
    page.unmount();
    vi.mocked(drawingsApi.sheet).mockClear();
    show(); // the address typed by hand
    if (may) expect(await screen.findByTestId("editor")).toBeInTheDocument();
    else {
      expect(await screen.findByTestId("empty")).toHaveTextContent("Your role can look at drawings but not change them");
      expect(drawingsApi.sheet).not.toHaveBeenCalled();
    }
  });
  it("moves a view with the arrow keys, 5 mm and 1 mm, and Escape puts it back", async () => {
    show();
    const front = await frame("Front");
    front.focus();
    await userEvent.keyboard("{ArrowRight}{Shift>}{ArrowDown}{/Shift}");
    expect(x("Front")).toHaveValue("105.12");
    expect(screen.getByLabelText("Front y (mm)")).toHaveValue("199");
    expect(changes()).toHaveTextContent("Front: from x 100.12, y 200 to x 105.12, y 199");
    expect(front).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(x("Front")).toHaveValue("100.12");
    expect(screen.getByText("No changes yet.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
  });
  it("drags a view with a 5 mm snap; a click moves nothing", async () => {
    show();
    const front = await frame("Front");
    fireEvent.pointerDown(front, { button: 0, clientX: 50, clientY: 50 });
    fireEvent.pointerUp(front);
    expect(screen.getByText("No changes yet.")).toBeInTheDocument();
    fireEvent.pointerDown(front, { button: 0, clientX: 50, clientY: 50 });
    fireEvent.pointerMove(front, { clientX: 62, clientY: 71 }); // jsdom has no layout: one pixel is one mm
    fireEvent.pointerUp(front);
    fireEvent.pointerMove(front, { clientX: 200, clientY: 200 });
    expect([x("Front").value, (screen.getByLabelText("Front y (mm)") as HTMLInputElement).value]).toEqual(["110", "180"]);
  });
  it("on a narrow screen nothing can be dragged, and the number fields do it", async () => {
    narrow = true;
    show();
    const { container } = { container: await screen.findByTestId("editor") };
    await waitFor(() => expect(container.querySelectorAll("span.sheet-frame")).toHaveLength(3));
    expect(screen.queryByRole("button", { name: /^Move / })).toBeNull();
    await retype(x("Front"), "110");
    await press("Apply");
    expect(sent()).toEqual({ base_revision_id: "rev_2", positions: { front: [110, 200] } });
  });
  it("marks an overlap in words before Apply, and says when only the server can judge", async () => {
    show();
    await frame("Front");
    await retype(screen.getByLabelText("Front y (mm)"), "150");
    expect(screen.getByRole("list", { name: "Problems of Front" })).toHaveTextContent("Overlaps Top");
    expect(await frame("Front")).toHaveAccessibleName(/Overlaps Top/);
    expect(screen.getByTestId("may-refuse")).toHaveTextContent("Front, Top: see the marks above. This position may be refused.");
    await userEvent.selectOptions(screen.getByLabelText("Scale"), "1:2");
    expect(screen.queryByTestId("may-refuse")).toBeNull();
    expect(screen.getByTestId("not-judged")).toHaveTextContent("Only the server can check now");
  });
  it("shows a wrong number after the field was left, and sends nothing", async () => {
    show();
    await frame("Front");
    await retype(x("Front"), "");
    expect(x("Front")).not.toHaveAttribute("aria-invalid");
    await userEvent.tab();
    expect(x("Front")).toHaveAccessibleDescription("Enter a number in mm.");
    await press("Apply");
    expect(drawingsApi.changeLayout).not.toHaveBeenCalled();
    expect(x("Front")).toHaveFocus();
  });
  it("sends the changes once with a key, shows what the server did, and links the drawing", async () => {
    vi.mocked(drawingsApi.changeLayout).mockResolvedValue({ job_id: "job_1", drawing_name: "plate_drw", base_revision_id: "rev_2", placed_again: ["sec_a"], warnings: [{ code: "DIMENSIONS_REGROUPED", message: "Equal holes are one callout." }] });
    show();
    await frame("Front");
    const iso = within(await screen.findByTestId("view-iso"));
    await userEvent.click(iso.getByRole("checkbox", { name: "On the sheet" }));
    expect(iso.getByRole("checkbox", { name: "Let the app place it" })).toBeChecked();
    await userEvent.type(screen.getByLabelText("Material"), "<b>S235</b>");
    await userEvent.type(screen.getByLabelText("Note 1"), " Twice.");
    await userEvent.dblClick(screen.getByRole("button", { name: "Apply" }));
    expect(drawingsApi.changeLayout).toHaveBeenCalledTimes(1);
    expect(sent()).toEqual({ base_revision_id: "rev_2", visible: { iso: true }, title_block: { material: "<b>S235</b>" }, notes: ["Remove burrs. Twice."] });
    expect(vi.mocked(drawingsApi.changeLayout).mock.calls[0]![3]).toMatch(/^[0-9a-f-]{36}$/);
    expect(screen.getByTestId("placed-again")).toHaveTextContent("placed them again: Section A.");
    expect(screen.getByRole("list", { name: "Warnings for the new revision" })).toHaveTextContent("DIMENSIONS_REGROUPED");
    act(() => (follow.calls[0] as Follow).onEvent(event("completed")));
    expect(screen.getByTestId("placed-again")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
    await userEvent.click(screen.getByRole("link", { name: "Open the drawing" }));
    expect(screen.getByText("Opened")).toBeInTheDocument();
  });
  it.each(["in the answer", "when the job saves"])("409 %s: keeps the edits and lays them on the new revision", async (when) => {
    const refused = new ApiError(409, "CONFLICT", "The drawing has a newer revision than the one this change was made on.");
    if (when === "in the answer") vi.mocked(drawingsApi.changeLayout).mockRejectedValueOnce(refused);
    show();
    await frame("Front");
    await retype(x("Front"), "110");
    await press("Apply");
    if (when !== "in the answer") act(() => (follow.calls[0] as Follow).onEvent(event("failed", { error: { code: "CONFLICT", message: "The base is not current." } })));
    expect(await screen.findByTestId("conflict")).toHaveTextContent("your changes are kept");
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
    // The other person moved the front view and wrote a title.
    vi.mocked(drawingsApi.sheet).mockResolvedValue(sheet({ revision: rev(3), layout: { ...sheet().layout, front: [130, 210] }, title_block: { title: "New title", revision: "B" } }));
    await press("Load the new revision");
    expect(await screen.findByTestId("rebased")).toHaveTextContent("This is now revision r0003");
    expect(x("Front")).toHaveValue("110");
    expect(screen.getByLabelText("Title")).toHaveValue("New title");
    expect(changes()).toHaveTextContent("Front: from x 130, y 210 to x 110, y 210");
    await press("Apply");
    const calls = vi.mocked(drawingsApi.changeLayout).mock.calls;
    expect(calls.at(-1)![2]).toEqual({ base_revision_id: "rev_3", positions: { front: [110, 210] } });
    expect(calls.at(-1)![3]).not.toBe(calls[0]![3]);
  });
  it("keeps the edits when the new revision cannot be read, and Retry works", async () => {
    vi.mocked(drawingsApi.changeLayout).mockRejectedValueOnce(new ApiError(409, "CONFLICT", "newer"));
    show();
    await frame("Front");
    await retype(x("Front"), "110");
    await press("Apply");
    vi.mocked(drawingsApi.sheet).mockRejectedValueOnce(new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond.", true));
    await userEvent.click(await screen.findByRole("button", { name: "Load the new revision" }));
    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));
    await frame("Front");
    expect(x("Front")).toHaveValue("110");
  });
  it("shows the server's reason, a busy server in plain words, and keeps the key of a lost answer", async () => {
    show();
    await frame("Front");
    await retype(x("Front"), "110");
    const refuse = (e: ApiError) => vi.mocked(drawingsApi.changeLayout).mockRejectedValueOnce(e);
    refuse(new ApiError(422, "INVALID_PARAMETERS", "The view 'front' does not fit on the sheet."));
    await press("Apply");
    expect(await screen.findByRole("alert")).toHaveTextContent("The view 'front' does not fit on the sheet.");
    refuse(new ApiError(429, "RATE_LIMITED", "Server text.", true));
    await press("Apply");
    expect(await screen.findByRole("alert")).toHaveTextContent("Other parts are being measured right now.");
    refuse(new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond.", true));
    await press("Apply");
    await press("Apply");
    const keys = vi.mocked(drawingsApi.changeLayout).mock.calls.map((c) => c[3]);
    expect(new Set(keys).size).toBe(1);
    expect(x("Front")).toHaveValue("110");
  });
  it("takes the reason of a refused position away as soon as something is edited", async () => {
    show();
    await frame("Front");
    await retype(x("Front"), "110");
    vi.mocked(drawingsApi.changeLayout).mockRejectedValueOnce(new ApiError(422, "INVALID_PARAMETERS", "The front and top views overlap."));
    await press("Apply");
    expect(await screen.findByText("The front and top views overlap.")).toBeInTheDocument();
    await retype(x("Front"), "111");
    expect(screen.queryByText("The front and top views overlap.")).toBeNull();
    expect(x("Front")).toHaveValue("111");
  });
  it("a failed or cancelled job keeps the edits", async () => {
    show();
    await frame("Front");
    await retype(x("Front"), "110");
    await press("Apply");
    await press("Cancel");
    expect(adminApi.cancelJob).toHaveBeenCalledWith("p", "job_1");
    act(() => (follow.calls[0] as Follow).onEvent(event("cancelled")));
    expect(screen.getByTestId("wizard-progress")).toHaveTextContent("Cancelled. No drawing was saved.");
    expect(x("Front")).toHaveValue("110");
    await press("Apply");
    act(() => (follow.calls[1] as Follow).onEvent(event("failed", { error: { code: "GEOMETRY_VALIDATION_FAILED", message: "Two labels overlap." } })));
    expect(screen.getByRole("alert")).toHaveTextContent("Two labels overlap.");
    expect(x("Front")).toHaveValue("110");
  });
  it("an old drawing has no frames but can be edited; one whose part is gone cannot", async () => {
    vi.mocked(drawingsApi.sheet).mockResolvedValue(sheet({ layout_frames: null, layout_area: null }));
    const page = show();
    expect(await screen.findByText(/made before the sizes of its views were stored/)).toBeInTheDocument();
    expect(x("Front")).toHaveValue("100.12");
    page.unmount();
    vi.mocked(drawingsApi.sheet).mockResolvedValue(sheet({ stale: true, stale_reason: "source_missing" }));
    show();
    expect(await screen.findByTestId("empty")).toHaveTextContent("It cannot be drawn again");
    expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
  });
  it("shows the picture only in an img from a data: address", async () => {
    show();
    const image = await screen.findByRole("img", { name: /^Drawing plate_drw/ });
    expect(image.getAttribute("src")).toMatch(/^data:image\/svg\+xml;base64,/);
    expect(document.querySelectorAll("object, iframe, embed, script")).toHaveLength(0);
    expect((window as unknown as { __ran?: number }).__ran).toBeUndefined();
  });
});
