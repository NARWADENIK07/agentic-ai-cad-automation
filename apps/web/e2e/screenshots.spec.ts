import { expect, test } from "@playwright/test";
import { expectSignInPage, fontsReady, mockApi } from "./support";

// Baselines live in e2e/__screenshots__/. Refresh them on purpose with `npm run e2e:update`.
test.use({ reducedMotion: "reduce" });

const cases = [
  { name: "shell-light-1280", theme: "light", width: 1280, height: 800 },
  { name: "shell-dark-1280", theme: "dark", width: 1280, height: 800 },
  { name: "shell-light-390", theme: "light", width: 390, height: 844 },
  { name: "shell-dark-390", theme: "dark", width: 390, height: 844 },
] as const;

for (const c of cases) {
  test(`screenshot ${c.name}`, async ({ page }) => {
    await mockApi(page, { signedIn: true, theme: c.theme });
    await page.setViewportSize({ width: c.width, height: c.height });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await fontsReady(page);
    await expect(page).toHaveScreenshot(`${c.name}.png`);
  });
}

test("screenshot shell with panel open, light 1280", async ({ page }) => {
  await mockApi(page, { signedIn: true, theme: "light" });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await page.getByRole("button", { name: "Show preview" }).click();
  await fontsReady(page);
  await expect(page).toHaveScreenshot("shell-panel-light-1280.png");
});

// A test of its own that never signs in: `mockApi({ signedIn: true })` puts the token back at every page load, so the old
// picture showed the home page (F59 session 5).
test("screenshot sign-in dark", async ({ page }) => {
  await mockApi(page, { theme: "dark" });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/login");
  await expectSignInPage(page);
  await fontsReady(page);
  await expect(page).toHaveScreenshot("login-dark-1280.png");
});
