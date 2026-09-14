# S5 brief — worker `lumen-s5-web` (Sonnet, routine→core for the map) — web scaffold, design tokens, console shell

Prerequisite: the supervisor runs `/design` first and exports the approved artboards to docs/design/*.png with
docs/design/README.md (board list + notes); those boards are the spec. Read: docs/PLAN.md §4, §8, §8b;
docs/design/README.md; docs/API.md; OpenAPI at http://localhost:8000/openapi.json (run `make api` from repo root).
Load the skills `ui-ux-pro-max`, `frontend-design`, `dataviz` before writing UI or chart code. Next.js 16 has
breaking changes vs training data: read node_modules/next/dist/docs/ when an API surprises you.
Rules: work only in web/ and docs/design/screens/; Node v24 / npm 11 are installed; `npm install` inside web/
is allowed (project-local only); do not commit; keep components < 300 lines; no secrets in the repo.

## Deliverables
1. `web/` Next.js 16 + React 19 + TypeScript strict + Tailwind 4; Zustand (client state), TanStack Query (server
   state), maplibre-gl + deck.gl (+ react-map-gl), echarts (+ echarts-for-react or a thin wrapper); vitest +
   @testing-library; Playwright. `npm run gen:api` generates `web/lib/api/types.ts` from the OpenAPI JSON
   (openapi-typescript); typed client in `web/lib/api/client.ts` with the base URL from `NEXT_PUBLIC_API_URL`.
2. Design system: `web/styles/tokens.css` (OKLCH palette; semantic colours for tiers T0D/T0/T1/T2/T3/T4, cell
   states energised/islanded/dark/damaged, risk states Normal→Restoration; type scale; spacing; motion tokens),
   two font families max (a display face + a mono for numbers with tabular-nums), themes: console = dark
   ops-room, citizen = light. Primitives in `web/components/ui/` (Panel, Stat, Badge, Tabs, Slider, Button).
3. Routes: `app/(ops)/console` (authority console); `app/(citizen)/` and `app/qr` as placeholders for S7/S9.
4. Console shell per the approved hero board: top fleet strip (enrolled / plugged-in / V2G-available /
   committed / discharging by fleet type, sparklines from the tick stream); left ~60 % MapLibre map: district
   outlines, cells coloured by state (energised / islanded / dark / forced-off), sites by tier (T0D opaque
   markers), chargers/hubs, feeder edges with flow arrows from the tick's island flows, hover card with per-cell
   EV counts and served/shed by tier (no personal data); right column: tier survival-runway bars (strict +
   tolerant) and fleet capacity-runway area chart (available kWh by fleet type over the horizon, reserve band,
   essential-demand line); bottom tabs as shells for S6 (Sankey, SoC histogram, dispatch Gantt, event log);
   scenario + controller pickers; playback bar (play/pause/speed/seek) driving the WebSocket stream; risk state
   ribbon; KPI strip incl. capacity gap.
5. Data layer: create run → subscribe to `/runs/{id}/stream` → ring buffer of TickRecords in Zustand → memoised
   selectors for map layers and charts; URL search params hold scenario, controller, tick.
6. Tests: vitest for selectors, formatters, colour scales, playback reducer; Playwright smoke against `make api`:
   console loads the Tallinn twin, starts tallinn_coldsnap under lumen_milp, map renders 119 cells, runway bars
   change after playback advances.

## DoD (from web/)
`npm run lint` · `npx tsc --noEmit` · `npm test` · `npm run build` · `npm run test:e2e` (API running).
Screenshots at 1440 and 1024 saved to docs/design/screens/console-*.png. Reply to "Lumen supervisor fable"
with the outputs, bundle size from the build summary, and anything skipped.

## Addendum — design is final (14 Sep). Read docs/design/README.md and look at docs/design/png/ before any UI code.
- Boards are the spec, pixel-level: match `console-emergency.png` for the console shell (top bar, fleet strip, map
  60 %, right column survival runway + capacity runway + gap tile, bottom tabs Event log / Islands / Dispatch /
  Power flow / Feeders · pandapower / Actions / Agent audit + playback bar). `console-normal.png` is the same shell in
  normal mode (mode switches by the run's risk state: Normal/Watch → normal layout, Warning and above → emergency).
- Tokens exactly as in README (hex values, IBM Plex Sans + Mono from Google Fonts with a local fallback stack).
  Put them in `web/styles/tokens.css`; no other colours. Logo = `<LumenMark/>` ported from `boards_common.logo()`.
- Map per README: MapLibre + deck.gl; keyless dark basemap (OpenFreeMap "dark" style first; fall back to the Esri
  raster; cache the Tallinn extent under `web/public/basemap/` for offline); the site pictograms, depots and 110 kV
  supply points are in scope for S5 (`GLYPHS` / `GRID_POINTS` / `DEPOTS` in docs/design/canvas/build_realmap.py are
  the reference geometry); legend + layers box + hover card + expand to full-screen.
- Inspector drawer (one component, tabs Overview/Telemetry/Power flow/Actions/Log) is in scope for cells, sites and
  feeders in S5; depot/vehicle drawers come in S7. Content per `map-expanded.png` and the MapPrototype board's data
  shape (see `static DATA` in `MapPrototype.dc.html`: cells, sites, edges).
- Units: SI only (kW/MW, kV, A, Hz). Convert pandapower p.u. with the nominal voltage before display.
- Capacity runway is NOT a stacked area: total available vs essential with shortfall shading + per-source rows.
- Deliverable 3 changes: only `app/(ops)/console` this session; citizen and qr placeholders may be empty routes.
- Screenshots to compare against the boards: docs/design/screens/console-emergency.png and console-normal.png at
  1440×900 (2x). Report visible differences from the boards honestly rather than hiding them.
