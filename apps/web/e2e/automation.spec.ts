import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fontsReady } from "./support";

// F27 flows against the real API (tests/e2e/web_backend.py). Its stub adapter always measures a 120 x 80 x 10 block, so a run
// with other dimensions fails validation there: the batch test uses that to show a failing item. Real geometry is proven on FreeCAD.
test.use({ reducedMotion: "reduce", viewport: { width: 1280, height: 1400 } });

const PASSWORD = "correct horse battery";
const DEFINITION = JSON.parse(readFileSync(new URL("./fixtures/plate.workflow.json", import.meta.url), "utf8"));
let n = 0;

async function account(request: APIRequestContext, name: string) {
  const email = `${name}${Date.now()}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: name } });
  return email;
}
const login = async (request: APIRequestContext, email: string) =>
  (await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json()) as { access_token: string; refresh_token: string };

async function seed(request: APIRequestContext) {
  const owner = await account(request, "owner");
  const engineer = await account(request, "engineer");
  const tokens = await login(request, owner);
  const headers = { Authorization: `Bearer ${tokens.access_token}` };
  const added = await request.post("/api/v1/organization/members", { data: { email: engineer, role: "engineer" }, headers });
  expect(added.status(), await added.text()).toBe(201);
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Automation" }, headers })).json()).id as string;
  const created = await request.post(`/api/v1/projects/${project}/workflows`, { data: { definition: DEFINITION }, headers });
  expect(created.status(), await created.text()).toBe(201);
  return { project, workflow: (await created.json()).id as string, owner, engineer, headers };
}

/** A fresh sign-in per page: refresh tokens are single use. */
async function open(page: Page, request: APIRequestContext, email: string, theme: "light" | "dark", path: string) {
  const { refresh_token } = await login(request, email);
  await page.addInitScript(([token, mode]) => {
    if (sessionStorage.getItem("seeded")) return;
    localStorage.setItem("cadstudio.refresh", token as string);
    localStorage.setItem("cadstudio.theme", mode as string);
    sessionStorage.setItem("seeded", "1");
  }, [refresh_token, theme]);
  await page.goto(path);
  await fontsReady(page);
}

const axe = async (page: Page, label: string) => {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations, `${label}: ${results.violations.map((v) => `${v.id} ${v.nodes[0]?.html.slice(0, 80)}`).join("; ")}`).toEqual([]);
};

test("a workflow runs with new values after a check and an approval", async ({ page, request }) => {
  const w = await seed(request);
  await open(page, request, w.owner, "light", `/projects/${w.project}/workflows`);
  await expect(page.getByRole("table", { name: "Workflows" })).toBeVisible();
  await axe(page, "workflows list");
  await page.getByRole("link", { name: "Mounting plate" }).click();
  await page.getByLabel(/Plate thickness/).fill("500"); // out of bounds
  await page.getByRole("button", { name: "Check plan" }).click();
  await expect(page.getByText("At most 100 mm.")).toBeVisible();
  await page.getByLabel(/Plate thickness/).fill("10"); // the others stay blank: the workflow's own defaults apply
  await page.getByLabel("New document name (optional)").fill("plate_copy");
  await page.getByRole("button", { name: "Check plan" }).click();
  const check = page.getByRole("region", { name: "Plan check" });
  await expect(check).toContainText("Can run");
  await expect(check).toContainText("plate_copy");
  await axe(page, "workflow page");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await expect(page.getByRole("region", { name: "Approval" })).toContainText("plate_copy");
  for (const name of ["Plate length", "Plate width", "Hole diameter", "Hole edge offset"]) await page.getByRole("checkbox", { name: new RegExp(`^Confirm ${name} `, "i") }).check(); // the blank ones are assumed (D-101)
  await page.getByRole("button", { name: "Approve and run" }).click();
  await expect(page.getByTestId("run-status")).toHaveText("Completed");
});

for (const theme of ["light", "dark"] as const) {
  test(`a batch needs the item count typed; a failing item does not stop the others (${theme})`, async ({ page, request }) => {
    const w = await seed(request);
    await open(page, request, w.owner, theme, `/projects/${w.project}/batches/new?workflow=${w.workflow}`);
    await page.getByLabel("Or paste a table (first line: parameter ids)").fill("plate_length\tplate_width\n120\t80\n130\t80\n120\t80");
    await page.getByRole("button", { name: "Use pasted table" }).click();
    await expect(page.getByLabel("Plate length, item 3")).toHaveValue("120");
    await page.getByLabel("Plate length, item 2").fill("5"); // below the minimum of 20
    await page.getByRole("button", { name: "Create batch" }).click();
    await expect(page.getByText("At least 20 mm.")).toBeVisible();
    await page.getByLabel("Plate length, item 2").fill("130"); // valid, but the stub measures 120: this item fails validation
    await axe(page, `new batch ${theme}`);
    await page.getByRole("button", { name: "Create batch" }).click();
    await expect(page.getByTestId("batch-status")).toHaveText("Waiting for confirmation");
    await axe(page, `batch awaiting ${theme}`);

    await page.getByRole("button", { name: "Confirm batch" }).click();
    const confirm = page.getByRole("button", { name: "Confirm and run" });
    await expect(confirm).toBeDisabled();
    await page.getByLabel("Number of items").fill("2");
    await expect(confirm).toBeDisabled();
    await page.getByLabel("Number of items").fill("3");
    await expect(confirm).toBeEnabled();
    await confirm.click();
    await expect(page.getByTestId("batch-status")).toHaveText("Completed with errors", { timeout: 30_000 });
    await expect(page.getByTestId("batch-progress")).toContainText("3 of 3 finished · 1 failed");
    const rows = page.getByRole("table", { name: "Batch items" }).getByRole("row");
    await expect(rows.nth(1)).toContainText("Completed");
    await expect(rows.nth(2)).toContainText("Failed");
    await expect(rows.nth(2)).toContainText("did not match the plan");
    await expect(rows.nth(3)).toContainText("Completed");
    await axe(page, `batch finished ${theme}`);
  });
}

test("an engineer sees a batch but cannot confirm it", async ({ page, request }) => {
  const w = await seed(request);
  const made = await request.post(`/api/v1/projects/${w.project}/batches`, { headers: w.headers, data: { workflow_id: w.workflow, items: [{ values: {} }, { values: { plate_length: 130 } }] } });
  expect(made.status(), await made.text()).toBe(201);
  const batch = (await made.json()).id as string;
  await open(page, request, w.engineer, "light", `/projects/${w.project}/batches/${batch}`);
  await expect(page.getByTestId("batch-status")).toHaveText("Waiting for confirmation");
  await expect(page.getByRole("button", { name: "Confirm batch" })).toHaveCount(0);
  await expect(page.getByText("Engineers cannot")).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel batch" })).toBeVisible();
});
