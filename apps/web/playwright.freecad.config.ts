import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

// The drawing wizard and editor on a real FreeCAD (F33 web step 6): `npx playwright test -c playwright.freecad.config.ts`.
// Not part of `npm run e2e`, because it needs FreeCAD and takes minutes. The server is the real app, as a user starts it,
// with a database and a workspace of its own in a new folder under output/ (the FreeCAD Snap cannot read /tmp).
const root = resolve(import.meta.dirname, "../..");
const python = process.env.PYTHON ?? resolve(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
// The test process reads this file again: the folder is chosen once and handed on.
const folder = (process.env.CADSTUDIO_REAL_RUN ??= resolve(root, "output/f33_real", new Date().toISOString().replace(/\D/g, "").slice(0, 14)));
mkdirSync(folder, { recursive: true });

export default defineConfig({
  testDir: "e2e-freecad",
  testMatch: "drawing.spec.ts", // intake.spec.ts has its own servers: playwright.freecad-intake.config.ts
  outputDir: resolve(folder, "test-results"),
  timeout: 600_000,
  workers: 1,
  retries: 0,
  use: { baseURL: "http://127.0.0.1:4174", browserName: "chromium" },
  webServer: [
    {
      command: `"${python}" -m uvicorn backend.app.api:app --host 127.0.0.1 --port 8766 --ws-max-size 1048576`,
      cwd: root,
      url: "http://127.0.0.1:8766/api/v1/health",
      reuseExistingServer: false,
      timeout: 60_000,
      env: { CADSTUDIO_DATABASE_URL: `sqlite:///${resolve(folder, "app.sqlite3")}`, CADSTUDIO_API_WORKSPACE: resolve(folder, "workspace") },
    },
    {
      command: "npm run build && npx vite preview --host 127.0.0.1 --port 4174 --strictPort",
      url: "http://127.0.0.1:4174",
      reuseExistingServer: false,
      timeout: 120_000,
      env: { CADSTUDIO_API_URL: "http://127.0.0.1:8766" },
    },
  ],
});
