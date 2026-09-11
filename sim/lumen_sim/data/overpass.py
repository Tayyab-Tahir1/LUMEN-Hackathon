"""Builds the committed Lumen city snapshot from OSM data (fetched live, or replayed from cache).

Network calls happen only when this module is run as a script (`PY -m lumen_sim.data.overpass
--city tallinn`), and not even then with `--from-cache`; nothing in the test suite hits the
network. Raw Overpass responses are cached under `sim/data/cache/<city>/` (git-ignored); the
derived domain snapshot is written to `sim/data/<city>/` and is committed.
"""

from __future__ import annotations

import argparse
import logging
from typing import Any

import geopandas as gpd
import networkx as nx
import shapely.geometry
import shapely.ops

from lumen_sim.data.osm_fetch import (
    CACHE_DIR,
    build_districts_query,
    build_poi_query,
    fetch_buildings_with_fallback,
    fetch_with_bbox_fallback,
    load_from_cache,
    read_cached_bbox,
)
from lumen_sim.data.osm_parse import parse_building_points, parse_districts, parse_poi_sites
from lumen_sim.data.partition import (
    MAX_POPULATION_DENSITY_PER_KM2,
    assign_group_ids,
    assign_points_to_cells,
    build_edges,
    cap_population_density,
    connect_components,
    grid_partition,
)
from lumen_sim.data.snapshot_io import write_snapshot
from lumen_sim.domain import Cell, City, District, Site

logger = logging.getLogger(__name__)

CITY_BBOXES: dict[str, tuple[float, float, float, float]] = {
    # (min_lon, min_lat, max_lon, max_lat)
    "tallinn": (24.55, 59.35, 24.95, 59.50),
}

# UTM zone used for metre-based grid partitioning and area calculations.
CITY_UTM_EPSG: dict[str, int] = {
    "tallinn": 32635,
}

# Suffix identifying an admin_level=9 relation as an official city district rather than a
# neighbouring municipality's village/borough that happens to intersect the bbox.
DISTRICT_NAME_SUFFIX: dict[str, str] = {
    "tallinn": "linnaosa",
}

MAX_POPULATION_ESTIMATE = 50_000
TARGET_CITY_POPULATION: dict[str, int] = {
    "tallinn": 450_000,
}
SITE_MAX_SNAP_DISTANCE_M = 250.0
DISTRICT_UNION_TOLERANCE_M = 1.0


def _to_projected(geoms: list[Any], epsg: int) -> list[Any]:
    return list(gpd.GeoSeries(geoms, crs="EPSG:4326").to_crs(epsg=epsg))


def _to_wgs84(geoms: list[Any], epsg: int) -> list[Any]:
    return list(gpd.GeoSeries(geoms, crs=epsg).to_crs(epsg=4326))


def _fetch_all_raw(
    city: str, bbox: tuple[float, float, float, float], from_cache: bool
) -> tuple[dict, dict, dict, tuple[float, float, float, float]]:
    cache_dir = CACHE_DIR / city
    districts_cache = cache_dir / "districts.json"
    pois_cache = cache_dir / "pois.json"
    buildings_cache = cache_dir / "residential_buildings.json"

    if from_cache:
        cached_buildings_bbox = read_cached_bbox(buildings_cache)
        if cached_buildings_bbox is None:
            logger.warning(
                "no cached bbox metadata for %s; assuming full bbox %s, which may be wrong if "
                "the original fetch fell back to a smaller bbox",
                buildings_cache,
                bbox,
            )
            cached_buildings_bbox = bbox
        return (
            load_from_cache(districts_cache),
            load_from_cache(pois_cache),
            load_from_cache(buildings_cache),
            cached_buildings_bbox,
        )

    districts_raw, _ = fetch_with_bbox_fallback(build_districts_query, bbox, districts_cache, "districts")
    poi_raw, _ = fetch_with_bbox_fallback(build_poi_query, bbox, pois_cache, "pois")
    buildings_raw, buildings_bbox_used = fetch_buildings_with_fallback(bbox, buildings_cache)
    return districts_raw, poi_raw, buildings_raw, buildings_bbox_used


def build_snapshot(city: str, from_cache: bool = False) -> dict[str, Any]:
    if city not in CITY_BBOXES:
        raise ValueError(f"No bbox configured for city '{city}'")

    bbox = CITY_BBOXES[city]
    epsg = CITY_UTM_EPSG[city]
    name_suffix = DISTRICT_NAME_SUFFIX[city]
    target_population = TARGET_CITY_POPULATION[city]

    districts_raw, poi_raw, buildings_raw, fetched_buildings_bbox = _fetch_all_raw(
        city, bbox, from_cache
    )

    district_tuples = parse_districts(districts_raw, name_suffix)
    if not district_tuples:
        raise RuntimeError("Overpass returned no matching districts for this bbox")

    raw_sites = parse_poi_sites(poi_raw)
    building_points_wgs84 = parse_building_points(buildings_raw)

    district_polys_projected = _to_projected([poly for _, _, poly in district_tuples], epsg)
    site_points_projected = _to_projected(
        [shapely.geometry.Point(s["lon"], s["lat"]) for s in raw_sites], epsg
    )
    building_points_projected = _to_projected(
        [shapely.geometry.Point(lon, lat) for lon, lat in building_points_wgs84], epsg
    )

    # C1: keep only sites that actually fall within the city's own districts. A bbox-based
    # Overpass fetch also returns points from neighbouring municipalities (outside every
    # district polygon); those are not part of this city's twin and must not be force-snapped
    # into whatever cell happens to be nearest.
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
    if dropped_out_of_city:
        logger.info("dropped %d site(s) outside every district (out of city)", dropped_out_of_city)

    all_raw_cells: list[dict[str, Any]] = []
    districts: list[District] = []
    district_polygons_wgs84 = {d_id: poly for d_id, _, poly in district_tuples}
    for (district_id, name, poly_wgs84), projected_poly in zip(
        district_tuples, district_polys_projected, strict=True
    ):
        district_cells = grid_partition(district_id, projected_poly)
        all_raw_cells.extend(district_cells)
        districts.append(
            District(
                id=district_id,
                name=name,
                polygon=shapely.geometry.mapping(poly_wgs84),
                cell_ids=[c["id"] for c in district_cells],
            )
        )

    cell_geoms_projected = [c["polygon"] for c in all_raw_cells]
    cell_polys_wgs84 = _to_wgs84(cell_geoms_projected, epsg)
    cell_centroids_wgs84 = _to_wgs84([c["centroid"] for c in all_raw_cells], epsg)

    building_assignment = assign_points_to_cells(building_points_projected, cell_geoms_projected)
    building_count_by_cell_idx: dict[int, int] = {}
    for idx in building_assignment:
        if idx is not None:
            building_count_by_cell_idx[idx] = building_count_by_cell_idx.get(idx, 0) + 1

    # C1: sites within the city but landing in a dropped sliver/gap between cells still snap to
    # the nearest cell, but only within a short distance -- otherwise they're dropped and counted
    # rather than silently attached to an arbitrarily distant cell.
    site_assignment = assign_points_to_cells(
        in_city_site_points, cell_geoms_projected, max_snap_distance_m=SITE_MAX_SNAP_DISTANCE_M
    )
    dropped_unassignable = sum(1 for idx in site_assignment if idx is None)
    if dropped_unassignable:
        logger.warning(
            "dropped %d in-city site(s) with no cell within %.0fm",
            dropped_unassignable,
            SITE_MAX_SNAP_DISTANCE_M,
        )

    # D6: calibrate the flat per-building population multiplier so the city total lands on the
    # documented target regardless of how many buildings the Overpass query actually returned
    # (which varies with mirror/bbox-fallback luck) -- see docs/DATA.md.
    total_building_count = sum(building_count_by_cell_idx.values())
    calibration = (target_population / total_building_count) if total_building_count else 0.0

    # D-density: a cell's raw building-derived estimate can occasionally land at an implausible
    # density purely from where the sampled building points fell; redistribute any excess above
    # MAX_POPULATION_DENSITY_PER_KM2 to other cells in the same district before the absolute
    # MAX_POPULATION_ESTIMATE backstop below -- see docs/DATA.md.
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
    if density_capped_cell_count:
        logger.info(
            "%d cell(s) capped at %.0f people/km2 and redistributed within their district",
            density_capped_cell_count,
            MAX_POPULATION_DENSITY_PER_KM2,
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
    if clipped_cell_count:
        logger.info(
            "%d cell(s) clipped at MAX_POPULATION_ESTIMATE=%d", clipped_cell_count, MAX_POPULATION_ESTIMATE
        )

    cells.sort(key=lambda c: c.id)
    cells = assign_group_ids(cells)

    # B: cell_id_by_index must be built from the same (sorted, grouped) cell order that
    # site_assignment's indices refer to -- site_assignment was computed against
    # cell_geoms_projected, which is in all_raw_cells order, NOT the post-sort order. Re-derive a
    # projected-geometry lookup keyed by cell id so both orders can be reconciled safely.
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

    city_obj = City(
        id=city,
        name=city.title(),
        bbox=bbox,
        districts=districts,
        cells=cells,
        sites=sites,
        edges=edges,
        fetched_bbox=fetched_buildings_bbox,
    )
    write_snapshot(city_obj, district_polygons_wgs84)

    charger_count = sum(1 for s in sites if s.kind == "charger")
    tier_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    for s in sites:
        tier_counts[s.tier.value] = tier_counts.get(s.tier.value, 0) + 1
        kind_counts[s.kind] = kind_counts.get(s.kind, 0) + 1

    graph = nx.Graph()
    graph.add_nodes_from(cell_ids_final)
    graph.add_edges_from((e.a, e.b) for e in edges)
    component_count = nx.number_connected_components(graph)

    return {
        "districts": len(districts),
        "cells": len(cells),
        "sites": len(sites),
        "chargers": charger_count,
        "sites_per_tier": tier_counts,
        "sites_per_kind": kind_counts,
        "edges": len(edges),
        "graph_components": component_count,
        "sites_dropped_out_of_city": dropped_out_of_city,
        "sites_dropped_unassignable": dropped_unassignable,
        "population_total": sum(c.population_estimate for c in cells),
        "population_clipped_cells": clipped_cell_count,
        "population_density_capped_cells": density_capped_cell_count,
        "fetched_buildings_bbox": fetched_buildings_bbox,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a committed Lumen city snapshot from OSM data.")
    parser.add_argument("--city", required=True, choices=sorted(CITY_BBOXES), help="City to fetch")
    parser.add_argument(
        "--from-cache",
        action="store_true",
        help="Rebuild from previously cached raw Overpass responses; no network calls.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="[%(name)s] %(message)s")

    summary = build_snapshot(args.city, from_cache=args.from_cache)
    print(f"Snapshot built for {args.city}{' (from cache)' if args.from_cache else ''}:")
    print(f"  districts: {summary['districts']}")
    print(f"  cells: {summary['cells']}")
    print(f"  edges: {summary['edges']} (graph components: {summary['graph_components']})")
    print(f"  sites: {summary['sites']} (chargers: {summary['chargers']})")
    print(f"  sites per tier: {summary['sites_per_tier']}")
    print(f"  sites per kind: {summary['sites_per_kind']}")
    print(f"  sites dropped out-of-city: {summary['sites_dropped_out_of_city']}")
    dropped_unassignable = summary["sites_dropped_unassignable"]
    snap_m = SITE_MAX_SNAP_DISTANCE_M
    print(f"  sites dropped unassignable (>{snap_m:.0f}m from any cell): {dropped_unassignable}")
    population_total = summary["population_total"]
    clipped_cells = summary["population_clipped_cells"]
    density_capped = summary["population_density_capped_cells"]
    print(
        f"  population total: {population_total} "
        f"(clipped cells: {clipped_cells}, density-capped: {density_capped})"
    )
    print(f"  buildings fetch used bbox: {summary['fetched_buildings_bbox']}")


if __name__ == "__main__":
    main()
