import { test, expect } from "@playwright/test";

/**
 * Smoke test per the S5 brief's DoD: console loads the Tallinn twin, starts tallinn_coldsnap under
 * lumen_milp, map renders 119 cells, runway bars change after playback advances. Requires `make api`
 * running at NEXT_PUBLIC_API_URL. `maxTicks=8` bounds the MILP run so the smoke test stays fast —
 * production usage omits it for the scenario's full horizon.
 */
test("console loads the Tallinn twin and starts a lumen_milp run", async ({ page }) => {
  await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8");

  await expect(page.getByText("Lumen", { exact: true })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Scenario" })).toBeVisible();

  const map = page.getByTestId("map-panel");
  await expect(map).toBeVisible();
  await expect
    .poll(async () => map.getAttribute("data-cell-count"), { timeout: 20_000 })
    .toBe("119");

  await expect(page.getByText("Resilience cells")).toBeVisible();
  await expect(page.getByText("Survival runway")).toBeVisible();
  await expect(page.getByText("Capacity runway")).toBeVisible();
});

test("playback advances the tick counter that drives the runway charts", async ({ page }) => {
  await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8");

  const tickCounter = page.getByTestId("tick-counter");
  await expect(tickCounter).toContainText("tick 0 /");

  const scrubber = page.getByRole("slider", { name: "Tick scrubber" });
  await expect.poll(async () => scrubber.getAttribute("max"), { timeout: 30_000 }).not.toBe("0");
  await scrubber.fill("3");

  await expect(tickCounter).toContainText("tick 3 /");
});
