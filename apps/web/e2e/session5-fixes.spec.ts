import { readFileSync } from "node:fs";
import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";
import { fontsReady } from "./support";

// F59 session 5, two older faults found by the final walk, on the real API (tests/e2e/web_backend.py, simulated CAD):
// the new batch page could be scrolled sideways and hid columns; the sidebar said "No conversations yet" although there was one.
test.use({ reducedMotion: "reduce" });

const PASSWORD = "correct horse battery";
const DEFINITION = JSON.parse(readFileSync(new URL("./fixtures/plate.workflow.json", import.meta.url), "utf8"));
const TEXT = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";
let world: { email: string; project: string; workflow: string };

async function make(request: APIRequestContext) {
  const email = `fix${Date.now()}${test.info().parallelIndex}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: "Ada" } });
  const headers = { Authorization: `Bearer ${(await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json()).access_token}` };
  const post = async (path: string, data: unknown) => { const r = await request.post(`/api/v1${path}`, { data, headers }); expect(r.ok(), await r.text()).toBe(true); return r.json(); };
  const project = (await post("/projects", { name: "Plates" })).id as string;
  const workflow = (await post(`/projects/${project}/workflows`, { definition: DEFINITION })).id as string;
  await post(`/projects/${project}/requests`, { text: TEXT });
  return { email, project, workflow };
}
test.beforeAll(async ({ playwright }) => {
  const request = await playwright.request.newContext({ baseURL: "http://127.0.0.1:4173" });
  world = await make(request);
  await request.dispose();
});
async function signIn(page: Page) {
  const login = await (await page.request.post("/api/v1/auth/login", { data: { email: world.email, password: PASSWORD } })).json();
  await page.addInitScript((t) => { if (!sessionStorage.getItem("s")) { localStorage.setItem("cadstudio.refresh", t); sessionStorage.setItem("s", "1"); } }, login.refresh_token as string);
}
/** Inside the window from left to right, and not cut off by a box that scrolls or hides. */
async function reachable(what: Locator) {
  await expect(what).toBeVisible();
  const problem = await what.evaluate((el) => {
    const r = el.getBoundingClientRect();
    if (r.left < 0 || r.right > window.innerWidth) return `outside the window: ${r.left} to ${r.right} of ${window.innerWidth}`;
    for (let box = el.parentElement; box && box !== document.body; box = box.parentElement) {
      const b = box.getBoundingClientRect();
      if (getComputedStyle(box).overflowX !== "visible" && (r.left < b.left - 1 || r.right > b.right + 1)) return `cut off by ${box.className || box.tagName}`;
    }
    return r.width < 72 ? `only ${r.width} px wide` : "";
  });
  expect.soft(problem, String(what)).toBe("");
}

const LABELS = ["Plate length", "Plate width", "Plate thickness", "Hole diameter", "Hole edge offset"];
for (const width of [1280, 1024, 390]) for (const extra of [0, 7]) test(`new batch at ${width} px with ${5 + extra} parameters: every column and value can be reached, nothing scrolls sideways`, async ({ page }) => {
  await signIn(page);
  await page.setViewportSize({ width, height: 900 });
  const more = Array.from({ length: extra }, (_, i) => `Extra size number ${i + 1}`);
  if (extra) await page.route("**/api/v1/projects/*/workflows*", async (route) => {
    const answer = await route.fetch();
    const body = await answer.json();
    for (const w of body.items) w.parameters.push(...more.map((label, i) => ({ ...w.parameters[0], id: `extra_${i + 1}`, label })));
    await route.fulfill({ response: answer, json: body });
  });
  await page.goto(`/projects/${world.project}/batches/new?workflow=${world.workflow}`);
  await expect(page.getByLabel("Plate length, item 1")).toBeVisible();
  await fontsReady(page);
  await page.getByRole("button", { name: "Add item" }).click();
  await page.getByLabel("Plate length, item 1").fill("1234.56");
  for (const label of [...LABELS, ...more]) {
    await reachable(page.getByLabel(`${label}, item 2`));
    const names = await page.getByRole("table", { name: "Items" }).getByText(label).evaluateAll((all) => all.map((e) => e.getBoundingClientRect()).filter((r) => r.width > 20 && r.height > 10 && r.left >= 0 && r.right <= window.innerWidth).length);
    expect.soft(names, `${label} is named on the page`).toBeGreaterThan(0);
  }
  await reachable(page.getByRole("button", { name: "Remove item 2" }));
  // The typed value is wholly inside its field.
  expect.soft(await page.getByLabel("Plate length, item 1").evaluate((e: HTMLInputElement) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0);
  const sideways = await page.evaluate(() => { let most = document.documentElement.scrollWidth - window.innerWidth; for (let b = document.querySelector("table"); b; b = b.parentElement as never) most = Math.max(most, b.scrollWidth - b.clientWidth); return most; });
  expect.soft(sideways, "scrolls sideways").toBeLessThanOrEqual(0);
});

test("the sidebar lists the chat of the project on every page that is opened first", async ({ page }) => {
  test.setTimeout(90_000);
  await signIn(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  const P = `/projects/${world.project}`;
  for (const url of ["/", "/dashboard", "/projects", P, `${P}/jobs`, `${P}/workflows`, `${P}/workflows/${world.workflow}`, `${P}/batches`, `${P}/batches/new`, `${P}/knowledge`, `${P}/audit`, "/settings"]) {
    await page.goto(url);
    const side = page.getByRole("navigation", { name: "Main" });
    await expect.soft(side.getByRole("link", { name: /^Create a mounting plate/ }), url).toBeVisible({ timeout: 3000 });
    await expect.soft(side.getByText("No conversations yet."), url).toHaveCount(0);
  }
});
