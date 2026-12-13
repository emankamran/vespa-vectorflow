import { defineConfig } from "@playwright/test";

/**
 * End-to-end tests drive the REAL application: Vite dev server (UI) proxying
 * to the backend and Vespa. The stack must be running first:
 *
 *   docker compose up -d --build
 *   docker compose exec backend python -m app.cli seed-dataset
 *   npx playwright test
 */

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: 1,
  use: {
    baseURL: "http://localhost:5173",
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
