import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import { apiError, fontsReady, mockApi } from "./support";

// F59 session 3 in a real browser: from a job to its conversation, and what can be seen and used without a click at every width.
// `toBeVisible` on purpose, because `toContainText` also finds folded text.
test.use({ reducedMotion: "reduce" });

const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const list = (items: unknown[]) => ({ items, next_cursor: null });
const WHEN = "2026-12-10T09:30:00+00:00";
const TEXT = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes";
const STRANGER = `usr_2c9d4e1f${"0".repeat(24)}`;
const LEFT = "FreeCAD could not be closed. It may still be running in the background.";
const ERROR = { code: "EXECUTION_FAILED", message: "The pad could not be built.", retryable: false };
const rev = (n: number, extra: object = {}) => ({ id: `rev_${n}`, number: n, parent_revision_id: null, sha256: "a".repeat(64), size_bytes: 2048 * n, kind: n === 1 ? "initial" : "promote", adapter_id: "mock", operation_ids: [`op_${n}`], validation_status: "pass", actor: "usr_test", created_at: WHEN, ...extra });
const job = (id: string, extra: object = {}) => ({ id, request_id: "req_1", kind: "agent_request", status: "completed", cancel_requested: false, result: null, error: null, created_at: WHEN, updated_at: WHEN, started_at: WHEN, finished_at: "2026-12-10T09:30:04+00:00", ...extra });
const JOBS = [job("job_done"), job("job_wait", { status: "approval_required", finished_at: null }), job("job_failed", { status: "failed", error: ERROR }), job("job_left", { status: "cancelled" })];
const EVENTS: Record<string, object[]> = {
  job_failed: [{ job_id: "job_failed", sequence: 1, type: "failed", timestamp: WHEN, payload: { error: ERROR } }],
  job_left: [{ job_id: "job_left", sequence: 1, type: "cancelled", timestamp: WHEN, payload: { process_left: true, process_id: 4711, message: LEFT } }],
};
const REQUEST = { id: "req_1", conversation_id: "conv_1", title: TEXT, text: TEXT, created_at: WHEN };
const DOC = { id: "doc_1", name: "plate", document_type: "part", source_document: null, adapter_id: "mock", head_revision_id: "rev_3", revision_count: 3, created_at: WHEN };
const side = (measured: number, status: string) => ({ expected: 120, measured, status });
const DIFF = {
  document: "plate", from: rev(2), to: rev(3), parameters: "not_recorded",
  metadata: { size_bytes: { from: 4096, to: 6144 }, validation_status: { from: "pass", to: "warn" }, operations_added: ["op_3"], operations_removed: [] },
  checks: [{ id: "exp_bbox_x", unit: "mm", changed: true, from: side(120, "pass"), to: side(121, "fail") }],
};
const AUDIT = [{ id: "aud_1", timestamp: WHEN, kind: "a_later.event", actor: STRANGER, request_id: null, data: { document: "plate", something_new: "blue", one: 1, two: 2, three: 3 } }];

async function open(page: Page, url: string, width = 1280, role = "owner") {
  await page.setViewportSize({ width, height: 900 });
  await mockApi(page, { signedIn: true });
  await page.route(/\/api\/v1\/(projects|organization)/, (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    const project = (id: string, name: string) => ({ id, name, description: "", created_at: WHEN, role, organization_id: "org_test" });
    const P = "/projects/proj_1";
    const D = `${P}/documents/plate`;
    const answers: Record<string, unknown> = {
      "/organization": { id: "org_test", name: "Org", role, roles: [], members: [{ user_id: "usr_test", email: "ada@example.com", display_name: "Ada", role, joined_at: WHEN }] },
      "/projects": list([project("proj_1", "Plates"), project("proj_2", "Brackets")]),
      [P]: project("proj_1", "Plates"), "/projects/proj_2": project("proj_2", "Brackets"),
      [`${P}/documents`]: list([DOC]), [D]: DOC, [`${D}/revisions`]: list([rev(1), rev(2, { change_request_id: "chg_1" }), rev(3, { validation_status: "warn" })]), [`${D}/revisions/diff`]: DIFF,
      [`${D}/inspect`]: { document: "plate", provenance: { feature_history: "none" }, recognized: { features: [], unrecognized: { face_count: 2, by_surface: { Cone: 2 } } } },
      [`${P}/drawings`]: { ...list([]), retention_days: null }, [`${P}/requests`]: list([REQUEST]), "/projects/proj_2/requests": list([]),
      [`${P}/requests/req_1`]: { ...REQUEST, status: "x", awaiting: null, questions: [], approval: null, plan: null, report: null, error: null, job_id: "job_done", job_status: "completed" },
      [`${P}/jobs`]: list(JOBS), [`${P}/audit`]: list(AUDIT),
      ...Object.fromEntries(JOBS.flatMap((j) => [[`${P}/jobs/${j.id}`, j], [`${P}/jobs/${j.id}/events`, list(EVENTS[j.id] ?? [])]])),
    };
    return path in answers ? json(route, answers[path]) : json(route, apiError("NOT_FOUND", "Not found."), 404);
  });
  await page.goto(url);
  await fontsReady(page);
}

/** Visible, wholly inside the window from left to right, and not cut off by a box that scrolls or hides. */
async function reachable(what: Locator) {
  await expect(what).toBeVisible();
  const problem = await what.evaluate((el) => {
    const r = el.getBoundingClientRect();
    if (r.left < 0 || r.right > window.innerWidth) return `outside the window: ${r.left} to ${r.right} of ${window.innerWidth}`;
    for (let box = el.parentElement; box && box !== document.body; box = box.parentElement) {
      const b = box.getBoundingClientRect();
      if (getComputedStyle(box).overflowX !== "visible" && (r.left < b.left - 1 || r.right > b.right + 1)) return `cut off by ${box.className || box.tagName}`;
    }
    return "";
  });
  expect(problem, String(what)).toBe("");
}

test("a job leads to its conversation, also when another project is the current one", async ({ page }) => {
  await page.addInitScript(() => { if (!localStorage.getItem("cadstudio.project")) localStorage.setItem("cadstudio.project", "proj_2"); });
  await open(page, "/projects/proj_1/jobs");
  await page.getByRole("link", { name: /^Open conversation/ }).first().click();
  await expect(page).toHaveURL(/\/c\/conv_1$/);
  await expect(page.getByRole("log").getByText(TEXT)).toBeVisible();
  await expect(page.getByTestId("composer-project")).toHaveText("Project: Plates");
});

for (const width of [1280, 1024, 390]) {
  test(`every action and every limit of a document is in reach without a click at ${width} px`, async ({ page }) => {
    await open(page, "/projects/proj_1/documents/plate", width);
    const now = page.getByRole("region", { name: "Current revision" });
    for (const what of [
      now.getByText("Warning"), now.getByText("Geometric checks only. This does not certify the design."), now.getByRole("button", { name: "Download the current revision" }),
      page.getByTestId("geometry-only").getByText("Geometry only"), page.getByText("2 faces were not recognized (Cone 2)."),
      ...["STEP", "IGES", "STL"].map((f) => page.getByRole("button", { name: `Export as ${f}` })),
      ...["Download r0001", "Roll back to r0001", "Impact report of r0002"].map((name) => page.getByRole("button", { name })),
      page.getByRole("table", { name: "Check differences" }).getByText("121 mm"), page.getByRole("table", { name: "Check differences" }).getByText("Fail"),
    ]) await reachable(what);
  });
  test(`import, open chat, the state of a job and the way to its conversation are in reach at ${width} px`, async ({ page }) => {
    await open(page, "/projects/proj_1", width);
    await reachable(page.getByRole("button", { name: "Import document" }));
    await page.goto("/projects/proj_1/jobs");
    const row = page.getByRole("row", { name: /Waiting for approval/ });
    await reachable(row.getByRole("link", { name: TEXT, exact: true }));
    await reachable(row.getByRole("link", { name: /^Open conversation/ }));
    await reachable(row.getByRole("button", { name: /^Cancel job/ }));
    await reachable(page.getByRole("row").getByText("Failed"));
  });
  test(`why a job failed and that FreeCAD may still run are in reach at ${width} px`, async ({ page }) => {
    await open(page, "/projects/proj_1/jobs/job_failed", width);
    await reachable(page.getByRole("alert").getByText(ERROR.message));
    await page.goto("/projects/proj_1/jobs/job_left");
    await reachable(page.getByRole("alert").getByText(`${LEFT} (process 4711)`));
  });
  test(`an unknown event, all its values and an unknown person are in reach at ${width} px`, async ({ page }) => {
    await open(page, "/projects/proj_1/audit", width);
    const table = page.getByRole("table", { name: "Audit events" });
    for (const text of ["Other: a_later.event", "Unknown person (usr_2c9d4e1f…)", "blue", "3"]) await reachable(table.getByText(text, { exact: true }));
    await expect(table.getByText(STRANGER)).toBeHidden();
  });
}

// Passes before and after the work of session 3, so that hiding one of them on purpose is noticed.
test("stays visible at 390 px: roll back and export", async ({ page }) => {
  await open(page, "/projects/proj_1/documents/plate", 390);
  await expect(page.getByRole("button", { name: "Roll back to r0001" })).toBeVisible();
  for (const format of ["STEP", "IGES", "STL"]) await expect(page.getByRole("button", { name: `Export as ${format}` })).toBeVisible();
});

test("by keyboard: roll back, export and the details can be reached with Tab and used with Enter", async ({ page }) => {
  await open(page, "/projects/proj_1/documents/plate", 390);
  await expect(page.getByRole("button", { name: "Roll back to r0001" })).toBeVisible();
  const reached: string[] = [];
  for (let i = 0; i < 80 && !reached.includes("Roll back to r0001"); i++) {
    await page.keyboard.press("Tab");
    reached.push(await page.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? document.activeElement?.textContent ?? ""));
  }
  const order = ["Download the current revision", "Export as STEP", "Impact report of r0002", "Roll back to r0001"].map((name) => reached.indexOf(name));
  expect(order.every((at, i) => at >= 0 && (i === 0 || at > order[i - 1]!)), reached.join(" | ")).toBe(true);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog", { name: "Roll back to r0001" })).toBeVisible();
  await page.keyboard.press("Escape");
  const ids = page.getByText(new RegExp(`r0001.*${"a".repeat(64)}`));
  await expect(ids).toBeHidden();
  await page.locator("summary", { hasText: "Show details" }).first().focus();
  await page.keyboard.press("Enter");
  await expect(ids).toBeVisible();
});

test("a viewer is offered nothing that the role forbids, but can download and read", async ({ page }) => {
  await open(page, "/projects/proj_1/documents/plate", 1280, "viewer");
  await expect(page.getByRole("button", { name: "Download the current revision" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Roll back/ })).toHaveCount(0);
  await page.goto("/projects/proj_1");
  await expect(page.getByText("Simulated CAD")).toBeVisible();
  await expect(page.getByRole("button", { name: "Import document" })).toHaveCount(0);
  await page.goto("/projects/proj_1/jobs");
  await expect(page.getByRole("link", { name: /^Open conversation/ }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^Cancel job/ })).toHaveCount(0);
});
