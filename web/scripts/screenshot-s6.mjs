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
    console.warn("[screenshot-s6] map never reached data-map-idle=true within 15s — capturing anyway");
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
    console.warn("[screenshot-s6] no capacity-runway tick buffered within 8s — capturing anyway");
  }
}

async function openConsole(browser, { scenario = "tallinn_coldsnap", controller = "lumen_milp", maxTicks = 8 } = {}) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  const runIdPromise = watchForRunId(page);
  await page.goto(`http://localhost:3000/console?scenario=${scenario}&controller=${controller}&maxTicks=${maxTicks}`, {
    waitUntil: "load",
  });
  await waitForMapIdle(page);
  await waitForFirstTick(page);
  return { page, runIdPromise };
}

async function shootDrawerTabs(browser) {
  const { page, runIdPromise } = await openConsole(browser);
  await page.getByRole("checkbox", { name: "Sites" }).uncheck();
  const canvas = page.getByTestId("map-panel").locator("canvas").first();
  const box = await canvas.boundingBox();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await page.getByRole("tab", { name: "Overview" }).waitFor();

  await page.screenshot({ path: path.join(OUT_DIR, "drawer-overview.png") });

  for (const [name, file] of [
    ["Telemetry", "drawer-telemetry.png"],
    ["Power flow", "drawer-power-flow.png"],
    ["Actions", "drawer-actions.png"],
    ["Log", "drawer-log.png"],
  ]) {
    await page.getByRole("tab", { name }).click();
    await page.screenshot({ path: path.join(OUT_DIR, file) });
  }

  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootBottomTabsNormal(browser) {
  const { page, runIdPromise } = await openConsole(browser);
  const tabs = [
    ["Readiness checklist", "bottom-readiness-checklist.png"],
    ["Watchlist", "bottom-watchlist.png"],
    ["Smart charging", "bottom-smart-charging.png"],
    ["Elering live", "bottom-elering-live.png"],
    ["Weather", "bottom-weather.png"],
  ];
  for (const [name, file] of tabs) {
    await page.getByRole("tab", { name }).click();
    await page.waitForTimeout(300); // let the tab's own async query settle before capture
    await page.screenshot({ path: path.join(OUT_DIR, file) });
  }
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootBottomTabsEmergency(browser) {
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

  const tabs = [
    ["Dispatch", "bottom-dispatch.png"],
    ["Power flow", "bottom-powerflow-emergency.png"],
    ["Feeders", "bottom-feeders-pandapower.png"],
    ["Actions", "bottom-actions-emergency.png"],
    ["Agent audit", "bottom-agent-audit.png"],
  ];
  for (const [name, file] of tabs) {
    await page.getByRole("tab", { name }).click();
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(OUT_DIR, file) });
  }
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootDegradedMode(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  const runIdPromise = watchForRunId(page);
  // cyber_scada is the scenario that raises risk.degraded_mode (SCADA-lost cyber incident).
  await page.goto("http://localhost:3000/console?scenario=cyber_scada&controller=lumen_milp&maxTicks=40", { waitUntil: "load" });
  await waitForMapIdle(page);
  await page.getByRole("button", { name: /play/i }).click();
  try {
    await page.waitForSelector("text=MANUAL MODE", { timeout: 60000 });
  } catch {
    console.warn("[screenshot-s6] degraded mode banner never appeared within 60s of ticks — capturing whatever state is current");
  }
  await page.getByRole("button", { name: /pause/i }).click().catch(() => {});
  await page.screenshot({ path: path.join(OUT_DIR, "degraded-mode.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootAlertsPublisher(browser) {
  const { page, runIdPromise } = await openConsole(browser);
  await page.getByRole("button", { name: "Publish alert" }).click();
  await page.getByRole("dialog", { name: "Publish alert" }).waitFor();
  await page.screenshot({ path: path.join(OUT_DIR, "alerts-publisher.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootProposalCard(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  // A watcher runs inside every run's tick loop and raises a real propose_dispatch/hub-assignment
  // proposal on risk-state change — a tallinn_coldsnap run reaches Warning (and its first proposal)
  // within the first ~20 ticks, so no mock is needed (S6 fix round item 10).
  const runIdPromise = watchForRunId(page);
  await page.goto("http://localhost:3000/console?scenario=tallinn_coldsnap&controller=lumen_milp&maxTicks=24", { waitUntil: "load" });
  await waitForMapIdle(page);
  await page.getByTestId("proposal-card").waitFor({ timeout: 60000 });
  await page.screenshot({ path: path.join(OUT_DIR, "agent-proposal-card.png") });
  await page.close();
  await deleteRun(await runIdPromise);
}

async function shootReplay(browser) {
  const page = await browser.newPage({ viewport: VIEWPORT, deviceScaleFactor: 2 });
  await page.goto("http://localhost:3000/replay", { waitUntil: "load" });
  await page.screenshot({ path: path.join(OUT_DIR, "replay-shell.png") });
  await page.close();
}

const browser = await chromium.launch();
await shootDrawerTabs(browser);
await shootBottomTabsNormal(browser);
await shootBottomTabsEmergency(browser);
await shootDegradedMode(browser);
await shootAlertsPublisher(browser);
await shootProposalCard(browser);
await shootReplay(browser);
await browser.close();
console.log("Saved S6 screenshots to", OUT_DIR);
