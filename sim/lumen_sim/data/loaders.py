"""Loads a committed city snapshot from `sim/data/<city>/` into domain objects. No network calls."""

import json
import re
from functools import cache

from lumen_sim.data.snapshot_io import SNAPSHOT_DIR
from lumen_sim.domain import Cell, City, District, FeederEdge, Site, Tier

# S8 pilot fix round 2 item 4: `city_id` is used to build a filesystem path in `city_meta`/
# `load_city` (and, downstream, `imports.merge.overlay_dir`/`weather._snapshot_path_for`) -- before
# this pattern, `load_city("../data/tallinn")` or `"../../../../etc"` walked straight past
# `SNAPSHOT_DIR` (path traversal, not just a leaky error message). Every valid committed city id is
# lowercase-alnum/underscore/hyphen, so the pattern check happens BEFORE any path is constructed,
# rejecting a traversal attempt outright rather than sanitising it after the fact.
_CITY_ID_PATTERN = re.compile(r"^[a-z0-9_-]{1,40}$")


class InvalidCityIdError(ValueError):
    """A `city_id` that fails `_CITY_ID_PATTERN` -- malformed or a traversal attempt. Never carries
    a filesystem path in its message (that is the other half of item 4: a well-formed but unknown
    city id's `FileNotFoundError` must not leak `SNAPSHOT_DIR`'s absolute path either)."""


def validate_city_id(city_id: str) -> str:
    """Raises `InvalidCityIdError` for anything that is not a plain city-id token. Every caller that
    turns `city_id` into a path (`city_meta`, `load_city`, `imports.merge.overlay_dir`,
    `weather._snapshot_path_for`) calls this first."""
    if not _CITY_ID_PATTERN.match(city_id):
        raise InvalidCityIdError(f"invalid city id {city_id!r}")
    return city_id


def available_city_ids() -> list[str]:
    """Every city with a committed snapshot under `sim/data/`, discovered by the presence of a
    `city.json` (S8 pilot fix round 1 Phase B item 13's `_SUPPORTED_CITIES` widening) -- not a
    hardcoded list, so a new city pack dropped into `sim/data/<id>/` (via `init_city.py`) needs no
    code change anywhere to become reachable through the API. `sim/data/cache/`, `sim/data/ml/`,
    `sim/data/replays/` and `sim/data/templates/` have no `city.json` of their own, so they are
    never mistaken for a city pack."""
    if not SNAPSHOT_DIR.exists():
        return []
    return sorted(p.parent.name for p in SNAPSHOT_DIR.glob("*/city.json"))


@cache
def city_meta(city_id: str) -> dict:
    """Raw `city.json` dict for pilot-only fields (`timezone`/`tso`/`climate`/`energy_system`) that
    `citypack.build`/`patch_tallinn_climate.py` patch onto a committed pack -- fields the `City`
    domain model itself does not carry, so this reads the file directly rather than going through
    `load_city`'s full snapshot parse. `city_meta` is called from deep inside the per-tick,
    per-site demand model (`data.synth_loads.elec_heat_share`/`cooling_penetration`, S8 pilot fix
    round 2 item 11), so this is `lru_cache`'d -- every caller only ever reads it (`.get(...)`),
    never mutates the returned dict in place, so sharing one cached object per `city_id` is safe.
    A process that patches a committed pack's `city.json` *after* this cache has already served
    that `city_id` (e.g. re-running `init_city.py` against a live long-running API server) must
    call `city_meta.cache_clear()` -- not a concern for this pilot's short-lived demo processes."""
    validate_city_id(city_id)
    meta_path = SNAPSHOT_DIR / city_id / "city.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"No committed snapshot for city {city_id!r}")
    return json.loads(meta_path.read_text())


def load_city(city: str) -> City:
    """Loads `City` from its committed GeoJSON/JSON snapshot. Raises `InvalidCityIdError` for a
    malformed/traversal `city` and `FileNotFoundError` if a well-formed one has no committed pack --
    neither error message carries a filesystem path (S8 pilot fix round 2 item 4)."""
    validate_city_id(city)
    city_dir = SNAPSHOT_DIR / city
    city_json_path = city_dir / "city.json"
    if not city_json_path.exists():
        raise FileNotFoundError(f"No committed snapshot for city {city!r}")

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
