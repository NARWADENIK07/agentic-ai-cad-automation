import AxeBuilder from "@axe-core/playwright";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type APIRequestContext, type BrowserContext, type Page } from "@playwright/test";
import { fcstd } from "./fcstd";
import { fontsReady } from "./support";

// F33 web step 2: the drawing page on the real API (tests/e2e/web_backend.py). The CAD adapter is the mock: the sheets
// are real files, the geometry is not FreeCAD's. Set CADSTUDIO_SHOTS to a folder to write pictures for a person.
test.use({ reducedMotion: "reduce" });

const API = "http://127.0.0.1:8765";
const PASSWORD = "correct horse battery";
const SCRIPT = '<script>window.__ran="title"</script>';
const IMAGE = '"><image href="http://evil.test/note.png" onload="window.__ran=\'note\'"/>';
const FIELDS = { title: "Mounting plate", drawing_number: "SAMPLE-001", revision: "A", legal_owner: "Sample organization", creator: "Sample user", document_type: "Part drawing", date_of_issue: "2026-12-23" };
const VIEWS = ["front", "top", "left", "isometric"].map((d) => ({ id: d, kind: d === "isometric" ? "isometric" : "orthographic", direction: d, show_hidden: false }));
let n = 0;

interface World { project: string; owner: string; viewer: string }
let world: World;

async function account(request: APIRequestContext, name: string) {
  const email = `${name}${Date.now()}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: name } });
  const login = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  return { email, headers: { Authorization: `Bearer ${login.access_token}` } };
}

async function draw(request: APIRequestContext, headers: Record<string, string>, project: string, part: string, body: object = {}) {
  const base = `/api/v1/projects/${project}`;
  const made = await request.post(`${base}/documents/${part}/drawing-sheets`, {
    headers, data: { standard: "ISO", projection: "first_angle", sheet: "A3", views: VIEWS, title_block: FIELDS, notes: ["Remove burrs and sharp edges."], ...body },
  });
  expect(made.status(), await made.text()).toBe(202);
  const { job_id } = await made.json();
  await expect.poll(async () => (await (await request.get(`${base}/jobs/${job_id}`, { headers })).json()).status, { timeout: 20_000 }).toBe("completed");
}

test.beforeAll(async ({ playwright }) => {
  const request = await playwright.request.newContext({ baseURL: "http://127.0.0.1:4173" });
  const owner = await account(request, "ada");
  const viewer = await account(request, "vic");
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Plates" }, headers: owner.headers })).json()).id as string;
  for (const part of ["plate", "perforated", "detailed", "two_solids"]) {
    const out = await request.post(`/api/v1/projects/${project}/documents/${part}/import`, { data: fcstd(), headers: { ...owner.headers, "Content-Type": "application/octet-stream" } });
    expect(out.status(), await out.text()).toBe(201);
  }
  await draw(request, owner.headers, project, "plate");
  await draw(request, owner.headers, project, "plate", { drawing_name: "evil_drw", title_block: { ...FIELDS, title: SCRIPT }, notes: [IMAGE] });
  await draw(request, owner.headers, project, "perforated");
  const changed = await request.post(`${API}/__test/revise`, { data: { project, document: "perforated", change: true } });
  expect(changed.status(), await changed.text()).toBe(200);
  const added = await request.post("/api/v1/organization/members", { data: { email: viewer.email, role: "viewer" }, headers: owner.headers });
  expect(added.status()).toBe(201);
  world = { project, owner: owner.email, viewer: viewer.email };
  await request.dispose();
});

async function signIn(page: Page, email: string) {
  const login = await (await page.request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  await page.addInitScript((refresh) => { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("cadstudio.refresh", refresh); sessionStorage.setItem("seeded", "1"); } }, login.refresh_token as string);
}
const open = (page: Page, name: string) => page.goto(`/projects/${world.project}/documents/${name}`);
const preview = (page: Page) => page.getByRole("img", { name: /^Drawing / });

/** Everything the page or its image asks for that is not our own server, every dialog, and every new tab. */
function watch(page: Page, context: BrowserContext) {
  const seen: string[] = [];
  context.on("request", (r) => { if (!/^(http:\/\/127\.0\.0\.1:4173\/|data:|blob:)/.test(r.url())) seen.push(`request ${r.url()}`); });
  context.on("page", () => seen.push("new tab"));
  page.on("dialog", (d) => { seen.push(`dialog ${d.message()}`); void d.dismiss(); });
  return seen;
}
const ran = (page: Page) => page.evaluate(() => (window as unknown as { __ran?: string }).__ran ?? null);

/** A picture for a person, from the top of the page, with the passed checks closed. */
async function shot(page: Page, name: string, height: number) {
  if (!process.env.CADSTUDIO_SHOTS) return;
  const passed = page.locator("details").filter({ hasText: "Show passed checks" });
  await passed.evaluate((el) => { (el as HTMLDetailsElement).open = false; });
  await page.setViewportSize({ width: page.viewportSize()!.width, height });
  await page.getByRole("heading", { level: 1 }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: resolve(process.env.CADSTUDIO_SHOTS, `${name}.png`) });
  await passed.evaluate((el) => { (el as HTMLDetailsElement).open = true; });
}

/** Baselines of the screens the owner accepted (2026-12-24): light and dark at 1280 px, light at 390 px. */
const BASELINES = ["wizard-4-views", "wizard-5-texts", "editor-1-open", "editor-2-marked"];
async function baseline(page: Page, target: ReturnType<Page["locator"]>, name: string, theme: string, width: number) {
  if (theme === "dark" && width === 390) return;
  await page.setViewportSize({ width, height: 4000 }); // the page scrolls inside itself
  await expect(target).toHaveScreenshot(`${name}-${theme}-${width}.png`);
}

async function shownSafely(page: Page) {
  await expect(preview(page)).toBeVisible();
  const facts = await preview(page).evaluate((el) => ({ tag: el.tagName, src: (el as HTMLImageElement).src.slice(0, 26), width: (el as HTMLImageElement).naturalWidth }));
  expect(facts).toMatchObject({ tag: "IMG", src: "data:image/svg+xml;base64," });
  expect(facts.width).toBeGreaterThan(100); // the browser really drew it
  expect(await page.locator("object, iframe, embed").count()).toBe(0);
  expect(await page.locator("svg text, svg image, svg script, svg foreignObject").count()).toBe(0); // no drawing inline, only our icons
}

test("a drawing: list, part link, preview, checks, tables", async ({ page }) => {
  await signIn(page, world.owner);
  await page.goto(`/projects/${world.project}`);
  const row = page.getByRole("row", { name: /plate_drw/ });
  await expect(row).toContainText("Drawing of plate");
  await row.getByRole("link", { name: "plate_drw" }).click();
  await shownSafely(page);
  await expect(page.getByTestId("no-warnings")).toBeVisible();
  await expect(page.getByTestId("stale")).toHaveCount(0);
  await expect(page.getByTestId("check-summary")).toHaveText(/^Checks of the drawing: (\d+) of \1 passed\.$/);
  await expect(page.getByRole("table", { name: "Dimensions" })).toContainText("4× Ø8");
  await expect(page.getByRole("table", { name: "Title block" })).toContainText("SAMPLE-001");
  await expect(page.getByRole("button", { name: /Export as/ })).toHaveCount(0); // the part's exports do not belong here
  await page.getByRole("listitem").filter({ hasText: "Made from" }).getByRole("link", { name: "plate" }).click();
  await expect(page.getByRole("region", { name: "Drawings of this part" }).getByRole("link")).toHaveText(["evil_drw", "plate_drw"]);
});

for (const width of [1280, 390]) {
  test(`a drawing says that it does not certify the drawing or the design, without a click, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await signIn(page, world.owner);
    await open(page, "plate_drw");
    const line = page.getByRole("region", { name: "Current revision" }).getByText("This does not certify the drawing or the design.", { exact: true });
    await expect(line).toBeVisible();
    await line.scrollIntoViewIfNeeded();
    await expect(line).toBeInViewport({ ratio: 1 }); // not cut off at the side
  });
}

test("keyboard: zoom, move and fit", async ({ page }) => {
  await signIn(page, world.owner);
  await open(page, "plate_drw");
  await expect(preview(page)).toBeVisible();
  const frame = page.getByRole("group", { name: /Drawing preview/ });
  await frame.focus();
  await page.keyboard.press("+");
  await page.keyboard.press("+");
  await expect(page.getByText("Zoom 156 %")).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(preview(page)).toHaveAttribute("style", /translate\(-40px, 0px\)/);
  await page.keyboard.press("f");
  await expect(page.getByText("Zoom 100 %")).toBeVisible();
});

test("security: markup in the title and in a note runs nothing and loads nothing", async ({ page, context }) => {
  const seen = watch(page, context);
  await signIn(page, world.owner);
  await open(page, "evil_drw");
  await shownSafely(page);
  await expect(page.getByRole("table", { name: "Title block" })).toContainText(SCRIPT);
  await expect(page.getByRole("list", { name: "Notes" })).toContainText(IMAGE);
  await page.waitForTimeout(500);
  expect(await ran(page)).toBeNull();
  expect(seen).toEqual([]);
});

// Our own writer escapes such text, so this file is made by hand: what if a stored preview did hold live markup?
const LIVE = `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="420mm" height="297mm" viewBox="0 0 420 297" onload="window.__ran='onload'">
<style>@import url("http://evil.test/style.css");</style>
<script>window.__ran="script";(window.top||window).__ran="script";fetch("http://evil.test/fetch")</script>
<image href="http://evil.test/image.png" xlink:href="http://evil.test/image.png" width="10" height="10" onerror="window.__ran='onerror'"/>
<foreignObject width="100" height="100"><iframe xmlns="http://www.w3.org/1999/xhtml" src="http://evil.test/frame"></iframe></foreignObject>
<rect width="420" height="297" fill="#fff"/><text x="20" y="40">live</text></svg>`;

test("security: a preview file with a live script runs nothing and loads nothing", async ({ page, context }) => {
  // Control: the same file, put inline into a page, does run and does load. So the test can fail.
  const control = await context.newPage();
  const asked: string[] = [];
  await context.route("http://evil.test/**", (route) => { asked.push(route.request().url()); return route.abort(); });
  await control.setContent(LIVE);
  await expect.poll(() => ran(control)).not.toBeNull();
  await expect.poll(() => asked.length).toBeGreaterThan(0);
  await control.close();
  asked.length = 0;

  const seen = watch(page, context);
  await page.route("**/sheet/preview.svg*", (route) => route.fulfill({ status: 200, contentType: "image/svg+xml", headers: { "X-Preview-Sha256": createHash("sha256").update(LIVE).digest("hex") }, body: LIVE }));
  await signIn(page, world.owner);
  await open(page, "plate_drw");
  await shownSafely(page);
  await page.waitForTimeout(500);
  expect(await ran(page)).toBeNull();
  expect(asked).toEqual([]);
  expect(seen).toEqual([]);
});

test("security: damaged bytes are not shown", async ({ page }) => {
  await page.route("**/sheet/preview.svg*", (route) => route.fulfill({ status: 200, contentType: "image/svg+xml", headers: { "X-Preview-Sha256": "0".repeat(64) }, body: LIVE }));
  await signIn(page, world.owner);
  await open(page, "plate_drw");
  await expect(page.getByRole("alert")).toContainText("damaged on the way and is not shown");
  await expect(page.locator("img")).toHaveCount(0);
});

for (const theme of ["light", "dark"] as const) {
  test(`stale flag, warnings and checks, seen by a viewer: axe, 1280 and 390 px, ${theme}`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem("cadstudio.theme", t), theme);
    await signIn(page, world.viewer);
    await page.setViewportSize({ width: 1280, height: 900 });
    await open(page, "perforated_drw");
    await shownSafely(page);
    await expect(page.getByTestId("stale")).toContainText("The part perforated changed after this drawing was made.");
    await expect(page.getByRole("list", { name: "Warnings" })).toContainText("DRAWING_OMITS_HOLES");
    await page.getByText(/^Show passed checks/).click();
    await fontsReady(page);
    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), `overflow at ${width}`).toBe(false);
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
      await shot(page, `preview-${theme}-${width}`, width === 390 ? 1500 : 1300);
      await baseline(page, page.getByRole("img", { name: /^Drawing / }), "preview", theme, width);
      await baseline(page, page.getByRole("list", { name: "Warnings" }), "preview-warnings", theme, width);
    }
  });
}

test("checks that did not pass are listed first and open (sample results put into the answer)", async ({ page }) => {
  await page.route(/\/plate_drw\/sheet(\?|$)/, async (route) => {
    const answer = await route.fetch();
    const body = await answer.json();
    const checks = body.validation.checks;
    checks[3] = { ...checks[3], status: "unmeasured", measured: null, message: "Sample: the view has no edges to measure." };
    checks[6] = { ...checks[6], status: "warn", message: "Sample: two labels are close to each other." };
    await route.fulfill({ response: answer, json: body });
  });
  await signIn(page, world.owner);
  await page.setViewportSize({ width: 1280, height: 900 });
  await open(page, "plate_drw");
  await shownSafely(page);
  const rows = page.getByRole("table", { name: "Checks to look at" }).getByRole("row");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(1)).toContainText("Warning");
  await expect(rows.nth(2)).toContainText("Not measured");
  await shot(page, "checks-sample-light-1280", 1500);
});

/** Exports and downloads one format. Returns the file name and the bytes. */
async function save(page: Page, format: string) {
  await page.getByRole("button", { name: `Export ${format}`, exact: true }).click();
  const coming = page.waitForEvent("download");
  await page.getByRole("button", { name: `Download ${format}`, exact: true }).click();
  const file = await coming;
  return { name: file.suggestedFilename(), bytes: readFileSync((await file.path())!) };
}

test("export: every format is saved as a file with its key, and nothing opens or navigates", async ({ page, context }) => {
  const seen = watch(page, context);
  const keys: (string | undefined)[] = [];
  page.on("request", (r) => { if (r.method() === "POST" && r.url().endsWith("/export")) keys.push(r.headers()["idempotency-key"]); });
  await signIn(page, world.owner);
  await open(page, "evil_drw"); // markup in its title and note
  await shownSafely(page);
  const at = page.url();
  const moved: string[] = [];
  page.on("framenavigated", (f) => moved.push(f.url()));
  const starts: Record<string, string> = { PDF: "%PDF-", SVG: "<", DXF: "0\nSECTION", FCStd: "PK" };
  for (const [format, start] of Object.entries(starts)) {
    const file = await save(page, format);
    expect(file.name).toBe(`evil_drw_r0001.${format === "FCStd" ? format : format.toLowerCase()}`);
    expect(file.bytes.subarray(0, start.length).toString("latin1")).toBe(start);
    await expect(page.getByTestId("export-status")).toHaveText(`Saved ${file.name}.`);
  }
  await page.waitForTimeout(300);
  expect(keys).toHaveLength(4);
  expect(new Set(keys).size).toBe(4);
  expect(keys.every(Boolean)).toBe(true);
  expect(moved).toEqual([]);
  expect(page.url()).toBe(at);
  expect(context.pages()).toHaveLength(1);
  expect(await ran(page)).toBeNull();
  expect(seen).toEqual([]);
});

for (const theme of ["light", "dark"] as const) {
  test(`export: a viewer sees every DXF warning before the download: axe, 1280 and 390 px, ${theme}`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem("cadstudio.theme", t), theme);
    await signIn(page, world.viewer);
    await page.setViewportSize({ width: 1280, height: 900 });
    await open(page, "perforated_drw"); // its part has changed, and it has holes without dimensions
    await shownSafely(page);
    const [answer] = await Promise.all([page.waitForResponse((r) => r.url().endsWith("/export")), page.getByRole("button", { name: "Export DXF" }).click()]);
    const sent = ((await answer.json()) as { warnings: { code: string; message: string }[] }).warnings;
    const list = page.getByRole("list", { name: "Warnings for the DXF file" });
    await expect(list.getByRole("listitem")).toHaveCount(sent.length);
    for (const w of sent) for (const part of w.message.split(/ Ids: |\.$/).filter(Boolean)) await expect(list).toContainText(part);
    for (const code of ["DXF_OMITS_VIEW_GRAPHICS", "DXF_OMITS_DIMENSIONS", "DXF_OMITS_TITLE_BLOCK", "DRAWING_OMITS_HOLES", "DRAWING_SOURCE_CHANGED"]) await expect(list).toContainText(code);
    await fontsReady(page);
    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), `overflow at ${width}`).toBe(false);
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
      if (process.env.CADSTUDIO_SHOTS) {
        await page.setViewportSize({ width, height: 3200 }); // the page scrolls inside itself
        await page.getByTestId("drawing-export").screenshot({ path: resolve(process.env.CADSTUDIO_SHOTS, `export-${theme}-${width}.png`) });
      }
      await baseline(page, page.getByTestId("drawing-export"), "export", theme, width);
    }
  });
}

// ---- web step 4: the create wizard ----------------------------------------------------------------------------------
const openWizard = (page: Page, part: string) => page.goto(`/projects/${world.project}/documents/${part}/drawing/new`);
const stepTitle = (page: Page, n: number) => page.getByRole("heading", { name: new RegExp(`^Step ${n} of 6`) });
async function nextStep(page: Page, n: number) {
  await page.getByRole("button", { name: "Next" }).click();
  await expect(stepTitle(page, n)).toBeFocused();
}
async function fillTexts(page: Page) {
  for (const [label, value] of [["Title", "Mounting plate"], ["Drawing number", "SAMPLE-002"], ["Revision", "A"], ["Legal owner", "Sample organization"], ["Creator", "Sample user"], ["Document type", "Part drawing"], ["Date of issue", "2026-12-24"]] as const) await page.getByLabel(`${label} (required)`).fill(value);
}

test("wizard: from the part to the saved drawing, with a section and a detail; a double click makes one", async ({ page }) => {
  const posts: { key?: string; body: { views: { id: string; radius_mm?: number }[] } }[] = [];
  page.on("request", (r) => { if (r.method() === "POST" && r.url().endsWith("/drawing-sheets")) posts.push({ key: r.headers()["idempotency-key"], body: r.postDataJSON() }); });
  await signIn(page, world.owner);
  await open(page, "detailed");
  await page.getByRole("link", { name: "Create drawing" }).click();
  await expect(page.getByRole("list", { name: "Measured on the part" })).toContainText("120 × 80 × 10 mm");
  await nextStep(page, 2);
  await expect(page.getByRole("radio", { name: "First-angle (suggested)" })).toBeChecked();
  await nextStep(page, 3);
  await nextStep(page, 4);
  await page.getByRole("checkbox", { name: "Section of hole_1" }).check();
  await page.getByRole("checkbox", { name: "Detail of hole_2" }).check();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByLabel(/^Radius of the enlarged area/)).toBeFocused();
  await page.keyboard.type("4");
  await nextStep(page, 5);
  await fillTexts(page);
  await page.getByRole("button", { name: "Add a note" }).click();
  await page.getByLabel("Note 1", { exact: true }).fill("Remove burrs and sharp edges.");
  await nextStep(page, 6);
  await page.getByRole("button", { name: "Create drawing" }).dblclick();
  await expect(page).toHaveURL(/\/documents\/detailed_drw$/, { timeout: 20_000 });
  await shownSafely(page);
  await expect(page.getByRole("table", { name: "Title block" })).toContainText("SAMPLE-002");
  await expect(preview(page)).toHaveAccessibleName(/section A, detail B/);
  expect(posts).toHaveLength(1);
  expect(posts[0]!.key).toBeTruthy();
  expect(posts[0]!.body.views.map((v) => v.id)).toEqual(["front", "top", "left", "isometric", "sec_a", "det_b"]);
  // The name is used now: the server's reason is shown, and the entries are kept.
  await openWizard(page, "detailed");
  for (const n of [2, 3, 4, 5]) await nextStep(page, n);
  await fillTexts(page);
  await nextStep(page, 6);
  await page.getByRole("button", { name: "Create drawing" }).click();
  await expect(page.getByRole("alert")).toContainText("A document named 'detailed_drw' already exists.");
  await expect(page.getByRole("table", { name: "Summary" })).toContainText("SAMPLE-002");
});

test("wizard: a part the server refuses, a busy server and a slow measurement", async ({ page }) => {
  await signIn(page, world.owner);
  await openWizard(page, "two_solids");
  await expect(page.getByTestId("options-error")).toHaveText("The document holds more than one solid; they are not merged.");
  await expect(page.getByRole("button", { name: /Next|Create|Retry/ })).toHaveCount(0);
  for (const [status, code, text] of [[429, "RATE_LIMITED", "Other parts are being measured right now."], [504, "EXECUTION_TIMEOUT", "Measuring the part took too long and was stopped."]] as const) {
    let left = 1;
    await page.route("**/drawing-options*", (route) => (left-- > 0 ? route.fulfill({ status, json: { error: { code, message: "Server text.", retryable: true } } }) : route.continue()));
    await openWizard(page, "plate");
    await expect(page.getByTestId("options-error")).toContainText(text);
    await page.getByRole("button", { name: "Retry" }).click();
    await expect(page.getByRole("list", { name: "Measured on the part" })).toBeVisible();
    await page.unroute("**/drawing-options*");
  }
});

test("wizard: a viewer has no button and no form", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/drawing-options")) asked.push(r.url()); });
  await signIn(page, world.viewer);
  await open(page, "plate");
  await expect(page.getByRole("table", { name: "Revisions" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Create drawing" })).toHaveCount(0);
  await openWizard(page, "plate");
  await expect(page.getByText("Your role can look at drawings but not create them.")).toBeVisible();
  expect(asked).toEqual([]);
});

for (const theme of ["light", "dark"] as const) {
  test(`wizard: every step, axe, 1280 and 390 px, ${theme}`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem("cadstudio.theme", t), theme);
    await signIn(page, world.owner);
    const check = async (name: string) => {
      await fontsReady(page);
      for (const width of [1280, 390]) {
        await page.setViewportSize({ width, height: 900 });
        expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), `${name}: overflow at ${width}`).toBe(false);
        const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
        expect(result.violations.map((v) => `${name} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
        if (process.env.CADSTUDIO_SHOTS) {
          await page.setViewportSize({ width, height: 2000 });
          await page.locator(".page").screenshot({ path: resolve(process.env.CADSTUDIO_SHOTS, `wizard-${name}-${theme}-${width}.png`) });
        }
        if (BASELINES.includes(`wizard-${name}`)) await baseline(page, page.locator(".page"), `wizard-${name}`, theme, width);
      }
    };
    await openWizard(page, "two_solids");
    await expect(page.getByTestId("options-error")).toBeVisible();
    await check("0-refused");
    await openWizard(page, "perforated");
    await expect(page.getByText("The part has 40 holes.")).toBeVisible();
    await check("1-revision");
    await openWizard(page, "detailed");
    await nextStep(page, 2);
    await check("2-standard");
    await nextStep(page, 3);
    await check("3-sheet");
    await nextStep(page, 4);
    await page.getByRole("checkbox", { name: "Section of hole_1" }).check();
    await page.getByRole("checkbox", { name: "Detail of hole_2" }).check();
    await page.getByRole("button", { name: "Next" }).click();
    await check("4-views");
    await page.getByLabel(/^Radius of the enlarged area/).fill("4");
    await nextStep(page, 5);
    await fillTexts(page);
    await page.getByLabel("Creator (required)").fill("");
    await page.getByRole("button", { name: "Add a note" }).click();
    await page.getByLabel("Note 1", { exact: true }).fill("Remove burrs and sharp edges.");
    await page.getByRole("button", { name: "Next" }).click();
    await check("5-texts");
    await page.getByLabel("Creator (required)").fill("Sample user");
    await nextStep(page, 6);
    // A job that stands still, so the progress can be looked at. The events are samples.
    await page.route("**/drawing-sheets", (route) => route.fulfill({ status: 202, json: { job_id: "job_sample", drawing_name: "sample_drw" } }));
    await page.routeWebSocket(/\/ws\/jobs\/job_sample/, (ws) => { ws.onMessage(() => ws.send(JSON.stringify({ job_id: "job_sample", sequence: 1, type: "progress", timestamp: "", payload: { node: "dimensions", status: "running", step: 7, steps: 11 } }))); });
    await page.getByRole("button", { name: "Create drawing" }).click();
    await expect(page.getByTestId("wizard-progress")).toContainText("Step 7 of 11: Adding the dimensions");
    await expect(page.getByRole("button", { name: "Cancel" })).toBeVisible();
    await check("6-progress");
  });
}

// ---- web step 5: the layout editor ----------------------------------------------------------------------------------
const openEditor = (page: Page, name: string) => page.goto(`/projects/${world.project}/documents/${name}/drawing/edit`);
const frameOf = (page: Page, name: string) => page.getByRole("button", { name: new RegExp(`^Move ${name}:`) });
const coord = (page: Page, name: string, axis: "x" | "y") => page.getByLabel(`${name} ${axis} (mm)`, { exact: true });
const yourChanges = (page: Page) => page.getByRole("list", { name: "Your changes" });
async function bearer(page: Page, email: string) {
  return { Authorization: `Bearer ${(await (await page.request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json()).access_token}` };
}
async function applied(page: Page) {
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await page.getByRole("link", { name: "Open the drawing" }).click({ timeout: 20_000 });
  await expect(preview(page)).toBeVisible();
}

test("editor: move by mouse and by keyboard, apply, a new revision; hide a view and show it again", async ({ page }) => {
  const headers = await bearer(page, world.owner);
  await draw(page.request, headers, world.project, "plate", { drawing_name: "edit_drw" });
  const read = async () => (await (await page.request.get(`/api/v1/projects/${world.project}/documents/edit_drw/sheet`, { headers })).json()) as { layout: Record<string, [number, number]>; revision: { number: number }; notes: string[] };
  const before = await read();
  await signIn(page, world.owner);
  await page.setViewportSize({ width: 1280, height: 1000 });
  await open(page, "edit_drw");
  await page.getByRole("link", { name: "Edit drawing" }).click();
  // The frame lies on the picture: drag the isometric view 20 mm to the left.
  const iso = frameOf(page, "Isometric");
  await expect(iso).toBeVisible();
  const paper = (await page.locator(".sheet-frames").boundingBox())!;
  const box = (await iso.boundingBox())!;
  const perMm = paper.width / 420;
  expect(Math.abs((box.x + box.width / 2 - paper.x) / perMm - before.layout.isometric![0])).toBeLessThan(1);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 - 20 * perMm, box.y + box.height / 2, { steps: 8 });
  await page.mouse.up();
  const x = Number(await coord(page, "Isometric", "x").inputValue());
  expect(x % 5).toBe(0);
  expect(Math.abs(x - (before.layout.isometric![0] - 20))).toBeLessThanOrEqual(3);
  // Down with the keys: 5 mm and 1 mm.
  const y = Number(await coord(page, "Isometric", "y").inputValue());
  await iso.focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Shift+ArrowDown");
  await expect(coord(page, "Isometric", "y")).toHaveValue(String(Number((y - 6).toFixed(2))));
  await page.getByTestId("view-left").getByRole("checkbox", { name: "On the sheet" }).uncheck();
  await expect(yourChanges(page)).toContainText("Left: hidden");
  await applied(page);
  const after = await read();
  expect(after.revision.number).toBe(2);
  expect(after.layout.isometric).toEqual([x, Number((y - 6).toFixed(2))]);
  expect(after.layout.left).toBeUndefined();
  expect(after.layout.front).toEqual(before.layout.front); // what was not named stays exactly
  // Another scale, and the hidden view again.
  await page.getByRole("link", { name: "Edit drawing" }).click();
  await page.getByTestId("view-left").getByRole("checkbox", { name: "On the sheet" }).check();
  await page.getByLabel("Scale").selectOption("1:2");
  await expect(page.getByTestId("not-judged")).toBeVisible();
  await applied(page);
  await expect(preview(page)).toHaveAccessibleName(/scale 1:2.*left/);
});

test("editor: an overlap is marked, the server refuses it, and the entry stays", async ({ page }) => {
  await signIn(page, world.owner);
  await openEditor(page, "plate_drw");
  await expect(frameOf(page, "Front")).toBeVisible();
  await coord(page, "Isometric", "x").fill(await coord(page, "Front", "x").inputValue());
  await coord(page, "Isometric", "y").fill(await coord(page, "Front", "y").inputValue());
  await expect(page.getByTestId("may-refuse")).toBeVisible();
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("The front and isometric views overlap. Move one of them, or let the app place it.");
  await expect(coord(page, "Isometric", "x")).toHaveValue(await coord(page, "Front", "x").inputValue());
});

test("editor: 409 when someone else saved first; the edits go on top of the new revision", async ({ page }) => {
  const headers = await bearer(page, world.owner);
  await draw(page.request, headers, world.project, "plate", { drawing_name: "both_drw" });
  const base = `/api/v1/projects/${world.project}`;
  await signIn(page, world.owner);
  await openEditor(page, "both_drw");
  await page.getByLabel("Material").fill("S235");
  const now = await (await page.request.get(`${base}/documents/both_drw/sheet`, { headers })).json();
  const other = await page.request.put(`${base}/documents/both_drw/layout`, { headers, data: { base_revision_id: now.revision.id, title_block: { revision: "B" } } });
  expect(other.status(), await other.text()).toBe(202);
  const { job_id } = await other.json();
  await expect.poll(async () => (await (await page.request.get(`${base}/jobs/${job_id}`, { headers })).json()).status, { timeout: 20_000 }).toBe("completed");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByTestId("conflict")).toContainText("your changes are kept");
  await page.getByRole("button", { name: "Load the new revision" }).click();
  await expect(page.getByTestId("rebased")).toContainText("r0002");
  await expect(page.getByLabel("Material")).toHaveValue("S235");
  await expect(page.getByLabel("Revision", { exact: true })).toHaveValue("B");
  await applied(page);
  const table = page.getByRole("table", { name: "Title block" });
  await expect(table).toContainText("S235");
  await expect(table.getByRole("row", { name: "Revision B" })).toBeVisible();
});

test("editor: a viewer has no button and no form", async ({ page }) => {
  await signIn(page, world.viewer);
  await open(page, "plate_drw");
  await expect(preview(page)).toBeVisible();
  await expect(page.getByRole("link", { name: "Edit drawing" })).toHaveCount(0);
  await openEditor(page, "plate_drw");
  await expect(page.getByText("Your role can look at drawings but not change them.")).toBeVisible();
});

for (const theme of ["light", "dark"] as const) {
  test(`editor: axe, 1280 and 390 px, nothing to drag on the narrow one, ${theme}`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem("cadstudio.theme", t), theme);
    await signIn(page, world.owner);
    const look = async (name: string) => {
      await fontsReady(page);
      for (const width of [1280, 390]) {
        await page.setViewportSize({ width, height: 900 });
        await expect(page.locator("button.sheet-frame")).toHaveCount(width === 390 ? 0 : 4);
        await expect(page.locator(".sheet-frame")).toHaveCount(4);
        expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), `${name}: overflow at ${width}`).toBe(false);
        const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
        expect(result.violations.map((v) => `${name} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
        if (process.env.CADSTUDIO_SHOTS) {
          await page.setViewportSize({ width, height: 4000 });
          await page.locator(".page").screenshot({ path: resolve(process.env.CADSTUDIO_SHOTS, `editor-${name}-${theme}-${width}.png`) });
        }
        if (BASELINES.includes(`editor-${name}`)) await baseline(page, page.locator(".page"), `editor-${name}`, theme, width);
      }
      await page.setViewportSize({ width: 1280, height: 900 });
    };
    await openEditor(page, "plate_drw");
    await expect(frameOf(page, "Front")).toBeVisible();
    await look("1-open");
    await coord(page, "Isometric", "x").fill(await coord(page, "Front", "x").inputValue());
    await look("2-marked");
    await page.getByRole("button", { name: "Undo all changes" }).click();
    await frameOf(page, "Isometric").focus();
    await page.keyboard.press("ArrowLeft");
    await page.keyboard.press("ArrowDown");
    await page.getByLabel("Material").fill("S235JR");
    // The answers for the pictures are samples: a conflict, then a job that stands still.
    await page.route("**/layout", (route) => route.fulfill({ status: 409, json: { error: { code: "CONFLICT", message: "Sample.", retryable: false } } }));
    await page.getByRole("button", { name: "Apply", exact: true }).click();
    await expect(page.getByTestId("conflict")).toBeVisible();
    await look("3-conflict");
    await page.unroute("**/layout");
    await page.route("**/layout", (route) => route.fulfill({ status: 202, json: { job_id: "job_sample", drawing_name: "plate_drw", base_revision_id: "", placed_again: [], warnings: [{ code: "DIMENSIONS_REGROUPED", message: "Sample: this drawing was made before grouped hole callouts. The new revision shows equal holes as one callout." }] } }));
    await page.routeWebSocket(/\/ws\/jobs\/job_sample/, (ws) => { ws.onMessage(() => ws.send(JSON.stringify({ job_id: "job_sample", sequence: 1, type: "progress", timestamp: "", payload: { node: "views", status: "running", step: 4, steps: 11 } }))); });
    await page.getByRole("button", { name: "Load the new revision" }).click();
    await page.getByRole("button", { name: "Apply", exact: true }).click();
    await expect(page.getByTestId("wizard-progress")).toContainText("Step 4 of 11");
    await look("4-progress");
  });
}

// ---- web step 6: the whole flow in one piece ------------------------------------------------------------------------
test("whole flow: create, look, move, apply, export and read the PDF, then the part changes; axe on the way", async ({ page }) => {
  const headers = await bearer(page, world.owner);
  const part = await page.request.post(`/api/v1/projects/${world.project}/documents/flow/import`, { data: fcstd(), headers: { ...headers, "Content-Type": "application/octet-stream" } });
  expect(part.status(), await part.text()).toBe(201);
  const axe = async (where: string) => {
    const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(result.violations.map((v) => `${where} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
  };
  await signIn(page, world.owner);
  await open(page, "flow");
  await page.getByRole("link", { name: "Create drawing" }).click();
  for (const n of [2, 3, 4, 5]) await nextStep(page, n);
  await fillTexts(page);
  await nextStep(page, 6);
  await page.getByRole("button", { name: "Create drawing" }).click();
  await expect(page).toHaveURL(/\/documents\/flow_drw$/, { timeout: 20_000 });
  await shownSafely(page);
  await axe("drawing");
  await page.getByRole("link", { name: "Edit drawing" }).click();
  await frameOf(page, "Isometric").focus();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowLeft");
  await page.getByLabel("Material").fill("S235JR");
  await expect(yourChanges(page).getByRole("listitem")).toHaveCount(2);
  await expect(yourChanges(page)).toContainText('Material: from empty to "S235JR"');
  await axe("editor");
  await applied(page);
  await shownSafely(page);
  const file = await save(page, "PDF");
  expect(file.name).toBe("flow_drw_r0002.pdf");
  const text = file.bytes.toString("latin1");
  for (const words of ["Mounting plate", "SAMPLE-002", "S235JR", "120.00", "80.00"]) expect(text).toContain(words);
  // The part changes: the drawing says so, and so does the export.
  const changed = await page.request.post(`${API}/__test/revise`, { data: { project: world.project, document: "flow", change: true } });
  expect(changed.status(), await changed.text()).toBe(200);
  await page.reload();
  await expect(page.getByTestId("stale")).toContainText("The part flow changed after this drawing was made.");
  await page.getByRole("button", { name: "Export PDF" }).click();
  await expect(page.getByRole("list", { name: "Warnings for the PDF file" })).toContainText("DRAWING_SOURCE_CHANGED");
  await axe("stale");
});
