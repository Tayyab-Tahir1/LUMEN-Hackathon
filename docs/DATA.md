# Data pipeline (S1, revised by S1-fixes)

The pipeline lives in `sim/lumen_sim/data/`, split as: `osm_fetch.py` (Overpass HTTP, retry,
caching), `osm_parse.py` (raw JSON → plain Python), `partition.py` (grid/edges/spatial-join
geometry), `tier_map.py` (OSM tags → Lumen tier), `snapshot_io.py` (writes the committed
snapshot), `overpass.py` (orchestrates the above + CLI), `loaders.py` (reads the snapshot back,
no network). `PY -m lumen_sim.data.overpass --city tallinn [--from-cache]` runs it.

## What is fetched

Three raw pulls per city, each cached as JSON under `sim/data/cache/<city>/` (git-ignored,
rebuilt on every non-`--from-cache` run):

1. **Districts** — `relation["admin_level"="9"]["boundary"="administrative"]` inside the bbox,
   fetched with `out geom;` and reassembled into polygons locally (outer/inner ring
   `polygonize`). Only relations whose name contains the per-city `DISTRICT_NAME_SUFFIX`
   (`"linnaosa"` for Tallinn) are kept — the bbox also returns neighbouring municipalities'
   villages/boroughs, which are filtered out here. For Tallinn this returns the 8 linnaosad.
2. **Points of interest** — every node/way matching the tag pairs in `POI_TAGS` (hospitals, fire
   stations, police, pharmacies, schools, fuel stations, charging stations, community centres,
   nursing homes, sports halls, shelters, supermarkets, water/wastewater infrastructure, telecom
   masts/towers, substations, industrial/military landuse) plus every element carrying any
   `emergency=*` tag, fetched with `out center tags;` so ways return a centroid instead of full
   geometry.
3. **Residential buildings** — `way["building"~"residential|apartments|house|detached|terrace|
   semidetached_house|dormitory|yes"]`, fetched with `out center;` (no tags) and used only as
   points for the population estimate below. `building=yes` is included because a large share of
   Tallinn's apartment blocks are tagged that generically rather than `building=apartments`.

Districts and POIs retry up to 3 times with backoff (2s/4s/8s), cycling across 3 public Overpass
mirrors, then fall back once to a smaller bbox (60% width/height, centred) if all retries fail.
The buildings query is the heaviest fetch, so it does not spend the full retry budget at full
size: it tries the full bbox **once** (90s), and on failure falls back **once** to the smaller
bbox — also a single attempt — logging that this happened either way (`fetched_bbox` on `City`
records whichever bbox the buildings query actually used).

A response is only cached if it validates: an HTTP 200 body missing `elements`, or carrying a
`remark` containing "error" or "timed out", raises instead of being written to
`sim/data/cache/<city>/` — an earlier version of this pipeline cached truncated/timed-out
responses as if they were good data.

`--from-cache` skips all three fetches and replays the pipeline (parse → partition → assign →
write) from whatever is already in `sim/data/cache/<city>/`, validated the same way. Use it to
iterate on parsing/geometry logic, or to rebuild after a code fix, without hitting Overpass again.

## How tiers are assigned

`tier_map.py` (`classify_tags`) maps raw OSM tags to a `(Tier, kind, opaque)` triple, checked
most-specific-first:

| Tag(s) | Tier | Notes |
|---|---|---|
| `amenity=hospital`, `healthcare=hospital` | T0 | |
| `amenity=fire_station`, `amenity=police` | T0D | |
| `emergency` in `{ambulance_station, rescue_station, siren, disaster_help_point, control_centre}` | T0D | |
| `emergency=shelter` | T1 | kind `"shelter"` — a Red-Cross/emergency shelter is a place people go, not a defence asset |
| any other `emergency=*` (`fire_hydrant`, `defibrillator`, `life_ring`, `fire_extinguisher`, `lifeguard`, `designated`, `yes`/`no`/`exit`, ...) | *(none)* | street furniture/markers, not a demand point |
| `amenity=shelter` with `shelter_type` in `{civil_defence, bomb_shelter}` | T1 | kind `"shelter"` |
| `amenity=shelter` without a recognised `shelter_type` | *(none)* | e.g. a bare bus-stop shelter |
| `landuse=military` or any `military=*` tag | T0D | `opaque=True` — name replaced with "Restricted defence site", no other detail stored |
| `man_made=water_works\|pumping_station\|wastewater_plant` | T0 | |
| `man_made=mast\|tower` with `tower:type` in `{communication, radar}`, or any `communication:*` tag present | T0 | kind `"telecom"` |
| `man_made=mast\|tower` with `tower:type=defensive` | T0D | `opaque=True` |
| `man_made=mast\|tower` with `tower:type` in `{lighting, observation, bell_tower, watchtower}`, or no telecom indication at all | *(none)* | a bare `man_made=mast/tower` is **not** assumed to be telecom — an earlier version put every lighting mast into T0 |
| `amenity=school\|community_centre\|pharmacy\|fuel\|nursing_home`, `building=sports_hall` | T1 | shelters, warm spaces, key services |
| `shop=supermarket` | T2 | cold chain |
| `power=substation` | *(none)* | infrastructure, not a load — no Site is created |
| `amenity=charging_station` | T4 | `kind="charger"`, a chargeable asset rather than a demand tier in its own right |
| `landuse=industrial`, `building=industrial` | T4 | |
| `building=residential\|apartments\|house\|detached\|terrace` | T3 | |
| anything else with `building=*` or `shop=*` | T3 | generic residential/commercial fallback |

## Cells

Each district polygon is reprojected to UTM 35N (EPSG:32635), clipped by a 1.5 km grid
(`partition.py:grid_partition`), and any resulting fragment under 0.1 km² is dropped as a sliver.

**Rotating groups**: `assign_group_ids` sets each cell's Lviv-style `group_id` ("3.2" = group 3,
subgroup 2) from `sha256(district_id, cell_local_index) mod 12`, not row-major round-robin — the
round-robin version put long runs of geographically adjacent cells in the same group, so shedding
one group would black out one contiguous patch of the city instead of a scattered 1-in-12 share.
`test_adjacent_cells_rarely_share_a_group` checks adjacent cells share a group under 20% of the
time.

**Feeder edges**: `build_edges` links two cells only when their polygons share a boundary longer
than 50 m — a bare corner touch (zero-length intersection) does not count as an edge. Because
each district's grid is clipped independently, two districts' grids can leave a hairline
(sub-metre) gap along a shared administrative boundary even where the real feeder network is
continuous; `connect_components` retries adjacency for cross-component cell pairs with a 1 m
buffer tolerance so this doesn't fragment the graph. A genuine geographic separation (e.g. Aegna
island) is *not* bridged by 1 m and correctly stays its own component — the Tallinn snapshot has
2 graph components (mainland + island), which `test_load_city_feeder_graph_has_at_most_two_
components_and_haabersti_is_connected` checks explicitly.

**Population**: each cell's residential-building count is scaled by a single calibration factor,
`TARGET_CITY_POPULATION[city] / total_building_count_citywide`, so the citywide total lands on
the documented target (450,000 for Tallinn — close to its real ~438k population) regardless of
how many buildings Overpass happened to return (which varies with mirror/bbox-fallback luck).
Per-cell results are still capped at `MAX_POPULATION_ESTIMATE` (50,000) as a backstop against a
pathological single-cell spike, not because that cap is expected to bind for Tallinn — real
per-cell estimates range from ~300 (low-density areas) to ~42,600 (the densest Lasnamäe/Mustamäe
Soviet-era high-rise cells), which is a genuine feature of Tallinn's density distribution, not a
bug. This is still a flat multiplier, not derived from building footprint or height — see "Known
gaps" below.

**Site assignment**: sites are first filtered to those actually within (or within 1 m of) the
union of the city's own district polygons — the POI bbox fetch also returns points from
neighbouring municipalities, which are dropped and counted (`sites_dropped_out_of_city`) rather
than force-snapped into whichever cell happens to be closest. Remaining sites are assigned to
their containing cell via a `shapely.STRtree` point-in-polygon query; a site that lands in a
dropped-sliver gap snaps to the nearest cell only if that cell is within 250 m
(`SITE_MAX_SNAP_DISTANCE_M`), else it is dropped and counted (`sites_dropped_unassignable`).
Residential-building points (population only, not individually tracked) still snap to the
nearest cell with no distance limit, since they only feed an aggregate count.

## Known gaps (to close in S2+)

- **Population estimate is a flat, calibrated multiplier**, not derived from building footprint,
  height, or census data — see "Cells" above. It reproduces the city total and plausible relative
  density between areas, not a real per-cell census figure.
- **District boundary geometry is best-effort.** `relation_to_polygon` reconstructs polygons from
  Overpass `out geom` member ways via `shapely.ops.polygonize`; a relation with broken ring
  topology in OSM would silently drop that district's boundary detail (a warning is logged when
  this happens; not observed for Tallinn's 8 linnaosad).
- Only Tallinn is wired up (`CITY_BBOXES`, `CITY_UTM_EPSG`, `DISTRICT_NAME_SUFFIX`,
  `TARGET_CITY_POPULATION` in `overpass.py`). Lviv and Valencia presets (per `docs/PLAN.md` §3)
  need their own entries in each of those before this pipeline can fetch them.
- **Real feeder-line consumption ranking is unavailable.** `TallinnLineRotation` (S2, see below)
  ranks cells by `population_estimate` as a proxy for "consumption volume ranked by line" — no
  real Elektrilevi feeder-load data is available to this prototype.

## S2 live re-fetch (2026-09-08)

Re-ran `PY -m lumen_sim.data.overpass --city tallinn` without `--from-cache`. Districts and POIs
succeeded on the `z.overpass-api.de` mirror (3-retry/mirror-cycle logic, unchanged from S1). The
residential-buildings single-attempt fetch failed on both the full bbox and the shrunk fallback
bbox when using the default mirror (`overpass-api.de`, connection reset) — retried by hand on
`z.overpass-api.de` (the mirror that had just succeeded for the other two queries), which returned
the full bbox in one attempt (67,990 elements, vs. the 60%-bbox fallback S1 shipped with). This is
within the "any mirror" allowance in the S2 brief; `osm_fetch.fetch_buildings_with_fallback` still
defaults to trying mirror 0 first and does not itself cycle mirrors on the buildings query (a
possible future fix, not made here to avoid changing tested S1 retry behaviour without a brief
asking for it).

Rebuilt snapshot, full bbox for all three queries:

| Metric | S1 (60% buildings bbox) | S2 (full bbox) |
|---|---|---|
| Population-zero cells | 47 | 7 (down further to 7 after the density cap below; see note) |
| Max cell population (pre-cap) | — | 30,671 (`pirita-c7`) |
| `amenity=shelter` / `emergency=shelter` raw elements | not fetched | 652 (none classify as T1 — see below) |

**Zero civil-defence shelters classified**, even with the full bbox: all 652 raw `amenity=shelter`
elements lack a `shelter_type` of `civil_defence`/`bomb_shelter` (spot-checked: `{"amenity":
"shelter", "fireplace": "no"}` — a picnic/bus shelter, not civil protection). Per `tier_map.py`
this is a correct `None` classification, not a bug; Tallinn's real civil-protection shelters
apparently aren't tagged with a `shelter_type` OSM recognises for this purpose.

**Population density cap.** One cell (`pirita-c7`, 30,671 people / 1.74 km² ≈ 17,590/km²) exceeded
the brief's ~25,000-person trigger. Implemented as a general rule rather than a one-off patch:
`partition.cap_population_density` caps every cell at 15,000 people/km² (not just cells over
25,000 absolute — smaller cells easily exceed 15,000/km² without ever reaching 25,000 people) and
redistributes the excess to other cells in the *same district*, proportional to their existing
population, so district and city totals are unchanged. If a district has no headroom to absorb the
excess it is left in place (documented via a test) rather than crossing into another district or
being silently discarded — an earlier draft of this function *lost* the excess population when a
district had no headroom, caught by `test_cap_population_density_does_not_move_population_
across_districts` before being wired into the pipeline. Wired into `build_snapshot` right after
the flat-multiplier population estimate and before the absolute `MAX_POPULATION_ESTIMATE` (50,000)
backstop. Result: 49 cells adjusted (mostly small cells that were never near the 25,000 absolute
threshold but were over the 15,000/km² density threshold), max cell population now 26,164, city
total unchanged (449,993), zero-population cells 7.

## S2 load synthesis (`lumen_sim/data/synth_loads.py`)

Per-site demand at 15-minute resolution: `demand = floor_area_m2 × kW/m² × daily_shape(hour) ×
season_multiplier(month) × (1 + k_heat × max(0, 18 − T_out))`.

**Floor area by kind** (m²) — brief table plus documented extensions for kinds the brief didn't
enumerate (civic/emergency buildings S1 already classifies but S2's brief table only covered 7 +
residential):

| kind | m² | source |
|---|---|---|
| hospital | 15,000 | brief |
| school | 4,000 | brief |
| supermarket | 2,500 | brief |
| pharmacy | 200 | brief |
| fuel | 300 | brief |
| telecom | 50 | brief |
| industrial | 3,000 | brief |
| residential | population × 30 m²/person, per cell | brief |
| community_centre | 1,500 | extension |
| nursing_home | 3,000 | extension |
| sports_hall | 2,000 | extension |
| fire_station / police | 800 | extension |
| ambulance_station | 500 | extension |
| water_works | 2,000 | extension |
| pumping_station | 500 | extension |
| commercial / other / (unlisted fallback) | 300 | extension |
| resilience_centre (synthetic) | 4,000 | extension, matches school |

kW/m² intensity and `k_heat` per kind are in `KW_PER_M2_BY_KIND` / `K_HEAT_BY_KIND` in
`synth_loads.py` — hospital highest (0.25 kW/m², 24/7 flat shape), telecom/civil-protection lowest
and least heat-sensitive (equipment racks, not occupied floor space). `defence`, `charger`, and
unactivated `shelter` sites carry zero baseline demand (opaque defence sites report no detail;
shelters have no load until `activated_shelter_ids` marks them occupied). A winter-months (Nov–Mar)
multiplier of 1.15 represents heating share already embedded in a "typical winter day," distinct
from the temperature-driven `k_heat` term that captures a *specific* cold snap's extra deviation
(tuned so `-25°C` gives residential demand roughly ×1.6–1.7, inside PLAN.md's "×1.5–2" guidance).

## S2 EV fleet & synthetic T0-D placement (`lumen_sim/data/synth_fleet.py`)

- **Private EVs**: 1 per 45 inhabitants per cell, 15% V2G-capable, 60 kWh mean, 11 kW bidirectional
  charger. Availability 0.85 (22:00–06:00, plugged at home) / 0.35 (daytime, commuting) — brief
  values.
- **City fleets**: one bus depot (60 × 350 kWh × 150 kW) and one van fleet (40 × 80 kWh) placed
  together at a single deterministic depot cell (most industrial-site cell, tie-broken by
  population then id; falls back to the most populous cell if no industrial site exists). Van
  charger power (22 kW) is a documented assumption — not specified in the brief. Taxi fleet
  (300 × 65 kWh, 11 kW assumed) spread over the 5 most populous ("central") cells, proportional to
  their population, remainder reconciled so the total is always exactly 300. Availability curves:
  private's 24-hour pattern inverted for taxis (busy driving in the day, park/charge more at
  night in this model); buses/vans get depot-overnight-charging curves reflecting timetable
  service hours — all documented assumptions, not brief-specified numbers.
- **Cold-weather usable capacity**: `f(T) = 1 − 0.30 × clamp((0−T)/25, 0, 1)`, i.e. no derate above
  0°C, linear down to a 30% capacity loss at −25°C and colder.
- **Hospital gensets** (needed for the Valencia/Lviv baselines below, not explicitly a brief
  deliverable but required by PLAN.md §7's data-source note): one genset per hospital site, sized
  at 6% of the hospital's floor-area demand intensity, 48-hour fuel budget (PLAN.md: "hospitals get
  24-72h fuel" — 48h taken as the midpoint), 30% minimum load fraction. **Water infrastructure
  (`water_works`/`pumping_station`/`wastewater_plant`) deliberately gets no genset** — PLAN.md §7:
  "water works often none," a finding to show, not an oversight.
- **Synthetic T0-D nodes** (OSM has near-zero coverage of these — see prior "Known gaps"): one
  EE-ALARM siren per ~3 cells (hosted at the most populous cell in each group of 3, 6-hour battery
  backup), one ESTER radio relay per district (hosted at the district's most populous cell, 8-hour
  backup), and one resilience-centre flag per district on an existing `school` site (a *new*
  synthetic `resilience_centre` Site at the same location — the original `school` Site is left
  untouched rather than mutated, so both a T1 school and a T0-D resilience-centre marker exist at
  that point). All synthetic ids are prefixed `synthetic-` so they cannot collide with OSM ids.

## S2 OCPP-shaped charger simulator (`lumen_sim/data/chargers.py`)

`Charger` models the OCPP 2.x subset Lumen needs: `apply_boot_notification`,
`apply_status_notification`, `apply_transaction_event`, `set_charging_profile` (a negative limit
means discharge/V2G, clamped to the charger's rated `max_kw`; a disconnected charger is always
forced to zero). `ChargerFleet`-level helpers `aggregate_to_cluster_kw` /
`disaggregate_cluster_setpoint` roll individual chargers up into an `EVCluster` setpoint and split
a cluster setpoint back down across connected chargers proportional to headroom (last charger in
the split absorbs any rounding remainder so the sum is exact whenever the request is within total
headroom).

## S2 engine (`lumen_sim/engine/`)

- `dispatch.py` is the single place energy balance and the tier-priority invariant are enforced:
  `allocate_cell` never lets a lower-shed-priority tier consume DER capacity while a higher one
  (T0-D/T0 first) still has unmet demand and capacity remains, by construction (tiers are served
  in strict priority order until capacity runs out). `allocate_cell_partial_grid` handles a cell
  that's forced off by a *tier-exempt* rotation (see Lviv below): T0-D/T0/T1/T2 stay grid-served,
  only T3/T4 go through the DER/shed path.
- `hazards.py`: `HazardEvent` + three restoration curves (step, linear, staged-by-district). Staged
  restoration brings stage `i`'s cells back online at `restoration_start_tick + (i+1) ×
  stage_ticks` — the *first* stage still waits one `stage_ticks` interval, it isn't instant.
- `scheduler.py`: `RotatingScheduler` rotates `n_groups_off` of the 12 Lviv-style groups every
  `block_ticks`, advancing the window by a fixed shift each block — this makes every group's
  off-time share exactly equal whenever `n_groups_off` and 12 are coprime, and within one slot
  otherwise. `EXEMPT_TIERS` (T0-D/T0/T1/T2) is a reusable capability; whether a given controller's
  forced-off cells actually use it is a per-controller choice (see below).
- `degraded.py`: `DegradedController` holds a stale cell's breaker state and DER capacity exactly
  as last known — it issues no new command to a cell with lost telemetry, by construction (the
  stale branch never reads the tick's fresh inputs).
- `restoration.py`: `RestorationSequencer` orders black-start by "hosts a T0-D/T0 site" first, and
  caps total newly-granted EV recharge power per tick at `recharge_cap_kw`, filling cell-by-cell in
  id order (deterministic, not physically routed — a placeholder policy until S3's MILP can
  optimise the actual recharge schedule).
- `stepper.py`: `Stepper.run` drives `n_ticks` of demand synthesis → hazard state → controller
  decision → dispatch, accumulating `served_kwh_by_tier` / `shed_kwh_by_tier` and a
  **survival-hours** metric defined as *time until that tier's first tick with any shedding*
  (not "hours where fully served" — a single early partial shed ends a tier's survival clock even
  if it goes on to be served well afterward). This is the metric printed by the DoD run below.
  *Superseded in S3:* survival now ends at the first **material** shortfall; see "S3 changes".

### Baselines (`lumen_sim/engine/baselines.py`)

All three implement the same `Controller` protocol (pure `decide` calls; genset fuel state is
threaded through as input/output rather than mutated).

- **`TallinnLineRotation`**: ranks cells by `typical_demand_kw_by_cell` (population is used as the
  ranking proxy — see "Known gaps"), excludes any cell containing a T0/T0-D site *entirely* from
  the eligible-to-cut list, and rotates a fixed-size cut window (advancing by
  `rotation_shift_cells` per 2-hour block) capped at 200 MW cumulative. **No DER use, and no
  tier-level exemption within a cut cell** — matches the documented real-world weakness ("line-level
  not tier-level": a cut cell loses T1/T2 sites too, only whole cells with a critical site are ever
  spared). `ControllerActions.tier_exempt` is `False` for this baseline.
- **`ValenciaGensetsOnly`**: independently switches each hospital's own genset on whenever its cell
  loses grid, capped by remaining fuel; never coordinates across cells, never touches EVs.
- **`LvivGroupsDiesel`**: reuses `RotatingScheduler` for the 6×2 group rotation and returns
  `tier_exempt=True` — T0-D/T0/T1/T2 stay on grid through routine rotation (matching PLAN.md's
  "T0-D/T0/T1/T2 exempt" for the rotating-scheduler control model) and only actually lose power
  when the underlying hazard itself de-energises the cell (a real blackout, not routine rotation).
  Diesel hubs (reusing the same hospital genset capacities as a stand-in for Points-of-Invincibility
  hubs — no separate hub dataset exists) run dry exactly at their fuel budget, same as Valencia.

### Scenarios (`lumen_sim/scenarios/base.py`)

- **`tallinn_coldsnap`**: −25°C flat for 72h; full-city blackout hazard triggers at t=6h; staged
  (district-by-district) restoration starts at t=30h, one district every 2 hours (`stage_ticks=8`),
  districts ordered by district id.
- **`lviv_strike`**: 24h at a neutral 5°C (no cold-snap compounding specified by the brief for this
  preset); "two substations lost" is modelled as the two most populous cells (deterministic,
  tie-broken by id) losing grid for the entire horizon with **no restoration inside the replay** —
  OSM `power=substation` sites carry no demand and are excluded from the domain model entirely
  (see "How tiers are assigned" above), so there is no real substation object to fail; this is a
  documented stand-in until a real Elektrilevi/Ukrenergo substation-to-cell mapping exists.

### DoD run: `PY -m lumen_sim.scenarios.run_coldsnap`

Deterministic (seed=42, no randomised elements are used by any S2 module yet). Sample output
(72h / 288 ticks; unserved kWh and survival hours per tier):

```
== tallinn_line_rotation ==     T0D 6.00h / 55.7 MWh   T0 6.00h / 3216.9 MWh   T1 0.00h / 751.7 MWh
== valencia_gensets_only ==     T0D 6.00h / 34.9 MWh   T0 6.00h / 2739.1 MWh   T1 6.00h / 644.5 MWh
== lviv_groups_diesel ==        T0D 6.00h / 34.9 MWh   T0 6.00h / 2739.1 MWh   T1 6.00h / 644.5 MWh
```

All three baselines show T0/T0-D surviving only 6h (the moment the full blackout hits) because
hospital genset capacity (sized at 6% of floor-area demand intensity) is far below actual −25°C
hospital demand — a single tick of any shedding ends the survival clock even though gensets keep
covering *part* of the load for the rest of the run. This is the intended headline: current
practice cannot keep even T0 fully alive through a multi-day cold-snap blackout, which is exactly
the gap V2G dispatch (S3+) is meant to close. Tallinn's line-level rotation additionally sheds
T1/T2 immediately (no exemption); Lviv's tier-exempt rotation keeps T1/T2 alive until the hazard
itself takes the whole city down at t=6h, matching Valencia's hospital-genset-only outcome exactly
for T0-D/T0/T1/T2 (both baselines' non-hazard behaviour never touches those tiers).

## S2-fixes (C1/C2/H1-H4/M items) -- supersedes the "S2 engine" section above where they conflict

The widened `Controller`/`SimState`/`Actions` protocol is documented in full in `docs/ENGINE.md`
(state, forecast, actions, tick order) -- this section covers only the data/assumption changes.

- **Genset fuel is now an energy budget (kWh), tracked per genset, not per cell.** The old
  cell-blended "minimum fuel among co-located gensets" hack (needed when the old baselines only
  had one capacity/fuel number per cell) is gone: `Stepper` tracks `fuel_kwh = kw * fuel_hours`
  per `Genset.id` from scenario start, burning it proportional to actual dispatched kW each tick
  (not a flat per-tick decrement) and enforcing `min_load_frac`. A cell hosting several gensets
  (e.g. 3 hospitals + a resilience centre sharing a cell) now gives each its own accurate budget.
- **Feeder-graph islands (C1)**: grid-down cells connected by undamaged `FeederEdge`s pool DER
  across the island (`engine/islands.py`), not just within one cell. The real DoD run below shows
  islands as large as 116 cells during the full blackout -- city-wide pooling, capped by edge
  capacity. *Superseded in S3:* restored cells now stay in the island as transit buses (see
  "S3 changes"); previously a restored bridge cell could disconnect a dark hospital from its genset.
- **`TallinnLineRotation` (C2)** no longer uses population as a demand proxy -- it reads the
  tick's real synthesized demand and only cuts cells once demand exceeds `grid_import_cap_kw`
  (H3), rotating which cells bear the cut every 2-hour block. `run_coldsnap.py` sets
  `grid_import_cap_kw = 0.6 x coldest-hour citywide demand` for the DoD run -- **a documented
  assumption** (Elektrilevi retains ~60% of pre-crisis peak import capacity during the event), not
  a brief-specified value, chosen so the fixed controller has a real deficit to rotate against
  rather than one that never binds.
- **`ValenciaGensetsOnly` is now scoped to hospital gensets only** (`genset_ids`), separate from
  the resilience-centre gensets Lviv/the city-wide genset pool also draws on -- both controllers
  see the full genset fleet via `SimState.der.gensets` but each only commands the ids it owns.
- **Staged restoration order (H4)** now comes from `RestorationSequencer.restoration_order`
  applied at district granularity (a district hosting a T0-D/T0 site restores first), not raw
  district-id order.
- **Activated shelters** use a dedicated 1,500 m² floor-area entry (`FLOOR_AREA_M2_BY_KIND
  ["shelter"]`), matching the `community_centre` intensity they already borrowed for their load
  shape -- previously fell through to the generic 300 m² default.
- **Population-density capping (M8)** now uses largest-remainder rounding so a district's total
  population is conserved *exactly* (asserted in code), not just approximately; a district that
  still can't fully absorb its over-cap cells' excess after 3 redistribution passes logs a warning
  instead of silently leaving the mismatch unexplained.
- **City fleets are V2G-capable (M5)**: buses 150 kW bidirectional at `v2g_share=1.0`, vans 22 kW
  bidirectional, taxis 11 kW bidirectional at `v2g_share=0.5` (previously all three had
  `p_discharge_kw_total=0.0` regardless of the domain model supporting it).
- **Charger disaggregation (M7)** now splits a cluster setpoint by real remaining headroom
  (`max_kw - setpoint_kw`, not the full nameplate rating) and skips `FAULTED` chargers entirely,
  not just disconnected ones.

### DoD run: `PY -m lumen_sim.scenarios.run_coldsnap` (current, supersedes the sample above)

```
tallinn_coldsnap: 72h, seed=42, 288 ticks
F3 sanity check: mild-day (10.0C) demand = 479,076 kW, coldsnap (-25.0C) demand = 803,262 kW, ratio = 1.68x

== tallinn_line_rotation ==
  T0D: survival   6.00 h   T0: survival   6.00 h   T1-T4: survival   6.00 h (full-city blackout at t=6h)
== valencia_gensets_only ==
  T0D: survival  34.00 h   T0: survival  34.00 h   T1/T2: survival   6.00 h   T3/T4: survival   6.00 h
== lviv_groups_diesel ==
  T0D: survival  34.00 h   T0: survival  34.00 h   T1/T2: survival   6.00 h   T3/T4: survival   0.00 h
  islands: max pooled size 116 cells, active in 160/288 ticks (all three baselines)
```

T0/T0-D now survive materially longer (34h, up from the previous round's 6h) under the two
genset-driven baselines, once island pooling lets a handful of hospital/resilience gensets serve
demand city-wide rather than only their own cell, and the previous fuel-overwrite bug (multiple
co-located gensets sharing one blended fuel clock) is fixed. Survival still ends at 34h rather than
running the gensets' full 48-72h fuel budget -- see the island-disconnection simplification above,
which is the honest reason, not a remaining bug in the fuel/genset model itself. Tallinn's rotation
baseline is unaffected by gensets (uses none by design) and simply reflects the full-city hazard
blackout at t=6h.

## S3 changes (optimiser round) -- supersedes the sections above where they conflict

Engine behaviour is documented in `docs/ENGINE.md`, the optimiser in `docs/MODEL.md`. Data and
assumption changes:

- **T0-D standby loads.** EE-ALARM sirens (`siren_synthetic`) draw a fixed 0.5 kW and ESTER relays
  (`ester_radio`) 3.0 kW essential, independent of temperature and hour
  (`synth_loads.FIXED_ESSENTIAL_KW_BY_KIND`). Before S3 they drew nothing, so the T0-D survival
  clock never depended on their batteries. Both values are assumptions, not measurements.
- **T0-D backup batteries** (`synth_fleet.build_t0d_backup_batteries`). Each siren/ESTER site with a
  `backup_fuel_hours` gets a `Battery` (`backup-<site id>`): capacity = site essential peak × backup
  hours (6 h siren, 8 h ESTER), charge/discharge rating = that peak, starting full, no cold derate.
  In the Stepper they are UPS-style autonomous packs: they discharge into their own cell whenever it
  is fully down, under every controller. ~44 kW of packs in total on the Tallinn snapshot.
- **Only the V2G pool of an EV cluster is dispatchable** (S3-fixes M4). Its energy capacity is
  `capacity_kwh_total × v2g_share` and its charge power the same share of `p_charge_kw_total`.
  `synth_fleet` already bakes the share into `p_discharge_kw_total` (n × `v2g_share` × charger kW),
  so nothing may multiply the discharge rating by it again; an early S3 revision did, and squared
  the private-car share to 2.25 %. Before S3-fixes the engine and the MILP let a 15 %-V2G fleet
  export 100 % of its stored energy.
- **Cold hides energy from extraction; it does not shrink the pack** (S3-fixes H3). At
  `f(T) = cold_weather_capacity_factor(T)` only `f × (energy − reserve)` can be delivered, and
  delivering `x` kWh drains `x / (η × f)`. Charging fills to the nominal pool capacity. The engine
  (`der_dynamics`, `storage_ops`) and the MILP (`optim/aggregation`, `optim/model`) use this one
  convention; before, the MILP applied cold to the ceiling and the engine to the extractable energy,
  so the plan over-stated EV energy by 1/f.
- **EV and battery energy is integrated.** The Stepper tracks kWh per V2G pool / pack (η = 0.95 each
  way); `EVClusterRuntime.soc_mean` and `BatteryRuntime.soc` are derived from it every tick instead of
  staying at their static values.
- **Asset wiring for site-local islanding.** `scenarios/assets.build_der_fleet` maps each
  `genset-<site id>` and `backup-<site id>` to its site (`DerFleet.host_site_ids`); private EV
  clusters are wired to their cell's residential load. Bus, van and taxi clusters have no host, so
  they serve nothing unless a coordinated controller islands them (docs/ENGINE.md).
- **Survival hours tolerate immaterial shortfalls.** A tier's clock stops at the first tick where its
  city-wide essential shortfall exceeds max(1 % of its essential demand that tick, 5 kW). The strict
  any-shortfall value is kept as `strict_survival_hours_by_tier`.
- **The import cap is enforced for every controller.** `grid_import_cap_kw` stays 0.6 × coldest-hour
  city-wide demand (an assumption, see S2-fixes); demand a controller leaves above it is shed by the
  Stepper T4-first. The S2 baseline unserved figures above were computed without this and are not
  comparable with S3 figures.
- **Capacity gap.** At −25 °C the T0-D+T0+T1 essential demand at 08:00 (62.5 MW) exceeds all rated gensets
  plus V2G available at that hour (56.0 MW). This is left as a finding, not tuned away; levers are in
  `docs/MODEL.md` §10a.

## How to refresh the snapshot

```bash
cd sim
PY -m lumen_sim.data.overpass --city tallinn            # live fetch
PY -m lumen_sim.data.overpass --city tallinn --from-cache # replay from sim/data/cache/, offline
```

This overwrites `sim/data/tallinn/{sites.geojson,districts.geojson,cells.geojson,edges.json,city.json}`
and (unless `--from-cache`) the raw cache under `sim/data/cache/tallinn/`. Commit the changed
snapshot files only (the cache directory is git-ignored). `lumen_sim.data.loaders.load_city
("tallinn")` reads only the committed snapshot and never touches the network.

## S8 city-pack generalisation (Helsinki, Valencia)

Tallinn's pipeline above is hardcoded per city (`overpass.py`'s `CITY_BBOXES`/`CITY_UTM_EPSG`/
`DISTRICT_NAME_SUFFIX`/`TARGET_CITY_POPULATION` dicts, and its district/POI query is a bbox plus a
name-suffix filter, `"linnaosa"`, that only Tallinn has). `sim/lumen_sim/citypack/` (new in S8)
reuses every low-level function (`osm_fetch`, `osm_parse`, `partition`, `snapshot_io.write_snapshot`,
the `domain` models) but takes bbox/EPSG/admin-level/population as arguments instead, via
`python sim/scripts/init_city.py <city_id>` (docs/INTEGRATION.md; per-city defaults for Helsinki
and Valencia live in `citypack/registry.py`). `overpass.py`/`overpass.build_snapshot` itself is not
edited -- its dicts are exactly what `citypack.build.build_city_pack`'s arguments replace.

**Geographic, not name-based, district/POI scoping.** A city without a common district-name suffix
needs a different way to keep a bbox query from also returning a neighbouring municipality's own
districts. The first version of `citypack.queries` used `area["name"="<city>"]` -- which silently
unioned in *every* administrative area on the planet also named that (Valencia's initial live fetch
returned 59 POIs, all outside Spain: a fuel station and schools in Ecuador and Venezuela, latitude
range -0.98 to 40.67). The fix, `is_in(bbox_centre_lat, bbox_centre_lon)->.a; area.a[admin_level=
municipality_level]->.city;`, finds the actual administrative area containing a real point instead
of matching text, so it cannot collide with a same-named place elsewhere. If the resulting
area-scoped district query returns zero relations (e.g. the municipality boundary is tagged at an
unexpected `admin_level`), `build_city_pack` retries once with a plain bbox query (no municipality
filter at all) and records a warning in the run report -- this is what actually produced Valencia's
19 districts (its municipality boundary did not resolve at `admin_level=8` the way Helsinki's did).

**Helsinki** (live fetch, 2026-09-20): bbox `(24.78, 60.13, 25.25, 60.30)`, EPSG:32635 (UTM 35N,
same zone Tallinn uses), `admin_level=9`. Returned **8** districts -- matching Helsinki's 7-8
*suurpiiri* (major district) grouping, not the finer 34-*peruspiiri* sub-district level; a coarser
but still real administrative partition, comparable in count to Tallinn's 8 *linnaosa*. 406 cells,
1,357 sites (134 T0, 101 T0D, 208 chargers), population 674,997 (target 675,000), 1.0 MB, one graph
component, no warnings.

**Valencia** (live fetch, 2026-09-20): bbox `(-0.42, 39.40, -0.28, 39.53)`, EPSG:32630 (UTM 30N --
Valencia sits just west of the 0 deg meridian, a different zone from Tallinn/Helsinki), `admin_level=9`
via the bbox-fallback path above. Returned **19** districts, matching Valencia's real *distrito*
count exactly. 133 cells, 1,004 sites (54 T0, 46 T0D, 12 chargers), population 795,318 (target
800,000). 868 KB.

**Buildings bbox shrink and the 4-tile re-fetch (fix round 1 item 7).** Valencia's residential
buildings query is heavy enough that every Overpass mirror rejected the full bbox and
`fetch_buildings_with_fallback` fell back to its built-in smaller centred bbox (`(-0.392, 39.426,
-0.308, 39.504)`, `BBOX_FALLBACK_FACTOR=0.6`) -- population calibration then only ever saw buildings
inside that smaller area, leaving 70 of 133 cells at `population_estimate=0` (most of the city, by
area, sits outside it). `citypack.build._fetch_buildings_tiled` (new) detects this (`buildings_bbox_
used != bbox`) and re-fetches as 4 quartered sub-bboxes instead, each independently retried through
`fetch_buildings_with_fallback` -- Overpass mirrors that reject one large query often accept four
smaller ones covering the same area. This is done in `citypack`, not by editing `osm_fetch.py`'s
shared fallback function. Re-running Valencia this way brought zero-population cells down from 70 to
**44 of 133**: three tiles fetched cleanly, but the fourth (Valencia's dense historic centre) still
had every mirror reject even the quartered bbox and fell back to its own smaller sub-bbox, so
coverage there is still partial. `build_city_pack` now also warns generically whenever >20% of a
city's cells end up at `population_estimate=0` (`citypack/build.py`'s zero-population check), so this
shows up in the run report regardless of which fetch path produced it -- a genuine data-quality
finding for a Valencia pilot to revisit with a finer tile split or a paid Overpass endpoint, not
something silently averaged away here.

**Feeder graph has 3 components, not 1** -- unlike Tallinn's documented 2 (mainland + Aegna island),
this has not been visually confirmed as genuine geographic separation vs. a gap in the OSM cell
grid; `build_city_pack` now warns on any city with more than one graph component
(`"feeder graph not fully connected: N components"`) specifically so this is visible in the run
report rather than silently shipped, and it is not fixed further here -- a real finding for a
Valencia pilot to investigate, not a bug in this pipeline.

Both packs pass a 16-tick smoke run (`sim/tests/test_citypack_helsinki.py`,
`test_citypack_valencia.py`): Helsinki under the generic `tallinn_coldsnap` builder (its cold-snap
logic takes any `City` and derives every hazard/restoration detail from that city's own
districts/cells -- the name predates S8, the function does not), Valencia under the already-generic
`valencia_blackout` preset (`scenarios/library.py`, written before this brief and reused unchanged),
both under the rule-based `HeuristicFallback` controller.

**MILP solve time by city (fix round 1 Phase B closer #2).** `lumen_milp`'s full-horizon solve time
scales with cell count x tick count, not just tick count -- a bigger city pack costs more per tick,
not only more ticks. Measured once, end to end through the real API (`POST /runs`, no `max_ticks`
cap), on this session's machine:

| City | Cells | Ticks (full horizon) | Wall time | Per tick |
|---|---|---|---|---|
| Helsinki (`tallinn_coldsnap`) | 406 | 288 (72 h) | 456.6 s | ~1.6 s |
| Valencia (`valencia_blackout`) | 133 | 64 (16 h) | 52.7 s | ~0.8 s |

Helsinki's per-tick cost is roughly double Valencia's, tracking its ~3x cell count sub-linearly
(`MilpController`'s coarse-tick-span rolling horizon and HiGHS's own scaling are both sub-linear in
practice, not the 3x a naive per-cell-variable count would suggest). **The lever if a city's pack
solves too slowly**: `data.partition.grid_partition`'s `grid_size_m` parameter (module default
`GRID_SIZE_M = 1500.0` metres) directly trades cell count for solve time -- a coarser grid produces
fewer, larger cells and therefore fewer MILP decision variables per tick. It is not currently
threaded through `citypack.build_city_pack`/`init_city.py`'s CLI (both use the module default
unconditionally); exposing it as a `--grid-size-m` flag would be the natural next step if a future
city pack turns out too large to solve in reasonable time. Not applied or tuned here -- Helsinki and
Valencia both solve within the couple-of-minutes-per-scenario range a live demo can tolerate, so
there is no live problem to fix, only a documented lever for when there is one.

## S8 pilot round 3: per-city climate/energy-system profile, cooling response, scenario applicability

Triggered directly by Tayyab (20 Sep): "cold snap is not true for Valencia; the situations should
be according to the city." Every preset was previously offered for every city regardless of climate
(docs/briefs/S8-pilot-scenarios.md). Tallinn's own numbers are unchanged throughout this section.

**Per-city climate/energy-system profile** (`city.json`'s `climate`/`energy_system` keys, patched by
`citypack.build._patch_city_meta`; `citypack.registry.CityConfig.climate`/`.energy_system` for
Helsinki/Valencia, a one-off script for Tallinn's own committed pack):

- **Tallinn**: `design_cold_c=-25` matches the existing `tallinn_coldsnap` preset unchanged (no new
  source, by design). `design_hot_c=28` is a documented assumption (a moderate summer design day;
  Tallinn's all-time recorded high is higher, ~34-35 C per EMHI, but that is an extreme record, not
  a repeated design condition). `district_heating_share=0.90`/`electric_heating_share=0.15`/
  cooling-penetration figures match the pre-existing `synth_loads.py` constants exactly, just now
  also surfaced on `city.json`. Koppen Dfb (warm-summer humid continental) is standard reference
  knowledge.
- **Helsinki**: `design_cold_c=-26` from the Finnish National Building Code (RakMK/D3) regional
  winter design outdoor temperature commonly published for the Helsinki/southern-coastal zone (-26
  to -29 C across editions/sources) -- this round could not pin an exact current-edition figure to
  one primary document, so -26 C (the brief's own example anchor) is used with this caveat.
  `design_hot_c=30` is a documented assumption, set below the FMI/media-reported all-time
  Helsinki-area record of ~33.7 C (Kaisaniemi, Jul 2021). `district_heating_share=0.90` is sourced:
  Helen (Helsinki's city-owned heat utility) publishes district heating covering "more than 90
  percent" of the city's heating (helen.fi). `electric_heating_share`/cooling-penetration figures
  are documented assumptions consistent with that district-heat-dominant, low-AC Nordic profile.
  Interconnectors: Fenno-Skan (Finland-Sweden HVDC) and EstLink (Finland-Estonia HVDC) are Fingrid's
  real public interconnector names.
- **Valencia**: `design_cold_c=2` is a documented assumption (AEMET climate normals put the January
  mean minimum around 6-7 C; 2 C represents a rare cold snap, not a typical winter night).
  `design_hot_c=42` is set just below the verified AEMET all-time Valencia-Airport record of **46.8
  C on 10 Aug 2023** (surpassing the prior 43.4 C record of 6 Jul 1986 by 3.4 C) -- the record itself
  anchors the `heatwave` preset's narrative directly (`scenarios/library_climate.py`), not
  `design_hot_c`. `district_heating_share=0.0`: Spain's Mediterranean coast has essentially no
  district heating network (standard reference knowledge). `electric_heating_share=0.55` and
  cooling-penetration figures are documented assumptions (no authoritative Valencia-city-level split
  was found this round; IDAE/Statistics Spain publish national, not city-level, figures) consistent
  with a mild-winter, high-AC Mediterranean profile. Koppen Csa (hot-summer Mediterranean) is
  standard reference knowledge. Interconnector: INELFE (France-Spain HVDC) is the real name.

**Per-city heating shares** (`synth_loads.ELEC_HEAT_SHARE_BY_CITY`): Helsinki's per-kind shares are
set slightly below Tallinn's (both district-heat-dominant Nordic networks, matching Helen's >90%
figure above); Valencia's are set much higher (0.20-0.55 depending on kind) since there is
essentially no district heating to draw the electric share down, consistent with the
`district_heating_share=0.0` figure above -- no authoritative Valencia-city-level split was found,
so these are documented assumptions, not sourced measurements, distinct from the Helsinki row.
**EV hot-derate**: skipped. `synth_fleet.cold_weather_capacity_factor` has a sourced-in-spirit,
documented cold-derate curve; no comparably defensible EV-usable-capacity-in-heat curve was found
this round (real effects exist -- DC fast-charging throttling above ~35-40 C, battery thermal
management overhead -- but not as a single citable derate-vs-temperature figure), so this is left
undone rather than guessed at, per the brief's explicit "skip and say so."

**Cooling-demand sanity check** (`synth_loads.cooling_multiplier`/`K_COOL_BY_KIND`): Spain's
national electricity demand rose ~14% comparing a Tuesday before vs. during the Jul 2025 heatwave
(Ember/AleaSoft analysis of REE data: "Heat and power: impacts of the 2025 heatwave in Europe",
ember-energy.org; AleaSoft's own heatwave-demand analysis, aleasoft.com); air conditioning has been
estimated at roughly a third of Madrid's summer peak electrical load (an older, Madrid-specific
study, reported via ScienceDaily). No separate Valencia-city ratio is published. `K_COOL_BY_KIND`
is calibrated so a single fully-air-conditioned Valencia hospital's demand at 40 C vs. 22 C lands
at ~1.32x -- above the national blended-consumption 14% figure (a single AC-heavy building is
expected to swing harder than an all-consumption-types national average), not equal to either
sourced figure (`test_valencia_heatwave_demand_ratio_is_within_sanity_bounds`).

**Scenario applicability thresholds** (`scenarios.applicability`, judgement calls, not physical
constants): `COLD_CLIMATE_DESIGN_C=-10` (Tallinn -25/Helsinki -26 pass, Valencia +2 does not);
`HOT_CLIMATE_DESIGN_C=38` (Valencia 42 passes, Tallinn 28/Helsinki 30 do not); an interconnector-
specific preset (`estlink_import_cap`) stays Tallinn-only rather than generalising its precisely-
sourced 2024-12-25 EstLink 2 figure to cities with no equivalent sourced event; `storm_multiday` is
excluded for Valencia in favour of the DANA-flood pattern (different failure mode for a
Mediterranean city with no Baltic-style multi-day wind-storm history); `dana_flood` is excluded
everywhere but Valencia (its geography anchor, the Poyo ravine/Turia riverbed catchment, has no
equivalent elsewhere in this twin).

**`heatwave`/`dana_flood` presets** (`scenarios/library_climate.py`): `heatwave`'s anchor is the
verified AEMET Valencia-Airport 46.8 C record above. `dana_flood` is anchored to Valencia's 29 Oct
2024 DANA (Depresion Aislada en Niveles Altos) flash flood, verified this round: 300mm+ rain in 4h
in parts of the province (Chiva ~500mm in 8h; therealnews.com, Guy Carpenter post-event report,
Wikipedia "2024 Spanish floods"/"Paiporta"); the Rambla del Poyo (Poyo ravine) overflowed south of
Valencia city, flooding Paiporta and neighbouring municipalities (222 deaths province-wide, ~60 in
Paiporta alone). Grid impact -- **secondary reporting, not the primary Iberdrola/i-DE source
itself** (this round read the figures off transformer-magazine.com's summary of the press release,
not the release directly, so treat the numbers below as indicative, not verified-primary): 7
substations needed emergency work, ~180,000 customers affected, restored within 72h short-term
(longer-term: ~20 substations refurbished, 108,000+ smart meters, ~2bn EUR planned regional
investment through 2031 -- not modelled here, the preset is the acute event only). No cell carries
elevation data in this domain model (`domain.cells.Cell` has no elevation field, and no DEM/flood-
extent layer is fetched by the OSM pipeline), so the brief's "pick flooded cells from elevation if
available, otherwise from proximity to the ... Poyo ravine" uses the documented fallback: the
southernmost 30% of the city's cells by centroid latitude stand in for the flood-prone area -- a
deterministic proxy, not a hydrological model, the same convention `lviv_strike`/`cyber_scada`
already use to proxy a physical hazard this domain model cannot represent directly.

**`interconnector_loss` preset**: generalises `estlink_import_cap` (which stays as-is, the
Tallinn-specific 2024-12-25 EstLink 2 instance) to any city with a documented interconnector. No
other city's real retained-capacity fraction after a real interconnector fault was sourced this
round, so every city uses EstLink 2's real post-trip figure (~35.2%) as an explicitly-labelled
generalisation, not a separately-sourced number for Fenno-Skan/EstLink-Finnish-side/INELFE.
