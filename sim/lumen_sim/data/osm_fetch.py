"""Overpass API access: query construction, HTTP fetch with retry/fallback, and raw-JSON caching.

Nothing in the test suite calls these network functions; they run only from the `overpass` CLI
(`PY -m lumen_sim.data.overpass --city <city>`), or are skipped entirely with `--from-cache`.
"""

import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

SIM_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = SIM_ROOT / "data" / "cache"

# Multiple public Overpass mirrors: some environments/networks can reach one but not another,
# so each retry attempt below cycles to the next mirror rather than hammering the same one.
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_QUERY_TIMEOUT_S = 60
HTTP_TIMEOUT_S = 90
MAX_RETRIES = 3
RETRY_BACKOFF_S = (2.0, 4.0, 8.0)
BBOX_FALLBACK_FACTOR = 0.6
USER_AGENT = "lumen-sim/0.1 (Tehnopol City Resilience Hack prototype; blackout-survivability twin)"

POI_TAGS: list[tuple[str, str]] = [
    ("amenity", "hospital"),
    ("amenity", "fire_station"),
    ("amenity", "police"),
    ("amenity", "pharmacy"),
    ("amenity", "school"),
    ("amenity", "fuel"),
    ("amenity", "charging_station"),
    ("amenity", "community_centre"),
    ("amenity", "nursing_home"),
    ("amenity", "sports_hall"),
    ("amenity", "shelter"),
    ("building", "sports_hall"),
    ("shop", "supermarket"),
    ("man_made", "water_works"),
    ("man_made", "pumping_station"),
    ("man_made", "wastewater_plant"),
    ("man_made", "mast"),
    ("man_made", "tower"),
    ("power", "substation"),
    ("landuse", "military"),
    ("landuse", "industrial"),
    # S8 transport hubs (docs/API.md "Transport hubs in the site registry")
    ("aeroway", "aerodrome"),
    ("amenity", "ferry_terminal"),
    ("railway", "station"),
    ("amenity", "bus_station"),
    ("depot", "tram"),
]

# Broadened per S1-fixes D6: building=yes/dormitory/semidetached_house were undercounting
# residential population (a large share of Tallinn's apartment buildings are only tagged
# building=yes rather than building=apartments).
RESIDENTIAL_BUILDING_VALUES = (
    "residential",
    "apartments",
    "house",
    "detached",
    "terrace",
    "semidetached_house",
    "dormitory",
    "yes",
)


class OverpassResponseError(Exception):
    """Raised when Overpass returns HTTP 200 but the payload itself signals a failure."""


def _validate_response(data: dict[str, Any]) -> None:
    if "elements" not in data:
        raise OverpassResponseError(f"Overpass response missing 'elements': {data!r}"[:500])
    remark = str(data.get("remark", ""))
    if remark and ("error" in remark.lower() or "timed out" in remark.lower()):
        raise OverpassResponseError(f"Overpass returned an error remark: {remark}")


def _bbox_str(bbox: tuple[float, float, float, float]) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    return f"{min_lat},{min_lon},{max_lat},{max_lon}"


def shrink_bbox(
    bbox: tuple[float, float, float, float], factor: float = BBOX_FALLBACK_FACTOR
) -> tuple[float, float, float, float]:
    min_lon, min_lat, max_lon, max_lat = bbox
    cx, cy = (min_lon + max_lon) / 2, (min_lat + max_lat) / 2
    hw, hh = (max_lon - min_lon) / 2 * factor, (max_lat - min_lat) / 2 * factor
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def build_districts_query(bbox: tuple[float, float, float, float]) -> str:
    return (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];\n"
        f'relation["admin_level"="9"]["boundary"="administrative"]({_bbox_str(bbox)});\n'
        "out geom;"
    )


def build_poi_query(bbox: tuple[float, float, float, float]) -> str:
    bbox_str = _bbox_str(bbox)
    clauses = "\n".join(
        f'  node["{key}"="{value}"]({bbox_str});\n  way["{key}"="{value}"]({bbox_str});'
        for key, value in POI_TAGS
    )
    emergency_clauses = f'  node["emergency"]({bbox_str});\n  way["emergency"]({bbox_str});'
    return (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];\n"
        f"(\n{clauses}\n{emergency_clauses}\n);\nout center tags;"
    )


def build_residential_buildings_query(bbox: tuple[float, float, float, float]) -> str:
    bbox_str = _bbox_str(bbox)
    values = "|".join(RESIDENTIAL_BUILDING_VALUES)
    return (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_S}];\n"
        f'way["building"~"^({values})$"]({bbox_str});\n'
        "out center;"
    )


def _post_overpass_once(client: httpx.Client, query: str, url: str) -> dict[str, Any]:
    """Single HTTP attempt against one mirror. Validates the payload; never caches here."""
    response = client.post(url, data={"data": query}, timeout=HTTP_TIMEOUT_S)
    response.raise_for_status()
    data = response.json()
    _validate_response(data)
    return data


def _post_overpass_with_retry(client: httpx.Client, query: str) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES):
        url = OVERPASS_URLS[attempt % len(OVERPASS_URLS)]
        try:
            return _post_overpass_once(client, query, url)
        except (httpx.HTTPError, json.JSONDecodeError, OverpassResponseError) as exc:
            last_error = exc
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF_S[attempt])
    raise RuntimeError(f"Overpass request failed after {MAX_RETRIES} attempts: {last_error}") from last_error


def _bbox_sidecar_path(cache_path: Path) -> Path:
    return cache_path.with_suffix(cache_path.suffix + ".bbox.json")


def _write_bbox_sidecar(cache_path: Path, bbox: tuple[float, float, float, float]) -> None:
    _bbox_sidecar_path(cache_path).write_text(json.dumps(list(bbox)))


def read_cached_bbox(cache_path: Path) -> tuple[float, float, float, float] | None:
    """Reads the bbox actually used for a cached fetch, if recorded (older caches predate this)."""
    sidecar = _bbox_sidecar_path(cache_path)
    if not sidecar.exists():
        return None
    values = json.loads(sidecar.read_text())
    return (values[0], values[1], values[2], values[3])


def fetch_overpass(
    query: str, cache_path: Path, bbox: tuple[float, float, float, float] | None = None
) -> dict[str, Any]:
    """POSTs `query` to Overpass with retry+backoff (cycling mirrors); caches only on success."""
    with httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
        data = _post_overpass_with_retry(client, query)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(data))
    if bbox is not None:
        _write_bbox_sidecar(cache_path, bbox)
    return data


def fetch_overpass_once(
    query: str,
    cache_path: Path,
    url: str = OVERPASS_URLS[0],
    bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """A single attempt against one mirror, no retries. Caches only on success. Raises otherwise."""
    with httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
        data = _post_overpass_once(client, query, url)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(data))
    if bbox is not None:
        _write_bbox_sidecar(cache_path, bbox)
    return data


def load_from_cache(cache_path: Path) -> dict[str, Any]:
    """Loads and validates a previously-cached raw Overpass response. No network call."""
    if not cache_path.exists():
        raise FileNotFoundError(f"--from-cache requested but no cached response at {cache_path}")
    data = json.loads(cache_path.read_text())
    _validate_response(data)
    return data


def fetch_with_bbox_fallback(
    query_builder, bbox: tuple[float, float, float, float], cache_path: Path, label: str
) -> tuple[dict[str, Any], tuple[float, float, float, float]]:
    """Fetches with retry+backoff at `bbox`; on repeated failure, retries on a smaller centred bbox."""
    try:
        return fetch_overpass(query_builder(bbox), cache_path, bbox=bbox), bbox
    except RuntimeError as exc:
        smaller = shrink_bbox(bbox)
        logger.warning(
            "%s: primary bbox failed after %d attempts (%s); falling back to smaller bbox %s",
            label,
            MAX_RETRIES,
            exc,
            smaller,
        )
        return fetch_overpass(query_builder(smaller), cache_path, bbox=smaller), smaller


def _try_mirrors_once_each(
    query: str, cache_path: Path, bbox: tuple[float, float, float, float]
) -> dict[str, Any] | None:
    """One single attempt per mirror (no backoff sleep) against `bbox`; `None` if all fail.

    Buildings is the heaviest query, so it never burns the full backoff-retry budget per mirror
    the way `fetch_with_bbox_fallback` does -- but it does check every mirror before shrinking the
    bbox, since a mirror-specific outage (not a genuinely oversized query) is a common failure mode.
    """
    for url in OVERPASS_URLS:
        try:
            return fetch_overpass_once(query, cache_path, url=url, bbox=bbox)
        except (httpx.HTTPError, OverpassResponseError, json.JSONDecodeError) as exc:
            logger.warning("residential buildings: mirror %s failed on bbox %s (%s)", url, bbox, exc)
    return None


def fetch_buildings_with_fallback(
    bbox: tuple[float, float, float, float], cache_path: Path
) -> tuple[dict[str, Any], tuple[float, float, float, float]]:
    """Buildings query is the heaviest fetch: cycle every mirror once on the full bbox (90s each,
    no backoff sleep) before falling back to a smaller bbox (also cycling every mirror once)
    rather than burning the full retry budget on one mirror, or shrinking before trying mirrors
    that might simply be having a bad day.
    """
    data = _try_mirrors_once_each(build_residential_buildings_query(bbox), cache_path, bbox)
    if data is not None:
        return data, bbox

    smaller = shrink_bbox(bbox)
    logger.warning(
        "residential buildings: every mirror failed on the full bbox; falling back to smaller bbox %s",
        smaller,
    )
    data = _try_mirrors_once_each(build_residential_buildings_query(smaller), cache_path, smaller)
    if data is not None:
        return data, smaller
    raise RuntimeError("residential buildings: every mirror failed on both the full and shrunk bbox")
