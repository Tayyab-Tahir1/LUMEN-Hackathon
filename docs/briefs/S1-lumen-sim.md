# S1 brief — worker `lumen-sim` — domain model + Tallinn data pipeline

Read `docs/PLAN.md` §5, §6.1, §6.6, §7 first. Work only inside `sim/`. Python interpreter (never any other):
`/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python` (alias PY below). No global installs. No network calls in tests.

## Deliverables
1. `sim/pyproject.toml`: package `lumen_sim` (src layout not required; package dir is `sim/lumen_sim`), pytest config
   (`testpaths = ["tests"]`), ruff config (line-length 110, target py312, rules E,F,I,B,UP). `sim/README.md` with the
   three commands below.
2. `sim/lumen_sim/domain/` (pydantic v2 models, frozen where sensible, all with docstrings):
   - `tiers.py`: `Tier` enum `T0D, T0, T1, T2, T3, T4` with `weight` property (1000, 1000, 100, 10, 1, 0.1) and
     `sheddable` property (T0D/T0 False). Note T0D = civil-protection/defence (sirens, ESTER radio, 112, resilience
     centres, shelters, rescue stations, opaque defence sites).
   - `sites.py`: `Site` (id, name, tier, kind, lat, lon, cell_id, floor_area_m2 | None, backup_genset_kw | None,
     backup_fuel_hours | None, opaque: bool=False).
   - `cells.py`: `Cell` (id, district_id, group_id like "3.2" for rotating scheme, polygon as GeoJSON dict, centroid,
     population_estimate, breaker_closed: bool, energised: bool, site_ids: list[str]), `FeederEdge` (a, b, cap_kw,
     energised), `District` (id, name, cell_ids), `City` (id, name, bbox, districts, cells, sites, edges).
   - `ders.py`: `FleetType` enum (private, bus, van, taxi), `EVCluster` (cell_id, fleet_type, n_vehicles,
     capacity_kwh_total, p_charge_kw_total, p_discharge_kw_total, v2g_share, soc_mean, reserve_soc_mean,
     availability_by_hour: list[24 floats]), `Battery`, `PV`, `Genset` (kw, fuel_hours, min_load_frac).
   - `__init__.py` re-exports.
3. `sim/lumen_sim/data/overpass.py`: fetch OSM for a bbox via the Overpass API (httpx, 60 s timeout, retry ×3),
   cache raw JSON under `sim/data/cache/<city>/` (git-ignored), and build the committed snapshot
   `sim/data/<city>/sites.geojson`, `districts.geojson`, `cells.geojson`, `edges.json`, `city.json`.
   Tag→tier map in `sim/lumen_sim/data/tier_map.py` (hospital→T0; fire_station/police/rescue, siren, shelter,
   emergency_service→T0D; water_works/pumping_station/wastewater→T0; telecom mast/tower→T0; school/sports_hall/
   community_centre→T1 (shelters); pharmacy, fuel→T1; supermarket→T2; nursing_home→T1; power=substation→infrastructure
   not a load; charging_station→charger asset (kind="charger", tier T4); default residential/commercial→T3; industrial→T4).
   CLI: `PY -m lumen_sim.data.overpass --city tallinn` (bbox for Tallinn: 24.55,59.35,24.95,59.50; districts via
   admin_level=9 within Tallinn admin_level=8). Cells: each district clipped by a 1.5 km grid; drop slivers < 0.1 km²;
   assign `group_id` round-robin over 6 groups × 2 subgroups; population_estimate from residential building count ×
   2.3 × 12 (flat count guess) capped sanely. Edges: cells sharing a boundary; cap_kw = 4000 default.
4. `sim/lumen_sim/data/loaders.py`: `load_city("tallinn") -> City` from the snapshot (no network).
5. `docs/DATA.md`: what is fetched, how tiers are assigned, known gaps (e.g. sirens/ESTER not in OSM → synthetic
   placement in S2), how to refresh the snapshot.

## Tests first (pytest, in `sim/tests/`)
- `test_tiers.py`: weights, sheddable flags, ordering.
- `test_domain.py`: model validation (invalid tier, negative kw rejected), City round-trip to/from JSON.
- `test_tier_map.py`: tag→tier table cases including opaque defence sites and chargers.
- `test_partition.py`: with a small synthetic district polygon fixture, cells cover the district, no slivers,
  group ids balanced, edges symmetric and only between touching cells.
- `test_loaders.py`: loads the committed Tallinn snapshot; asserts ≥ 8 districts, ≥ 40 cells, ≥ 1 hospital in T0,
  every site has a cell, every cell has ≥ 1 edge.
Fixtures must not hit the network; the Overpass fetch is exercised once manually to build the snapshot.

## Definition of Done (run and paste output)
- `cd sim && PY -m pytest -q`
- `cd sim && PY -m ruff check .`
- `PY -m lumen_sim.data.overpass --city tallinn` run once; snapshot files committed under `sim/data/tallinn/`
  (report sizes and counts: districts, cells, sites per tier, chargers).
No debug prints, no TODO stubs. Reply with the DoD output, counts, and anything you could not do.
