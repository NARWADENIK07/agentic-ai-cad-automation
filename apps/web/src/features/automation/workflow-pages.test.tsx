import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ORG, PROJECT, WHEN, list, serve, show } from "../workspace/fake-server";
import { BatchPage, BatchesPage, NewBatchPage } from "./Batches";
import { WorkflowPage, WorkflowRunPage, WorkflowsPage } from "./Workflows";

// F59 session 4 (D-101), at the network level. `toBeVisible` on purpose, because `toHaveTextContent` also finds folded text.
const P = "/projects/proj_1";
const NO_CERTIFICATE = "Geometric checks only. This does not certify the design.";
const CANNOT_RUN = "Your role can look at workflows but not run them. Ask an engineer or an admin.";
const HASH = "ab12cd34ef56".padEnd(64, "0");
const param = (id: string, label: string, value: number | null) => ({ id, label, kind: "length", unit: "mm", default: value, min: 1, max: 1000 });
const WORKFLOW = {
  id: "wf_1", version: 1, name: "Mounting plate", description: "Rectangular plate.", origin: "import", content_hash: "c", created_by: "usr_test", created_at: WHEN,
  parameters: [param("plate_length", "Plate length", 120), param("plate_width", "Plate width", 80)], step_count: 2, operations: ["create_sketch", "add_pad"],
  limitations: ["Values that were not turned into parameters keep the numbers of the original run."],
};
/** As the server answers when only the length was typed (`automation_engine/workflows/build.py`). */
const PLAN = {
  plan_id: "plan_1", request_id: "req_1", intent: "workflow", document_name: "plate_copy", risk: "low", summary: "Run workflow 'Mounting plate' to create new part 'plate_copy' in 2 steps.",
  parameters: [{ id: "plate_length", name: "Plate length", value: 120, unit: "mm", source: "user", confirmed: true }, { id: "plate_width", name: "Plate width", value: 80, unit: "mm", source: "default", confirmed: false }],
  steps: [
    { step: 0, feature_id: "base_sketch", operation: "create_sketch", operation_id: "op_1", description: "Sketch a 120 × 80 mm rectangle on the XY plane.", translation: "native", params: {} },
    { step: 1, feature_id: "base_pad", operation: "add_pad", operation_id: "op_2", description: "Pad sketch 'base_sketch' by 10 mm.", translation: "native", params: { length: { value: 10, unit: "mm" } } },
  ],
  expectations: [], expected_outputs: [], assumptions: ["Plate width (plate_width) is an assumed default."], limitations: WORKFLOW.limitations,
};
const POLICY = { risk: "low", approval_required: true, explicit_confirmation: false, reasons: ["Assumption: Plate width (plate_width) is an assumed default."] };
const RUN = { id: "job_1", kind: "workflow_run", status: "approval_required", workflow_id: "wf_1", workflow_version: 1, document: "plate_copy", not_before: null, approval: { plan: PLAN, plan_hash: HASH, policy: POLICY }, result: null, error: null };
const COUNTS = { queued: 0, running: 0, completed: 1, failed: 1, cancelled: 0, skipped: 0 };
const item = (index: number, extra: object) => ({ index, values: { plate_length: 120 + index, plate_width: 80 }, document: `plate_${index}`, status: "completed", revision_id: "rev_1", validation_status: "pass", error: null, ...extra });
const BATCH = {
  id: "bat_1", workflow_id: "wf_1", workflow_version: 1, status: "completed_with_errors", batch_hash: "b", stop_on_first_failure: false, run_at: null, job_id: "job_2", created_by: "usr_test", created_at: WHEN, confirmed_by: "usr_test", finished_at: WHEN,
  item_count: 2, counts: COUNTS, items: [item(0, {}), item(1, { status: "failed", validation_status: null, error: { code: "VALIDATION_FAILED", message: "The result did not match the plan.", retryable: false } })],
};

let sent: { path: string; body: Record<string, unknown> }[];
/** The fake server, and every body that was sent. */
function world(role = "owner", extra: Record<string, unknown> = {}) {
  sent = [];
  serve({
    [P]: { ...PROJECT, role }, "/organization": ORG, [`${P}/workflows`]: list([WORKFLOW]), [`${P}/workflows/wf_1`]: WORKFLOW,
    [`${P}/workflows/wf_1/dry-run`]: { workflow_id: "wf_1", version: 1, plan: PLAN, plan_hash: HASH, policy: POLICY, can_run: true, problem: null },
    [`${P}/workflows/wf_1/runs`]: { job_id: "job_1", workflow_id: "wf_1" }, [`${P}/workflows/wf_1/macro`]: "# macro",
    [`${P}/workflow-runs/job_1`]: RUN, [`${P}/workflow-runs/job_1/approve`]: { ...RUN, status: "queued", approval: null }, [`${P}/batches`]: list([BATCH]), [`${P}/batches/bat_1`]: BATCH, ...extra,
  });
  const inner = globalThis.fetch;
  vi.stubGlobal("fetch", (input: string, init?: RequestInit) => {
    if (init?.method === "POST") sent.push({ path: new URL(String(input), "http://localhost").pathname.replace("/api/v1", ""), body: JSON.parse(String(init.body ?? "{}")) as Record<string, unknown> });
    return inner(input, init);
  });
}
beforeEach(() => { URL.createObjectURL = vi.fn(() => "blob:test") as typeof URL.createObjectURL; URL.revokeObjectURL = vi.fn(); vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined); });
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const workflow = () => show(`${P}/workflows/wf_1`, "/projects/:projectId/workflows/:workflowId", <WorkflowPage />);
const run = () => show(`${P}/workflow-runs/job_1`, "/projects/:projectId/workflow-runs/:jobId", <WorkflowRunPage />);
const approval = async () => within(await screen.findByRole("region", { name: "Approval" }));
const line = (of: ReturnType<typeof within>, name: string) => within(within(of.getByRole("list", { name: "Values" })).getAllByRole("listitem").find((li) => li.textContent?.includes(name))!);

describe("a blank field of a workflow (D-101, point 1)", () => {
  it.each([["Check plan", "dry-run"], ["Run", "runs"], ["Download macro", "macro"]])("%s sends it as blank: only typed values are in the request", async (button, path) => {
    world();
    workflow();
    await userEvent.type(await screen.findByLabelText(/^Plate length/), "130");
    await userEvent.click(await screen.findByRole("button", { name: button }));
    await waitFor(() => expect(sent.map((s) => s.path)).toEqual([`${P}/workflows/wf_1/${path}`]));
    expect(sent[0]!.body.values).toEqual({ plate_length: 130 });
  });
  it("still refuses a blank field that has no default, before anything is sent", async () => {
    world("owner", { [`${P}/workflows/wf_1`]: { ...WORKFLOW, parameters: [param("plate_length", "Plate length", null)] } });
    workflow();
    await userEvent.click(await screen.findByRole("button", { name: "Check plan" }));
    expect(await screen.findByText("Needed to continue.")).toBeVisible();
    expect(sent).toEqual([]);
  });
  it("the checked plan shows it as \"Assumed\" with its value and unit; a typed one is not marked", async () => {
    world();
    workflow();
    await userEvent.click(await screen.findByRole("button", { name: "Check plan" }));
    const plan = within(await screen.findByRole("region", { name: "Plan check" }));
    expect(line(plan, "Plate width").getByText("80.00 mm")).toBeVisible();
    expect(line(plan, "Plate width").getByText("Assumed")).toBeVisible();
    expect(line(plan, "Plate length").getByText("120.00 mm")).toBeVisible();
    expect(line(plan, "Plate length").queryByText("Assumed")).toBeNull();
    expect(plan.getByText(/The macro and this check do not include approval or validation/)).toBeVisible();
  });
});

describe("the approval of a workflow run (D-101, point 2)", () => {
  it("shows every value with its unit, the assumed ones marked, without a click", async () => {
    world();
    run();
    const box = await approval();
    for (const [name, value] of [["Plate length", "120.00 mm"], ["Plate width", "80.00 mm"]] as const) {
      expect(line(box, name).getByText(name)).toBeVisible();
      expect(line(box, name).getByText(value)).toBeVisible();
    }
    expect(line(box, "Plate width").getByText("Assumed")).toBeVisible();
    // The person who approves may be another one than the person who typed the value.
    expect(box.queryByText("You specified")).toBeNull();
  });
  it("shows the steps in words, the limits and why approval is needed; codes and the hash are in the details", async () => {
    world();
    run();
    const box = await approval();
    for (const text of [/Sketch a 120 × 80 mm rectangle/, /by 10 mm/, WORKFLOW.limitations[0]!, /Approval needed/]) expect(box.getByText(text)).toBeVisible();
    for (const text of [/create_sketch/, /add_pad/, new RegExp(HASH.slice(0, 12))]) for (const el of box.getAllByText(text)) expect(el).not.toBeVisible();
    await userEvent.click(box.getByText("Show details"));
    expect(box.getByText(/create_sketch/)).toBeVisible();
  });
  it("\"Approve and run\" waits until every assumed value is ticked", async () => {
    const two = { ...PLAN, parameters: PLAN.parameters.map((p) => ({ ...p, source: "default", confirmed: false })) };
    world("owner", { [`${P}/workflow-runs/job_1`]: { ...RUN, approval: { ...RUN.approval, plan: two } } });
    run();
    const box = await approval();
    const approve = box.getByRole("button", { name: "Approve and run" });
    expect(approve).toBeDisabled();
    expect(box.getByText("Confirm the assumed values to approve.")).toBeVisible();
    await userEvent.click(box.getByRole("checkbox", { name: "Confirm plate length 120.00 mm" }));
    expect(approve).toBeDisabled();
    await userEvent.click(box.getByRole("checkbox", { name: "Confirm plate width 80.00 mm" }));
    expect(approve).toBeEnabled();
    await userEvent.click(box.getByRole("checkbox", { name: "Confirm plate width 80.00 mm" }));
    expect(approve).toBeDisabled(); // a tick can be taken back
    expect(sent).toEqual([]);
    await userEvent.click(box.getByRole("checkbox", { name: "Confirm plate width 80.00 mm" }));
    await userEvent.click(approve);
    await waitFor(() => expect(sent).toEqual([{ path: `${P}/workflow-runs/job_1/approve`, body: { plan_hash: HASH } }]));
  });
  it("shows a value as it will be built, never rounded", async () => {
    world("owner", { [`${P}/workflow-runs/job_1`]: { ...RUN, approval: { ...RUN.approval, plan: { ...PLAN, parameters: [{ ...PLAN.parameters[1], value: 80.125 }] } } } });
    run();
    const box = await approval();
    expect(line(box, "Plate width").getByText("80.125 mm")).toBeVisible();
    expect(box.getByRole("checkbox", { name: "Confirm plate width 80.125 mm" })).toBeVisible();
  });
  it("without an assumed value nothing has to be ticked, and Reject never waits", async () => {
    world("owner", { [`${P}/workflow-runs/job_1`]: { ...RUN, approval: { ...RUN.approval, plan: { ...PLAN, parameters: [PLAN.parameters[0]], assumptions: [] } } } });
    run();
    const box = await approval();
    expect(box.getByRole("button", { name: "Approve and run" })).toBeEnabled();
    expect(box.getByRole("button", { name: "Reject" })).toBeEnabled();
    expect(box.queryByRole("checkbox")).toBeNull();
  });
  it("a viewer reads the values but has no buttons and no ticks", async () => {
    world("viewer");
    run();
    const box = await approval();
    expect(line(box, "Plate width").getByText("80.00 mm")).toBeVisible();
    expect(box.getByText(/A reviewer or above approves/)).toBeVisible();
    expect(box.queryByRole("button")).toBeNull();
    expect(box.queryByRole("checkbox")).toBeNull();
  });
  it.each([["pass", "Checks passed"], ["warn", "Checks have a warning"], ["a_later_status", "a_later_status"]])("a finished run with the result %s says so, and that this certifies nothing", async (validation_status, words) => {
    world("owner", { [`${P}/workflow-runs/job_1`]: { ...RUN, status: "completed", approval: null, result: { validation_status } } });
    run();
    expect(await screen.findByText(words)).toBeVisible();
    expect(screen.getByText(NO_CERTIFICATE)).toBeVisible();
  });
  it("why a run failed is visible", async () => {
    world("owner", { [`${P}/workflow-runs/job_1`]: { ...RUN, status: "failed", approval: null, error: { code: "EXECUTION_FAILED", message: "The pad could not be built.", retryable: false } } });
    run();
    expect(await screen.findByText("The pad could not be built.")).toBeVisible();
  });
});

describe("roles that cannot run (D-101, point 4)", () => {
  const RUNS = ["Check plan", "Run", "Run as a batch"];
  const shown = (name: string) => screen.queryByRole("button", { name }) ?? screen.queryByRole("link", { name });
  it.each(["viewer", "reviewer"])("%s: no button that runs something, a sentence that says why, and export stays", async (role) => {
    world(role);
    workflow();
    expect(await screen.findByText(CANNOT_RUN)).toBeVisible();
    for (const name of RUNS) expect(shown(name), name).toBeNull();
    for (const name of ["Export workflow", "Download macro"]) expect(screen.getByRole("button", { name })).toBeVisible();
  });
  it.each(["engineer", "admin", "owner"])("%s: all of them, and no such sentence", async (role) => {
    world(role);
    workflow();
    for (const name of RUNS) await waitFor(() => expect(shown(name), name).toBeVisible());
    expect(screen.queryByText(CANNOT_RUN)).toBeNull();
  });
  it("while the role is not known yet, neither the buttons nor the sentence", async () => {
    world("owner", { [P]: () => new Promise(() => undefined) });
    workflow();
    await screen.findByRole("button", { name: "Export workflow" });
    for (const name of RUNS) expect(shown(name), name).toBeNull();
    expect(screen.queryByText(CANNOT_RUN)).toBeNull();
  });
  it("the page for a new batch, opened by its address, says why there is no form", async () => {
    world("viewer");
    show(`${P}/batches/new`, "/projects/:projectId/batches/new", <NewBatchPage />);
    expect(await screen.findByText(CANNOT_RUN)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Create batch" })).toBeNull();
  });
});

describe("no promise of a button that does not exist", () => {
  const promise = /save it as a workflow|save a workflow|save as workflow/i;
  it("the empty list names the import, for a person who can import", async () => {
    world("engineer", { [`${P}/workflows`]: list([]) });
    show(`${P}/workflows`, "/projects/:projectId/workflows", <WorkflowsPage />);
    expect(await screen.findByText(/^No workflows yet\. Import a workflow file/)).toBeVisible();
    expect(await screen.findByLabelText("Import a workflow file")).toBeVisible();
    expect(document.body.textContent).not.toMatch(promise);
  });
  it("the empty list says who can import, for a person who cannot", async () => {
    world("viewer", { [`${P}/workflows`]: list([]) });
    show(`${P}/workflows`, "/projects/:projectId/workflows", <WorkflowsPage />);
    expect(await screen.findByText(/^No workflows yet\. An engineer or an admin can import a workflow file/)).toBeVisible();
    expect(document.body.textContent).not.toMatch(promise);
  });
  it("a new batch without a workflow leads to the workflows", async () => {
    world("engineer", { [`${P}/workflows`]: list([]) });
    show(`${P}/batches/new`, "/projects/:projectId/batches/new", <NewBatchPage />);
    const empty = within(await screen.findByTestId("empty"));
    expect(empty.getByRole("link", { name: /Workflows/ })).toHaveAttribute("href", `${P}/workflows`);
    expect(document.body.textContent).not.toMatch(promise);
  });
});

describe("batches in plain words", () => {
  const batch = () => show(`${P}/batches/bat_1`, "/projects/:projectId/batches/:batchId", <BatchPage />);
  it("the list names a batch by its workflow, not by its id", async () => {
    world();
    show(`${P}/batches`, "/projects/:projectId/batches", <BatchesPage />);
    const table = within(await screen.findByRole("table", { name: "Batches" }));
    expect(await table.findByRole("link", { name: /^Mounting plate/ })).toHaveAttribute("href", `${P}/batches/bat_1`);
    expect(table.queryByRole("link", { name: /bat_1/ })).toBeNull();
  });
  it("a batch whose workflow cannot be read says so with its date and keeps the raw names of the values", async () => {
    world("owner", { [`${P}/workflows`]: list([]), [`${P}/workflows/wf_1`]: undefined });
    batch();
    expect(await screen.findByText(/plate_length 120/)).toBeVisible();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/^Batch from /);
  });
  it("every item shows its values with names and units, and why it failed", async () => {
    world();
    batch();
    const rows = within(await screen.findByRole("table", { name: "Batch items" })).getAllByRole("row").slice(1);
    await waitFor(() => expect(within(rows[0]!).getByText(/Plate length 120\.00 mm/)).toBeVisible());
    expect(within(rows[0]!).getByText(/Plate width 80\.00 mm/)).toBeVisible();
    expect(within(rows[1]!).getByText("Failed")).toBeVisible();
    expect(within(rows[1]!).getByText("The result did not match the plan.")).toBeVisible();
  });
  it("a value that the batch does not hold is shown with the default that the run will use", async () => {
    world("owner", { [`${P}/batches/bat_1`]: { ...BATCH, items: [item(0, { values: { plate_length: 120 } })] } });
    batch();
    expect(await screen.findByText(/Plate length 120\.00 mm · Plate width 80\.00 mm \(assumed default\)/)).toBeVisible();
  });
  it("a batch still sends its defaults: the server stores them as they are sent", async () => {
    world("engineer", { [`${P}/batches`]: () => (sent.length ? { id: "bat_1" } : list([])) });
    show(`${P}/batches/new`, "/projects/:projectId/batches/new", <NewBatchPage />);
    await userEvent.type(await screen.findByLabelText("Plate length, item 1"), "130");
    await userEvent.click(screen.getByRole("button", { name: "Create batch" }));
    await waitFor(() => expect(sent[0]?.body.items).toEqual([{ values: { plate_length: 130, plate_width: 80 } }]));
  });
  it("says that the checks do not certify the design", async () => {
    world();
    batch();
    await screen.findByRole("table", { name: "Batch items" });
    expect(screen.getByText(NO_CERTIFICATE)).toBeVisible();
    expect(screen.getByText(/cannot always tell which values were left blank/)).toBeVisible();
  });
  it("names the columns that a pasted table needs", async () => {
    world();
    show(`${P}/batches/new`, "/projects/:projectId/batches/new", <NewBatchPage />);
    await screen.findByRole("table", { name: "Items" });
    for (const id of ["plate_length", "plate_width"]) expect(screen.getByText(new RegExp(id))).toBeVisible();
  });
});
