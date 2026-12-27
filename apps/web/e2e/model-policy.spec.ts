import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// F36 against the real API (tests/e2e/web_backend.py). The "cloud" model is scripted there; nothing leaves the machine.
test.use({ reducedMotion: "reduce" });

const PASSWORD = "correct horse battery";
const PLATE = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";
let n = 0;

async function account(request: APIRequestContext, name: string) {
  const email = `${name}${Date.now()}${n++}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: name } });
  return { email, login: await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json() };
}

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByLabel("Describe a part or a change")).toBeVisible();
}

async function world(request: APIRequestContext) {
  const owner = await account(request, "ada");
  const headers = { Authorization: `Bearer ${owner.login.access_token}` };
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Plates" }, headers })).json()).id as string;
  const member = async (role: string) => {
    const who = await account(request, role);
    expect((await request.post("/api/v1/organization/members", { data: { email: who.email, role }, headers })).status()).toBe(201);
    return who.email;
  };
  return { owner: owner.email, project, headers, member };
}

const pick = (page: Page, project: string) => page.addInitScript((id) => localStorage.setItem("cadstudio.project", id), project);

test("an owner chooses a cloud model, an engineer sees it, a used-up budget says so", async ({ page, browser, request }) => {
  const w = await world(request);
  const engineer = await w.member("engineer");
  await pick(page, w.project);
  await signIn(page, w.owner);
  await page.goto("/settings");
  await page.getByRole("tab", { name: "Model" }).click();
  await expect(page.getByTestId("project-model")).toContainText("Local model");
  await page.getByRole("combobox", { name: "Model" }).selectOption("cloud");
  const save = page.getByRole("button", { name: "Save model" });
  await expect(save).toBeDisabled();
  await page.getByLabel(/Daily budget/).fill("1");
  await page.getByRole("checkbox").check();
  await save.click();
  await expect(page.getByTestId("project-model")).toContainText("Cloud model");
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(result.violations.map((v) => `${theme} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
  }

  const other = await (await browser.newContext()).newPage();
  await pick(other, w.project);
  await signIn(other, engineer);
  await expect(other.getByLabel("Model: cloud")).toBeVisible();
  await other.getByLabel("Describe a part or a change").fill(PLATE);
  await other.getByRole("button", { name: "Send" }).click();
  await expect(other.getByTestId("used-model")).toContainText(/cloud-test · cloud model · \$0\.0/);

  await page.getByLabel(/Daily budget/).fill("0.01");
  await save.click();
  await expect(page.getByTestId("spent")).toContainText("of $0.0100");
  await other.goto("/");
  await other.getByLabel("Describe a part or a change").fill(PLATE);
  await other.getByRole("button", { name: "Send" }).click();
  await expect(other.getByRole("alert")).toContainText("daily model budget");

  await page.reload();
  await page.getByRole("tab", { name: "Model" }).click();
  await expect(page.getByRole("table", { name: "Model usage" })).toContainText("cloud-test");
});

test("a viewer sees no model settings and no usage", async ({ page, request }) => {
  const w = await world(request);
  const viewer = await w.member("viewer");
  await pick(page, w.project);
  await signIn(page, viewer);
  await page.goto("/settings");
  await page.getByRole("tab", { name: "Model" }).click();
  await expect(page.getByTestId("model-info")).toBeVisible();
  await expect(page.getByRole("form", { name: "Model of this project" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: /^Usage/ })).toHaveCount(0);
});
