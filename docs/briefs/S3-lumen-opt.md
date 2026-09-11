# S3 brief — worker `lumen-s3-opt` (Opus) — MILP dispatch controller + docs/MODEL.md

Read first: docs/PLAN.md §6.5, §6.6, §6.8, §6.9; docs/ENGINE.md (state/forecast/actions/tick order — the contract
you must plug into); docs/DATA.md; sim/lumen_sim/engine/{state,stepper,islands,dispatch,baselines}.py;
sim/lumen_sim/domain/ders.py; docs/PROGRESS.md (S2 entry, deferred items).
Rules: PY = /Volumes/PortableSSD/miniconda3/envs/lumen/bin/python; pulp + highspy are installed (HiGHS via
`pulp.HiGHS_CMD` or `highspy` directly — check which works, prefer highspy's pulp binding); no installs; sim/ + docs/MODEL.md
only; tests first; modules < 400 lines; no network in tests; do not commit.

## Deliverables
1. `lumen_sim/optim/model.py` — MILP over a rolling horizon H (default 24 h = 96 ticks, configurable to 72 h),
   Δt = 0.25 h. Sets: cells z, tiers k, assets a (EV clusters, batteries, gensets, PV), edges e, ticks t.
   Variables (continuous unless noted):
   - served essential y^E_{z,k,t} ∈ [0, D^E], served comfort y^C_{z,k,t} ∈ [0, D^C];
   - z_{z,k,t} ∈ {0,1} essential-served indicator with y^E ≥ z·D^E (survival semantics);
   - EV cluster a: p^ch, p^dis ≥ 0 bounded by availability(t)·kW; SoC e_{a,t} = e_{a,t-1} + (η_ch p^ch − p^dis/η_dis)Δt,
     reserve ≤ e ≤ usable_kwh(t) (cold derate), departure SoC constraints if given;
   - battery: same recursion without availability; genset: u ∈ {0,1}, p ∈ [minload·kW·u, kW·u], fuel budget
     Σ p Δt ≤ F_kwh; PV: 0 ≤ p^pv ≤ forecast;
   - grid import g_{z,t} ≥ 0 only for energised cells, Σ_z g ≤ import cap(t);
   - edge flows f_{e,t} signed, |f| ≤ cap_kw·usable(e,t) (usable = both ends energised-or-islanded, not damaged);
   - grid-forming: for each island at t, at least one genset on or battery/EV cluster with kW ≥ 5 % of island load
     (binary big-M is fine; or precompute and constrain).
   Balance per cell per tick: g + Σ_a∈z (p^dis − p^ch + p^gen + p^pv) + Σ_in f − Σ_out f = Σ_k (y^E + y^C).
   Objective: max Σ w_k z Δt·D^E-weighted (use w = 1000/1000/100/10/1/0.1 for T0D/T0/T1/T2/T3/T4) + ε Σ w_k y^C
   − c_fuel Σ p^gen Δt − c_deg Σ (p^ch + p^dis) Δt − c_shed Σ (D^E − y^E). Keep c_deg > 0 (stops simultaneous
   charge/discharge in islanded mode). Document every symbol in docs/MODEL.md with the LP-EMS paper cited as the
   SoC-recursion baseline (/Users/tayyab/Documents/LP-EMS-draft/main.tex eq:soc, eq:bounds).
2. `lumen_sim/optim/aggregation.py` — build per-cell EV clusters from fleet data for the model (already exists in
   synth_fleet; reuse) and the `ChargerFleet` disaggregation (deferred from S2): cluster setpoint → per-charger
   setpoints by real headroom, FAULTED skipped; tests that sums match.
3. `lumen_sim/optim/controller.py` — `MilpController(Controller)`: builds the model from SimState + ForecastWindow,
   solves with HiGHS (time limit 2 s, mip gap 1 %), applies only the first tick's actions (rolling horizon), warm-starts
   next tick from the previous solution. Falls back to `dispatch` heuristics if solve fails/timeouts, with a logged
   reason. Emits per-asset signed setpoints, genset on/off, PV curtailment, forced_off cells (comfort shedding),
   tier_exempt.
4. Stepper integration: implement EV SoC integration from setpoints (deferred from S2) in the stepper — charge/
   discharge with η, reserve floor, availability; `DegradedController` retrofitted to `decide(state, forecast)`
   holding last actions for stale cells (multi-tick test). T0-D siren/ESTER battery depletion (M4 from S2-fixes).
5. `lumen_sim/scenarios/run_compare.py` — runs tallinn_coldsnap and lviv_strike under the three baselines AND
   MilpController; prints survival hours per tier, essential/comfort unserved, fleet kWh discharged by fleet type,
   genset fuel used, and solve-time stats (mean/max per tick). This is the headline delta.
6. `docs/MODEL.md` — full formulation, symbol table, assumptions, solve-time benchmark table (H=24 h and 72 h;
   119 cells; per-cell clusters), known gaps vs the greedy island model.

## Tests first
- Toy 2-cell, 4-tick cases with hand-computed optima: (a) hospital with no genset served through the edge from a
  neighbour's genset; (b) reserve SoC never violated; (c) T0 essential kept while T3 comfort shed under shortage;
  (d) edge cap binds; (e) damaged edge → no transfer; (f) grid import cap forces DER use while grid is up;
  (g) genset min-load and fuel budget; (h) no simultaneous charge/discharge at optimum; (i) PV curtailed when surplus.
- Rolling-horizon test: 8 ticks, actions applied one tick at a time, SoC trajectory consistent.
- Fallback test: solver time limit 0 → heuristic path taken, logged.
- Benchmark test (marked slow): Tallinn snapshot, H=24 h, solve ≤ 2 s on this laptop; print it.

## DoD (run and paste)
`cd sim && PY -m pytest -q` · `cd sim && PY -m ruff check .` · `cd sim && PY -m lumen_sim.scenarios.run_compare`
Expected picture: under MilpController, T0/T0-D survive the full 72 h coldsnap (gensets + fleet), T1/T2 survive
most of it, comfort shed by tier; solve < 2 s per tick. If not, report the numbers honestly and why.
