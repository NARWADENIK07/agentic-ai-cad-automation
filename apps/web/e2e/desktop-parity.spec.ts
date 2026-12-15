import { test } from "@playwright/test";
import { resolve } from "node:path";
import { fontsReady, mockApi } from "./support";

// Reference images for the desktop shell parity test (tests/desktop/test_parity.py): the same public pages in Chromium at 1280x800.
// Regenerate on purpose with `npx playwright test desktop-parity`; the Python test compares the Qt window with these files.
test.use({ reducedMotion: "reduce" });

const out = (name: string) => resolve(import.meta.dirname, "__desktop_parity__", `${name}.png`);

for (const theme of ["light", "dark"] as const) {
  for (const path of ["login", "register"] as const) {
    test(`reference ${path} ${theme}`, async ({ page }) => {
      await mockApi(page, { theme });
      await page.setViewportSize({ width: 1280, height: 800 });
      await page.goto(`/${path}`);
      await page.locator("form").waitFor();
      await fontsReady(page);
      await page.screenshot({ path: out(`${path}-${theme}-1280x800`) });
    });
  }
}
