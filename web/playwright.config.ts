import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: 0,
  // Found running the full suite for real (S9): the default worker count (CPU-core based) lets
  // more spec files create their own run -- and open their own WS stream -- at the same time than
  // `LUMEN_MAX_CONCURRENT_RUNS` (2, sim/lumen_sim/api/runs.py) has solve slots for, and/or than
  // Chromium's per-origin connection limit comfortably serves for one browser context, so extra
  // demand queues and cascades timeouts into unrelated tests. `workers: 2` (matching the API's own
  // ceiling) cut this down but did not eliminate it: `citizen.spec.ts:85` still failed in every
  // full-suite run (including a run with nothing else on the machine) while passing 1/1 run in
  // isolation (`--grep`, `--workers 1`) -- test-layout contention, confirmed, not app logic (the
  // component under test, AlertsPublisher.tsx, has no bug: its Publish button was still correctly
  // `disabled` -- publishMutation.isPending -- when the failing snapshot was captured, meaning the
  // request was genuinely still in flight, not silently dropped). Fully serial removes any
  // possibility of two spec files' pages/runs/sockets competing for the same origin's shared
  // resources; the suite is short enough that this costs a few extra minutes, not a redesign.
  workers: 1,
  use: {
    baseURL: "http://localhost:3000",
    screenshot: "only-on-failure",
  },
  webServer: {
    // This config only builds/serves the web app -- the API is external and must already be
    // running with `LUMEN_TEST=1` (enables citizen.spec.ts's `/citizen/_reset`) and no `--reload`.
    command: "npm run build && npm run start",
    // NEXT_PUBLIC_E2E gates the window.__lumenTest deterministic-click hook (MapPanel.tsx, S9 fix)
    // -- must be set before `npm run build` since it's inlined into the client bundle at build
    // time. `reuseExistingServer` means a server already up at :3000 from something else (e.g.
    // `make demo`, built without this flag) is reused as-is and won't have the hook; run `make
    // stop` first if console-s6.spec.ts fails to find it.
    env: { NEXT_PUBLIC_E2E: "1" },
    url: "http://localhost:3000",
    reuseExistingServer: true,
    timeout: 180_000,
  },
});
