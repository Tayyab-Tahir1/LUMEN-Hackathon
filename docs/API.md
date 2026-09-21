# Lumen API (S4)

`make api` runs `uvicorn lumen_sim.api.app:app --reload --port 8000` from `sim/`. OpenAPI schema
at `GET /openapi.json`, interactive docs at `GET /docs` (the web app generates TS types from the
OpenAPI schema in S5). All request/response bodies are pydantic-validated.

## Endpoint table

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | liveness check |
| GET | `/cities` | `[{id, name}]` — every committed city pack (`sim/data/*/city.json`, discovered fresh each call, not a hardcoded list): `tallinn`, `helsinki`, `valencia` today |
| GET | `/cities/{id}` | full twin: districts, cells, sites, edges (the domain `City` model) |
| GET | `/cities/{id}/ders` | `{city_id, scenario_id, ders: [...], summary: {...}}` — DER inventory for the twin, run-invariant (see "DER inventory" below) |
| GET | `/cities/{id}/grid-live` | `{city_id, tso, grid_live, note}` — `grid_live` is a real Elering snapshot for `tallinn`, `null` with an explanatory `note` for every other city (no Fingrid/REE client integrated yet). `/grid/live` below is unchanged, Estonia-only, no `city_id`. |
| GET | `/scenarios` | `?city_id=` (default `"tallinn"`). S2/S3 presets + S4 historical case library, with narrative fields. `title` (S8 pilot fix round 1 Phase B) is a city-neutral display name for a scenario picker -- unlike `id`/`event_name`, it never names a specific city, since the same scenario runs unchanged on any committed pack; city-parameterised (e.g. Helsinki's own design cold) where `applicable` requires it. `applicable`/`reason` (S8 pilot round 3, "Scenario applicability per city" below) say whether this preset fits `city_id`'s real climate/energy-system, and why not. |
| POST | `/runs` | `{scenario_id, controller_name, max_ticks?, city_id?, baseline?, force?}` → `{run_id, status, n_ticks, city_id}`. `city_id` defaults to `"tallinn"`; `baseline: true` skips that city's bring-your-data overlay (`sim/data/<city>/overlay/`) and runs the untouched OSM pack — default `false` applies it. Runs the `Stepper` in a background thread; `max_ticks` caps the run short of the scenario's full horizon (demo/smoke use — omit for the full horizon). Returns immediately even at the concurrency cap (see "Run registry limits" below) — the run starts life as `status: "pending"`. 404 for an unknown `city_id`. **422** if `scenario_id` is not applicable to `city_id` (see "Scenario applicability per city" below) unless `force: true`. |
| GET | `/runs/{id}` | `{status, ticks_completed, error?, kpis?, city_id, overlay_summary}` — `kpis` is populated once `status == "completed"`; `overlay_summary` is `{critical_sites, gensets, chargers, outage_groups}` row counts this city's overlay had when the run was created (`null` if empty) |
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
| GET | `/weather/{city}` | Open-Meteo grid snapshot (`?live=true` refetches and overwrites the committed snapshot) — one committed offline snapshot per city (`sim/data/live/weather_snapshot[_<city>].json`) |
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
| POST | `/replays` | `{preset_id}` → `{replay_id, status}`. Starts (or reuses, if cached/in-flight) a background replay compute — never blocks; see "Replays" below |
| GET | `/replays` | `[{preset_id, event_name, cached}]` — which of the 8 case-library presets already have a replay computed/cached, without triggering a compute |
| GET | `/replays/{id}` | the full replay once `completed`: narrative, both controllers' KPIs + compact per-tick series, and the deltas. **Never solves** — 404 unknown preset or nothing computed yet, 202 `{status, progress}` while in flight, 500 on failure — see "Replays" below |
| GET | `/runs/{id}/hubs` | `?t=` (defaults to the run's latest computed tick) — resilience-hub mobile-EV assignment at that tick, see "Mobile hub assignment" below |
| GET | `/runs/{id}/schedule` | `?group=<group_id>` (required) — the rotating-outage schedule's real on/off blocks for that group over the run's computed ticks, see "Rotation timetable" below |
| GET | `/cells/{cell_id}/group` | `{cell_id, group_id, district_id}` — static twin data, no run needed. 404 for an unknown cell |
| GET | `/live/status` | `{elering: {...}, weather: {...}}` per-feed last-fetch/age/ok/live_mode — see "Live toggle" below |
| POST | `/live/refresh` | refetches Elering + Open-Meteo live, rate-limited, falls back to the snapshot with `stale: true` on failure — see "Live toggle" below |
| GET | `/citizen/profiles/{id}/everyday` | the same enriched everyday-mode shape as `GET /consumers/{persona}`, grounded in a stored citizen profile instead of a canned persona — see "Everyday-mode data" below |
| GET | `/citizen/segments/vulnerable` | `{count, profile_ids, cells}` — stored profiles with `medical_dependency: true`, the resolvable audience behind the `vulnerable` alert segment |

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

## City packs and bring-your-data overlays on the run path (S8 pilot fix round 1 Phase B)

`POST /runs {city_id}` (default `"tallinn"`) builds its `ScenarioContext` on whichever committed
city pack `city_id` names (`GET /cities` lists every one discovered under `sim/data/*/city.json`).
By default the run also applies that city's bring-your-data overlay (docs/INTEGRATION.md, `sim/
data/<city>/overlay/*.json`, written by `POST /cities/{id}/imports/{kind}`): imported critical
sites are added or, if their `osm_id` matches an existing site, retier/enrich it in place; imported
chargers are added as `kind="charger"` sites; imported gensets are added to the fleet, wired to
their referenced site exactly like the OSM pipeline's own hospital/resilience-centre gensets;
imported outage-group rows override the named cells' rotation group. `baseline: true` on `POST
/runs` skips all of that and runs the untouched OSM pack — useful to compare against, or when a
city's own import turns out to need correcting. `GET /runs/{id}`'s `overlay_summary` reports the
row counts this city's overlay had at the moment the run was created, so a client can tell at a
glance whether a run used any imported data at all without re-fetching the full diff history
(`GET /cities/{id}/imports`).

## Scenario applicability per city (S8 pilot round 3, `scenarios/applicability.py`)

Not every preset makes sense for every city (Tayyab, 20 Sep: "cold snap is not true for Valencia;
the situations should be according to the city."). `GET /scenarios?city_id=` (default `"tallinn"`)
adds two fields per scenario: `applicable` (bool) and `reason` (string, `null` when `applicable` is
`true`) -- e.g. `tallinn_coldsnap` is `applicable: false` for Valencia with a reason citing its
winter design temperature. `title` is also city-parameterised where a preset has one: Helsinki's
own `-26 °C` design cold, not Tallinn's `-25 °C`. Two new preset ids exist: `heatwave` and
`dana_flood` (Valencia-anchored, `applicable: false` elsewhere); `interconnector_loss` generalises
`estlink_import_cap` (which stays Tallinn-only, its precisely-sourced instance) to any city with a
documented interconnector.

`POST /runs` with a non-applicable `(scenario_id, city_id)` pair returns **422** with the reason as
`detail`, instead of silently running it. Pass `force: true` in the request body to bypass this
deliberately (e.g. a demo illustrating what a cold snap would do to Valencia anyway). Sourcing for
every threshold and per-city profile value: docs/DATA.md "S8 pilot round 3".

## Run registry limits (`lumen_sim/api/runs.py`)

Four demo-scope limits keep a single process from being overwhelmed:

1. **Concurrency cap.** At most `MAX_CONCURRENT_RUNS` runs actually execute (build a `Stepper`,
   possibly solve a MILP) at once, enforced with a `threading.Semaphore(MAX_CONCURRENT_RUNS)`.
   Default `2`, configurable via the `LUMEN_MAX_CONCURRENT_RUNS` env var (read once at import
   time). `POST /runs` still returns immediately regardless — only the run's own background thread
   waits on the semaphore before doing real work. A run created while every slot is taken starts
   life as `status: "pending"` and flips to `"running"` once it acquires a slot. `api.replays.
   ReplayManager` (S8, "Replays" below) shares this exact semaphore instance (`RunManager.
   semaphore`) for its own background computes — a replay compute and a live run draw from one
   combined budget, so the process never runs more than `MAX_CONCURRENT_RUNS` CPU-heavy solves of
   either kind at once.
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
- `people_hours_sheltered` — shelter capacity (m² / `SHELTER_M2_PER_PERSON`) × hours a shelter was
  both **activated** (`TickRecord.activated_shelter_ids`, risk-driven dynamic activation) and its
  own (cell, tier) row fully served. Bug fix (S8): previously always `0.0` — it required `Site.
  floor_area_m2` to be set directly (the OSM pipeline never populates it; floor area is only ever
  *estimated* from `kind`, now via `data.synth_loads.estimate_floor_area_m2`) and never checked
  activation at all (an inactive shelter has zero demand, hence trivially "zero shed", and a
  cell/tier row can read "fully served" from a *different* site in the same cell/tier).
- `resilience_score_by_district` (0-100 per district id)
- `ev_owner_earnings_eur`, `cost_eur` (fuel + value-of-lost-load, both illustrative demo prices —
  **not** a literal "vs diesel-only" recomputation, see `fuel_cost_eur`/`unserved_value_eur`
  below), `co2_avoided_kg`
- `fuel_cost_eur` (S8: `genset_fuel_kwh_used * DIESEL_PRICE_EUR_PER_KWH` alone) and
  `unserved_value_eur` (S8: the VoLL-weighted unserved-load term alone, `VOLL_EUR_PER_KWH_BY_TIER`)
  — `cost_eur`'s two components, split out because VoLL (25-200x the diesel price per kWh, by
  design — it encodes priority, not a real market cost) dominates `cost_eur` in any scenario with
  material unserved essential load, which previously made a `POST /replays` delta named
  `eur_vs_diesel` read like a diesel-cost comparison when it was actually VoLL-driven. See
  "Replays" `deltas` below for how these feed the corrected pitch numbers.
- `diesel_burned_kwh`, `diesel_co2_kg` — see "Net vs gross CO2" below
- `co2_intensity_kg_per_mwh_served` (S8): gross diesel CO2 per MWh of essential load actually
  served — `0.0` if none was served. A controller that dispatches gensets harder to keep more
  essential load alive can legitimately show a *higher* absolute `diesel_co2_kg` than one that
  sheds more load and burns less fuel; this load-adjusts the comparison. See "Replays" `narrative.
  co2_caveat` below for when this matters on a pitch slide.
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

**Shape change (S8 bug fix, Opus review CRITICAL #2 — PII leak).** `GET`/`DELETE
/citizen/profiles/{id}`, `GET /citizen/profiles/{id}/everyday`, and any `POST /citizen/checkins`
carrying a `profile_id` now require an `X-Profile-Token` header matching that profile's own
`profile_token` (**403** if missing/wrong). `POST /citizen/profiles` alone returns the token, once,
as `profile_token` on the `CitizenProfileCreatedResponse` — no other endpoint (including `GET`)
ever re-serves it, so reading a profile back cannot leak the credential needed to read/delete it. A
`DELETE` on an already-gone `profile_id` stays a no-token-required 204 (idempotent — nothing left
to protect).

### S7 addition to `GET /consumers/{persona}`: `cell_id`, `district_id`

The response now also carries `cell_id` and `district_id` (previously only `outage_group`, the
cell's group id, was exposed) so the resident-app onboarding flow's "load this profile" path
(pre-filled demo personas, docs/briefs/S7-lumen-web.md addendum item 10) can build a full
`CitizenProfile` — location fields included — from one persona fetch instead of also needing
`GET /cities/{id}` client-side to reverse a group id back into a cell.

## S8 additions (`docs/briefs/S8-lumen-sim.md`)

Published early (within the brief's "hour 1" interface deadline) so `lumen-s8-web` can build
against these shapes in parallel; the endpoints below are the interface contract — implementation
follows in the same session. **This section is the authoritative shape**; if the running API
ever disagrees with it, the API is the bug.

### Replays (`POST /replays`, `GET /replays`, `GET /replays/{id}`)

For every one of the 8 `scenarios.library.PRESETS`, a replay runs that preset's documented
`current_practice_baseline` controller AND `lumen_milp` over the **same** full-horizon
city/fleet/hazard timeline (reusing `scenarios.run_compare`'s wiring via `api.registry.
build_context`/`build_controller`, plus `api.runs.wrap_for_risk` for `cyber_scada`'s degraded-mode
substitution) — i.e. exactly what `run_compare.py` already prints, packaged for the API and cached
on disk so the demo never waits on a live solve.

`replay_id` is always the preset id itself (one canonical replay per preset — nothing about a
replay varies per caller, unlike a `/runs/{id}` run).

**Only the 8 sourced case-library presets (`scenarios.library.PRESETS`) are replayable.** The S8
climate presets (`heatwave`, `dana_flood`, `interconnector_loss`, in `scenarios.library_climate`)
are not in `api.replays`' `PRESETS` at all — `POST /replays`/`GET /replays/{id}` 404 them as an
unknown preset, and they never appear in `GET /replays`' list of 8. Use `POST /runs` for those.

**`GET /replays/{id}` never solves** (fixed after the web worker's e2e suite hit a stalled shared
process: an earlier design solved synchronously on a cache miss). It only reads
`api.replays.ReplayManager`'s in-memory job table or the on-disk cache:

- `preset_id` not a known preset → **404**.
- Nothing cached and no job has been started (`POST /replays` never called this process) → **404**
  (`"replay '<id>' not computed yet -- POST /replays first"`).
- A background compute is `pending`/`running` → **202** `{"replay_id", "status": "pending"|
  "running", "progress"}` — `progress` is a coarse two-phase estimate (0.1 solving
  `current_practice_baseline`, 0.55 solving `lumen_milp`, 1.0 once completed), not a per-tick
  fraction.
- The compute `failed` → **500** with the error detail.
- `completed` → **200** with the full replay payload below (from memory if this process computed
  it, otherwise read straight from the on-disk cache — the committed cache means this is the path
  every preset hits in the demo, no `POST` required first).

`POST /replays {"preset_id": "..."}` starts a background compute — mirrors `POST /runs`'
background-thread + concurrency-semaphore pattern (`api.runs.RunManager`) exactly, and **shares
that same semaphore** (`RunManager.semaphore`), so a replay compute counts against the same
`MAX_CONCURRENT_RUNS` budget a live run does: a replay can never starve a run, or vice versa, and
the process never runs more than `MAX_CONCURRENT_RUNS` CPU-heavy solves (of either kind) at once.
Returns immediately regardless of cache state: `{"replay_id": "<preset_id>", "status": "pending"|
"running"|"completed"|"failed"}` — `"completed"` immediately on a cache hit (no thread spawned), a
job status otherwise. Idempotent per preset id — a second `POST` for a preset already computing
reuses that in-flight job rather than starting a second compute. `sim/data/replays/<preset_id>.json`
is committed and regenerated by `sim/scripts/generate_replays.py`, so the demo path is always a
cache hit and this "never blocks" contract is rarely exercised live — but a genuine cache miss
(a new preset, or a deleted cache file) now degrades to "poll `GET` until 200", never a stall.

`GET /replays` lists all 8 with a `cached` flag (disk-only check, no compute triggered, no
in-memory job-table lookup — reflects the committed cache even for a preset nobody has `POST`ed in
this process yet).

`GET /replays/{id}` response once `completed`:

```json
{
  "preset_id": "tallinn_coldsnap",
  "narrative": {
    "event_name": "Tallinn cold snap",
    "event_date": "Jan 2026 (synthetic, Texas Uri 2021 / Tallinn winter design anchor)",
    "narrative": "-25C for 72h: heating demand spikes, ...",
    "as_happened_summary": "Synthetic design-basis event, not a literal historical replay; ...",
    "current_practice_baseline": "tallinn_line_rotation",
    "demo": true,
    "limitation": null,
    "dispatch_note": null,
    "co2_caveat": null,
    "fuel_cost_caveat": null,
    "unserved_essential_value_caveat": null
  },
  "as_happened": {
    "controller_name": "tallinn_line_rotation",
    "kpis": { "...": "same shape as GET /runs/{id}'s kpis, see 'KPI JSON shape' above" },
    "series": [
      {
        "tick": 0, "timestamp": "2026-01-15T00:00:00Z",
        "essential_served_kw": 0.0, "essential_shed_kw": 0.0,
        "comfort_served_kw": 0.0, "comfort_shed_kw": 0.0,
        "grid_import_kw": 0.0, "risk_state": 0
      }
    ]
  },
  "with_lumen": { "controller_name": "lumen_milp", "kpis": "...", "series": "..." },
  "deltas": {
    "survival_hours_by_tier": { "T0D": 20.5, "T0": 0.0, "T1": 12.0, "T2": 0.0, "T3": 0.0, "T4": 0.0 },
    "unserved_kwh": 128340.0,
    "unserved_essential_kwh": 118000.0,
    "unserved_comfort_kwh": 10340.0,
    "people_hours_sheltered": 4200.0,
    "avoided_unserved_value_eur": 6417000.0,
    "unserved_essential_value_eur": 5900000.0,
    "unserved_comfort_value_eur": 517000.0,
    "unserved_comfort_value_eur_sensitivity": { "0.05": 258500.0, "0.1": 517000.0, "0.25": 1292500.0 },
    "fuel_cost_eur": -410.0,
    "ev_compensation_eur": 812.4,
    "co2_kg": -140.0,
    "dispatch_differs": true
  },
  "assumptions": {
    "voll_eur_per_kwh_by_tier": { "T0D": 50.0, "T0": 50.0, "T1": 10.0, "T2": 3.0, "T3": 1.0, "T4": 0.2 },
    "diesel_price_eur_per_kwh": 0.25,
    "crisis_tariff_eur_per_kwh": 0.30,
    "diesel_emission_kg_per_kwh": 0.70,
    "grid_carbon_intensity_kg_per_kwh": 0.50,
    "comfort_voll_fraction": 0.1,
    "comfort_voll_sensitivity_fractions": [0.05, 0.1, 0.25],
    "note": "Every figure above is an illustrative demo assumption, not a measured price or emissions factor -- VoLL in particular encodes dispatch priority, not a real market value of lost load. comfort_voll_fraction is a SEPARATE, independently-chosen assumption (not the MILP's own internal comfort_epsilon objective weight, which would be circular to reuse for pricing the MILP's own output)."
  }
}
```

(Numbers above are illustrative shapes, not a real preset's actual figures — see the corrected
table in the S8 progress log/reply for real numbers per preset.)

`series` is a **compact per-tick summary**, city totals only (essential/comfort served+shed kW
summed across every cell/tier, this tick's `grid_import_kw`, and `risk.state`'s ordinal) — enough
to redraw the survival-runway and capacity-runway charts, not the full `TickRecord` (per-cell,
per-asset detail is still `POST /runs` + `GET /runs/{id}/ticks/{t}`; a replay does not expose a
`run_id` at all). Kept deliberately small: `storm_multiday` alone is 336 ticks, and the cache file
is committed to the repo.

**`deltas` sign convention — bug fix (Lumen supervisor fable), one rule per field, no exceptions
beyond what's listed:**

- `with_lumen − as_happened` (positive = Lumen is better) for `survival_hours_by_tier` and
  `people_hours_sheltered` — both are already "improvement is positive" KPIs on their own, so no
  sign flip is needed.
- `as_happened − with_lumen` (positive = Lumen saves/avoids N) for every unserved-kwh/value field,
  `fuel_cost_eur` and `co2_kg` — each is a cost/harm figure where *less* is better, so the
  subtraction is flipped to keep "positive = good for Lumen" uniform across the whole `deltas`
  object.
- `ev_compensation_eur` is the **one exception, and it is not a delta at all**: it is
  `with_lumen.kpis.ev_owner_earnings_eur` reported as-is, because every current-practice baseline
  in this case library dispatches no V2G by design — there is no "current practice also paid EV
  owners X" figure to subtract it from.
- `dispatch_differs` is a **boolean, not a euro/kWh figure**: `true` unless every one of
  `essential_served_kwh_by_tier`/`essential_shed_kwh_by_tier`/`comfort_served_kwh_by_tier`/
  `comfort_shed_kwh_by_tier` is byte-identical between the two arms (see `cyber_scada` below).

Field by field:

- `survival_hours_by_tier`: `with_lumen.kpis.survival_hours_by_tier[tier] - as_happened...[tier]`,
  per tier (the material-shortfall clock, `docs/ENGINE.md`'s `ScenarioResult.survival_hours_by_tier`).
- `unserved_kwh` / `unserved_essential_kwh` / `unserved_comfort_kwh`: shed kWh, `as_happened -
  with_lumen`. `unserved_kwh` is the essential+comfort total; the split fields (S8, Opus review
  HIGH #4) isolate essential-tier shedding (the dispatch failure that matters most) from
  comfort-tier shedding (routinely, intentionally traded off — see `unserved_comfort_value_eur`
  below).
- `people_hours_sheltered`: `with_lumen - as_happened`. Bug fix (S8), two layers, both now real: (1)
  the KPI function itself was fixed — it used to always return `0.0` regardless of real activation,
  for two compounding reasons (a `Site.floor_area_m2` gate the OSM pipeline never populates, and no
  check against `TickRecord.activated_shelter_ids` at all; see `kpi.metrics.
  people_hours_sheltered`'s docstring). (2) **Shelter-kind matching itself was also a bug** (S8,
  Opus review HIGH #5): no OSM element in Tallinn (or Helsinki/Valencia) carries
  `emergency=shelter`/`amenity=shelter`, so a literal `kind == "shelter"` filter matched no real
  site anywhere in `replay_compute.py`/`hub_assignment.py`/`stepper.py`, making this KPI (and every
  T1 resilience hub) silently zero regardless of fix (1). Fixed with one shared constant,
  `domain.SHELTER_KINDS = frozenset({"school", "community_centre", "sports_hall"})` — the real T1
  civil-protection candidates Tallinn's data actually has (90/30/8 respectively,
  `data/tier_map.py`'s `classify_tags`) — used consistently by all three call sites. This KPI is
  now a real, non-zero number for Tallinn.
- `avoided_unserved_value_eur`: `unserved_essential_value_eur + unserved_comfort_value_eur`
  (both below) — the combined VoLL-weighted value of load Lumen kept served that current practice
  did not. **Renamed from `eur_vs_diesel`** (S8 bug report): the old combined figure bundled this
  VoLL term with `fuel_cost_eur` under a name that implied a literal "vs a diesel-only baseline"
  recomputation, when VoLL (25-200x the diesel price per kWh, by design — it encodes dispatch
  priority) dominates any scenario with material unserved essential load.
- `unserved_essential_value_eur`: `as_happened.kpis.unserved_essential_value_eur -
  with_lumen.kpis.unserved_essential_value_eur` — essential-tier shed kWh at the **full** per-tier
  VoLL (`assumptions.voll_eur_per_kwh_by_tier`), the headline unserved-value figure. **Can
  legitimately be negative** (see `unserved_essential_value_caveat` below) when Lumen makes a real
  MILP trade-off (a little essential shedding to protect a scarcer resource elsewhere).
- `unserved_comfort_value_eur` / `unserved_comfort_value_eur_sensitivity`: comfort-tier shed kWh at
  `assumptions.voll_eur_per_kwh_by_tier x comfort_voll_fraction` (default `0.10`). **Bug fix (S8,
  Opus review HIGH #4, supervisor decision):** the old combined `unserved_value_eur` priced comfort
  shedding at the same full VoLL as essential shedding, which made `valencia_blackout`'s deliberate,
  minor comfort-for-essential trade-off (Lumen sheds a little more comfort to hold materially more
  essential load) read as a net loss for Lumen. `comfort_voll_fraction` is a **separate,
  independently-chosen** KPI-reporting assumption — deliberately **not** `optim.problem.
  COMFORT_EPSILON` (the MILP's own internal objective weight), since pricing the optimiser's output
  with its own preference weight would be circular. `_sensitivity` reports the same delta at
  `comfort_voll_sensitivity_fractions` (`0.05`/`0.10`/`0.25`) so a reader can see how much the
  headline number moves under a different assumption.
- `fuel_cost_eur`: `as_happened.kpis.fuel_cost_eur - with_lumen.kpis.fuel_cost_eur` — diesel fuel
  cost alone (`genset_fuel_kwh_used * assumptions.diesel_price_eur_per_kwh`), split out of the old
  combined figure. Can legitimately be **negative** (Lumen spends more on fuel) when Lumen
  dispatches gensets harder to keep more load alive — see `co2_kg` below, the same effect shows up
  there.
- `ev_compensation_eur`: `with_lumen.kpis.ev_owner_earnings_eur` (not a delta, see above) — the
  crisis-tariff payout (`assumptions.crisis_tariff_eur_per_kwh`) Lumen's coordinated V2G makes to
  private EV owners over this replay.
- `co2_kg`: `as_happened.kpis.diesel_co2_kg - with_lumen.kpis.diesel_co2_kg` — the **gross**
  diesel-burn CO2 reduction (not the net `co2_avoided_kg`, to avoid the netting caveat documented
  above under "Net vs gross CO2" leaking into a headline delta). **Can legitimately be negative**
  (Lumen emits more gross diesel CO2 than current practice) when Lumen runs gensets longer to keep
  materially more essential load served rather than shedding it — `tallinn_coldsnap`'s real cached
  replay showed `co2_kg ≈ -1.18 kt` for exactly this reason. When this happens, `narrative.
  co2_caveat` (below) is populated with the explanation, and `as_happened.kpis.
  co2_intensity_kg_per_mwh_served` / `with_lumen.kpis.co2_intensity_kg_per_mwh_served` give the
  load-adjusted (kg CO2 per MWh of essential load actually served) comparison a pitch slide should
  show instead of the bare absolute figure.
- `dispatch_differs`: `false` for `cyber_scada` (see "Known limitation" below) — the UI should show
  `narrative.dispatch_note` instead of a row of zero deltas when this is `false`.

`assumptions` exposes every illustrative demo constant every `deltas` euro/CO2 figure is built
from (`kpi/metrics.py`'s module docstring: "not a measurement") — `voll_eur_per_kwh_by_tier`,
`diesel_price_eur_per_kwh`, `crisis_tariff_eur_per_kwh`, `diesel_emission_kg_per_kwh`,
`grid_carbon_intensity_kg_per_kwh`, `comfort_voll_fraction`, `comfort_voll_sensitivity_fractions`
— so a reader of a pitch number can see exactly what it is (and is not) computed from without
reading source.

`narrative` caveats — each `null` unless its trigger condition holds, so a UI only needs to check
for a non-null string:

- `co2_caveat`: non-null when `deltas.co2_kg < 0` (Lumen emits more gross diesel CO2) — points at
  `co2_intensity_kg_per_mwh_served` for the load-adjusted comparison.
- `fuel_cost_caveat`: non-null when `deltas.fuel_cost_eur < 0` (Lumen spends more on fuel) — same
  underlying cause as `co2_caveat` (gensets run harder to serve more load).
- `unserved_essential_value_caveat`: non-null when `deltas.unserved_essential_value_eur < 0` (Lumen
  leaves more essential value unserved) — flags that this may be a real, legitimate MILP trade-off
  (check `survival_hours_by_tier` and `unserved_comfort_value_eur` alongside it) rather than
  necessarily a regression.
- `dispatch_note`: non-null only when `deltas.dispatch_differs` is `false` — a scenario-specific
  explanation of why (currently only populated for `cyber_scada`).
- `demo` / `limitation`: `demo: false` plus a `limitation` string means this preset has a known,
  documented Lumen capability gap rather than a normal comparison — see `estlink_import_cap` below
  and `docs/ENGINE.md` "Known limitations". Also present per-preset on `GET /replays`'
  `ReplayListEntry`.
- `proxy` (S8 bug fix, Opus review MEDIUM #10): `true` only for `chp_loss`, which runs the exact
  same scenario as `tallinn_coldsnap` (no CHP asset exists in the domain model yet — `build=
  chp_loss` returns `tallinn_coldsnap(city)` unchanged, only the narrative framing differs).
  Flagged explicitly rather than left for a viewer to discover the two presets are byte-identical.
  Also present per-preset on `GET /replays`' `ReplayListEntry`. Building a real compounding CHP
  effect is future work, not done here.

Anchor numbers: `narrative.as_happened_summary` is `LibraryPreset.as_happened_summary` verbatim —
already carries the real-event numbers with their source (e.g. "BlackEnergy (2015): ~30
substations, ~230,000 people, 1-6h outages...").

**Known limitation (`cyber_scada`)**: `cyber_scada`'s as-happened run uses the same
`_risk_signals_for`/`wrap_for_risk` machinery `POST /runs` does, so both arms' `CyberDegradedController`
substitution behaves identically once the cyber precursor crosses Warning severity — both arms run
the same rule-based degraded-mode stack, so `deltas.dispatch_differs` is `false` and every KPI delta
is `0`. `narrative.dispatch_note`: "When SCADA is lost both arms run the same rule-based stack;
Lumen's value here is detection and the degraded-mode procedure, not dispatch." (Previously
documented here: a live cache-miss solved synchronously in the request thread and could stall the
process — fixed, see "never solves" above.)

**Known limitation (`estlink_import_cap`, `demo: false`)**: Lumen's DER dispatch (gensets/batteries/
V2G) only activates relative to a de-energised island (`engine.islands.compute_islands`) — it never
engages for a pure city-wide import-cap deficit where every cell stays energised. This preset
therefore shows Lumen making the same rotation-shed decisions as current practice: not because
Lumen has nothing to offer, but because grid-connected (non-islanded) DER dispatch is not yet wired
up. See `docs/ENGINE.md` "Known limitations" for the fix and a rough S9 effort estimate.

**Cache versioning (S8 bug fix, Opus review HIGH #1/#3):** each cached payload carries
`schema_version` (bumped on a payload-shape change) and an `inputs_hash` (sha256 over the preset's
identity/assumptions/a code-version string, bumped on a formula/constant change). `load_cached`
treats any mismatch, or a corrupt/unreadable file, as a cache miss (`GET` returns 404, not a 200
with stale/wrong-shape data) — writes are atomic (`.tmp` + `os.replace`) so a reader can never
observe a partially-written file either.

### Mobile hub assignment (`GET /runs/{id}/hubs`)

Resilience hubs = every T1 `domain.SHELTER_KINDS` site (`school`/`community_centre`/`sports_hall` —
bug fix, S8 Opus review HIGH #5: a literal `kind == "shelter"` matched no real site in any city's
data) plus every T0-D `resilience_centre`-kind site
(`lumen_sim.engine.hub_assignment.resilience_hubs`), each flagged `v2g_capable` by a documented
synthetic share (25%, deterministic per site id — see the module docstring once implemented) since
no real charger-installation registry exists. Volunteer vehicles are the union of (a) this run's
stored `volunteer_ev` check-ins (`POST /citizen/checkins`, real `cell_id`/`car_kwh` if given) and
(b) a small deterministic synthetic pool per residential cell (documented count/SoC distribution) —
both are candidate vehicles a hub could draw on, not the dispatchable `EVCluster` fleet the MILP
already sees. Assignment is greedy per `v2g_capable` hub: nearest unassigned candidate by haversine
distance first, skipped if its SoC can't cover the documented travel-energy cost (kWh/km) plus a
reserve floor, until the hub's charger count is full; the rest queue, nearest first.

`GET /runs/{id}/hubs?t=<tick>` (default: the run's latest computed tick) response:

```json
{
  "run_id": "...", "tick": 32,
  "hubs": [
    {
      "hub_id": "hub-<site id>", "site_id": "...", "name": "...", "cell_id": "...",
      "tier": "T1", "v2g_capable": true, "powered": false, "chargers": 4,
      "assigned": [
        {"vehicle_id": "...", "source": "checkin", "distance_km": 1.2,
         "soc_arrival_pct": 61.0, "kw_committed": 7.0, "kwh_committed": 14.0}
      ],
      "kw_committed": 7.0, "kwh_committed": 14.0,
      "queue": [{"vehicle_id": "...", "distance_km": 2.4}]
    }
  ]
}
```

`powered` is this tick's `TickRecord`'s `energised_cell_ids`/dispatch-served state for the hub's
own cell (a genuinely dark hub is exactly when mobile V2G supply matters). Assignment is
recomputed per request from the run's current check-in store and the tick given, not persisted —
"queue" is honest capacity pressure, not a promise. **MILP hook**: `lumen_sim.optim.controller.
MilpController` gains a `use_hub_volunteers: bool = False` flag (mirroring `use_ml_forecast`'s
opt-in pattern); when true, each powered-down `v2g_capable` hub's *assigned* vehicles are folded
into an extra synthetic `EVCluster` at the hub's cell (additive capacity only, wired through the
existing cluster-dispatch code path — no change to the MILP formulation itself), gated off by
default until a regression run shows it doesn't change any committed KPI.

### Transport hubs in the site registry

New OSM-derived `kind` values, matching the design boards' `GLYPHS` keys
(`docs/design/canvas/build_realmap.py`) so the console needs no remapping:

| OSM tag | `kind` | tier | notes |
|---|---|---|---|
| `aeroway=aerodrome` | `airport` | T0-D | Lennart Meri; defensive-framing anchor per docs/PLAN.md §6.9 |
| `amenity=ferry_terminal` + a `name` tag | `port` | T0-D | a real passenger terminal (Port of Tallinn A/B/D, cruise terminal, ...); evacuation/supply role |
| `amenity=ferry_terminal`, no `name` tag | `unnamed_pier` | **T2** | a minor jetty/mooring point, not a civil-infrastructure demand centre — see below |
| `railway=station` | `rail_station` | T1 | Balti jaam, Ülemiste — warm public building |
| `amenity=bus_station` | `bus` | T1 | bus terminal |
| `depot=tram` | `tram_depot` | T4 | traction load, genset pre-positioning point |

**Bug fix (S8, Opus review MEDIUM #8).** Every `amenity=ferry_terminal` element used to get full
T0-D `port` status regardless of `name` — real Tallinn OSM data tags 11 elements this way, only 5
of which carry a real `name` (`A-terminal`, `D-terminal`, `Kruiisiterminal`, `Tallinn`,
`Patareisadam`); the other 6 are unnamed minor piers/jetties, each still assigned the same
5,000 m² "one A/B/D terminal building" floor area and full T0-D essential treatment as a real
terminal. `name` presence is the demotion signal (the OSM pipeline has no way geometry, so no
floor area exists to threshold on instead — this module's docstring). An unnamed pier now falls
back to `unnamed_pier`/T2 with `synth_loads.py`'s ordinary small-site defaults (300 m²,
0.02 kW/m², 20% essential) instead of a pier-specific invented figure. Effect on Tallinn's
committed snapshot (`data/tallinn/sites.geojson`, patched from the same cached raw OSM fetch — no
live re-fetch, no other site/cell/tier changed): T0-D total essential demand at a representative
cold-snap hour drops from ~7,488 kW to ~5,030 kW (-33%); transport-kind (`airport`+`port`, now
excluding the demoted piers) share of T0-D essential demand drops from ~92.6% to ~89.0% — still the
dominant T0-D demand category (the airport alone, unchanged by this fix, is most of that), which
this fix reports honestly rather than tuning away. Airport's own 20,000 m² / 0.06 kW/m² figures are
unchanged — both already documented illustrative assumptions (Lennart Meri terminal building scale;
terminal HVAC/lighting/security, `synth_loads.py`'s own inline comments) that hold up on review.

`depot=tram` is the specific, unambiguous tag — verified live against Tallinn's real OSM data
(**not** `landuse=depot`, which does not exist there). Tallinn's two real tram depots ("Kopli
trammidepoo", "Pärnu maantee trammidepoo") also carry `landuse=industrial`, and that tag was
already in `data/osm_fetch.py`'s `POI_TAGS` before S8 — so both ways were already present in the
committed snapshot as generic `kind="industrial"` (T4) sites. `depot=trolleybus` (Paldiski mnt)
exists too and must not be misclassified as a tram depot.

These are additive to the committed Tallinn snapshot (`sim/lumen_sim/data/tier_map.py`'s
`classify_tags`, `data/osm_fetch.py`'s `POI_TAGS`) via a new incremental fetch
(`sim/scripts/add_transport_hubs.py`) that snaps new sites onto the **existing** committed
cell/district geometry — it does not re-run the full `overpass.build_snapshot` pipeline, so every
existing cell id, population figure and site id is unchanged (re-fetching everything live would
silently redraw the whole twin against today's OSM data and invalidate every documented number in
docs/PROGRESS.md). A fetched element whose OSM id already exists in the snapshot under a stale
non-transport `kind` (the two tram depots above) is **reclassified in place** — `kind`/`tier`/
`name` updated, same `cell_id`/`lat`/`lon` — rather than silently skipped
(`data.transport_hubs.merge_transport_sites`'s `reclassified` report count). No new endpoint:
these sites simply appear in `GET /cities/{id}`'s existing `sites` list and in `GET /cities/{id}/
ders`/`GET /runs/{id}/...` wherever a site's cell matters (demand profile additions in
`data/synth_loads.py`'s kind table, documented there).

### Rotation timetable (`GET /runs/{id}/schedule`, `GET /cells/{cell_id}/group`)

`GET /cells/{cell_id}/group` is static twin data (`Cell.group_id`/`district_id`, no run needed):
`{"cell_id": "...", "group_id": "3.2", "district_id": "..."}`. 404 for an unknown cell.

`GET /runs/{id}/schedule?group=<group_id>` derives the **actual** on/reduced/off history for every
cell in that group from the run's own computed per-tick served/shed kW (`TickRecord.cells`, summed
essential+comfort per cell across every tier row) — honest for every controller, including ones
that don't rotate by these hashed groups at all.

**Shape change (S8 bug fix, Opus review HIGH #6).** This used to derive state from `TickRecord.
forced_off_cell_ids` (a controller's own self-reported cut list), which was wrong two ways: (1)
`lumen_milp` never populates `forced_off_cells` at all — it sheds per cell/tier directly, so a
MILP-run schedule always read `"on"` regardless of real shedding; (2) a `tier_exempt` cell
(`lviv_groups_diesel`'s rotating-diesel baseline) can have T0/T0-D/T1 still served while T3/T4 are
cut, which the old derivation still listed as fully `"off"` — telling a resident "no power" when
they in fact still had it for anything essential. Fixed by classifying each cell directly from what
was actually served/shed: `"on"` (nothing shed), `"off"` (shed and zero served — genuinely dark),
`"reduced"` (shed but some served — the new state). Per tick, `fraction_off = |cells fully off ∩
cells_in_group| / |cells_in_group|` (unchanged meaning, now computed from real data); the group's
state is `"off"` when `fraction_off > 0.5`, else `"reduced"` when the fraction of cells in *either*
`"off"` or `"reduced"` exceeds `0.5`, else `"on"` (same majority-rule convention as before, now with
a third tier). Consecutive ticks of the same state are compressed into blocks:

```json
{
  "run_id": "...", "group_id": "3.2", "cell_ids": ["kesklinna-c11", "..."],
  "ticks_completed": 288, "horizon_ticks": 288,
  "blocks": [
    {"start_tick": 0, "start_time": "2026-01-15T00:00:00Z",
     "end_tick": 7, "end_time": "2026-01-15T01:45:00Z",
     "state": "on", "fraction_off_at_start": 0.0},
    {"start_tick": 8, "start_time": "2026-01-15T02:00:00Z",
     "end_tick": 11, "end_time": "2026-01-15T02:45:00Z",
     "state": "reduced", "fraction_off_at_start": 0.0},
    {"start_tick": 12, "start_time": "2026-01-15T03:00:00Z",
     "end_tick": 15, "end_time": "2026-01-15T03:45:00Z",
     "state": "off", "fraction_off_at_start": 1.0}
  ]
}
```

404 for an unknown `run_id` or a `group_id` with zero matching cells. Works on a partially-completed
run (`blocks` covers ticks `0..ticks_completed-1` only, same "serve what's computed so far"
convention as `GET /runs/{id}/ticks/{t}`, just without the 425).

### Live toggle (`GET /live/status`, `POST /live/refresh`)

`GET /live/status`:

```json
{
  "elering": {"last_fetch": "2026-09-20T10:00:00Z", "age_s": 42.1, "ok": true, "stale": false, "live_mode": false},
  "weather": {"last_fetch": "2026-09-20T09:58:00Z", "age_s": 162.0, "ok": true, "stale": false}
}
```

`last_fetch`/`age_s`/`ok` come from the committed snapshot's own `fetched_at` (or a live one, once
refreshed) — `ok: false` only if the snapshot file is missing/unreadable
(`EleringSnapshotError`/`WeatherSnapshotError`, or a corrupt file — `ValueError`). `live_mode` is a
process-wide in-memory flag (`lumen_sim.api.live_state`), off by default.

**Shape change (S8 bug fix, Opus review MEDIUM #9), two additions:**
- `stale: bool` on both feeds — independent of `ok`: a feed can load fine (`ok: true`) yet still be
  older than `routes_misc.LIVE_FEED_STALE_THRESHOLD_S` (6h, a documented demo threshold, not a real
  SLA), or `ok: false` (unavailable is trivially also stale).
- `POST /live/refresh {"enable": false}` turns `live_mode` back off **without refetching
  anything** — previously the only way off was a process restart. Both feeds report `{"ok": true,
  "stale": false}` in that case (nothing attempted, nothing failed, existing snapshots untouched).
  Omitted body, or `{"enable": true}`/no `enable` key, behaves exactly as before.

`POST /live/refresh` (rate-limited), the refetch path: calls `elering.fetch(live=True)` and
`weather.fetch(city, live=True)` independently — one feed's failure doesn't block the other — and
returns `{"elering": {"ok": true, "stale": false}, "weather": {"ok": false, "stale": true, "error":
"..."}, "live_mode": true}`; a failed feed leaves its snapshot untouched (the fetch functions only
write on success) and `stale: true` tells the caller the returned status still reflects the old
snapshot. The response now always carries a top-level `live_mode: bool` reflecting the flag's state
right after this call, for either path. Setting `live_mode` on (the refetch path) still requires at
least one feed to have actually refreshed successfully.

**Live fetches never touch the committed snapshot (S8 bug fix, Opus review HIGH #3).** `live=True`
writes only to `sim/data/live/runtime/<same filename>` (git-ignored) — never
`sim/data/live/<same filename>` (committed, the offline demo fallback). Reads (`live=False`, what
every replay/`GET .../live?live=false` uses) check the runtime path first, falling back to the
committed one — so a live refresh during a demo can only ever add fresher data on top, never
destroy the fallback everything else depends on.

**Risk-engine wiring**: once `live_mode` is on, `api.runs._risk_signals_for` overrides every tick's
`grid_frequency_hz` (`abs(frequency_hz - 50.0)`) and `grid_balance_mw` (`abs(balance_mw)`) signals
with the live Elering snapshot's actual numbers, held constant for the run (a single live reading,
not a time series — documented limitation, same honesty as the cyber-telemetry ramp). **Not
wired**: `import_capacity_loss_pct` has no live source in Elering's `system/with-plan` API (no
cross-border-flow field) — it stays on the scripted per-scenario ramp regardless of `live_mode`,
rather than being derived from `balance_mw` under a misleading label.

### Everyday-mode data

`ConsumerPersonaResponse` (`GET /consumers/{persona}`) gains three fields (`price_eur_per_mwh_by_hour`
already exists since S4/S7 and **is** the "NPS from the Elering snapshot" curve the brief asks
for — not renamed, to avoid a breaking change for the S5-S7 web console/PWA already built against
it):

- `carbon_g_per_kwh_by_hour: list[float]` (24 values) — illustrative grid carbon-intensity curve:
  `kpi.metrics.GRID_CARBON_INTENSITY_KG_PER_KWH * 1000` modulated by a documented day/night shape
  (no real hourly production-mix feed exists in `data/elering.py` today — see "Live toggle" above
  for what Elering's client actually exposes).
- `pv_forecast_kw: list[float] | None` (24 values, only when the persona/profile has PV) —
  `ml.forecast.pv_kw_per_kwp(start, horizon_h=24)` scaled by the persona's/profile's own kWp
  (`PV_SYSTEM_KWP = 6.0` for `prosumer_pirita`; `CitizenProfileRequest.pv_kwp` for a real profile).
- `week_on_week: {"this_week_kwh": float, "last_week_kwh": float, "delta_pct": float}` — illustrative
  (no real multi-week meter history exists): `this_week_kwh = daily_kwh * 7`, `last_week_kwh` a
  small deterministic hash-seeded variation (±15%) around it, same "documented synthetic shape"
  convention as `personas._LOAD_SHAPE`/`_PRICE_SHAPE`.

`GET /citizen/profiles/{id}/everyday` — **the profile-based path** — returns the identical shape
(`ConsumerPersonaResponse`, `persona` field holds the profile id) computed from a stored
`CitizenProfileResponse` instead of a canned `Persona`: `daily_kwh` estimated from
`household_size` (a documented per-person kWh/day assumption), `has_ev`/`has_pv` and PV kWp read
from the profile itself rather than the three fixed demo personas. 404 for an unknown profile id.

### Vulnerable segment

`CheckinResponse` (`POST /citizen/checkins`, and everywhere it's returned — `GET /runs/{id}/welfare`'s
`need_help`/`volunteer_evs` lists) gains `priority: bool`, server-computed at check-in creation: true
iff `profile_id` is given and resolves to a stored profile with `medical_dependency: true`; false
otherwise (including no `profile_id`, or an unrecognised one — check-in creation never 404s on an
unknown `profile_id` today, matching existing behaviour). Clients cannot set it directly — it is not
a `CheckinRequest` field.

`GET /citizen/segments/vulnerable` resolves the `vulnerable` alert segment's real audience: every
stored `CitizenProfileResponse` with `medical_dependency: true`. **Shape change (S8 bug fix, Opus
review CRITICAL #2 — PII leak):** this endpoint is unauthenticated by design (an operator preview),
so it no longer returns per-person `profile_ids` — that field used to let anyone harvest every
vulnerable citizen's `profile_id`, then read/delete their full PII via the (now token-gated)
`GET`/`DELETE /citizen/profiles/{id}`. Current shape: `{"count": 3, "by_cell": [{"cell_id":
"kesklinna-c11", "count": 2}, ...]}` — aggregate counts per cell only. Demo-scoped, same in-memory
`_PROFILES` store as every other citizen endpoint.

## Plant port endpoints (S8-live, `docs/LIVE.md`)

The `/plant/*` router is how the API drives a **real system** — a historical SCADA export, a live
read-only feed, or a CSMS — instead of the bundled simulator. Full design, swap procedure and
safety case: **docs/LIVE.md**. This section is the wire contract only.

### A session id *is* a run id

`POST /plant/sessions` returns a `session_id` that is also published into the ordinary run
registry, sharing the same tick list. Everything above in this document therefore works against a
live session with no change beyond which id you pass:

| Route | Works on a live session |
|---|---|
| `GET /runs/{id}` | ✅ status, `ticks_completed`, and the full KPI block once the session finishes |
| `GET /runs/{id}/ticks/{t}` | ✅ the same `TickRecord` shape documented above |
| `GET /runs/{id}/powerflow/{t}` | ✅ |
| `WS /runs/{id}/stream` | ✅ same playback protocol; ends when the session finishes |

There is nothing for a client to special-case. `GET /plant/sessions/{id}/ticks/{t}` exists only so
a caller holding a session id need not know the two are the same thing.

### Authentication — the one part of this API that is not open

`POST /plant/sessions`, `DELETE /plant/sessions/{id}` and `POST /plant/telemetry` require a static
token, presented as `X-Lumen-Plant-Token: <token>` or `Authorization: Bearer <token>`, compared
against the `LUMEN_PLANT_TOKEN` environment variable in constant time.

These three **fail closed**: with `LUMEN_PLANT_TOKEN` unset they return **503**
(`"the plant control plane is disabled: set LUMEN_PLANT_TOKEN to enable it"`), never an
unauthenticated 200. A wrong or missing token is **401**. This is a deliberate departure from the
rest of this API's open-by-design demo posture (see "Known limitations" above): this router is the
only one that can reach a real system. The read-only session routes (`/ticks`, `/shadow`,
`/quality`, `/commands`) are open like everything else, so a deployment still belongs behind the
city's own network boundary.

### Endpoints

| Method | Path | Token | Notes |
|---|---|---|---|
| `POST` | `/plant/sessions` | ✅ | Starts a live session. Returns the session/run id. |
| `GET` | `/plant/sessions` | — | All sessions, newest first. |
| `GET` | `/plant/sessions/{id}` | — | One session's status, mode, capabilities, quality counts. |
| `DELETE` | `/plant/sessions/{id}` | ✅ | Stops it, releases its threads, drops the mirrored run. 204. |
| `GET` | `/plant/sessions/{id}/ticks/{t}` | — | `TickRecord`. 425 for a tick inside the horizon that is not computed yet, 404 for a negative one — same convention as `/runs`. |
| `GET` | `/plant/sessions/{id}/shadow/{t}` | — | The counterfactual `TickRecord` (below). 404 in `closed_loop_der`. |
| `GET` | `/plant/sessions/{id}/quality` | — | Per-point freshness. |
| `GET` | `/plant/sessions/{id}/commands` | — | The audit log. `?limit=` (default 200). |
| `POST` | `/plant/telemetry` | ✅ | Batch ingestion. |
| `GET` | `/plant/adapters` | — | Which protocols are wired, which are costed but not installed. |

### `POST /plant/sessions`

```jsonc
{
  "scenario_id": "tallinn_coldsnap",          // any id from GET /scenarios
  "controller_name": "lumen_milp",            // any id from CONTROLLER_NAMES
  "plant_kind": "gateway",                    // "simulated" | "replay" | "gateway"
  "mode": "advisory",                         // "shadow" | "advisory" | "closed_loop_der"
  "point_map": "city_id: tallinn\npoints:\n  - tag: ...",  // YAML *text*, never a path
  "replay_path": null,                        // plant_kind="replay" only
  "allow_list": [],                           // DER asset ids closed_loop_der may command
  "max_ticks": 96,                            // 1..672
  "accel": 1.0                                // wall-clock acceleration; 1.0 = a 15-minute tick
}
```

Response carries `session_id`, `run_id` (identical), `plant_kind`, `plant_id`, `accepts`,
`read_only`, `mode`, `status`, `ticks_completed`, `tick_seconds`, `accel`, `degraded_cell_ids`,
`watchdog_tripped`, `directive`, `quality_counts` and `mapped_point_count`.

`point_map` is parsed as **text** and never as a filesystem path; it is capped at 256 KiB and
20 000 rows and may not use YAML aliases. `replay_path` names a file on the server confined to
`LUMEN_REPLAY_DIR` (default `sim/data/`). `400` for an unknown scenario/controller/plant kind, a
point map that names a cell or asset this city does not have (the error names *your* tag), or a
replay path outside that directory. `429` once `MAX_SESSIONS` (4) are running.

### `POST /plant/telemetry`

```jsonc
{
  "session_id": "…",     // optional when exactly one running session accepts telemetry
  "points": [{"tag": "ELV.HAAB.F01.CB.Pos", "value": 1, "ts": "2026-01-15T06:00:00Z",
              "quality": "good"}]
}
```

`ts` is ISO-8601 (naive is read as UTC) or epoch seconds. `value` is raw and unscaled — the point
map does the unit conversion. Returns `{session_id, accepted, submitted, buffer_tags}`; `accepted`
excludes tags the point map does not know, which are counted and dropped rather than stored.

At most **2 000 points per request** (422 above that), and `413` if the batch would exceed the
session's 20 000-tag ceiling. Rate-limited per client IP on its **own** budget — 600 pushes per
60 s, not the 20-per-10 s bucket the human-driven POSTs share — because a historian transmits
cyclically, several times per tick, and at demo acceleration that is a few pushes a second. `429`
above it, with a reminder to batch more points per request instead. `409` for a session
with no push path (a `simulated` plant), `404` for an unknown one, `400` for a malformed row.

### `GET /plant/sessions/{id}/quality`

```jsonc
{
  "session_id": "…", "tick": 7,
  "counts": {"good": 34, "stale": 3, "missing": 0, "substituted": 1},
  "degraded_cell_ids": ["haabersti-c0", "haabersti-c1"],
  "watchdog_tripped": false, "directive": null,
  "points": [{"target": "cell.haabersti-c0.energised", "tag": "ELV.HAAB.F01.CB.Pos",
              "quality": "stale", "source": "model", "age_s": 1840.0,
              "ts": "2026-01-15T05:29:00Z", "cell_id": "haabersti-c0", "degrading": true}]
}
```

`quality` is `good` (fresh, source-flagged good), `stale` (arrived before, now past `max_age_s`),
`missing` (never arrived) or `substituted` (fresh but the source flags it bad). All three non-good
values put their cell into degraded mode, which is what `degraded_cell_ids` lists — those cells
hold the last command that actually reached them (`engine/degraded.py`, unchanged). `source` says
where the number came from: `telemetry`, `last_good` or `model` (the twin).

`directive` is `null`, `"hold_last_safe"` or `"release_to_local_control"` — the watchdog's verdict
once telemetry stops (30 minutes, then 90).

### `GET /plant/sessions/{id}/commands`

```jsonc
{"session_id": "…", "counts": {"advisory_only": 14, "sent": 2, "rejected": 1},
 "commands": [{"tick": 3, "command_id": "t3-der-ev-private-haabersti-c0",
               "command_class": "der_setpoint", "asset_id": "ev-private-haabersti-c0",
               "status": "sent", "reason": null, "sink": "ocpp",
               "at": "2026-01-15T06:45:00Z"}]}
```

`command_class` is only ever `advisory` or `der_setpoint`. **`switching` cannot appear**: it is
excluded from the commandable set by construction and a cell-shed decision is always emitted as an
advisory work order (docs/LIVE.md §6). `status` is `advisory_only` (reached an operator, not an
asset), `sent`, `acknowledged` or `rejected`; a rejection always carries a machine-readable
`reason` such as `asset_not_in_allow_list`, `below_reserve_soc_floor`,
`watchdog_no_fresh_telemetry` or `plant_has_no_command_path_to_this_asset`. Payloads are
deliberately omitted from this response so a sink's credentials can never round-trip out of it.

### Two record streams outside closed loop

In `shadow` and `advisory`, each tick produces two `TickRecord`s of the identical documented shape:

- `/plant/sessions/{id}/ticks/{t}` — **what the plant did**. Grid state, demand and DER come from
  telemetry; the actions applied are the ones that actually left the building, which in these two
  modes is none of Lumen's.
- `/plant/sessions/{id}/shadow/{t}` — **the counterfactual**: the same measured state under
  Lumen's full decision, on its own cumulative DER ledger.

Every live record carries a `live_mode` alert (`shadow` / `advisory` / `closed_loop_der`), a
shadow record additionally carries `shadow_counterfactual`, and a stale feed adds `watchdog`, so
no reader can mistake one stream for the other. `TickRecord.risk` gains telemetry health beside
the usual precursor scores: `telemetry_points_total`, `telemetry_points_degraded`,
`telemetry_cells_degraded`, `telemetry_age_s`.

### Known limitations

Only EV clusters have a closed-loop delivery path (the sink is OCPP `SetChargingProfile`, dry-run
by default). Batteries and gensets can be proposed in advisory mode but not commanded: the safety
gate refuses them with `plant_has_no_command_path_to_this_asset`. The forecast a live session
serves its controller is the twin's, not the plant's. Sessions, buffers and command logs are
in-memory and die with the process, exactly as `RunManager` does. Full list: docs/LIVE.md §8.
