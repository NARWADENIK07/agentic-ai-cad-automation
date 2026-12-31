import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page, type APIRequestContext } from "@playwright/test";
import { fcstd } from "./fcstd";
import { fontsReady } from "./support";

// F59 session 4: pictures the owner approved on 2026-12-31, on the real API (tests/e2e/web_backend.py) with the simulated CAD.
// What must stay readable is tested in session4-words.spec.ts; this file only keeps the look.
test.use({ reducedMotion: "reduce", timezoneId: "UTC", locale: "en-US" });
const FIXTURES = resolve(import.meta.dirname, "../../../tests/fixtures");
const DEFINITION = JSON.parse(readFileSync(new URL("./fixtures/plate.workflow.json", import.meta.url), "utf8"));
const PACK = readFileSync(resolve(FIXTURES, "rule_packs/test_values.yaml"));
const WHEN = "2026-12-23T10:00:00+00:00";
const PASSWORD = "correct horse battery";
const LOOKS = [["light", 1280], ["dark", 1280], ["light", 390]] as const;
let n = 0;
async function world(request: APIRequestContext) {
  const email = `pic${Date.now()}${test.info().parallelIndex}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: "Ada" } });
  const login = async () => (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  const headers = { Authorization: `Bearer ${(await login()).access_token}` };
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Plates" }, headers })).json()).id as string;
  const base = `/api/v1/projects/${project}`;
  return { login, headers, project, base };
}
type W = Awaited<ReturnType<typeof world>>;
async function open(page: Page, w: W, theme: string, width: number, path: string) {
  await page.setViewportSize({ width, height: 4000 });
  const { refresh_token } = await w.login();
  await page.addInitScript(([t, m]) => { if (!sessionStorage.getItem("s")) { localStorage.setItem("cadstudio.refresh", t!); localStorage.setItem("cadstudio.theme", m!); sessionStorage.setItem("s", "1"); } }, [refresh_token, theme]);
  // Times differ in every run, so the pictures show a fixed one.
  await page.route(/\/api\/v1\/projects\/[^/]+\/(knowledge|batches)/, async (r) => { const a = await r.fetch(); const text = (await a.text()).replace(/"created_at":"[^"]+"/g, `"created_at":"${WHEN}"`); await r.fulfill({ response: a, body: text }); });
  await page.goto(`/projects/${w.project}${path}`);
  await fontsReady(page);
}
const shoot = (page: Page, name: string, theme: string, width: number) => expect(page.locator(".page")).toHaveScreenshot(`${name}-${theme}-${width}.png`);
const workflow = async (request: APIRequestContext, w: W) => (await (await request.post(w.base + "/workflows", { data: { definition: DEFINITION }, headers: w.headers })).json()).id as string;
for (const [theme, width] of LOOKS) {
  test(`knowledge ${theme} ${width}`, async ({ page, request }) => {
    const w = await world(request);
    const raw = { ...w.headers, "Content-Type": "application/octet-stream" };
    expect((await request.post(w.base + "/knowledge?filename=shop_rules.md", { data: readFileSync(resolve(FIXTURES, "knowledge/shop_rules.md")), headers: raw })).status()).toBe(201);
    expect((await request.post(w.base + "/rule-packs", { data: PACK, headers: raw })).status()).toBe(201);
    await open(page, w, theme, width, "/knowledge");
    await expect(page.getByText("Ready", { exact: true })).toBeVisible({ timeout: 20000 });
    await shoot(page, "knowledge", theme, width);
  });
  test(`workflow and run ${theme} ${width}`, async ({ page, request }) => {
    const w = await world(request);
    const id = await workflow(request, w);
    await open(page, w, theme, width, "/workflows/" + id);
    await page.getByLabel(/Plate length/).fill("120");
    await page.getByLabel(/New document name/).fill("plate_copy");
    await page.getByRole("button", { name: "Check plan" }).click();
    await expect(page.getByRole("region", { name: "Plan check" })).toBeVisible();
    await page.mouse.move(0, 0);
    await shoot(page, "workflow", theme, width);
    await page.getByRole("button", { name: "Run", exact: true }).click();
    await expect(page.getByRole("region", { name: "Approval" })).toBeVisible();
    await page.getByRole("checkbox").first().check();
    await page.mouse.move(0, 0);
    await shoot(page, "run-approval", theme, width);
  });
  test(`batch ${theme} ${width}`, async ({ page, request }) => {
    const w = await world(request);
    const id = await workflow(request, w);
    const b = await (await request.post(w.base + "/batches", { headers: w.headers, data: { workflow_id: id, items: [{ values: { plate_length: 120 } }, { values: { plate_length: 130 } }] } })).json();
    expect((await request.post(`${w.base}/batches/${b.id}/confirm`, { headers: w.headers, data: { batch_hash: b.batch_hash, confirm_item_count: 2 } })).ok()).toBe(true);
    await open(page, w, theme, width, "/batches/" + b.id);
    await expect(page.getByTestId("batch-status")).toHaveText("Completed with errors", { timeout: 20000 });
    await shoot(page, "batch", theme, width);
  });
}
for (const width of [1280, 390]) test(`drawing checks ${width}`, async ({ page, request }) => {
  const w = await world(request);
  expect((await request.post(w.base + "/documents/plate/import", { data: fcstd(), headers: { ...w.headers, "Content-Type": "application/octet-stream" } })).status()).toBe(201);
  const views = ["front", "top", "left", "isometric"].map((d) => ({ id: d, kind: d === "isometric" ? "isometric" : "orthographic", direction: d, show_hidden: false }));
  const job = await (await request.post(w.base + "/documents/plate/drawing-sheets", { headers: w.headers, data: { standard: "ISO", projection: "first_angle", sheet: "A3", views, title_block: { title: "Mounting plate", drawing_number: "SAMPLE-001", revision: "A", legal_owner: "Sample organization", creator: "Sample user", document_type: "Part drawing", date_of_issue: "2026-12-23" }, notes: [] } })).json();
  await expect.poll(async () => (await (await request.get(`${w.base}/jobs/${job.job_id}`, { headers: w.headers })).json()).status, { timeout: 20000 }).toBe("completed");
  await page.route("**/documents/plate_drw/sheet*", async (r) => { const a = await r.fetch(); const b = await a.json(); Object.assign(b.validation.checks.find((c: { id: string }) => c.id === "dimension_value_overall_x"), { status: "fail", expected: 120, measured: 121, unit: "mm", message: "Sample: the drawing shows 121 mm but the model measures 120 mm." }); b.validation.status = "fail"; await r.fulfill({ response: a, json: b }); });
  await open(page, w, "light", width, "/documents/plate_drw");
  const box = page.getByRole("region", { name: "Checks", exact: true });
  await expect(box).toBeVisible();
  await expect(box).toHaveScreenshot(`drawing-checks-light-${width}.png`);
});
