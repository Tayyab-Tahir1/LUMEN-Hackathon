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

- **Sirens / ESTER radio are not in OSM.** Estonia's ~121 EE-ALARM siren points and ESTER
  emergency-radio base stations are not systematically tagged in OpenStreetMap. S1 only captures
  whatever `emergency=siren` points OSM happens to have (near zero for Tallinn). S2 adds a
  synthetic placement (e.g. one per resilience-centre site, or a documented manual list) so the
  defensive tier has realistic coverage.
- **`floor_area_m2`, `backup_genset_kw`, `backup_fuel_hours` are always `None`** for OSM-derived
  sites — the POI query uses `out center` (no way geometry), so floor area can't be computed, and
  OSM does not carry backup-power data. Synthesised in S2 (e.g. hospitals get 24-72h fuel per
  PLAN.md §7; water works often none — a deliberate finding to show, not a bug).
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
- The committed Tallinn snapshot in this repo was rebuilt with `--from-cache` from the raw
  Overpass responses already cached in `sim/data/cache/tallinn/` (fetched during the original S1
  run, on the smaller fallback bbox for the buildings query — see `fetched_buildings_bbox` in the
  CLI output / `fetched_bbox` on the loaded `City`). The broadened building-tag regex above is a
  code fix that only takes effect on the *next real network fetch*; it did not add any new
  buildings to the currently-cached response. A future full re-fetch (dropping `--from-cache`)
  may pick up more buildings and shift the per-cell population distribution.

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
