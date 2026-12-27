import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// F58 against the real API (tests/e2e/web_backend.py): the assistant is played with its token over HTTP.
test.use({ reducedMotion: "reduce", permissions: ["clipboard-read", "clipboard-write"] });

const PASSWORD = "correct horse battery";
const PLATE = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";

async function signIn(page: Page, email: string) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("a token is created, copied, used and revoked; the approval card names the assistant", async ({ page, request, browser }) => {
  const email = `ada${Date.now()}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: "Ada" } });
  const { access_token } = await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json();
  const person = { Authorization: `Bearer ${access_token}` };
  // Two projects: the link must open the second one, which is not the one the browser would choose.
  await request.post("/api/v1/projects", { data: { name: "First" }, headers: person });
  const project = (await (await request.post("/api/v1/projects", { data: { name: "Second" }, headers: person })).json()).id as string;

  await page.goto("/login");
  await signIn(page, email);
  await expect(page.getByLabel("Describe a part or a change")).toBeVisible();
  await page.goto("/settings");
  await page.getByRole("tab", { name: "Assistants" }).click();
  await page.getByLabel("Name of the assistant").fill("Claude Desktop");
  await page.getByRole("button", { name: "Create token" }).click();
  await expect(page.getByTestId("new-token")).toContainText("shown only once");
  await page.getByRole("button", { name: "Copy token" }).click();
  const token = await page.evaluate(() => navigator.clipboard.readText());
  expect(token).toMatch(/^cas_/);
  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
    expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze()).violations).toEqual([]);
    expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]); // every rule on the new page
  }
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText(token)).toHaveCount(0);

  const assistant = { Authorization: `Bearer ${token}` };
  const base = `/api/v1/projects/${project}/requests`;
  const made = await (await request.post(base, { data: { text: PLATE }, headers: assistant })).json();
  const view = async () => (await request.get(`${base}/${made.id}`, { headers: assistant })).json();
  await expect.poll(async () => (await view()).awaiting).toBe("clarification");
  await request.post(`${base}/${made.id}/clarifications`, { data: { answers: { hole_edge_offset: "10 mm", hole_reference: "corner" } }, headers: assistant });
  await expect.poll(async () => (await view()).awaiting).toBe("approval");
  expect((await request.post(`${base}/${made.id}/approve`, { data: {}, headers: assistant })).status()).toBe(403);

  // The link in another browser, where nobody is signed in yet.
  const other = await (await browser.newContext()).newPage();
  await other.goto(`/c/${made.conversation_id}?project=${project}`);
  await signIn(other, email);
  await expect(other.getByTestId("proposed-by")).toHaveText("Proposed by assistant: Claude Desktop");
  await expect(other).toHaveURL(new RegExp(`/c/${made.conversation_id}$`));
  await other.getByRole("button", { name: "Approve and run" }).click();
  await expect.poll(async () => (await view()).job_status).toBe("completed");

  await page.getByRole("button", { name: "Revoke Claude Desktop" }).click();
  await expect(page.getByRole("table", { name: "Assistant tokens" })).toContainText("Revoked");
  expect((await request.get("/api/v1/projects", { headers: assistant })).status()).toBe(401);
});
