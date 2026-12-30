import { test } from "@playwright/test";
import { resolve } from "node:path";
import { fontsReady, mockApi } from "./support";

// Reference images for the desktop shell parity test (tests/desktop/test_parity.py): the same public pages in Chromium at 1280x800.
// The Python test compares the Qt window with the tracked files in __desktop_parity__. A normal run leaves them alone and
// writes to the test output folder; only CADSTUDIO_UPDATE_PARITY=1 regenerates them, on purpose (F37-PARITY-BASELINE).
test.use({ reducedMotion: "reduce" });

const update = process.env.CADSTUDIO_UPDATE_PARITY === "1";
const out = (name: string) => (update ? resolve(import.meta.dirname, "__desktop_parity__", `${name}.png`) : test.info().outputPath(`${name}.png`));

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
