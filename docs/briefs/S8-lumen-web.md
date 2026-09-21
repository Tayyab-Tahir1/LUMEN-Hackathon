# S8 brief — worker `lumen-s8-web` (Sonnet) — replay compare, live toggle, transport pictograms, everyday polish

Read first: docs/PROGRESS.md (S7 entry + "Carried to S8"), docs/PLAN.md §8 (visualisation catalogue, replay
compare, playback), docs/design/README.md (pictograms incl. airport/port/rail/bus/tram), docs/API.md, web/README.md,
`web/app/(ops)/replay`, `web/components/replay/`, `web/lib/citizen/`, docs/briefs/S8-lumen-sim.md (interfaces
the sim worker publishes in docs/API.md within its first hour — mock until live).
Rules: web/ and docs/design/screens/ only; no commits; no global installs; load ui-ux-pro-max, frontend-design,
dataviz before UI/chart code; Next.js 16 docs in node_modules/next/dist/docs/; tests first; components < 300
lines; SI units; every chart follows the design-system chart rules (one axis, fixed categorical order, legend).

## Deliverables
1. **Replay compare view** `/replay` per the plan: preset picker (all 8), two synced panels (current practice
   vs Lumen) with the map state, survival runway bars per tier, capacity runway, and a headline delta card
   ("+X h T0 survival, −Y MWh unserved, Z people-hours sheltered"); a narrative strip with the anchor facts and
   sources from the API; scrub/play synced across both panels; export the delta card as PNG (for the slide).
2. **Live toggle** in the console top bar: state from `GET /live/status`, refresh via `POST /live/refresh`,
   per-feed age chips, stale styling; Elering live tab shows the fetched values with timestamps.
3. **Transport pictograms** on the console map: airport, port/ferry terminal, rail station, bus terminal, tram
   depot from the extended site registry, drawn with the glyphs in docs/design/README.md at the sizes in the
   table, zoom-gated like the other small-tier kinds, hover cards, legend rows.
4. **Hubs layer + tab**: `GET /runs/{id}/hubs` → hub markers (powered / not), assigned volunteer EVs count,
   committed kW; emergency bottom tab "Hubs" with the assignment table; the PWA crisis screen's nearest-hub card
   reads the same endpoint (powered state, queue).
5. **Rotation strip made real**: PWA "your street" strip from `GET /runs/{id}/schedule?group=`; the
   illustrative label disappears when the schedule comes from the run; Outages tab shows the 24 h timetable.
6. **Everyday mode polish**: price strip and CO₂ from the new persona fields, PV production + forecast band
   card for prosumers (from `pv_forecast_kw`), week-on-week bars, projected monthly bill using the profile's
   tariff, "shift X kWh" tip computed from real peak/off-peak split; My EV tab (sessions, kWh, cost, savings,
   next departure); Alerts tab = inbox.
7. **Carry-overs**: delete the inert `DECORATIVE_VETO_COUNTDOWN_S` fallback in ProposalCard.tsx; depot per-vehicle
   rows labelled "modelled" in the UI; welfare priority badge for vulnerable profiles.

## DoD
`npm run lint` · `npx tsc --noEmit` · `npm test` · `npm run build` · `npm run test:e2e` (API running; new e2e:
replay of valencia_blackout shows a positive T0 delta; live toggle refresh updates the age chip; PWA rotation
strip renders from the schedule endpoint). Screenshots: replay view 1440×900 for two presets, console with
transport + hubs layers, PWA everyday/My EV/Outages at 390×844. Reply to "Lumen supervisor fable" with outputs,
screenshot list, remaining gaps. Stop your servers when told the session is accepted.
