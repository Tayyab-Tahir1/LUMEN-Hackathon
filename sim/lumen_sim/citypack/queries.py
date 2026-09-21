"""Area-filtered Overpass query builders for arbitrary cities (Helsinki, Valencia, ...).

Tallinn's pipeline (`lumen_sim.data.osm_fetch`) identifies city districts with a bbox query plus a
name-suffix filter ("linnaosa"). That does not generalise: Helsinki's peruspiirit and Valencia's
distritos have no comparable suffix, and a bbox alone also pulls in neighbouring municipalities'
own admin_level districts (Espoo, Mislata, ...).

These builders instead scope the district/POI query to whichever `admin_level=municipality_
admin_level` boundary relation actually *contains* the bbox's centre point (`is_in(lat,lon)`),
not a name match -- a first version of this module matched `area["name"="Valencia"]`, which
silently unioned in every other administrative area on the planet also named "Valencia" (a canton
in Ecuador, a municipality in Venezuela, two cities in the Philippines, ...) and returned POIs from
all of them. `is_in` is geographic, not lexical, so it cannot collide like that. `POI_TAGS` and the
query timeout are imported from `osm_fetch`, not duplicated; `_bbox_str` is reused for the one
fallback query that still needs a raw bbox clause.
"""

from __future__ import annotations

from lumen_sim.data.osm_fetch import OVERPASS_QUERY_TIMEOUT_S, POI_TAGS, _bbox_str


def _area_clause(bbox: tuple[float, float, float, float], municipality_admin_level: int) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    centre_lat, centre_lon = (min_lat + max_lat) / 2, (min_lon + max_lon) / 2
    return (
        f"is_in({centre_lat},{centre_lon})->.a;\n"
        f'area.a["boundary"="administrative"]["admin_level"="{municipality_admin_level}"]->.city;'
    )


def build_area_districts_query(
    bbox: tuple[float, float, float, float], admin_level: int, municipality_admin_level: int = 8
) -> str:
    """Every `boundary=administrative` relation at `admin_level` inside the municipality that
    geographically contains the bbox's centre point."""
    return (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];\n"
        f"{_area_clause(bbox, municipality_admin_level)}\n"
        f'relation["admin_level"="{admin_level}"]["boundary"="administrative"](area.city);\n'
        "out geom;\n"
        ".city out tags;"  # so build.py can check the resolved area's own name vs. the requested one
    )


def build_area_poi_query(bbox: tuple[float, float, float, float], municipality_admin_level: int = 8) -> str:
    """Same POI/emergency tag set as `osm_fetch.build_poi_query`, scoped to the municipality that
    contains the bbox's centre point instead of a raw bbox (a bbox also returns points from
    neighbouring municipalities)."""
    clauses = "\n".join(
        f'  node["{key}"="{value}"](area.city);\n  way["{key}"="{value}"](area.city);'
        for key, value in POI_TAGS
    )
    emergency_clauses = '  node["emergency"](area.city);\n  way["emergency"](area.city);'
    return (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];\n"
        f"{_area_clause(bbox, municipality_admin_level)}\n"
        f"(\n{clauses}\n{emergency_clauses}\n);\nout center tags;"
    )


def build_bbox_districts_query(bbox: tuple[float, float, float, float], admin_level: int) -> str:
    """Fallback plain-bbox districts query (no area/name filter), parameterised admin level --
    used only if the area-scoped query above returns zero relations (e.g. the municipality's own
    boundary relation is tagged at an unexpected admin level, or under a different name string)."""
    return (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];\n"
        f'relation["admin_level"="{admin_level}"]["boundary"="administrative"]({_bbox_str(bbox)});\n'
        "out geom;"
    )
