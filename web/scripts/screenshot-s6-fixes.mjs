import { chromium } from "playwright-core";
import path from "node:path";

const OUT_DIR = path.resolve(import.meta.dirname, "..", "..", "docs", "design", "screens");
const VIEWPORT = { width: 1440, height: 900 };

async function waitForMapIdle(page) {
  const panel = page.getByTestId("map-panel");
  await panel.waitFor({ state: "visible" });
  try {
    await page.waitForFunction(
      () => document.querySelector('[data-testid="map-panel"]')?.getAttribute("data-map-idle") === "true",
      undefined,
      { timeout: 15000 },
    );
  } catch {
    console.warn("[screenshot-s6-fixes] map never reached data-map-idle=true within 15s — capturing anyway");
  }
}

function watchForRunId(page) {
  return page
    .waitForResponse((r) => r.request().method() === "POST" && /\/runs$/.test(new URL(r.url()).pathname), { timeout: 10000 })
    .then((r) => r.json())
    .then((body) => body.run_id)
    .catch(() => null);
}

async function deleteRun(runId) {
  if (!runId) return;
  try {
    await fetch(`http://localhost:8000/runs/${runId}`, { method: "DELETE" });
  } catch {
    // best-effort cleanup only
  }
}

async function waitForFirstTick(page) {
  try {
    await page.waitForFunction(
      () => document.querySelector('[data-testid="capacity-runway-chart"]')?.getAttribute("data-point-count") !== "0",
      undefined,
      { timeout: 8000 },
    );
  } catch {
    console.warn("[screenshot-s6-fixes] no capacity-runway tick buffered within 8s — capturing anyway");
  }
}

async function shootDrawerTelemetry(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  const runIdPromise = watchForRunId(page);
  await page.goto("http://localhost:3000/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8", { waitUntil: "load" });
  await waitForMapIdle(page);
  await waitForFirstTick(page);
  await page.getByRole("checkbox", { name: "Sites" }).uncheck();
  const canvas = page.getByTestId("map-panel").locator("canvas").first();
  const box = await canvas.boundingBox();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await page.getByRole("tab", { name: "Overview" }).waitFor();
  await page.getByRole("tab", { name: "Telemetry" }).click();
  await page.screenshot({ path: path.join(OUT_DIR, "drawer-telemetry.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootDispatch(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  const runIdPromise = watchForRunId(page);
  await page.goto("http://localhost:3000/console?scenario=tallinn_coldsnap&controller=lumen_milp", { waitUntil: "load" });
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
  await page.getByRole("tab", { name: "Dispatch" }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, "bottom-dispatch.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootWeatherWithLayerOn(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  const runIdPromise = watchForRunId(page);
  await page.goto("http://localhost:3000/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=8", { waitUntil: "load" });
  await waitForMapIdle(page);
  await waitForFirstTick(page);
  await page.getByRole("checkbox", { name: "Weather" }).check();
  await page.getByRole("tab", { name: "Weather" }).click();
  await page.waitForTimeout(500); // let the IDW raster canvas paint after the toggle
  await page.screenshot({ path: path.join(OUT_DIR, "bottom-weather.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootProposalCard(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  // The agent worker's watcher now raises a real proposal on risk-state change within a run's own
  // tick loop — no mock needed (S6 fix round item 10 landed this; a coldsnap run reaches Warning,
  // and its first proposal, within the first ~20 ticks).
  const runIdPromise = watchForRunId(page);
  await page.goto("http://localhost:3000/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=24", { waitUntil: "load" });
  await waitForMapIdle(page);
  await page.getByTestId("proposal-card").waitFor({ timeout: 60000 });
  await page.screenshot({ path: path.join(OUT_DIR, "agent-proposal-card.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootReplayWithData(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  // The page's own "Run comparison" button doesn't expose max_ticks — cap it here so this capture
  // finishes quickly instead of waiting out a full 288-tick, four-controller compare run.
  await page.route("**/compare", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    const body = { ...JSON.parse(route.request().postData() ?? "{}"), max_ticks: 40 };
    await route.continue({ postData: JSON.stringify(body) });
  });
  await page.goto("http://localhost:3000/replay", { waitUntil: "load" });
  await page.getByRole("button", { name: "Run comparison" }).click();
  try {
    await page.waitForFunction(() => document.body.innerText.includes("status: completed"), undefined, { timeout: 180000 });
  } catch {
    console.warn("[screenshot-s6-fixes] compare run did not complete within 180s — capturing current state anyway");
  }
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT_DIR, "replay-shell.png") });
  await page.close();
}

const browser = await chromium.launch();
await shootDrawerTelemetry(browser);
await shootDispatch(browser);
await shootWeatherWithLayerOn(browser);
await shootProposalCard(browser);
await shootReplayWithData(browser);
await browser.close();
console.log("Saved S6 fix-round screenshots to", OUT_DIR);
