import { test, expect } from "@playwright/test";

/**
 * S6 e2e additions (docs/briefs/S6-lumen-web.md's DoD): open a cell drawer, approve a proposal,
 * publish an alert. Requires `make api` running at NEXT_PUBLIC_API_URL, same as console.spec.ts.
 *
 * The "approve a proposal" case runs against the live agent watcher rather than a mocked response
 * (S6 fix round item 10): a watcher now runs inside every run's own tick loop and raises a real
 * `propose_dispatch` proposal on risk-state change, and a tallinn_coldsnap run reaches Warning (and
 * its first proposal) within the first ~20 ticks.
 */

test("clicking a cell opens the inspector drawer with real tab content", async ({ page }) => {
  await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8");

  const map = page.getByTestId("map-panel");
  await expect.poll(async () => map.getAttribute("data-cell-count"), { timeout: 20_000 }).toBe("119");
  await expect.poll(async () => map.getAttribute("data-map-idle"), { timeout: 20_000 }).toBe("true");

  // Sites (schools, hospitals, chargers, …) render as icons on top of the cell polygons and are
  // dense enough that a click meant for a cell polygon can land on one instead. Untick "Sites" so
  // the click below can only hit a cell polygon (MapPanel.tsx only pushes the sites layer when
  // toggles.sites is on).
  await page.getByRole("checkbox", { name: "Sites" }).uncheck();

  // Deterministic cell click (S9 fix): the blind centre-of-canvas click this test used to make was
  // flaky whenever a fixed marker or the hover card happened to sit at that exact pixel. Instead,
  // ask the page for a known cell's own projected screen position via the NEXT_PUBLIC_E2E-gated
  // test hook (MapPanel.tsx) and click exactly there.
  const cellId = await page.evaluate(() => window.__lumenTest?.centerCellId() ?? null);
  if (!cellId) throw new Error("window.__lumenTest.centerCellId() returned null — map not ready or NEXT_PUBLIC_E2E not set");
  const point = await page.evaluate((id) => window.__lumenTest?.cellScreenXY(id) ?? null, cellId);
  if (!point) throw new Error(`window.__lumenTest.cellScreenXY(${cellId}) returned null`);
  await page.mouse.click(point.x, point.y);

  await expect(page.getByRole("tab", { name: "Overview" })).toBeVisible({ timeout: 10_000 });
  await page.getByRole("tab", { name: "Actions" }).click();
  const shedRestoreButton = page.getByRole("button", { name: /Shed cell|Restore cell/ }).first();
  await expect(shedRestoreButton).toBeVisible();

  await page.getByRole("tab", { name: "Telemetry" }).click();
  await expect(page.getByText("Voltage")).toBeVisible();
});

test("approving an agent proposal card dismisses it", async ({ page }) => {
  test.setTimeout(120_000); // waits on a real run to reach Warning + the 5s proposals poll
  await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=24");

  const card = page.getByTestId("proposal-card");
  // The proposals query polls every 5s and the run itself completes in well under a minute, so 60s
  // covers both a slow run and a slow first poll.
  await expect(card).toBeVisible({ timeout: 60_000 });
  await expect(card).toContainText(/Lumen Agent · L\d · tick \d+/);

  const title = card.locator("h3");
  const approvedTitle = await title.textContent();

  await card.getByRole("button", { name: "Approve", exact: true }).click();

  // This run raises more than one proposal (tick 16 and tick 20 both cross the risk-state trigger),
  // so approving the top card can swap in the NEXT pending one rather than emptying the stack —
  // assert this specific proposal is gone, not just "some card is visible".
  await expect
    .poll(async () => (await card.count()) === 0 || (await title.textContent()) !== approvedTitle, { timeout: 15_000 })
    .toBe(true);
});

test("publishing an alert shows a success confirmation", async ({ page }) => {
  await page.goto("/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=4");

  await page.getByRole("button", { name: "Publish alert" }).click();
  await expect(page.getByRole("dialog", { name: "Publish alert" })).toBeVisible();

  await page.getByPlaceholder("Alert text (or generate a draft above)").fill("Test alert for the S6 e2e suite.");
  await page.getByRole("button", { name: "Publish", exact: true }).click();

  await expect(page.getByText(/Published to/)).toBeVisible({ timeout: 10_000 });
});
