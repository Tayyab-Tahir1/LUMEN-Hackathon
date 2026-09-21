# Engine protocol (S2-fixes H1, revised by S3)

This is the contract the S3 MILP controller is written against. It has three parts -- `SimState`
(now), `ForecastWindow` (near future), `Actions` (what a controller may command) -- plus the tick
order `Stepper.run` executes them in. All three types live in `sim/lumen_sim/engine/state.py`.

## Controller protocol

```python
class Controller(Protocol):
    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions: ...
```

`decide` reads `state`/`forecast` and returns `Actions`; it never mutates engine state. The three
current-practice baselines (`TallinnLineRotation`, `ValenciaGensetsOnly`, `LvivGroupsDiesel`, in
`engine/baselines.py`) and the S3 `optim.controller.MilpController` all implement it. The MILP
controller keeps its own warm start and solve statistics between calls, but nothing the Stepper reads.

`engine/degraded.DegradedController(inner, scada_lost_cell_ids=frozenset(), asset_cell_ids={})`
wraps any controller. For cells in `scada_lost_cell_ids` it replays the last `Actions` it issued
(breaker state, genset intent and level, storage setpoints of assets in those cells) instead of the
inner controller's fresh command, and adds an `("scada_stale", cell_id)` alert. The asset-to-cell
map is read from `SimState.der`; `asset_cell_ids` supplements it for assets not in the snapshot.

## SimState -- the current tick, ground truth

| Field | Meaning |
|---|---|
| `tick` | 0-indexed 15-minute tick counter for this scenario run. |
| `energised_cells` | Cells with grid power *before* this tick's controller decision -- i.e. the hazard timeline's state, not yet reduced by any proactive cut the controller is about to make. |
| `damaged_edges` | Feeder edges (as `frozenset({a, b})` pairs) that cannot carry any power this tick, regardless of capacity. |
| `islands` | Connected components of *de-energised* cells, linked by undamaged edges (`engine/islands.compute_islands`) -- informational only, computed before the controller's cuts. The Stepper's dispatch uses a different, energisation-aware grouping (see tick order step 8). |
| `demand_by_cell` | `dict[cell_id, dict[Tier, TierDemand]]` -- this tick's real synthesized demand, essential/comfort split, for every cell. |
| `der` | A `DerState`: every DER asset's current runtime snapshot (below). |
| `grid_import_cap_kw` | `None` means unlimited import; otherwise the city-wide ceiling on grid draw this tick. The Stepper **enforces** it (step 9): demand a controller leaves above the cap is shed by the Stepper. |
| `weather_now_c` | Outdoor temperature this tick (drives both demand and EV cold derate). |

### DerState -- runtime snapshot of every DER asset

- `EVClusterRuntime`: describes the cluster's **V2G pool**, the only dispatchable part of the fleet
  (capacity `capacity_kwh_total x v2g_share`). `available_kwh` is the deliverable pool energy above
  the reserve floor, `(energy - reserve) x extraction_factor`. `available_kw_charge` is the pool's
  share of the plugged-in charge rating; `available_kw_discharge` is scaled by plug-in availability
  and the cold derate. Also `soc_mean` (pool SoC, derived from the energy the Stepper tracks),
  `reserve_soc`, `v2g_share`, and `extraction_factor` (the cold derate `f(T)`).
- `GensetRuntime`: `kw` (rated), `fuel_kwh` (remaining energy budget), `min_load_frac`, `on`
  (whether it actually ran *last* tick -- informational; this tick's on/off is `Actions.genset_on`).
- `BatteryRuntime`: `capacity_kwh`, `p_charge_kw`/`p_discharge_kw`, `soc` (tracked). The Tallinn
  presets include one synthetic backup pack per T0-D siren/ESTER site (`docs/DATA.md`).

**The Stepper owns all of this state.** A controller only requests intents; the Stepper enforces
fuel depletion, `min_load_frac`, reserve floors, pack energy and power limits when applying them.

## ForecastWindow -- lookahead, not ground truth

```python
ForecastWindow(ticks, demand_by_cell, temperature_c, grid_import_cap_kw)
```

The next `min(4, remaining_ticks)` ticks' demand, temperature and import cap -- one hour of
lookahead. The baselines ignore it. The MILP extends it to its 24-72 h horizon by persistence
(`docs/MODEL.md` §6). No PV field exists yet; EV availability lives on each `EVCluster`'s
`availability_by_hour` curve.

## Actions -- what a controller may command

```python
Actions(
    forced_off_cells: frozenset[str] = frozenset(),
    der_setpoints_kw: dict[str, float] = {},   # EVCluster/Battery id -> kW, negative = discharge
    genset_on: dict[str, bool] = {},           # Genset id -> intent
    genset_level_kw: dict[str, float] = {},    # Genset id -> partial-load level
    pv_curtailment_kw: dict[str, float] = {},  # no PV assets in the presets yet
    alerts: tuple[tuple[str, str], ...] = (),  # (kind, detail); e.g. solver_fallback, scada_stale
    tier_exempt: bool = False,
    islanding_mode: "site_local" | "coordinated" = "site_local",
    planned_vs_applied: dict[str, tuple[float, float]] = {},  # asset -> (planned kW, applied kW)
)
```

- `forced_off_cells` + `tier_exempt=False` (Tallinn): the whole cell is cut and joins the fully-down
  set, dispatched like any hazard-de-energised cell under the controller's islanding mode.
- `forced_off_cells` + `tier_exempt=True` (Lviv): only T3/T4
  demand in those cells is cut; T0-D through T2 stay grid-served (`engine/scheduler.EXEMPT_TIERS`).
  The cut tiers never join an island: site-locally they get only DER wired to their own sites, and
  in coordinated mode any DER in their own cell.
- `genset_on`: **intent only**. The actual state is this AND "remaining `fuel_kwh` covers one tick
  at `min_load_frac * kw`" (`engine/der_dynamics.genset_runtime`).
- `genset_level_kw`: **honoured**. An `on` genset with a level is offered at
  `clamp(level, min_load_frac * kw, kw)`; one without a level is offered at its rating
  (`engine/der_sources.genset_sources`).
- `der_setpoints_kw`: negative values offer that much discharge, capped by the pack's power rating
  and by what its deliverable energy supports over one tick; positive values charge the pack from the
  grid, only in a grid-served cell and only up to its nominal capacity (an EV cluster's V2G pool).
  The baselines never set it.
- `islanding_mode`: how far this tick's DER may reach -- see "Islanding modes" below.
- `planned_vs_applied`: informational, for the API. The MILP records the optimiser's first-tick
  plan next to the intent it actually emitted, per genset and storage asset, so the critical-load
  floor's overrides are visible.

## Islanding modes -- the central modelling assumption

Current practice and Lumen do not differ in how much DER exists -- every controller sees the same
fleet -- but in how far that DER may reach. The Stepper takes that from `Actions.islanding_mode`
(`engine/tick_dispatch.py`):

- **`site_local`** (the default; all three baselines, and Lumen's heuristic fallback). Every DER
  serves only the load it is wired to: a genset its host site, a UPS pack its siren or radio relay, a
  private V2G car its own house (V2H, the cell's residential T3 load). Nothing crosses a site
  boundary -- not to another cell, not even to another site in the same cell -- and no island is
  formed. The asset-to-site wiring is `Stepper.asset_host_site_ids` (built from `synth_fleet`'s
  `genset-<site>` / `backup-<site>` ids in `scenarios/assets.py`); private EV clusters are hosted
  automatically; an unwired asset (bus depot, van fleet) serves nothing.
- **`coordinated`** (`MilpController`). Dark cells pool DER across dispatch islands over the whole
  undamaged feeder graph, with energised cells as transit buses, solved exactly by the min-cost
  flow in `engine/islands.py`. An island is only energised if it has a grid-forming source -- a
  committed genset or a discharging pack in its dark cells, or a live transit feeder -- which is
  where the MILP's grid-forming constraint bites in execution.

The physical justification: a hospital genset sits behind the hospital's automatic transfer switch
and only ever feeds its own site; a Lviv-style diesel hub feeds its own building; nobody back-feeds a
de-energised public feeder without a grid-forming controller, protection coordination and the DSO's
permission, and rotation schemes do not island at all. Coordinated islanding is exactly the capability
Lumen adds, so granting it to the baselines would erase the difference the comparison exists to
measure. The heuristic fallback runs when no plan exists (solver failure, or SCADA loss behind
`DegradedController`), and without a plan there is no coordinated islanding either.

## Tick order (`Stepper.run`, one iteration)

1. Compute this tick's `demand_by_cell`.
2. Compute `hazard_energised` from the scenario's `HazardEvent` timeline.
3. Build `state.der` from the Stepper's tracked state: EV cluster and battery energy (kWh, integrated
   every tick), this hour's availability and cold derate, genset fuel.
4. Compute `state.islands` over `hazard_energised` (informational).
5. Build `ForecastWindow`.
6. Call `controller.decide(state, forecast) -> actions`.
7. Recompute genset runtimes with **this** tick's `actions.genset_on`, and build the DER offers
   (`engine/der_sources`): gensets at their level, storage at its discharge setpoint. Autonomous
   backup packs (`Stepper.autonomous_backup_ids`, the T0-D siren/ESTER UPS packs) discharge into
   their own cell whenever it is fully down, unless the controller set a setpoint for them.
8. Dispatch (`tick_dispatch.dispatch_tick`). Cells are partitioned into full-grid (energised, not
   cut), tier-exempt-cut and fully down (hazard-down or non-exempt cut). Full-grid cells are served
   by the grid (`dispatch.allocate_cell`). The rest depends on the islanding mode:
   - `site_local`: `site_local.site_local_dispatch` -- each source serves its host load in the dark
     tiers (all tiers of a fully-down cell, T3/T4 of a tier-exempt cut), essential first. No islands.
   - `coordinated`: tier-exempt cells draw on their own cell's DER for T3/T4
     (`allocate_cell_partial_grid`). Fully-down cells are grouped by
     `islands.compute_dispatch_islands`: connected components of the **whole** undamaged feeder
     graph that contain at least one dark cell. Energised cells in a component are *transit* buses:
     their own load stays on the grid, they offer no DER, but their undamaged ties carry flow, so a
     genset in one dark cell can back-feed through a restored neighbour to another dark cell. An
     island without a grid-forming source (`tick_dispatch.island_has_grid_former`) serves nothing.
     Each island is solved exactly by `allocate_island` as one tier-weighted minimum-cost flow
     (`networkx.network_simplex`, integer watts): every (cell, tier, phase) load is fed through the
     ties or left unserved at its tier weight (comfort at 10 %), each tie bounded by
     `FeederEdge.cap_kw` in both directions. Tie-break costs four orders of magnitude below the
     cheapest unserved load (storage before diesel, local before imported, short routes before long)
     keep the choice of producing asset stable from tick to tick.
9. Enforce the import cap (`engine/import_cap.enforce_import_cap`). If grid draw from full-grid
   cells and the exempt tiers of tier-exempt cells exceeds `grid_import_cap_kw`, the Stepper sheds
   T4 comfort, T4 essential, T3 comfort, T3 essential, ... up to T0, pro rata across cells within
   each layer, until the cap holds, and logs the tick (`logging`, INFO). This applies to every
   controller, so unserved kWh is like-for-like.
10. Attribute DER *production* (not receipt -- an exporting cell burns its own fuel) to assets:
    per asset in site-local mode, per (cell, source kind) pro rata to offers in coordinated mode.
    Burn genset fuel; drain each pack by `delivered / (eta x extraction_factor)`
    (`storage_ops.deplete_sources`); then apply charging setpoints (`storage_ops.apply_charging`).
11. Accumulate served/shed kWh per tier (`engine/kpi.RunTotals`), per-asset totals, and advance both
    survival clocks.
12. If `Stepper.run(..., on_tick=callback)` was given, build a `records.TickRecord` and pass it on.
    `Stepper.charger_fleets` split each cluster's applied net kW across its chargers
    (`charger_fleet.ChargerFleet.commanded`, `FAULTED` and unplugged chargers left at zero) and the
    per-charger commands go into the record.

## TickRecord (`engine/records.py`, S4 prerequisite)

A pydantic model, one per tick; `record.model_dump_json()` is the wire format, and
`records.collect_ticks(lambda on_tick: stepper.run(controller, n, on_tick=on_tick))` collects them.
Every mapping is flattened into rows (no tuple or enum keys): `energised_cell_ids`,
`forced_off_cell_ids`, `tier_exempt`, `damaged_edges`, `islands` (dark and transit cell ids),
`cells` (served/shed essential and comfort kW per cell x tier), `der` (per asset: kind, end-of-tick
SoC or fuel, availability, applied setpoint, genset on/level, produced and charged kW),
`planned_vs_applied`, `charger_commands`, `alerts`, `import_cap_shed_kw`, and an empty `risk` map
reserved for S4. `OptimSolution.to_records()` flattens a MILP schedule the same way.

### Island reporting: one row per district, not per feeder-graph component (S6)

**Finding (S5/S6):** at tick 32 of `tallinn_coldsnap` under `lumen_milp`, the console reported 2
islands, one spanning 116 of 119 cells. Investigation: the Tallinn twin's 432 feeder edges already
form only two connected components (116 + 3 cells) with **no hazard applied at all** -- 110 of them
cross district boundaries, so the raw feeder graph is one city-wide mesh, not eight separate
per-district networks. `transit_cell_ids` was not the cause here (that tick's big component had zero
transit cells -- it was 116 *dark* cells directly linked); the giant island was 116 real hospitals,
schools and homes each served by their own genset or battery, correctly computed as one connected
component simply because most of the city was dark at once.

**Ruling: `compute_dispatch_islands`'s connectivity is correct and unchanged.** `allocate_island`
must see the whole component to share capacity-limited ties exactly (the S2 fix that stopped a
hospital dying at 34 h by routing genset export through a restored neighbour, see
`engine/islands.py`'s and `compute_dispatch_islands`'s docstrings) -- shrinking that graph would
silently reintroduce the bug it fixed. The bug is in **reporting**: "island" on the console/pitch
means "a district's cells behind one grid-forming anchor" (the design boards' ~7 compact shapes),
not "one connected component of the feeder graph" -- and since each district runs its own MV ring
(see "Powerflow sizing" above) and typically its own grid-forming genset/battery, a component that
spans multiple districts is really several districts' worth of independently-anchored service that
happen to share one graph component.

**The rule:** `engine/islands.report_islands_by_district` splits each `DispatchIsland` into one
`DistrictIsland` sub-island per district it touches (a single-district island, the common case once a
hazard is localised, passes through untouched) before `engine/records._island_rows` picks each
sub-island's anchor in this order: its own live transit tie first, else the top-offered genset/storage
among its dark cells, else its lexicographically smallest dark cell if unformed. This only changes how
`TickRecord.islands` / `IslandRecord` rows are grouped and counted for the API and console --
`allocate_island`'s served/shed kW per cell, and every KPI derived from it (`max_island_cell_count`
included, which already counted `island.dark` directly rather than reported rows), are unaffected.
Verified: the tick-32 coldsnap run above now reports 9 islands -- one per each of the 8 districts with
a dark cell in the big component, plus the small 3-cell component (already confined to `kesklinna`, so
unsplit) reported alongside `kesklinna`'s other row -- each anchored on its actual highest-offered
genset/battery.

**Anchor rule after the split, cross-district case (S6 fix #12):** a district's slice of the parent
island can have *no* transit cell of its own while the parent island still reaches the live grid
through a transit cell that happens to sit in a *neighbouring* district -- `allocate_island` served
that slice through the whole (undivided) feeder-graph component, so it is genuinely grid-formed even
though the tie sits outside its own district's boundary. `_island_rows` therefore checks the sub-
island's own `transit` first, then falls back to the *parent* island's full `reach_transit` set
(carried on `DistrictIsland`, not narrowed to one district) before ever considering a local
genset/battery -- reporting the real anchor cell even when it lies in another district, rather than
misattributing the slice to a local generator or marking it "unformed". `IslandRecord.anchor_district_id`
names whichever district that anchor cell actually sits in, so the console can show "grid-tied via
{district}" instead of implying a phantom local source. `IslandRecord.transit_cell_ids` itself is
unaffected -- it still reports only this row's own district's transit cells, so a slice's local ring
membership is never misrepresented.

Separately (S6 fix #11): a cell missing from `cell_district_id` -- degenerate input, not something the
seeded scenarios produce -- groups as its own singleton "district" keyed by its own id in both the
dark-cell and transit-cell lookups, rather than the dark-cell lookup raising `KeyError` while the
transit-cell lookup tolerated it silently. `IslandRecord.anchor_district_id` falls back the same way.

Restoration ordering is not a per-tick step -- it is baked into `HazardEvent.stages` at
scenario construction (`scenarios/base.tallinn_coldsnap`, T0-D/T0 districts first).

## ScenarioResult

| Field | Meaning |
|---|---|
| `essential_served_kwh_by_tier` / `essential_shed_kwh_by_tier` | Essential energy per tier, after the import cap. |
| `comfort_served_kwh_by_tier` / `comfort_shed_kwh_by_tier` | Comfort energy per tier. |
| `survival_hours_by_tier` | Hours until the first tick at which that tier's city-wide essential shortfall is **material**: more than max(1 % of the tier's essential demand that tick, 5 kW) (`kpi.essential_shortfall_is_material`). A 3 kW telecom shortfall no longer ends a city-wide clock. The full horizon if it never happens. |
| `strict_survival_hours_by_tier` | The previous rule: first tick with any essential shortfall at all. |
| `import_cap_shed_kwh` / `ticks_import_cap_enforced` | Load the Stepper shed because the controller left grid draw above the cap, and on how many ticks. Zero for a controller that respects the cap. |
| `max_island_cell_count` / `ticks_with_active_pooling` | Largest island (dark cells only) and ticks with a multi-cell island. |
| `ev_discharged_kwh_by_fleet_type` / `battery_discharged_kwh` / `genset_fuel_kwh_used` | DER energy actually used. |
| `produced_kwh_by_asset` / `charged_kwh_by_asset` / `fuel_kwh_used_by_genset` | The same per asset id: energy delivered to load, energy drawn from the grid, fuel burned. |

`ScenarioResult.to_dict()` returns a JSON-safe dict (enum keys become strings).

## S8 additions

Two small engine-layer modules added for S8 (docs/API.md has the full REST shapes; this is just
where the logic lives):

- **`engine/rotation_schedule.py`**: `group_schedule_blocks(ticks, cell_ids)` compresses a run's
  per-tick `TickRecord.forced_off_cell_ids` into contiguous on/off blocks for one hashed cell-group
  (majority rule: a tick counts as "off" for the group once more than half its cells are forced
  off, `MAJORITY_OFF_THRESHOLD = 0.5`). Pure function over already-computed ticks — no new engine
  state, no `Stepper` changes; `GET /runs/{id}/schedule?group=` is the only caller.
- **`engine/hub_assignment.py`**: `resilience_hubs(city)`, `synthetic_volunteer_pool(city)`, and
  `assign_hubs(hubs, volunteers, powered_hub_ids)` — a greedy nearest-by-haversine-distance
  assignment of volunteer EVs to V2G-capable resilience hubs (T1 `shelter` + T0-D
  `resilience_centre` sites), independent of `Stepper`/`EVCluster` dispatch. `extra_hub_ev_clusters
  (city)` packages the synthetic volunteer pool as additional `EVCluster`s for
  `optim.controller.MilpController.use_hub_volunteers` (default off) to add to its own fleet — the
  only point where this module's output reaches the solver, and only when a caller opts in.

Replay computation itself (`api.replay_compute`, `api.replays`) intentionally lives in `api/`, not
`engine/` — it depends on `api.registry`/`api.runs`, and the engine layer must not import the API
layer back (see `engine/records.py`'s module docstring). It calls `Stepper.run` exactly the way
`api.runs.build_stepper`/`wrap_for_risk` already do; nothing about the engine itself changed for
replays.

## Known simplifications

- Genset fuel burn at a multi-genset cell is split pro rata to offer, not a real per-asset dispatch.
- The MILP's plan is advisory: `Actions` cannot express flows, so the Stepper re-derives routing
  from offers (exactly, per step 8). Cell-level partial comfort curtailment cannot be expressed
  (`docs/MODEL.md` §10).
- A transit cell's feeder ties carry island flow on top of its own grid supply without a joint
  thermal limit: the tie capacity bounds island flow, and the cell's grid draw is bounded only by the
  city-wide import cap.
- A charging setpoint's draw is not added to the cell's demand, so it does not count against the
  import cap.
- The import cap is city-wide; there is no per-substation or per-feeder grid limit.
- Site-local wiring is inferred from `synth_fleet`'s asset ids; a real deployment would take it
  from the asset register. V2H serves the cell's residential load as one aggregate, not per house.
- In coordinated mode, a tier-exempt cut's T3/T4 draw on any DER in their own cell rather than on
  specific sites (cell-local, not island-wide).
- **DER dispatch requires a de-energised island (S8, Opus review decision, `estlink_import_cap`
  investigation).** Every genset/battery/V2G activation in this engine is scoped relative to an
  `engine.islands.compute_islands` island -- there is no path for the MILP or any baseline
  controller to dispatch DER against a pure city-wide import-cap deficit where every cell stays
  energised (no hazard event ever fires, so no island ever forms). Confirmed directly: for
  `estlink_import_cap` (real anchor: Estlink 2 trip, 25 Dec 2024, import capacity down to ~35%, no
  cell ever lost grid), both the `lumen_milp` and `tallinn_line_rotation` arms show
  `genset_fuel_kwh_used == 0.0` and `MilpController.fallback_count == 0/192` (ruling out solver
  timeout as the explanation) -- the MILP has genuine 43.3 MW of genset capacity available against
  a ~422 MW deficit and never touches it, because there is no island to attach it to. The result:
  Lumen makes the same rotation-shed decisions current practice does for this preset (`GET
  /replays/estlink_import_cap` reports `demo: false` with a `limitation` string rather than
  presenting this as a normal Lumen-vs-baseline comparison).
  **Fix (possible S9 scope):** a new "grid-connected DER dispatch" mode, activated when the
  city-wide import cap itself is exceeded (independent of any island existing) rather than only
  when a cell is de-energised -- gensets/batteries would offer into the shortfall the same way they
  offer into an island's local deficit today, with the MILP/rotation baseline choosing which cells'
  shed is backfilled by that capacity. Rough effort estimate: a full day for a first-cut MILP
  formulation change (new constraint/variable coupling DER offer to city-wide deficit rather than
  island membership) plus baseline-controller wiring, another half-day for the equivalent
  `engine/islands.py`-adjacent bookkeeping so `TickRecord`/KPIs still attribute the served energy
  correctly, and a half-day for scenario/replay regression coverage -- roughly 2 person-days total,
  not a one-line fix.
