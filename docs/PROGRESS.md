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
