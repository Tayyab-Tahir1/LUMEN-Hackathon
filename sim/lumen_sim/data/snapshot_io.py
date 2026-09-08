"""Writes the committed city snapshot (GeoJSON + JSON) that `lumen_sim.data.loaders` reads back."""

import json
from typing import Any

import shapely.geometry

from lumen_sim.data.osm_fetch import SIM_ROOT
from lumen_sim.domain import City

SNAPSHOT_DIR = SIM_ROOT / "data"


def write_snapshot(
    city: City, district_polygons_wgs84: dict[str, shapely.geometry.base.BaseGeometry]
) -> None:
    city_dir = SNAPSHOT_DIR / city.id
    city_dir.mkdir(parents=True, exist_ok=True)

    districts_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": shapely.geometry.mapping(district_polygons_wgs84[d.id])
                if d.id in district_polygons_wgs84
                else None,
                "properties": {"id": d.id, "name": d.name, "cell_ids": list(d.cell_ids)},
            }
            for d in city.districts
        ],
    }
    cells_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": c.polygon,
                "properties": {
                    "id": c.id,
                    "district_id": c.district_id,
                    "group_id": c.group_id,
                    "centroid_lat": c.centroid_lat,
                    "centroid_lon": c.centroid_lon,
                    "population_estimate": c.population_estimate,
                    "breaker_closed": c.breaker_closed,
                    "energised": c.energised,
                    "site_ids": list(c.site_ids),
                },
            }
            for c in city.cells
        ],
    }
    sites_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [s.lon, s.lat]},
                "properties": {
                    "id": s.id,
                    "name": s.name,
                    "tier": s.tier.value,
                    "kind": s.kind,
                    "cell_id": s.cell_id,
                    "floor_area_m2": s.floor_area_m2,
                    "backup_genset_kw": s.backup_genset_kw,
                    "backup_fuel_hours": s.backup_fuel_hours,
                    "opaque": s.opaque,
                },
            }
            for s in city.sites
        ],
    }
    edges_raw = [
        {"a": e.a, "b": e.b, "cap_kw": e.cap_kw, "energised": e.energised} for e in city.edges
    ]
    city_meta: dict[str, Any] = {"id": city.id, "name": city.name, "bbox": list(city.bbox)}
    if city.fetched_bbox is not None:
        city_meta["fetched_bbox"] = list(city.fetched_bbox)

    (city_dir / "districts.geojson").write_text(json.dumps(districts_fc))
    (city_dir / "cells.geojson").write_text(json.dumps(cells_fc))
    (city_dir / "sites.geojson").write_text(json.dumps(sites_fc))
    (city_dir / "edges.json").write_text(json.dumps(edges_raw))
    (city_dir / "city.json").write_text(json.dumps(city_meta))
