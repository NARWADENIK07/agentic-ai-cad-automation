import AxeBuilder from "@axe-core/playwright";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";
import { fcstd } from "./fcstd";
import { fontsReady } from "./support";

// F59 session 4 (D-101) on the real API (tests/e2e/web_backend.py): drawings, knowledge, workflows and batches in plain words.
// `toBeVisible` on purpose, because `toContainText` also finds folded text. No picture is taken here.
test.use({ reducedMotion: "reduce" });

const PASSWORD = "correct horse battery";
const DEFINITION = JSON.parse(readFileSync(new URL("./fixtures/plate.workflow.json", import.meta.url), "utf8"));
const FIXTURES = resolve(import.meta.dirname, "../../../tests/fixtures");
const FIELDS = { title: "Mounting plate", drawing_number: "SAMPLE-001", revision: "A", legal_owner: "Sample organization", creator: "Sample user", document_type: "Part drawing", date_of_issue: "2026-12-23" };
const VIEWS = ["front", "top", "left", "isometric"].map((d) => ({ id: d, kind: d === "isometric" ? "isometric" : "orthographic", direction: d, show_hidden: false }));
const DRAWING_LINE = "Geometric checks only. This does not certify the drawing or the design.";
const DESIGN_LINE = "Geometric checks only. This does not certify the design.";
const CANNOT_RUN = "Your role can look at workflows but not run them. Ask an engineer or an admin.";
const WIDTHS = [1280, 390];
let n = 0;

type Headers = Record<string, string>;
type Role = "owner" | "engineer" | "reviewer" | "viewer";
interface World { project: string; base: string; workflow: string; people: Record<Role, { email: string; headers: Headers }> }
let world: World;

async function account(request: APIRequestContext, name: string) {
  const email = `${name}${Date.now()}${test.info().parallelIndex}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: name } });
  const login = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  return { email, headers: { Authorization: `Bearer ${login.access_token}` } };
}
async function draw(request: APIRequestContext, part: string) {
  const { base, people: { owner: { headers } } } = world;
  const made = await request.post(`${base}/documents/${part}/drawing-sheets`, { headers, data: { standard: "ISO", projection: "first_angle", sheet: "A3", views: VIEWS, title_block: FIELDS, notes: ["Remove burrs."] } });
  expect(made.status(), await made.text()).toBe(202);
  const { job_id } = await made.json();
  await expect.poll(async () => (await (await request.get(`${base}/jobs/${job_id}`, { headers })).json()).status, { timeout: 20_000 }).toBe("completed");
}

test.beforeAll(async ({ playwright }) => {
  const request = await playwright.request.newContext({ baseURL: "http://127.0.0.1:4173" });
  const people = { owner: await account(request, "owner"), engineer: await account(request, "engineer"), reviewer: await account(request, "reviewer"), viewer: await account(request, "viewer") };
  const headers = people.owner.headers;
  for (const role of ["engineer", "reviewer", "viewer"] as const) expect((await request.post("/api/v1/organization/members", { data: { email: people[role].email, role }, headers })).status()).toBe(201);
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Words" }, headers })).json()).id as string;
  const base = `/api/v1/projects/${project}`;
  const made = await request.post(`${base}/workflows`, { data: { definition: DEFINITION }, headers });
  expect(made.status(), await made.text()).toBe(201);
  world = { project, base, workflow: (await made.json()).id as string, people };
  for (const part of ["plate", "perforated"]) {
    const out = await request.post(`${base}/documents/${part}/import`, { data: fcstd(), headers: { ...headers, "Content-Type": "application/octet-stream" } });
    expect(out.status(), await out.text()).toBe(201);
    await draw(request, part);
  }
  await request.dispose();
});

async function open(page: Page, path: string, width = 1280, role: Role = "owner", project = world.project) {
  await page.setViewportSize({ width, height: 900 });
  const login = await (await page.request.post("/api/v1/auth/login", { data: { email: world.people[role].email, password: PASSWORD } })).json();
  await page.addInitScript((token) => { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("cadstudio.refresh", token); sessionStorage.setItem("seeded", "1"); } }, login.refresh_token as string);
  await page.goto(`/projects/${project}${path}`);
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
async function sound(page: Page, label: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `${label}: page wider than the window`).toBeLessThanOrEqual(0);
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(violations.map((v) => `${v.id} ${v.nodes[0]?.html.slice(0, 80)}`), label).toEqual([]);
}
const post = (request: APIRequestContext, role: Role, path: string, data: object) => request.post(`${world.base}${path}`, { headers: world.people[role].headers, data });
const approval = (page: Page) => page.getByRole("region", { name: "Approval" });

// ---- the editor: the frames lie exactly over the picture (passes before and after) ----
for (const width of [1280, 1024, 390]) {
  test(`editor: all four frames lie on their views, as the server placed them, at ${width} px`, async ({ page, request }) => {
    const sheet = await (await request.get(`${world.base}/documents/plate_drw/sheet`, { headers: world.people.owner.headers })).json();
    await open(page, "/documents/plate_drw/drawing/edit", width);
    const picture = page.locator(".sheet-frames img");
    await expect(picture).toBeVisible();
    await expect(page.locator(".sheet-frame")).toHaveCount(4);
    await expect.poll(() => picture.evaluate((el) => (el as HTMLImageElement).naturalWidth)).toBeGreaterThan(100);
    const paper = (await picture.boundingBox())!;
    const [w, h] = [420, 297]; // A3, mm
    expect(Math.abs(paper.height - (paper.width * h) / w), "the picture keeps the shape of the sheet").toBeLessThan(1.5);
    for (const [i, { id }] of (sheet.requested_views as { id: string }[]).entries()) {
      const [cx, cy] = sheet.layout[id] as [number, number];
      const [vw, vh] = sheet.layout_frames[id].size_mm as [number, number];
      const box = (await page.locator(".sheet-frame").filter({ hasText: new RegExp(`^${i + 1}$`) }).boundingBox())!;
      const want = { x: paper.x + ((cx - vw / 2) / w) * paper.width, y: paper.y + ((h - cy - vh / 2) / h) * paper.height, width: (vw / w) * paper.width, height: (vh / h) * paper.height };
      for (const side of ["x", "y", "width", "height"] as const) expect(Math.abs(box[side] - want[side]), `${id} ${side}: ${box[side]} instead of ${want[side]}`).toBeLessThanOrEqual(1);
    }
  });
}

// ---- drawings ----
for (const width of WIDTHS) {
  test(`drawing: what failed, what is missing and "does not certify" are in reach without a click at ${width} px`, async ({ page }) => {
    // The stub's drawings pass every check, so one result is changed on the way to the page.
    await page.route("**/documents/perforated_drw/sheet*", async (route) => {
      const answer = await route.fetch();
      const body = await answer.json();
      const bad = body.validation.checks.find((c: { id: string }) => c.id === "dimension_value_overall_x");
      Object.assign(bad, { status: "fail", expected: 120, measured: 121, unit: "mm" });
      body.validation.status = "fail";
      await route.fulfill({ response: answer, json: body });
    });
    await open(page, "/documents/perforated_drw", width);
    const failed = page.getByRole("table", { name: "Checks to look at" });
    for (const text of ["Overall size X: value", "Fail", "120 mm", "121 mm"]) await reachable(failed.getByText(text, { exact: true }));
    await expect(page.getByRole("table", { name: "Passed checks" })).not.toBeVisible();
    await reachable(page.getByText(/^Show passed checks \(\d+\)$/));
    await reachable(page.getByRole("list", { name: "Warnings" }).getByText("Holes without dimensions", { exact: true }));
    await expect(page.getByText(/DRAWING_OMITS_HOLES/)).not.toBeVisible();
    await reachable(page.getByRole("list", { name: "Not dimensioned" }).getByText(/Hole 32/));
    await reachable(page.getByRole("region", { name: "Checks", exact: true }).getByText(DRAWING_LINE, { exact: true }));
    await sound(page, `drawing ${width}`);
  });
  test(`drawing export: the server's own words about every format, the buttons and "does not certify" at ${width} px`, async ({ page }) => {
    await open(page, "/documents/perforated_drw", width);
    const lost = new Set<string>();
    for (const format of ["PDF", "SVG", "DXF", "FCStd"]) {
      await reachable(page.getByRole("button", { name: `Export ${format}` }));
      const answered = page.waitForResponse((r) => r.url().endsWith("/documents/perforated_drw/export"));
      await page.getByRole("button", { name: `Export ${format}` }).click();
      const said = await (await answered).json();
      const result = page.getByTestId("export-result");
      await reachable(result.getByRole("button", { name: `Download ${format}` }));
      await reachable(result.getByText(said.limits.summary, { exact: true }));
      if (said.limits.loses.length) await reachable(result.getByText(`This format does not contain: ${said.limits.loses.join(", ")}.`, { exact: true }));
      for (const w of said.warnings) { lost.add(w.code); await reachable(result.getByText((w.message as string).split(" Ids: ")[0]!, { exact: true })); }
      await reachable(result.getByText(DRAWING_LINE, { exact: true }));
    }
    expect([...lost], "the server did say what is missing").toEqual(expect.arrayContaining(["DXF_OMITS_TITLE_BLOCK", "FCSTD_PAGE_NOT_READABLE"]));
    await sound(page, `export ${width}`);
  });
}

// ---- the two `.sheet` rules ----
test("the drawing page keeps its 16 px between parts, the drawing values card has its own 8 px", async ({ page }) => {
  await open(page, "/documents/plate_drw");
  await expect(page.getByRole("img", { name: /^Drawing / })).toBeVisible();
  expect(await page.getByTestId("check-summary").evaluate((el) => getComputedStyle(el.closest(".sheet")!).rowGap)).toBe("16px");
  await page.goto("/");
  await page.getByTestId("drawing-file").setInputFiles(resolve(FIXTURES, "drawing_intake/flagship_plate.pdf"));
  await expect(page.getByTestId("attached")).toHaveAttribute("data-state", "ready", { timeout: 30_000 });
  await page.getByRole("button", { name: "Send" }).click();
  const card = page.getByRole("group", { name: "Values from the drawing" });
  await expect(card.getByRole("img", { name: /^Drawing / })).toBeVisible();
  expect(await card.locator(".sheet__frame").first().evaluate((el) => getComputedStyle(el.parentElement!).rowGap)).toBe("8px");
});

// ---- a blank field and the approval (D-101, points 1 and 2) ----
test("the server itself marks an absent value as assumed and then asks for approval", async ({ request }) => {
  const path = `/workflows/${world.workflow}/dry-run`;
  const some = await (await post(request, "engineer", path, { values: { plate_length: 120 } })).json();
  const by = Object.fromEntries((some.plan.parameters as { id: string; source: string; confirmed: boolean }[]).map((p) => [p.id, p]));
  expect(by.plate_length).toMatchObject({ source: "user", confirmed: true });
  expect(by.plate_width).toMatchObject({ source: "default", confirmed: false, value: 80, unit: "mm" });
  expect(some.policy.approval_required).toBe(true);
  expect(some.policy.reasons).toContain("Assumption: Plate width (plate_width) is an assumed default."); // the reason, because this server asks for every run
  const all = await (await post(request, "engineer", path, { values: { plate_length: 120, plate_width: 80, plate_thickness: 10, hole_diameter: 8, edge_offset: 10 } })).json();
  expect(all.plan.assumptions).toEqual([]);
  expect((all.policy.reasons as string[]).filter((r) => r.startsWith("Assumption"))).toEqual([]);
});
for (const width of WIDTHS) {
  test(`a blank field reaches the server as blank, comes back as "Assumed" and is ticked before the run, at ${width} px`, async ({ page }) => {
    await open(page, `/workflows/${world.workflow}`, width);
    await page.getByLabel(/Plate length/).fill("120");
    const checked = page.waitForResponse((r) => r.url().endsWith("/dry-run"));
    await page.getByRole("button", { name: "Check plan" }).click();
    const response = await checked;
    expect(response.request().postDataJSON().values).toEqual({ plate_length: 120 });
    const sources = ((await response.json()).plan.parameters as { id: string; source: string }[]).filter((p) => p.source === "default").map((p) => p.id);
    expect(sources).toEqual(["plate_width", "plate_thickness", "hole_diameter", "edge_offset"]);
    const plan = page.getByRole("region", { name: "Plan check" });
    await reachable(plan.getByRole("listitem").filter({ hasText: "Plate width" }).getByText("Assumed", { exact: true }));
    await sound(page, `workflow page ${width}`);

    const started = page.waitForRequest((r) => r.url().endsWith("/runs"));
    await page.getByRole("button", { name: "Run", exact: true }).click();
    expect((await started).postDataJSON().values).toEqual({ plate_length: 120 });
    const box = approval(page);
    for (const [name, value] of [["Plate length", "120.00 mm"], ["Plate width", "80.00 mm"], ["Plate thickness", "10.00 mm"], ["Hole diameter", "8.00 mm"], ["Hole edge offset", "10.00 mm"]] as const) {
      const row = box.getByRole("list", { name: "Values" }).getByRole("listitem").filter({ hasText: name });
      await reachable(row.getByText(value, { exact: true }));
      await expect(row.getByText("Assumed", { exact: true })).toHaveCount(name === "Plate length" ? 0 : 1);
    }
    await reachable(box.getByText(/Sketch a 120 × 80 mm rectangle/));
    await reachable(box.getByText("Values that were not turned into parameters keep the numbers of the original run."));
    await sound(page, `approval ${width}`);
    const approve = box.getByRole("button", { name: "Approve and run" });
    const ticks = box.getByRole("checkbox");
    await expect(ticks).toHaveCount(4);
    for (let i = 0; i < 4; i++) {
      await expect(approve).toBeDisabled();
      await ticks.nth(i).focus();
      await page.keyboard.press("Space"); // by keyboard
      await expect(ticks.nth(i)).toBeChecked();
    }
    await expect(approve).toBeEnabled();
    await approve.click();
    await expect(page.getByTestId("run-status")).toHaveText("Completed");
    await reachable(page.getByText(DESIGN_LINE, { exact: true }));
  });
}

// ---- roles (D-101, point 4) ----
for (const role of ["viewer", "reviewer"] as const) {
  test(`${role}: nothing that runs a workflow is shown, and a sentence says why`, async ({ page }) => {
    await open(page, `/workflows/${world.workflow}`, 390, role);
    await expect(page.getByRole("button", { name: "Export workflow" })).toBeVisible();
    await reachable(page.getByText(CANNOT_RUN, { exact: true }));
    for (const name of ["Check plan", "Run", "Run as a batch"]) {
      await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0);
      await expect(page.getByRole("link", { name, exact: true })).toHaveCount(0);
    }
  });
  test(`${role}: the server refuses to check, run or batch a workflow`, async ({ request }) => {
    const jobs = async () => ((await (await request.get(`${world.base}/batches`, { headers: world.people.owner.headers })).json()).items as unknown[]).length;
    const before = await jobs();
    for (const [path, data] of [[`/workflows/${world.workflow}/dry-run`, { values: {} }], [`/workflows/${world.workflow}/runs`, { values: {} }], ["/batches", { workflow_id: world.workflow, items: [{ values: {} }] }]] as const) {
      const refused = await post(request, role, path, data);
      expect(refused.status(), path).toBe(403);
      expect((await refused.json()).error.code, path).toBe("PERMISSION_DENIED");
    }
    expect(await jobs()).toBe(before);
  });
}
test("engineer: the server accepts what it refuses to a viewer", async ({ request }) => {
  expect((await post(request, "engineer", `/workflows/${world.workflow}/dry-run`, { values: {} })).status()).toBe(200);
});

// ---- batches and knowledge ----
for (const width of WIDTHS) {
  test(`batch: names, values with units, why an item failed and "does not certify" in reach at ${width} px`, async ({ page, request }) => {
    // The stub always measures 120 x 80 x 10, so the second item fails its validation.
    const made = await (await post(request, "owner", "/batches", { workflow_id: world.workflow, document_prefix: `plate_${width}`, items: [{ values: { plate_length: 120 } }, { values: { plate_length: 130 } }] })).json();
    await open(page, `/batches/${made.id}`, width);
    await page.getByRole("button", { name: "Confirm batch" }).click();
    await page.getByLabel("Number of items").fill("2");
    await page.getByRole("button", { name: "Confirm and run" }).click();
    await expect(page.getByTestId("batch-status")).toHaveText("Completed with errors", { timeout: 30_000 });
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Mounting plate");
    const row = page.getByRole("table", { name: "Batch items" }).getByRole("row").nth(2);
    await reachable(row.getByText("Failed", { exact: true }));
    await reachable(row.getByText(/did not match the plan/));
    await reachable(row.getByText(/Plate length 130\.00 mm/));
    await reachable(page.getByText(DESIGN_LINE, { exact: true }));
    await sound(page, `batch ${width}`);
  });
  test(`knowledge: every limit of a rule pack in reach without a click at ${width} px`, async ({ page, request }) => {
    const headers = world.people.owner.headers;
    const project = (await (await request.post("/api/v1/projects", { data: { name: "Rules" }, headers })).json()).id as string;
    const pack = readFileSync(resolve(FIXTURES, "rule_packs/test_values.yaml"));
    const added = await request.post(`/api/v1/projects/${project}/rule-packs`, { data: pack, headers: { ...headers, "Content-Type": "application/octet-stream" } });
    expect(added.status(), await added.text()).toBe(201);
    await open(page, "/knowledge", width, "owner", project);
    const limits = page.getByText(/ · (saves nothing|warns) when missed/);
    await expect(limits).toHaveCount(6);
    for (const limit of await limits.all()) await reachable(limit);
    await sound(page, `knowledge ${width}`);
  });
}
