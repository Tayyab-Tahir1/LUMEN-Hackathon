"""Generalised city-pack builder: the same OSM -> snapshot pipeline as
`lumen_sim.data.overpass.build_snapshot` (fetch -> parse -> partition -> tier -> assign -> write),
parameterised by bbox/EPSG/admin-level/population instead of that module's Tallinn-only dicts, so a
new city needs no edit to it -- see docs/briefs/S8-lumen-pilot.md.

Reuses (does not fork) `osm_fetch`, `osm_parse`, `partition`, `snapshot_io.write_snapshot` and the
`domain` models exactly as `overpass.build_snapshot` does. The only new logic is: the area-scoped
district/POI queries in `citypack.queries` (Tallinn's bbox + name-suffix filter does not generalise
to a city without a common district-name suffix), the `--offline-fixture` path (`citypack.fixtures`),
and city.json's `timezone`/`tso` fields, appended in a second write after `write_snapshot` runs
since the committed `City` domain model has no such fields (see `_patch_city_meta`).

`lumen_sim.data.overpass.build_snapshot` itself is not called from here and is not edited -- its
per-city module-level dicts (`CITY_BBOXES` etc.) are exactly the thing this module replaces with
function arguments.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import geopandas as gpd
import networkx as nx
import shapely.geometry
import shapely.ops

from lumen_sim.citypack import fixtures
from lumen_sim.citypack.queries import (
    build_area_districts_query,
    build_area_poi_query,
    build_bbox_districts_query,
)
from lumen_sim.data.osm_fetch import (
    CACHE_DIR,
    fetch_buildings_with_fallback,
    fetch_with_bbox_fallback,
    load_from_cache,
    read_cached_bbox,
)
from lumen_sim.data.osm_parse import parse_building_points, parse_districts, parse_poi_sites
from lumen_sim.data.partition import (
    assign_group_ids,
    assign_points_to_cells,
    build_edges,
    cap_population_density,
    connect_components,
    grid_partition,
)
from lumen_sim.data.snapshot_io import SNAPSHOT_DIR, write_snapshot
from lumen_sim.domain import Cell, City, District, Site

logger = logging.getLogger(__name__)

MAX_POPULATION_ESTIMATE = 50_000
SITE_MAX_SNAP_DISTANCE_M = 250.0
DISTRICT_UNION_TOLERANCE_M = 1.0
MUNICIPALITY_ADMIN_LEVEL = 8  # the municipality-boundary relation districts are scoped inside


def _to_projected(geoms: list[Any], epsg: int) -> list[Any]:
    return list(gpd.GeoSeries(geoms, crs="EPSG:4326").to_crs(epsg=epsg))


def _to_wgs84(geoms: list[Any], epsg: int) -> list[Any]:
    return list(gpd.GeoSeries(geoms, crs=epsg).to_crs(epsg=4326))


def _check_area_name_matches(districts_raw: dict, requested_name: str) -> str | None:
    """`build_area_districts_query`'s `.city out tags;` line emits the resolved `is_in()` area as a
    `type: "area"` element (harmless to `parse_districts`, which only looks at `type == "relation"`
    elements). Compares its `name` tag against the requested city name so a bbox centred just
    inside the wrong municipality's boundary (a typo'd bbox, or a bbox that straddles two
    municipalities) is reported instead of silently producing another city's districts/POIs."""
    for element in districts_raw.get("elements", []):
        if element.get("type") == "area":
            area_name = element.get("tags", {}).get("name", "")
            if area_name and requested_name.lower() not in area_name.lower():
                return (
                    f"area-scoped query resolved to '{area_name}', not '{requested_name}' -- "
                    "verify the bbox centre sits inside the intended municipality"
                )
            return None
    return None


def _split_bbox_into_tiles(
    bbox: tuple[float, float, float, float],
) -> list[tuple[float, float, float, float]]:
    min_lon, min_lat, max_lon, max_lat = bbox
    mid_lon, mid_lat = (min_lon + max_lon) / 2, (min_lat + max_lat) / 2
    return [
        (min_lon, min_lat, mid_lon, mid_lat),
        (mid_lon, min_lat, max_lon, mid_lat),
        (min_lon, mid_lat, mid_lon, max_lat),
        (mid_lon, mid_lat, max_lon, max_lat),
    ]


def _fetch_buildings_tiled(
    cache_dir: Any, bbox: tuple[float, float, float, float]
) -> tuple[dict[str, Any], bool]:
    """Recovery path when `fetch_buildings_with_fallback` shrinks the buildings bbox (fix round 1
    item 7): Overpass mirrors sometimes reject one large buildings query but accept four smaller
    ones covering the same area. Re-fetches per-quadrant (reusing `fetch_buildings_with_fallback`
    unmodified, one call per tile) instead of accepting a shrunk bbox that calibrates population
    onto a fraction of the city -- Valencia's single shrunk-bbox fetch left 70 of 133 cells at
    population 0 because most of the city fell outside the smaller bbox used for calibration.

    Returns whether any individual tile itself still had to shrink (all four mirrors rejected even
    the quartered bbox) -- coverage is then still partial within that one quadrant, worth a warning
    even though the overall requested bbox was nominally satisfied."""
    all_elements: list[dict[str, Any]] = []
    any_tile_shrunk = False
    for i, tile in enumerate(_split_bbox_into_tiles(bbox)):
        tile_cache = cache_dir / f"residential_buildings_tile{i}.json"
        tile_data, tile_bbox_used = fetch_buildings_with_fallback(tile, tile_cache)
        all_elements.extend(tile_data.get("elements", []))
        any_tile_shrunk = any_tile_shrunk or tile_bbox_used != tile
    return {"elements": all_elements}, any_tile_shrunk


def _fetch_all_raw(
    city_id: str,
    name: str,
    bbox: tuple[float, float, float, float],
    admin_level: int,
    municipality_admin_level: int,
    from_cache: bool,
    offline_fixture: bool,
) -> tuple[dict, dict, dict, tuple[float, float, float, float], list[str]]:
    warnings: list[str] = []
    if offline_fixture:
        districts_raw, poi_raw, buildings_raw = fixtures.synthetic_raw(bbox)
        return districts_raw, poi_raw, buildings_raw, bbox, warnings

    cache_dir = CACHE_DIR / city_id
    districts_cache = cache_dir / "districts.json"
    fallback_cache = cache_dir / "districts_bbox_fallback.json"
    pois_cache = cache_dir / "pois.json"
    buildings_cache = cache_dir / "residential_buildings.json"

    if from_cache:
        cached_buildings_bbox = read_cached_bbox(buildings_cache) or bbox
        districts_raw = load_from_cache(districts_cache)
        if not districts_raw.get("elements") and fallback_cache.exists():
            districts_raw = load_from_cache(fallback_cache)
        return (
            districts_raw,
            load_from_cache(pois_cache),
            load_from_cache(buildings_cache),
            cached_buildings_bbox,
            warnings,
        )

    districts_raw, _ = fetch_with_bbox_fallback(
        lambda b: build_area_districts_query(b, admin_level, municipality_admin_level),
        bbox,
        districts_cache,
        "districts",
    )
    area_name_warning = _check_area_name_matches(districts_raw, name)
    if area_name_warning:
        warnings.append(area_name_warning)
    if not districts_raw.get("elements"):
        warnings.append(
            f"area-scoped district query returned 0 relations for '{name}'; retried with a plain "
            "bbox query (no municipality filter) -- verify district set/names manually"
        )
        districts_raw, _ = fetch_with_bbox_fallback(
            lambda b: build_bbox_districts_query(b, admin_level),
            bbox,
            fallback_cache,
            "districts (bbox fallback)",
        )

    poi_raw, _ = fetch_with_bbox_fallback(
        lambda b: build_area_poi_query(b, municipality_admin_level), bbox, pois_cache, "pois"
    )
    buildings_raw, buildings_bbox_used = fetch_buildings_with_fallback(bbox, buildings_cache)
    if buildings_bbox_used != bbox:
        warnings.append(
            f"buildings bbox shrunk from the requested {bbox} to {buildings_bbox_used}; "
            "retried as 4 tiles covering the full requested extent"
        )
        buildings_raw, any_tile_shrunk = _fetch_buildings_tiled(cache_dir, bbox)
        buildings_bbox_used = bbox
        if any_tile_shrunk:
            warnings.append(
                "at least one buildings tile still had to shrink after every mirror rejected its "
                "full quadrant -- population calibration may still under-cover part of the city; "
                "consider a manual re-run later or a finer tile split"
            )
    return districts_raw, poi_raw, buildings_raw, buildings_bbox_used, warnings


def build_city_pack(
    city_id: str,
    name: str,
    bbox: tuple[float, float, float, float],
    epsg: int,
    *,
    target_population: int,
    admin_level: int = 9,
    municipality_admin_level: int = MUNICIPALITY_ADMIN_LEVEL,
    district_name_suffix: str = "",
    timezone: str = "UTC",
    tso: str | None = None,
    climate: dict[str, Any] | None = None,
    energy_system: dict[str, Any] | None = None,
    from_cache: bool = False,
    offline_fixture: bool = False,
) -> dict[str, Any]:
    """Builds and writes `sim/data/<city_id>/{city,districts,cells,sites,edges}` for any city.

    Mirrors `overpass.build_snapshot` step for step (same tiering, grid partitioning,
    population-density cap, and site-assignment rules -- see docs/DATA.md), scoping districts/POIs
    to the named municipality's OSM boundary (`citypack.queries`) instead of a bbox + name-suffix
    filter, which does not generalise past Tallinn's "linnaosa" suffix.
    """
    districts_raw, poi_raw, buildings_raw, fetched_buildings_bbox, warnings = _fetch_all_raw(
        city_id, name, bbox, admin_level, municipality_admin_level, from_cache, offline_fixture
    )

    district_tuples = parse_districts(districts_raw, district_name_suffix)
    if not district_tuples:
        raise RuntimeError(
            f"no districts parsed for '{name}' at admin_level={admin_level} (area filter and bbox "
            "fallback both empty, or every relation lacked a usable polygon)"
        )

    raw_sites = parse_poi_sites(poi_raw)
    building_points_wgs84 = parse_building_points(buildings_raw)

    district_polys_projected = _to_projected([poly for _, _, poly in district_tuples], epsg)
    site_points_projected = _to_projected(
        [shapely.geometry.Point(s["lon"], s["lat"]) for s in raw_sites], epsg
    )
    building_points_projected = _to_projected(
        [shapely.geometry.Point(lon, lat) for lon, lat in building_points_wgs84], epsg
    )

    district_union_projected = shapely.ops.unary_union(district_polys_projected)
    in_city_sites: list[dict[str, Any]] = []
    in_city_site_points: list[shapely.geometry.Point] = []
    dropped_out_of_city = 0
    for site, point in zip(raw_sites, site_points_projected, strict=True):
        if district_union_projected.distance(point) <= DISTRICT_UNION_TOLERANCE_M:
            in_city_sites.append(site)
            in_city_site_points.append(point)
        else:
            dropped_out_of_city += 1

    all_raw_cells: list[dict[str, Any]] = []
    districts: list[District] = []
    district_polygons_wgs84 = {d_id: poly for d_id, _, poly in district_tuples}
    for (district_id, dname, poly_wgs84), projected_poly in zip(
        district_tuples, district_polys_projected, strict=True
    ):
        district_cells = grid_partition(district_id, projected_poly)
        all_raw_cells.extend(district_cells)
        districts.append(
            District(
                id=district_id,
                name=dname,
                polygon=shapely.geometry.mapping(poly_wgs84),
                cell_ids=[c["id"] for c in district_cells],
            )
        )

    if not all_raw_cells:
        raise RuntimeError(f"no cells produced for '{name}' -- every district polygon was too small")

    cell_geoms_projected = [c["polygon"] for c in all_raw_cells]
    cell_polys_wgs84 = _to_wgs84(cell_geoms_projected, epsg)
    cell_centroids_wgs84 = _to_wgs84([c["centroid"] for c in all_raw_cells], epsg)

    building_assignment = assign_points_to_cells(building_points_projected, cell_geoms_projected)
    building_count_by_cell_idx: dict[int, int] = {}
    for idx in building_assignment:
        if idx is not None:
            building_count_by_cell_idx[idx] = building_count_by_cell_idx.get(idx, 0) + 1

    site_assignment = assign_points_to_cells(
        in_city_site_points, cell_geoms_projected, max_snap_distance_m=SITE_MAX_SNAP_DISTANCE_M
    )
    dropped_unassignable = sum(1 for idx in site_assignment if idx is None)

    total_building_count = sum(building_count_by_cell_idx.values())
    if total_building_count == 0:
        warnings.append("no residential buildings matched; population_estimate is 0 for every cell")
    calibration = (target_population / total_building_count) if total_building_count else 0.0

    raw_populations = [
        round(building_count_by_cell_idx.get(i, 0) * calibration) for i in range(len(all_raw_cells))
    ]
    density_capped_populations = cap_population_density(
        raw_populations,
        areas_km2=[c["area_km2"] for c in all_raw_cells],
        district_ids=[c["district_id"] for c in all_raw_cells],
    )
    density_capped_cell_count = sum(
        1
        for before, after in zip(raw_populations, density_capped_populations, strict=True)
        if after != before
    )

    cells: list[Cell] = []
    clipped_cell_count = 0
    for i, raw_cell in enumerate(all_raw_cells):
        population = density_capped_populations[i]
        if population > MAX_POPULATION_ESTIMATE:
            clipped_cell_count += 1
            population = MAX_POPULATION_ESTIMATE
        centroid = cell_centroids_wgs84[i]
        cells.append(
            Cell(
                id=raw_cell["id"],
                district_id=raw_cell["district_id"],
                group_id="0.0",
                polygon=shapely.geometry.mapping(cell_polys_wgs84[i]),
                centroid_lat=centroid.y,
                centroid_lon=centroid.x,
                population_estimate=population,
                breaker_closed=True,
                energised=True,
                site_ids=[],
            )
        )

    cells.sort(key=lambda c: c.id)
    cells = assign_group_ids(cells)

    projected_geom_by_id = {raw_cell["id"]: raw_cell["polygon"] for raw_cell in all_raw_cells}
    raw_cell_id_by_index = [raw_cell["id"] for raw_cell in all_raw_cells]

    sites: list[Site] = []
    site_ids_by_cell: dict[str, list[str]] = {c.id: [] for c in cells}
    for raw_site, cell_idx in zip(in_city_sites, site_assignment, strict=True):
        if cell_idx is None:
            continue
        cell_id = raw_cell_id_by_index[cell_idx]
        site = Site(
            id=raw_site["id"],
            name=raw_site["name"],
            tier=raw_site["tier"],
            kind=raw_site["kind"],
            lat=raw_site["lat"],
            lon=raw_site["lon"],
            cell_id=cell_id,
            opaque=raw_site["opaque"],
        )
        sites.append(site)
        site_ids_by_cell[cell_id].append(site.id)

    cells = [c.model_copy(update={"site_ids": site_ids_by_cell[c.id]}) for c in cells]

    cell_ids_final = [c.id for c in cells]
    geometries_final = [projected_geom_by_id[cid] for cid in cell_ids_final]
    edges = build_edges(cell_ids_final, geometries_final)
    edges = connect_components(cell_ids_final, geometries_final, edges)

    zero_population_cells = sum(1 for c in cells if c.population_estimate == 0)
    if cells and zero_population_cells / len(cells) > 0.2:
        warnings.append(
            f"{zero_population_cells} of {len(cells)} cells have population_estimate=0 -- likely "
            "incomplete buildings coverage (a shrunk/partial buildings fetch); population-weighted "
            "KPIs will under-count those cells regardless of fetch path"
        )

    if not any(s.tier.value in ("T0", "T0D") for s in sites):
        warnings.append("no T0/T0-D critical site found (e.g. no hospital/water works in OSM for this bbox)")

    city_obj = City(
        id=city_id,
        name=name,
        bbox=bbox,
        districts=districts,
        cells=cells,
        sites=sites,
        edges=edges,
        fetched_bbox=fetched_buildings_bbox,
    )
    write_snapshot(city_obj, district_polygons_wgs84)
    _patch_city_meta(
        city_id, timezone=timezone, tso=tso, admin_level=admin_level,
        climate=climate, energy_system=energy_system,
    )

    charger_count = sum(1 for s in sites if s.kind == "charger")
    tier_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    for s in sites:
        tier_counts[s.tier.value] = tier_counts.get(s.tier.value, 0) + 1
        kind_counts[s.kind] = kind_counts.get(s.kind, 0) + 1

    graph = nx.Graph()
    graph.add_nodes_from(cell_ids_final)
    graph.add_edges_from((e.a, e.b) for e in edges)
    graph_components = nx.number_connected_components(graph)
    if graph_components > 1:
        warnings.append(
            f"feeder graph not fully connected: {graph_components} components "
            "(a genuinely separate area, e.g. an island, or a real gap in the OSM cell grid -- "
            "not fixed automatically, see docs/DATA.md's connect_components note)"
        )

    return {
        "city_id": city_id,
        "name": name,
        "districts": len(districts),
        "cells": len(cells),
        "sites": len(sites),
        "chargers": charger_count,
        "sites_per_tier": tier_counts,
        "sites_per_kind": kind_counts,
        "edges": len(edges),
        "graph_components": graph_components,
        "sites_dropped_out_of_city": dropped_out_of_city,
        "sites_dropped_unassignable": dropped_unassignable,
        "population_total": sum(c.population_estimate for c in cells),
        "population_clipped_cells": clipped_cell_count,
        "population_density_capped_cells": density_capped_cell_count,
        "fetched_buildings_bbox": fetched_buildings_bbox,
        "warnings": warnings,
    }


def _patch_city_meta(
    city_id: str, *, timezone: str, tso: str | None, admin_level: int,
    climate: dict[str, Any] | None = None, energy_system: dict[str, Any] | None = None,
) -> None:
    """Adds pilot-specific fields to the committed `city.json` after `write_snapshot` runs.

    `write_snapshot`/`loaders.load_city` only read specific known keys (id/name/bbox/fetched_bbox),
    so extra keys here are inert to the existing pipeline -- this avoids editing `domain.City` or
    `snapshot_io.write_snapshot` just to carry pilot-only fields. `climate`/`energy_system` (S8
    pilot round 3, docs/briefs/S8-pilot-scenarios.md item 1) are written as `{}` rather than
    omitted when not given, so `city_meta(city_id).get("climate", {})` always returns a dict, never
    `None`, for a caller that does not special-case a missing key.
    """
    meta_path = SNAPSHOT_DIR / city_id / "city.json"
    meta = json.loads(meta_path.read_text())
    meta["timezone"] = timezone
    meta["tso"] = tso
    meta["admin_level"] = admin_level
    meta["climate"] = climate or {}
    meta["energy_system"] = energy_system or {}
    meta_path.write_text(json.dumps(meta))
