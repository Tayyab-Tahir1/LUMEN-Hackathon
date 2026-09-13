"""Open-Meteo multi-point weather client (docs/PLAN.md sec 6.3, sec 7): an n x n lat/lon grid over
a city's bbox, 72 h hourly temperature, wind, irradiance proxy, precipitation and snowfall. No API
key.

`fetch()` loads the committed offline snapshot under `sim/data/live/` by default, so replays never
touch the network; `fetch(city, live=True)` refetches from the real API (batched to stay under
Open-Meteo's per-request location count) and overwrites that snapshot.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import BaseModel

from lumen_sim.data.osm_fetch import SIM_ROOT
from lumen_sim.domain import City

SNAPSHOT_PATH = SIM_ROOT / "data" / "live" / "weather_snapshot.json"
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
    """Loads the offline snapshot by default; `live=True` refetches over `city`'s grid and
    overwrites it."""
    snapshot_path = path or SNAPSHOT_PATH
    if not live:
        return _load_snapshot(snapshot_path)
    grid = open_meteo_grid(city.bbox, grid_n)
    raw: list[dict] = []
    for i in range(0, len(grid), MAX_LOCATIONS_PER_REQUEST):
        raw.extend(_fetch_batch(grid[i : i + MAX_LOCATIONS_PER_REQUEST]))
    snapshot = WeatherSnapshot(fetched_at=datetime.now(UTC), points=parse_open_meteo_response(raw))
    _write_snapshot(snapshot, snapshot_path)
    return snapshot


def _load_snapshot(path: Path) -> WeatherSnapshot:
    if not path.exists():
        raise WeatherSnapshotError(f"no weather snapshot at {path}; run fetch(city, live=True) once")
    return WeatherSnapshot.model_validate(json.loads(path.read_text()))


def _write_snapshot(snapshot: WeatherSnapshot, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(snapshot.model_dump_json())
