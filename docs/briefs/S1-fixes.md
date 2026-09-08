# S1 fix list — worker `lumen-sim` (from supervisor verification + Opus review, 2026-09-08)

Rules unchanged: interpreter `/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python` (PY), no installs, `sim/` and
`docs/DATA.md` only, tests first, no network in tests, do not commit. Work through the items in order.

## A. Tier map (verified against sim/data/cache/tallinn/pois.json)
A1. `emergency=*` fallback currently puts 462 fire_hydrant, 11 defibrillator, plus yes/no/exit/life_ring/
    fire_extinguisher/lifeguard/designated into T0D. New rule: T0D only for emergency in
    {ambulance_station, rescue_station, siren, disaster_help_point, control_centre}; emergency=shelter → T1 kind
    "shelter"; every other emergency=* value → None (not a load). amenity=shelter → None unless shelter_type in
    {civil_defence, bomb_shelter} (then T1 "shelter"). Keep amenity=fire_station/police → T0D.
A2. man_made=mast/tower → T0 kind "telecom" only when tower:type in {communication, radar} or any `communication:*`
    tag exists. tower:type=lighting (85 masts), observation, bell_tower, watchtower → None.
    tower:type=defensive → T0D opaque=True (confirm this is where the 14 opaque sites came from).
A3. Tests in test_tier_map.py: fire_hydrant → None; defibrillator → None; lighting mast → None; communication tower
    → T0 telecom; emergency=shelter → T1; ambulance_station → T0D.

## B. CRITICAL — site→cell assignment is scrambled
B1. overpass.py ~385-394: `cells.sort(...)` runs AFTER `site_assignment` was computed in `all_raw_cells` order, so
    `cell_id_by_index` is permuted: 0 of 1809 sites lie inside their assigned cell. Build `cell_id_by_index` before
    the sort (or sort before `_assign_points_to_cells`). Population is computed pre-sort and is correct — leave it.

## C. HIGH
C1. overpass.py ~305: `tree.nearest(point)` has no distance limit; 513 sites are outside every cell, 257 of them
    > 2 km away (outside Tallinn). Clip the POI query to the union of district polygons; snap to nearest cell only
    within 250 m; drop the rest and log the count.
C2. partition.py ~78: `touches()` is true for corner-touching cells (228/574 edges share zero boundary). Require
    shared boundary length > 50 m in the projected CRS.
C3. Feeder graph is disconnected (Haabersti = its own 20-cell component; Aegna 3). After the exact test, retry
    cross-district adjacency with a 1 m buffer tolerance and verify shared length. Test: Tallinn graph has ≤ 2
    components and Haabersti is connected to the rest.
C4. Overpass failure handling: (a) HTTP 200 with `{"remark": "runtime error: query timed out"}` / truncated
    elements must raise, never cache; (b) when the bbox fallback fires, record the bbox actually used
    (`fetched_bbox` on City) and log it; (c) add `--from-cache` to the CLI so the snapshot rebuilds offline from
    `sim/data/cache/`.
C5. Tests: test_loaders asserts `shape(cell.polygon).covers(Point(s.lon, s.lat))` for every site; test_partition
    adds `box(1,1,2,2)` vs `box(0,0,1,1)` → no edge; unit test for `_assign_points_to_cells` with a point inside,
    on a shared boundary, and 10 km away (dropped).

## D. MEDIUM (S2 depends on these)
D1. Add `id: str` to Battery, PV, Genset, EVCluster.
D2. Add `polygon: dict` to District and load it in `load_city`.
D3. Use `tuple[...]` instead of `list` for site_ids, cell_ids, districts, cells, sites, edges,
    availability_by_hour so frozen models are immutable.
D4. Replace `Cell.centroid` with `centroid_lat` / `centroid_lon` fields (match Site).
D5. Rotating groups: disperse deterministically (group = hash(district_id, cell index) mod 12) instead of row-major
    round-robin; test that adjacent cells share a group < 20 % of the time.
D6. Population regex misses building=yes/dormitory/semidetached_house; include them, log cells clipped at
    MAX_POPULATION_ESTIMATE, calibrate to ≈ 450k city total. If the full-bbox buildings query still fails on all
    mirrors (single attempt, 90 s), keep the fallback and say so.
D7. Move the "linnaosa" district-name filter into per-city config next to CITY_BBOXES.
D8. Split overpass.py (525 lines) into osm_fetch.py, osm_parse.py, snapshot_io.py; keep
    `python -m lumen_sim.data.overpass` working.
D9. Tests for DER models (negative kW rejected, availability_by_hour length 24 and values in [0,1]) and a
    snapshot round-trip test (`_write_snapshot` → `load_city`).
D10. Library `print` → `logging`; `while district_id in seen_ids` → `if`; warn on null district polygon.

## Done when
`--from-cache` rebuild succeeds; `cd sim && PY -m pytest -q` and `PY -m ruff check .` clean; reply to
"Lumen supervisor fable" with: sites per tier and per kind, sites dropped as out-of-city, edge count, graph
components, population total and clipped-cell count, and anything not done.
