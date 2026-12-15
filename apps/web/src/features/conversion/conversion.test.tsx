import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { adminApi, type ExportResult, type InspectView } from "../../services/admin-api";
import { ConversionPanel } from "./ConversionPanel";
import { EXPORT_CHOICES, GEOMETRY_ONLY_NOTE, importFormatOf, isGeometryOnly, recognizedRows, roundTripLine, unrecognizedLine } from "./model";

const imported: InspectView = {
  document: "part",
  provenance: { feature_history: "none", source_format: "STEP" },
  recognized: {
    features: [
      { id: "h1", type: "hole", origin: "recognized_not_original", confidence: "high", fit_residual_mm: 0, diameter_mm: 8 },
      { id: "h2", type: "hole", origin: "recognized_not_original", confidence: "low", fit_residual_mm: 0.05, diameter_mm: 6 },
      { id: "e1", type: "extrusion", origin: "recognized_not_original", confidence: "high", fit_residual_mm: 0, length_mm: 10 },
    ],
    unrecognized: { face_count: 3, by_surface: { Cone: 3 } },
  },
};
const result = (over: Partial<ExportResult> = {}): ExportResult => ({
  format: "STEP", sha256: "x", size_bytes: 10, download_url: "/api/v1/projects/p/documents/part/exports/art_1/download",
  round_trip: { status: "pass", exact: true, mesh: false, before: { size_mm: [120, 80, 10], volume_mm3: 94869, solid_count: 1 }, after: { size_mm: [120, 80, 10], volume_mm3: 94869, solid_count: 1 } },
  limits: { keeps: ["exact boundary geometry"], loses: ["feature history"], exact: true, mesh: false, summary: "" }, ...over,
});

describe("conversion model", () => {
  it("reads the format from the file name and refuses the rest", () => {
    expect(importFormatOf("a.FCStd")).toBe("fcstd");
    expect(importFormatOf("a.STP")).toBe("step");
    expect(importFormatOf("a.igs")).toBe("iges");
    expect(importFormatOf("a.stl")).toBeNull();
    expect(importFormatOf("noext")).toBeNull();
  });
  it("only an explicit 'none' is geometry only", () => {
    expect(isGeometryOnly({ feature_history: "none" })).toBe(true);
    for (const p of [undefined, null, {}, { feature_history: "full" }, { feature_history: "unknown" }]) expect(isGeometryOnly(p)).toBe(false);
  });
  it("labels low confidence and unrecognized faces", () => {
    expect(recognizedRows(imported.recognized)).toEqual(["Hole ⌀8 mm", "Hole ⌀6 mm (low confidence)", "Extrusion 10 mm long"]);
    expect(unrecognizedLine(imported.recognized)).toBe("3 faces were not recognized (Cone 3).");
    expect(unrecognizedLine({ features: [] })).toBeNull();
  });
  it("never promises history, and marks the mesh as approximate", () => {
    expect(GEOMETRY_ONLY_NOTE).toMatch(/no feature history/);
    for (const c of EXPORT_CHOICES) expect(c.summary.toLowerCase()).toMatch(c.format === "STL" ? /approximate/ : /no feature history/);
    expect(roundTripLine(result({ round_trip: { ...result().round_trip, mesh: true } }).round_trip)).toMatch(/^Approximate \(mesh\)/);
  });
});

describe("ConversionPanel", () => {
  beforeEach(() => vi.restoreAllMocks());
  const panel = (inspect: InspectView | null, onSave = vi.fn().mockResolvedValue(undefined)) =>
    render(<ToastProvider><ConversionPanel projectId="p" doc="part" inspect={inspect} onSave={onSave} /></ToastProvider>);

  it("shows the geometry-only label and recognized features as recognized, not original", () => {
    panel(imported);
    expect(screen.getByTestId("geometry-only")).toHaveTextContent("Geometry only");
    expect(screen.getByText("Recognized, not original")).toBeInTheDocument();
    expect(screen.getByText("Hole ⌀6 mm (low confidence)")).toBeInTheDocument();
  });
  it("shows no geometry-only label for a native or unknown document", () => {
    panel({ document: "x", provenance: { feature_history: "unknown" } });
    expect(screen.queryByTestId("geometry-only")).toBeNull();
    expect(screen.getByRole("button", { name: "Export as STEP" })).toBeInTheDocument();
  });
  it("exports, shows the check and the limits, and downloads", async () => {
    vi.spyOn(adminApi, "exportDocument").mockResolvedValue(result());
    const onSave = vi.fn().mockResolvedValue(undefined);
    panel(imported, onSave);
    await userEvent.click(screen.getByRole("button", { name: "Export as STEP" }));
    expect(await screen.findByTestId("export-result")).toHaveTextContent("Re-read check: passed");
    expect(screen.getByTestId("export-result")).toHaveTextContent("Loses: feature history");
    await userEvent.click(screen.getByRole("button", { name: "Download STEP" }));
    expect(onSave).toHaveBeenCalledWith("/api/v1/projects/p/documents/part/exports/art_1/download", "part.step");
  });
  it("shows the server's message when an export fails", async () => {
    const { ApiError } = await import("../../services/api");
    vi.spyOn(adminApi, "exportDocument").mockRejectedValue(new ApiError(500, "EXPORT_FAILED", "The exported STEP does not reproduce the model.", false));
    panel(imported);
    await userEvent.click(screen.getByRole("button", { name: "Export as STEP" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("does not reproduce the model");
    expect(screen.queryByTestId("export-result")).toBeNull();
  });
});
