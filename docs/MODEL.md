# Lumen dispatch MILP (S3)

The optimiser behind `MilpController`. Code: `sim/lumen_sim/optim/` — `problem.py` (solver-agnostic
input), `model.py` (formulation), `solver.py` (HiGHS + warm start), `aggregation.py` (fleet →
clusters, cluster → chargers), `controller.py` (engine plug-in), `heuristic.py` (fallback).

Read `docs/ENGINE.md` first: it defines the `SimState` / `ForecastWindow` / `Actions` contract this
controller is written against, and the tick order the Stepper executes.

---

## 1. What the model decides

Over a rolling horizon of `H` ticks (default 24 h, configurable to 72 h) at Δt = 0.25 h, for every
resilience cell, load tier and tick: how much essential and comfort demand to serve, where the power
comes from (grid import, genset, PV, EV cluster, battery), and how it moves between cells over the
feeder graph. Only the **first tick** of the resulting schedule is applied; the next tick re-solves
with updated state. This is the receding-horizon pattern of Palma-Behnke et al., the same mechanism
used by the LP-EMS formulation cited in §5.

The survival criterion is a binary: a tier is *alive* in a cell at a tick only when **all** of its
essential demand is met. The tier weights make that near-lexicographic, so the model will not trade
one hospital's essential load for any amount of residential comfort.

---

## 2. Sets and indices

| Symbol | Set | Source |
|---|---|---|
| `z ∈ Z` | resilience cells | `SimState.demand_by_cell` keys |
| `k ∈ K` | load tiers T0-D, T0, T1, T2, T3, T4 | `domain.Tier` |
| `t ∈ {0…H−1}` | ticks in the horizon | `OptimProblem.n_ticks` |
| `a ∈ A` | storage assets: EV clusters and batteries | `OptimProblem.storages` |
| `g ∈ G` | gensets | `OptimProblem.gensets` |
| `v ∈ V` | PV assets | `OptimProblem.pvs` |
| `e ∈ E` | feeder edges, oriented `a → b` | `OptimProblem.edges` |
| `I ∈ ℐ_t` | self-supplied islands at tick `t` | `model.grid_forming_islands` |

`ℐ_t` is the connected components of de-energised cells over usable edges, **minus** any component
with a usable edge to an energised cell — such a component is back-fed from a live feeder, which is
itself a grid-forming source.

## 3. Parameters

| Symbol | Meaning | Units |
|---|---|---|
| `Δt_t` | length of tick `t` (non-uniform, §6) | h |
| `D^E_{z,k,t}`, `D^C_{z,k,t}` | essential / comfort demand | kW |
| `w_k` | tier weight: 1000 (T0-D), 1000 (T0), 100 (T1), 10 (T2), 1 (T3), 0.1 (T4) | utility/kWh |
| `Ē_{a,t}` | stored-energy ceiling, cold-derated for EV clusters | kWh |
| `E^res_a` | owner reserve floor (0 for batteries) | kWh |
| `E^0_a` | pack energy at the start of the horizon | kWh |
| `P̄^ch_{a,t}`, `P̄^dis_{a,t}` | charge / discharge power, scaled by plug-in availability, cold derate and V2G share | kW |
| `η^ch_a`, `η^dis_a` | charge / discharge efficiency (0.95 / 0.95) | – |
| `E^dep_{a,t}` | minimum energy at a departure tick, where one is given | kWh |
| `P̄_g`, `μ_g`, `F_g` | genset rating, minimum-load fraction, remaining fuel as energy | kW, –, kWh |
| `P̂^pv_{v,t}` | PV output forecast | kW |
| `Ḡ_t` | city-wide grid import cap (`None` = unlimited) | kW |
| `C_e`, `χ_{e,t}` | edge capacity, usable flag | kW, {0,1} |
| `φ` | grid-forming fraction, 0.05 | – |

Costs — all in utility units per kWh, where one unit is the value of serving 1 kWh of T3 essential
load (`optim/problem.py`):

| Symbol | Default | Why that value |
|---|---|---|
| `ε` (`comfort_epsilon`) | 0.1 | a tier's comfort kWh is worth 10 % of its essential kWh |
| `c^fuel` | 0.20 | dearer than T3 comfort (0.1), cheaper than T2 comfort (1.0): diesel runs for cold chain, not for discretionary heating |
| `c^deg` | 0.02 | battery/EV throughput. **Strictly positive**, which is what keeps charge and discharge from being simultaneous (§4.2) |
| `c^shed` | 0.5 | partial-essential credit, scaled by `w_k` |
| `c^imp` | 0.005 | grid is the cheapest source but not free, so free PV is taken first |
| `c^spill` | 0.001 | dumped surplus: makes minimum-load operation feasible without making it attractive |

## 4. Decision variables and constraints

### 4.1 Served load and the survival indicator

```
0 ≤ y^E_{z,k,t} ≤ D^E_{z,k,t}          0 ≤ y^C_{z,k,t} ≤ D^C_{z,k,t}
ζ_{z,k,t} ∈ {0,1}                      y^E_{z,k,t} ≥ ζ_{z,k,t} · D^E_{z,k,t}
```

`ζ` is created only where `D^E > 0`. It cannot be 1 unless the cell's entire essential demand for
that tier is served — that is the survival semantics, and `w_k · D^E · Δt · ζ` in the objective is
what makes keeping a hospital whole worth more than partially serving ten of them.

### 4.2 Storage — EV clusters and batteries

One recursion covers both. It is the LP-EMS SoC dynamics (eq. `eq:soc`, with the bounds of
`eq:bounds`) extended with a reserve floor, per-tick availability, a cold extraction factor and
departure constraints:

```
e_{a,t} = e_{a,t−1} + (η^ch_a · p^ch_{a,t} − p^dis_{a,t} / (η^dis_a · f_{a,t})) · Δt_t
E^res_a ≤ e_{a,t} ≤ Ē'_{a,t}
0 ≤ p^ch_{a,t} ≤ P̄^ch_{a,t}            0 ≤ p^dis_{a,t} ≤ P̄^dis_{a,t}
e_{a,t} ≥ E^dep_{a,t}                   (only at declared departure ticks)
```

For an EV cluster the asset is its **V2G pool**: `Ē` is the nominal pool capacity
(`capacity_kwh_total × v2g_share`), `P̄^ch` the pool's share of the plugged-in charge rating, and
`f_{a,t} = cold_weather_capacity_factor(T_t)` the share of stored energy that can be extracted (1 for
batteries). So a pack at `e` can deliver at most `f · η^dis · (e − E^res)` — exactly what the engine
reports as `available_kwh · η^dis` (S3-fixes H3/M4; pinned by
`test_the_model_extracts_exactly_what_the_engine_reports_as_available`). Before, the model applied
cold to the ceiling and the engine to the extractable energy, and the plan over-stated EV energy by
`1/f`; and both let a 15 %-V2G fleet export all of its stored energy.

`e_{a,−1} = max(E^0_a, E^res_a)` (clamping up is logged). The ceiling is relaxed to whatever the pack
cannot get below in time, `Ē'_{a,t} = max(E^res_a, Ē_{a,t}, E^0_a − Σ_{τ≤t} P̄^dis_{a,τ} Δt_τ / (η^dis_a f_{a,τ}))`
(H1): a ceiling falling faster than discharge can follow otherwise made the whole tick infeasible
and silently dropped it to the heuristic. With a nominal EV ceiling this only binds for an
explicitly falling `usable_kwh`. The paper notes that this formulation permits
`p^ch` and `p^dis` to be positive at once, and that `c^deg > 0` plus sub-unit efficiencies make that
suboptimal so the solver avoids it without a binary. That argument holds here — Lumen has no export
tariff and no negative prices — so exclusivity costs no integer variables. The toy test
`test_h_charge_and_discharge_are_never_simultaneous_at_the_optimum` pins it.

### 4.3 Gensets

```
u_{g,t} ∈ {0,1}
μ_g · P̄_g · u_{g,t} ≤ p^gen_{g,t} ≤ P̄_g · u_{g,t}
Σ_t p^gen_{g,t} · Δt_t ≤ F_g
```

Fuel is an energy budget, not a runtime budget, so burning at part load lasts proportionally longer.
A committed genset must produce at least its minimum-load floor; the surplus leaves through `s`
(§4.6), which is the dump load a real set needs to idle above its floor.

### 4.3a Grid-parallel gensets (S9, opt-in)

With `MilpController.grid_connected_der` on, a genset whose cell is energised runs in parallel with
the live feeder behind its host site's meter, so it may offset that site's load but not export:

```
p^gen_{g,t} ≤ H_{g,t}        ∀ t with cell(g) energised       (H = host-site demand, kW)
```

`H` is `GensetSpec.grid_parallel_max_kw`: the host site's demand at the current tick, held over the
horizon; 0 for a genset with no host site. In a de-energised cell the row is absent and the genset is
an island source as before. With the flag off `grid_parallel_max_kw = None` and no row is built, so
the model is the pre-S9 one exactly (`test_without_the_bound_the_built_model_is_unchanged`). If
`H < μ_g P̄_g` the genset cannot run grid-parallel at all.

Nothing else in the formulation changes. The city balance the S9 brief asks for,
`Σ served − Σ DER + Σ charging ≤ Ḡ_t`, is already the §4.6 cell balances summed under §4.5's cap
row (DER and charging appear in every cell's balance, energised or not), with `g ≥ 0` so nothing
exports past the interconnector. Before S9 the model planned DER in energised cells and the engine
dropped it; S9 is mostly the engine executing it (docs/ENGINE.md "Grid-connected DER"). Toy cases
with hand-computed optima: `tests/test_grid_connected_der.py`.

### 4.4 PV

`0 ≤ p^pv_{v,t} ≤ P̂^pv_{v,t}`. The gap is curtailment, reported as `Actions.pv_curtailment_kw`.
PV is *not* grid-forming (§4.7).

### 4.5 Grid import

```
0 ≤ g_{z,t} ≤ [z energised at t] · (Ḡ_t, or total demand_t + Σ_a P̄^ch_{a,t} when uncapped)
Σ_z g_{z,t} ≤ Ḡ_t
```

A de-energised cell's import bound is zero. The per-cell bound covers charging as well as load (H2):
bounded by load alone, pre-charging ahead of a forecast outage was structurally impossible (pinned
by `test_h2_the_grid_funds_pre_charging_ahead_of_a_forecast_blackout`). An energised cell may import more than its own demand
and route the surplus over the feeder graph — that is deliberate: back-feeding a dark neighbour from
a restored feeder is a real reconfiguration action, and it is exactly what the greedy island model
could not represent.

### 4.6 Power balance

Per cell, per tick, with `s_{z,t} ≥ 0` the spilled/dumped surplus:

```
g_{z,t} + Σ_{a∈z} (p^dis_{a,t} − p^ch_{a,t}) + Σ_{g∈z} p^gen_{g,t} + Σ_{v∈z} p^pv_{v,t}
        + Σ_{e: b(e)=z} f_{e,t} − Σ_{e: a(e)=z} f_{e,t}
      = Σ_k (y^E_{z,k,t} + y^C_{z,k,t}) + s_{z,t}
```

Flows are signed and bounded by `−C_e·χ_{e,t} ≤ f_{e,t} ≤ C_e·χ_{e,t}`; a damaged edge has
`χ = 0` and therefore carries nothing. Parallel edges between one cell pair are merged into one flow
variable with their usable capacities summed; before S3-fixes each got a variable under the same
key, so the last one silently replaced the others in the balance rows.

### 4.7 Grid forming

Every self-supplied island needs a source that can set voltage and frequency, rated at at least `φ`
of the load it carries:

```
Σ_{g∈I} P̄_g · u_{g,t} + Σ_{a∈I} p^dis_{a,t} ≥ φ · Σ_{z∈I} Σ_k (y^E_{z,k,t} + y^C_{z,k,t})   ∀ I ∈ ℐ_t
```

A committed genset counts at its full rating; storage counts at its actual export. PV contributes
nothing, so an island with only PV serves no load at all — the correct outcome for grid-following
inverters, pinned by `test_grid_forming_requirement_blocks_a_pv_only_island`.

*Simplification:* the brief allows a big-M binary per island. Counting storage at its actual export
instead avoids one binary per asset per tick (≈ 16 k of them on the Tallinn snapshot) and is exact
wherever an island is storage-supplied at all; it is weaker only in the corner case of a pack that
is grid-forming while exporting nothing.

## 5. Objective

```
max  Σ_{z,k,t} w_k · D^E_{z,k,t} · Δt_t · ζ_{z,k,t}          (survival, near-lexicographic)
   + Σ_{z,k,t} c^shed · w_k · Δt_t · y^E_{z,k,t}             (partial-essential credit)
   + Σ_{z,k,t} ε · w_k · Δt_t · y^C_{z,k,t}                  (comfort)
   − Σ_{g,t} c^fuel · Δt_t · p^gen_{g,t}                     (fuel)
   − Σ_{a,t} c^deg · Δt_t · (p^ch_{a,t} + p^dis_{a,t})       (throughput / degradation)
   − Σ_{z,t} c^imp · Δt_t · g_{z,t} − Σ_{z,t} c^spill · Δt_t · s_{z,t}
```

Two deliberate departures from the brief's wording:

1. The brief writes the shed penalty as `−c^shed Σ (D^E − y^E)`, flat across tiers. That differs
   from the credit form above only by a constant, **except** that it gives the same gradient to a
   partly-served hospital as to a partly-served advertising hoarding. Scaling by `w_k` is what makes
   the model cover 80 % of a hospital it cannot cover fully. `c^shed = 0.5 < 1` keeps the full-service
   step bonus dominant, so the near-lexicographic ordering survives.
2. `c^imp` and `c^spill` are not in the brief. Both are tie-breakers: without them the solver is
   indifferent between importing and curtailing free PV, and between spilling and not.

## 6. Rolling horizon and the non-uniform grid

`ForecastWindow` carries at most four ticks of lookahead (docs/ENGINE.md). Beyond it the controller
holds the last known demand, temperature and import cap constant, and holds the hazard's
energisation pattern at the current tick's. Assuming the blackout persists is the conservative
choice for a controller deciding how much fuel and pack energy to hold back.

The horizon is coarsened after the first `fine_ticks` (default 8 = 2 h): the tail is blocks of
`coarse_tick_span` native ticks (default 8), each one model tick with `Δt_t` scaled accordingly.
Because only the first tick is applied, the tail only has to shape that decision — chiefly how much
fuel and stored energy to reserve. A 24 h horizon is therefore 19 model ticks, not 96.

`binary_ticks` (default 8) bounds where `ζ` and `u` are genuinely integral; past it they relax to
`[0,1]`. In the relaxed tail `ζ` degenerates to a linear reward on `y^E` at the tier weight, which
preserves the priority ordering while removing ~90 % of the integer variables.

## 7. Warm starting, time limit, fallback

HiGHS is reached through `pulp.HiGHS` (the in-process `highspy` binding; `HiGHS_CMD` needs a `highs`
executable that is not installed here). That binding has no warm-start hook, so
`solver.WarmStartHiGHS` overrides `callSolver` and pushes the previous tick's solution in as a MIP
start via `Highs.setSolution`. Consecutive rolling problems differ by one tick, so the previous
incumbent is nearly always feasible. Variables are named by a sanitised, CRC-suffixed form of the
cell or asset id (`optim/structure.sid`), never by position, so the start maps onto the right asset
even when an asset joins or leaves between ticks (H5). Inside the native-resolution head the start is
shifted one tick (`solver.shift_warm_start`: the last plan's tick `t+1` seeds tick `t`); tail values
are reused unshifted, since a tail block spans several native ticks.

Time limit 2 s, relative MIP gap 1 %. The status comes from HiGHS itself (`solver.classify_status`),
not from pulp: pulp maps a HiGHS time-limit or iteration-limit stop to `LpStatusOptimal` whether or
not any feasible point was found. `Optimal` means the gap was closed; `Feasible` means the limit hit
with an incumbent in hand (usable); `TimeLimitNoIncumbent`, `Infeasible` and the rest are not. If the
solve returns anything not usable, `MilpController` logs a warning naming the status and falls back to
`HeuristicFallback`: run every genset a de-energised cell can reach, export every pack it can reach,
shed nothing proactively. The actions carry a `("solver_fallback", reason)` alert. A controller
configured with a non-positive time limit takes the fallback path without attempting a solve.

## 8. Solve-time benchmark

Tallinn snapshot: 119 cells, 432 feeder edges, 24 gensets, 118 EV clusters, 48 T0-D backup packs,
357 (cell, tier) load pairs. Measured at the first fully-dark tick of `tallinn_coldsnap`, on this
laptop (`tests/test_optim_benchmark.py`, `pytest -m slow -s`):

Two times are reported. *Search* is HiGHS's branch-and-bound (what the 2 s limit governs); *wall*
also includes translating the pulp model into HiGHS rows and columns (~0.25 s at this size).
Building the pulp model itself (`build_model`, H = 24 h) took 0.288 s before S3-fixes M1 and
0.13–0.14 s after it: ties grouped by endpoint instead of scanned per cell, grid-forming islands
computed once per topology instead of once per tick, and the objective and the high-count rows
(balance, SoC, survival, fuel) built from `(variable, coefficient)` lists rather than pulp operator
overloading, which allocated an intermediate expression per term.

Timing asserts run only with `LUMEN_BENCH_STRICT=1`; by default the benchmark asserts convergence
(status `Optimal`) and prints the timings, since wall time depends on the machine and its load.

| Horizon | Model ticks | Variables | Integer | Rows | Search | Wall | Status |
|---|---|---|---|---|---|---|---|
| 24 h (tail blocks 2 h) | 19 | 39,349 | 3,048 | 13,191 | 0.29 s | 0.53 s | Optimal |
| 72 h (tail blocks 6 h) | 20 | 41,420 | 3,048 | 13,884 | 0.91 s | 1.15 s | Optimal |

H = 24 h is the brief's requirement: convergence is asserted, search ≤ 2 s only under `LUMEN_BENCH_STRICT=1`. (S3-fixes merged parallel ties, hence fewer variables than the S3 figures.) H = 72 h is measured,
not asserted: from a cold start while the laptop was loaded (load average 5–7), one run hit the
limit after 2.11 s with **no incumbent**. The controller would take its logged heuristic fallback
for that tick. A 72 h horizon with 2 h tail blocks (43 ticks, 98,341 variables) consistently used
the full budget. Only the first tick is applied, so a coarser tail mainly costs precision in how far
ahead fuel is rationed.

Full replays at H = 24 h (`run_compare`):

| Preset | Ticks | Search mean / max | Wall mean / max | Fallbacks |
|---|---|---|---|---|
| `tallinn_coldsnap` | 288 | 0.43 s / 1.53 s | 0.68 s / 1.78 s | 0 |
| `lviv_strike` | 96 | 0.40 s / 0.48 s | 0.65 s / 0.72 s | 0 |

A few coldsnap ticks overshoot the 2 s search limit slightly: HiGHS checks the limit between search
steps. Every one still returned a usable incumbent. Because a time-limited MIP stops on whatever incumbent
it has, per-tick results are not bit-identical between runs, and marginal survival figures can move
slightly.

## 9. Assumptions

- η = 0.95 both ways for every pack; no per-chemistry or per-temperature efficiency curve.
- **Islanding is the central modelling assumption.** The MILP plans coordinated islanding —
  back-feed across cells and through energised transit feeders — and only the Lumen controller's
  actions get it executed (`islanding_mode="coordinated"`). Every baseline, and Lumen's own heuristic
  fallback, is executed site-locally: each DER feeds only the site it is wired to. A hospital genset
  sits behind the hospital's automatic transfer switch; a diesel hub feeds its own building; nobody
  back-feeds a de-energised public feeder without a grid-forming controller, protection coordination
  and DSO permission; rotation schemes do not island at all. Giving the baselines network back-feed
  would erase the capability the comparison measures (docs/ENGINE.md, "Islanding modes").
- Cold hides energy from extraction (factor `f`, −30 % at −25 °C, S2's
  `cold_weather_capacity_factor`) and derates discharge power; it does not shrink the pack, and
  charging fills to nominal capacity. Not applied to stationary batteries, including the T0-D packs.
- Only an EV cluster's V2G pool can be dispatched, on energy as well as power (§4.2). `synth_fleet`
  already builds the share into `p_discharge_kw_total` (n × V2G share × charger kW), so the discharge
  rating must not be multiplied by `v2g_share` again; an earlier S3 revision did, squaring the derate
  (private cars 15 % → 2.25 %).
- T0-D siren and ESTER-relay backup packs are UPS-style (`Stepper.autonomous_backup_ids`): they
  discharge into their own cell whenever it is fully down, with or without a controller command, so
  baselines that never issue storage setpoints get them too. A controller setpoint overrides this.
- Charging fills an EV pack only to its cold-derated ceiling, the same bound the MILP plans against.
- No PV irradiance forecast exists yet (`ForecastWindow` has no PV field, and the Tallinn snapshot
  has no PV assets), so a PV asset is modelled as producing nothing. The variables and the
  curtailment output exist so that becomes a data change, not a code change.
- T0-D siren and ESTER-relay standby loads (0.5 kW, 3.0 kW) are documented assumptions, not
  measurements; they exist because a zero load makes the node's own battery — and the T0-D survival
  clock it drives — meaningless.
- Every genset in a cell is commanded independently, but fuel burn at a multi-genset cell is still
  split proportional to rating (an S2 simplification carried forward, see docs/ENGINE.md).

## 10. Known gaps

**The plan is advisory; the Stepper executes.** `Actions` can express setpoints, genset commitment
and breaker cuts, but not flows. The Stepper therefore re-derives the actual dispatch from the
offered capacity, and the MILP's exact routing reaches it only indirectly. Two consequences:

- S3 replaced the Stepper's greedy spanning-tree island flow with an exact, tier-weighted
  minimum-cost flow per island (`engine/islands.py`): each (cell, tier, phase) load is fed through
  the feeder graph at zero cost or left unserved at its tier weight (comfort at 10 %), mirroring this
  model's objective. An intermediate version ran one max-flow per tier pass; it was exact within a
  pass but not across passes, and on the coldsnap lost 36 kW of T0 essential and starved T1 to
  57 kW of 19,694 kW at a single tick. Capacities are integer watts (`network_simplex` needs
  integers); ~18 ms per 116-cell island.
- The emitted genset and storage intents are raised to a **critical-load floor** — the T0-D/T0/T1
  essential demand in the asset's own de-energised cell (`controller._critical_floor_kw`) — because
  a genset throttled to the plan's level can leave its own hospital short once the Stepper
  re-derives dispatch. It never applies in energised cells.
- Cell-level curtailment has no exact projection: `Actions` can cut a whole cell's T3/T4 but cannot
  say "serve 40 % of this cell's T3 comfort". An earlier revision emitted such whole-cell cuts
  wherever the plan curtailed an energised cell, and over-shed badly (lviv_strike: 6.97 GWh of T3
  unserved vs 4.40 GWh for the rotation baseline). The controller now emits no cuts in energised
  cells; grid-side curtailment is executed by the Stepper's import-cap enforcement, which sheds T4
  comfort first and works upward pro rata — the order of this model's tier weights. For Lumen,
  `import_cap_shed_kwh` is therefore that execution, not an over-import.

**Closed in the S3 follow-up:**

- *Restored-cell transit.* The Stepper now groups dark cells by `compute_dispatch_islands`, over the
  whole undamaged feeder graph; energised cells in an island are transit buses that carry flow but
  keep their own load on the grid. The MILP's back-feed through a restored cell is now executed.
- *Import cap.* The Stepper enforces `grid_import_cap_kw` for every controller, shedding T4 upward
  (`engine/import_cap.py`), so unserved kWh is like-for-like across controllers.
- *Survival tolerance.* Survival hours end at the first *material* essential shortfall of a tier
  (more than max(1 % of its essential demand, 5 kW)); the strict any-shortfall figure is still
  reported (`strict_survival_hours_by_tier`).

**Still open:**

- A positive (charging) setpoint is applied only in a grid-served cell, and its draw is not added to
  that cell's demand — so charging is free to the Stepper's balance and the import cap, though not to
  the MILP's.
- **Departure SoC is a hook only** (S3-fixes M3). `StorageSpec.departure_min_kwh` is implemented and
  tested, but `aggregation` does not populate it. Deriving it from the availability curve (hold, say,
  50 % SoC before the morning drop) is a policy value, not a physical one, and as a hard constraint it
  would be infeasible whenever a pack starts below it with no grid to charge from; it needs a soft,
  priced form and an agreed owner contract first.
- **Fuel is rationed across the outage only when a restoration forecast exists** (M5).
  `MilpController.restoration_tick` scales each window's fuel budget by `H / remaining outage hours`.
  `run_compare` does not set it: the replay has no operator ETR, and feeding the scenario's own
  restoration schedule would hand the controller ground truth. Without it, fuel is rationed only
  inside the 24 h horizon. A linear terminal value on leftover fuel was considered and rejected: it is
  mathematically a uniform increase of `c^fuel`, not rationing.
- The Stepper's island executor prefers storage over diesel and local supply over imports only as a
  tie-break (M6); it does not reproduce the MILP's per-asset plan.
- A transit cell's ties carry island flow without a joint thermal limit against the cell's own grid
  supply (docs/ENGINE.md, known simplifications).
- Per-tick solve results are not reproducible bit-for-bit (§8).

## 10a. DER sizing gap

The critical tiers cannot all be carried at the coldsnap's worst hour (08:00), by any controller. This is a
finding about the asset base, not a solver shortcoming, and the assumptions have not been changed to
hide it. `run_compare` prints it per scenario as a `capacity gap` line.

Power at the worst hour — the hour where T0-D+T0+T1 essential demand exceeds available DER by the
most, 08:00 in both presets (demand is flat across the day at −25 °C; V2G availability is lowest in
the morning commute). DER is rated genset kW, plus EV discharge rating × that hour's plug-in
availability × cold derate, plus backup pack discharge rating:

| | tallinn_coldsnap (−25 °C) | lviv_strike (5 °C) |
|---|---|---|
| T0-D+T0+T1 essential at 08:00 | 62,485 kW | 47,286 kW |
| Gensets | 50,438 kW | 39,325 kW |
| V2G (private / bus / van / taxi) | 5,515 kW (4,042 / 630 / 92 / 751) | 7,879 kW (5,774 / 900 / 132 / 1,072) |
| T0-D backup packs | 44 kW | 44 kW |
| **Gap (demand − DER)** | **6,489 kW short** | **38 kW short** |

An earlier estimate of ~52 MW was the capacity *offered* at one tick (gensets already out of fuel or
not committed); the rated figure above is the ceiling with everything committed. Energy makes it
worse, not better — gensets hold 24–72 h of fuel and V2G packs deplete within hours at this draw — so
6.5 MW is the minimum marginal capacity needed, not a sufficient one.

Levers, measured against the same hour:

| Lever | Added at 08:00, coldsnap | Closes 6.49 MW alone? |
|---|---|---|
| Hold the bus depot for V2G (60 buses, 21 MWh, 9 MW rating; today its 08:00 availability is 10 %) | +5,670 kW | No (820 kW short) |
| Private V2G share 15 % → 30 % | +4,042 kW | No |
| Gensets at the water works (1 site, 1.2 × its own essential peak) | +108 kW (its own 90 kW load) | No |
| Bus depot + private 30 % | +9,712 kW | Yes, 3.2 MW margin |

The bus depot is the cheapest single lever: 60 vehicles under one operator, one control point, and
the energy is already on site. It needs a timetable change (keeping buses plugged in during the
morning commute) rather than new hardware. Private V2G at 30 % needs ~1,500 more bidirectional 11 kW home
chargers (16.5 MW rated, ×0.35 morning availability ×0.7 cold derate) and an aggregator contract. Water-works gensets barely move the power balance, but water
infrastructure has no backup at all today (docs/DATA.md), so they belong in the plan for a
different reason.

## 11. References

- Tahir, *Linear Programming for Cost Optimization in Energy Management Systems: Formulation and
  Practical Limits* — eq. `eq:soc` (SoC recursion) and `eq:bounds` (power/energy bounds) are the
  baseline this model's §4.2 extends, and §4.2's remark on simultaneous charge/discharge is that
  paper's argument applied here. `~/Documents/LP-EMS-draft/main.tex`.
- Palma-Behnke et al. (2013) — the receding-horizon / re-solve-and-apply-one-step pattern of §6.
- `docs/PLAN.md` §6.5 (control models), §6.6 (EV integration), §6.8 (prevent/withstand/recover),
  §6.9 (defensive T0-D tier).
