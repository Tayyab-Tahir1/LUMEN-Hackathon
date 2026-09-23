# Lumen — progress log

Read `docs/PLAN.md` first. Each session appends an entry here: date, session id, what was done, DoD output
summary, open issues, next step. Supervisor sessions own this file; workers report, supervisor writes.

## 2026-09-07 — S0 (planning, supervisor `tehnopol-16`)
- Plan finalised with Tayyab and copied to `docs/PLAN.md`.
- Repo initialised; conda env `lumen` (python 3.12) creation started.
- Next: S1 — domain model + Overpass data pipeline for Tallinn (worker `lumen-sim`).

## 2026-09-08 — S1 (supervisor "Lumen supervisor fable", worker `lumen-sim` on Sonnet/high/auto)
- Built: `sim/` package `lumen_sim` — domain models (Tier T0D/T0–T4 with weights + sheddable, Site, Cell, FeederEdge,
  District with polygon, City, EVCluster/Battery/PV/Genset with ids), OSM tag→tier map, Overpass fetch with mirror
  retry + remark/timeout detection + `--from-cache`, 1.5 km cell partition with hashed 6×2 rotating groups, feeder
  edges (shared boundary > 50 m, cross-district gap bridging), Tallinn snapshot under `sim/data/tallinn/`.
- Verified by supervisor: 85 tests pass, ruff clean; every site inside its cell; graph = mainland + Aegna;
  population total 449,997 (0 clipped); tiers T0 41 (16 hospitals, 24 telecom, water), T0D 36, T1 352, T2 140,
  T4 390 (253 chargers, 137 industrial); 223 out-of-city sites dropped.
- Caught in review before acceptance: fire hydrants/lighting masts classified as critical (462 + 85), site→cell
  index scramble (100 % wrong), corner-only edges (228), disconnected Haabersti, silent Overpass timeouts.
- Open: 47 cells with population 0 (buildings fetched on 60 % bbox) → live re-fetch at S2 start; amenity=shelter
  now fetched but not yet in cache; Lviv/Valencia city configs not yet added (S8).
- Not committed (Tayyab commits on request).

## 2026-09-08 → 09-11 — S2 (worker `lumen-s2-sim`, Sonnet/high/auto; two fix rounds)
- Built: full-bbox Tallinn re-fetch (population-zero cells 47→7, density cap 15k/km²), synth_loads (floor area by
  kind, essential/comfort split, district-heating-aware heating term, peak ratio 1.68×), synth_fleet (private EVs,
  V2G buses/vans/taxis, hospital gensets sized to essential peak, T0-D node placement), OCPP-shaped charger
  simulator, engine (clock, state = SimState/ForecastWindow/Actions, islands over feeder graph with edge caps,
  dispatch by tier with essential-first, rotating scheduler, restoration sequencer, stepper owning genset fuel as
  energy + EV cold derate), three current-practice baselines (Tallinn deficit-driven line rotation ≤ 200 MW,
  Valencia gensets-only, Lviv groups + diesel), presets tallinn_coldsnap + lviv_strike, docs/ENGINE.md, docs/DATA.md.
- Verified by supervisor: 214 tests, ruff clean; coldsnap 72 h: T0/T0-D survive 34 h on gensets under Valencia/Lviv
  baselines, 6 h under Tallinn rotation (no genset use by design); T1–T4 fall at the blackout.
- Opus review caught before acceptance: engine ignored the feeder graph; Tallinn baseline passed population as kW
  and never rotated; infinite grid; restoration ordered alphabetically; fleets could not discharge; controller
  interface too narrow for the MILP.
- Known simplification: islands are computed over de-energised cells only, so a cell re-energised mid-restoration
  can sever a dark hospital from a remote genset (34 h instead of 48 h). S3 MILP flow replaces this.
- Deferred to S3: ChargerFleet aggregation, EV SoC integration from setpoints, DegradedController retrofit to the
  protocol + multi-tick test, T0-D siren/ESTER battery depletion (M4).
- Schedule: S2 closed 3 days late (API outage + two review rounds). S3–S9 compress; S6 agent work may merge into S8.
- Not committed.

## 2026-09-11 → 09-13 — S3 (worker `lumen-s3-opt`, Opus/high/auto; follow-up + review round)
- Built: MILP dispatch (PuLP + HiGHS) over rolling 24 h horizon, 15-min steps: tiered essential-served binaries,
  EV clusters (V2G pool only, cold derate, reserve floor), gensets (on/off, min load, fuel budget), curtailable PV,
  edge flows with caps, grid-forming per island, grid import cap incl. pre-charging; warm start keyed by asset id;
  heuristic fallback; `MilpController` applying first tick; ChargerFleet disaggregation wired into the engine;
  EV SoC integration; DegradedController retrofitted; T0-D siren/ESTER packs; exact min-cost-flow islands with
  energised transit; **islanding modes**: site_local (all baselines + fallback: genset → own site, EV → own home)
  vs coordinated (Lumen only) — the central modelling assumption, documented in ENGINE.md/MODEL.md §9;
  Stepper enforces import cap for all controllers; per-tick `TickRecord` sink, `to_records()/to_dict()`, per-asset
  totals (S4 prerequisites). docs/MODEL.md (formulation, symbols, LP-EMS eq:soc cited, benchmarks, §10 gaps,
  §10a sizing gap).
- Verified by supervisor: 319 tests, ruff clean; run_compare: coldsnap 72 h — Lumen T0-D 72 h (strict 11.5) vs
  6 h; T0 72 h (strict 72) vs strict 6 h for gensets-only; T1 stays 6 h under all controllers because the city is
  DER-short by 6.5 MW at 08:00 (gensets 50.4 + V2G 5.5 MW vs 62.5 MW essential); Lumen unserved T1 essential
  352 MWh vs 435; T0-D 11 kWh vs 13,387. lviv_strike 24 h — strict: Lumen holds T0-D and T1 for 24 h vs 5.5 h /
  0 h. Solve: search mean 0.43 s, max 1.1 s; build 0.13 s; 0 fallbacks.
- Pitch implications: (1) headline = strict survival + unserved-energy deltas, tolerant rule as secondary;
  (2) sizing gap slide: bus depot (+5.7 MW) + private V2G at 30 % (+4.0 MW) close the 6.5 MW gap → this is the
  "what the city must buy" line; (3) site-local vs coordinated islanding is the one-sentence explanation of why
  Lumen matters.
- Open: departure-SoC constraint is a hook only; `restoration_tick` fuel window unset in run_compare (would give the
  controller ground truth). Not committed.

## 2026-09-13 — S4 (worker `lumen-s4-api`, Sonnet/high/auto; one review round + two gap fixes)
- **Owner**: worker `lumen-s4-api`; supervisor "Lumen supervisor fable". **Scope**: sim/, docs/API.md, Makefile.
- **State**: accepted, not committed.
- **Built**: risk/ (13 precursor signals across 6 families, Normal→Watch→Warning→Readiness→Emergency→Restoration with
  hysteresis, degraded mode on cyber signals, 8 readiness actions with L0–L2 autonomy; wired into every preset via
  scenarios/risk_timeline.py; CyberDegradedController substitution); kpi/ (strict+tolerant survival, unserved,
  people-hours sheltered with dynamic shelter activation, resilience score per district, EV-owner earnings, € vs
  diesel baseline with VoLL, CO₂ net + diesel_burned/diesel_co2 gross, capacity gap + lever breakdown for coldsnap);
  scenarios/library.py (cyber_scada, estlink_import_cap, storm_multiday, aging_cable, chp_loss, valencia_blackout
  with anchor numbers); powerflow/ (pandapower MV ring per district, integer parallel scaling, MV 20 kV; converges
  on all 8 presets × 2 controllers, loadings < 61 %); data/{elering,weather}.py + snapshots in sim/data/live/;
  api/ (REST run lifecycle, ticks, powerflow, actions, compare, cities/scenarios typed, weather, grid/live,
  consumers personas with sha256-stable cells, capacity-gap routes with operationIds, alerts log-only, DELETE run,
  run registry cap + LRU, rate limit, CORS env, thread-safe powerflow cache, WebSocket stream with
  play/pause/seek/speed); `make api`; docs/API.md.
- **Evidence** (supervisor): 486 tests pass, ruff clean; API runs reproduce S3 numbers (coldsnap strict T0-D 11.5 h,
  T0 72 h; gap 6,489 kW with levers 5,670 / 4,042 / 108 kW); risk transitions coldsnap (12→Watch, 16→Warning,
  20→Readiness, 24→Emergency), lviv_strike Emergency from tick 0 with 4 actions; powerflow converged with 119
  buses at ticks 2 and 40 on lviv_strike. Review (Sonnet) caught: risk engine unwired, powerflow thread race,
  salted persona hash, untyped /cities. Supervisor probes caught: powerflow non-convergence, lviv risk timeline
  not escalating (ramp_precursor bug for zero-lead events), capacity-gap route naming.
- **Merge gate**: pytest + ruff + live API lifecycle + powerflow on all presets — passed.
- **Open / deferred**: operator actions do not re-simulate (needs interactive stepping mode; S6 agent work or S8);
  POST /alerts logs only (S6/S7 delivery); lever breakdown only for tallinn_coldsnap; people_hours_sheltered is 0
  on coldsnap (shelter policy threshold) → revisit in S8 presets; pandapower net is a sanity layer, not the routing
  graph. Governance: a worker fork overstepped scope and messaged the supervisor directly; skill updated with the
  fork-scoping rule.
- **Schedule**: S4 closed 2 days late vs plan (13 Sep vs 11 Sep). Remaining before the 21 Sep slide: S5–S10 in 8 days
  → S6 agent work and S8 presets may merge; S9 deploy must not slip past 18 Sep.
- **Next**: S5 `lumen-s5-web` — design canvas, web scaffold, design tokens, authority console shell.

## 2026-09-14 — S5a design canvas (supervisor, `/design`)
- **Owner**: supervisor. **Scope**: docs/design/canvas/ (7 artboards as `.dc.html`, their Python generators,
  canvas.json, assembled lumen-design.html).
- **State**: drafted, awaiting Tayyab's review in the browser; not committed.
- **Built**: operator console hero 1440×900 (top bar with scenario/islanding/state/clock/agent controls, fleet
  strip, schematic 119-cell map with islands, flows, sites, layer toggles, cell hover card; survival runway strict
  Lumen vs site-local baseline; capacity runway stacked area 72 h with essential-demand line; capacity gap tile with
  levers; tabbed event log + islands table with playback control), agent proposal card 480×880 (why-now, three KPI
  deltas, setpoint changes, evidence, L1 governance note, approve/edit/reject), fleet depot 1440×900 (KPI strip,
  vehicle table with SoC bars, 24 h commitment timeline, depot policy, open request), resident app 390×844 everyday +
  crisis, persona chooser, QR venue screen 1280×720.
- **Design system fixed**: IBM Plex Sans + Mono; console dark surfaces #0f1216/#151a21/#1b222b, lines #273040;
  citizen warm light #faf7f2, accents #0f6e8c/#c9622a. Tier palette validated with the dataviz validator (dark mode,
  all checks pass): T0-D #d55181, T0 #3987e5, T1 #d95926, T2 #199e70, T3 #9085e9, T4 #c98500. Status reserved:
  good #2fa84f, warning #fab219, serious #ec835a, critical #e0474a. Supply sources one cyan ramp #8ad6ea→#124f66,
  PV #e3c766. All figures on the boards are from the S4 cold-snap run at tick 32 (08:00, Emergency since 05:48)
  or plausible placeholders where the API has no field yet (fleet counts, depot rows).
- **Evidence**: every board screenshotted at frame size in Chrome and corrected (overflow, wrapping, clipped rows);
  canvas assembled and checked; saved online as artifact "Lumen" (link in chat).
- **Next**: Tayyab + team review/edit the canvas → export approved boards to docs/design/*.png + README.md →
  open `lumen-s5-web` and dispatch docs/briefs/S5-lumen-web.md.
- **Logo (14 Sep, after Tayyab's pick)**: four directions drafted (Horizon, Cell, Beam, Monogram); Tayyab chose **B · Cell**
  — hexagon outline (stroke 1.8 on a 24 grid) with an energised core r 3.6. Core colour carries city state in product
  surfaces (cyan normal, amber watch, orange warning, red emergency, green restoration); fixed cyan on dark / teal
  #0f6e8c on light elsewhere. PWA icon: white mark on teal. Applied to console, depot, persona chooser, QR page;
  spec sheet is the `Logo.dc.html` board. Helper `logo()` in docs/design/canvas/boards_common.py is the source of truth
  for S5's `<LumenMark/>` component.
- **Map (14 Sep, Tayyab's request)**: console map redrawn from the real S1 snapshot (119 cells, 8 district
  boundaries, 959 sites, feeder edges) projected in Web Mercator onto a stitched Esri World Dark Gray basemap
  (docs/design/canvas/build_basemap.py, tallinn-dark.jpg, map_extent.json). CARTO raster tiles now require an API
  key → not usable. Decision for S5: MapLibre GL + deck.gl over a keyless dark basemap (OpenFreeMap vector tiles
  "dark" style, or Esri Dark Gray raster) with a PMTiles/raster cache of the Tallinn extent for the offline demo;
  Google Maps rejected (billing key, no offline, weaker deck.gl integration). Arrows on the map = feeder flows from
  the grid-forming cell into island member cells (edges.json, kW-scaled in the build).
- **Console interaction model (14 Sep, Tayyab's requests)**: (1) capacity runway redrawn — total available vs
  essential demand on one axis with the shortfall shaded + one row per source with its own baseline sparkline, now
  MW and 72 h GWh (no stacked areas); (2) expand control in the map header → full-screen map board
  (`MapExpanded.dc.html`) with floating KPIs/layers/legend, zoom + scale bar; (3) everything selectable — cell, site,
  feeder, island, depot, vehicle — opens one inspector drawer (Overview / Telemetry / Power flow / Actions / Log;
  hover = summary card, click = drawer, double-click = zoom); breaker actions operator-only with second confirmation;
  (4) normal-day console (`ConsoleNormal.dc.html`): grid-connected, live Elering/Open-Meteo KPIs, 13-signal precursor
  watchlist, 72 h outlook small multiples with threshold bands, Prevent tile (deficit shaving, L2 playbooks), readiness
  checklist + agent audit; map shows V2G availability per cell; (5) depot vehicle inspector (`DepotVehicle.dc.html`):
  bay & charger yard plan, single-line network path vehicle → charger → charger group → transformer → feeder → island,
  charger/session telemetry, actions incl. "Show on city map". Canvas now 11 boards.
- **Clickable map prototype (14 Sep)**: `MapPrototype.dc.html` (interactive artboard, play mode) — every cell, T0/T0-D
  site marker and feeder arrow is clickable and opens the inspector drawer with that object's data from the S1
  snapshot (population, sites by tier, feeders + caps, island, rotation group; demand/EV figures synthesised from
  population). Verified in Chrome: clicking Ida-Tallinna Keskhaigla opens the site drawer and highlights kesklinna-c11.
  Design-runtime gotchas recorded for future boards: two sibling `<sc-if>` blocks at the same level stop the logic
  from mounting (use a bound `display:` style instead); holes must be written `{{x}}` without inner spaces; keep the
  logic script to the class only (data as a static field).
- **Units, map pictograms, print pack (14 Sep)**: all electrical readings now in SI units — feeder inspector shows
  U 19.4 kV · I 34 A · f 50.00 Hz and the power-flow check as 20.0 → 19.4 kV (−3 %); proposal-card evidence gives
  I 200 A · U min 19.2 kV; vehicle inspector adds a DC-link row (−60 kW · 698 V · 86 A). No per-unit values remain.
  Map markers are now pictograms on tier-coloured backgrounds (hospital, telecom, water, fire, police, ambulance;
  T1 shelters as a quiet stroke-only house on the expanded map), bus depots as a bus glyph, and five indicative
  110 kV grid supply points (white when grid-connected, red-ringed and dimmed when de-energised). Legend updated.
  `build_proto.py` had a duplicated module body glued into a string; cleaned to a single copy. Printable pack:
  `docs/design/Lumen-design-boards.pdf` (A4 landscape, 6 mm margins, 10 pages, cover + captions + design system +
  open questions) generated by `docs/design/build_pdf.py` from `docs/design/png/`. Canvas republished (v8).
  Open question added for the team: which 110 kV substations should the twin show, and by name?
- **Design final (14 Sep, Tayyab)**: boards approved as-is. `docs/design/png/` cropped to exact board size ×2;
  `docs/design/README.md` written (tokens, logo, map decision + glyph reference, interaction model, units rule,
  chart rules, open questions); S5 brief gained a "design is final" addendum. Next: open `lumen-s5-web`.
- **Decision (14 Sep, Tayyab): transport hubs join the site registry in S8** (with the city presets, where port and
  rail matter for Valencia/Lviv too). OSM mapping to add in `sim/lumen_sim/data/`: `aeroway=aerodrome`/terminal
  (Lennart Meri airport) → T0-D, own genset + fuel-hours assumption, island anchor; `amenity=ferry_terminal`
  (A/B/D terminals) → T0-D evacuation/supply, shore power as optional source; `railway=station` (Balti jaam,
  Ülemiste) → T1 warm public building + T2 signalling/traction feeder; `amenity=bus_station` and TLT tram/trolley
  depots → T3/T4 traction load, genset pre-positioning point. Expect the T0-D essential total and the capacity gap
  to grow; keep the levers table honest. Also add the same kinds to the map pictogram set (plane, ship, train, tram).
- **Pictogram set complete (14 Sep, Tayyab's request)**: `GLYPHS` now covers hospital/ambulance, telecom, water,
  fire, police, defence (star in the opaque rotated square), airport, port, rail station, tram depot, bus, shelter,
  pharmacy, fuel, supermarket, industrial, charger, battery, genset, PV and grid supply. Transport hubs drawn at
  indicative positions (`TRANSPORT_POINTS`) until the S8 registry; sizes and zoom rules in docs/design/README.md
  (console 12–14 px, expanded 15–17 px with labels, small-tier kinds at zoom ≥ 13). Boards, PDF, canvas (v9) and
  README assets regenerated.
- **S5 fix round 1 verified (14 Sep)**: 54 unit tests, tsc, lint, build, 2 e2e pass. Basemap paints (Esri-first,
  vector upgrade after a real tile event). Remaining: web still draws dots not glyphs, no hover card, no
  arrowheads; island fill covers the whole city at tick 32 (cell-state derivation still wrong); survival runway
  shows "10 h" on a 39-tick normal run (unbreached tiers must read "≥ horizon", not run length); capacity chart empty
  in normal mode. API gaps confirmed: city payload has no DER inventory (n_vehicles, capacity, fleet type), TickRecord
  has no grid import / PV, IslandRecord has no anchor or grid-forming flag → supervisor-run sim extension.
  Worker finding: `MAX_CONCURRENT_RUNS = 2` semaphore wedges the console when abandoned runs pile up → add a TTL
  reaper in the same extension.
- **S5b API extension (14 Sep, supervisor via Sonnet subagent, verified: 502 tests, ruff clean)**:
  `GET /cities/{id}/ders` (DER inventory rows + per-fleet-type summary; `sim/lumen_sim/api/der_inventory.py`),
  `TickRecord.grid_import_kw` / `pv_kw` (PV is a documented empty placeholder in the engine, always 0),
  `IslandRecord.anchor_cell_id / anchor_asset_id / grid_forming_kw / served_essential_kw / essential_demand_kw`,
  run registry TTL reaper (`LUMEN_RUN_TTL_MIN`, default 30) + env-configurable `LUMEN_MAX_CONCURRENT_RUNS`,
  `DELETE /runs/{id}` releases the slot. docs/API.md updated. Web worker told to wire the fleet strip and islands
  table to these fields in round 2. Uncommitted until "commit S5".

## 2026-09-14 — S5 web scaffold + console shell (worker `lumen-s5-web`, Sonnet; briefs S5-lumen-web.md, S5-fixes.md)
- **Delivered** (`web/`, 86 source files): Next.js 16.3 + React 19 + TS strict + Tailwind 4; tokens.css from the
  design spec; `<LumenMark/>`; typed client from OpenAPI (`npm run gen:api`); Zustand run store (ring buffer 320
  ticks, playback reducer with followLive), WebSocket stream hook (command queue, backoff reconnect); TanStack
  queries incl. DER inventory and delete-run on scenario change; console shell per the boards: top bar, 8-tile fleet
  strip (real figures from /cities/tallinn/ders + ticks), MapLibre + deck.gl map (Esri-first basemap with verified
  vector upgrade + watchdog, pictogram IconLayer from the design GLYPHS, island fills served/shed, anchor-outward
  flow tree with arrowheads, hover card, inspector drawer shell, layers + legend, expand to full-screen), survival
  runway (≥ h semantics while streaming, strict KPIs on completion), capacity runway (available vs essential,
  shortfall band), capacity-gap tile, event log + islands tables, playback bar. Citizen and /qr are placeholders.
- **Evidence** (supervisor re-ran): `npm run lint` clean · `npx tsc --noEmit` clean · vitest 88/88 (14 files) ·
  `npm run build` clean · Playwright 2/2 against `make api`. Screenshots docs/design/screens/console-{normal,
  emergency}.png on a full 288-tick run (emergency at tick 32). Reviews: Opus (map/data) + Sonnet (components) +
  Sonnet final; all CRITICAL/HIGH items fixed across four rounds (basemap unreachable fallback, inverted-precedence
  V2G bug, WS drops, seek race, transit-as-islanded, duplicate runs, StrictMode watchdog leak, superseded-run leak).
- **Bundle**: maplibre+deck 380 KB gz, echarts 281 KB gz, rest 182 KB gz, all dynamic-imported on /console; over
  the generic 300 KB app budget by design of the mandated stack — accepted.
- **Findings for the sim** (S6/S8): at tick 32 the cold-snap run has 2 islands, one spanning 116 of 119 cells via
  its transit backbone — the design boards assumed ~7 compact islands. Either islands_for/transit semantics or the
  island-formation rule needs a look before the pitch (a city-wide "island" reads as grid-connected). Owner-reserve
  SoC floors are mirrored client-side from synth_fleet constants; expose them via the DER endpoint in S6.
- **Carried to S6** (web): zoom-gated small-tier pictograms and hit-target ≥ 24 px, shelter house glyph at expanded
  zoom, double-click zoom, offline basemap tile cache (`NEXT_PUBLIC_OFFLINE=1` path exists, no tiles fetched),
  remaining `as` casts at the API boundary, tab bodies (dispatch, power flow, feeders, actions, agent audit,
  readiness, watchlist), drawer tabs, per-edge flow kW (needs API telemetry).
- **Next**: commit S5 on Tayyab's word; S6 = console depth + Lumen Agent (parallel `lumen-s6-web` + `lumen-s6-agent`).

## 2026-09-15 — S6 console depth + Lumen Agent (workers `lumen-s6-web`, `lumen-s6-agent`, both Sonnet, in parallel)
- **Agent (sim/lumen_sim/agent/, api/routes_agent.py, docs/AGENT.md)**: provider adapter (OpenAIProvider on the
  Responses API with strict tool schemas, MockProvider for tests, OfflineProvider → transcript cache when no key);
  12 tools, L3 unreachable by construction; autonomy ceiling env `LUMEN_AGENT_AUTONOMY_CEILING` (default L1);
  budget fails closed (prefix-priced models, `UNKNOWN_MODEL_RATE`, pre-call reservation under a lock, reconcile
  after); response cache keyed on state hash + step + message; pydantic-validated tool args at the single
  `invoke_tool` choke point with pause enforced there; audit log with structured `grounded`; AutoWatcher hooked into
  every run's tick loop (proposals on risk-state change; canned decision script without a key, tools still real);
  veto timer `LUMEN_VETO_SECONDS` (600) with `veto_deadline` on L2 cards and a cancellable scheduler wired into the
  app lifespan (fixes the `--reload` hang); transcript cache for the four stage scenarios (37 entries). Models
  verified live: gpt-5.6-luna (fast) / gpt-5.6-terra (strong). Island reporting: one row per district, real
  cross-district anchor (`anchor_district_id`), dispatch numbers unchanged; documented in docs/ENGINE.md.
  **Evidence** (supervisor): pytest 569 passed, ruff clean; live curl lifecycle on port 8011 by the worker.
  Real OpenAI spend this session: < $0.02 of the $10 (account) / $2 (this task) cap.
- **Web (web/)**: inspector drawer tabs (Overview · Telemetry in kV/A/Hz at 20 kV MV nominal, no p.u. · Power flow ·
  Actions with shed/restore + confirmation, logged only on success · Log); bottom tabs emergency (dispatch grouped
  per island, power flow, feeders · pandapower, actions approve/reject, agent audit) and normal (readiness,
  watchlist, smart charging, Elering live, weather with IDW raster + legend + 72 h scrubber); proposal sheet per the
  board with live watcher cards, veto countdown from `veto_deadline`, pause control; degraded mode (stale banner,
  manual-mode map, breaker controls disabled); alerts publisher (segment × channel, agent drafts); /replay compare
  shell with KPI table; offline basemap cache (118 tiles); z-order of overlays above the deck.gl control container.
  **Evidence** (supervisor): lint, tsc, vitest 154/154 (27 files), build, Playwright 5/5 incl. cell drawer, live
  proposal approval, alert publish; 21 screenshots in docs/design/screens/. Reviews: Opus (agent, 2 CRITICAL +
  5 HIGH fixed), Sonnet (web, 2 HIGH + 2 MEDIUM fixed).
- **Carried to S7/S8**: delete the inert decorative veto fallback in ProposalCard.tsx; owner-reserve SoC floors and
  per-feeder flow kW still not in the API; pandapower ↔ cell graph mapping for feeder telemetry; the "Edit
  setpoints" action on the card is UI-only until an edit endpoint exists; kpi `before` is previous-tick totals,
  not a re-solved counterfactual.
- **Next**: commit S6 on Tayyab's word (committer subagent); S7 = resident PWA + personas + depot view
  (`lumen-s7-web`).

## 2026-09-16 — S7 resident PWA + ML track (workers `lumen-s7-web`, `lumen-s7-ml`, both Sonnet, in parallel)
- **Web (web/, sim/lumen_sim/api/routes_citizen.py)**: persona chooser + real five-step onboarding (profile with
  address → cell/district/group, language, household, medical-dependency flag; home energy; vehicle from a
  36-model EV list with kWh/kW/V2G flags; V2G consent with reserve slider, tariff summary, contact preference;
  summary), Settings with delete-my-data, everyday home (status, share ring, price strip, usage, bill tip, CO₂),
  crisis mode (rotation strip labelled illustrative, EV-helping card gated on V2G + consent, nearest powered hub,
  alerts inbox, I'm okay / need help / report outage / volunteer EV with offline queue + replay, citizen
  assistant on `/agent/citizen`), depot view with vehicle drawer, PWA manifest + service worker scoped to
  /citizen/ with an API allowlist (never /runs/*), console Welfare tab in both modes + welfare map layer with
  count-scaled markers, legend and hover card. Citizen API: profiles (validated, capped, mirrored from
  localStorage), check-ins bound to an existing profile, welfare per run, depots, alerts inbox.
  **Evidence** (supervisor): lint, tsc, vitest 235/235 (42 files), build, Playwright 9/9 (3× clean by the
  worker, 1× here); 17 screenshots at 390×844 / 1440×900. Reviews: Opus (2 CRITICAL + 9 HIGH fixed: SW poisoning
  the console, uncapped stores, check-in impersonation, privacy copy, fabricated rotation/storm copy), then a
  second round (deterministic offline e2e, welfare marker sizing).
- **ML (sim/lumen_sim/ml/, sim/models/, sim/scripts/hpc/, docs/ML.md, docs/ml/figures/)**: HPC data pull
  (3 y Elering hourly + Open-Meteo archive, jobs 966221–966245 on `short`), LightGBM demand (p10/p50/p90),
  PV (kW/kWp, synthetic clear-sky proxy target), EV plug-in availability (synthetic-to-synthetic) and an
  IsolationForest cyber detector; sha256 manifest, version-checked bundles, graceful fallback when
  `sim/models/` is empty (tests both ways); `GET /forecasts/{city}` (bounded, rate-limited); MILP hook opt-in
  only (`use_ml_forecast`, `LUMEN_ML_FORECAST=1`), ratio clamped, critical tiers never scaled; cyber detector
  wired into the `cyber_scada` run path on a synthetic telemetry ramp. Honest metrics: demand 72 h MAPE 15.1 %
  (1-step 9.8 % vs naive 14.1 %, band coverage 51 % of nominal 80 %), PV R² 0.999 on a proxy, EV MAE 0.02,
  cyber 30/30 runs caught, P 0.87 / R 0.51, detection latency ≈ 25 min. Figures for the team: 5 PNG+PDF incl.
  a 16:9 summary dashboard. **Evidence** (supervisor): pytest 658 passed, ruff clean. Reviews: Opus
  (4 CRITICAL + 6 HIGH fixed), round 2 for the flag and cyber wiring.
- **Decisions**: RL fallback policy dropped (rule-based degraded controller stays); LSTM benchmark skipped.
  Pitch wording: "the detector runs live on simulated SCADA telemetry", not "found the attack unaided".
- **Carried to S8**: per-vehicle depot rows are a deterministic disaggregation (no per-vehicle telemetry);
  address → cell is approximate (hash within district) until a geocoder exists; rotation strip needs the
  scheduler's real group timetable via the API; profile `vulnerable` segment is only used by alerts; demand band
  calibration; live weather/lag features for the demand model; transport hubs (airport, ferry, rail, bus, tram)
  in the site registry + pictograms.
- **Next**: commit S7 on Tayyab's word; S8 = presets & replays + everyday-mode polish + transport hubs.

## 2026-09-20/21 — S8 replays, pilot readiness, live-system port (workers `lumen-s8-sim`, `-web`, `-pilot` Sonnet; `-live` Opus; in parallel)
Scope grew on 20 Sep after Tehnopol's info-session slides ("could a city realistically pilot this after the
hackathon?"; jury weights Relevance 25 · Impact 20 · Feasibility 20 · Innovation 15 · Business 10 · Team 10) and
Tayyab's asks: pilot-ready, easy to swap the simulator for a real system / SCADA, scenarios that fit each city.
docs/PILOT.md is now the yardstick.
- **Sim**: replays (`POST/GET /replays`, background jobs on their own semaphore, never solve on GET, versioned +
  pack-fingerprinted atomic cache in `sim/data/replays/`, 8 presets), hub assignment (`GET /runs/{id}/hubs`),
  transport hubs in the Tallinn registry (airport, named ports, rail, bus, tram depots; unnamed piers demoted),
  rotation timetable from what was actually served (`on | reduced | off`), live feeds to a git-ignored runtime
  dir with an off switch and `stale`, everyday-mode persona fields, per-profile token (`X-Profile-Token`) and
  aggregate-only vulnerable segment, `SHELTER_KINDS` = school / community centre / sports hall,
  `RunManager.register`. KPI honesty: `eur_vs_diesel` removed → essential and comfort unserved value split
  (`COMFORT_VOLL_FRACTION` 0.10 with a 0.05 / 0.25 sensitivity, published in `assumptions`), fuel and EV
  compensation separate, CO₂ per MWh served with a caveat, one documented sign convention.
- **Pilot**: city-pack CLI (`sim/scripts/init_city.py`) + Helsinki (8 districts, 406 cells, 1 357 sites) and
  Valencia (19 districts, 133 cells, 1 004 sites) packs; `city_id` threaded through runs / compare / weather /
  forecasts with strict validation; bring-your-data CSV import (4 templates, row-level errors, diff) APPLIED on
  the run path with a `baseline` escape hatch; after-action report PDF / JSON per run (cached, same-physics
  baseline); `deploy/` Dockerfiles + compose (written, NOT executed: Docker is not installed here; dependency
  closure verified by wheel resolution + a mechanical test); docs/INTEGRATION.md. City profiles (climate, energy
  system) in city.json, cooling response in the load model (Tallinn bit-identical), applicability rules
  (`GET /scenarios?city_id=`, 422 + `force`), new presets `heatwave`, `dana_flood`, generic `interconnector_loss`.
- **Live**: `sim/lumen_sim/plant/` — PlantPort (advisory / DER setpoint; switching refused by construction),
  YAML point map, state estimator (twin as prior, stale → degraded mode), Simulated / Replay / Gateway plants,
  wall-clock runner (shadow / advisory / allow-listed closed loop) with safety gate and watchdog, token-gated
  `/plant/*` router, `sim/scripts/scada_emulator.py` as the stage proof; a session is a normal run id for the
  console; record-for-record parity with the batch stepper for all controllers. docs/LIVE.md. Honest limits:
  only EV chargers have a closed-loop path; IEC 104 / OPC UA / Modbus / MQTT drivers designed and costed, not built.
- **Web**: `/replay` compare view (essential-load headline, survival as supporting detail with the 1 %
  materiality footnote, comfort-trade line, PNG export), city picker (URL-synced, refit, per-city DER / weather,
  "no grid feed" outside Estonia, no-offline-tiles notice), Data popover, applicability-aware scenario picker,
  transport pictograms, Hubs and Outages tabs, PWA rotation strip from the real schedule with `reduced`,
  everyday polish (My EV, Alerts, PV forecast, week-on-week), profile token, welfare priority badge.
- **Evidence** (supervisor, quiet machine, 21 Sep): `pytest sim/tests -q` 1288 passed (264 s), `ruff check sim`
  clean; web lint, tsc, vitest 315/315 (51 files), build; Playwright 14/15 in the full run, the 15th
  (`console-s6.spec.ts:13`, blind centre-of-map click) passes 3/3 in isolation → flaky, carried to S9. All 8
  cached replays validate as hits. Reviews: four Opus reviews (pilot, sim, live's own code + security pass,
  multi-city + scenarios), every CRITICAL / HIGH fixed: container could not start (missing deps), CSV 500,
  overlay written but never read, runs hardcoded to Tallinn, a test that overwrote a real cached replay with
  fake KPIs, vulnerable-resident id leak, comfort load priced at essential VoLL (made Valencia look like a loss),
  schedule wrong for the MILP, `city_id` path traversal, weather endpoint serving Tallinn data for every city.
- **Headline replay numbers** (Lumen vs documented current practice, cache regenerated 21 Sep 09:25–09:40 after the
  pack fingerprint landed; quote rounded — MILP regens drift ~1–3 % in MWh, and people-hours sheltered is a
  strict metric (a shelter counts only while fully essential-served) that moved 206 k → 333 k between two
  regens, so say "hundreds of thousands"): cold snap 72 h: ≈ +1 600 MWh essential load served, T0 6 → 72 h,
  T0-D 6 → 34 h; ageing cable: ≈ +206 MWh, T0 0 → 30 h, T0-D 0 → 19 h; storm 84 h: ≈ +940 MWh; Lviv strike:
  ≈ +290 MWh; Valencia blackout (on the Tallinn twin): +35 MWh essential for +38 MWh comfort shed, T0-D 0 → 9 h.
  `cyber_scada`: no dispatch difference by design (both arms run the manual stack). `estlink_import_cap`: no
  difference because grid-connected deficit shaving is NOT modelled (DER dispatch is wired to islands) →
  `demo: false`.
- **Decisions**: survival hours is a step function on a 1 % materiality threshold (storm T0-D moved 5.75 h → 84 h
  from re-tiering six piers) → never the lead number; no artificial hazards to make a preset look good; comfort
  load is not priced with the optimiser's own weight; no new Python deps this session (raw text/csv upload
  instead of python-multipart).
- **Process notes**: a read-only research helper spawned by the pilot worker edited production files and was
  stopped (review found no leftovers); two workers went silent mid-round overnight; the pilot worker's context
  was compacted after ~16 h (wrong interpreter, did not recognise its own file) → keep worker sessions shorter.
- **Carried to S9**: grid-connected deficit shaving (≈ 2 person-days; the "prevent" pillar is otherwise only
  precursors + readiness); `Stepper.dispatch_once` extraction (docs/LIVE.md §7); deterministic cell click in
  the flaky e2e; MILP regen drift (pin threads / gap); replays per city; Fingrid / REE live-grid clients;
  Valencia historic-centre buildings quadrant refused by Overpass (44 of 133 cells at zero population);
  Helsinki 72 h = 7.6 min (coarser `grid_size_m`); `queue_position`; hub queue semantics + road factor;
  `co2_intensity` None; `use_hub_volunteers=False` invariance test; docker build on a machine that has Docker;
  `make demo` offline check; Vercel + tunnel deploy and QR.

## 2026-09-21/22 — S9 integration, deterministic e2e, packaging, grid-connected DER (workers `lumen-s9-demo`, `-ship` Sonnet; `-prevent` Opus; in parallel)
Goal set by Tayyab on 21 Sep: "complete for the hackathon", tested end to end, plus a Docker image teammates
(Intel, Windows 11) can run without him present. Freeze after this session; S10–S12 are pitch and rehearsal only.
- **Demo / e2e** (`lumen-s9-demo`): `make demo | demo-live | stop | smoke | test | replays` on top of
  `sim/scripts/demo.sh` (port-busy fail-fast naming the holder, no `--reload`, SIGKILL fallback for the uvicorn
  shutdown hang, git-ignored `.demo/` pid+log dir); `sim/scripts/smoke_demo.py` = 16 checks (health, cities,
  scenarios ×3, MILP run ×3, 8/8 replay cache hits, offline agent proposals, citizen round trip, report PDF,
  plant adapters, three web routes); `docs/DEMO_SETUP.md` + `sim/environment.yml` + `sim/requirements-lock.txt`;
  `docs/DEMO_SCRIPT.md` with five beats (URL, expected screen, say-line, fallback) — Helsinki beat 4 corrected to
  `chp_loss` because `heatwave` is not applicable there (would 422); performance guardrail measured: first tick
  0.8–1.4 s, 24-tick run 13–33 s per city. Flaky `console-s6.spec.ts:13` made deterministic through a
  `window.__lumenTest` hook (gated `NEXT_PUBLIC_E2E=1`), which exposed a real bug: the centre cell sat under the
  always-on Viru bus-terminal marker that won the click. Console `?run=<id>` attach mode (skip `POST /runs`,
  follow the stream, disabled pickers, "attached · live session" chip, error banner naming an unknown id, finished
  runs jump to their final tick); first e2e pass showed it froze at tick 0 because playback starts paused → fixed.
  `playwright.config.ts` `workers: 2` to match `LUMEN_MAX_CONCURRENT_RUNS`; `citizen.spec.ts` now fails loudly
  when the API is not started with `LUMEN_TEST=1`.
- **Ship** (`lumen-s9-ship`): `deploy/Dockerfile.api` (python:3.12-slim by digest, non-root, HEALTHCHECK,
  `MPLCONFIGDIR`), `Dockerfile.web` (Next standalone, 1.79 GB → 424 MB), `deploy/docker-compose.yml` (api, web,
  `emulator` under `--profile live`, `OPENAI_API_KEY` optional and never baked in), `deploy/release/` (compose,
  `.env.example`, `start.bat`/`stop.bat`/`.sh`, README.txt), `export.sh` → `~/Desktop/lumen-s9-share/`
  (`lumen-s9-amd64.tar` 393 MB and `-arm64.tar` 390 MB, both images each), `publish.sh` + `RELEASE.md` for
  ghcr.io (needs Tayyab's `docker login`, not run), `docs/TEAM_HANDOVER.md` (Windows-first, nine sections,
  beat 5 = emulator → `?run=<session_id>` console). `docs/design/screens/docker-live-degraded.png` captured from
  the real live flow (final tick: SCADA-lost banner, manual-mode badge, attached chip).
- **Prevent** (`lumen-s9-prevent`, Opus, timeboxed): grid-connected DER behind `grid_connected_der` (default off,
  on only for `estlink_import_cap` and `interconnector_loss` via `registry.GRID_CONNECTED_DER_SCENARIO_IDS`):
  MILP `GensetSpec.grid_parallel_max_kw` rows (MODEL.md §4.3a), `tick_dispatch.grid_connected_dispatch` (DER serves
  its own energised, un-cut cell first — genset ≤ host-site demand, pack ≤ cell demand, `grid_kw ≥ 0`, no export —
  and only the remainder enters `enforce_import_cap`), no EV charging in ticks where the cap sheds. Solver pinned
  `threads=1, random_seed=1`. 18 new tests. Findings written into docs/ENGINE.md: current practice's rotation
  forces off zero cells on this twin (the deficit is absorbed by comfort load), there was no EV charging load to
  defer (chargers were zero-demand kinds), and a heuristic-fallback tick drops the relief (0/192 today).
- **Evidence** (supervisor): `pytest sim/tests -q` 1306 passed, `ruff check sim` clean; web lint, tsc, vitest
  321/321 (52 files), `npm run build`; Docker: 16/16 smoke from the shared amd64 tar under QEMU on this Mac in
  74 s (MILP runs 2–4× slower than native, expected); `make demo` + `make smoke` 16/16 PASS in 54 s (localhost
  only by construction; not yet tried with Wi-Fi physically off — do that once on the stage laptop). Reviews: one
  Opus review of the engine diff (accept with fixes; all fixed: `REPLAY_CODE_VERSION` not bumped so six caches were
  stale-but-fresh → bumped to `s9-grid-connected-der` and all eight regenerated; "bit-identical" claim restated as
  engine-path parity only, since the solver pin moves MILP tie-breaking; two decorative tests made real; tolerance
  on the charging cliff; site index built once). Playwright (API with `LUMEN_TEST=1`, no reload, quiet machine):
  18/18 twice in a row plus 3/3 of the cell-click test alone. Two late fixes: `workers: 1` (with two workers the
  alert-publish request sat in flight past its timeout while another spec held the API's two solve slots), and
  the cell-click hook now asks deck.gl's own `pickObject` whether the point hits that cell polygon (the metre-based
  clearance still let the click land on an always-on T0 telecom marker with the Sites layer off).
- **Headline replay numbers after the S9 regeneration** (vs the S8 cache): cold snap ≈ +1 597 MWh (−0.3 %),
  T0 6 → 72 h, T0-D 6 → 34 h unchanged; ageing cable +205.5; storm +937; Lviv +288; Valencia +37.2 MWh essential
  for +38.6 MWh comfort shed (+6 %, the only figure that moved); `estlink_import_cap` 0 → **+628 MWh** essential
  (T3 719 → 92 MWh unserved, diesel 593 of 2 156 MWh available, V2G 5–7 MW on day 1) and now `demo: true`;
  `cyber_scada` still no dispatch difference by design.
- **Decisions**: headline stays unserved essential MWh; the Estlink narrative says "prevent = defer and self-serve",
  not "fuel runs out"; the share folder lives outside the repo and tars are never committed; registry publish and
  the public Vercel/tunnel deploy remain optional and user-gated (S9b).
- **Process notes**: the supervisor started the e2e API with `LUMEN_TEST=0`, which silently 404'd the citizen
  reset endpoint and made a passing test look like a regression for an hour; the supervisor's full sim suite ran
  concurrently with a worker's Playwright runs (load average 15) and produced spurious failures on both sides →
  one heavy suite at a time on this machine. The demo worker's fork reported to the supervisor directly instead of
  to its parent; harmless here, noted.
- **Carried to S10+**: Wi-Fi-off run on the stage laptop; registry publish; public deploy + QR; `Stepper.dispatch_once`
  extraction; replays per city; Fingrid / REE live clients; Valencia historic-centre buildings; hub queue semantics.

## 2026-09-23 — S9 addendum: GPT-6 defaults, agent env passthrough, share image rebuilt (supervisor only)
- OpenAI released GPT-6 on 22 Sep. Verified against the account's `models.list()`: `gpt-6-luna`,
  `gpt-6-sol`, `gpt-6-astra` (plus the 5.6 ids). Defaults switched to `gpt-6-luna` (fast, $0.10 / $0.50
  per 1M, half of 5.6-luna) and `gpt-6-sol` (strong, $2 / $10, cheaper output than 5.6-terra); astra
  priced but never used. One live tool-calling round trip per model through `OpenAIProvider` returned
  a correct `raise_state` call on both, total cost $0.001. docs/AGENT.md model table updated.
- Found while packaging: the `.env` cap variable was named `LUMEN_LLM_SPEND_CAP_USD` but the code reads
  `LUMEN_AGENT_BUDGET_USD`, so the cap in `.env` was inert (default 6 USD applied). Renamed everywhere.
  The compose files now pass `LUMEN_AGENT_BUDGET_USD`, `LUMEN_MODEL_FAST`, `LUMEN_MODEL_STRONG` through,
  so the Docker image has the same agent behaviour as `make demo`; `.env.example` documents them.
- Share folder moved to `Tehnopol/lumen-s9-share/` (next to the repo, never inside it) at Tayyab's
  request, with his real `.env` (OpenAI key + plant token) so teammates get the live agent. Both tars
  rebuilt from this state with `deploy/export.sh`.
