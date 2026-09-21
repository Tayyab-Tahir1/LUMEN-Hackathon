"""Open-Meteo multi-point weather client (docs/PLAN.md sec 6.3, sec 7): an n x n lat/lon grid over
a city's bbox, 72 h hourly temperature, wind, irradiance proxy, precipitation and snowfall. No API
key.

`fetch()` loads the offline snapshot by default -- the runtime one under `sim/data/live/runtime/`
if `POST /live/refresh` has written one this deployment, else the committed one under
`sim/data/live/` -- so replays never touch the network. `fetch(city, live=True)` refetches from the
real API (batched to stay under Open-Meteo's per-request location count) and writes ONLY to the
runtime path -- see `data.elering`'s module docstring for why (S8 bug fix, Opus review HIGH #3):
overwriting the committed snapshot directly let a live fetch mid-demo permanently clobber the
offline fallback the rest of the demo depends on.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import BaseModel

from lumen_sim.data.loaders import validate_city_id
from lumen_sim.data.osm_fetch import SIM_ROOT
from lumen_sim.domain import City

SNAPSHOT_PATH = SIM_ROOT / "data" / "live" / "weather_snapshot.json"  # Tallinn's, unchanged path
RUNTIME_DIR = SIM_ROOT / "data" / "live" / "runtime"


def _snapshot_path_for(city_id: str) -> Path:
    """S8 pilot fix round 1 Phase B item 13: `fetch(city, live=False)` used to always load
    `SNAPSHOT_PATH` regardless of `city`, so `GET /weather/helsinki` silently served Tallinn's own
    offline weather snapshot mislabeled as Helsinki's. Tallinn keeps its original, unprefixed
    filename (every existing cached snapshot/test path stays valid); any other city gets its own
    file next to it. `validate_city_id` (S8 pilot fix round 2 item 4) is defense-in-depth here --
    `city_id` normally comes from an already-`load_city`-validated `City.id`, but this builds a
    filesystem path from it exactly like `loaders.load_city` does, so it gets the same guard."""
    validate_city_id(city_id)
    if city_id == "tallinn":
        return SNAPSHOT_PATH
    return SIM_ROOT / "data" / "live" / f"weather_snapshot_{city_id}.json"


def _runtime_snapshot_path_for(city_id: str) -> Path:
    return RUNTIME_DIR / _snapshot_path_for(city_id).name


FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_FIELDS = "temperature_2m,wind_speed_10m,shortwave_radiation,precipitation,snowfall"
FORECAST_DAYS = 3  # 3 x 24 = 72 hourly points
DEFAULT_GRID_N = 12
MAX_LOCATIONS_PER_REQUEST = 50  # conservative batch size for Open-Meteo's free-tier limit
REQUEST_TIMEOUT_S = 30.0


class WeatherSnapshotError(RuntimeError):
    """The offline weather snapshot is missing or unreadable."""


class GridPointSeries(BaseModel):
    """72 h hourly series at one grid point."""

    lat: float
    lon: float
    time: list[datetime]
    temperature_2m: list[float]
    wind_speed_10m: list[float]
    shortwave_radiation: list[float]
    precipitation: list[float]
    snowfall: list[float]


class WeatherSnapshot(BaseModel):
    fetched_at: datetime
    points: list[GridPointSeries]


def open_meteo_grid(
    bbox: tuple[float, float, float, float], n: int = DEFAULT_GRID_N
) -> list[tuple[float, float]]:
    """An n x n lat/lon grid spanning `bbox` (min_lon, min_lat, max_lon, max_lat, `City.bbox`'s
    convention). Returns (lat, lon) pairs, row-major south-to-north then west-to-east."""
    min_lon, min_lat, max_lon, max_lat = bbox
    if n < 2:
        return [((min_lat + max_lat) / 2, (min_lon + max_lon) / 2)]
    lats = [min_lat + i * (max_lat - min_lat) / (n - 1) for i in range(n)]
    lons = [min_lon + j * (max_lon - min_lon) / (n - 1) for j in range(n)]
    return [(lat, lon) for lat in lats for lon in lons]


def parse_open_meteo_response(raw: list[dict]) -> list[GridPointSeries]:
    """Parses Open-Meteo's multi-location response: a list of one object per requested point,
    each carrying its own `hourly` dict of parallel arrays keyed by parameter name."""
    points = []
    for loc in raw:
        hourly = loc["hourly"]
        points.append(
            GridPointSeries(
                lat=loc["latitude"],
                lon=loc["longitude"],
                time=hourly["time"],
                temperature_2m=hourly["temperature_2m"],
                wind_speed_10m=hourly["wind_speed_10m"],
                shortwave_radiation=hourly["shortwave_radiation"],
                precipitation=hourly["precipitation"],
                snowfall=hourly["snowfall"],
            )
        )
    return points


def _fetch_batch(points: list[tuple[float, float]]) -> list[dict]:
    lats = ",".join(f"{lat:.5f}" for lat, _ in points)
    lons = ",".join(f"{lon:.5f}" for _, lon in points)
    url = (
        f"{FORECAST_URL}?latitude={lats}&longitude={lons}&hourly={HOURLY_FIELDS}"
        f"&forecast_days={FORECAST_DAYS}&timezone=UTC"
    )
    resp = httpx.get(url, timeout=REQUEST_TIMEOUT_S)
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else [data]  # a single-location request returns one object


def fetch(
    city: City,
    *,
    live: bool = False,
    grid_n: int = DEFAULT_GRID_N,
    path: Path | None = None,
) -> WeatherSnapshot:
    """Loads the offline snapshot by default -- runtime-then-committed (see module docstring);
    `live=True` refetches over `city`'s grid and writes only to the runtime path, never the
    committed one. `path` overrides both (exact-file callers: tests, one-off scripts) -- no
    runtime/committed fallback when given explicitly."""
    if path is not None:
        if not live:
            return _load_snapshot(path)
        return _fetch_live_and_write(city, grid_n, path)

    if live:
        return _fetch_live_and_write(city, grid_n, _runtime_snapshot_path_for(city.id))
    runtime_path = _runtime_snapshot_path_for(city.id)
    if runtime_path.exists():
        return _load_snapshot(runtime_path)
    return _load_snapshot(_snapshot_path_for(city.id))


def _fetch_live_and_write(city: City, grid_n: int, path: Path) -> WeatherSnapshot:
    grid = open_meteo_grid(city.bbox, grid_n)
    raw: list[dict] = []
    for i in range(0, len(grid), MAX_LOCATIONS_PER_REQUEST):
        raw.extend(_fetch_batch(grid[i : i + MAX_LOCATIONS_PER_REQUEST]))
    snapshot = WeatherSnapshot(fetched_at=datetime.now(UTC), points=parse_open_meteo_response(raw))
    _write_snapshot(snapshot, path)
    return snapshot


def _load_snapshot(path: Path) -> WeatherSnapshot:
    if not path.exists():
        raise WeatherSnapshotError(f"no weather snapshot at {path}; run fetch(city, live=True) once")
    return WeatherSnapshot.model_validate(json.loads(path.read_text()))


def _write_snapshot(snapshot: WeatherSnapshot, path: Path) -> None:
    # S8 bug fix (Opus review HIGH #3): atomic write (tmp file + os.replace), matching
    # `data.elering._write_snapshot`/`api.replays.write_cache` -- see that fix's docstring.
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(snapshot.model_dump_json())
    os.replace(tmp_path, path)
