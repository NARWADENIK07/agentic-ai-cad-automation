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

/** What has the keyboard focus, by its accessible name. */
const focusName = (page: Page) => page.evaluate(() => { const e = document.activeElement as HTMLElement; return e === document.body ? "(nothing)" : (e.getAttribute("aria-label") ?? e.innerText).trim(); });

test("keyboard only: every place of the sidebar and the message box is reached in order with a visible focus", async ({ page }) => {
  await mockApi(page, { signedIn: true, theme: "light" });
  await page.goto("/");
  await expect(page.getByTestId("composer-project")).toHaveText("Project: My designs");
  const seen: string[] = [];
  for (let i = 0; i < 18; i++) {
    await page.keyboard.press("Tab");
    const name = await focusName(page);
    if (name === "(nothing)") break; // the end of the page
    seen.push(name);
    const visible = await page.evaluate(() => { const e = document.activeElement!; const s = getComputedStyle(e); const box = e.closest(".composer"); return (s.outlineStyle !== "none" && s.outlineWidth !== "0px") || (e.tagName === "TEXTAREA" && box !== null && getComputedStyle(box).borderColor === "rgb(217, 119, 87)"); });
    expect(visible, `no visible focus on ${name}`).toBe(true);
  }
  expect(seen).toEqual(["Collapse sidebar", "New chat", "Dashboard", "All projects", "My designs\n, current project", "Settings", "Account", "Theme: Light. Switch to Dark", "Show preview", "My designs", "Describe a part or a change", "Attach", "Create a mounting plate", "Open a STEP file", "Change a hole diameter"]);
});

test("icon strip at 1024 px: links, hints and recent chats work with the keyboard", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Main" });
  const left = async () => (await page.locator("main").boundingBox())!.x;
  expect(await left()).toBe(56); // beside the strip, no second gap
  await nav.getByRole("link", { name: "Dashboard" }).focus();
  await expect(nav.getByRole("tooltip", { name: "Dashboard" })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(nav.getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("button", { name: /preview/i })).toHaveCount(0); // the result belongs to the chat
  await nav.getByRole("button", { name: "Recent chats" }).focus();
  await page.keyboard.press("Enter");
  await expect(nav.getByRole("region", { name: "Recent chats in My designs" })).toBeFocused();
  expect(await left()).toBe(56); // the page does not jump
  await page.keyboard.press("Escape");
  await expect(nav.getByRole("button", { name: "Expand sidebar" })).toBeFocused();
  await expect(nav.getByText("No conversations yet.")).toBeHidden();
});

test("drawer at 390 px: the focus goes in, stays in, and Esc gives it back", async ({ page }) => {
  await mockApi(page, { signedIn: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Open sidebar" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("link", { name: "New chat" })).toBeFocused();
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press("Tab");
    expect(await page.evaluate(() => document.activeElement === document.body || document.activeElement!.closest(".sidebar") !== null)).toBe(true);
  }
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Open sidebar" }).focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Open sidebar" })).toBeFocused();
  await page.keyboard.press("Enter");
  await page.getByRole("link", { name: "All projects" }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/projects$/);
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  await expect(page.getByRole("button", { name: "Open sidebar" })).toBeFocused();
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
