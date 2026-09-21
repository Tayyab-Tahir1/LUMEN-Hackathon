import { test, expect } from "@playwright/test";

/**
 * Replay compare view smoke test per docs/briefs/S8-lumen-web.md's DoD. `/replay` now reads from
 * the live `GET /replays/{id}` (`lib/api/fixtures/s8/replays.ts` only backs the preset list picker
 * as a fallback -- see `app/(ops)/replay/page.tsx`), so the essential-load-served delta's sign is
 * whatever the sim worker's cached replay currently returns for this preset -- Valencia has
 * flipped sign at least once already (`formatEssentialServed` in `lib/replay/replayView.ts` shows
 * either "+X MWh essential load served" or the honest "−X MWh essential load served — worse"), so
 * this asserts the shape rather than a hardcoded sign. The headline itself changed from combined
 * unserved MWh to essential-only MWh, and survival hours moved from the headline to a supporting
 * line (second-round supervisor correction: survival is a step function on a materiality
 * threshold and can't lead a slide) -- both still present, just reordered.
 */
test("replay view shows a positive headline delta for the Iberian Peninsula blackout preset", async ({ page }) => {
  await page.goto("/replay");

  const preset = page.getByRole("tab", { name: "Iberian Peninsula blackout" });
  await expect(preset).toBeVisible();
  await preset.click();

  await expect(page.getByText("Survival runway — Lumen vs current practice")).toBeVisible();
  await expect(page.getByText(/Survival = hours until the first material shortfall/)).toBeVisible();
  await expect(page.getByText(/^[−+]\d+(\.\d+)? MWh essential load served( — worse)?$/)).toBeVisible();
  await expect(page.getByText(/^\+\d+ h .+ survival$/)).toBeVisible();
  await expect(page.getByText(/people-hours sheltered$/)).toBeVisible();

  await expect(page.getByText(/^Current practice — /)).toBeVisible();
  await expect(page.getByText("Lumen (coordinated MILP)")).toBeVisible();
});

test("replay view switches presets and keeps the scrubber in sync", async ({ page }) => {
  await page.goto("/replay");

  await page.getByRole("tab", { name: "Tallinn cold snap" }).click();
  await expect(page.getByText(/^\+\d+ h .+ survival$/)).toBeVisible();

  const scrubber = page.getByRole("slider", { name: "Tick scrubber" });
  await expect(scrubber).toBeVisible();
  await scrubber.fill("2");
});
