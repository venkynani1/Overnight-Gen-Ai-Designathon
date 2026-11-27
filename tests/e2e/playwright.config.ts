import { defineConfig } from "@playwright/test";

// Runs against a RUNNING stack (web + API + worker + isolated runner). Uses the system Chrome.
export default defineConfig({
  testDir: ".", timeout: 180_000, expect: { timeout: 20_000 }, workers: 1, reporter: [["list"]],
  use: { baseURL: process.env.E2E_BASE_URL || "http://localhost:3000", channel: "chrome", viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure", acceptDownloads: true, launchOptions: { args: ["--no-sandbox"] } },
});
