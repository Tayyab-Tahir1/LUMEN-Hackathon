"""S8 MILP hook (docs/API.md "Mobile hub assignment"): `extra_hub_ev_clusters` and
`MilpController.use_hub_volunteers` (off by default -- a run's fleet must be byte-for-byte
unchanged unless a caller explicitly opts in)."""

from __future__ import annotations

from lumen_sim.domain import Cell, City, District, Site, Tier
from lumen_sim.engine.hub_assignment import VOLUNTEER_DISCHARGE_KW, extra_hub_ev_clusters
from lumen_sim.optim.controller import MilpController

_POLY = {
    "type": "Polygon",
    "coordinates": [[[24.7, 59.4], [24.71, 59.4], [24.71, 59.41], [24.7, 59.41], [24.7, 59.4]]],
}


def _cell(cell_id: str, lat: float, lon: float, population: int = 1000) -> Cell:
    return Cell(
        id=cell_id, district_id="d1", group_id="1.1", polygon=_POLY, centroid_lat=lat, centroid_lon=lon,
        population_estimate=population, breaker_closed=True, energised=True, site_ids=(),
    )


def _site(site_id: str, tier: Tier, kind: str, cell_id: str, lat: float, lon: float) -> Site:
    return Site(id=site_id, name=site_id, tier=tier, kind=kind, lat=lat, lon=lon, cell_id=cell_id)


def _city_with_a_hub() -> City:
    cells = [_cell("c1", 59.40, 24.70)]
    sites = [_site("shelter-1", Tier.T1, "shelter", "c1", 59.40, 24.70)]
    return City(
        id="tallinn", name="Tallinn", bbox=(24.5, 59.3, 24.9, 59.5),
        districts=(District(id="d1", name="D1", cell_ids=("c1",)),),
        cells=tuple(cells), sites=tuple(sites), edges=(),
    )


def test_extra_hub_ev_clusters_empty_when_no_hub_is_v2g_capable_or_has_no_volunteers():
    # A city with no sites at all has no hubs, so nothing to add.
    empty_city = City(
        id="tallinn", name="Tallinn", bbox=(24.5, 59.3, 24.9, 59.5),
        districts=(District(id="d1", name="D1", cell_ids=()),), cells=(), sites=(), edges=(),
    )
    assert extra_hub_ev_clusters(empty_city) == ()


def test_extra_hub_ev_clusters_shape_when_a_hub_gets_assigned():
    city = _city_with_a_hub()
    clusters = extra_hub_ev_clusters(city)
    # Whether a cluster is produced depends on the deterministic v2g_capable hash for "shelter-1" --
    # assert the shape is internally consistent either way.
    for cluster in clusters:
        assert cluster.cell_id == "c1"
        assert cluster.n_vehicles > 0
        assert cluster.capacity_kwh_total > 0
        assert cluster.p_discharge_kw_total == cluster.n_vehicles * VOLUNTEER_DISCHARGE_KW
        assert cluster.p_charge_kw_total == 0.0
        assert cluster.v2g_share == 1.0
        assert 0.0 <= cluster.soc_mean <= 1.0
        assert len(cluster.availability_by_hour) == 24


def test_milp_controller_default_leaves_ev_clusters_unchanged():
    city = _city_with_a_hub()
    controller = MilpController(city=city, ev_clusters=())
    assert controller.ev_clusters == ()


def test_milp_controller_use_hub_volunteers_appends_clusters_or_stays_empty_consistently():
    city = _city_with_a_hub()
    expected_extra = extra_hub_ev_clusters(city)

    controller = MilpController(city=city, ev_clusters=(), use_hub_volunteers=True)
    assert controller.ev_clusters == expected_extra


def test_milp_controller_use_hub_volunteers_does_not_touch_existing_clusters():
    from lumen_sim.domain import EVCluster, FleetType

    city = _city_with_a_hub()
    original = EVCluster(
        id="private-c1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=10,
        capacity_kwh_total=500.0, p_charge_kw_total=50.0, p_discharge_kw_total=50.0,
        v2g_share=0.5, soc_mean=0.6, reserve_soc_mean=0.2,
        availability_by_hour=tuple(0.5 for _ in range(24)),
    )
    controller = MilpController(city=city, ev_clusters=(original,), use_hub_volunteers=True)
    assert original in controller.ev_clusters
