# Engine protocol (S2-fixes H1)

This is the contract the S3 MILP controller is written against. It has three parts -- `SimState`
(now), `ForecastWindow` (near future), `Actions` (what a controller may command) -- plus the tick
order `Stepper.run` executes them in. All three types live in `sim/lumen_sim/engine/state.py`.

## Controller protocol

```python
class Controller(Protocol):
    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions: ...
```

`decide` is a pure function: it reads `state`/`forecast`, returns `Actions`, and never mutates
anything. All three current-practice baselines (`TallinnLineRotation`, `ValenciaGensetsOnly`,
`LvivGroupsDiesel`, in `engine/baselines.py`) implement it; the S3 MILP will too.

## SimState -- the current tick, ground truth

| Field | Meaning |
|---|---|
| `tick` | 0-indexed 15-minute tick counter for this scenario run. |
| `energised_cells` | Cells with grid power *before* this tick's controller decision -- i.e. the hazard timeline's state, not yet reduced by any proactive cut the controller is about to make. |
| `damaged_edges` | Feeder edges (as `frozenset({a, b})` pairs) that cannot carry any power this tick, regardless of capacity. No S2 preset damages an edge; the field exists for scenarios that do (e.g. a targeted strike on a specific line). |
| `islands` | Connected components of *de-energised* cells, linked by undamaged edges (see `engine/islands.py`) -- informational, computed over `energised_cells` before the controller's own cuts are applied. A grid-up cell is never part of an island (it doesn't need DER pooling). |
| `demand_by_cell` | `dict[cell_id, dict[Tier, TierDemand]]` -- this tick's real synthesized demand, essential/comfort split, for every cell. |
| `der` | A `DerState`: every DER asset's current runtime snapshot (below). |
| `grid_import_cap_kw` | H3: `None` means unlimited import; otherwise the city-wide ceiling on grid draw this tick. A controller must shed or dispatch DER to cover any demand above this cap even when `energised_cells` says the grid is nominally "up" -- the cap models a supply-side shortfall (e.g. a damaged transmission link), not a local outage. |
| `weather_now_c` | Outdoor temperature this tick (drives both demand and EV cold derate). |

### DerState -- runtime snapshot of every DER asset

- `EVClusterRuntime`: `available_kwh` (usable energy above the reserve floor, already cold-derated), `available_kw_charge`/`available_kw_discharge` (already scaled by this hour's plug-in availability, discharge also cold-derated), `soc_mean`, `reserve_soc`, `v2g_share`.
- `GensetRuntime`: `kw` (rated), `fuel_kwh` (remaining energy budget), `min_load_frac`, `on` (whether it actually ran *last* tick -- informational only; this tick's on/off is `Actions.genset_on`, not this field).
- `BatteryRuntime`: `capacity_kwh`, `p_charge_kw`/`p_discharge_kw`, `soc`. No stationary batteries exist in the S2 Tallinn snapshot; the type exists for S8 preset authoring.

**The Stepper owns all of this state.** A controller never mutates SoC or fuel directly -- it only
requests intents (below), and the Stepper enforces physics (fuel depletion, `min_load_frac`,
reserve floors) when applying them.

## ForecastWindow -- lookahead, not ground truth

```python
ForecastWindow(ticks, demand_by_cell, temperature_c, grid_import_cap_kw)
```

The next `min(4, remaining_ticks)` ticks' known/forecast demand, temperature and import cap --
one hour of lookahead at 15-minute ticks. S2's three baselines are purely reactive and ignore it
entirely; it exists so the S3 MILP (which needs lookahead to pre-position DER/EV charging ahead of
a forecast deficit) has something to read from tick one. No PV field exists yet (S2 has no PV
assets); EV availability lives on each cluster's own `availability_by_hour` curve on the static
`EVCluster`, not a separate forecast field.

## Actions -- what a controller may command

```python
Actions(
    forced_off_cells: frozenset[str] = frozenset(),
    der_setpoints_kw: dict[str, float] = {},   # keyed by EVCluster/Battery id, signed (negative = discharge)
    genset_on: dict[str, bool] = {},           # keyed by Genset id -- the controller's *intent*
    genset_level_kw: dict[str, float] = {},    # unused in S2; hook for partial-load dispatch
    pv_curtailment_kw: dict[str, float] = {},  # unused in S2 -- no PV assets
    alerts: tuple[tuple[str, str], ...] = (),  # unused in S2 -- no alert consumer yet
    tier_exempt: bool = False,
)
```

- `forced_off_cells` + `tier_exempt=False` (Tallinn): the whole cell is cut, joins the fully-down
  set, and is dispatched through island pooling like any hazard-de-energised cell.
- `forced_off_cells` + `tier_exempt=True` (Lviv): only T3/T4 demand in those cells is cut; T0-D
  through T2 stay grid-served on a priority feeder (`engine/scheduler.EXEMPT_TIERS`). These cells
  are dispatched cell-locally against their own genset only -- they do **not** join an island, on
  the documented assumption that a rotation-exempt feeder and a black-start island are different
  physical arrangements in this model.
- `genset_on`: **intent only**. The Stepper computes the genset's actual on/off state by ANDing
  this with whether remaining `fuel_kwh` covers at least one tick at `min_load_frac * kw` (see
  `engine/der_dynamics.genset_runtime`) -- a controller cannot force a genset to run below its
  floor or past empty.
- `der_setpoints_kw`: defined for S3; no S2 baseline sets it (none of the three real-world
  practices use EV/V2G -- that's the documented weakness the Lumen replay targets), so it is
  always `{}` in this round.

## Tick order (`Stepper.run`, one iteration)

1. Compute this tick's `demand_by_cell` (real synthesized demand, essential/comfort split).
2. Compute `hazard_energised` from the scenario's `HazardEvent` timeline (`energised_cells_at_tick`).
3. Build `state.der` fresh: `EVClusterRuntime` recomputed from each cluster's (constant, in S2)
   `soc_mean` plus this hour's availability and this tick's cold derate; `GensetRuntime` built from
   the *previous* tick's `genset_on` decision (informational only, see above) and current
   `fuel_kwh`; `BatteryRuntime` passthrough.
4. Compute `state.islands` over `hazard_energised` (pre-decision, informational).
5. Build `ForecastWindow` (up to 4 ticks ahead).
6. Call `controller.decide(state, forecast) -> actions`.
7. Recompute genset runtimes using **this** tick's `actions.genset_on` (the authoritative on/off
   for dispatch).
8. Partition cells into: full-grid (energised, not cut), tier-exempt-cut (Lviv-style, cell-local
   genset dispatch), and fully-down (hazard-down, or Tallinn-style non-exempt cut) -- the
   fully-down set is regrouped into islands (`compute_islands`) and dispatched via
   `allocate_island` (C1: a spanning tree of the island, greedy local-self-service-then-route-
   surplus flow, capped by each `FeederEdge.cap_kw`).
9. Burn genset fuel: each island/tier-exempt cell reports how much of its *own* local DER was
   actually produced (not merely received -- a cell that exports surplus to a neighbour still
   burns its own fuel for that export); a cell hosting several `on` gensets splits the burn
   between them proportional to rated kW (no per-genset dispatch signal exists at cell
   granularity in S2).
10. Accumulate this tick's served/shed kWh (essential and comfort, per tier) into the running
    scenario totals; essential-only shedding starts the tier's survival-hours clock.

Restoration ordering (H4) is **not** a per-tick dispatch step -- it is baked into the scenario's
`HazardEvent.stages` at scenario-construction time (`scenarios/base.tallinn_coldsnap`), which now
orders districts by `RestorationSequencer.restoration_order` (a district hosting a T0-D/T0 site
comes back first) rather than raw district-id order.

## Known simplifications (carried into S3 deliberately, not fixed here)

- Genset production/fuel-burn attribution at a multi-genset cell is a proportional-to-rating
  split, not a real per-asset dispatch signal.
- `allocate_island`'s tree-flow is a greedy heuristic (one path per source/sink pair on a single
  spanning tree), not an exact multi-commodity max-flow/LP -- the S3 MILP should solve the general
  case exactly.
- A cell that re-energises mid-run (staged restoration) is removed from island computation
  entirely, even if it was acting as a transit path between two still-dark cells -- a restored
  "bridge" cell can disconnect a hospital from a still-operating genset elsewhere in the same
  former island. Seen in the DoD run (T0 survival cuts off at 34h under Valencia/Lviv, well short
  of the gensets' own 48-72h fuel budget) -- a real behaviour of this model, not a bug, but worth
  the S3 MILP solving properly.
- No S2 baseline controller ever sets `der_setpoints_kw` (EV/battery participation) -- this is the
  documented "unused EV/V2G opportunity" the Lumen replay is meant to close, not an oversight.
