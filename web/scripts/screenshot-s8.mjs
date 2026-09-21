import { chromium } from "playwright-core";
import path from "node:path";

const OUT_DIR = path.resolve(import.meta.dirname, "..", "..", "docs", "design", "screens");
const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const BASE_URL = "http://localhost:3000";

/**
 * S8 screenshot capture (docs/briefs/S8-lumen-web.md's DoD): replay view for two presets, console
 * with transport + hubs layers, PWA everyday/My EV/Outages at 390x844. Separate from
 * `scripts/screenshot.mjs` (console-only, S5) since these span three very different pages/viewports.
 * Requires `make api` (with `LUMEN_TEST=1` for the citizen reset) and `npm run build && npm run
 * start` both running.
 */

async function resetCitizenStore() {
  await fetch(`${API_BASE}/citizen/_reset`, { method: "POST" }).catch(() => {});
}

async function captureReplay(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(`${BASE_URL}/replay`);
  await page.getByRole("tab", { name: "Tallinn cold snap" }).click();
  await page.getByText(/^\+\d+ h .+ survival$/).waitFor();
  await page.screenshot({ path: path.join(OUT_DIR, "replay-tallinn-coldsnap.png") });

  await page.getByRole("tab", { name: "Iberian Peninsula blackout" }).click();
  await page.getByText(/^\+\d+ h .+ survival$/).waitFor();
  await page.screenshot({ path: path.join(OUT_DIR, "replay-valencia-blackout.png") });
  await page.close();
}

async function captureConsole(browser) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const runIdPromise = page
    .waitForResponse((r) => r.request().method() === "POST" && /\/runs$/.test(new URL(r.url()).pathname), { timeout: 15000 })
    .then((r) => r.json())
    .then((b) => b.run_id)
    .catch(() => null);
  // No maxTicks cap: the hubs layer only renders in emergency mode (MapPanel.tsx), and coldsnap's
  // own Readiness->Emergency transition doesn't land until ~tick 32 (docs/PROGRESS.md's S5 entry) --
  // capturing early would show neither hubs nor the emergency map palette.
  await page.goto(`${BASE_URL}/console?scenario=tallinn_coldsnap&controller=lumen_milp`);
  const runId = await runIdPromise;

  const map = page.getByTestId("map-panel");
  await map.waitFor({ state: "visible" });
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
  // Zoom in a couple of steps so any zoom-gated small-tier/transport markers are visible too, not
  // just the always-on T0/T0-D pictograms.
  await map.click();
  for (let i = 0; i < 3; i++) await page.keyboard.press("Equal");
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(OUT_DIR, "console-transport-hubs.png") });

  if (runId) await fetch(`${API_BASE}/runs/${runId}`, { method: "DELETE" }).catch(() => {});
  await page.close();
}

async function pickEvOwnerPersona(page) {
  await page.getByRole("checkbox", { name: /profile is stored on this phone/ }).check();
  await page.getByText("EV owner").click();
  await page.waitForURL(/\/citizen\/home/, { timeout: 20000 });
}

async function capturePwa(browser) {
  await resetCitizenStore();
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.goto(`${BASE_URL}/citizen/start`);
  await pickEvOwnerPersona(page);

  await page.getByText("Today", { exact: true }).waitFor();
  await page.screenshot({ path: path.join(OUT_DIR, "citizen-everyday-s8.png") });

  await page.getByRole("link", { name: "My EV" }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(OUT_DIR, "citizen-my-ev.png") });

  // Outages (the real rotation strip) only renders in crisis mode -- the everyday page has no
  // #outages target (BottomNav.tsx's own comment: "nothing to show" there).
  await page.getByRole("button", { name: "Toggle crisis mode (demo)" }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(OUT_DIR, "citizen-outages.png") });

  await page.close();
}

async function main() {
  const browser = await chromium.launch();
  try {
    await captureReplay(browser);
    await captureConsole(browser);
    await capturePwa(browser);
  } finally {
    await browser.close();
  }
  console.log(`Screenshots written to ${OUT_DIR}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
