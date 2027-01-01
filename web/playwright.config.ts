import { defineConfig } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..");
const port = Number(process.env.E2E_PORT || 18765);
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL,
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `uv run --frozen python scripts/e2e_server.py --port ${port}`,
    cwd: repoRoot,
    url: `${baseURL}/api/health`,
    reuseExistingServer:
      !process.env.CI && process.env.E2E_FORCE_SYNTHETIC !== "1" && process.env.CAPTURE_SHOTS !== "1",
    timeout: 120_000,
  },
});
