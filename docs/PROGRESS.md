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
