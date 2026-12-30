import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Dashboard } from "./Dashboard";
import { PROJECT, WHEN, fail, job, list, request, serve, show } from "./fake-server";
import { formatWhen } from "./model";

// F59 session 3. F18-DASHBOARD-RACE: the jobs are read before the documents, so a finished job is never shown without its document.
afterEach(() => vi.unstubAllGlobals());
const P = "/projects/proj_1";
const health = { "/diagnostics": { status: "ok", adapters: ["mock"] } };
const recent = () => screen.findByRole("region", { name: "Recent jobs" });

describe("the dashboard", () => {
  it("names jobs by their request and shows their state", async () => {
    serve({ ...health, "/projects": list([PROJECT]), [`${P}/documents`]: list([]), [`${P}/jobs`]: list([job("a", { status: "failed" }), job("b")]), [`${P}/requests`]: list([request("a", "Create a flange")]) });
    show("/dashboard", "/dashboard", <Dashboard />);
    const region = await recent();
    expect(within(region).getByRole("link", { name: "Create a flange" })).toHaveAttribute("href", `${P}/jobs/a`);
    expect(within(region).getByText("Failed")).toBeVisible();
    expect(within(region).getByRole("link", { name: `Request from ${formatWhen(WHEN)}` })).toBeVisible();
  });
  it("still shows jobs and documents when the requests cannot be read", async () => {
    serve({ ...health, "/projects": list([PROJECT]), [`${P}/documents`]: list([{ id: "d", name: "plate", revision_count: 1, created_at: WHEN }]), [`${P}/jobs`]: list([job("a")]), [`${P}/requests`]: fail(500, "INTERNAL_ERROR") });
    show("/dashboard", "/dashboard", <Dashboard />);
    expect(within(await recent()).getByRole("link", { name: /^Request from/ })).toBeVisible();
    expect(screen.getByRole("link", { name: "plate" })).toBeVisible();
  });
  it("asks for the documents only after the jobs have answered", async () => {
    let answered = false;
    let tooEarly = false;
    serve({ ...health, "/projects": list([PROJECT]), [`${P}/requests`]: list([]),
      [`${P}/jobs`]: async () => { await new Promise((r) => setTimeout(r, 20)); answered = true; return list([job("a")]); },
      [`${P}/documents`]: () => { tooEarly ||= !answered; return list([]); } });
    show("/dashboard", "/dashboard", <Dashboard />);
    await recent();
    expect(tooEarly).toBe(false);
  });
  it("says that only the five newest projects are read when there are more", async () => {
    const projects = Array.from({ length: 6 }, (_, i) => ({ ...PROJECT, id: `proj_${i}`, name: `P${i}` }));
    serve({ ...health, "/projects": list(projects), ...Object.fromEntries(projects.flatMap((p) => [[`/projects/${p.id}/documents`, list([])], [`/projects/${p.id}/jobs`, list([])]])) });
    show("/dashboard", "/dashboard", <Dashboard />);
    expect(await screen.findByText("Documents and jobs are shown for the 5 newest of 6 projects.")).toBeVisible();
  });
});
