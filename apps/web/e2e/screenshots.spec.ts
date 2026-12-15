import { expect, test } from "@playwright/test";
import { fontsReady, mockApi } from "./support";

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

test("screenshot shell with panel open, light 1280 and sign-in dark", async ({ page }) => {
  await mockApi(page, { signedIn: true, theme: "light" });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await page.getByRole("button", { name: "Show preview" }).click();
  await fontsReady(page);
  await expect(page).toHaveScreenshot("shell-panel-light-1280.png");

  await mockApi(page, { theme: "dark" });
  await page.context().clearCookies();
  await page.evaluate(() => localStorage.clear());
  await page.evaluate(() => localStorage.setItem("cadstudio.theme", "dark"));
  await page.goto("/login");
  await fontsReady(page);
  await expect(page).toHaveScreenshot("login-dark-1280.png");
});
