import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// F18 primary flows against the real API (tests/e2e/web_backend.py): real auth, roles, revisions, jobs and audit rows.
test.use({ reducedMotion: "reduce" });

const API = "http://127.0.0.1:8765";
const PASSWORD = "correct horse battery";
let n = 0;

interface Session { access: string; refresh: string }

async function account(request: APIRequestContext, name: string): Promise<{ email: string; session: Session }> {
  const email = `${name.toLowerCase()}${Date.now()}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: name } });
  const login = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  return { email, session: { access: login.access_token, refresh: login.refresh_token } };
}

const auth = (s: Session) => ({ Authorization: `Bearer ${s.access}` });

function fcstd(): Buffer {
  // A stored-only zip with one entry, the smallest file that passes the API's content check.
  const name = Buffer.from("Document.xml");
  const body = Buffer.from("<Document/>");
  const crc = crc32(body);
  const local = Buffer.concat([Buffer.from([0x50, 0x4b, 3, 4, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), le32(crc), le32(body.length), le32(body.length), le16(name.length), le16(0), name, body]);
  const central = Buffer.concat([Buffer.from([0x50, 0x4b, 1, 2, 20, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), le32(crc), le32(body.length), le32(body.length), le16(name.length), le16(0), le16(0), le16(0), le16(0), le32(0), le32(0), name]);
  const end = Buffer.concat([Buffer.from([0x50, 0x4b, 5, 6, 0, 0, 0, 0, 1, 0, 1, 0]), le32(central.length), le32(local.length), le16(0)]);
  return Buffer.concat([local, central, end]);
}
const le16 = (v: number) => Buffer.from([v & 255, (v >> 8) & 255]);
const le32 = (v: number) => Buffer.from([v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255]);
function crc32(buf: Buffer): number {
  let c = ~0;
  for (const b of buf) {
    c ^= b;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  return ~c >>> 0;
}

const JOB_TEXT = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";
const JOB_NAME = /^Create a mounting plate 120 × 80 × 10 mm/; // a long text is shortened in a list

interface World { project: string; owner: Session; viewer: Session; ownerEmail: string; viewerEmail: string; job: string }

/** Owner with a project, document `plate` (r0001, r0002 with a report), a waiting job; plus a viewer in the same organization. */
async function seed(request: APIRequestContext): Promise<World> {
  const owner = await account(request, "Ada");
  const viewer = await account(request, "Vic");
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Plates" }, headers: auth(owner.session) })).json()).id as string;
  const imported = await request.post(`/api/v1/projects/${project}/documents/plate/import`, { data: fcstd(), headers: { ...auth(owner.session), "Content-Type": "application/octet-stream" } });
  expect(imported.status(), await imported.text()).toBe(201);
  await request.post(`${API}/__test/revise`, {
    data: { project, document: "plate", report: { status: "pass", checks: [{ id: "bbox_x", expected: 120, measured: 120, unit: "mm", status: "pass" }] } },
  });
  const added = await request.post("/api/v1/organization/members", { data: { email: viewer.email, role: "viewer" }, headers: auth(owner.session) });
  expect(added.status(), await added.text()).toBe(201);
  const job = await request.post(`/api/v1/projects/${project}/jobs`, { data: { text: JOB_TEXT }, headers: auth(owner.session) });
  expect(job.status()).toBe(202);
  return { project, owner: owner.session, viewer: viewer.session, ownerEmail: owner.email, viewerEmail: viewer.email, job: (await job.json()).id };
}

/** A fresh sign-in per test: refresh tokens are single use, so a shared one would be revoked as a replay. */
async function signInAs(page: Page, email: string) {
  const login = await (await page.request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  await page.addInitScript((refresh) => { if (!sessionStorage.getItem("seeded")) { localStorage.setItem("cadstudio.refresh", refresh); sessionStorage.setItem("seeded", "1"); } }, login.refresh_token as string);
}

let world: World;
test.beforeAll(async ({ playwright }) => {
  const request = await playwright.request.newContext({ baseURL: "http://127.0.0.1:4173" });
  world = await seed(request);
  await request.dispose();
});

test("dashboard shows the project, its document, its job and system health", async ({ page }) => {
  await signInAs(page, world.ownerEmail);
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Welcome back, Ada");
  await expect(page.getByTestId("health")).toHaveText("System ready");
  await expect(page.getByRole("region", { name: "Recent projects" }).getByRole("link", { name: "Plates" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Recent documents" }).getByRole("link", { name: "plate" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Recent jobs" }).getByRole("link", { name: JOB_NAME })).toBeVisible();
  await page.getByRole("region", { name: "Recent documents" }).getByRole("link", { name: "plate" }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${world.project}/documents/plate`));
});

test("projects: list, create, open, sidebar switcher, import a document", async ({ page }) => {
  await signInAs(page, world.ownerEmail);
  await page.goto("/projects");
  await expect(page.getByRole("link", { name: "Plates" }).first()).toBeVisible();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Project name").fill("Brackets");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByText("Created project", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "Brackets" })).toBeVisible();
  await expect(page.getByText("No documents yet.")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Brackets" })).toHaveAttribute("aria-current", "page");

  await page.getByRole("button", { name: "Import document" }).click();
  await page.getByLabel("FreeCAD file (.FCStd)").setInputFiles({ name: "my part.FCStd", mimeType: "application/octet-stream", buffer: fcstd() });
  await expect(page.getByLabel("Document name")).toHaveValue("my_part");
  await page.getByRole("button", { name: "Import", exact: true }).click();
  await expect(page.getByRole("link", { name: "my_part" })).toBeVisible();
});

test("Open a STEP file opens the import of the current project; the project links mark the current page", async ({ page }) => {
  await signInAs(page, world.ownerEmail);
  await page.addInitScript((id) => { if (!localStorage.getItem("cadstudio.project")) localStorage.setItem("cadstudio.project", id); }, world.project);
  await page.goto("/");
  await expect(page.getByTestId("composer-project")).toHaveText("Project: Plates");
  await page.getByRole("button", { name: "Open a STEP file" }).click();
  await expect(page.getByRole("dialog", { name: "Import a document" })).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/projects/${world.project}$`));
  await page.keyboard.press("Escape");
  const links = page.getByRole("navigation", { name: "Project sections" });
  await expect(links.getByRole("link", { name: "Documents" })).toHaveAttribute("aria-current", "page");
  for (const [name, path] of [["Jobs", "jobs"], ["Workflows", "workflows"], ["Batches", "batches"], ["Knowledge", "knowledge"], ["Activity", "audit"]]) {
    await links.getByRole("link", { name }).focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/${path}$`));
    await expect(links.locator("[aria-current]")).toHaveText([name!]);
  }
});

test("a viewer who chooses Open a STEP file reads why it is not possible", async ({ page }) => {
  await signInAs(page, world.viewerEmail);
  await page.addInitScript((id) => localStorage.setItem("cadstudio.project", id), world.project);
  await page.goto("/");
  await expect(page.getByTestId("composer-project")).toHaveText("Project: Plates");
  await page.getByRole("button", { name: "Open a STEP file" }).click();
  await expect(page.getByText("Your role in this project does not allow importing files.")).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("revisions: list, compare, roll back by keyboard with the name typed", async ({ page }) => {
  await signInAs(page, world.ownerEmail);
  await page.goto(`/projects/${world.project}/documents/plate`);
  const table = page.getByRole("table", { name: "Revisions" });
  await expect(table.getByTestId("rev-1")).toBeVisible();
  await expect(table.getByTestId("rev-2")).toContainText("Current");
  // r0002 holds a stored report, r0001 none: the comparison shows the check as changed
  const diff = page.getByTestId("diff");
  await expect(diff).toContainText("r0001");
  await expect(diff).toContainText("Parameter values are not recorded per revision");
  await expect(diff.getByRole("row", { name: /Length \(X\)/ })).toContainText("Changed");

  await page.getByRole("button", { name: "Roll back to r0001" }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Roll back to r0001" });
  const confirm = dialog.getByRole("button", { name: "Roll back", exact: true });
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Document name").fill("plat");
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Document name").fill("plate");
  await confirm.click();
  await expect(page.getByText("Rolled back to r0001", { exact: true })).toBeVisible();
  await expect(table.getByTestId("rev-3")).toContainText("Rolled back");
  await expect(table.getByTestId("rev-3")).toContainText("Current");
  await expect(table.getByRole("button", { name: "Roll back to r0003" })).toHaveCount(0); // the current revision has no rollback
});

test("jobs: live status, log, cancel with confirmation", async ({ page }) => {
  await signInAs(page, world.ownerEmail);
  await page.goto(`/projects/${world.project}/jobs`);
  const row = page.getByRole("row", { name: /Create a mounting plate/ });
  await expect(row.getByText("Waiting for your answer")).toBeVisible();
  await row.getByRole("link", { name: JOB_NAME }).click();
  await expect(page.getByText(JOB_TEXT)).toBeVisible();
  await expect(page.getByTestId("job-status")).toHaveText("Waiting for your answer");
  await expect(page.getByTestId("job-log")).toContainText("Queued");
  await page.getByRole("button", { name: /^Cancel job: Create a mounting plate/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel job" }).click();
  await expect(page.getByTestId("job-status")).toHaveText("Cancelled");
  await expect(page.getByRole("button", { name: /^Cancel job/ })).toHaveCount(0);
});

test("activity: audit events with filters", async ({ page }) => {
  await signInAs(page, world.ownerEmail);
  await page.goto(`/projects/${world.project}/audit`);
  await expect(page.getByRole("table", { name: "Audit events" })).toBeVisible();
  await page.getByLabel("What happened").selectOption("Rolled back a document");
  await page.getByLabel("Who").selectOption("Vic");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByText("No events match.")).toBeVisible();
  await page.getByLabel("What happened").selectOption("Other / unknown");
  await page.getByLabel("Who").selectOption("Everyone");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByTestId("search-state")).toHaveText(/^The search is complete/); // the real server hands out the whole log
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(page.getByRole("table", { name: "Audit events" })).toBeVisible();
});

test("settings: theme, CAD systems, model privacy, diagnostics and members", async ({ page }) => {
  await signInAs(page, world.ownerEmail);
  await page.goto("/settings");
  await page.getByRole("radio", { name: "Dark" }).check();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await page.getByRole("tab", { name: "Advanced" }).click();
  await page.getByRole("button", { name: "Check capabilities of Simulated CAD" }).click();
  await expect(page.getByTestId("caps-mock")).toContainText("export");

  await page.getByRole("tab", { name: "Model" }).click();
  await expect(page.getByTestId("model-info")).toContainText(/Local model|Cloud model/);

  await page.getByRole("tab", { name: "Advanced" }).click();
  await expect(page.getByRole("table", { name: "Environment checks" })).toBeVisible({ timeout: 30_000 });

  await page.getByRole("tab", { name: "Organization" }).click();
  await expect(page.getByRole("table", { name: "Members" })).toContainText(world.viewerEmail);
  const extra = await account(page.request, "Eve");
  await page.getByLabel("E-mail of an existing account").fill(extra.email);
  await page.getByRole("button", { name: "Add member" }).click();
  await expect(page.getByRole("table", { name: "Members" })).toContainText(extra.email);
});

test("a viewer sees no destructive action anywhere", async ({ page }) => {
  await signInAs(page, world.viewerEmail);
  await page.goto("/projects");
  await expect(page.getByRole("link", { name: "Plates" }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "New project" })).toHaveCount(0); // viewer's own organization is irrelevant here: no project of theirs lets them create
  await page.goto(`/projects/${world.project}`);
  await expect(page.getByRole("heading", { level: 1, name: "Plates" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Import document" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Activity" })).toHaveCount(0);

  await page.goto(`/projects/${world.project}/documents/plate`);
  await expect(page.getByTestId("rev-1")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Roll back/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Download r0001" })).toBeVisible(); // reading and downloading stay

  await page.goto(`/projects/${world.project}/jobs`);
  await expect(page.getByRole("row", { name: /Create a mounting plate/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Cancel job/ })).toHaveCount(0);

  await page.goto(`/projects/${world.project}/audit`);
  await expect(page.getByRole("alert")).toContainText("Your role does not allow reading the audit log");
});

test("a new user: opening the home page creates no project, the first message does", async ({ page, request }) => {
  const email = `new-${Date.now()}@example.com`;
  expect((await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: "New" } })).ok()).toBe(true);
  const { access_token } = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  const names = async () => ((await (await request.get("/api/v1/projects", { headers: { Authorization: `Bearer ${access_token}` } })).json()).items as { name: string }[]).map((p) => p.name);
  await signInAs(page, email);
  await page.goto("/");
  await expect(page.getByText("No projects yet. Describe a part to create the first one.")).toBeVisible();
  await expect(page.getByText("Simulated CAD")).toBeVisible(); // the app has finished asking the server
  await page.getByRole("button", { name: "Open a STEP file" }).click();
  await expect(page.getByText(/A STEP file is imported into a project/)).toBeVisible();
  await page.getByRole("link", { name: "New chat" }).click();
  expect(await names()).toEqual([]);
  await page.getByLabel("Describe a part or a change").fill("Create a mounting plate 120 x 80 x 10 mm");
  await page.getByLabel("Describe a part or a change").press("Enter");
  await expect(page.getByTestId("composer-project")).toHaveText("Project: My designs");
  expect(await names()).toEqual(["My designs"]);
});
