# S7 web fix round 1 — worker `lumen-s7-web` (Opus review + supervisor screenshot check, 2026-09-16)

Fix all; tests first for behavioural changes. Same scope as the S7 brief. No commits.

## CRITICAL
1. **Service worker poisons the operator console.** `web/public/sw.js:113-115` caches every cross-origin GET
   stale-while-revalidate with scope `/` (`ServiceWorkerRegister.tsx:11`), so `/console` polling of
   `GET /runs/{id}` is one poll behind forever and survives API restarts. Fix: register with
   `{ scope: "/citizen/" }` (serve sw.js at `/citizen/sw.js` or set `Service-Worker-Allowed`), cache only an
   allowlist the citizen screens need (`/consumers/*`, `/cities/tallinn`, `/alerts`), network-first, and
   `event.waitUntil` the revalidation (H8). Cap the runtime cache (LRU, e.g. 60 entries) and never cache
   `/runs/*` (H9). Add a vitest for the allowlist function and an e2e check that the console still updates
   after a citizen route was opened.
2. **Unbounded strings + unbounded in-memory stores** `schemas.py:209-214`, `routes_citizen.py:44-46,96`:
   `max_length` on `note` (280), `hub_id`, `persona`, `profile_id`, `name` (80), `address` (160); stores as
   `deque(maxlen=5000)` (check-ins, alert log) and a capped dict for profiles (evict oldest past 5000). Tests.

## HIGH
3. Check-in impersonation `routes_citizen.py:93-97`: `profile_id` must exist in `_PROFILES` (404 otherwise)
   and the check-in's `cell_id` must equal the profile's cell unless the kind is `outage` with a note. Test.
4. Privacy copy `PersonaChooser.tsx:77-78` says "Your data stays on this phone" while `activateProfile.ts`
   POSTs name, address, household, medical flag. Replace with honest copy ("Demo account: your profile is
   stored on this phone and mirrored to the Lumen demo server; delete it any time in Settings") and an explicit
   checkbox before the POST.
5. Fabricated guidance: delete the hardcoded storm banner `EverydayHome.tsx:38` (use the run's risk signals /
   weather query or show nothing); `CrisisHome.tsx:29,52` rotation strip must come from the run (group schedule
   from the rotating scheduler via the API if exposed; otherwise label on screen "Illustrative rotation, not
   your schedule") and drop "Heating pumps … stay on the whole time".
6. `CrisisHome.tsx:54-61`: show "Your EV is helping / discharging / € earned" only when
   `evSession.v2gCapable && profile.v2g.optIn`; non-V2G cars get the pre-charge message. Name the tariff constant
   (`CRISIS_TARIFF_EUR_PER_KWH`) in one place and show it in the V2G consent step too.
7. `CrisisActions.tsx:28-31`: `onError` with retry UI; queue failed / offline check-ins in localStorage and
   replay when online (this is the whole point of "I need help" offline). e2e: offline → need help → online →
   appears on the Welfare tab.
8. Depot duplicate keys `depotVehicles.ts:71`: id = `${prefix}-${assetId}-${i}`; per-vehicle charger kW =
   cluster kW / n (M8).
9. SW precache `sw.js:16-24,33`: generate the manifest at build (`scripts/gen-sw-precache-manifest.mjs`
   already exists — include `_next/static` chunks and a build hash in `CACHE_VERSION`); same-origin
   `/_next/static/` cache-first branch; remove the non-existent `/citizen/settings` entry until item 11 adds it.
10. Theme leak (supervisor screenshot `citizen-onboarding-3-vehicle-filled.png`): below the model list the
    charger chips, departure time, min-SoC field and back/next render in the dark console theme. The citizen
    layout must override every token the console sets (inputs, chips, buttons); check all five onboarding steps
    and the settings screen at 390×844 and re-shoot.

## Addendum items you skipped (Tayyab asked for these explicitly)
11. `/citizen/settings`: every profile field editable (same step components), avatar initials, "delete my
    data" (clears localStorage + `DELETE /citizen/profiles/{id}`), link from the home header.
12. V2G contact preference (push / SMS / call) in the consent step and the profile model.
13. Nearest powered resilience hub in crisis mode (`citizen-crisis-s7.png` says none registered): hubs = T1
    shelters + resilience centres from the site registry; pick the nearest energised one to the profile's cell
    centroid, show name, walking distance (haversine × 1.3), and "powered / not powered" from the run.
14. Console welfare **map** layer (brief item 4): deck.gl layer with per-cell counts and need-help pins,
    toggle in LayersBox; keep the tab.

## MEDIUM
15. Hydration: `OnboardingWizard.tsx:30` and `DepotView.tsx:19` read localStorage / randomUUID in render —
    init null, hydrate in `useEffect`. `new Date()` in render (`useCitizenHome.ts:64,77`, `StatusHeader.tsx:14`,
    `EverydayHome.tsx:25`) → use `dataUpdatedAt`; greeting by real hour (`StatusHeader.tsx:18`) and e2e updated.
16. NaN guards: `PriceStrip.tsx:9,32-33`, `UsageChart.tsx:16`, `energyModel.ts:175-176`. Tests with short/empty
    arrays.
17. Address resolution copy `StepProfile.tsx:67`: keep "Approximate — placed in a cell within your district"
    after resolution. Medical toggle copy `StepProfile.tsx:86`: say what it does today (priority alerts segment
    `vulnerable`), and actually include the profile in the `vulnerable` alert segment on the API side.
18. Crisis trigger `citizenQueries.ts:112`: do not fail open to "normal" on error — show a "cannot reach Lumen"
    state; `CitizenHomeScreen.tsx:27,34` import `modeForRiskState` and pass the true state to the pill.
19. Bottom nav `BottomNav.tsx:36-40`: the My EV / Outages / Alerts tabs must go somewhere (sections or routes);
    `aria-label`, `aria-current`. Crisis toggle `aria-label` + `aria-pressed`.
20. localStorage boundary: runtime shape check for profile / draft / offline cache (`profile.ts:147`,
    `onboardingDraft.ts:23`, `offlineCache.ts:26`); remove `as` casts in `energyModel.ts:23-37` by narrowing
    the generated type.
21. e2e (`citizen.spec.ts`): no `waitForTimeout`; unique locators; reset the citizen store between tests
    (add `POST /citizen/_reset` behind `LUMEN_TEST=1` or use `reset_citizen_store` via a fixture); delete the
    MILP run at the end; remove `void runId`.
22. Assistant `CitizenAssistant.tsx:22` error state; Welfare tab note clamp (`WelfareTab.tsx:52`).
LOW: `_validate_cell_id` lru_cache; tests for length caps and spoofing; SW manifest cache-busting.

## DoD
sim: pytest green, ruff. web: lint, tsc, vitest, build, Playwright (all, plus the new offline check-in and
console-still-live tests). Re-shoot all citizen screens (390×844) incl. settings and the fixed vehicle step,
welfare map layer at 1440×900. Reply with outputs and the screenshot list.
