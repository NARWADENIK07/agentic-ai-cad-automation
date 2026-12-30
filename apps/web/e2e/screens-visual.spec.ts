import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { apiError, fontsReady, mockApi } from "./support";

// Every F18 screen with fixed fixtures: axe and a baseline in light and dark, plus the narrow layouts.
// Baselines live in e2e/__screenshots__/. Refresh them on purpose with `npm run e2e:update`.
test.use({ reducedMotion: "reduce" });

const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const WHEN = "2026-12-10T09:30:00+00:00";
const PROJECT = { id: "proj_1", name: "Plates", description: "Mounting plates", created_at: WHEN, role: "owner", organization_id: "org_test" };
const rev = (n: number, extra: object = {}) => ({
  id: `rev_${n}`, number: n, parent_revision_id: n > 1 ? `rev_${n - 1}` : null, sha256: "a".repeat(64), size_bytes: 2048 * n, kind: n === 1 ? "initial" : "promote",
  adapter_id: "mock", operation_ids: [`op_${n}`], validation_status: "pass", actor: "usr_test", created_at: WHEN, ...extra,
});
const JOBS = [
  { id: "job_done", request_id: "req_1", kind: "agent_request", status: "completed", cancel_requested: false, error: null, created_at: "2026-12-10T09:31:00+00:00", updated_at: WHEN, started_at: "2026-12-10T09:31:01+00:00", finished_at: "2026-12-10T09:31:05+00:00" },
  { id: "job_wait", request_id: "req_2", kind: "agent_request", status: "approval_required", cancel_requested: false, error: null, created_at: "2026-12-10T09:40:00+00:00", updated_at: WHEN, started_at: "2026-12-10T09:40:01+00:00", finished_at: null },
];
const REQUESTS = [
  { id: "req_1", conversation_id: "conv_1", title: "Create a mounting plate 120 × 80 × 10 mm", text: "Create a mounting plate 120 × 80 × 10 mm", created_at: "2026-12-10T09:31:00+00:00" },
  { id: "req_2", conversation_id: "conv_1", title: "Create a mounting plate 120 × 80 × 10 mm", text: "Make the four holes 10 mm", created_at: "2026-12-10T09:40:00+00:00" },
];
const EVENTS = [
  { job_id: "job_done", sequence: 1, type: "queued", timestamp: WHEN, payload: {} },
  { job_id: "job_done", sequence: 2, type: "started", timestamp: WHEN, payload: {} },
  { job_id: "job_done", sequence: 3, type: "completed", timestamp: WHEN, payload: {} },
];
const DIFF = {
  document: "plate", from: rev(1), to: rev(2),
  metadata: { size_bytes: { from: 2048, to: 4096 }, validation_status: { from: "pass", to: "warn" }, operations_added: ["op_2"], operations_removed: [] },
  checks: [
    { id: "bbox_x", unit: "mm", changed: true, from: { expected: 120, measured: 120, status: "pass" }, to: { expected: 120, measured: 121, status: "fail" } },
    { id: "hole_count", unit: null, changed: false, from: { expected: 4, measured: 4, status: "pass" }, to: { expected: 4, measured: 4, status: "pass" } },
  ],
  parameters: "not_recorded",
};
const ORG = {
  id: "org_test", name: "Ada's workspace", role: "owner", roles: ["owner", "admin", "engineer", "reviewer", "viewer"],
  members: [{ user_id: "usr_test", email: "ada@example.com", display_name: "Ada", role: "owner", joined_at: WHEN }, { user_id: "usr_2", email: "vic@example.com", display_name: "Vic", role: "viewer", joined_at: WHEN }],
};
const AUDIT = [
  { id: "aud_2", timestamp: "2026-12-10T10:00:00+00:00", kind: "document.rollback", actor: "usr_test", request_id: null, data: { document: "plate", rolled_back_to_number: 1 } },
  { id: "aud_1", timestamp: WHEN, kind: "approval_decided", actor: "usr_test", request_id: "req_1", data: { decision: "approved", plan_hash: "b".repeat(64) } },
];
const ENV = { status: "READY", failed_checks: 0, warning_checks: 1, checks: [{ id: "freecad", name: "FreeCAD", status: "PASS", version: "1.1.4", message: "FreeCAD runs and reports its version." }, { id: "ollama", name: "Ollama", status: "WARN", message: "No model server found." }] };
const CAPS = { adapter_id: "mock", adapter_version: "1", cad_version: "simulated", operations: { create_box: "native", add_hole: "limited" }, features: {}, formats: { export: ["FCStd"], import: [] }, reasons: { add_hole: "Simulated only." } };

async function mockScreens(page: Page, role = "owner") {
  await mockApi(page, { signedIn: true });
  await page.route("**/api/v1/**", (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace("/api/v1", "");
    const method = route.request().method();
    if (path.startsWith("/auth/")) return route.fallback();
    if (path === "/diagnostics") return json(route, { status: "ok", database: "ok", adapters: ["mock"], default_adapter: "mock", model: { id: "test-model", is_local: true } });
    if (path === "/diagnostics/environment") return role === "owner" ? json(route, ENV) : json(route, apiError("PERMISSION_DENIED", "Your role does not allow this action."), 403);
    if (path === "/adapters") return json(route, { items: [{ id: "mock", default: true, known: true }], next_cursor: null });
    if (path === "/adapters/mock/capabilities") return json(route, CAPS);
    if (path === "/organization") return json(route, { ...ORG, role });
    if (path === "/projects" && method === "GET") return json(route, { items: [{ ...PROJECT, role }], next_cursor: null });
    if (path === "/projects/proj_1") return json(route, { ...PROJECT, role });
    if (path === "/projects/proj_1/documents") return json(route, { items: [{ id: "doc_1", name: "plate", adapter_id: "mock", head_revision_id: "rev_2", revision_count: 2, created_at: WHEN, role }], next_cursor: null });
    if (path === "/projects/proj_1/documents/plate") return json(route, { id: "doc_1", name: "plate", adapter_id: "mock", head_revision_id: "rev_2", revision_count: 2, created_at: WHEN, role });
    if (path === "/projects/proj_1/documents/plate/revisions") return json(route, { items: [rev(1), rev(2, { validation_status: "warn" })], next_cursor: null });
    if (path === "/projects/proj_1/documents/plate/revisions/diff") return json(route, DIFF);
    if (path === "/projects/proj_1/jobs") return json(route, { items: JOBS, next_cursor: null });
    if (path === "/projects/proj_1/jobs/job_done") return json(route, JOBS[0]);
    if (path === "/projects/proj_1/jobs/job_done/events") return json(route, { items: EVENTS, next_cursor: null });
    if (path === "/projects/proj_1/audit") return json(route, { items: AUDIT, next_cursor: null });
    if (path === "/projects/proj_1/requests") return json(route, { items: REQUESTS, next_cursor: null });
    if (path === "/projects/proj_1/requests/req_1") return json(route, REQUESTS[0]);
    if (path === "/projects/proj_1/drawings") return json(route, { items: [], next_cursor: null, retention_days: null });
    if (path.endsWith("/requests")) return json(route, { items: [], next_cursor: null });
    return json(route, apiError("NOT_FOUND", "Not found."), 404);
  });
}

const SCREENS = [
  { name: "dashboard", url: "/dashboard", ready: (p: Page) => p.getByRole("region", { name: "Recent jobs" }).getByRole("link", { name: "Create a mounting plate 120 × 80 × 10 mm" }) },
  { name: "projects", url: "/projects", ready: (p: Page) => p.getByRole("link", { name: "Plates" }).first() },
  { name: "project", url: "/projects/proj_1", ready: (p: Page) => p.getByRole("table", { name: "Documents" }) },
  { name: "document", url: "/projects/proj_1/documents/plate", ready: (p: Page) => p.getByTestId("diff") },
  { name: "jobs", url: "/projects/proj_1/jobs", ready: (p: Page) => p.getByRole("table", { name: "Jobs" }) },
  { name: "job", url: "/projects/proj_1/jobs/job_done", ready: (p: Page) => p.getByTestId("job-log").getByText("Completed") },
  { name: "audit", url: "/projects/proj_1/audit", ready: (p: Page) => p.getByRole("table", { name: "Audit events" }) },
  { name: "settings", url: "/settings", ready: (p: Page) => p.getByRole("tab", { name: "Appearance" }) },
] as const;

for (const theme of ["light", "dark"] as const) {
  for (const s of SCREENS) {
    test(`${s.name} ${theme}: axe and baseline`, async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem("cadstudio.theme", t), theme);
      await mockScreens(page);
      await page.setViewportSize({ width: 1280, height: 800 });
      // The duration of a waiting job grows with every real minute (F18-JOBS-PICTURE): only this picture gets a fixed clock.
      if (s.name === "jobs") await page.clock.setFixedTime(new Date("2026-12-10T09:52:01Z"));
      await page.goto(s.url);
      await expect(s.ready(page)).toBeVisible();
      await fontsReady(page);
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
      await expect(page).toHaveScreenshot(`${s.name}-${theme}-1280.png`, { fullPage: false });
    });
  }
}

test("settings tabs: axe in light and dark", async ({ page }) => {
  for (const theme of ["light", "dark"]) {
    await page.addInitScript((t) => localStorage.setItem("cadstudio.theme", t), theme);
    await mockScreens(page);
    await page.goto("/settings");
    for (const tab of ["CAD systems", "Model", "Diagnostics", "Organization"]) {
      await page.getByRole("tab", { name: tab }).click();
      if (tab === "CAD systems") {
        await page.getByRole("button", { name: "Check capabilities of mock" }).click();
        await expect(page.getByTestId("caps-mock")).toBeVisible();
      }
      if (tab === "Diagnostics") await expect(page.getByRole("table", { name: "Environment checks" })).toBeVisible();
      if (tab === "Organization") await expect(page.getByRole("table", { name: "Members" })).toBeVisible();
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      expect(result.violations.map((v) => `${theme}/${tab} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
    }
  }
});

test("layout holds at 1024 and 390 px, with a baseline of the narrow document page", async ({ page }) => {
  await mockScreens(page);
  for (const width of [1024, 390]) {
    await page.setViewportSize({ width, height: 900 });
    for (const s of SCREENS) {
      await page.goto(s.url);
      await expect(s.ready(page)).toBeVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      expect(overflow, `${s.name} overflows horizontally at ${width}`).toBe(false);
    }
  }
  await page.goto("/projects/proj_1/documents/plate");
  await expect(page.getByTestId("diff")).toBeVisible();
  await fontsReady(page);
  await expect(page).toHaveScreenshot("document-light-390.png");
});

test("errors and empty states read plainly", async ({ page }) => {
  await mockScreens(page);
  await page.route(/\/api\/v1\/projects\/proj_1\/jobs\?/, (route) => json(route, { items: [], next_cursor: null }));
  await page.route(/\/api\/v1\/projects\/proj_1\/audit\?/, (route) => json(route, apiError("PERMISSION_DENIED", "Your role does not allow this action."), 403));
  await page.goto("/projects/proj_1/jobs");
  await expect(page.getByTestId("empty")).toContainText("No jobs yet. A job starts when you send a request in a chat.");
  await page.goto("/projects/proj_1/audit");
  await expect(page.getByRole("alert")).toContainText("Your role does not allow this action. Ask an organization admin for access.");
});

for (const name of ["jobs", "job", "project"] as const) {
  test(`${name} at 390 px: axe and baseline`, async ({ page }) => {
    const s = SCREENS.find((x) => x.name === name)!;
    await mockScreens(page);
    await page.setViewportSize({ width: 390, height: 900 });
    if (name === "jobs") await page.clock.setFixedTime(new Date("2026-12-10T09:52:01Z"));
    await page.goto(s.url);
    await expect(s.ready(page)).toBeVisible();
    await fontsReady(page);
    const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
    await expect(page).toHaveScreenshot(`${name}-light-390.png`);
  });
}
