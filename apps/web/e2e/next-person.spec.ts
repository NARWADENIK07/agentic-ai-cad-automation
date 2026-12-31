import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// F59-NEXT-PERSON on the real API (tests/e2e/web_backend.py, simulated CAD): Ann signs out, Bob signs in, the page is never reloaded.
// It looks at what the pages show. It does not say that nothing of the first person is left in the browser.
test.use({ reducedMotion: "reduce" });
const PASSWORD = "correct horse battery";
const TEXT = "Create a mounting plate 120 × 80 × 10 mm for customer X with four 8 mm holes, equally spaced from the edges.";

async function make(request: APIRequestContext, name: string, chat: boolean) {
  const email = `${name}${Date.now()}${test.info().parallelIndex}@example.com`;
  await request.post("/api/v1/auth/register", { data: { email, password: PASSWORD, display_name: name } });
  const headers = { Authorization: `Bearer ${(await (await request.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).json()).access_token}` };
  if (chat) {
    const project = (await (await request.post("/api/v1/projects", { data: { name: "Secret project" }, headers })).json()).id;
    expect((await request.post(`/api/v1/projects/${project}/requests`, { data: { text: TEXT }, headers })).ok()).toBe(true);
  }
  return { email, headers };
}
async function signIn(page: Page, email: string) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Account" })).toBeVisible();
}
const signOut = async (page: Page) => {
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
};
const side = (page: Page) => page.getByRole("navigation", { name: "Main" });

test("the next person sees no chat, project or message of the first one, and the first one finds them again", async ({ page, request }) => {
  const ann = await make(request, "Ann", true), bob = await make(request, "Bob", false);
  await page.goto("/login");
  await signIn(page, ann.email);
  await side(page).getByRole("link", { name: /customer X/ }).click();
  await expect(page.locator("main").getByText(/customer X/).first()).toBeVisible();
  await signOut(page);
  await signIn(page, bob.email);
  for (const link of [null, "Dashboard", "All projects", "New chat"]) {
    if (link) await side(page).getByRole("link", { name: link }).click();
    await page.waitForLoadState("networkidle");
    await expect.soft(page.getByText(/customer X/), `chat text at ${link ?? "the first page"}`).toHaveCount(0);
    await expect.soft(page.getByText(/Secret project/), `project name at ${link ?? "the first page"}`).toHaveCount(0);
  }
  expect((await (await request.get("/api/v1/projects", { headers: bob.headers })).json()).items).toEqual([]); // looking creates none
  await signOut(page);
  await signIn(page, ann.email);
  await expect(side(page).getByRole("link", { name: /customer X/ })).toBeVisible();
});
