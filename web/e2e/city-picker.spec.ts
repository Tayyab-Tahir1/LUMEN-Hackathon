import { test, expect } from "@playwright/test";

/**
 * City picker end-to-end (S8 pilot-fix follow-up, "city picker" scope): the console's TopBar city
 * `<select>` swaps `GET /cities/{id}` twin, resets the active run, and a fresh run starts and
 * streams ticks for the newly-selected city -- not just Tallinn. `maxTicks=8` keeps the MILP solve
 * fast, same convention as `console.spec.ts`. Requires the API running at `NEXT_PUBLIC_API_URL`
 * with the Helsinki city pack committed (`sim/data/helsinki/`, S8 pilot track).
 */
test("switching to Helsinki via the city picker starts a new run and advances its tick counter", async ({ page }) => {
  await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8");

  const map = page.getByTestId("map-panel");
  await expect(map).toBeVisible();
  await expect
    .poll(async () => map.getAttribute("data-cell-count"), { timeout: 20_000 })
    .toBe("119");

  const cityPicker = page.getByRole("combobox", { name: "City" });
  await expect(cityPicker).toBeVisible();
  await cityPicker.selectOption("helsinki");

  // A different city pack has a different cell count -- proves the twin actually swapped rather
  // than the picker changing state with no effect on the map.
  await expect
    .poll(async () => map.getAttribute("data-cell-count"), { timeout: 20_000 })
    .not.toBe("119");

  const tickCounter = page.getByTestId("tick-counter");
  const scrubber = page.getByRole("slider", { name: "Tick scrubber" });
  await expect.poll(async () => scrubber.getAttribute("max"), { timeout: 60_000 }).not.toBe("0");
  await scrubber.fill("3");
  await expect(tickCounter).toContainText("tick 3 /");
});

/**
 * Scenario applicability (S8 pilot round 3, "cold snap is not true for Valencia"): `GET
 * /scenarios?city_id=` marks presets that don't make sense for a city as `applicable: false`, and
 * `POST /runs` now 422s a non-applicable (scenario_id, city_id) pair -- switching to a city while a
 * now-inapplicable scenario stays selected must not leave the console stuck on a failed run.
 */
test("switching to a city where the selected scenario is inapplicable falls back to an applicable one", async ({ page }) => {
  await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8");

  const cityPicker = page.getByRole("combobox", { name: "City" });
  await cityPicker.selectOption("valencia");

  const scenarioPicker = page.getByRole("combobox", { name: "Scenario" });
  // tallinn_coldsnap isn't applicable to Valencia (real climate/energy-system profile) -- the
  // picker must silently move off it rather than firing a run the API will reject.
  await expect.poll(async () => scenarioPicker.inputValue()).not.toBe("tallinn_coldsnap");

  const coldsnapOption = scenarioPicker.locator('option[value="tallinn_coldsnap"]');
  await expect(coldsnapOption).toBeDisabled();
  await expect(coldsnapOption).toHaveAttribute("title", /cold-climate design condition/);

  // The console must actually recover into a running state on the fallback scenario, not just
  // change the picker's value.
  const map = page.getByTestId("map-panel");
  await expect
    .poll(async () => map.getAttribute("data-cell-count"), { timeout: 20_000 })
    .not.toBe("0");
});
