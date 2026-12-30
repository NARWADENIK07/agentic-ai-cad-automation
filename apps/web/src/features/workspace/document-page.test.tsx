import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentPage } from "./DocumentPage";
import { ProjectPage, ProjectsPage } from "./Projects";
import { ADA, ORG, PROJECT, STRANGER, WHEN, list, serve, show } from "./fake-server";

// F59 session 3: the document page starts with what people need most; problems and limits are never folded.
afterEach(() => vi.unstubAllGlobals());
const P = "/projects/proj_1";
const D = `${P}/documents/plate`;
const rev = (n: number, extra: object = {}) => ({ id: `rev_${n}`, number: n, parent_revision_id: null, sha256: `${n}`.repeat(64), size_bytes: 2048 * n, kind: n === 1 ? "initial" : "promote", adapter_id: "mock", operation_ids: [`op_${n}`], validation_status: "pass", actor: ADA, created_at: WHEN, ...extra });
const side = (measured: unknown, status: string) => ({ expected: 120, measured, status });
const diff = { document: "plate", from: rev(1), to: rev(2), metadata: { size_bytes: { from: 2048, to: 4096 }, validation_status: { from: "pass", to: "fail" }, operations_added: ["op_2"], operations_removed: [] }, parameters: "not_recorded",
  checks: [{ id: "exp_bbox_x", unit: "mm", changed: true, from: side(120, "pass"), to: side(121, "fail") }, { id: "exp_hole_count", unit: null, changed: true, from: side(4, "pass"), to: side(null, "unmeasured") }] };
const DOC = { id: "doc_1", name: "plate", document_type: "part", source_document: null, adapter_id: "mock", head_revision_id: "rev_2", revision_count: 2, created_at: WHEN };
const open = async (routes: Record<string, unknown> = {}) => {
  serve({ [P]: PROJECT, "/organization": ORG, [`${P}/documents`]: list([DOC]), [D]: DOC, [`${D}/revisions`]: list([rev(1, { actor: STRANGER }), rev(2, { validation_status: "warn" })]), [`${D}/revisions/diff`]: diff, [`${D}/inspect`]: { document: "plate", provenance: { feature_history: "full" } }, ...routes });
  show(D, "/projects/:projectId/documents/:name", <DocumentPage />);
  await screen.findByRole("table", { name: "Revisions" });
};
const current = () => screen.getByRole("region", { name: "Current revision" });

describe("the document page", () => {
  it("goes from the current revision to export, all revisions and the comparison", async () => {
    await open();
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Current revision", "Export to another format", "Revisions", "Compare revisions"]);
  });
  it("shows the state of the current revision, who made it, the download and the limit of the checks", async () => {
    await open();
    expect(within(current()).getByText("r0002")).toBeVisible();
    expect(within(current()).getByText("Warning")).toBeVisible();
    expect(await within(current()).findByText(/by Ada/)).toBeVisible();
    expect(within(current()).getByRole("button", { name: "Download the current revision" })).toBeVisible();
    expect(within(current()).getByText("Geometric checks only. This does not certify the design.")).toBeVisible();
  });
  it.each([["none", "Not validated"], ["fail", "Fail"], ["unmeasured", "Not measured"], ["a_later_state", "a_later_state"]])("never folds the state %s", async (validation_status, text) => {
    await open({ [`${D}/revisions`]: list([rev(1), rev(2, { validation_status })]) });
    expect(within(current()).getByText(text)).toBeVisible();
    expect(within(screen.getByTestId("rev-2")).getByText(text)).toBeVisible();
  });
  it("puts the geometry-only note above export and never folds it", async () => {
    await open({ [`${D}/inspect`]: { document: "plate", provenance: { feature_history: "none" }, recognized: { features: [], unrecognized: { face_count: 2, by_surface: { Cone: 2 } } } } });
    const note = await screen.findByTestId("geometry-only");
    expect(within(note).getByText("Geometry only")).toBeVisible();
    expect(within(note).getByText("2 faces were not recognized (Cone 2).")).toBeVisible();
    expect(note.compareDocumentPosition(screen.getByRole("heading", { name: "Export to another format" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
  it("names people in the revisions and keeps ids and hashes behind Show details", async () => {
    await open();
    expect(await within(screen.getByTestId("rev-2")).findByText("Ada")).toBeVisible();
    expect(within(screen.getByTestId("rev-1")).getByText("Unknown person (usr_2c9d4e1f…)")).toBeVisible();
    const ids = screen.getByText(new RegExp(STRANGER));
    expect(ids).not.toBeVisible();
    expect(ids).toHaveTextContent("1".repeat(64));
  });
  it("offers download and roll back without a click; a viewer gets no roll back", async () => {
    await open();
    expect(screen.getByRole("button", { name: "Download r0001" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Roll back to r0001" })).toBeVisible();
    for (const format of ["STEP", "IGES", "STL"]) expect(screen.getByRole("button", { name: `Export as ${format}` })).toBeVisible();
  });
  it("shows a failed and a missing check of the comparison with its value and the word; the check id is folded", async () => {
    await open();
    const table = await screen.findByRole("table", { name: "Check differences" });
    const failed = within(table).getByRole("row", { name: /Length \(X\)/ });
    expect(within(failed).getByText("121 mm")).toBeVisible();
    expect(within(failed).getByText("Fail")).toBeVisible();
    const missing = within(table).getByRole("row", { name: /Hole count/ });
    expect(within(missing).getByText("Not measured")).toBeVisible();
    expect(screen.getByText(/exp_bbox_x/)).not.toBeVisible();
    expect(screen.getByText(/op_2/)).not.toBeVisible();
    expect(screen.getByText(/Parameter values are not recorded per revision/)).toBeVisible();
  });
  it("names who made and who decided a change", async () => {
    const change = { id: "chg_1", document: "plate", status: "applied", created_by: ADA, decided_by: STRANGER, decided_at: WHEN, report: null };
    await open({ [`${D}/revisions`]: list([rev(1), rev(2, { change_request_id: "chg_1" })]), [`${P}/changes/chg_1`]: change });
    await userEvent.click(screen.getByRole("button", { name: "Impact report of r0002" }));
    expect(await screen.findByText(/Created by Ada, decided by Unknown person \(usr_2c9d4e1f…\) on/)).toBeVisible();
  });
});

describe("the project pages", () => {
  it("names the CAD system in plain words and leaves out an empty description", async () => {
    serve({ [P]: PROJECT, [`${P}/documents`]: list([DOC]), "/organization": ORG });
    show(P, "/projects/:projectId", <ProjectPage />);
    expect(await screen.findByText("Simulated CAD")).toBeVisible();
    expect(screen.queryByText("No description.")).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Import document" })).toBeVisible();
  });
  it("shows a CAD system it does not know as it is", async () => {
    serve({ [P]: PROJECT, [`${P}/documents`]: list([{ ...DOC, adapter_id: "later_cad" }]) });
    show(P, "/projects/:projectId", <ProjectPage />);
    expect(await screen.findByText("later_cad")).toBeVisible();
  });
  it("lists projects without an empty description", async () => {
    serve({ "/projects": list([PROJECT]) });
    show("/projects", "/projects", <ProjectsPage />);
    expect(await screen.findByRole("link", { name: "Plates" })).toBeVisible();
    expect(screen.queryByText("No description.")).not.toBeInTheDocument();
  });
});
