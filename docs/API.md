# Lumen API (S4)

`make api` runs `uvicorn lumen_sim.api.app:app --reload --port 8000` from `sim/`. OpenAPI schema
at `GET /openapi.json`, interactive docs at `GET /docs` (the web app generates TS types from the
OpenAPI schema in S5). All request/response bodies are pydantic-validated.

## Endpoint table

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | liveness check |
| GET | `/cities` | `[{id, name}]` — only `tallinn` today |
| GET | `/cities/{id}` | full twin: districts, cells, sites, edges (the domain `City` model) |
| GET | `/cities/{id}/ders` | `{city_id, scenario_id, ders: [...], summary: {...}}` — DER inventory for the twin, run-invariant (see "DER inventory" below) |
| GET | `/scenarios` | S2/S3 presets + S4 historical case library, with narrative fields |
| POST | `/runs` | `{scenario_id, controller_name, max_ticks?}` → `{run_id, status, n_ticks}`. Runs the `Stepper` in a background thread; `max_ticks` caps the run short of the scenario's full horizon (demo/smoke use — omit for the full horizon). Returns immediately even at the concurrency cap (see "Run registry limits" below) — the run starts life as `status: "pending"`. |
| GET | `/runs/{id}` | `{status, ticks_completed, error?, kpis?}` — `kpis` is populated once `status == "completed"` |
| DELETE | `/runs/{id}` | removes a run from memory regardless of status and immediately releases its concurrency slot (see "Run registry limits" below); 204 on success, 404 for an unknown id |
| GET | `/runs/{id}/ticks/{t}` | the full `TickRecord` for tick `t` — 404 for a negative tick or an unknown run, **425 Too Early** for `t >= ticks_completed` (not computed yet) |
| GET | `/runs/{id}/powerflow/{t}` | pandapower voltage/loading validation for tick `t`'s dispatched injections, cached per `(run_id, t)` — same 404 vs 425 split as `/ticks/{t}` |
| GET | `/runs/{id}/capacity-gap` | the capacity-gap KPI for this run's scenario/fleet — needs no computed ticks, works even on a `"pending"`/`"running"` run |
| GET | `/runs/{id}/actions` | `ReadinessAction`s proposed at the run's latest computed tick's risk state (`[]` before the risk engine has stepped, or for a scenario with no precursors declared), each flagged `decided` if `POST .../actions` already recorded an operator decision on it |
| POST | `/runs/{id}/actions` | `{action_id, decision: approved\|rejected, tick, note?}` — logs an operator decision on a proposed `risk.actions.ReadinessAction`. **Does not re-simulate** (see Known limitations). |
| POST | `/runs/{id}/cells/{cell}/shed` | logs an operator cell-shed override. **Does not re-simulate.** |
| POST | `/runs/{id}/cells/{cell}/restore` | logs an operator cell-restore override. **Does not re-simulate.** |
| POST | `/compare` | `{scenario_id, max_ticks?}` → `{compare_id, status, controllers}`. Runs all four controllers (`tallinn_line_rotation`, `valencia_gensets_only`, `lviv_groups_diesel`, `lumen_milp`) on an identical city/fleet/hazard timeline — the `scenarios.run_compare` comparison, as a job. |
| GET | `/compare/{id}` | `{status, results?}` — `results` is `{controller_name: kpis}` once completed |
| GET | `/weather/{city}` | Open-Meteo grid snapshot (`?live=true` refetches and overwrites the committed snapshot) |
| GET | `/grid/live` | Elering system+price snapshot (`?live=true` refetches) |
| POST | `/alerts` | `{segment, text, channel}` → logged, demo sink (no real delivery integration — out of S4 scope) |
| GET | `/consumers/{persona}` | synthetic PWA persona data — `family_kesklinn`, `ev_owner_lasnamae`, `prosumer_pirita` |
| GET | `/scenarios/{id}/capacity-gap` | the capacity-gap KPI for a scenario with **no run required at all** — builds a fresh `ScenarioContext` and returns instantly, the number a pitch slide should hit instead of waiting on a multi-minute MILP run |
| GET | `/alerts` | `?segment=&since=` → `[AlertResponse]`, newest first — every alert `POST /alerts` has logged so far (see "Citizen PWA endpoints" below) |
| POST | `/citizen/checkins` | `{persona?, profile_id?, cell_id, kind: ok\|need_help\|outage\|volunteer_ev, note?, hub_id?, car_kwh?}` → logged `CheckinResponse`. 404 for an unknown `cell_id` |
| GET | `/runs/{id}/welfare` | `{run_id, counts_by_cell, need_help, volunteer_evs}` — aggregates every stored check-in (single global demo store, not partitioned per run — see below) |
| GET | `/depots/{city}` | `?scenario_id=` → `DerInventoryResponse` filtered to `fleet_type` `bus`/`van` — the depot-operator view |
| POST | `/citizen/profiles` | citizen household profile (identity, dwelling, vehicle/V2G consent) → stored `CitizenProfileResponse`. 404 for an unknown `cell_id` |
| GET | `/citizen/profiles/{id}` | fetch a stored citizen profile — 404 for an unknown id |
| WS | `/runs/{id}/stream` | tick playback, see below |

Every POST endpoint is rate-limited: 20 requests / 10s per client IP (`lumen_sim/api/rate_limit.py`,
in-memory, single-process — matching the brief's "simple in-memory" scope).

## DER inventory (`GET /cities/{id}/ders`, `lumen_sim/api/der_inventory.py`)

The Tallinn twin's DER fleet, flattened for a console/pitch view — run-invariant: it is built
fresh from a scenario id's static fleet (`api.registry.build_context` → `scenarios.assets.DerFleet`),
not from any particular run's live state, so the same `scenario_id` always returns the same
inventory whether or not a run for it exists.

The fleet depends on the scenario: `scenarios.assets.build_der_fleet(city, coldest_temp_c)` sizes
hospital/resilience-centre gensets and T0-D backup batteries off `coldest_temp_c` (that scenario's
coldest weather-series hour), so a different `scenario_id` can return different genset/battery kW.
The private/city EV fleet does not vary by scenario (`build_private_ev_clusters` /
`build_city_fleet_clusters` take only the city). `?scenario_id=` defaults to `tallinn_coldsnap` —
the cold-snap preset, the same fleet the Tallinn twin's runs use by default.

Response shape:

```json
{
  "city_id": "tallinn",
  "scenario_id": "tallinn_coldsnap",
  "ders": [
    {
      "asset_id": "ev-bus-depot", "cell_id": "...", "kind": "ev_cluster", "fleet_type": "bus",
      "n_vehicles": 60, "capacity_kwh": 21000.0, "v2g_share": 1.0, "v2g_pool_kwh": 21000.0,
      "charger_kw": 150.0, "power_kw": 9000.0, "fuel_hours": null, "site_id": null
    },
    {
      "asset_id": "backup-synthetic-siren-0", "cell_id": "...", "kind": "battery",
      "fleet_type": null, "n_vehicles": null, "capacity_kwh": 12.0, "v2g_share": null,
      "v2g_pool_kwh": null, "charger_kw": null, "power_kw": 2.0, "fuel_hours": null,
      "site_id": "synthetic-siren-0"
    },
    {
      "asset_id": "genset-...", "cell_id": "...", "kind": "genset", "fleet_type": null,
      "n_vehicles": null, "capacity_kwh": null, "v2g_share": null, "v2g_pool_kwh": null,
      "charger_kw": null, "power_kw": 480.0, "fuel_hours": 48.0, "site_id": "..."
    }
  ],
  "summary": {
    "by_fleet_type": [
      {"fleet_type": "bus", "n_vehicles": 60, "capacity_kwh": 21000.0, "power_kw": 9000.0},
      {"fleet_type": "private", "n_vehicles": "...", "capacity_kwh": "...", "power_kw": "..."},
      {"fleet_type": "taxi", "n_vehicles": 300, "capacity_kwh": "...", "power_kw": "..."},
      {"fleet_type": "van", "n_vehicles": 40, "capacity_kwh": "...", "power_kw": "..."}
    ],
    "battery_capacity_kwh": "...", "battery_power_kw": "...",
    "genset_power_kw": "...", "genset_count": "...",
    "pv_capacity_kwp": 0.0
  }
}
```

`power_kw` is each asset's rated discharge/output (`p_discharge_kw_total` for an EV cluster,
`p_discharge_kw` for a battery, `kw` for a genset); `charger_kw` is only populated for `ev_cluster`
rows (per-vehicle charger rating, `p_charge_kw_total / n_vehicles`). `site_id` is the host site id
for gensets and T0-D backup batteries (`DerFleet.host_site_ids`, `synth_fleet`'s `genset-<site id>`
/ `backup-<site id>` naming convention) and always `null` for EV clusters — private clusters are
V2H-hosted by their cell's residential load, city-fleet clusters by a depot, neither a discrete
`Site`.

**No PV DER kind exists in the engine today.** `data.synth_fleet.build_pv_and_batteries` is a
documented S8 placeholder that always returns `()`, and `scenarios.assets.DerFleet` has no `pv`
field. `ders` therefore never has a `kind == "pv"` row and `summary.pv_capacity_kwp` is always
`0.0` — exposed as a stable `0.0` today rather than omitted, so a console built against this shape
doesn't need a second migration once PV synthesis lands.

## Run registry limits (`lumen_sim/api/runs.py`)

Four demo-scope limits keep a single process from being overwhelmed:

1. **Concurrency cap.** At most `MAX_CONCURRENT_RUNS` runs actually execute (build a `Stepper`,
   possibly solve a MILP) at once, enforced with a `threading.Semaphore(MAX_CONCURRENT_RUNS)`.
   Default `2`, configurable via the `LUMEN_MAX_CONCURRENT_RUNS` env var (read once at import
   time). `POST /runs` still returns immediately regardless — only the run's own background thread
   waits on the semaphore before doing real work. A run created while every slot is taken starts
   life as `status: "pending"` and flips to `"running"` once it acquires a slot.
2. **In-memory run cap.** At most `MAX_RUNS = 20` runs are kept in memory. Creating a 21st evicts
   the least-recently-created run that is already `"completed"` or `"failed"` — a `"pending"` or
   `"running"` run is never evicted. If every run currently in the registry is still live, the
   registry is allowed to briefly exceed `MAX_RUNS` rather than drop in-flight work.
3. **Explicit deletion.** `DELETE /runs/{id}` removes a run from memory on request (204 on success,
   404 for an unknown id), regardless of its status, and immediately releases its concurrency slot
   (see "Concurrency-slot release" below) rather than waiting for its background thread to notice.
4. **TTL reaper.** `RunManager.reap_stale()` — invoked opportunistically on every `POST /runs`, not
   off a background timer thread (this module still has no scheduler/persistence, by design) —
   drops any `"completed"`/`"failed"` run whose `last_accessed_at` (bumped on every `GET` that
   touches the run, e.g. `/runs/{id}`, `/runs/{id}/ticks/{t}`) is older than `RUN_TTL_MIN` minutes.
   Default `30`, configurable via the `LUMEN_RUN_TTL_MIN` env var. A `"pending"` run stale by the
   same clock is cancelled rather than left queued forever (see below); `"running"` runs are never
   touched — there is no safe way to interrupt a `Stepper` mid-solve from another thread.

### Concurrency-slot release

A `"pending"` run's background thread blocks on `semaphore.acquire(timeout=0.5s)` in a loop rather
than a plain blocking `acquire()`, so it can notice cancellation (`Run.cancel_event`, set by
`delete()` or `reap_stale()`) between polls instead of waiting on a slot forever. Releasing a
run's slot (`RunManager._release_slot`) is idempotent — guarded by `Run.slot_acquired` /
`slot_released` under the manager's lock — so it is safe for both the run's own `_execute` (in its
`finally` block, the normal path) and an external `delete()`/`reap_stale()` call (tearing a
`"running"` or still-queued `"pending"` run down early) to call it without a double-release.

### S7 ML-forecast opt-in (`LUMEN_ML_FORECAST`)

`POST /runs` with `controller_name: "lumen_milp"` normally dispatches with `MilpController.
use_ml_forecast` at its default of `False` (docs/ML.md) — the demand-growth and PV forecast hooks
are inert, and every quoted KPI in this repo is reproducible whether or not `sim/models/` exists.
Setting the **process** env var `LUMEN_ML_FORECAST=1` (also accepts `true`/`yes`/`on`,
case-insensitive; anything else, including unset, is off) makes `RunManager._execute`
(`lumen_sim/api/runs.py`) flip `use_ml_forecast=True` on that run's `MilpController` right after
it's built — every `lumen_milp` run started while the flag is set shows the ML demand/PV forecast
live; runs for any other `controller_name` are unaffected regardless (the flag only ever touches a
`MilpController` instance, checked via `registry.is_milp`). Read at call time, not at process
import time, so flipping it between runs (e.g. in a demo) takes effect on the very next `POST /runs`
without a restart.

## OpenAPI operation IDs

Every REST route declares an explicit, short `operation_id` (e.g. `create_run`, `get_run_tick`,
`delete_run`) so `openapi-typescript`'s generated TS client gets stable, readable function names
instead of FastAPI's auto-generated ones. WebSocket routes (`/runs/{id}/stream`) are exempt:
`APIRouter.websocket()` has no `operation_id` parameter and WebSocket endpoints are not part of the
OpenAPI schema in the first place.

## KPI JSON shape (`GET /runs/{id}` and each `/compare/{id}` result)

Built by `lumen_sim.kpi.compute_kpis`, on top of `ScenarioResult.to_dict()` (not re-derived):

- `survival_hours_by_tier` / `strict_survival_hours_by_tier` — **both** the material-shortfall and
  any-shortfall survival clocks per tier, per the S4 addendum.
- `essential_served_kwh_by_tier`, `essential_shed_kwh_by_tier`, `comfort_served_kwh_by_tier`, `comfort_shed_kwh_by_tier`
- `ev_discharged_kwh_by_fleet_type`, `battery_discharged_kwh`, `genset_fuel_kwh_used`
- `import_cap_shed_kwh`, `ticks_import_cap_enforced`, `max_island_cell_count`, `ticks_with_active_pooling`
- `people_hours_sheltered`, `resilience_score_by_district` (0-100 per district id)
- `ev_owner_earnings_eur`, `cost_eur` (fuel + value-of-lost-load vs a diesel-only cost baseline), `co2_avoided_kg`
- `diesel_burned_kwh`, `diesel_co2_kg` — see "Net vs gross CO2" below
- `capacity_gap`: `{worst_hour, demand_kw, gensets_kw, v2g_kw, backup_packs_kw, gap_kw, levers}` —
  the docs/MODEL.md §10a pitch number, computed fresh per scenario/fleet (not hardcoded). Also
  available standalone, without running a full simulation, via `GET /runs/{id}/capacity-gap` and
  `GET /scenarios/{id}/capacity-gap` (see the endpoint table above). `levers` is the §10a lever
  breakdown (`[{label, added_kw, closes_gap_alone}]`) when it's been worked out for this scenario
  (`tallinn_coldsnap` today — see "Known limitations"), `null` otherwise.

### Net vs gross CO2: `co2_avoided_kg` vs `diesel_co2_kg`

`co2_avoided_kg` is a **net** figure: V2G/battery energy displacing grid draw, minus the emissions
from the gensets' own diesel burn. In a diesel-heavy scenario this net number can look flattering
even when a lot of diesel was actually burned, because the displacement credit outweighs it in the
subtraction. `diesel_co2_kg` (`diesel_burned_kwh(result) * DIESEL_EMISSION_KG_PER_KWH`) is the
**gross**, diesel-only emissions figure — no netting against anything. Report both together so a
pitch can't show only the flattering net number while hiding how much diesel was actually burned.

## `TickRecord` (per-tick, `GET /runs/{id}/ticks/{t}` and the WebSocket stream)

Extends the S3 shape (`engine/records.py`) with:

- `risk` — populated for every one of the 8 case-library presets, not just as a schema stub:
  `scenarios/risk_timeline.py`'s `risk_signals_by_tick(scenario_id, scenario, n_ticks)` declares a
  per-scenario set of `PrecursorSignal`s (cold-snap severity ramps, cyber-recon indicators,
  cable-aging trend, import-cap pressure, etc.) that `Stepper` steps through its
  `RiskStateMachine` every tick. Shape: `{"state": <ordinal 0-5, see
  lumen_sim.risk.state_machine.RiskState>, "degraded_mode": 0.0|1.0, "signal:<id>": <severity
  ordinal 0-4>, ...}`. `{}` only for a preset with no `PRECURSOR_SPECS` entry (there are none among
  the 8 today — every preset has at least one signal family).
- `islanding_mode` — `"site_local"` (baseline controllers) or `"coordinated"` (`MilpController`
  only), taken directly from that tick's `Actions.islanding_mode`. This is "the central modelling
  assumption" the S4 addendum asked to make visible per-tick rather than only at the run level.
- `activated_shelter_ids` — the shelter site ids `Stepper`'s risk-driven policy switched on for
  this tick (see "Dynamic shelter activation" below); `[]` when risk state is `normal` or a
  scenario has no shelters.
- `grid_import_kw` — sum of every dispatched cell's `grid_kw` this tick (`engine.dispatch.
  CellDispatchResult.grid_kw`, computed from the same `results` dict the `cells` rows come from).
  `0.0` whenever the grid is down for every cell the Stepper dispatched this tick (a de-energised
  cell's `grid_kw` is always `0.0` by `allocate_cell`'s construction).
- `pv_kw` — total PV output this tick. **Always `0.0` today**: no PV asset kind is wired into the
  engine anywhere (`data.synth_fleet.build_pv_and_batteries` is a documented S8 placeholder that
  always returns `()`, `domain.PV` is never added to a `DerFleet`, and `Stepper` has no PV field to
  derive production from). The field is present now, always `0.0`, so the wire shape doesn't need
  a second migration once PV synthesis lands.

Also present per addendum: `islands` (dark vs transit cells), `planned_vs_applied` (MILP plan vs
Stepper-applied intent, per asset).

### `IslandRecord` additions (per island, coordinated-dispatch ticks only)

**S6: one row per district, not per feeder-graph component.** A raw `tick_dispatch`-computed
dispatch island can span every district once enough of the city is dark at once (the Tallinn twin's
432 feeder edges already form one 116-cell component with no hazard applied at all — 110 of them
cross district boundaries). `engine.islands.report_islands_by_district` splits each one into one row
per district it touches before this shape is built, so `islands` means "a district's cells behind
one grid-forming anchor", matching each district's own MV ring (see docs/MODEL.md powerflow) — not
"one connected component of the feeder graph". A single-district island (the common case once a
hazard is localised) is unaffected. See docs/ENGINE.md's "Island reporting" section for the full
rule and the finding that prompted it; `allocate_island`'s served/shed kW per cell and every KPI
derived from it are unchanged, only how rows are grouped and counted.

Each entry in `islands` (empty on a site-local tick — see `TickDispatch.islands`'s docstring) now
also carries:

- `anchor_cell_id` / `anchor_district_id` / `anchor_asset_id` / `grid_forming_kw` — whatever actually
  forms the island this tick (`tick_dispatch.island_has_grid_former`'s same two cases, mirrored in
  `engine/records.py`'s `_island_rows`):
  - A live transit cell ties the island back to the grid: `anchor_cell_id` is that transit cell
    (lexicographically smallest, for determinism), `anchor_asset_id` is `null` (no single DER asset
    forms a transit-backed island) and `grid_forming_kw` is `0.0`. That transit cell — and so
    `anchor_district_id` — can sit in a **different district** than this row's own dark cells: a
    district slice with no transit cell of its own can still be tied to the live grid through a
    neighbouring district's transit cell, since the min-cost flow that served it saw the whole
    undivided feeder-graph component, not this district's slice of it (S6 fix #12; see docs/ENGINE.md).
  - Otherwise the island's highest-offered genset/storage source (`engine.der_sources.DerSource`,
    `offered_kw > 0`) inside its dark cells forms it: `anchor_cell_id`/`anchor_asset_id` are that
    asset's cell/id, `grid_forming_kw` its offered kW this tick, `anchor_district_id` this row's own
    district.
  - An unformed island (no transit tie, no committed grid-forming source) still gets a location:
    `anchor_cell_id` falls back to its lexicographically smallest dark cell, `anchor_asset_id`
    stays `null`, `grid_forming_kw` is `0.0`, `anchor_district_id` this row's own district.
  `anchor_district_id` is simply the district containing whichever cell `anchor_cell_id` names.
- `served_essential_kw` / `essential_demand_kw` — essential kW served/demanded summed across the
  island's dark cells only (a transit cell's own demand is grid-served separately and is not part
  of the island's dispatch — see `tick_dispatch._coordinated`).

## Cyber-degraded mode (`cyber_scada` preset)

`risk.degraded_mode` isn't just a reported number — for `cyber_scada` specifically it changes what
actually runs. `api/runs.py`'s `wrap_for_risk()` wraps the requested controller in a
`CyberDegradedController`: each tick it checks `lumen_sim.risk.state_machine.degraded_mode(signals)`
(true once the cyber-family precursor reaches `WARNING`) and switches from the requested
controller's own decisions to a `DegradedController`-wrapped baseline that freezes/replays
last-known commands for the SCADA-lost cells — modelling an operator losing remote control of the
affected feeder mid-run, not just a KPI penalty applied after the fact. `library.py`'s
`CYBER_SCADA_LEAD_H = 2` gives the precursor a 2-hour ramp before the trigger tick, so
`risk.degraded_mode == 0.0` for the first 8 ticks and flips to `1.0` at and after the attack. Every
other preset's `wrap_for_risk()` call is a no-op — this per-tick controller substitution is
`cyber_scada`-specific, not a general risk-engine feature.

**The `security_cyber_indicator` precursor driving all of the above is the S7 anomaly detector's
live score when `sim/models/cyber_iforest.pkl` is present** (docs/ML.md, fix round 2) — `api/runs.
py`'s `_risk_signals_for()` builds a deterministic synthetic telemetry ramp for `cyber_scada` (
nominal → a "SCADA compromised" feature vector, linearly over the same 2-hour lead window) and runs
it through `risk.signals.inject_cyber_signals`/`ml.anomaly.score()` before the `Stepper` ever sees
it, so `GET /runs/{id}/ticks/{t}`'s `risk["signal:security_cyber_indicator"]` reflects a real
trained-model output, not a hand-authored curve. Without the artifact, `_risk_signals_for()` returns
the original scripted `ramp_precursor` value unchanged (graceful no-op) — `risk.degraded_mode`'s
timing above (flips at tick 8) is honest for both cases either way, since both curves were tuned to
cross the same thresholds at the same tick.

## Dynamic shelter activation (M4)

`Stepper._dynamic_shelter_activation` turns on a scenario's designated shelter sites once the risk
state crosses `readiness` (ordinal 3) or worse, rather than having them on for the whole run or
requiring a manual override — modelling a readiness action a district actually takes ahead of the
hazard (open the cold-weather shelter, staff it, point people there) instead of it being available
from tick zero. Once active for a district, a shelter stays active for the rest of the run (no
flapping back off on a transient state dip). `demand_by_cell` folds each active shelter's expected
occupant load into that cell's demand for `people_hours_sheltered` and `resilience_score_by_district`
to reflect actual, not hypothetical, occupancy.

## WebSocket playback protocol (`/runs/{id}/stream`)

Server sends one JSON `TickRecord` per delivered tick, in order, at `0.25s / speed` intervals
(`speed` default `1.0`). Client control messages, sent any time as JSON text frames:

```json
{"action": "play"}
{"action": "pause"}
{"action": "seek", "tick": 42}
{"action": "speed", "value": 4.0}
```

The server sends `{"event": "end", "status": "completed"|"failed"}` once every tick a finished run
produced has been delivered, then the connection is left open for the client to close.

## Snapshots vs live

`lumen_sim.data.elering.fetch()` and `lumen_sim.data.weather.fetch()` load the committed snapshot
under `sim/data/live/` by default — no network call, safe for tests and offline demo. Passing
`?live=true` on `/weather/{city}` or `/grid/live` (or calling `fetch(..., live=True)` directly)
refetches from the real Elering/Open-Meteo APIs and **overwrites** the committed snapshot file.
`sim/tests/` never sets `live=True` — every client test parses a recorded fixture.

## Known limitations (S4 scope)

- **Operator actions/overrides don't re-simulate.** `POST /runs/{id}/actions` and the cell
  shed/restore endpoints log an audit-trail decision but a run's ticks are computed once, in full,
  when `POST /runs` is called. Feeding an approved action or override back into a live,
  re-solving run needs an interactive per-tick stepping mode (the `Stepper` currently only exposes
  a batch `run(controller, n_ticks, on_tick=...)`) — future work, flagged rather than faked.
- **`POST /alerts` does not deliver anything.** No PWA push/SMS/cell-broadcast/radio integration
  exists yet; the endpoint validates and logs, matching the brief's scope for this session.
- **The capacity-gap lever breakdown** (`levers`: bus depot, private V2G 30%, water-works gensets —
  docs/MODEL.md §10a, `lumen_sim.kpi.capacity_gap.LEVER_BREAKDOWNS`) is static reference data keyed
  by scenario id, present only for `tallinn_coldsnap` today (`null` for every other scenario,
  including `lviv_strike`, which has a worked base number but no lever table) — exposed "where
  known" rather than fabricated. The base `capacity_gap` numbers (`worst_hour`, `demand_kw`,
  `gensets_kw`, `v2g_kw`, `backup_packs_kw`, `gap_kw`) *are* computed fresh for whatever
  scenario/fleet a run uses.
- **The pandapower powerflow network** (`lumen_sim.powerflow`) is a synthetic MV/LV feeder built
  from cell centroids and district membership, not the engine's real `FeederEdge` graph — it
  sanity-checks whether a tick's already-decided served kW/DER injections are physically
  plausible (voltage/thermal limits), not the engine's routing itself (see
  `lumen_sim/powerflow/network.py`'s module docstring).

## Powerflow sizing and convergence (H1)

Every district's MV ring and each cell's LV transformer are sized off that district/cell's actual
peak served load (`estimate_cell_peak_kw`, evaluated at `REFERENCE_PEAK_TEMP_C = -25.0` on
`REFERENCE_PEAK_TIME`), not a fixed nameplate size — a naive fixed 0.4 MVA trafo / 0.315 kA MV
cable badly undersizes the ~19-43 MW some `lviv_strike`/cold-snap cells actually serve. Scaling is
done by **integer parallel element count** (`_trafo_parallel_count`, `_mv_parallel_count`, both
`math.ceil`-rounded) via pandapower's `parallel=N` on `create_transformer_from_parameters` /
`create_line_from_parameters` — never by continuously rescaling one element's own impedance, which
drives per-unit impedance toward zero at extreme scale ratios and leaves Newton-Raphson
ill-conditioned (confirmed via `pandapower.diagnostic()`'s `impedance_values_close_to_zero`).
Cells whose peak exceeds `MV_DIRECT_CONNECT_KW = 1000.0` skip the LV step-down entirely and
connect straight to the MV bus, matching how an unusually large real load (a hospital, a water
plant) is actually fed. `MV_KV` is `20.0` (not the more common `10.0`) specifically so that
transporting the same power draws half the current and produces a quarter of the percentage
voltage drop — needed to clear the <0.9 p.u. threshold at the tail of long radial MV chains during
cold-snap peak demand. Verified result: all 8 case-library presets, both `MilpController` and a
baseline controller, converge with an empty violation list on a fully-energised tick (min p.u.
0.94-1.04, max loading 17-60%, both comfortably inside the <0.9/>1.1 p.u. and <80%-loading design
targets) — see `sim/tests/test_powerflow_presets.py`.

## Thread safety (H3)

`PowerflowCache.get_or_compute` (`lumen_sim/powerflow/validate.py`) wraps its
check-cache/compute/store sequence in a single `threading.Lock`, so two FastAPI threadpool workers
hitting `GET /runs/{id}/powerflow/{t}` for the same `(run_id, t)` at once can't both miss the cache
and run pandapower's (not thread-safe) solver concurrently on the same shared `PowerNetwork`. The
lock is deliberately global rather than per-key — simple and correct is preferred over per-key
striping at this scale (a handful of concurrent demo requests, not a production multi-tenant load).
See `sim/tests/test_api_powerflow_concurrency.py` for a real concurrent-request regression test.
- **Consumer personas are synthetic**, grounded in the real Tallinn twin (cell/group assignment)
  and real live feeds (spot price, irradiance) but there is no per-household smart-meter data in
  this project — see `lumen_sim/api/personas.py`'s module docstring for exactly which parts are
  real vs illustrative.

## Citizen PWA endpoints (S7)

`lumen_sim/api/routes_citizen.py`: the alert feed the PWA polls, welfare check-ins, a bus/van depot
inventory view, and citizen household profiles. Every store here is a plain in-memory,
single-process, demo-scoped list/dict — lost on API restart, the same tradeoff `api/runs.py`'s
`RunManager` already documents for this hackathon session's scope.

### Alerts feed: `GET /alerts`

`POST /alerts` (`routes_misc.create_alert`) validates and logs a targeted alert but historically
returned it without persisting it anywhere the PWA could poll. `routes_citizen.log_alert` is now
called right before that endpoint returns, appending to a module-level `_ALERT_LOG`; `GET /alerts`
serves that log, newest first, optionally filtered by an exact `segment` match and/or
`created_at >= since`. `routes_misc.py` imports `routes_citizen` for this one call — a safe
one-way edge, since `routes_citizen.py` never imports `routes_misc`.

### Welfare check-ins: `POST /citizen/checkins`, `GET /runs/{id}/welfare`

`POST /citizen/checkins` accepts `{persona?, profile_id?, cell_id, kind, note?, hub_id?, car_kwh?}`
where `kind` is one of `ok` / `need_help` / `outage` / `volunteer_ev`. `cell_id` is validated
against the Tallinn twin's cells (404 if unknown, same 404 convention as every other cell-scoped
route). Each check-in is stamped with a fresh id and `created_at` and appended to a module-level
list — rate-limited like every other POST.

`GET /runs/{id}/welfare` aggregates every stored check-in into `counts_by_cell` (one row per cell
with at least one check-in, tallying `ok`/`need_help`/`outage`/`volunteer_ev`) plus `need_help` and
`volunteer_evs` worklists, both newest first. **Honest simplification:** check-ins are a single
global in-memory demo store, not partitioned per run. `run_id` is validated to exist (reusing the
live `RunManager` `POST /runs` and `GET /runs/{id}` already share) purely so this endpoint's shape
matches every other `/runs/{id}/...` route — but two concurrent runs would share one welfare
picture. Acceptable for a single-demo-run hackathon session; a real deployment would key check-ins
by run or city rather than pooling them globally.

### Depot inventory: `GET /depots/{city}`

`?scenario_id=` (default `tallinn_coldsnap`, same default as `GET /cities/{id}/ders`) → the same
`der_inventory.build_der_inventory` result as `GET /cities/{id}/ders`, filtered to
`fleet_type in {bus, van}` — the depot-operator's view of the twin's city-fleet EV clusters.
Cluster-level, not individual vehicles, like every other DER row (`domain/ders.py`'s EVCluster
docstring: "the MILP dispatches clusters, not individual vehicles"). The filtered summary's
`battery_capacity_kwh`/`battery_power_kw`/`genset_power_kw`/`genset_count` are always `0.0`/`0` —
no battery or genset asset is ever a bus/van fleet member — zeroed rather than omitted, matching
`DerInventorySummary`'s "always present" convention (see the DER inventory section above).

### Citizen profiles: `POST /citizen/profiles`, `GET /citizen/profiles/{id}`

A citizen's PWA household profile: identity/location (`name`, `address`, `cell_id`, `district_id`,
`outage_group`, `language`), dwelling (`household_size`, `medical_dependency`, `home_type`,
`heating`, PV/battery ownership), and an optional vehicle profile plus V2G consent
(`participation`, `reserve_soc_pct` clamped to `[10, 80]`, `opt_in`, `notification`). `cell_id` is
validated against the Tallinn twin the same way check-ins are (404 if unknown). Stored in-memory
keyed by a fresh id, `created_at == updated_at` on creation — **this is a demo-scoped store, not a
real customer registry**: it has no relation to the synthetic `consumers/{persona}` personas
(`api/personas.py`), and every profile is lost on API restart, same as the checkin/alert stores
above.

### S7 addition to `GET /consumers/{persona}`: `cell_id`, `district_id`

The response now also carries `cell_id` and `district_id` (previously only `outage_group`, the
cell's group id, was exposed) so the resident-app onboarding flow's "load this profile" path
(pre-filled demo personas, docs/briefs/S7-lumen-web.md addendum item 10) can build a full
`CitizenProfile` — location fields included — from one persona fetch instead of also needing
`GET /cities/{id}` client-side to reverse a group id back into a cell.
