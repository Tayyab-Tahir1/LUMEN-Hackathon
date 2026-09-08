"""Loads a committed city snapshot from `sim/data/<city>/` into domain objects. No network calls."""

import json

from lumen_sim.data.snapshot_io import SNAPSHOT_DIR
from lumen_sim.domain import Cell, City, District, FeederEdge, Site, Tier


def load_city(city: str) -> City:
    """Loads `City` from its committed GeoJSON/JSON snapshot. Raises FileNotFoundError if missing."""
    city_dir = SNAPSHOT_DIR / city
    city_json_path = city_dir / "city.json"
    if not city_json_path.exists():
        raise FileNotFoundError(f"No committed snapshot for city '{city}' at {city_dir}")

    meta = json.loads(city_json_path.read_text())
    districts_fc = json.loads((city_dir / "districts.geojson").read_text())
    cells_fc = json.loads((city_dir / "cells.geojson").read_text())
    sites_fc = json.loads((city_dir / "sites.geojson").read_text())
    edges_raw = json.loads((city_dir / "edges.json").read_text())

    districts = [
        District(
            id=f["properties"]["id"],
            name=f["properties"]["name"],
            polygon=f["geometry"],
            cell_ids=f["properties"]["cell_ids"],
        )
        for f in districts_fc["features"]
    ]
    cells = [
        Cell(
            id=f["properties"]["id"],
            district_id=f["properties"]["district_id"],
            group_id=f["properties"]["group_id"],
            polygon=f["geometry"],
            centroid_lat=f["properties"]["centroid_lat"],
            centroid_lon=f["properties"]["centroid_lon"],
            population_estimate=f["properties"]["population_estimate"],
            breaker_closed=f["properties"]["breaker_closed"],
            energised=f["properties"]["energised"],
            site_ids=f["properties"]["site_ids"],
        )
        for f in cells_fc["features"]
    ]
    sites = [
        Site(
            id=f["properties"]["id"],
            name=f["properties"]["name"],
            tier=Tier(f["properties"]["tier"]),
            kind=f["properties"]["kind"],
            lon=f["geometry"]["coordinates"][0],
            lat=f["geometry"]["coordinates"][1],
            cell_id=f["properties"]["cell_id"],
            floor_area_m2=f["properties"].get("floor_area_m2"),
            backup_genset_kw=f["properties"].get("backup_genset_kw"),
            backup_fuel_hours=f["properties"].get("backup_fuel_hours"),
            opaque=f["properties"].get("opaque", False),
        )
        for f in sites_fc["features"]
    ]
    edges = [FeederEdge(**edge) for edge in edges_raw]

    return City(
        id=meta["id"],
        name=meta["name"],
        bbox=tuple(meta["bbox"]),
        districts=districts,
        cells=cells,
        sites=sites,
        edges=edges,
        fetched_bbox=tuple(meta["fetched_bbox"]) if "fetched_bbox" in meta else None,
    )
