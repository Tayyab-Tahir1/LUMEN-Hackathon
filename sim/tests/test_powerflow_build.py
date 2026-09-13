"""Synthetic MV/LV network construction from the domain model (S4 powerflow deliverable)."""

from __future__ import annotations

from lumen_sim.domain import Cell, City, District
from lumen_sim.powerflow.network import build_city_network, build_district_network
from lumen_sim.powerflow.validate import validate_dispatch


def _cell(cell_id: str, district_id: str, lat: float, lon: float) -> Cell:
    return Cell(
        id=cell_id, district_id=district_id, group_id="1.1", polygon={"type": "Polygon", "coordinates": []},
        centroid_lat=lat, centroid_lon=lon, population_estimate=1000,
        breaker_closed=True, energised=True,
    )


def _small_city() -> City:
    cells = (
        _cell("c1", "d1", 59.437, 24.753),
        _cell("c2", "d1", 59.440, 24.760),
        _cell("c3", "d2", 59.430, 24.700),
    )
    districts = (
        District(id="d1", name="District One", cell_ids=("c1", "c2")),
        District(id="d2", name="District Two", cell_ids=("c3",)),
    )
    return City(
        id="toy-city", name="Toy City", bbox=(24.6, 59.4, 24.9, 59.5),
        districts=districts, cells=cells, sites=(), edges=(),
    )


def test_build_district_network_has_slack_mv_and_lv_buses_per_cell():
    city = _small_city()
    district = city.districts[0]
    cells = [c for c in city.cells if c.district_id == district.id]
    power_net = build_district_network(district, cells)

    assert len(power_net.lv_bus_by_cell) == 2
    assert len(power_net.mv_bus_by_cell) == 2
    # slack + 2 MV buses + 2 LV buses
    assert len(power_net.net.bus) == 5


def test_district_network_converges_under_light_uniform_load():
    city = _small_city()
    district = city.districts[0]
    cells = [c for c in city.cells if c.district_id == district.id]
    power_net = build_district_network(district, cells)
    loads = {c.id: 20.0 for c in cells}

    result = validate_dispatch(power_net.net, power_net.lv_bus_by_cell, loads, {})

    assert result.converged
    assert result.violations == []


def test_build_city_network_covers_every_cell_across_districts():
    city = _small_city()
    power_net = build_city_network(city)

    assert set(power_net.lv_bus_by_cell) == {"c1", "c2", "c3"}
    result = validate_dispatch(
        power_net.net, power_net.lv_bus_by_cell, {c.id: 15.0 for c in city.cells}, {}
    )
    assert result.converged
    assert result.violations == []


def test_single_cell_district_has_no_ring_tie_line():
    city = _small_city()
    district = city.districts[1]
    cells = [c for c in city.cells if c.district_id == district.id]
    power_net = build_district_network(district, cells)

    # 1 slack + 1 MV bus + 1 LV bus, one line (slack->mv) and one transformer, no ring tie.
    assert len(power_net.net.bus) == 3
    assert len(power_net.net.line) == 1
