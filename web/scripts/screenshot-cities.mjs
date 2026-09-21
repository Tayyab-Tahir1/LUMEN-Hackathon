import { chromium } from "playwright-core";
import path from "node:path";

const OUT_DIR = path.resolve(import.meta.dirname, "..", "..", "docs", "design", "screens");
const BASE_URL = "http://localhost:3000";

/**
 * Console screenshots on the two new pilot city packs (S8 pilot-fix follow-up, "city picker"
 * scope's DoD: "screenshots of the console on Helsinki and Valencia at 1440x900"). `maxTicks=8`
 * keeps the MILP solve fast -- this is verifying the city picker actually swapped the twin/map, not
 * exercising the full-horizon run the pilot worker already acceptance-tested server-side.
 *
 * Captures right as the map goes idle, deliberately BEFORE the run's first tick streams in --
 * an earlier version waited an extra 500ms "to let deck.gl settle", which was long enough for one
 * city's first tick (and, for `valencia_blackout` specifically, an immediate agent proposal card)
 * to land but not the other's, producing inconsistent screenshots that looked like a per-city KPI
 * bug rather than the capture-timing race it actually was (supervisor follow-up item 5). The
 * pre-tick "--" KPI state is consistent and content-stable for every city; DER-inventory-derived
 * figures (enrolled EVs, cell/district counts, V2G flexibility) don't need a tick at all and
 * already render correctly at this point.
 */
async function captureCity(browser, cityId, scenarioId, filename) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(`${BASE_URL}/console?city=${cityId}&scenario=${scenarioId}&controller=lumen_milp&maxTicks=8`);

  const map = page.getByTestId("map-panel");
  await map.waitFor({ state: "visible" });
  await page.waitForFunction(() => document.querySelector('[data-testid="map-panel"]')?.getAttribute("data-cell-count") !== "0", { timeout: 20_000 });
  await page.waitForFunction(() => document.querySelector('[data-testid="map-panel"]')?.getAttribute("data-map-idle") === "true", { timeout: 20_000 });
  // The fleet strip's per-tick figures (Plugged in, V2G available, ...) read `currentTick`, which
  // tracks the PLAYHEAD (`playback.tick`), not "the latest tick received" -- they stay at their
  // pre-play "--" placeholder forever until playback actually starts, regardless of how many ticks
  // have streamed into the buffer in the background. An earlier version of this script screenshot
  // without ever pressing play, so whether a given city's shot showed real numbers or dashes came
  // down to unrelated timing noise elsewhere on the page, not a genuine per-city difference
  // (supervisor follow-up item 5) -- pressing play here makes both cities' shots consistent AND
  // representative of what the console actually looks like in use.
  await page.getByRole("button", { name: /play/i }).click();
  await page
    .waitForFunction(() => document.querySelector('[title="DER inventory still loading"]') === null, { timeout: 15_000 })
    .catch(() => {}); // best-effort -- still screenshot on a slow solve rather than fail the whole script

  // `valencia_blackout` starts every island proposal at tick 0 (total blackout from t=0, unlike
  // Helsinki's gradually-ramping cold snap) -- the agent's own proposal card would otherwise cover
  // most of the map in that screenshot. Cosmetic, screenshot-only: hides it via CSS rather than
  // clicking Approve/Reject, which would leave a real decision in the run's audit log for a shot
  // that's just meant to show the twin.
  await page.addStyleTag({ content: '[data-testid="proposal-card"] { display: none !important; }' });

  await page.screenshot({ path: path.join(OUT_DIR, filename) });
  await page.close();
}

async function main() {
  const browser = await chromium.launch();
  try {
    await captureCity(browser, "helsinki", "tallinn_coldsnap", "console-helsinki.png");
    await captureCity(browser, "valencia", "valencia_blackout", "console-valencia.png");
  } finally {
    await browser.close();
  }
  console.log(`Wrote console-helsinki.png and console-valencia.png to ${OUT_DIR}`);
}

main();
