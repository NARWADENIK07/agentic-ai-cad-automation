import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { fontsReady, mockApi } from "./support";

test.use({ reducedMotion: "reduce" });

const theme = (page: Page) => page.locator("html").getAttribute("data-theme");

test("sign in, shell renders", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill("ada@example.com");
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "What are we designing today?" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create a mounting plate" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open a STEP file" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Change a hole diameter" })).toBeVisible();
  await expect(page.getByText("CAD Studio")).toBeVisible();
});

test("a failed sign-in says what to do next", async ({ page }) => {
  await mockApi(page, { loginError: true });
  await page.goto("/login");
  await page.getByLabel("Email").fill("ada@example.com");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("Email or password is not correct. Check both, then try again.");
  await expect(page.getByRole("alert")).toContainText("cor_test");
});

test("theme toggle cycles light, dark, system and persists", async ({ page }) => {
  await mockApi(page, { signedIn: true, theme: "light" });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await theme(page)).toBe("light");
  await page.getByRole("button", { name: /^Theme: Light/ }).click();
  expect(await theme(page)).toBe("dark");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await theme(page)).toBe("dark"); // persisted per user
  expect(await page.evaluate(() => localStorage.getItem("cadstudio.theme.usr_test"))).toBe("dark");
  await page.getByRole("button", { name: /^Theme: Dark/ }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme-mode", "system");
});

test("system mode follows the operating system", async ({ page }) => {
  await mockApi(page, { signedIn: true, theme: "system" });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await theme(page)).toBe("dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect.poll(() => theme(page)).toBe("light");
});

test("artifact panel opens, shows its tabs and closes with Esc", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.goto("/");
  const toggle = page.getByRole("button", { name: "Show preview" });
  await toggle.click();
  const panel = page.getByRole("complementary", { name: "Artifact panel" });
  await expect(panel).toBeVisible();
  await expect(panel.getByRole("tab")).toHaveText(["Preview", "Feature tree", "Checks", "Files", "History"]);
  await expect(panel.getByRole("tabpanel")).toContainText("Nothing to preview yet");
  await page.keyboard.press("ArrowRight");
  await expect(panel.getByRole("tab", { name: "Feature tree" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(page.getByRole("button", { name: "Show preview" })).toBeFocused();
});

test("sidebar collapses and the panel can be resized with the keyboard", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.goto("/");
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await page.getByRole("button", { name: "Open sidebar" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();

  await page.getByRole("button", { name: "Show preview" }).click();
  const handle = page.getByRole("separator", { name: "Resize preview panel" });
  const before = Number(await handle.getAttribute("aria-valuenow"));
  await handle.focus();
  await page.keyboard.press("ArrowLeft");
  expect(Number(await handle.getAttribute("aria-valuenow"))).toBe(before + 16);
});

test("responsive: icon rail at 1024 px, drawer and full-screen sheet at 390 px", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
  await expect(page.getByText("No projects yet")).toBeHidden();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await page.getByRole("button", { name: "Open sidebar" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  await page.getByRole("link", { name: "New chat" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await page.getByRole("button", { name: "Show preview" }).click();
  const box = await page.getByRole("complementary", { name: "Artifact panel" }).boundingBox();
  expect(box?.width).toBeGreaterThanOrEqual(389);
});

test("no request leaves the origin (fonts and assets are local)", async ({ page, baseURL }) => {
  const external: string[] = [];
  page.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(baseURL!) && !u.startsWith("data:") && !u.startsWith("blob:")) external.push(u);
  });
  await mockApi(page, { signedIn: true });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await fontsReady(page);
  expect(external).toEqual([]);
});

for (const t of ["light", "dark"] as const) {
  test(`axe: shell and sign-in have no violations (${t})`, async ({ page }) => {
    await mockApi(page, { signedIn: true, theme: t });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.getByRole("button", { name: "Show preview" }).click();
    await expect(page.getByRole("complementary", { name: "Artifact panel" })).toBeVisible();
    let r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "best-practice"]).analyze();
    expect(r.violations, JSON.stringify(r.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]))).toEqual([]);

    await page.getByRole("button", { name: "Sign out" }).or(page.getByRole("button", { name: "Account" })).first().click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "best-practice"]).analyze();
    expect(r.violations, JSON.stringify(r.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]))).toEqual([]);
  });
}
