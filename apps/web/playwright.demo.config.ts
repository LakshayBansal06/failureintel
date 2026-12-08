import { defineConfig } from "@playwright/test";

/**
 * Records the ~2 minute product walkthrough to docs/media/ (read-only: it creates no records).
 * Needs the dev stack running (`python scripts/tasks.py dev`). Run: npx playwright test -c playwright.demo.config.ts
 */
export default defineConfig({
  testDir: "./demo",
  outputDir: "./test-results/demo",
  timeout: 300_000,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:5173",
    channel: "chrome",
    viewport: { width: 1600, height: 900 },
    video: { mode: "on", size: { width: 1600, height: 900 } },
    launchOptions: { slowMo: 60, args: ["--use-angle=default", "--enable-gpu", "--ignore-gpu-blocklist"] },
  },
});
