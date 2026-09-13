"""Open-Meteo client: grid generation and fixture parsing, never touches the network."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lumen_sim.data.weather import (
    WeatherSnapshot,
    WeatherSnapshotError,
    fetch,
    open_meteo_grid,
    parse_open_meteo_response,
)

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "weather_raw.json").read_text())

# min_lon, min_lat, max_lon, max_lat -- City.bbox's convention (lumen_sim/data/overpass.py)
TALLINN_BBOX = (24.55, 59.35, 24.95, 59.50)


def test_grid_has_n_squared_points_within_bbox():
    grid = open_meteo_grid(TALLINN_BBOX, n=4)
    assert len(grid) == 16
    min_lon, min_lat, max_lon, max_lat = TALLINN_BBOX
    for lat, lon in grid:
        assert min_lat - 1e-9 <= lat <= max_lat + 1e-9
        assert min_lon - 1e-9 <= lon <= max_lon + 1e-9


def test_grid_corners_match_bbox_corners():
    grid = open_meteo_grid(TALLINN_BBOX, n=2)
    lats = {round(lat, 5) for lat, _ in grid}
    lons = {round(lon, 5) for _, lon in grid}
    assert lats == {round(TALLINN_BBOX[1], 5), round(TALLINN_BBOX[3], 5)}
    assert lons == {round(TALLINN_BBOX[0], 5), round(TALLINN_BBOX[2], 5)}


def test_single_point_grid_returns_bbox_centre():
    grid = open_meteo_grid(TALLINN_BBOX, n=1)
    assert grid == [((TALLINN_BBOX[1] + TALLINN_BBOX[3]) / 2, (TALLINN_BBOX[0] + TALLINN_BBOX[2]) / 2)]


def test_parses_multi_location_response():
    points = parse_open_meteo_response(FIXTURE)

    assert len(points) == 2
    first = points[0]
    assert first.lat == pytest.approx(59.399193)
    assert len(first.temperature_2m) == 4
    assert first.temperature_2m[0] == pytest.approx(8.1)
    assert len(first.wind_speed_10m) == len(first.time)


def test_parses_single_location_object_not_wrapped_in_list():
    points = parse_open_meteo_response([FIXTURE[0]])
    assert len(points) == 1


def test_fetch_loads_offline_snapshot_by_default(tmp_path):
    snapshot_path = tmp_path / "weather_snapshot.json"
    original = WeatherSnapshot(
        fetched_at=datetime.now(UTC), points=parse_open_meteo_response(FIXTURE)
    )
    snapshot_path.write_text(original.model_dump_json())

    loaded = fetch(city=None, path=snapshot_path)  # city unused on the offline path

    assert isinstance(loaded, WeatherSnapshot)
    assert len(loaded.points) == 2


def test_fetch_raises_typed_error_when_snapshot_missing(tmp_path):
    missing_path = tmp_path / "does_not_exist.json"
    with pytest.raises(WeatherSnapshotError):
        fetch(city=None, path=missing_path)
