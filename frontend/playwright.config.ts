import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run against a live stack: API (default http://localhost:8010, PostgreSQL, real provider data)
 * and the Next.js app (E2E_BASE_URL, default http://localhost:3000). Start both before running `npm run e2e`.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    viewport: { width: 1440, height: 960 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 960 } } }],
});
