import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentPage } from "./DocumentPage";
import { JobPage } from "./Jobs";
import { ADA, ORG, PROJECT, WHEN, job, list, serve, show } from "./fake-server";

// F59 rule 3: what must be readable without a click, before and after the work of session 3. Written to pass on both, so that hiding one of them on purpose is noticed.
vi.mock("../../services/job-stream", () => ({ followJob: () => ({ close: () => undefined }) }));
afterEach(() => vi.unstubAllGlobals());

const P = "/projects/proj_1";
const D = `${P}/documents/plate`;
const rev = (n: number, validation_status: string) => ({ id: `rev_${n}`, number: n, parent_revision_id: null, sha256: "a".repeat(64), size_bytes: 2048, kind: "promote", adapter_id: "mock", operation_ids: [], validation_status, actor: ADA, created_at: WHEN });
const side = (measured: number, status: string) => ({ expected: 120, measured, status });
async function document(latest = "warn") {
  const doc = { id: "doc_1", name: "plate", document_type: "part", source_document: null, adapter_id: "mock", head_revision_id: "rev_2", revision_count: 2, created_at: WHEN };
  const diff = { document: "plate", from: rev(1, "pass"), to: rev(2, latest), parameters: "not_recorded", metadata: { size_bytes: { from: 1, to: 2 }, validation_status: { from: "pass", to: latest }, operations_added: [], operations_removed: [] }, checks: [{ id: "exp_bbox_x", unit: "mm", changed: true, from: side(120, "pass"), to: side(121, "fail") }] };
  serve({ [P]: PROJECT, "/organization": ORG, [`${P}/documents`]: list([doc]), [D]: doc, [`${D}/revisions`]: list([rev(1, "pass"), rev(2, latest)]), [`${D}/revisions/diff`]: diff, [`${D}/inspect`]: { document: "plate", provenance: { feature_history: "none" } } });
  show(D, "/projects/:projectId/documents/:name", <DocumentPage />);
  await screen.findByRole("table", { name: "Revisions" });
}
async function stopped(status: string, type: string, payload: object, error: object | null = null) {
  serve({ [P]: PROJECT, [`${P}/jobs/job_1`]: job("job_1", { status, error }), [`${P}/jobs/job_1/events`]: list([{ job_id: "job_1", sequence: 1, type, timestamp: WHEN, payload }]) });
  show(`${P}/jobs/job_1`, "/projects/:projectId/jobs/:jobId", <JobPage />);
  return screen.findByRole("alert");
}

describe("readable without a click", () => {
  it("a failed check of the comparison: the measured value and that it failed", async () => {
    await document();
    const table = await screen.findByRole("table", { name: "Check differences" });
    expect(within(table).getByText(/121 mm/)).toBeVisible();
    expect(within(table).getByText(/\bfail\b/i)).toBeVisible();
  });
  it.each([["warn", "Warning"], ["none", "Not validated"]])("a revision with the check result %s", async (status, text) => {
    await document(status);
    expect(within(screen.getByTestId("rev-2")).getByText(text)).toBeVisible();
  });
  it("the note that a document is geometry only", async () => {
    await document();
    const note = await screen.findByTestId("geometry-only");
    expect(within(note).getByText("Geometry only")).toBeVisible();
    expect(within(note).getByText(/no feature history/)).toBeVisible();
  });
  it("why a job failed", async () => {
    const error = { code: "EXECUTION_FAILED", message: "The pad could not be built.", retryable: false };
    const alert = await stopped("failed", "failed", { error }, error);
    expect(alert).toBeVisible();
    expect(alert).toHaveTextContent("The pad could not be built.");
  });
  it("that FreeCAD may still be running", async () => {
    const message = "FreeCAD could not be closed. It may still be running in the background.";
    const alert = await stopped("cancelled", "cancelled", { process_left: true, process_id: 4711, message });
    expect(alert).toBeVisible();
    expect(alert).toHaveTextContent(message);
  });
});
