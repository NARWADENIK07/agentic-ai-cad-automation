import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ArtifactPanel } from "../../components/shell/ArtifactPanel";
import { ToastProvider } from "../../components/ui/Toast";
import type { ArtifactView, Report } from "../../services/chat-api";
import type { Shown } from "../../stores/artifacts";
import { ChecksTab, FilesTab, HistoryTab, TreeTab } from "./Tabs";

/* F59 session 2: the five tabs, without a click. */
vi.mock("../../services/chat-api", async (orig) => {
  const real = await orig<typeof import("../../services/chat-api")>();
  const row = (n: number, kind: string, validation_status: string | null) => ({ id: `rev_${n}`, number: n, kind, created_at: "2026-12-26T07:00:00Z", validation_status });
  return { ...real, chatApi: { liveView: () => Promise.reject(new Error("off")), revisions: () => Promise.resolve([row(1, "initial", null), row(2, "promote", "fail"), row(3, "promote", "pass"), row(4, "later_kind", "warn")]) } };
});

const FILE = { id: "art_1", kind: "native_revision", format: "FCStd", sha256: "ab12".repeat(16), size_bytes: 2048, download_url: "/x" } as unknown as ArtifactView;
const shown = (over: Partial<Report> = {}): Shown => ({ projectId: "p", requestId: "r", documentName: "plate", plan: null, artifacts: [FILE], report: {
  validated: [{ source: "plan", status: "fail", checks: [
    { id: "exp_hole_count", expected: 4, measured: 3, status: "fail" }, { id: "exp_bbox_x", expected: 120, measured: 120, status: "pass" },
    { id: "exp_bbox_z", expected: 10, measured: 10.2, status: "warn" }, { id: "hole_1_center", expected: 5, measured: null, status: "unmeasured" }] }],
  limitations: ["STEP was not exported."], disclaimer: "", revision: { revision_id: "rev_3", number: 3 },
  inspection: { features: [
    { id: "base_pad", type: "pad", state: "valid", upstream: ["base_sketch"], parameters: { length_mm: 10 } },
    { id: "holes", type: "pocket", state: "error", message: "The hole misses the part.", upstream: ["base_pad"], parameters: { depth_mm: 4 } }] }, ...over,
} as unknown as Report });

it("is called Result", () => {
  render(<ToastProvider><ArtifactPanel onClose={vi.fn()} /></ToastProvider>);
  expect(screen.getByRole("heading", { name: "Result" })).toBeVisible();
  expect(screen.getByRole("complementary", { name: "Result panel" })).toBeVisible();
  expect(screen.getByRole("tablist", { name: "Result views" })).toBeVisible();
  expect(screen.queryByText("Artifacts")).toBeNull();
});

describe("Checks", () => {
  it("shows each check with its values and its result, and counts the warnings", () => {
    render(<ChecksTab shown={shown()} />);
    for (const [name, values] of [["Hole count", ["4", "3", "Fail"]], ["Length (X)", ["Pass"]], ["Height (Z)", ["10", "10.20", "Warning"]], ["Hole 1 center", ["5", "Not measured"]]] as const) {
      const row = screen.getByText(name).closest("tr")!;
      for (const v of values) expect(within(row).getByText(v)).toBeVisible();
    }
    expect(screen.getByTestId("checks-summary")).toHaveTextContent(/^1 of 4 checks passed · 1 failed · 1 with a warning · 1 not measured$/);
    expect(screen.getByText("STEP was not exported.")).toBeVisible();
  });
  it("says that it does not certify the design, also when the server sends no such text", () => {
    render(<ChecksTab shown={shown()} />);
    expect(screen.getByText("Geometric checks only. This does not certify the design.")).toBeVisible();
  });
  it("shows the text of the server beside it when there is one", () => {
    render(<ChecksTab shown={shown({ disclaimer: "No statement about strength." })} />);
    expect(screen.getByText("Geometric checks only. This does not certify the design.")).toBeVisible();
    expect(screen.getByText("No statement about strength.")).toBeVisible();
  });
});

describe("Feature tree", () => {
  it("shows type, values and a problem; ids need Show details", async () => {
    render(<TreeTab shown={shown()} />);
    for (const text of ["Pad", "Pocket", "length 10.00 mm", "depth 4.00 mm", "The hole misses the part.", "Error", "Valid"]) expect(screen.getByText(text)).toBeVisible();
    expect(screen.getByText("holes, builds on base_pad")).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    expect(screen.getByText("holes, builds on base_pad")).toBeVisible();
  });
});

describe("Files", () => {
  it("names the main file in plain words; the checksum needs Show details", async () => {
    render(<ToastProvider><FilesTab shown={shown()} /></ToastProvider>);
    for (const text of ["Editable CAD file", "Main file", "plate.FCStd · 2.0 kB"]) expect(screen.getByText(text)).toBeVisible();
    const sum = screen.getByText(new RegExp(FILE.sha256));
    expect(sum).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    expect(sum).toBeVisible();
  });
});

describe("History", () => {
  it("says what each version is and how its checks ended", async () => {
    render(<ToastProvider><HistoryTab shown={shown()} /></ToastProvider>);
    const row = async (tag: string) => within((await screen.findByText(tag)).closest("li")!);
    expect((await row("r0002")).getByText(/^Approved change ·/)).toBeVisible();
    expect((await row("r0002")).getByText(/Checks: failed/)).toBeVisible();
    expect((await row("r0003")).getByText(/Checks: passed/)).toBeVisible();
    expect((await row("r0004")).getByText(/Checks: with a warning/)).toBeVisible();
    expect((await row("r0004")).getByText(/^Later kind ·/)).toBeVisible();
    expect((await row("r0001")).getByText(/Checks: not recorded/)).toBeVisible();
  });
});
