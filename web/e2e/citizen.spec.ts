import { test, expect, request } from "@playwright/test";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/**
 * Citizen PWA e2e per docs/briefs/S7-lumen-web.md's DoD. Requires `make api` running with
 * `LUMEN_TEST=1` so `POST /citizen/_reset` (test-only) is enabled. Each test clears storage first
 * (a fresh context per test — Playwright's default) so a persona pick always starts from
 * `/citizen/start`, and resets the citizen API's in-memory store so check-ins/profiles from a
 * previous test run never leak into this one's assertions.
 *
 * The Welfare tab is in both the normal and emergency bottom-tab sets (BottomTabs.tsx, S7 fix
 * round 2 item 1), so these tests no longer wait on a MILP run reaching a particular risk state --
 * the tab appears as soon as the console page itself is up, independent of solve time.
 */

test.beforeEach(async () => {
  const api = await request.newContext();
  const reset = await api.post(`${API_BASE}/citizen/_reset`);
  // A misconfigured API (LUMEN_TEST unset/0) 404s here instead of clearing the stores -- silently
  // ignoring that used to let check-ins accumulate across every test in this file with no failure
  // until a much later, confusing assertion (S9: found via a 9-count Welfare row that should have
  // been 1). Fail loudly, here, naming the fix.
  if (!reset.ok()) {
    throw new Error(
      `POST /citizen/_reset returned ${reset.status()} -- start the API with LUMEN_TEST=1 (see this file's module docstring)`,
    );
  }
  await api.dispose();
});

// S7 fix round item 4: loading a demo persona now requires an explicit storage-consent checkbox
// (PersonaChooser.tsx) before it POSTs name/address/medical flags anywhere.
async function pickEvOwnerPersona(page: import("@playwright/test").Page): Promise<void> {
  await page.getByRole("checkbox", { name: /profile is stored on this phone/ }).check();
  await page.getByText("EV owner").click();
}

/** Navigates a fresh console page and returns the run id it creates for itself, captured off the
 * page's own `POST /runs` response rather than pre-creating a separate run (S7 fix round item 21:
 * delete the run the test actually used, not a throwaway one made just to get an id). */
async function openConsole(page: import("@playwright/test").Page, controller: string): Promise<{ consolePage: import("@playwright/test").Page; runId: string }> {
  const consolePage = await page.context().newPage();
  const [response] = await Promise.all([
    consolePage.waitForResponse((r) => r.url().endsWith("/runs") && r.request().method() === "POST"),
    consolePage.goto(`/console?scenario=lviv_strike&controller=${controller}&maxTicks=2`),
  ]);
  const { run_id: runId } = (await response.json()) as { run_id: string };
  return { consolePage, runId };
}

test("pick a persona, everyday home renders, crisis mode, need-help check-in reaches the console Welfare tab", async ({ page }) => {
  await page.goto("/citizen/start");
  await expect(page.getByRole("heading", { name: "Set up your Lumen account" })).toBeVisible();

  await pickEvOwnerPersona(page);
  await expect(page).toHaveURL(/\/citizen\/home/, { timeout: 20_000 });
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/Good night|Good morning|Good afternoon|Good evening/, { timeout: 20_000 });
  await expect(page.getByText("Today", { exact: true })).toBeVisible();

  // Manual crisis toggle (the header's status pill).
  await page.getByTitle("Toggle crisis mode (demo)").click();
  await expect(page.getByText("City-wide outage")).toBeVisible();

  await page.getByRole("button", { name: "I need help" }).click();
  await expect(page.getByText("Sent — thank you.")).toBeVisible({ timeout: 10_000 });

  // Welfare is a global demo store (docs/API.md) keyed off any existing run id purely to match
  // every other /runs/{id}/... route's shape — the console page below creates its own run.
  const { consolePage, runId } = await openConsole(page, "lumen_milp");
  await expect(consolePage.getByRole("tab", { name: "Welfare" })).toBeVisible({ timeout: 20_000 });
  await consolePage.getByRole("tab", { name: "Welfare" }).click();
  await expect(consolePage.getByText("NEED-HELP WORKLIST")).toBeVisible();
  await expect(consolePage.getByRole("cell", { name: "1" }).first()).toBeVisible({ timeout: 15_000 });

  // Console still updates after a citizen route was opened (S7 fix round item 1): the SW's
  // network-first /citizen/ scope must never leave the console's own polling stale.
  await expect(consolePage.getByTestId("tick-counter")).toContainText("tick 0 /");

  const api = await request.newContext();
  await api.delete(`${API_BASE}/runs/${runId}`);
  await api.dispose();
});

test("console publishes an alert and it lands in the PWA inbox", async ({ page, context }) => {
  await page.goto("/citizen/start");
  await pickEvOwnerPersona(page);
  await expect(page).toHaveURL(/\/citizen\/home/, { timeout: 20_000 });
  await page.getByTitle("Toggle crisis mode (demo)").click();

  const consolePage = await context.newPage();
  await consolePage.goto("/console?scenario=lviv_strike&controller=lumen_milp&maxTicks=2");
  await expect(consolePage.getByRole("button", { name: "Publish alert" })).toBeVisible({ timeout: 20_000 });
  await consolePage.getByRole("button", { name: "Publish alert" }).click();
  const dialog = consolePage.getByRole("dialog", { name: "Publish alert" });
  await dialog.locator("select").first().selectOption("ev_owners");
  await dialog.getByPlaceholder("Alert text (or generate a draft above)").fill("Pre-charge your EV to 90% before 22:00 tonight.");
  await dialog.getByRole("button", { name: "Publish" }).click();
  await expect(dialog.getByText(/Published to ev_owners/)).toBeVisible({ timeout: 10_000 });

  await page.reload();
  await page.getByTitle("Toggle crisis mode (demo)").click();
  await expect(page.getByText("Pre-charge your EV to 90% before 22:00 tonight.").first()).toBeVisible({ timeout: 20_000 });
});

test("citizen home works offline after a first visit", async ({ page, context }) => {
  await page.goto("/citizen/start");
  await pickEvOwnerPersona(page);
  await expect(page).toHaveURL(/\/citizen\/home/, { timeout: 20_000 });
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/Good night|Good morning|Good afternoon|Good evening/, { timeout: 20_000 });

  // Let the service worker finish precaching before going offline.
  await page.evaluate(() => navigator.serviceWorker.ready);
  await expect
    .poll(() => page.evaluate(async () => (await caches.keys()).length > 0), { timeout: 10_000 })
    .toBeTruthy();

  await context.setOffline(true);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 }).or(page.getByText("Offline")).first()).toBeVisible({ timeout: 15_000 });

  await context.setOffline(false);
});

test("need-help check-in sent while offline queues and replays once back online", async ({ page }) => {
  // `context.setOffline` doesn't block fetches to `localhost` in Chromium (loopback traffic
  // bypasses the DevTools network emulation that backs it), so a real network failure is
  // simulated by aborting the check-in POST specifically, and "back online" by dispatching the
  // same `online` window event `CrisisActions`'s replay listener reacts to (S7 fix round item 7).
  await page.goto("/citizen/start");
  await pickEvOwnerPersona(page);
  await expect(page).toHaveURL(/\/citizen\/home/, { timeout: 20_000 });
  await page.getByTitle("Toggle crisis mode (demo)").click();
  await expect(page.getByText("City-wide outage")).toBeVisible();

  await page.route(`${API_BASE}/citizen/checkins`, (route) => route.abort("internetdisconnected"));
  await page.getByRole("button", { name: "I need help" }).click();
  await expect(page.getByText(/queued for when you.re back online/)).toBeVisible({ timeout: 10_000 });

  await page.unroute(`${API_BASE}/citizen/checkins`);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(page.getByText(/queued for when you.re back online/)).toBeHidden({ timeout: 15_000 });

  const { consolePage, runId } = await openConsole(page, "lumen_milp");
  await expect(consolePage.getByRole("tab", { name: "Welfare" })).toBeVisible({ timeout: 20_000 });
  await consolePage.getByRole("tab", { name: "Welfare" }).click();
  await expect(consolePage.getByText("NEED-HELP WORKLIST")).toBeVisible();

  const api = await request.newContext();
  await api.delete(`${API_BASE}/runs/${runId}`);
  await api.dispose();
});
