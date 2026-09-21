"""Open-Meteo client: grid generation and fixture parsing, never touches the network."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lumen_sim.data import weather as weather_module
from lumen_sim.data.weather import (
    WeatherSnapshot,
    WeatherSnapshotError,
    fetch,
    open_meteo_grid,
    parse_open_meteo_response,
)

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "weather_raw.json").read_text())


class _FakeCity:
    def __init__(self, city_id: str) -> None:
        self.id = city_id
        self.bbox = (24.55, 59.35, 24.95, 59.50)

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


def test_live_fetch_never_overwrites_the_committed_snapshot(monkeypatch, tmp_path):
    # S8 bug fix (Opus review HIGH #3): mirrors data.elering's fix -- `live=True` must write only
    # to the runtime path, never the committed snapshot a demo falls back to.
    city = _FakeCity("tallinn")
    committed_path = tmp_path / "weather_snapshot.json"
    runtime_dir = tmp_path / "runtime"
    committed = WeatherSnapshot(fetched_at=datetime.now(UTC), points=parse_open_meteo_response(FIXTURE))
    committed_path.write_text(committed.model_dump_json())
    monkeypatch.setattr(weather_module, "SNAPSHOT_PATH", committed_path)
    monkeypatch.setattr(weather_module, "RUNTIME_DIR", runtime_dir)

    live_fetched_at = datetime(2030, 1, 1, tzinfo=UTC)

    def _fake_fetch_live_and_write(city, grid_n, path):
        snapshot = committed.model_copy(update={"fetched_at": live_fetched_at})
        weather_module._write_snapshot(snapshot, path)
        return snapshot

    monkeypatch.setattr(weather_module, "_fetch_live_and_write", _fake_fetch_live_and_write)

    result = fetch(city, live=True)

    assert result.fetched_at == live_fetched_at
    assert json.loads(committed_path.read_text())["fetched_at"] != live_fetched_at.isoformat()
    runtime_path = runtime_dir / "weather_snapshot.json"
    assert runtime_path.exists()

    reloaded = fetch(city, live=False)
    assert reloaded.fetched_at == live_fetched_at


def test_fetch_falls_back_to_committed_when_no_runtime_snapshot_exists(monkeypatch, tmp_path):
    city = _FakeCity("tallinn")
    committed_path = tmp_path / "weather_snapshot.json"
    committed = WeatherSnapshot(fetched_at=datetime.now(UTC), points=parse_open_meteo_response(FIXTURE))
    committed_path.write_text(committed.model_dump_json())
    monkeypatch.setattr(weather_module, "SNAPSHOT_PATH", committed_path)
    monkeypatch.setattr(weather_module, "RUNTIME_DIR", tmp_path / "runtime")  # never written

    loaded = fetch(city, live=False)
    assert len(loaded.points) == len(committed.points)
