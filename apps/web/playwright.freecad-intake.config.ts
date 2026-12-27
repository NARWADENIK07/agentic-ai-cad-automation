import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

// A scanned drawing to a real FreeCAD part, in the browser (F34): `npx playwright test -c playwright.freecad-intake.config.ts`.
// Not part of `npm run e2e`, because it needs FreeCAD. The CAD is real; the model is scripted and finds no dimension in the
// text. Database and workspace are in a new folder under output/ (the FreeCAD Snap cannot read /tmp).
const root = resolve(import.meta.dirname, "../..");
const python = process.env.PYTHON ?? resolve(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
// The test process reads this file again: the folder is chosen once and handed on.
const folder = (process.env.CADSTUDIO_REAL_RUN ??= resolve(root, "output/f34_real", new Date().toISOString().replace(/\D/g, "").slice(0, 14)));
mkdirSync(folder, { recursive: true });

export default defineConfig({
  testDir: "e2e-freecad",
  testMatch: "intake.spec.ts",
  outputDir: resolve(folder, "test-results"),
  timeout: 300_000,
  workers: 1,
  retries: 0,
  use: { baseURL: "http://127.0.0.1:4175", browserName: "chromium" },
  webServer: [
    {
      command: `"${python}" "${resolve(root, "tests/e2e/web_backend.py")}" --port 8767 --freecad "${folder}"`,
      cwd: root,
      url: "http://127.0.0.1:8767/api/v1/health",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "npm run build && npx vite preview --host 127.0.0.1 --port 4175 --strictPort",
      url: "http://127.0.0.1:4175",
      reuseExistingServer: false,
      timeout: 120_000,
      env: { CADSTUDIO_API_URL: "http://127.0.0.1:8767" },
    },
  ],
});
