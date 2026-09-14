import { chromium } from "playwright-core";
import path from "node:path";

const OUT_DIR = path.resolve(import.meta.dirname, "..", "..", "docs", "design", "screens");

async function waitForMapIdle(page) {
  const panel = page.getByTestId("map-panel");
  await panel.waitFor({ state: "visible" });
  // MapPanel sets data-map-idle="true" from the maplibre map's own `idle` event — not a sleep. If
  // outbound tile requests never resolve in this environment, `idle` never fires; fall through
  // rather than hang forever, and say so (this is itself part of the basemap finding to report).
  try {
    await page.waitForFunction(
      () => document.querySelector('[data-testid="map-panel"]')?.getAttribute("data-map-idle") === "true",
      undefined,
      { timeout: 15000 },
    );
  } catch {
    console.warn("[screenshot] map never reached data-map-idle=true within 15s — capturing anyway");
  }
}

/** Starts listening for the run-creation response BEFORE `page.goto` fires it, so the POST isn't
 * missed by a listener attached too late. Resolves to null (rather than throwing) if it never
 * arrives, so a slow/failed capture never blocks on cleanup that has nothing to clean up. */
function watchForRunId(page) {
  return page
    .waitForResponse((r) => r.request().method() === "POST" && /\/runs$/.test(new URL(r.url()).pathname), {
      timeout: 10000,
    })
    .then((r) => r.json())
    .then((body) => body.run_id)
    .catch(() => null);
}

/** Best-effort: frees the run's `MAX_CONCURRENT_RUNS` slot right away instead of leaving a 288-tick
 * MILP solve occupying it in the background for minutes after this script exits — repeated capture
 * runs were exhausting the 2-slot registry and stalling the NEXT run's first tick (S5 round-3/4). */
async function deleteRun(runId) {
  if (!runId) return;
  try {
    await fetch(`http://localhost:8000/runs/${runId}`, { method: "DELETE" });
  } catch {
    // best-effort cleanup only — a failed delete here shouldn't fail the screenshot capture
  }
}

async function waitForFirstTick(page) {
  // The server auto-plays on connect (ws.py's `PlaybackState.playing = True`), but tick 0 still
  // takes a run-creation + WebSocket round trip to arrive — capturing before it does is why the
  // capacity runway chart used to screenshot empty (S5 round-3 fix item 4: it needs points to
  // draw a line at all, not just a visible symbol on one point).
  try {
    await page.waitForFunction(
      () => document.querySelector('[data-testid="capacity-runway-chart"]')?.getAttribute("data-point-count") !== "0",
      undefined,
      { timeout: 8000 },
    );
  } catch {
    console.warn("[screenshot] no capacity-runway tick buffered within 8s — capturing anyway");
  }
}

async function shootNormal(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const runIdPromise = watchForRunId(page);
  await page.goto("http://localhost:3000/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=40", {
    waitUntil: "load",
  });
  await waitForMapIdle(page);
  await waitForFirstTick(page);
  await page.screenshot({ path: path.join(OUT_DIR, "console-normal.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootEmergency(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const runIdPromise = watchForRunId(page);
  // A full 288-tick run's own Readiness->Emergency transition lands ~tick 32 (08:00, per
  // docs/design/png/console-emergency.png's own narrative) — no maxTicks cap, the real full horizon.
  await page.goto("http://localhost:3000/console?scenario=tallinn_coldsnap&controller=lumen_milp", {
    waitUntil: "load",
  });
  await waitForMapIdle(page);
  await page.getByRole("button", { name: /play/i }).click();
  await page.waitForFunction(
    () => {
      const el = document.querySelector('[data-testid="tick-counter"]');
      const m = el?.textContent?.match(/tick (\d+)/);
      return m && Number(m[1]) >= 32;
    },
    undefined,
    { timeout: 180000 },
  );
  await page.getByRole("button", { name: /pause/i }).click();
  // deck.gl's layer re-render for the just-arrived tick happens on the next animation frame, one
  // frame after the DOM tick-counter text updates — two rAFs is enough to catch up, not a sleep.
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  );
  await page.screenshot({ path: path.join(OUT_DIR, "console-emergency.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

const browser = await chromium.launch();
await shootNormal(browser);
await shootEmergency(browser);
await browser.close();
console.log("Saved screenshots to", OUT_DIR);
