"""Unit tests for the S8 mobile hub assignment (docs/API.md "Mobile hub assignment"):
resilience-hub discovery, the synthetic volunteer pool, and the greedy nearest/SoC assignment."""

from __future__ import annotations

from lumen_sim.domain import Cell, City, District, Site, Tier
from lumen_sim.engine.hub_assignment import (
    CHARGERS_PER_HUB,
    RESERVE_SOC_FLOOR_PCT,
    HubAssignmentResult,
    ResilienceHub,
    VolunteerVehicle,
    assign_hubs,
    resilience_hubs,
    synthetic_volunteer_pool,
)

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


def _city(cells: list[Cell], sites: list[Site]) -> City:
    return City(
        id="tallinn", name="Tallinn", bbox=(24.5, 59.3, 24.9, 59.5),
        districts=(District(id="d1", name="D1", cell_ids=tuple(c.id for c in cells)),),
        cells=tuple(cells), sites=tuple(sites), edges=(),
    )


# --- resilience_hubs ----------------------------------------------------------


def test_resilience_hubs_includes_t1_shelter_kinds_and_t0d_resilience_centres():
    # Bug fix regression (S8, Opus review HIGH #5): the real OSM pipeline never tags anything
    # `kind == "shelter"` -- the real T1 shelter-kind candidates are `domain.SHELTER_KINDS`
    # (`school`/`community_centre`/`sports_hall`). A fixture that used the literal (non-real)
    # "shelter" string here made this test pass against the old, wrong filter.
    cells = [_cell("c1", 59.40, 24.70)]
    sites = [
        _site("shelter-1", Tier.T1, "school", "c1", 59.40, 24.70),
        _site("shelter-2", Tier.T1, "community_centre", "c1", 59.40, 24.70),
        _site("shelter-3", Tier.T1, "sports_hall", "c1", 59.40, 24.70),
        _site("rc-1", Tier.T0D, "resilience_centre", "c1", 59.40, 24.70),
        _site("hospital-1", Tier.T0, "hospital", "c1", 59.40, 24.70),  # not a hub
        # The literal "shelter" kind matches no real site and must NOT count as a hub.
        _site("not-a-real-kind", Tier.T1, "shelter", "c1", 59.40, 24.70),
    ]
    hubs = resilience_hubs(_city(cells, sites))
    hub_site_ids = {h.site_id for h in hubs}
    assert hub_site_ids == {"shelter-1", "shelter-2", "shelter-3", "rc-1"}


def test_resilience_hubs_v2g_flag_is_deterministic():
    cells = [_cell("c1", 59.40, 24.70)]
    sites = [_site("shelter-1", Tier.T1, "school", "c1", 59.40, 24.70)]
    city = _city(cells, sites)
    first = resilience_hubs(city)[0]
    second = resilience_hubs(city)[0]
    assert first.v2g_capable == second.v2g_capable
    assert first.chargers == (CHARGERS_PER_HUB if first.v2g_capable else 0)


def test_resilience_hubs_v2g_capable_share_is_roughly_documented():
    # A large sample of distinct site ids should land near the documented 25% share -- a loose
    # statistical bound, not an exact count (deterministic hash, not a fair coin).
    cells = [_cell("c1", 59.40, 24.70)]
    sites = [_site(f"shelter-{i}", Tier.T1, "school", "c1", 59.40, 24.70) for i in range(400)]
    hubs = resilience_hubs(_city(cells, sites))
    share = sum(1 for h in hubs if h.v2g_capable) / len(hubs)
    assert 0.15 < share < 0.35


# --- synthetic_volunteer_pool --------------------------------------------------


def test_synthetic_volunteer_pool_skips_zero_population_cells():
    cells = [_cell("c1", 59.40, 24.70, population=1000), _cell("c2", 59.41, 24.71, population=0)]
    pool = synthetic_volunteer_pool(_city(cells, []))
    assert all(v.cell_id != "c2" for v in pool)
    assert any(v.cell_id == "c1" for v in pool)


def test_synthetic_volunteer_pool_soc_within_documented_band():
    cells = [_cell(f"c{i}", 59.40 + i * 0.01, 24.70) for i in range(10)]
    pool = synthetic_volunteer_pool(_city(cells, []))
    assert pool
    assert all(0.0 <= v.soc_pct <= 100.0 for v in pool)


# --- assign_hubs ----------------------------------------------------------------


def _hub(
    hub_id: str, cell_id: str, lat: float, lon: float, v2g_capable: bool = True, chargers: int = 1,
) -> ResilienceHub:
    return ResilienceHub(
        hub_id=hub_id, site_id=hub_id, name=hub_id, cell_id=cell_id, tier="T1",
        v2g_capable=v2g_capable, chargers=chargers if v2g_capable else 0, lat=lat, lon=lon,
    )


def _volunteer(
    vid: str, cell_id: str, lat: float, lon: float, soc_pct: float = 80.0, battery_kwh: float = 60.0,
) -> VolunteerVehicle:
    return VolunteerVehicle(
        vehicle_id=vid, cell_id=cell_id, lat=lat, lon=lon, battery_kwh=battery_kwh, soc_pct=soc_pct,
        source="synthetic",
    )


def test_assign_hubs_skips_non_v2g_capable_hubs():
    hub = _hub("h1", "c1", 59.40, 24.70, v2g_capable=False)
    volunteer = _volunteer("v1", "c1", 59.40, 24.70)
    results = assign_hubs([hub], [volunteer], powered_hub_ids=frozenset())
    assert results[0].assigned == []
    assert results[0].queue == []


def test_assign_hubs_picks_nearest_first():
    hub = _hub("h1", "c1", 59.40, 24.70, chargers=1)
    near = _volunteer("near", "c2", 59.401, 24.701)
    far = _volunteer("far", "c3", 59.50, 24.90)
    results = assign_hubs([hub], [far, near], powered_hub_ids=frozenset())
    result = results[0]
    assert len(result.assigned) == 1
    assert result.assigned[0].vehicle_id == "near"
    assert len(result.queue) == 1
    assert result.queue[0][0] == "far"


def test_assign_hubs_respects_charger_capacity():
    hub = _hub("h1", "c1", 59.40, 24.70, chargers=2)
    volunteers = [_volunteer(f"v{i}", "c1", 59.40, 24.70) for i in range(5)]
    result = assign_hubs([hub], volunteers, powered_hub_ids=frozenset())[0]
    assert len(result.assigned) == 2
    assert len(result.queue) == 3


def test_assign_hubs_skips_vehicles_below_reserve_after_travel_cost():
    hub = _hub("h1", "c1", 59.40, 24.70, chargers=1)
    # 30% SoC and far enough away that travel cost drops it under the reserve floor.
    low_soc_far = _volunteer("low", "c2", 60.0, 25.5, soc_pct=RESERVE_SOC_FLOOR_PCT + 0.5)
    result = assign_hubs([hub], [low_soc_far], powered_hub_ids=frozenset())[0]
    assert result.assigned == []


def test_assign_hubs_does_not_double_assign_across_hubs():
    hub_a = _hub("ha", "c1", 59.40, 24.70, chargers=1)
    hub_b = _hub("hb", "c1", 59.40, 24.70, chargers=1)
    volunteer = _volunteer("v1", "c1", 59.40, 24.70)
    results = assign_hubs([hub_a, hub_b], [volunteer], powered_hub_ids=frozenset())
    assigned_counts = [len(r.assigned) for r in results]
    assert sorted(assigned_counts) == [0, 1]


def test_assign_hubs_reports_powered_state_from_energised_cells():
    hub = _hub("h1", "c1", 59.40, 24.70, chargers=1)
    result = assign_hubs([hub], [], powered_hub_ids=frozenset({"h1"}))[0]
    assert result.powered is True

    result_dark = assign_hubs([hub], [], powered_hub_ids=frozenset())[0]
    assert result_dark.powered is False


def test_assign_hubs_kw_kwh_committed_sum_assigned():
    hub = _hub("h1", "c1", 59.40, 24.70, chargers=2)
    volunteers = [_volunteer("v1", "c1", 59.40, 24.70), _volunteer("v2", "c1", 59.40, 24.70)]
    result = assign_hubs([hub], volunteers, powered_hub_ids=frozenset())[0]
    assert isinstance(result, HubAssignmentResult)
    assert result.kw_committed == sum(a.kw_committed for a in result.assigned)
    assert result.kwh_committed == round(sum(a.kwh_committed for a in result.assigned), 2)
