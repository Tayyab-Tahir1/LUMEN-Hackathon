import { test, expect, request } from "@playwright/test";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/**
 * S9 "attach to an existing run" (docs/LIVE.md beat 5, routed via the S9 supervisor follow-up):
 * `?run=<run_id>` opens a run the console did not create itself -- what a plant session started by
 * `sim/scripts/scada_emulator.py` (or any other `POST /plant/sessions` caller) needs, since it
 * publishes a normal run id but the console previously had no way to attach to one at all. Requires
 * `make api` running, same as console.spec.ts.
 *
 * Two distinct starting states, both covered separately (found in supervisor review: the first
 * version of this test only exercised whichever state a `max_ticks=4` run happened to race into by
 * the time the page loaded, which was consistently "already finished" and masked a real bug where
 * attach left the console stuck at tick 0 instead of showing the final tick).
 */

test("?run=<id> for a still-running run attaches and live-follows its ticks", async ({ page }) => {
  // Same concurrency-cap reasoning as the already-finished test below: this run can queue behind
  // the suite's other parallel spec files before it starts solving at all. `max_ticks: 24` (not
  // uncapped) matters here beyond speed: `LUMEN_MAX_CONCURRENT_RUNS` defaults to 2
  // (sim/lumen_sim/api/runs.py), and a full ~288-tick horizon held one of those two slots for the
  // rest of the suite's duration, starving other spec files' own runs -- found by running the full
  // suite for real, not just this file in isolation.
  test.setTimeout(120_000);
  const api = await request.newContext();
  const created = await api.post(`${API_BASE}/runs`, {
    data: { scenario_id: "tallinn_coldsnap", controller_name: "lumen_milp", max_ticks: 24, city_id: "tallinn" },
  });
  expect(created.ok()).toBe(true);
  const { run_id: runId } = (await created.json()) as { run_id: string };

  await page.goto(`/console?run=${runId}`);

  // Pickers show the attached run's real values but can't be used to start a different one.
  await expect(page.getByRole("combobox", { name: "Scenario" })).toBeDisabled();
  await expect(page.getByRole("combobox", { name: "Controller" })).toBeDisabled();
  await expect(page.getByText("attached · live session")).toBeVisible();

  const tickCounter = page.getByTestId("tick-counter");
  const firstTickText = await tickCounter.textContent();
  await expect.poll(async () => tickCounter.textContent(), { timeout: 100_000 }).not.toBe(firstTickText);

  await api.delete(`${API_BASE}/runs/${runId}`); // release its concurrency slot for other tests
  await api.dispose();
});

test("?run=<id> for an already-finished run shows its final tick immediately", async ({ page }) => {
  // `LUMEN_MAX_CONCURRENT_RUNS` defaults to 2 (sim/lumen_sim/api/runs.py) -- under the full suite's
  // parallel workers, this run can sit `pending` behind two other spec files' own runs for well
  // over 30s before it even starts solving. 120s matches console-s6.spec.ts's own precedent for a
  // concurrency-bound wait (`test.setTimeout(120_000)`, "waits on a real run").
  test.setTimeout(120_000);
  const api = await request.newContext();
  const created = await api.post(`${API_BASE}/runs`, {
    data: { scenario_id: "tallinn_coldsnap", controller_name: "lumen_milp", max_ticks: 4, city_id: "tallinn" },
  });
  expect(created.ok()).toBe(true);
  const { run_id: runId } = (await created.json()) as { run_id: string };

  // Wait for it to actually finish before opening the console, so this deterministically exercises
  // the already-finished path rather than racing the console's own page load against the solve.
  await expect
    .poll(
      async () => {
        const status = await api.get(`${API_BASE}/runs/${runId}`);
        return (await status.json()).status as string;
      },
      { timeout: 100_000 },
    )
    .toBe("completed");
  await api.dispose();

  await page.goto(`/console?run=${runId}`);

  // Shows the final tick (3 of 3) right away, not "tick 0" while waiting on a WS replay -- and
  // isn't marked live, since there are no more ticks coming for an already-finished run.
  const tickCounter = page.getByTestId("tick-counter");
  await expect(tickCounter).toContainText("tick 3 / 3", { timeout: 15_000 });
  await expect(tickCounter).toHaveAttribute("data-live", "false");
});

test("?run=<id> for an unknown run shows a clear error banner naming the id", async ({ page }) => {
  await page.goto("/console?run=does-not-exist");
  await expect(page.getByTestId("attach-run-error-banner")).toContainText('No run found for id "does-not-exist"', { timeout: 20_000 });
});
