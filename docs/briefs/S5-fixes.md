# S5 fix round — worker `lumen-s5-web`

Supervisor verification: lint / tsc / 36 unit tests / build pass here too. Live check in a real Chrome on a normal
connection: the basemap STILL does not paint, so the "sandbox network" explanation is wrong. Evidence:
`GET https://tiles.openfreemap.org/styles/dark` 200, `/planet` TileJSON 200, sprite JSON+PNG 200, then **zero tile or
glyph requests**; the maplibre canvas is 1058×484 and visible; no console errors; maplibre CSS present. Also seen:
two `POST /runs` on page load (two full 288-tick MILP runs), and `GET /runs/{id}` polled every second.
Two reviewers (Opus: map/data layer, Sonnet: components/config) produced the list below. Fix everything in
"Blockers" and "High"; do "Parity" as far as the DoD stays green; report anything you cannot do with the reason.

## Blockers
1. **Basemap** — `lib/map/basemap.ts` probes only the style JSON, which always succeeds, so the Esri fallback is
   unreachable; `MapPanel.tsx` has no `onError`. Restructure: start on the Esri raster style (it paints; verified
   `tile/10/300/580` → 200), then upgrade to the OpenFreeMap vector style only after a real `sourcedata`/`idle`
   event proves tiles render; log `map.on("error")`; add a 6 s watchdog that reverts to Esri if no tile arrives.
   Find the actual reason vector tiles never load (suspects: maplibre-gl 6.x worker `new Worker(new URL(..),
   {type:"module"})` under Turbopack; pin `maplibre-gl@^5` to match react-map-gl 8's tested range and retest; check
   `transformRequest`). Cache the Tallinn extent (zoom 10–13) of the Esri raster under `web/public/basemap/` for
   the offline demo, with a style that points at it when `NEXT_PUBLIC_OFFLINE=1`.
2. **Inverted precedence zeroes V2G energy** — `lib/store/selectors.ts:53`
   `(d.soc ?? 0) * (d.setpoint_kw ?? 0 === 0 ? 0 : 1)` parses as `(setpoint ?? true) ? 0 : 1`. `soc` is a fraction.
   Compute `v2gAvailableKwh = Σ soc × pool_kwh` where `pool_kwh` comes from the city payload's EV cluster
   (`n_vehicles × kwh × v2g share`, run-invariant, key by asset_id). Add a unit test with a discharging cluster.

## High
3. **WebSocket** `lib/store/useRunStream.ts` — commands sent while `CONNECTING` are dropped and never resent; `seek`
   has no readyState guard; no reconnect. Queue commands, flush on `onopen` (send current playing/speed), guard
   `seek`, capped exponential-backoff reconnect keyed on runId, `try/catch` around `JSON.parse` → status `error`.
4. **Seek undone during playback** `runStore.ts:45-51` — add `followLive`; a scrub sets it false; follow again when
   the playhead reaches the latest tick or play is pressed.
5. **Transit cells painted as islanded** `selectors.ts:14,21` — `transit_cell_ids` are grid-connected pass-through
   cells (`engine/islands.py:85-88`). Derive `islanded` from island membership only.
6. **Enrolled EVs = 118** `page.tsx:86` — sum `n_vehicles` over the city's EV clusters (private + bus + taxi/van
   by cluster kind), not per-tick DER rows. Fleet strip must have the board's 8 tiles: enrolled · plugged in ·
   V2G available (n · MWh) · discharging now (n · MW) · buses at depot · gensets (on · MW, fuel median/min) ·
   grid import + PV · essential served (MW / MW, %). Use tick data where it exists; where a field truly is not in
   `TickRecord` or the city payload, show "—" with a tooltip "not exposed by API yet" and list it in your report.
7. **Expand-to-fullscreen** — lift `expanded` to the wrapper in `page.tsx:115` so map, drawer, legend and layers
   share the fullscreen stacking context; KPI chips float at the top like `map-expanded.png`.
8. **Run creation double-fires** `page.tsx:70-81` — StrictMode double mount creates two 288-tick runs; a slow
   response can win over a newer scenario. Track a request id, ignore stale `onSuccess`, dedupe on mount; stop
   polling `/runs/{id}` once status is `completed`/`failed`.
9. **Survival runway shows zeros until completion** — derive per-tier survival from buffered ticks
   (`cells[].essential_shed_kw` vs `essential_served_kw` per tier, rule `shed > max(1 % demand, 5 kW)`, first
   breaching tick × 0.25 h) and switch to server `kpis` on completion. Baseline bar (site-local) may stay "—" until
   the compare endpoint is wired in S8, but render the bar geometry per the board.
10. **Capacity runway shading** `CapacityRunwayChart.tsx:24,66-75` — the "shortfall" series is the available line
    itself, so the whole area under supply is orange. Shade only `essential − available` where positive (stack on
    top of available, or fill between the two lines). Axis font: literal `"IBM Plex Mono", ui-monospace, monospace`
    (canvas cannot resolve CSS variables).

## Parity with the boards (docs/design/png/console-emergency.png, console-normal.png, map-expanded.png)
11. Site markers as the pictograms from `GLYPHS` in `docs/design/canvas/build_realmap.py` (IconLayer with an SVG
    atlas generated from those paths, tier-coloured background, white glyph); shelters as small dots at console
    zoom; depots as bus glyph, 110 kV supply points as bolt glyph (white when grid-connected, red ring when
    de-energised); defence sites as opaque rotated square outline, one per cell.
12. Hover = summary card (cell: population, essential/total kW, served tiers, EVs plugged/V2G/discharging, EV
    energy, grid-forming, feeder headroom; site: name, tier, kind, genset kW, fuel h, island). Click = drawer.
13. Feeder flows: only island flows from the grid-forming cell to members (not every edge as a thick grid),
    width by kW, arrowheads (deck.gl `LineLayer` + small `IconLayer` head or a `PathLayer` with cap), colour
    #8ad6ea, selected white.
14. Cell fills at the board's opacities over the basemap; district labels (uppercase mono, paint-order stroke).
15. Legend rows exactly as `MapLegend` in the README (dashed district swatch, glyph swatches, grid supply row).
16. Drawer must not cover the map header chips; place it inside the map panel below the header (board: top 12 px
    of the map area, right 12 px, 360 px wide).
17. Bottom tabs: keep shells, but render the board's Event log table (from `risk` transitions in ticks) and
    Islands table (from `islands[]`: anchor, cells, grid-forming, served/essential MW, margin) — both come straight
    from `TickRecord`; that is S5 data, not S6.

## Hygiene
18. Replace `app/favicon.ico` (unchanged create-next-app icon) with the Cell mark; delete
    `public/{file,globe,next,vercel,window}.svg`; rewrite `web/README.md` for this app (stack, env, scripts);
    add `/test-results/` and `/playwright-report/` to `web/.gitignore`; `scripts/screenshot.mjs` waits on
    `map.once("idle")`/a data attribute, not sleeps; move `overlay.setProps` into an effect (`MapPanel.tsx:31`);
    memoise static feature arrays on `city` only (`MapPanel.tsx:80-95`); `cellsById` instead of `cells.find` in the
    fill accessor (`mapLayers.ts:78`); filter edges with unresolvable endpoints (`mapLayers.ts:155,159` draws to
    [0,0]); replace the `as unknown as`/`as any`/`as Record` casts with type guards at the API boundary.

## DoD
Same as the brief: `npm run lint` · `npx tsc --noEmit` · `npm test` · `npm run build` · `npm run test:e2e` with
`make api` running. Add unit tests for #2, #4, #5, #9, #10. Re-capture `docs/design/screens/console-emergency.png`
and `console-normal.png` at 1440×900 on a **full** 288-tick run (emergency at tick 32) with the basemap visibly
painted, and put them side by side with the boards in your report. Reply to "Lumen supervisor fable" with the
outputs and the list of remaining differences.
