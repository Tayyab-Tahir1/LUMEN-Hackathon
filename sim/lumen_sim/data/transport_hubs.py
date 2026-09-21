"""Incremental transport-hub fetch (docs/API.md "Transport hubs in the site registry",
docs/PLAN.md §6.9's defensive-framing decision, S5 progress log's "transport hubs join the site
registry in S8" decision): adds the new OSM-derived transport-hub sites (airport, port,
rail_station, bus, tram_depot) onto the **committed** Tallinn snapshot without re-running the full
`overpass.build_snapshot` pipeline -- every existing cell id, population figure and site id stays
exactly as documented in docs/PROGRESS.md; only new `Site` rows are added and their host cells'
`site_ids` updated.

Real OSM tags used (verified live against Tallinn data, docs/API.md's table): `aeroway=aerodrome`
(Lennart Meri), `amenity=ferry_terminal` (Port of Tallinn A/B/D terminals), `railway=station`
(Balti jaam, Ülemiste, ...), `amenity=bus_station` (bus terminal), and `depot=tram` -- **not**
`landuse=depot`, which does not exist in Tallinn's OSM data; Tallinn's real tram depots
("Kopli trammidepoo", "Pärnu maantee trammidepoo") carry `landuse=industrial` + `depot=tram`, and
`depot=tram` alone is the specific, unambiguous identifying tag (`depot=trolleybus` marks the
Paldiski mnt trolleybus depot, which must not be misclassified as a tram depot).
"""

from __future__ import annotations

import logging
from typing import Any

import geopandas as gpd
import shapely.geometry

from lumen_sim.data.osm_fetch import (
    CACHE_DIR,
    OVERPASS_QUERY_TIMEOUT_S,
    fetch_with_bbox_fallback,
    load_from_cache,
)
from lumen_sim.data.osm_parse import parse_poi_sites
from lumen_sim.data.overpass import CITY_BBOXES, CITY_UTM_EPSG, SITE_MAX_SNAP_DISTANCE_M
from lumen_sim.data.partition import assign_points_to_cells
from lumen_sim.data.snapshot_io import write_snapshot
from lumen_sim.domain import City, Site

logger = logging.getLogger(__name__)

TRANSPORT_KINDS = frozenset({"airport", "port", "unnamed_pier", "rail_station", "bus", "tram_depot"})

TRANSPORT_TAGS: list[tuple[str, str]] = [
    ("aeroway", "aerodrome"),
    ("amenity", "ferry_terminal"),
    ("railway", "station"),
    ("amenity", "bus_station"),
    ("depot", "tram"),
]


def _bbox_str(bbox: tuple[float, float, float, float]) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    return f"{min_lat},{min_lon},{max_lat},{max_lon}"


def build_transport_query(bbox: tuple[float, float, float, float]) -> str:
    bbox_str = _bbox_str(bbox)
    clauses = "\n".join(
        f'  node["{key}"="{value}"]({bbox_str});\n'
        f'  way["{key}"="{value}"]({bbox_str});\n'
        f'  relation["{key}"="{value}"]({bbox_str});'
        for key, value in TRANSPORT_TAGS
    )
    return f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];\n(\n{clauses}\n);\nout center tags;"


def _to_projected(geoms: list[Any], epsg: int) -> list[Any]:
    return list(gpd.GeoSeries(geoms, crs="EPSG:4326").to_crs(epsg=epsg))


def merge_transport_sites(
    city: City, raw_response: dict[str, Any], epsg: int
) -> tuple[City, dict[str, Any]]:
    """Pure merge step (no network, no disk I/O): classifies `raw_response`'s elements and splits
    them three ways by OSM-derived site id -- new (not in `city.sites` yet, snapped onto `city`'s
    **existing** cell geometry), reclassify (the id already exists but under a stale non-transport
    `kind` -- e.g. Tallinn's two real tram depot ways, `osm-way-1175980900`/`-1175980901`, were
    already present as generic `kind="industrial"` sites from the original pipeline's pre-existing
    `landuse=industrial` POI tag, fetched again here now that `depot=tram` also matches them; this
    branch updates that site's `kind`/`tier`/`name` **in place**, same `cell_id`/`lat`/`lon`,
    rather than silently leaving it misclassified), and already-present (the id exists and already
    has this transport kind -- a true no-op rerun). Never touches `city.districts`/`city.edges`,
    and every existing cell's `population_estimate`/`group_id`/etc. is unchanged -- only
    `site_ids` grows for a cell that gained a brand-new site (a reclassified site keeps its
    existing `cell_id`, so no cell's `site_ids` changes for it)."""
    raw_sites = parse_poi_sites(raw_response)
    transport_sites = [s for s in raw_sites if s["kind"] in TRANSPORT_KINDS]

    existing_by_id = {s.id: s for s in city.sites}
    new_raw = [s for s in transport_sites if s["id"] not in existing_by_id]
    to_reclassify = [
        s for s in transport_sites
        if s["id"] in existing_by_id and existing_by_id[s["id"]].kind != s["kind"]
    ]
    already_present = sum(
        1 for s in transport_sites
        if s["id"] in existing_by_id and existing_by_id[s["id"]].kind == s["kind"]
    )

    cell_geoms_projected = _to_projected(
        [shapely.geometry.shape(c.polygon) for c in city.cells], epsg
    )
    site_points_projected = _to_projected(
        [shapely.geometry.Point(s["lon"], s["lat"]) for s in new_raw], epsg
    )
    assignment = assign_points_to_cells(
        site_points_projected, cell_geoms_projected, max_snap_distance_m=SITE_MAX_SNAP_DISTANCE_M
    )

    site_ids_by_cell: dict[str, list[str]] = {c.id: list(c.site_ids) for c in city.cells}
    new_sites: list[Site] = []
    dropped_unassignable = 0
    for raw_site, cell_idx in zip(new_raw, assignment, strict=True):
        if cell_idx is None:
            dropped_unassignable += 1
            logger.warning(
                "dropped transport site %s ('%s'): no cell within %.0fm",
                raw_site["id"], raw_site["name"], SITE_MAX_SNAP_DISTANCE_M,
            )
            continue
        cell_id = city.cells[cell_idx].id
        site = Site(
            id=raw_site["id"], name=raw_site["name"], tier=raw_site["tier"], kind=raw_site["kind"],
            lat=raw_site["lat"], lon=raw_site["lon"], cell_id=cell_id, opaque=raw_site["opaque"],
        )
        new_sites.append(site)
        site_ids_by_cell[cell_id].append(site.id)

    reclassified_kind_counts: dict[str, int] = {}
    reclassified_by_id: dict[str, Site] = {}
    for raw_site in to_reclassify:
        old = existing_by_id[raw_site["id"]]
        reclassified_by_id[old.id] = old.model_copy(
            update={"kind": raw_site["kind"], "tier": raw_site["tier"], "name": raw_site["name"]}
        )
        reclassified_kind_counts[raw_site["kind"]] = reclassified_kind_counts.get(raw_site["kind"], 0) + 1
        logger.info(
            "reclassified transport site %s ('%s'): kind %r -> %r",
            old.id, raw_site["name"], old.kind, raw_site["kind"],
        )

    updated_cells = tuple(
        c.model_copy(update={"site_ids": tuple(site_ids_by_cell[c.id])}) for c in city.cells
    )
    updated_sites = tuple(reclassified_by_id.get(s.id, s) for s in city.sites) + tuple(new_sites)
    updated_city = city.model_copy(update={"sites": updated_sites, "cells": updated_cells})

    kind_counts: dict[str, int] = {}
    for s in new_sites:
        kind_counts[s.kind] = kind_counts.get(s.kind, 0) + 1

    report = {
        "fetched": len(transport_sites), "already_present": already_present, "added": len(new_sites),
        "reclassified": len(to_reclassify), "dropped_unassignable": dropped_unassignable,
        "sites_per_kind": kind_counts, "reclassified_per_kind": reclassified_kind_counts,
    }
    return updated_city, report


def add_transport_hubs(city: City, *, from_cache: bool = False) -> dict[str, Any]:
    """Fetches (or replays from `sim/data/cache/<city>/transport_hubs.json`) the transport-hub POI
    query, merges the result onto `city`, and **writes** the updated committed snapshot -- the only
    function in this module with side effects (network + disk); `merge_transport_sites` is the pure
    core. `city.id` must be a known `overpass.CITY_BBOXES`/`CITY_UTM_EPSG` entry."""
    if city.id not in CITY_BBOXES or city.id not in CITY_UTM_EPSG:
        raise ValueError(f"no bbox/EPSG configured for city '{city.id}'")
    epsg = CITY_UTM_EPSG[city.id]
    bbox = CITY_BBOXES[city.id]
    cache_path = CACHE_DIR / city.id / "transport_hubs.json"

    if from_cache:
        raw = load_from_cache(cache_path)
    else:
        raw, _ = fetch_with_bbox_fallback(build_transport_query, bbox, cache_path, "transport_hubs")

    updated_city, report = merge_transport_sites(city, raw, epsg)

    district_polygons_wgs84 = {
        d.id: shapely.geometry.shape(d.polygon) for d in city.districts if d.polygon is not None
    }
    write_snapshot(updated_city, district_polygons_wgs84)
    return report
