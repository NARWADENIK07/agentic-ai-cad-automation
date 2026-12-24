import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createHash } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../services/api";
import { drawingsApi, type DrawingExportResult, type DrawingFormat, type Sheet } from "../../services/drawings-api";
import { DrawingExport } from "./DrawingExport";
import { exportFileName } from "./model";

const FILE = '<svg xmlns="http://www.w3.org/2000/svg"><script>window.__ran = 1</script></svg>';
const buffer = (text: string): ArrayBuffer => new Uint8Array(new TextEncoder().encode(text)).buffer;
const sha = (text: string) => createHash("sha256").update(text).digest("hex");
const sheet = { document: "plate_drw", revision: { id: "rev_2", number: 2 } } as Sheet;
const DXF_WARNINGS = ["DXF_OMITS_TITLE_BLOCK", "DXF_OMITS_DIMENSIONS", "DXF_OMITS_CENTER_MARKS", "DXF_OMITS_VIEW_GRAPHICS", "DRAWING_SOURCE_CHANGED", "A_CODE_OF_LATER"].map((code) => ({ code, message: `Text of ${code}` }));

const answer = (format: DrawingFormat, over: Partial<DrawingExportResult> = {}): DrawingExportResult => ({
  document: "plate_drw", revision_id: "rev_2", format, sha256: sha(FILE), size_bytes: 2048,
  validation: { status: "pass", checks: [{ id: "reread", expected: 1, measured: 1, unit: null, status: "pass" }] },
  limits: { loses: [], summary: "The whole sheet." }, warnings: [], stale: false, stale_reason: null,
  download_url: "/api/v1/projects/p/documents/plate_drw/exports/art_1/download", ...over,
});

let saved: { name: string; href: string; target: string }[];
let blobs: Blob[];
beforeEach(() => {
  saved = [];
  blobs = [];
  vi.spyOn(drawingsApi, "export").mockImplementation(async (_p, _n, format) => answer(format));
  vi.spyOn(drawingsApi, "exportBytes").mockResolvedValue(buffer(FILE));
  vi.spyOn(window, "open").mockReturnValue(null);
  URL.createObjectURL = vi.fn((b: Blob) => { blobs.push(b); return "blob:test"; }) as typeof URL.createObjectURL;
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push({ name: this.download, href: this.href, target: this.target }); });
});
afterEach(() => { vi.restoreAllMocks(); });

const show = () => render(<DrawingExport projectId="p" sheet={sheet} />);
const press = (name: string) => userEvent.click(screen.getByRole("button", { name }));

describe("drawing export", () => {
  it("names the file with the revision", () => {
    expect(exportFileName(sheet, "PDF")).toBe("plate_drw_r0002.pdf");
    expect(exportFileName(sheet, "FCStd")).toBe("plate_drw_r0002.FCStd");
  });
  it.each(["PDF", "SVG", "DXF", "FCStd"] as const)("%s: exports the revision shown and saves it, without a tab", async (format) => {
    const { container } = show();
    await press(`Export ${format}`);
    expect(drawingsApi.export).toHaveBeenCalledWith("p", "plate_drw", format, "rev_2", expect.stringMatching(/^[0-9a-f-]{36}$/));
    expect(saved).toEqual([]); // nothing is saved before the person has seen what the file lacks
    await press(`Download ${format}`);
    // The checksum is worked out before the save, so the click returns before the file is saved.
    await waitFor(() => expect(screen.getByTestId("export-status")).toHaveTextContent(`Saved ${exportFileName(sheet, format)}.`));
    expect(saved).toEqual([{ name: exportFileName(sheet, format), href: "blob:test", target: "" }]);
    expect(blobs[0]!.type).toBe("application/octet-stream");
    expect(window.open).not.toHaveBeenCalled();
    expect(container.querySelectorAll("img, object, iframe, embed, script, a")).toHaveLength(0);
  });
  it("shows every warning, also one it does not know, and what the format does not contain, before the download", async () => {
    vi.mocked(drawingsApi.export).mockResolvedValue(answer("DXF", { warnings: DXF_WARNINGS, limits: { loses: ["title block", "section hatch"], summary: "Written by TechDraw." } }));
    show();
    await press("Export DXF");
    const list = screen.getByRole("list", { name: "Warnings for the DXF file" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(DXF_WARNINGS.length);
    for (const w of DXF_WARNINGS) { expect(list).toHaveTextContent(w.code); expect(list).toHaveTextContent(w.message); }
    expect(screen.getByTestId("export-result")).toHaveTextContent("This format does not contain: title block, section hatch.");
    expect(list.closest("details")).toBeNull();
    expect(exportButton("Download DXF")).toBeEnabled();
  });
  it("shows before the download that the FCStd of an old drawing has sample texts in its title block", async () => {
    const message = "The title block in this FreeCAD file does not show your values.";
    vi.mocked(drawingsApi.export).mockResolvedValue(answer("FCStd", { warnings: [{ code: "FCSTD_SAMPLE_TITLE_BLOCK", message }] }));
    show();
    await press("Export FCStd");
    const list = screen.getByRole("list", { name: "Warnings for the FCStd file" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(1);
    expect(list).toHaveTextContent("FCSTD_SAMPLE_TITLE_BLOCK");
    expect(within(list).getByText(message)).toBeVisible();
    expect(screen.getByTestId("export-status")).toHaveTextContent("Read what it lacks before you download it.");
    expect(saved).toEqual([]);
  });
  it("says for the FCStd of a new drawing only that the page of FreeCAD is not a readable drawing", async () => {
    const message = "The page that FreeCAD shows when you open this file is not a readable drawing.";
    vi.mocked(drawingsApi.export).mockResolvedValue(answer("FCStd", { warnings: [{ code: "FCSTD_PAGE_NOT_READABLE", message }] }));
    show();
    await press("Export FCStd");
    const list = screen.getByRole("list", { name: "Warnings for the FCStd file" });
    expect(list).toHaveTextContent("FCSTD_PAGE_NOT_READABLE");
    expect(within(list).getByText(message)).toBeVisible();
    expect(screen.queryByText(/FCSTD_SAMPLE_TITLE_BLOCK/)).toBeNull();
    expect(saved).toEqual([]);
  });
  it("folds only the ids of a long warning", async () => {
    vi.mocked(drawingsApi.export).mockResolvedValue(answer("DXF", { warnings: [{ code: "DXF_OMITS_CENTER_MARKS", message: "The DXF lacks the center marks of all 2 holes marked in the top view. Ids: top:hole_0, top:hole_1." }] }));
    show();
    await press("Export DXF");
    expect(screen.getByText("The DXF lacks the center marks of all 2 holes marked in the top view.")).toBeVisible();
    expect(screen.getByText("top:hole_0, top:hole_1")).not.toBeVisible();
    await userEvent.click(screen.getByText("Show ids"));
    expect(screen.getByText("top:hole_0, top:hole_1")).toBeVisible();
  });
  it("shows the checks of the file that did not pass", async () => {
    vi.mocked(drawingsApi.export).mockResolvedValue(answer("DXF", { validation: { status: "warn", checks: [{ id: "dxf_text_places", expected: 0, measured: 2, unit: null, status: "warn", message: "A text is elsewhere." }] } }));
    show();
    await press("Export DXF");
    expect(screen.getByRole("table", { name: /DXF file to look at/ })).toHaveTextContent("A text is elsewhere.");
  });
  it("keeps the key when the answer was lost, and takes a new one for a new export", async () => {
    vi.mocked(drawingsApi.export).mockRejectedValueOnce(new ApiError(0, "SESSION_UNAVAILABLE", "The server did not respond.", true));
    show();
    await press("Export PDF");
    expect(screen.getByRole("alert")).toHaveTextContent("The server did not respond.");
    await press("Export PDF");
    await press("Export PDF");
    const [lost, again, next] = vi.mocked(drawingsApi.export).mock.calls.map((c) => c[4]);
    expect(again).toBe(lost);
    expect(next).not.toBe(again);
  });
  it("a double click makes one export", async () => {
    let finish = () => {};
    vi.mocked(drawingsApi.export).mockImplementation(() => new Promise((done) => { finish = () => done(answer("PDF")); }));
    show();
    await userEvent.dblClick(exportButton("Export PDF"));
    expect(drawingsApi.export).toHaveBeenCalledTimes(1);
    expect(exportButton("Export SVG")).toBeDisabled();
    finish();
    await waitFor(() => expect(exportButton("Export SVG")).toBeEnabled());
  });
  it("does not save damaged bytes", async () => {
    vi.mocked(drawingsApi.exportBytes).mockResolvedValue(buffer("damaged"));
    show();
    await press("Export SVG");
    await press("Download SVG");
    expect(await screen.findByRole("alert")).toHaveTextContent("damaged on the way and is not saved");
    expect(saved).toEqual([]);
  });
  it("shows the server's reason, and no old result, when an export is refused", async () => {
    show();
    await press("Export PDF");
    vi.mocked(drawingsApi.export).mockRejectedValue(new ApiError(500, "EXPORT_FAILED", "The exported DXF did not pass its checks."));
    await press("Export DXF");
    expect(screen.getByRole("alert")).toHaveTextContent("The exported DXF did not pass its checks.");
    expect(screen.queryByTestId("export-result")).toBeNull();
  });
});

function exportButton(name: string) { return screen.getByRole("button", { name }); }
