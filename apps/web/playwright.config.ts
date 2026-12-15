import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

// Two servers: the real API with a MockAdapter and a scripted model (tests/e2e/web_backend.py) and the built web app,
// which proxies /api to it. Most shell tests still mock /api/v1 in the browser; the chat flagship test uses the real API.
const API_PORT = 8765;
const root = resolve(import.meta.dirname, "../..");
const python = process.env.PYTHON ?? resolve(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");

export default defineConfig({
  testDir: "e2e",
  snapshotPathTemplate: "{testDir}/__screenshots__/{testFileName}/{arg}{ext}",
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.01 } },
  use: { baseURL: "http://127.0.0.1:4173", browserName: "chromium" },
  webServer: [
    {
      command: `"${python}" "${resolve(root, "tests/e2e/web_backend.py")}" --port ${API_PORT}`,
      url: `http://127.0.0.1:${API_PORT}/api/v1/health`,
      reuseExistingServer: true,
      timeout: 60_000,
    },
    {
      command: "npm run build && npx vite preview --host 127.0.0.1 --port 4173 --strictPort",
      url: "http://127.0.0.1:4173",
      reuseExistingServer: true,
      timeout: 120_000,
      env: { CADSTUDIO_API_URL: `http://127.0.0.1:${API_PORT}` },
    },
  ],
});
