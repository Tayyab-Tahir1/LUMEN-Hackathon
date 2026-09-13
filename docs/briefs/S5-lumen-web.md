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
