import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createHash } from "node:crypto";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../services/api";
import type { DocumentRow, Rev } from "../../services/admin-api";
import { drawingsApi, type Sheet, type SheetCheck } from "../../services/drawings-api";
import { DocumentsTable } from "../workspace/Projects";
import { DrawingSheet } from "./DrawingSheet";
import { FIT, checkBytes, checkSummary, onKey, orderChecks, panBy, previewAlt, skipReason, splitIds, staleText, svgDataUrl, valueText, zoomBy } from "./model";

const EVIL = '<script>window.__ran = 1</script>';
const SVG = `<svg xmlns="http://www.w3.org/2000/svg"><text>4× Ø8</text>${EVIL}</svg>`;
const buffer = (text: string): ArrayBuffer => new Uint8Array(new TextEncoder().encode(text)).buffer;
const sha = (text: string) => createHash("sha256").update(text).digest("hex");

const check = (id: string, status: string, extra: Partial<SheetCheck> = {}): SheetCheck => ({ id, status, expected: 1, measured: 1, unit: null, ...extra });
const rev = (n: number): Rev => ({
  id: `rev_${n}`, number: n, parent_revision_id: null, sha256: "a", size_bytes: 1, kind: "initial", adapter_id: "mock", operation_ids: [], validation_status: "pass", actor: "u", created_at: "2026-12-23T10:00:00+00:00",
});
const sheet = (over: Partial<Sheet> = {}): Sheet => ({
  document: "plate_drw", revision: rev(2), is_head: true,
  source: { document: "plate", revision_id: "rev_p", sha256: "b", current_revision_id: "rev_p" },
  stale: false, stale_reason: null, standard: "ISO", projection: "first_angle", sheet: "A3", scale: { requested: "auto", drawn: "1:1" },
  requested_views: [{ id: "front", kind: "orthographic", direction: "front" }, { id: "sec_a", kind: "section", label: "A" }, { id: "gone", kind: "orthographic", direction: "left" }],
  views: [{ id: "front" }, { id: "sec_a" }],
  dimensions: [
    { id: "overall_x", view: "front", kind: "length", value_mm: 120, source: "measured", text: "120.00" },
    { id: "hole_group_0_diameter", view: "front", kind: "diameter", value_mm: 8, source: "feature_parameter", text: "4× Ø8" },
  ],
  skipped: [{ id: "hole_9", reason: "its axis is not along the view" }],
  layout: {}, layout_frames: null, layout_area: null,
  title_block: { title: EVIL, revision: "A" }, title_block_unfilled: ["approved_by"], notes: ['"><img src=x onerror="window.__ran = 2">'],
  validation: { status: "warn", checks: [check("a_pass", "pass"), check("b_unmeasured", "unmeasured"), check("c_warn", "warn", { message: "Two labels touch." }), check("d_fail", "fail")] },
  warnings: [{ code: "DRAWING_OMITS_HOLES", message: "These holes have no dimensions on this drawing: hole_9" }],
  preview_url: "/api/v1/projects/p/documents/plate_drw/sheet/preview.svg?revision=rev_2", ...over,
});
const show = (revisions = [rev(2), rev(1)]) => render(<MemoryRouter><DrawingSheet projectId="p" name="plate_drw" revisions={revisions} head="rev_2" /></MemoryRouter>);

beforeEach(() => {
  vi.spyOn(drawingsApi, "sheet").mockResolvedValue(sheet());
  vi.spyOn(drawingsApi, "preview").mockResolvedValue({ bytes: buffer(SVG), sha256: sha(SVG) });
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("drawing model", () => {
  it("puts failed and warning checks first, then not measured, then passed", () => {
    const ids = orderChecks([check("p1", "pass"), check("u", "unmeasured"), check("w", "warn"), check("f", "fail"), check("p2", "pass"), check("x", "odd")]).map((c) => c.id);
    expect(ids).toEqual(["x", "f", "w", "u", "p1", "p2"]);
  });
  it("counts the checks and never hides a failure", () => {
    expect(checkSummary(sheet().validation.checks)).toBe("Checks of the drawing: 1 of 4 passed, 1 failed, 1 with a warning, 1 not measured.");
    expect(checkSummary([check("a", "pass")])).toBe("Checks of the drawing: 1 of 1 passed.");
    expect(checkSummary([])).toBe("No checks are stored for this revision.");
  });
  it("takes the ids off a long warning, and says why holes have no dimensions", () => {
    expect(splitIds("2 holes are left out. Ids: hole_1, hole_2.")).toEqual({ text: "2 holes are left out.", ids: "hole_1, hole_2" });
    expect(splitIds("The DXF has no title block.")).toEqual({ text: "The DXF has no title block.", ids: null });
    expect(skipReason("not_dimensioned: more than 32 holes")).toBe("A drawing gives dimensions for at most 32 holes.");
    expect(skipReason("no callout: 8 more hole(s) like these 32 are beyond the 32 holes a sheet dimensions, so a count would be wrong")).toBe("32 equal holes without their diameter: 8 more like them have no dimensions, so the count would be wrong.");
    expect(skipReason("its axis is not along the view")).toBe("its axis is not along the view");
  });
  it("writes values of every shape as text", () => {
    expect(valueText(null, "mm")).toBe("not measured");
    expect(valueText(8.00001, "mm")).toBe("8 mm");
    expect(valueText({ top: "below", side: null }, null)).toBe("top: below, side: not measured");
    expect(valueText([], null)).toBe("none");
    expect(valueText(true, "")).toBe("yes");
  });
  it("says why a drawing is out of date", () => {
    expect(staleText(sheet())).toBeNull();
    expect(staleText(sheet({ stale: true, stale_reason: "source_changed" }))).toContain("plate changed after this drawing was made");
    expect(staleText(sheet({ stale: true, stale_reason: "source_missing" }))).toContain("no longer exists");
  });
  it("describes the image with the views that were drawn", () => {
    expect(previewAlt(sheet())).toBe("Drawing plate_drw: sheet A3, scale 1:1, First-angle projection. Views: front, section A.");
  });
  it("makes a data: address with the exact bytes", () => {
    const url = svgDataUrl(buffer(SVG));
    expect(url.startsWith("data:image/svg+xml;base64,")).toBe(true);
    expect(Buffer.from(url.split(",")[1]!, "base64").toString("utf8")).toBe(SVG);
    const large = "x".repeat(200_000);
    expect(Buffer.from(svgDataUrl(buffer(large)).split(",")[1]!, "base64").toString()).toBe(large);
  });
  it("compares the checksum, and says when it could not", async () => {
    expect(await checkBytes(buffer(SVG), sha(SVG))).toBe("match");
    expect(await checkBytes(buffer(`${SVG} `), sha(SVG))).toBe("mismatch");
    expect(await checkBytes(buffer(SVG), null)).toBe("mismatch");
    vi.stubGlobal("crypto", {});
    expect(await checkBytes(buffer(SVG), sha(SVG))).toBe("unchecked");
  });
  it("zooms between fit and eight times, and keeps the sheet in the frame", () => {
    const size = { width: 400, height: 200 };
    expect(zoomBy(FIT, 0.5)).toEqual(FIT);
    expect(zoomBy({ zoom: 7, x: 0, y: 0 }, 2).zoom).toBe(8);
    expect(panBy(FIT, 50, 50, size)).toEqual(FIT);
    expect(panBy({ zoom: 2, x: 0, y: 0 }, 999, -999, size)).toEqual({ zoom: 2, x: 200, y: -100 });
    expect(onKey({ zoom: 2, x: 0, y: 0 }, "ArrowRight", size)).toEqual({ zoom: 2, x: -40, y: 0 });
    expect(onKey({ zoom: 2, x: 9, y: 0 }, "f", size)).toEqual(FIT);
    expect(onKey(FIT, "a", size)).toBeNull();
  });
});

describe("drawing page", () => {
  it("shows the preview only in an img from a data: address, and typed markup only as text", async () => {
    const { container } = show();
    const image = await screen.findByRole("img", { name: /Drawing plate_drw: sheet A3/ });
    expect(image.tagName).toBe("IMG");
    expect(image.getAttribute("src")).toMatch(/^data:image\/svg\+xml;base64,/);
    expect(container.querySelectorAll("object, iframe, embed, script")).toHaveLength(0);
    expect(container.querySelectorAll("img")).toHaveLength(1);
    expect(screen.getByRole("table", { name: "Title block" })).toHaveTextContent(EVIL);
    expect(screen.getByRole("list", { name: "Notes" })).toHaveTextContent('"><img src=x');
    expect((window as unknown as { __ran?: number }).__ran).toBeUndefined();
  });
  it("shows nothing when the bytes do not match, and a retry loads them again", async () => {
    vi.mocked(drawingsApi.preview).mockResolvedValueOnce({ bytes: buffer("damaged"), sha256: sha(SVG) });
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("damaged on the way and is not shown");
    expect(screen.queryByRole("img")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("img")).toBeInTheDocument();
  });
  it("says so when the browser cannot check the bytes", async () => {
    vi.stubGlobal("crypto", {});
    show();
    expect(await screen.findByText(/could not check the preview for transfer errors/)).toBeInTheDocument();
  });
  it("shows warnings and open checks at once, and passed checks on request", async () => {
    show();
    expect(await screen.findByRole("list", { name: "Warnings" })).toHaveTextContent("DRAWING_OMITS_HOLES");
    const rows = within(screen.getByRole("table", { name: "Checks to look at" })).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.querySelector("th .mono")!.textContent)).toEqual(["d_fail", "c_warn", "b_unmeasured"]);
    expect(rows[1]).toHaveTextContent("Two labels touch.");
    expect(screen.getByText("Show passed checks (1)")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Not dimensioned" })).toHaveTextContent("hole_9: its axis is not along the view");
    expect(screen.getByRole("table", { name: "Dimensions" })).toHaveTextContent("4× Ø8front");
    expect(screen.getByRole("table", { name: "Dimensions" })).toHaveTextContent("Measured on the part");
    expect(screen.getByRole("table", { name: "Title block" })).toHaveTextContent("Approved byNot filled in");
  });
  it("flags a drawing of a changed part with a link, and of a deleted part without one", async () => {
    vi.mocked(drawingsApi.sheet).mockResolvedValue(sheet({ stale: true, stale_reason: "source_changed" }));
    const { unmount } = show();
    const flag = await screen.findByTestId("stale");
    expect(flag).toHaveTextContent("Out of date");
    expect(within(flag).getByRole("link", { name: "Open the part plate" })).toHaveAttribute("href", "/projects/p/documents/plate");
    unmount();
    vi.mocked(drawingsApi.sheet).mockResolvedValue(sheet({ stale: true, stale_reason: "source_missing" }));
    show();
    expect(await screen.findByTestId("stale")).toHaveTextContent("no longer exists");
    expect(screen.queryByRole("link", { name: /plate/ })).toBeNull();
  });
  it("loads an older revision and says it is read-only", async () => {
    vi.mocked(drawingsApi.sheet).mockImplementation(async (_p, _n, id) => sheet(id === "rev_1" ? { revision: rev(1), is_head: false } : {}));
    show();
    await screen.findByRole("img");
    expect(screen.queryByTestId("old-revision")).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Revision shown"), "rev_1");
    expect(await screen.findByTestId("old-revision")).toHaveTextContent("older revision (r0001). It is read-only.");
  });
  it("zooms with buttons and keys, and fits again", async () => {
    show();
    const frame = await screen.findByRole("group", { name: /Plus and minus zoom/ });
    expect(screen.getByRole("button", { name: "Zoom out" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByRole("status")).toHaveTextContent("Zoom 125 %");
    fireEvent.keyDown(frame, { key: "f" });
    expect(screen.getByRole("status")).toHaveTextContent("Zoom 100 %");
    fireEvent.keyDown(frame, { key: "+", ctrlKey: true }); // the browser's own zoom
    expect(screen.getByRole("status")).toHaveTextContent("Zoom 100 %");
  });
  it("shows the server's message when the sheet or the preview is refused", async () => {
    vi.mocked(drawingsApi.preview).mockRejectedValue(new ApiError(500, "INTERNAL_ERROR", "The preview file is missing or failed its integrity check."));
    const { unmount } = show();
    expect(await screen.findByRole("alert")).toHaveTextContent("failed its integrity check");
    expect(screen.getByRole("table", { name: "Dimensions" })).toBeInTheDocument();
    unmount();
    vi.mocked(drawingsApi.sheet).mockRejectedValue(new ApiError(404, "NOT_FOUND", "This document is not a drawing."));
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("This document is not a drawing.");
  });
});

it("the document list marks drawings and links their part", () => {
  const row = (name: string, over: Partial<DocumentRow>): DocumentRow => ({ id: name, name, document_type: "part", source_document: null, adapter_id: "mock", head_revision_id: "r", revision_count: 1, created_at: "", ...over });
  render(<MemoryRouter><DocumentsTable projectId="p" docs={[row("plate", {}), row("plate_drw", { document_type: "drawing", source_document: "plate" })]} /></MemoryRouter>);
  const [, part, drawing] = screen.getAllByRole("row");
  expect(part).not.toHaveTextContent("Drawing");
  expect(drawing).toHaveTextContent("Drawing of plate");
  expect(within(drawing!).getByRole("link", { name: "plate" })).toHaveAttribute("href", "/projects/p/documents/plate");
});
