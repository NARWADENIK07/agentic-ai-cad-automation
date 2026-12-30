import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { fontsReady } from "./support";

// F21 flow against the real API (tests/e2e/web_backend.py): stub adapter with a scripted plate, scripted model, real auth, revisions and change requests.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 1800 } });

const PASSWORD = "correct horse battery";
const REQUEST = "In document plate set the hole diameter to 10 mm.";
let n = 0;

function fcstd(): Buffer {
  // The smallest zip that passes the API's content check (one stored entry).
  const name = Buffer.from("Document.xml");
  const body = Buffer.from("<Document/>");
  const le16 = (v: number) => Buffer.from([v & 255, (v >> 8) & 255]);
  const le32 = (v: number) => Buffer.from([v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255]);
  let c = ~0;
  for (const b of body) {
    c ^= b;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  const crc = ~c >>> 0;
  const local = Buffer.concat([Buffer.from([0x50, 0x4b, 3, 4, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), le32(crc), le32(body.length), le32(body.length), le16(name.length), le16(0), name, body]);
  const central = Buffer.concat([Buffer.from([0x50, 0x4b, 1, 2, 20, 0, 20, 0, 0, 0, 0, 0, 0, 0, 0, 0]), le32(crc), le32(body.length), le32(body.length), le16(name.length), le16(0), le16(0), le16(0), le16(0), le32(0), le32(0), name]);
  const end = Buffer.concat([Buffer.from([0x50, 0x4b, 5, 6, 0, 0, 0, 0, 1, 0, 1, 0]), le32(central.length), le32(local.length), le16(0)]);
  return Buffer.concat([local, central, end]);
}

/** A user with a project that holds the document `plate` (revision 1). Returns what a page needs to sign in. */
async function seed(request: APIRequestContext) {
  const email = `chg${Date.now()}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: "Ada" } });
  const login = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  const headers = { Authorization: `Bearer ${login.access_token}` };
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Plates" }, headers })).json()).id as string;
  const imported = await request.post(`/api/v1/projects/${project}/documents/plate/import`, { data: fcstd(), headers: { ...headers, "Content-Type": "application/octet-stream" } });
  expect(imported.status(), await imported.text()).toBe(201);
  return { project, refresh: login.refresh_token as string };
}

async function open(page: Page, refresh: string, theme: "light" | "dark", path: string) {
  // Refresh tokens are single use: seed the session once, later navigations keep what the app stored.
  await page.addInitScript(([token, mode]) => {
    if (sessionStorage.getItem("seeded")) return;
    localStorage.setItem("cadstudio.refresh", token as string);
    localStorage.setItem("cadstudio.theme", mode as string);
    sessionStorage.setItem("seeded", "1");
  }, [refresh, theme]);
  await page.goto(path);
  await fontsReady(page);
}

const axe = async (page: Page, label: string) => {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations, `${label}: ${results.violations.map((v) => `${v.id} ${v.nodes[0]?.html.slice(0, 80)}`).join("; ")}`).toEqual([]);
};

for (const theme of ["light", "dark"] as const) {
  test(`parameter change: impact report in the plan, approval applies a linked revision, history shows the report (${theme})`, async ({ page, request }) => {
    const { project, refresh } = await seed(request);
    await open(page, refresh, theme, "/");
    await page.getByLabel("Describe a part or a change").fill(REQUEST);
    await page.getByLabel("Describe a part or a change").press("Enter");

    // the plan is the impact report, measured on a copy
    const plan = page.getByRole("region", { name: "Plan" });
    await expect(plan).toBeVisible();
    await expect(plan.getByText("Changes an existing document")).toBeVisible();
    const impact = plan.getByTestId("impact-report");
    await expect(impact.getByTestId("impact-change")).toHaveText("holes_sketch.diameter: 8.00 mm → 10.00 mm");
    await expect(impact.getByRole("row", { name: /Volume/ })).toContainText("−1131.0 mm³");
    await expect(impact.getByText("2 features affected, no problem found.")).toBeVisible();
    await impact.getByText("Show details").click();
    await expect(impact.getByRole("table", { name: "Features without a problem" }).getByRole("row")).toHaveCount(3);
    await impact.getByText("Show details").click(); // closed again, as in the picture
    await page.mouse.move(0, 0);
    await expect(impact.getByRole("table", { name: "Holes before and after" }).getByRole("row", { name: /Hole 1/ })).toContainText("Size changed");
    await expect(impact.getByRole("list", { name: "Downstream" }).getByText("Not analyzed", { exact: true })).toHaveCount(4);
    await expect(plan.getByText(/approval is always required/)).toBeVisible();
    await expect(page.getByTestId("announcer")).toHaveText("The plan is ready. Review it, then approve it to run.");
    await expect(plan).toHaveScreenshot(`impact-plan-${theme}.png`);
    await axe(page, `impact plan ${theme}`);

    // nothing is applied before approval: the document still has one revision
    const before = await (await page.request.get(`/api/v1/projects/${project}/documents/plate/revisions`, { headers: { Authorization: `Bearer ${await token(page)}` } })).json();
    expect(before.items).toHaveLength(1);

    await plan.getByRole("button", { name: "Approve and run" }).click();
    const validation = page.getByRole("region", { name: "Validation" });
    await expect(validation).toBeVisible();
    await expect(validation.getByTestId("change-applied")).toContainText("holes_sketch.diameter from 8.00 mm to 10.00 mm, saved as revision r0002");
    await expect(page.getByRole("log").getByText("Change applied as a new revision and validated.")).toBeVisible();
    await expect(plan.getByTestId("plan-decision")).toHaveText("Approved by you");

    // the document page shows revision 2 as a parameter change with its impact report
    await page.goto(`/projects/${project}/documents/plate`);
    const row = page.getByTestId("rev-2");
    await expect(row).toContainText("Parameter change");
    // times differ on every run and change how the description wraps, so the screenshot sees a fixed one
    await page.route(/\/changes\/chg_[^/]+$/, async (route) => {
      const body = await (await route.fetch()).json();
      await route.fulfill({ json: { ...body, decided_at: "2026-12-15T10:00:00Z" } });
    });
    await row.getByRole("button", { name: "Impact report of r0002" }).click();
    const dialog = page.getByRole("dialog", { name: "Change request" });
    await expect(dialog).toContainText("Applied");
    await expect(dialog.getByText(/Created by Ada, decided by Ada on/)).toBeVisible();
    await expect(dialog.getByTestId("impact-change")).toHaveText("holes_sketch.diameter: 8.00 mm → 10.00 mm");
    await expect(dialog).toHaveScreenshot(`impact-dialog-${theme}.png`);
    await axe(page, `impact dialog ${theme}`);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(page.getByTestId("rev-1")).not.toContainText("Parameter change");
  });
}

test("editing the new value measures again and replaces the plan", async ({ page, request }) => {
  const { refresh } = await seed(request);
  await open(page, refresh, "light", "/");
  await page.getByLabel("Describe a part or a change").fill(REQUEST);
  await page.getByLabel("Describe a part or a change").press("Enter");
  const plan = page.getByRole("region", { name: "Plan" });
  await expect(plan.getByTestId("impact-change")).toHaveText("holes_sketch.diameter: 8.00 mm → 10.00 mm");
  await plan.getByRole("button", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit the new value" });
  await dialog.getByLabel("New value of holes_sketch.diameter").fill("12 mm");
  await dialog.getByRole("button", { name: "Measure again" }).click();
  await expect(page.getByRole("region", { name: "Plan" }).last().getByTestId("impact-change")).toHaveText("holes_sketch.diameter: 8.00 mm → 12.00 mm");
});

test("rejecting leaves the document with one revision", async ({ page, request }) => {
  const { project, refresh } = await seed(request);
  await open(page, refresh, "light", "/");
  await page.getByLabel("Describe a part or a change").fill(REQUEST);
  await page.getByLabel("Describe a part or a change").press("Enter");
  const plan = page.getByRole("region", { name: "Plan" });
  await plan.getByRole("button", { name: "Reject" }).click();
  await expect(plan.getByTestId("plan-decision")).toHaveText("Rejected by you");
  await page.goto(`/projects/${project}/documents/plate`);
  await expect(page.getByRole("table", { name: "Revisions" }).getByRole("row")).toHaveCount(2); // header + revision 1
});

async function token(page: Page): Promise<string> {
  const refresh = await page.evaluate(() => localStorage.getItem("cadstudio.refresh"));
  const pair = await (await page.request.post("/api/v1/auth/refresh", { data: { refresh_token: refresh } })).json();
  await page.evaluate((t) => localStorage.setItem("cadstudio.refresh", t), pair.refresh_token as string);
  return pair.access_token as string;
}
