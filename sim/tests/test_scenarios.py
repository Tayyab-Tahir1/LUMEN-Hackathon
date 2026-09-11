import shapely.geometry

from lumen_sim.domain import Cell, City, District, Site, Tier
from lumen_sim.engine.hazards import RestorationCurve
from lumen_sim.scenarios.base import TICKS_PER_HOUR, lviv_strike, tallinn_coldsnap

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))


def make_city(sites=()) -> City:
    cells = [
        Cell(
            id=f"d{d}-c{i}", district_id=f"d{d}", group_id="1.1", polygon=SQUARE,
            centroid_lat=59.4, centroid_lon=24.7, population_estimate=1000 * (i + 1),
            breaker_closed=True, energised=True, site_ids=(),
        )
        for d in range(2)
        for i in range(3)
    ]
    districts = [
        District(
            id=f"d{d}", name=f"D{d}", polygon=SQUARE,
            cell_ids=tuple(c.id for c in cells if c.district_id == f"d{d}"),
        )
        for d in range(2)
    ]
    return City(
        id="test", name="Test", bbox=(0, 0, 1, 1),
        districts=districts, cells=cells, sites=list(sites), edges=[],
    )


def test_tallinn_coldsnap_covers_72_hours_at_minus_25():
    city = make_city()
    scenario = tallinn_coldsnap(city)
    assert scenario.horizon_h == 72
    assert len(scenario.weather_series_c) == 72 * TICKS_PER_HOUR
    assert all(t == -25.0 for t in scenario.weather_series_c)


def test_tallinn_coldsnap_blackout_starts_at_hour_6_and_restores_staged_from_hour_30():
    city = make_city()
    scenario = tallinn_coldsnap(city)
    event = scenario.hazard_events[0]
    assert event.trigger_tick == 6 * TICKS_PER_HOUR
    assert event.restoration_start_tick == 30 * TICKS_PER_HOUR
    assert event.curve is RestorationCurve.STAGED
    assert set().union(*event.stages) == {c.id for c in city.cells}


def test_tallinn_coldsnap_restores_the_district_with_a_critical_site_first():
    # H4: staged restoration order comes from RestorationSequencer (tier-priority), not raw
    # district-id order -- d1 (alphabetically/numerically later) hosts the hospital here.
    hospital = Site(
        id="h1", name="Hospital", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7, cell_id="d1-c0",
    )
    city = make_city(sites=[hospital])
    scenario = tallinn_coldsnap(city)
    event = scenario.hazard_events[0]
    d1_cells = {c.id for c in city.cells if c.district_id == "d1"}
    first_stage = event.stages[0]
    assert first_stage == d1_cells


def test_tallinn_coldsnap_is_deterministic():
    city = make_city()
    a = tallinn_coldsnap(city)
    b = tallinn_coldsnap(city)
    assert a.seed == b.seed
    assert a.hazard_events == b.hazard_events


def test_lviv_strike_covers_24_hours_and_leaves_grid_partial():
    city = make_city()
    scenario = lviv_strike(city)
    assert scenario.horizon_h == 24
    assert len(scenario.weather_series_c) == 24 * TICKS_PER_HOUR
    event = scenario.hazard_events[0]
    assert 0 < len(event.affected_cell_ids) < len(city.cells)
    # no restoration inside the 24h horizon -- a genuine strike, not a resolved outage
    assert event.restoration_start_tick >= 24 * TICKS_PER_HOUR
