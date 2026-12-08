import { defineConfig } from "@playwright/test";

/** E2E against the running dev stack (`tasks.py dev`): API :8000, web :5173. Uses the installed Chrome. */
export default defineConfig({
  testDir: "./e2e",
  globalTeardown: "./e2e/teardown.ts",
  timeout: 180_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "test-results/e2e-results.json" }]],
  use: {
    baseURL: "http://localhost:5173",
    channel: "chrome",
    viewport: { width: 1600, height: 1000 },
    launchOptions: { args: ["--use-angle=default", "--enable-gpu", "--ignore-gpu-blocklist"] },
    trace: "retain-on-failure",
  },
});
