import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createHash } from "node:crypto";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DrawingOptions, Proposal } from "../../services/drawing-create-api";
import type { Rev } from "../../services/admin-api";
import { drawingsApi, type DrawingExportResult, type DrawingFormat, type Sheet, type SheetCheck } from "../../services/drawings-api";
import { DrawingExport } from "./DrawingExport";
import { DrawingSheet } from "./DrawingSheet";
import { StandardStep, SummaryStep, ViewsStep } from "./WizardSteps";
import { emptyForm } from "./wizard-model";

// F59 session 4: what is readable without a click on the drawing screens, and what is behind "Show details".
// `toBeVisible` on purpose, because `toHaveTextContent` also finds folded text.
const NO_CERTIFICATE = "Geometric checks only. This does not certify the drawing or the design.";
const SVG = '<svg xmlns="http://www.w3.org/2000/svg"/>';
const bytes = new Uint8Array(new TextEncoder().encode(SVG)).buffer;
const rev = (n: number): Rev => ({ id: `rev_${n}`, number: n, parent_revision_id: null, sha256: "a", size_bytes: 1, kind: "initial", adapter_id: "mock", operation_ids: [], validation_status: "pass", actor: "u", created_at: "2026-12-23T10:00:00+00:00" });
const check = (id: string, status: string, extra: Partial<SheetCheck> = {}): SheetCheck => ({ id, status, expected: 1, measured: 1, unit: null, ...extra });
const sheet = (over: Partial<Sheet> = {}): Sheet => ({
  document: "plate_drw", revision: rev(2), is_head: true, source: { document: "plate", revision_id: "rev_p", sha256: "b", current_revision_id: "rev_p" },
  stale: false, stale_reason: null, standard: "ISO", projection: "first_angle", sheet: "A3", scale: { requested: "auto", drawn: "1:1" },
  requested_views: [{ id: "front", kind: "orthographic", direction: "front" }, { id: "top", kind: "orthographic", direction: "top" }], views: [{ id: "front" }, { id: "top" }],
  dimensions: [], skipped: [], layout: {}, layout_frames: null, layout_area: null, title_block: { title: "Plate" }, title_block_unfilled: [], notes: [],
  validation: { status: "pass", checks: [] }, warnings: [], preview_url: "/api/v1/projects/p/documents/plate_drw/sheet/preview.svg?revision=rev_2", ...over,
});
const open = async (over: Partial<Sheet>) => {
  vi.spyOn(drawingsApi, "sheet").mockResolvedValue(sheet(over));
  render(<MemoryRouter><DrawingSheet projectId="p" name="plate_drw" revisions={[rev(2)]} head="rev_2" /></MemoryRouter>);
  await screen.findByRole("heading", { name: "Checks" });
};
const answer = (format: DrawingFormat, over: Partial<DrawingExportResult> = {}): DrawingExportResult => ({
  document: "plate_drw", revision_id: "rev_2", format, sha256: "x", size_bytes: 2048, validation: { status: "pass", checks: [check("export_reread", "pass")] },
  limits: { loses: [], summary: "The whole sheet as vector graphics; it cannot be edited as a drawing." }, warnings: [], stale: false, stale_reason: null, download_url: "/x", ...over,
});
const exported = async (made: DrawingExportResult) => {
  vi.spyOn(drawingsApi, "export").mockResolvedValue(made);
  render(<DrawingExport projectId="p" sheet={sheet()} />);
  await userEvent.click(screen.getByRole("button", { name: `Export ${made.format}` }));
  return screen.findByTestId("export-result");
};

beforeEach(() => { vi.spyOn(drawingsApi, "preview").mockResolvedValue({ bytes, sha256: createHash("sha256").update(SVG).digest("hex") }); });
afterEach(() => { vi.restoreAllMocks(); });

/** Every warning code that the server has for a drawing, and the topic the app writes beside "Warning". A topic says what it is about, never what a format lacks: only the server's message says that. */
const TOPICS = [
  ["DRAWING_OMITS_HOLES", "Holes without dimensions"], ["DRAWING_SOURCE_CHANGED", "Part and drawing"], ["DIMENSIONS_REGROUPED", "Equal holes"],
  ["DXF_OMITS_DIMENSIONS", "Hole positions"], ["DXF_OMITS_CENTER_MARKS", "Center marks"], ["DXF_OMITS_VIEW_GRAPHICS", "View labels and markings"], ["DXF_HIDDEN_EDGES_SOLID", "Hidden edges"],
  ["DXF_OMITS_TITLE_BLOCK", "Title block"], ["DXF_OMITS_PROJECTION", "Projection"], ["FCSTD_SAMPLE_TITLE_BLOCK", "Title block in FreeCAD"], ["FCSTD_PAGE_NOT_READABLE", "Page in FreeCAD"],
] as const;

describe("warnings of a drawing", () => {
  it.each(TOPICS)("%s: a plain topic and the whole message are visible, the code is in the details", async (code, topic) => {
    await open({ warnings: [{ code, message: `What the server says about ${topic}. Ids: hole_1, hole_2.` }] });
    const item = within(screen.getByRole("list", { name: "Warnings" })).getByRole("listitem");
    expect(within(item).getByText("Warning")).toBeVisible();
    expect(within(item).getByText(topic, { exact: true })).toBeVisible();
    expect(within(item).getByText(`What the server says about ${topic}.`)).toBeVisible();
    expect(within(item).getByText(new RegExp(code))).not.toBeVisible();
    expect(within(item).getByText(/hole_1, hole_2/)).not.toBeVisible();
    await userEvent.click(within(item).getByText("Show details"));
    expect(within(item).getByText(new RegExp(code))).toBeVisible();
    await userEvent.click(within(item).getByText("Show ids")); // its own line, as before (export.test.tsx)
    expect(within(item).getByText(/hole_1, hole_2/)).toBeVisible();
  });
  it("a code that the app does not know stays visible, with its message", async () => {
    await open({ warnings: [{ code: "A_CODE_OF_LATER", message: "Something new." }] });
    const item = within(screen.getByRole("list", { name: "Warnings" })).getByRole("listitem");
    expect(within(item).getByText("A_CODE_OF_LATER")).toBeVisible();
    expect(within(item).getByText("Something new.")).toBeVisible();
  });
});

describe("checks and dimensions of a drawing", () => {
  const CHECKS = [
    check("dimension_value_overall_x", "fail", { expected: 120, measured: 121, unit: "mm" }), check("dimension_labels_clear", "warn", { message: "Two labels touch." }),
    check("view_top_center_marks", "unmeasured", { expected: 4, measured: null }), check("views_no_overlap", "pass"), check("view_count", "pass"),
  ];
  it("what failed, has a warning or was not measured shows its name, result, both values and message without a click", async () => {
    await open({ validation: { status: "fail", checks: CHECKS } });
    const table = screen.getByRole("table", { name: "Checks to look at" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    for (const [i, texts] of [["Overall size X: value", "Fail", "120 mm", "121 mm"], ["Labels do not touch", "Warning", "Two labels touch."], ["Top view: center marks", "Not measured", "4", "not measured"]].entries()) for (const text of texts) expect(within(rows[i]!).getByText(text, { exact: true })).toBeVisible();
  });
  it("the ids of known checks are in the details, not in the names", async () => {
    await open({ validation: { status: "fail", checks: CHECKS } });
    expect(screen.queryAllByText(/dimension_value_overall_x/).length).toBeGreaterThan(0);
    for (const el of screen.getAllByText(/dimension_value_overall_x|dimension_labels_clear|view_top_center_marks/)) expect(el).not.toBeVisible();
  });
  it("passed checks are behind one click, their count is not", async () => {
    await open({ validation: { status: "fail", checks: CHECKS } });
    expect(screen.getByTestId("check-summary")).toBeVisible();
    expect(screen.getByTestId("check-summary")).toHaveTextContent("2 of 5 passed, 1 failed, 1 with a warning, 1 not measured.");
    const closed = screen.getByText("Show passed checks (2)");
    expect(closed).toBeVisible();
    expect(screen.getByRole("table", { name: "Passed checks", hidden: true })).not.toBeVisible();
    await userEvent.click(closed);
    expect(within(screen.getByRole("table", { name: "Passed checks" })).getByText("Views do not overlap")).toBeVisible();
  });
  it("a check that the app does not know keeps its raw id visible, whatever its result", async () => {
    await open({ validation: { status: "warn", checks: [check("mystery_check_9", "fail"), check("dimension_value_something_new", "warn"), check("another_unknown", "pass")] } });
    const table = within(screen.getByRole("table", { name: "Checks to look at" }));
    expect(table.getByText(/mystery_check_9/)).toBeVisible();
    expect(table.getByText(/something_new/)).toBeVisible();
    await userEvent.click(screen.getByText("Show passed checks (1)"));
    expect(within(screen.getByRole("table", { name: "Passed checks" })).getByText(/another_unknown/)).toBeVisible();
  });
  const dim = (id: string, text: string, view = "top") => ({ id, view, kind: "length", value_mm: 1, source: "measured", text });
  it("every dimension is visible with its value and a plain name; an unknown one keeps its raw id", async () => {
    await open({ dimensions: [dim("overall_x", "120.00"), dim("hole_group_0_d", "4× Ø8"), dim("hole_2_y", "70.00"), dim("hole_1_depth", "6.00"), dim("rib_7_pitch", "3.50")] });
    const table = within(screen.getByRole("table", { name: "Dimensions" }));
    for (const text of ["120.00", "4× Ø8", "70.00", "6.00", "3.50", "Overall size X", "Hole group 0: diameter", "Hole 2: position Y", "Hole 1: depth", "rib_7_pitch"]) expect(table.getByText(text, { exact: true })).toBeVisible();
  });
  it("every feature without dimensions is visible with its reason", async () => {
    await open({ skipped: [{ id: "hole_32", reason: "not_dimensioned: more than 32 holes" }, { id: "rib_7", reason: "a new reason" }] });
    const list = within(screen.getByRole("list", { name: "Not dimensioned" }));
    for (const text of [/Hole 32/, /at most 32 holes/, /rib_7/, /a new reason/]) expect(list.getByText(text)).toBeVisible();
  });
  it("says that the checks do not certify the drawing or the design", async () => {
    await open({ validation: { status: "pass", checks: [check("view_count", "pass")] } });
    expect(within(screen.getByRole("region", { name: "Checks" })).getByText(NO_CERTIFICATE)).toBeVisible();
  });
});

describe("export of a drawing", () => {
  const SAID = { loses: ["title block", "center marks"], summary: "Written by FreeCAD TechDraw, without what the app draws itself." };
  it("what a format lacks is the server's text, word for word, and visible before the download", async () => {
    const result = await exported(answer("DXF", { limits: SAID, warnings: [{ code: "DXF_OMITS_TITLE_BLOCK", message: "The DXF has no title block. It is in the SVG and PDF." }] }));
    for (const text of [SAID.summary, "This format does not contain: title block, center marks.", "The DXF has no title block. It is in the SVG and PDF."]) expect(within(result).getByText(text)).toBeVisible();
    expect(within(result).getByRole("button", { name: "Download DXF" })).toBeVisible();
  });
  // The owner's condition of 2026-12-31: nothing the server says about a format may disappear from the screen.
  it.each(["PDF", "SVG", "DXF", "FCStd"] as const)("%s: every limit and every warning of the server stays visible in its own words", async (format) => {
    const loses = ["title block", "center marks", "a limit of later"];
    const warnings = [...TOPICS.map(([code]) => code as string), "A_CODE_OF_LATER"].map((code) => ({ code, message: `The server's own words about ${code}.` }));
    const result = await exported(answer(format, { limits: { loses, summary: `The server's summary of ${format}.` }, warnings }));
    expect(within(result).getByText(`The server's summary of ${format}.`)).toBeVisible();
    expect(within(result).getByText("This format does not contain: title block, center marks, a limit of later.")).toBeVisible();
    for (const w of warnings) expect(within(result).getByText(w.message, { exact: true })).toBeVisible();
    expect(within(result).getAllByRole("listitem")).toHaveLength(warnings.length);
  });
  it("before the server has answered, the app itself claims nothing about what a format lacks", () => {
    render(<DrawingExport projectId="p" sheet={sheet()} />);
    for (const row of within(screen.getByRole("list", { name: "Export formats" })).getAllByRole("listitem")) expect(row).not.toHaveTextContent(/missing|lack|does not|without|not a readable/i);
  });
  it.each(["PDF", "SVG", "DXF", "FCStd"] as const)("the button for %s is visible without a click", (format) => {
    render(<DrawingExport projectId="p" sheet={sheet()} />);
    expect(screen.getByRole("button", { name: `Export ${format}` })).toBeVisible();
  });
  it("the result says that its checks do not certify the drawing or the design", async () => {
    expect(within(await exported(answer("PDF"))).getByText(NO_CERTIFICATE)).toBeVisible();
  });
  it("a check of the file that failed shows its name and both values", async () => {
    const result = await exported(answer("PDF", { validation: { status: "fail", checks: [check("pdf_vector_only", "fail", { expected: 0, measured: 3, message: "Images were found." })] } }));
    for (const text of ["PDF has no pictures, only lines and text", "Fail", "0", "3", "Images were found."]) expect(within(result).getByText(text, { exact: true })).toBeVisible();
  });
});

describe("wizard in plain words", () => {
  const section: Proposal = { kind: "section", status: "needs_input", reason: "counterbores are not reported", feature: null, base_view: null, params: {}, missing: ["pocket_position"] };
  const options = {
    source: { document: "plate", revision_id: "rev_2", revision_number: 2, sha256: "a" }, adapter_id: "mock", part: { size_mm: [120, 80, 10], solid_count: 1, hole_count: 4, holes_dimensioned_max: 32, holes_truncated: null },
    standards: [{ id: "ISO", projections: ["first_angle", "third_angle"], suggested_projection: "first_angle" }], sheets: [], scales: ["auto"],
    title_block: { required: [], optional: [], general_tolerances: ["Not specified"], max_length: 120 }, notes: { max_count: 2, max_length: 200 },
    proposed: { standard: "ISO", sheet: "A3", scale: null, views: [], proposals: [section] }, drawing_name: "plate_drw",
  } as unknown as DrawingOptions;
  const props = { form: emptyForm("rev_2"), set: () => undefined, options, errors: {} };
  it("says what the two projections mean", () => {
    render(<StandardStep {...props} />);
    expect(screen.getByText(/top view is below the front view/i)).toBeVisible();
    expect(screen.getByText(/top view is above the front view/i)).toBeVisible();
  });
  it("a proposal that cannot be chosen says so, with the reason and what is needed", () => {
    render(<ViewsStep {...props} />);
    for (const text of [/^Counterbores are not reported/, /Cannot be chosen/, /pocket position/]) expect(screen.getByText(text)).toBeVisible();
  });
  it("writes the revision of the part as everywhere else", () => {
    render(<SummaryStep {...props} locked={false} />);
    expect(screen.getByRole("row", { name: /^Part/ })).toHaveTextContent("plate, revision r0002");
  });
});
