import { beforeEach, describe, expect, it } from "vitest";
import type { ArtifactView, RequestView, Report } from "../../services/chat-api";
import { hasResult, previewOf, useArtifacts } from "../../stores/artifacts";
import { useLayout } from "../../stores/layout";
import { fileLabel, fileName, formatSize, modelSize, revisionTag, sizeText, summarize, textAlternative, treeRows } from "./model";

const report = (extra: Partial<Report> = {}): Report => ({
  outcome: "Completed and validated.", status: "completed", requested: "x", plan: { plan_id: "p", summary: null, steps: [] }, executed: [], attempts: 1,
  validated: [{ source: "plan_expectations", status: "pass", checks: [{ id: "exp_bbox_x", expected: 120, measured: 120, status: "pass" }] }],
  revision: { revision_id: "rev_1", number: 1 }, limitations: [], error: null, disclaimer: "", ...extra,
});
const art = (kind: string, extra: Partial<ArtifactView> = {}): ArtifactView => ({
  id: `art_${kind}`, kind, format: kind === "step" ? "STEP" : kind === "preview_mesh" ? "GLB" : "FCStd", sha256: "a".repeat(64), size_bytes: 2048, revision_id: "rev_1",
  download_url: "/api/v1/x", preview_url: null, source_artifact_id: null, triangle_count: null, bounds_mm: null, units: null, up_axis: null, ...extra,
});
const view = (extra: Partial<RequestView> = {}): RequestView => ({
  id: "req_1", status: "completed", awaiting: null, questions: [], approval: null, plan: null, report: report(), error: null, job_id: "job_1", job_status: "completed", artifacts: [art("native_revision")], ...extra,
});

describe("artifact model helpers", () => {
  it("prefers the re-inspected size and falls back to the mesh bounds", () => {
    const inspected = report({ inspection: { body: { bounding_box_mm: { min: [0, 0, 0], max: [120, 80, 10], size: [120, 80, 10] } } } });
    expect(modelSize(inspected, null)).toEqual({ size: { x: 120, y: 80, z: 10 }, source: "inspection" });
    const mesh = art("preview_mesh", { bounds_mm: { min: [1, 2, 3], max: [11, 22, 33] } });
    expect(modelSize(report(), mesh)).toEqual({ size: { x: 10, y: 20, z: 30 }, source: "preview mesh" });
    expect(modelSize(report(), null)).toBeNull();
  });
  it("prints dimensions as value, unit, with two decimals", () => {
    expect(sizeText({ x: 120, y: 80, z: 10 })).toBe("120.00 × 80.00 × 10.00 mm");
  });
  it("describes the model as text and never invents a size", () => {
    const r = report({ inspection: { body: { solid_count: 1, volume_mm3: 95000, bounding_box_mm: { min: [0, 0, 0], max: [120, 80, 10], size: [120, 80, 10] }, holes: [{ diameter_mm: 8, center_mm: [0, 0, 0], depth_mm: 10 }] } } });
    expect(textAlternative(r, null)).toBe("Size 120.00 × 80.00 × 10.00 mm (from inspection) · one solid · 1 hole · volume 95,000 mm³.");
    expect(textAlternative(report(), null)).toBe("No size was measured for this result.");
  });
  it("counts checks by status", () => {
    expect(summarize([{ status: "pass" }, { status: "pass" }, { status: "fail" }, { status: "unmeasured" }])).toEqual({ pass: 2, fail: 1, warn: 0, unmeasured: 1, total: 4 });
  });
  it("labels files, names downloads and formats sizes", () => {
    expect(fileLabel(art("step"))).toBe("STEP export");
    expect(fileName(art("native_revision"), "mounting_plate")).toBe("mounting_plate.FCStd");
    expect(fileName(art("step"), "mounting_plate")).toBe("mounting_plate.step");
    expect(formatSize(512)).toBe("512 B");
    expect(formatSize(2048)).toBe("2.0 kB");
    expect(revisionTag(3)).toBe("r0003");
  });
  it("builds feature tree rows from the inspection", () => {
    const rows = treeRows({ features: [{ id: "base_pad", type: "pad", state: "valid", upstream: ["base_sketch"], parameters: { length_mm: 10 } }] });
    expect(rows).toEqual([{ id: "base_pad", type: "pad", state: "valid", message: "", upstream: ["base_sketch"], detail: "length 10.00 mm" }]);
    expect(treeRows(null)).toEqual([]);
  });
  it("shows a feature type it does not know, and leaves out a length that a face gives", () => {
    const rows = treeRows({ features: [
      { id: "body", type: "revolve", state: "valid", upstream: ["profile"], parameters: { axis: "sketch_y", angle_deg: 360 } },
      { id: "cut", type: "pocket", state: "valid", upstream: ["s", "body"], parameters: { type: "UpToFace", up_to: { normal: "-Z", at: "max" } } },
    ] });
    expect(rows.map((r) => [r.id, r.type, r.detail])).toEqual([["body", "revolve", ""], ["cut", "pocket", ""]]);
  });
});

describe("artifact store", () => {
  beforeEach(() => {
    useArtifacts.setState({ shown: null, tab: "preview", openedFor: [] });
    useLayout.setState({ panelOpen: false });
  });
  it("shows only a finished request that has something to show", () => {
    expect(hasResult(view())).toBe(true);
    expect(hasResult(view({ awaiting: "approval" }))).toBe(false);
    expect(hasResult(view({ status: "failed" }))).toBe(false);
    expect(hasResult(view({ report: null }))).toBe(false);
  });
  it("opens the panel once per request, so closing it is respected", () => {
    useArtifacts.getState().show("proj_1", view());
    expect(useLayout.getState().panelOpen).toBe(true);
    useLayout.getState().closePanel();
    useArtifacts.getState().show("proj_1", view()); // same request again (a later fetch)
    expect(useLayout.getState().panelOpen).toBe(false);
    useArtifacts.getState().show("proj_1", view({ id: "req_2" }));
    expect(useLayout.getState().panelOpen).toBe(true);
  });
  it("history shows the result without opening the panel", () => {
    useArtifacts.getState().show("proj_1", view(), { open: false });
    expect(useArtifacts.getState().shown?.requestId).toBe("req_1");
    expect(useLayout.getState().panelOpen).toBe(false);
  });
  it("finds the preview mesh and clears", () => {
    useArtifacts.getState().show("proj_1", view({ artifacts: [art("native_revision"), art("preview_mesh")] }));
    expect(previewOf(useArtifacts.getState().shown)?.kind).toBe("preview_mesh");
    useArtifacts.getState().clear();
    expect(useArtifacts.getState().shown).toBeNull();
  });
});
