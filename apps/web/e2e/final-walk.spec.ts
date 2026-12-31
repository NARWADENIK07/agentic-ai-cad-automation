import AxeBuilder from "@axe-core/playwright";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { fcstd } from "./fcstd";
import { fontsReady } from "./support";

// F59 session 5: the final walk. Every page on the real API (tests/e2e/web_backend.py, simulated CAD) at 1280, 1024 and 390 px, light and dark:
// it opens, does not scroll sideways, passes axe (contrast of texts included), shows no id, and the keyboard reaches its controls with a visible focus.
// Pictures and the list of codes go to the test output folder; no baseline is compared or written.
test.use({ reducedMotion: "reduce" });

const PASSWORD = "correct horse battery";
const FIXTURES = resolve(import.meta.dirname, "../../../tests/fixtures");
const DEFINITION = JSON.parse(readFileSync(new URL("./fixtures/plate.workflow.json", import.meta.url), "utf8"));
const PART = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";
const VIEWS = ["front", "top", "left", "isometric"].map((d) => ({ id: d, kind: d === "isometric" ? "isometric" : "orthographic", direction: d, show_hidden: false }));
const BLOCK = { title: "Mounting plate", drawing_number: "SAMPLE-001", revision: "A", legal_owner: "Sample organization", creator: "Sample user", document_type: "Part drawing", date_of_issue: "2026-12-23" };
type Role = "owner" | "engineer" | "viewer";
type Headers = Record<string, string>;
let people: Record<Role, { email: string; headers: Headers }>;
let project = "";
let pages: { name: string; url: string; tab?: string }[] = [];

async function account(request: APIRequestContext, name: string) {
  const email = `${name}${Date.now()}${test.info().parallelIndex}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: name } });
  const login = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  return { email, headers: { Authorization: `Bearer ${login.access_token}` } };
}

test.beforeAll(async ({ playwright }) => {
  test.setTimeout(90_000);
  const request = await playwright.request.newContext({ baseURL: "http://127.0.0.1:4173" });
  people = { owner: await account(request, "Ada"), engineer: await account(request, "Eve"), viewer: await account(request, "Vic") };
  const headers = people.owner.headers;
  const raw = { ...headers, "Content-Type": "application/octet-stream" };
  const post = async (path: string, data: unknown, h: Headers = headers) => {
    const res = await request.post(`/api/v1${path}`, { data, headers: h });
    expect(res.ok(), `${path}: ${await res.text()}`).toBe(true);
    return res.json();
  };
  for (const role of ["engineer", "viewer"] as const) await post("/organization/members", { email: people[role].email, role });
  project = (await post("/projects", { name: "Plates" })).id;
  const P = `/projects/${project}`;
  const status = (path: string) => async () => (await (await request.get(`/api/v1${path}`, { headers })).json()).status;
  await post(`${P}/documents/plate/import`, fcstd(), raw);
  const sheet = await post(`${P}/documents/plate/drawing-sheets`, { standard: "ISO", projection: "first_angle", sheet: "A3", views: VIEWS, title_block: BLOCK, notes: [] });
  await expect.poll(status(`${P}/jobs/${sheet.job_id}`), { timeout: 20_000 }).toBe("completed");
  await post(`${P}/knowledge?filename=shop_rules.md`, readFileSync(resolve(FIXTURES, "knowledge/shop_rules.md")), raw);
  await post(`${P}/rule-packs`, readFileSync(resolve(FIXTURES, "rule_packs/test_values.yaml")), raw);
  const workflow = (await post(`${P}/workflows`, { definition: DEFINITION })).id;
  const run = await post(`${P}/workflows/${workflow}/runs`, { values: { plate_length: 120 }, document_name: "plate_copy" });
  const batch = await post(`${P}/batches`, { workflow_id: workflow, items: [{ values: { plate_length: 120 } }, { values: { plate_length: 130 } }] });
  const chat = await post(`${P}/requests`, { text: PART });
  pages = [
    ["login", "/login"], ["register", "/register"], ["home", "/"], ["conversation", `/c/${chat.conversation_id}`], ["dashboard", "/dashboard"], ["projects", "/projects"], ["project", P],
    ["document", `${P}/documents/plate`], ["drawing", `${P}/documents/plate_drw`], ["drawing-editor", `${P}/documents/plate_drw/drawing/edit`], ["drawing-wizard", `${P}/documents/plate/drawing/new`],
    ["jobs", `${P}/jobs`], ["job", `${P}/jobs/${sheet.job_id}`], ["workflows", `${P}/workflows`], ["workflow", `${P}/workflows/${workflow}`], ["workflow-run", `${P}/workflow-runs/${run.job_id}`],
    ["batches", `${P}/batches`], ["batch-new", `${P}/batches/new`], ["batch", `${P}/batches/${batch.id}`], ["knowledge", `${P}/knowledge`], ["activity", `${P}/audit`], ["settings", "/settings"],
    ...["Model", "Assistants", "Organization", "Advanced"].map((tab) => [`settings-${tab.toLowerCase()}`, "/settings", tab]),
  ].map(([name, url, tab]) => ({ name: name!, url: url!, tab }));
  await request.dispose();
});

async function signIn(page: Page, role: Role, theme: string) {
  const login = await (await page.request.post("/api/v1/auth/login", { data: { email: people[role].email, password: PASSWORD } })).json();
  await page.addInitScript(([t, m, p]) => { localStorage.setItem("cadstudio.theme", m!); localStorage.setItem("cadstudio.project", p!); if (!sessionStorage.getItem("s")) { localStorage.setItem("cadstudio.refresh", t!); sessionStorage.setItem("s", "1"); } }, [login.refresh_token as string, theme, project]);
}
const settled = async (page: Page) => {
  await expect(page.locator("main").first()).toBeVisible();
  await expect(page.getByRole("status", { name: "Loading" })).toHaveCount(0, { timeout: 30_000 });
  await fontsReady(page);
};
/** Every text a person can see now; folded text is not in it. */
const seenText = (page: Page) => page.evaluate(() => {
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const out: string[] = [];
  while (walk.nextNode()) if (walk.currentNode.parentElement?.checkVisibility({ visibilityProperty: true, contentVisibilityAuto: true })) out.push(walk.currentNode.textContent ?? "");
  return out;
});
const ID = /\b[a-z]{2,6}_[0-9a-f]{8,}\b|\b[0-9a-f]{40,}\b/;
const CODE = /\b[a-z]+(?:_[a-z0-9]+)+\b|\b[A-Z]+(?:_[A-Z]+)+\b/g;

/** How far the page itself can be scrolled sideways: the window and every box around the heading. A wide table in a box of its own is not meant. */
const sideways = (page: Page) => page.evaluate(() => {
  let most = document.documentElement.scrollWidth - window.innerWidth;
  for (let box = document.querySelector("main h1, main form, main .composer"); box; box = box.parentElement) most = Math.max(most, box.scrollWidth - box.clientWidth);
  return most;
});

/** Tab through the page: every stop has a visible focus, and nothing keeps the keyboard. */
async function keyboard(page: Page) {
  const problems: string[] = [];
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  const stops = new Set<string>();
  for (let i = 0; i < 120; i++) {
    await page.keyboard.press("Tab");
    const stop = await page.evaluate(() => {
      const e = document.activeElement as HTMLElement | null;
      if (!e || e === document.body) return null;
      e.dataset.walk ??= String(document.querySelectorAll("[data-walk]").length);
      const s = getComputedStyle(e);
      const ring = (s.outlineStyle !== "none" && s.outlineWidth !== "0px") || e.closest(".composer") !== null;
      return { key: e.dataset.walk, ring, name: `${e.tagName.toLowerCase()} "${(e.getAttribute("aria-label") ?? e.textContent ?? "").trim().slice(0, 40)}"` };
    });
    if (!stop || stops.has(stop.key)) return { problems, stops: stops.size };
    stops.add(stop.key);
    if (!stop.ring) problems.push(`no visible focus on ${stop.name}`);
  }
  return { problems, stops: stops.size };
}

for (const width of [1280, 1024, 390]) for (const theme of ["light", "dark"]) {
  test(`every page at ${width} px, ${theme}`, async ({ page }) => {
    test.setTimeout(300_000);
    await page.setViewportSize({ width, height: 900 });
    const codes: Record<string, string[]> = {};
    for (const [i, p] of pages.entries()) {
      if (i === 0) await page.addInitScript((t) => localStorage.setItem("cadstudio.theme", t), theme);
      if (i === 2) await signIn(page, "owner", theme);
      await page.goto(p.url);
      await settled(page);
      if (p.tab) {
        await page.getByRole("tab", { name: p.tab, exact: true }).click();
        await settled(page);
      }
      expect.soft(new URL(page.url()).pathname, `${p.name} opens`).toBe(p.url);
      expect.soft(await sideways(page), `${p.name} scrolls sideways`).toBeLessThanOrEqual(0);
      const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
      expect.soft(axe.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`), `${p.name}: axe`).toEqual([]);
      const texts = await seenText(page);
      expect.soft(texts.filter((t) => ID.test(t)), `${p.name} shows an id`).toEqual([]);
      const found = [...new Set(texts.flatMap((t) => t.match(CODE) ?? []))];
      if (found.length) codes[p.name] = found;
      await page.screenshot({ path: test.info().outputPath(`${p.name}-${theme}-${width}.png`), fullPage: true });
      const keys = await keyboard(page);
      expect.soft(keys.problems, `${p.name}: keyboard`).toEqual([]);
      expect.soft(keys.stops, `${p.name}: stops of the Tab key`).toBeGreaterThan(1);
    }
    writeFileSync(test.info().outputPath("codes.json"), JSON.stringify(codes, null, 2));
  });
}

for (const role of ["engineer", "viewer"] as const) test(`no page is a dead end for the role ${role}`, async ({ page }) => {
  test.setTimeout(180_000);
  await signIn(page, role, "light");
  for (const p of pages.slice(2)) {
    await page.goto(p.url);
    await settled(page);
    const main = page.locator("main").first();
    const ways = (await main.getByRole("link").count()) + (await main.getByRole("button").count());
    expect.soft(ways, `${p.name}: a link or a button in the page`).toBeGreaterThan(0);
    for (const alert of await main.getByRole("alert").allTextContents()) expect.soft(alert, `${p.name}: the message says what to do`).toMatch(/Ask|Retry|retry|try again|Open/);
  }
});

test("a first-time user gets from a new account to a measured part, its file and the settings", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/login");
  await page.getByRole("link", { name: "Create one" }).click();
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible(); // both pages have the same fields
  await page.getByLabel("Email").fill(`new${Date.now()}@example.com`);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Describe a part or a change").fill(PART);
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Plate corner" }).click();
  await page.getByLabel(/How far from the plate edges/).fill("10 mm");
  await page.getByRole("button", { name: "Answer" }).click();
  await page.getByRole("button", { name: "Approve and run" }).click();
  await expect(page.getByRole("region", { name: "Validation" }).getByText("Geometric checks only. This does not certify the design.")).toBeVisible({ timeout: 20_000 });
  await page.getByRole("link", { name: "My designs" }).first().click();
  await page.getByRole("table", { name: "Documents" }).getByRole("link").first().click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /^Download/ }).first().click();
  expect((await download).suggestedFilename()).toMatch(/\.FCStd$/i);
  await page.goto("/settings");
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
});
