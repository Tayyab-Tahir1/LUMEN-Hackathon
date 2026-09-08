import shapely.geometry

import lumen_sim.data.loaders as loaders_module
import lumen_sim.data.snapshot_io as snapshot_io_module
from lumen_sim.data.loaders import load_city
from lumen_sim.data.snapshot_io import write_snapshot
from lumen_sim.domain import Cell, City, District, FeederEdge, Site, Tier

SQUARE = {"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}


def _sample_city() -> City:
    site = Site(
        id="site-1",
        name="Test Hospital",
        tier=Tier.T0,
        kind="hospital",
        lat=59.437,
        lon=24.7536,
        cell_id="cell-1",
    )
    cell = Cell(
        id="cell-1",
        district_id="district-1",
        group_id="3.2",
        polygon=SQUARE,
        centroid_lat=59.437,
        centroid_lon=24.7536,
        population_estimate=1200,
        breaker_closed=True,
        energised=True,
        site_ids=["site-1"],
    )
    district = District(id="district-1", name="Kesklinn", polygon=SQUARE, cell_ids=["cell-1"])
    edge = FeederEdge(a="cell-1", b="cell-2", cap_kw=4000, energised=True)
    return City(
        id="roundtrip-city",
        name="Roundtrip City",
        bbox=(24.55, 59.35, 24.95, 59.50),
        districts=[district],
        cells=[cell],
        sites=[site],
        edges=[edge],
        fetched_bbox=(24.6, 59.4, 24.9, 59.48),
    )


def test_write_snapshot_then_load_city_round_trips(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot_io_module, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(loaders_module, "SNAPSHOT_DIR", tmp_path)

    city = _sample_city()
    district_polygons_wgs84 = {"district-1": shapely.geometry.shape(SQUARE)}

    write_snapshot(city, district_polygons_wgs84)
    restored = load_city("roundtrip-city")

    assert restored == city
