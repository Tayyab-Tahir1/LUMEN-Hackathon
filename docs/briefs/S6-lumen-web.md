# S6 brief — worker `lumen-s6-web` (Sonnet) — console depth

Read first: docs/PROGRESS.md (S5 entry + "Carried to S6"), docs/design/README.md, the boards docs/design/png/
console-emergency.png, console-normal.png, map-expanded.png, proposal-card.png, docs/API.md, web/README.md.
Rules: web/ and docs/design/screens/ only; no commits; no global installs; load ui-ux-pro-max, frontend-design,
dataviz before UI/chart code; Next.js 16 docs in node_modules/next/dist/docs/; tests first (vitest); components
< 300 lines. The API worker `lumen-s6-agent` works in sim/ in parallel: agent endpoints arrive during the session
(see "Interfaces"); build against docs/API.md and mock until they are live.

## Deliverables
1. S5 carry-overs: zoom-gated small-tier pictograms + hit target ≥ 24 px; shelter house glyph at expanded zoom;
   double-click zoom; offline basemap tile cache for the Tallinn extent (`NEXT_PUBLIC_OFFLINE=1`); remove the
   remaining `as` casts at the API boundary with type guards.
2. Inspector drawer tabs for cell, site and feeder: Overview (done) · Telemetry (kV, A, Hz, PF from the powerflow
   endpoint, converted from p.u. with 20 kV / 0.4 kV nominal) · Power flow (island path, headroom) · Actions (shed /
   restore cell via POST /runs/{id}/cells/{cell}/shed|restore with second confirmation; breaker ops disabled for
   the agent) · Log (events touching the object).
3. Bottom tabs, emergency: Dispatch (per-island setpoint table from tick.der + planned_vs_applied), Power flow
   (pandapower voltages/loadings per district, violations flagged), Feeders · pandapower (line loadings table),
   Actions (readiness actions from GET /runs/{id}/actions with approve/reject → POST), Agent audit (proposals and
   decisions from the agent endpoints). Normal mode: Readiness checklist, Watchlist (risk signals from ticks),
   Smart charging, Elering live (GET /grid/live), Weather (GET /weather/tallinn + a deck.gl BitmapLayer IDW raster
   with the blue→red legend and 72 h scrubber, layer toggle "Weather").
4. Agent proposal cards per proposal-card.png: why-now, KPI deltas, setpoint table, evidence, autonomy note,
   approve / edit / reject; veto countdown for L2; "pause agent" control in the top bar; audit log tab.
5. Degraded-mode UI: when the cyber scenario sets telemetry stale, show the stale-data banner, disable remote
   breaker controls, switch the map to the manual-mode styling.
6. Alerts publisher: segment (cell / group / tier / EV owners / vulnerable) × channel → POST /alerts, with the
   agent's multilingual draft when available.
7. Replay compare shell (two synced panels, current practice vs Lumen) using POST /compare — data only, charts
   can be simple.

## Interfaces (from lumen-s6-agent; mock until live)
GET /runs/{id}/agent/proposals → [{proposal_id, tick, autonomy, title, why_now, kpi_deltas, setpoints[],
evidence[], status}] · POST /runs/{id}/agent/proposals/{pid} {decision, note} · GET /runs/{id}/agent/audit ·
POST /runs/{id}/agent/pause · POST /agent/alerts/draft {segment, languages[]} → {drafts{lang:text}} ·
POST /agent/citizen {persona, question} → {answer, grounded_on[]}.

## DoD
`npm run lint` · `npx tsc --noEmit` · `npm test` · `npm run build` · `npm run test:e2e` (API running; add e2e:
open a cell drawer, approve a proposal, publish an alert). Screenshots at 1440×900 for each new tab/state in
docs/design/screens/. Reply to "Lumen supervisor fable" with outputs, screenshots list, remaining gaps.
