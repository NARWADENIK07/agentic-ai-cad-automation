import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { JobPage, JobsPage } from "./Jobs";
import { PROJECT, WHEN, fail, job, list, request, serve, show } from "./fake-server";
import { formatWhen } from "./model";

// F59 session 3: a job is named by what the person asked for and leads to the conversation. Ids and codes are folded, states and problems never.
vi.mock("../../services/job-stream", () => ({ followJob: () => ({ close: () => undefined }) }));
afterEach(() => vi.unstubAllGlobals());

const P = "/projects/proj_1";
const TEXT = "Create a mounting plate 120 × 80 × 10 mm";
const jobs = (routes: Record<string, unknown>) => { const asked = serve({ [P]: PROJECT, ...routes }); show(`${P}/jobs`, "/projects/:projectId/jobs", <JobsPage />); return asked; };
const one = (j: object, routes: Record<string, unknown> = {}, events: object[] = []) => {
  const asked = serve({ [P]: PROJECT, [`${P}/jobs/job_1`]: job("job_1", { request_id: "req_1", ...j }), [`${P}/jobs/job_1/events`]: list(events), [`${P}/requests/req_1`]: { ...request("1", TEXT), id: "req_1" }, ...routes });
  show(`${P}/jobs/job_1`, "/projects/:projectId/jobs/:jobId", <JobPage />);
  return asked;
};
const event = (sequence: number, type: string, payload: object = {}) => ({ job_id: "job_1", sequence, type, timestamp: WHEN, payload });
const rowOf = async (name: string | RegExp) => (await screen.findByRole("link", { name })).closest("tr")!;

describe("the list of jobs", () => {
  it("names a job by the text of its own request, also when two share a conversation, and links to the conversation in this project", async () => {
    jobs({ [`${P}/jobs`]: list([job("a"), job("b", { status: "approval_required", finished_at: null })]), [`${P}/requests`]: list([request("a", TEXT, "conv_1", TEXT), request("b", "Make the holes 10 mm", "conv_1", TEXT)]) });
    const first = await rowOf(TEXT);
    const second = await rowOf("Make the holes 10 mm");
    expect(within(first).getByRole("link", { name: TEXT })).toHaveAttribute("href", `${P}/jobs/a`);
    for (const row of [first, second]) expect(within(row).getByRole("link", { name: /^Open conversation/ })).toHaveAttribute("href", "/c/conv_1?project=proj_1");
    expect(within(first).getByText("Completed")).toBeVisible();
    expect(within(second).getByText("Waiting for approval")).toBeVisible();
  });
  it("uses the title of the conversation when a request has no text", async () => {
    jobs({ [`${P}/jobs`]: list([job("a")]), [`${P}/requests`]: list([request("a", "", "conv_1", "Plate for the pump")]) });
    expect(await screen.findByRole("link", { name: "Plate for the pump" })).toBeVisible();
  });
  it("says honestly when a request is not in the list: a name with the time, the way to the job, no conversation", async () => {
    jobs({ [`${P}/jobs`]: list([job("a")]), [`${P}/requests`]: list([]) });
    const row = await rowOf(`Request from ${formatWhen(WHEN)}`);
    expect(within(row).queryByRole("link", { name: /conversation/ })).not.toBeInTheDocument();
  });
  it("still shows every job and its state when the requests cannot be read", async () => {
    jobs({ [`${P}/jobs`]: list([job("a", { status: "failed", error: { code: "EXECUTION_FAILED", message: "A step failed.", retryable: false } })]), [`${P}/requests`]: fail(500, "INTERNAL_ERROR") });
    const row = await rowOf(`Request from ${formatWhen(WHEN)}`);
    expect(within(row).getByText("Failed")).toBeVisible();
  });
  it.each([["drawing_build", "Create or change a drawing"], ["drawing_intake", "Read an uploaded drawing"], ["knowledge_ingest", "Read a reference document"], ["workflow_run", "Workflow run"], ["batch_run", "Batch run"], ["a_later_kind", "Job: a_later_kind"]])("names a job of the kind %s that did not start in a chat", async (kind, name) => {
    jobs({ [`${P}/jobs`]: list([job("a", { kind, request_id: null })]), [`${P}/requests`]: list([]) });
    const row = await rowOf(name);
    expect(within(row).queryByRole("link", { name: /conversation/ })).not.toBeInTheDocument();
  });
  it("reads further pages of jobs and of requests", async () => {
    const pages = (a: object, b: object) => (q: URLSearchParams) => (q.get("cursor") === "next" ? list([b]) : list([a], "next"));
    jobs({ [`${P}/jobs`]: pages(job("a"), job("b")), [`${P}/requests`]: pages(request("a", TEXT), request("b", "A flange with six holes")) });
    expect(await screen.findByRole("link", { name: "A flange with six holes" })).toBeVisible();
    expect(screen.getByRole("link", { name: TEXT })).toBeVisible();
  });
  it("says that there may be more jobs when the server has reached its limit, and only then", async () => {
    const many = (n: number) => Array.from({ length: n }, (_, i) => job(`j${i}`, { kind: "batch_run", request_id: null }));
    jobs({ [`${P}/jobs`]: list(many(500)), [`${P}/requests`]: list([]) });
    expect(await screen.findByText(/The server lists at most 500 jobs of a project\. This project may have more/)).toBeVisible();
    cleanup();
    jobs({ [`${P}/jobs`]: list(many(3)), [`${P}/requests`]: list([]) });
    await screen.findByRole("table", { name: "Jobs" });
    expect(screen.queryByText(/The server lists at most/)).not.toBeInTheDocument();
  }, 20_000);
  it("keeps the ids behind Show details, with the name beside each", async () => {
    jobs({ [`${P}/jobs`]: list([job("a")]), [`${P}/requests`]: list([request("a", TEXT)]) });
    await screen.findByRole("link", { name: TEXT });
    const id = screen.getByText(/req_a/);
    expect(id).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    expect(id).toBeVisible();
    expect(id).toHaveTextContent(TEXT);
  });
});

describe("the page of one job", () => {
  it("has the request as its title and the way to the conversation, also when the lists do not have it", async () => {
    const asked = one({}, { [`${P}/requests`]: list([]) });
    expect(await screen.findByRole("heading", { level: 1, name: TEXT })).toBeVisible();
    expect(screen.getByRole("link", { name: "Open conversation" })).toHaveAttribute("href", "/c/conv_1?project=proj_1");
    expect(asked).toContain(`${P}/requests/req_1`);
  });
  it("shortens a long request in the title and shows all of it below", async () => {
    const long = `${TEXT} ${"with a very long description ".repeat(6)}and the last word`;
    one({}, { [`${P}/requests/req_1`]: request("1", long) });
    expect((await screen.findByRole("heading", { level: 1, name: /^Create a mounting plate/ })).textContent!.length).toBeLessThanOrEqual(81);
    expect(screen.getByText(long)).toBeVisible();
  });
  it("says that the text cannot be read, without a link", async () => {
    one({}, { [`${P}/requests/req_1`]: fail(404, "NOT_FOUND") });
    expect(await screen.findByText("The text of this request is not available.")).toBeVisible();
    expect(screen.getByRole("heading", { level: 1, name: `Request from ${formatWhen(WHEN)}` })).toBeVisible();
    expect(screen.queryByRole("link", { name: /conversation/ })).not.toBeInTheDocument();
  });
  it("says that a drawing job did not start in a chat and links the drawing it made", async () => {
    const asked = one({ kind: "drawing_build", request_id: null, result: { document: "plate_drw", revision_id: "rev_1" } });
    expect(await screen.findByRole("heading", { level: 1, name: "Create or change a drawing" })).toBeVisible();
    expect(screen.getByText("This job did not start in a chat.")).toBeVisible();
    expect(screen.getByRole("link", { name: "plate_drw" })).toHaveAttribute("href", `${P}/documents/plate_drw`);
    expect(asked.filter((a) => a.includes("/requests"))).toEqual([]);
  });
  it("tells the steps in plain words; the raw log and the ids need Show details", async () => {
    one({}, {}, [event(1, "queued"), event(2, "started"), event(3, "progress", { node: "plan" }), event(4, "approval_required"), event(5, "progress", { phase: "a_later_phase" }), event(6, "validation_started"), event(7, "completed")]);
    const log = await screen.findByRole("log", { name: "Job log" });
    for (const text of ["Queued", "Started", "Wrote the plan", "Waiting for approval", "a later phase", "Checking the result", "Completed"]) expect(await within(log).findByText(text)).toBeVisible();
    expect(screen.getByRole("button", { name: "Copy log" })).toBeVisible();
    const raw = screen.getByText(/003 .* progress plan/);
    expect(raw).not.toBeVisible();
    expect(screen.getByText(/req_1/)).not.toBeVisible();
    await userEvent.click(screen.getByText("Show details"));
    expect(raw).toBeVisible();
    expect(screen.getByText(/req_1/)).toBeVisible();
  });
  it("never folds why a job failed", async () => {
    one({ status: "failed", error: { code: "EXECUTION_FAILED", message: "The pad could not be built.", retryable: false } }, {}, [event(1, "failed", { error: { code: "EXECUTION_FAILED", message: "The pad could not be built." } })]);
    expect(await screen.findByRole("alert")).toHaveTextContent("The pad could not be built.");
    expect(screen.getByRole("alert")).toBeVisible();
    expect(screen.getByTestId("job-status")).toHaveTextContent("Failed");
    expect(await within(screen.getByRole("log")).findByText("Failed: The pad could not be built.")).toBeVisible();
  });
  it("never folds that FreeCAD may still be running, with the number of the process", async () => {
    const message = "FreeCAD could not be closed. It may still be running in the background.";
    one({ status: "cancelled" }, {}, [event(1, "cancelled", { process_left: true, process_id: 4711, message })]);
    const alert = await screen.findByRole("alert");
    expect(alert).toBeVisible();
    expect(alert).toHaveTextContent(`${message} (process 4711)`);
  });
});
