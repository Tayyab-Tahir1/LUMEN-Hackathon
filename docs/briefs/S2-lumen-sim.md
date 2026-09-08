# S2 brief — worker `lumen-sim` — load/DER synthesis, scenario engine, schedulers, current-practice controllers

Read `docs/PLAN.md` §6.1–6.6, §6.8–6.9, §7 and the S1 code first. Same rules as S1: interpreter
`/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python` (PY), no installs, work in `sim/` only, tests first, no network in tests.

## Deliverables
1. `lumen_sim/data/synth_loads.py`: per-site demand profiles at 15-min resolution for a 7-day horizon.
   kW/m² by kind × standard daily shape (residential, office, retail, hospital 24/7, water pumping flat + diurnal,
   telecom flat, shelter = 0 until activated). Season multiplier (winter heating share) and a temperature-driven
   heating term: `demand = base × (1 + k_heat × max(0, 18 − T_out))` with k_heat per kind. Aggregate to
   cell × tier × tick.
2. `lumen_sim/data/synth_fleet.py`: EV fleet per cell from population and a city-level EV share (Tallinn default:
   private EVs ≈ 1 per 45 inhabitants, V2G-capable 15 %, 60 kWh mean, 11 kW bidir chargers); city assets placed at
   depots (bus depot: 60 buses × 350 kWh × 150 kW; van fleet 40 × 80 kWh); taxi fleet 300 × 65 kWh spread over central
   cells. Hourly plug-in availability curves (private: 0.85 night, 0.35 daytime; taxi inverse; buses by timetable).
   Cold-weather usable-capacity factor `f(T) = 1 − 0.30 × clamp((0 − T)/25, 0, 1)`.
   Synthetic placement of T0-D nodes missing from OSM: siren points (one per ~3 cells), ESTER radio sites (one per
   district), resilience centres (schools flagged), each with battery backup hours (sirens 6 h, radio 8 h).
3. `lumen_sim/data/chargers.py`: OCPP-shaped charger simulator: `Charger` with BootNotification, StatusNotification,
   TransactionEvent, SetChargingProfile (negative limit = discharge); a `ChargerFleet` that aggregates to
   `EVCluster` setpoints and disaggregates cluster setpoints back to chargers by headroom.
4. `lumen_sim/engine/`: `Stepper` (Δt = 15 min, state = City + DER states + tick; `step(actions) -> State`),
   hazard effects (grid availability per cell, reachability recompute over energised edges, restoration curves:
   step, linear, staged-by-district), `RotatingScheduler` (Lviv 6×2 groups, N groups off at a time, T0-D/T0/T1/T2
   exempt, fairness = equal off-hours over the horizon), `DegradedController` (SCADA lost → rule-based priority
   stack using last-known telemetry, flags stale cells), `RestorationSequencer` (black-start order by tier;
   staggered EV recharge cap).
5. `lumen_sim/engine/baselines.py`: current-practice controllers: `TallinnLineRotation` (cut by feeder ranked by
   consumption volume, 2 h blocks, ≤ 200 MW city-wide, critical exempt, no DER use), `ValenciaGensetsOnly`
   (gensets at hospitals only, no coordination), `LvivGroupsDiesel` (6×2 rotation + diesel hubs with finite fuel,
   no EVs). All implement the same `Controller` protocol as the future MILP controller.
6. `lumen_sim/scenarios/base.py`: `Scenario` (city, start, horizon_h, weather series, hazard events list,
   controller name, seed) + two presets now: `tallinn_coldsnap` (−25 °C, 72 h, full blackout at t=6 h, staged
   restoration from 30 h) and `lviv_strike` (two substations lost, partial grid, 24 h). Others come in S8.
7. `docs/DATA.md` updated with the synthesis assumptions and their sources.

## Tests first
- energy balance per cell per tick (served + shed = demand; DER + grid = served, within 1e-6);
- T0/T0-D never shed while any reachable DER energy remains;
- rotating scheduler: exempt tiers untouched, off-hours equal across groups ±1 slot, never > N groups off;
- degraded controller never issues actions to stale cells beyond hold-last-state;
- restoration sequencer restores T0-D/T0 first, recharge cap respected;
- baselines: Tallinn rotation respects 200 MW and 2-h blocks; Valencia uses no EVs; Lviv hubs run dry at fuel_hours;
- charger simulator: profile with negative limit produces discharge, disaggregation sums to cluster setpoint;
- cold-weather factor and heating term monotonic.

## DoD (run and paste)
`cd sim && PY -m pytest -q` · `cd sim && PY -m ruff check .` · a 72-h `tallinn_coldsnap` run under each baseline
printing survival hours per tier and unserved kWh (deterministic with seed).
