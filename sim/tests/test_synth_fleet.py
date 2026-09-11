import pytest
import shapely.geometry

from lumen_sim.data.synth_fleet import (
    PRIVATE_CHARGER_KW,
    PRIVATE_EV_KWH_MEAN,
    TALLINN_EV_PER_CAPITA,
    TAXI_FLEET_SIZE,
    build_city_fleet_clusters,
    build_hospital_gensets,
    build_private_ev_clusters,
    build_resilience_centre_gensets,
    build_synthetic_t0d_sites,
    cold_weather_capacity_factor,
)
from lumen_sim.domain import Cell, City, District, FleetType, Site, Tier

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))


def make_cell(cell_id, district_id, population, group_id="1.1", site_ids=()) -> Cell:
    return Cell(
        id=cell_id, district_id=district_id, group_id=group_id, polygon=SQUARE,
        centroid_lat=59.4, centroid_lon=24.7, population_estimate=population,
        breaker_closed=True, energised=True, site_ids=tuple(site_ids),
    )


def make_site(site_id, cell_id, tier=Tier.T0, kind="hospital") -> Site:
    return Site(id=site_id, name=site_id, tier=tier, kind=kind, lat=59.4, lon=24.7, cell_id=cell_id)


def make_city(cells, sites=(), districts=None) -> City:
    if districts is None:
        district_ids = sorted({c.district_id for c in cells})
        districts = [
            District(id=d, name=d, polygon=SQUARE, cell_ids=tuple(c.id for c in cells if c.district_id == d))
            for d in district_ids
        ]
    return City(
        id="test-city", name="Test City", bbox=(0, 0, 1, 1),
        districts=districts, cells=cells, sites=sites, edges=(),
    )


def test_cold_weather_capacity_factor_is_one_above_freezing():
    assert cold_weather_capacity_factor(10.0) == 1.0
    assert cold_weather_capacity_factor(0.0) == 1.0


def test_cold_weather_capacity_factor_drops_at_minus_25():
    factor = cold_weather_capacity_factor(-25.0)
    assert 0.65 <= factor < 1.0


def test_cold_weather_capacity_factor_floors_at_seventy_percent():
    assert cold_weather_capacity_factor(-100.0) == 0.7


def test_build_private_ev_clusters_scales_with_population():
    city = make_city([make_cell("c1", "d1", 4500), make_cell("c2", "d1", 0)])
    clusters = build_private_ev_clusters(city)
    assert len(clusters) == 1  # zero-population cell produces no cluster
    cluster = clusters[0]
    assert cluster.fleet_type is FleetType.private
    assert cluster.n_vehicles == round(4500 * TALLINN_EV_PER_CAPITA)
    assert cluster.capacity_kwh_total == cluster.n_vehicles * PRIVATE_EV_KWH_MEAN
    assert cluster.p_charge_kw_total == cluster.n_vehicles * PRIVATE_CHARGER_KW
    assert len(cluster.availability_by_hour) == 24


def test_private_ev_availability_is_higher_at_night_than_midday():
    city = make_city([make_cell("c1", "d1", 4500)])
    cluster = build_private_ev_clusters(city)[0]
    assert cluster.availability_by_hour[3] > cluster.availability_by_hour[13]


def test_build_city_fleet_clusters_includes_bus_van_and_taxi():
    cells = [make_cell(f"c{i}", "d1", 1000 * (i + 1)) for i in range(6)]
    city = make_city(cells)
    clusters = build_city_fleet_clusters(city)
    fleet_types = {c.fleet_type for c in clusters}
    assert fleet_types == {FleetType.bus, FleetType.van, FleetType.taxi}

    taxi_clusters = [c for c in clusters if c.fleet_type is FleetType.taxi]
    assert sum(c.n_vehicles for c in taxi_clusters) == TAXI_FLEET_SIZE
    assert len(taxi_clusters) > 1  # spread over multiple central cells

    bus_clusters = [c for c in clusters if c.fleet_type is FleetType.bus]
    assert len(bus_clusters) == 1
    assert bus_clusters[0].n_vehicles == 60


def test_city_fleets_are_v2g_capable():
    # M5: city-owned fleets are bidirectional -- buses fully so (v2g_share=1.0, 150kW), vans and
    # taxis bidirectional at their charger rating, taxis at v2g_share=0.5.
    cells = [make_cell(f"c{i}", "d1", 1000 * (i + 1)) for i in range(6)]
    city = make_city(cells)
    clusters = build_city_fleet_clusters(city)

    bus = next(c for c in clusters if c.fleet_type is FleetType.bus)
    assert bus.v2g_share == 1.0
    assert bus.p_discharge_kw_total == pytest.approx(bus.n_vehicles * 150.0)

    van = next(c for c in clusters if c.fleet_type is FleetType.van)
    assert van.v2g_share > 0.0
    assert van.p_discharge_kw_total == pytest.approx(van.n_vehicles * 22.0 * van.v2g_share)

    taxi = next(c for c in clusters if c.fleet_type is FleetType.taxi)
    assert taxi.v2g_share == 0.5
    assert taxi.p_discharge_kw_total == pytest.approx(taxi.n_vehicles * 11.0 * 0.5)


def test_build_hospital_gensets_only_covers_hospitals():
    hospital = make_site("h1", "c1", tier=Tier.T0, kind="hospital")
    water = make_site("w1", "c1", tier=Tier.T0, kind="water_works")
    city = make_city([make_cell("c1", "d1", 1000, site_ids=("h1", "w1"))], sites=[hospital, water])
    gensets = build_hospital_gensets(city, coldest_temp_c=-25.0)
    assert len(gensets) == 1
    assert gensets[0].cell_id == "c1"
    assert gensets[0].fuel_hours > 0


def test_build_hospital_gensets_sized_to_essential_peak_demand():
    from lumen_sim.data.synth_loads import site_essential_peak_kw

    hospital = make_site("h1", "c1", tier=Tier.T0, kind="hospital")
    city = make_city([make_cell("c1", "d1", 1000, site_ids=("h1",))], sites=[hospital])
    genset = build_hospital_gensets(city, coldest_temp_c=-25.0)[0]
    peak = site_essential_peak_kw(hospital, city.id, -25.0)
    assert genset.kw == pytest.approx(peak * 1.2)
    assert genset.min_load_frac == pytest.approx(0.3)


def test_two_largest_hospitals_get_72h_fuel_the_rest_get_48h():
    cells = [make_cell(f"c{i}", "d1", 1000, site_ids=(f"h{i}",)) for i in range(3)]
    hospitals = [make_site(f"h{i}", f"c{i}", tier=Tier.T0, kind="hospital") for i in range(3)]
    city = make_city(cells, sites=hospitals)
    gensets = {g.id: g for g in build_hospital_gensets(city, coldest_temp_c=-25.0)}

    fuel_hours = sorted(g.fuel_hours for g in gensets.values())
    assert fuel_hours == [48.0, 72.0, 72.0]


def test_build_resilience_centre_gensets_sized_to_essential_peak_with_24h_fuel():
    from lumen_sim.data.synth_loads import site_essential_peak_kw

    centre = make_site("res-1", "c1", tier=Tier.T0D, kind="resilience_centre")
    city = make_city([make_cell("c1", "d1", 1000, site_ids=("res-1",))], sites=[centre])
    genset = build_resilience_centre_gensets(city, coldest_temp_c=-25.0)[0]
    peak = site_essential_peak_kw(centre, city.id, -25.0)
    assert genset.kw == pytest.approx(peak * 1.2)
    assert genset.fuel_hours == pytest.approx(24.0)
    assert genset.cell_id == "c1"


def test_build_synthetic_t0d_sites_places_sirens_radio_and_resilience_centres():
    school = make_site("s1", "c1", tier=Tier.T1, kind="school")
    cells = [make_cell(f"c{i}", "d1", 100 * (i + 1), site_ids=("s1",) if i == 0 else ()) for i in range(6)]
    city = make_city(cells, sites=[school])

    synthetic = build_synthetic_t0d_sites(city)
    assert all(s.tier is Tier.T0D for s in synthetic)

    sirens = [s for s in synthetic if s.kind == "siren_synthetic"]
    radios = [s for s in synthetic if s.kind == "ester_radio"]
    resilience = [s for s in synthetic if s.kind == "resilience_centre"]

    assert len(sirens) >= 1
    assert all(s.backup_fuel_hours == 6.0 for s in sirens)
    assert len(radios) == 1  # one district in this test city
    assert radios[0].backup_fuel_hours == 8.0
    assert len(resilience) == 1  # one district with a flaggable school
    assert resilience[0].cell_id == "c1"


def test_synthetic_t0d_site_ids_do_not_collide_with_real_sites():
    school = make_site("s1", "c1", tier=Tier.T1, kind="school")
    city = make_city([make_cell("c1", "d1", 1000, site_ids=("s1",))], sites=[school])
    synthetic = build_synthetic_t0d_sites(city)
    assert all(s.id != "s1" for s in synthetic)
    assert len({s.id for s in synthetic}) == len(synthetic)
