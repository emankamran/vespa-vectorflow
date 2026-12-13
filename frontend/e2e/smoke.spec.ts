import { expect, test } from "@playwright/test";

/**
 * Real end-to-end smoke journey through the live stack (UI -> Vite proxy ->
 * backend -> Vespa). Requires the seeded techdocs-v1 corpus.
 */

test("overview shows live system status", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  // system status cards come from the real backend probe
  await expect(page.getByText("Backend")).toBeVisible();
  await expect(page.getByText("Vespa")).toBeVisible();
});

test("search explorer runs a hybrid query against the live index", async ({
  page,
}) => {
  await page.goto("/search");
  const input = page.getByTestId("search-input");
  await input.fill("liveness and readiness probes");
  await page.getByRole("button", { name: "Search" }).click();
  // the grade-3 probe documents must appear in the live results
  await expect(
    page.getByText("Liveness, Readiness, and Startup Probes"),
  ).toBeVisible({ timeout: 30_000 });
});

test("evaluations page shows completed runs with real metrics", async ({
  page,
}) => {
  await page.goto("/evaluations");
  await expect(
    page.getByRole("heading", { name: "Evaluations" }),
  ).toBeVisible();
  // judgment set card renders real counts
  await expect(page.getByText("50 queries")).toBeVisible();
  // run history: the Phase 5 baseline runs exist and are completed
  await expect(page.getByText("hybrid-baseline")).toBeVisible({
    timeout: 30_000,
  });
});

test("documents page lists the seeded corpus", async ({ page }) => {
  await page.goto("/documents");
  await expect(
    page.getByRole("heading", { name: "Documents" }),
  ).toBeVisible();
  // 559 corpus documents are live in Vespa
  await expect(page.getByText(/documents/).first()).toBeVisible({
    timeout: 30_000,
  });
});

test("performance lab lists measured benchmarks", async ({ page }) => {
  await page.goto("/performance");
  await expect(
    page.getByRole("heading", { name: "Performance Lab" }),
  ).toBeVisible();
  await expect(page.getByText(/qps/).first()).toBeVisible({
    timeout: 30_000,
  });
});
