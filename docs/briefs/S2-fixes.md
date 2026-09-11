# S2 fix list — worker `lumen-s2-sim` (Opus review 2026-09-08; do AFTER the F1–F4 message)

Same rules: PY = /Volumes/PortableSSD/miniconda3/envs/lumen/bin/python, no installs, sim/ + docs/DATA.md +
docs/ENGINE.md only, tests first, no network in tests, modules < 400 lines, do not commit. Order: C → H → M → tests.

## CRITICAL
C1. Engine never uses the feeder graph. Implement islands: each tick, compute connected components over
    energised cells using `City.edges` (edge usable only if both ends energised and the edge is not damaged).
    Dispatch per island, not per cell: pool DER of the island, serve tiers island-wide in priority order, and cap
    each inter-cell transfer by `FeederEdge.cap_kw` (a simple greedy flow along the island's spanning edges is
    enough; document the simplification — the MILP in S3 does it exactly). Hazards may mark edges damaged.
    Invariant test: T0/T0D essential load never shed while any DER capacity remains anywhere in the same island.
C2. `TallinnLineRotation`: (a) `run_coldsnap.py` passes population as kW — pass each cell's typical demand kW from
    synth_loads at a mild hour; (b) the controller must react to a deficit signal: input `deficit_kw` (city demand
    minus available import/generation); cut only enough eligible cells (ranked by demand, critical-cell exclusion)
    to cover the deficit, rotate the cut set every 2-h block so no cell is off two consecutive blocks while others
    have not been cut, and never exceed 200 MW. Tests: cut set changes across blocks; every non-critical cell is on
    for ≥ 1 block per cycle; no cell off > 8 consecutive ticks while eligible alternatives exist; cap binds when
    deficit > 200 MW.

## HIGH
H1. Widen the controller interface before S3 builds on it:
    `Controller.decide(state: SimState, forecast: ForecastWindow) -> Actions` where
    `SimState` = tick, energised cells, damaged edges, islands, per-cell demand (essential, comfort) by tier,
    DER states (per EVCluster: soc_mean, available_kwh, available_kw_ch/dis, reserve; per Genset: fuel_kwh,
    on; per Battery: soc), grid import cap kW, weather now;
    `ForecastWindow` = next N ticks of demand by cell/tier, temperature, PV, EV availability, grid import cap;
    `Actions` = forced_off_cells, per-asset signed setpoints (kW; negative = discharge/export), genset on/off +
    level, PV curtailment, alerts (list of (segment, text)) for later, plus `tier_exempt`.
    Stepper owns state updates: EV cluster SoC/availability per tick (charge/discharge with η, reserve floor,
    availability curve, cold derate applied to usable kWh), genset fuel as an energy budget (kWh, respect
    min_load_frac), battery SoC. Retrofit the three baselines + DegradedController + RestorationSequencer to this
    protocol so `Stepper.run(scenario, controller)` works for all of them. Add a `ChargerFleet` that aggregates
    chargers into EVCluster setpoints and disaggregates by real headroom (max_kw − setpoint) and skips FAULTED.
    Document in docs/ENGINE.md (state, forecast, actions, tick order).
H2. `allocate_cell` returns different key sets on its two branches → always `dict.fromkeys(Tier, 0.0)`.
H3. Grid is infinite while up. Add `grid_import_cap_kw` to the scenario/state (None = unlimited); when demand
    exceeds the cap the controller must shed or use DER — this is the Estlink scenario and the "prevent" lever.
    DER may be dispatched while the grid is up (peak shaving / pre-charge).
H4. Apply `RestorationSequencer` for real: staged/linear restoration orders cells by tier priority (cells with
    T0D/T0 essential load first, then T1…), and `staggered_recharge_kw` allocates by the same order, not by id.
    Update the test that currently enshrines lowest-id-first.

## MEDIUM
M1. Genset capacity binds to its own site's tier stack first (hospital genset serves the hospital's essential load
    before anything else in the island), then surplus to the island pool.
M2. Genset fuel = energy budget (kWh), burn proportional to dispatched kW, min-load respected.
M3. Activated shelters: use the shelter floor area (1500 m²) and intensity (0.03 kW/m²) consistently.
M4. T0-D nodes carry load: sirens 0.5 kW standby / 3 kW alarm, ESTER radio site 2 kW, each with a battery
    (backup_fuel_hours → battery kWh) that depletes when unserved; demand appears when battery is empty.
M5. City fleets are V2G: buses 150 kW bidir depot chargers (v2g_share 1.0, discharge = charge kW), vans 22 kW
    bidir, taxis 11 kW bidir with v2g_share 0.5.
M6. Apply `cold_weather_capacity_factor` to usable kWh every tick from the scenario temperature.
M7. Charger disaggregation by real headroom; FAULTED chargers get 0.
M8. `cap_population_density`: integer-exact conservation (largest-remainder rounding), assert total unchanged,
    warn if the 3-pass redistribution does not converge; make `over` a set.
M9. `Actions.updated_genset_fuel_hours` truthiness bug → Stepper owns fuel state (see H1), controllers only emit
    setpoints.
M10. One Δt constant (`lumen_sim/engine/clock.py`: TICK_MINUTES=15, TICK_HOURS, TICKS_PER_HOUR); remove
    duplicates. Delete dead `dispatch.run_tick` and the duplicated exempt/cut split. Mapping types or documented
    copies for dict fields inside frozen dataclasses. Move the function-local import in synth_fleet to module level
    and prefer `site.floor_area_m2` when present.

## Tests to add
- End-to-end energy balance over a full `Stepper.run`: Σ served + Σ shed == Σ demand per tier (1e-6).
- Rotation actually rotates (see C2).
- Hazard-before-controller precedence test with a real controller, not the no-op.
- Degraded controller multi-tick: holds last state across ticks until telemetry returns; healthy cell previously
  forced off is released only when telemetry says so.
- EV cluster SoC dynamics: charge/discharge with η, reserve floor never violated, availability curve respected,
  cold derate reduces usable kWh.
- Island test: hospital cell without genset is served from a neighbour's genset via an energised edge; not served
  when the edge is damaged.
- Grid import cap: with cap below demand, shedding/DER kicks in while grid is up.

## Done when
pytest + ruff clean; `run_coldsnap` prints, per baseline: survival hours per tier (essential criterion),
essential and comfort unserved kWh, city peak ratio (−25 °C vs mild), and a one-line island summary; reply to
"Lumen supervisor fable" with outputs and anything not done.
