"""Islanding modes: site-local dispatch for current practice, coordinated islanding for Lumen.

A hospital genset sits behind the hospital's transfer switch and feeds only that site; a home V2G
car feeds only its own house. Only a controller that emits `islanding_mode="coordinated"` pools DER
across sites and cells (docs/ENGINE.md, "Islanding modes").
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import shapely.geometry

from lumen_sim.domain import Cell, City, District, EVCluster, FeederEdge, FleetType, Genset, Site, Tier
from lumen_sim.engine.der_sources import DerKind, DerSource
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.engine.islands import DispatchIsland
from lumen_sim.engine.records import collect_ticks
from lumen_sim.engine.state import Actions
from lumen_sim.engine.stepper import Stepper
from lumen_sim.engine.tick_dispatch import island_has_grid_former

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))
START = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def _city() -> City:
    """c1: hospital h1 (with genset), school s1, 500 residents. c2: hospital h2, no DER. Tied."""
    cells = (
        Cell(id="c1", district_id="d1", group_id="1.1", polygon=SQUARE, centroid_lat=59.4,
             centroid_lon=24.7, population_estimate=500, breaker_closed=True, energised=True),
        Cell(id="c2", district_id="d1", group_id="1.1", polygon=SQUARE, centroid_lat=59.4,
             centroid_lon=24.7, population_estimate=0, breaker_closed=True, energised=True),
    )
    sites = (
        Site(id="h1", name="H1", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7, cell_id="c1"),
        Site(id="s1", name="S1", tier=Tier.T1, kind="school", lat=59.4, lon=24.7, cell_id="c1"),
        Site(id="h2", name="H2", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7, cell_id="c2"),
    )
    return City(id="tallinn", name="T", bbox=(0, 0, 1, 1),
                districts=(District(id="d1", name="D1", polygon=SQUARE, cell_ids=("c1", "c2")),),
                cells=cells, sites=sites,
                edges=(FeederEdge(a="c1", b="c2", cap_kw=1_000_000.0, energised=True),))


def _ev() -> EVCluster:
    return EVCluster(id="ev-c1", cell_id="c1", fleet_type=FleetType.private, n_vehicles=10,
                     capacity_kwh_total=400.0, p_charge_kw_total=100.0, p_discharge_kw_total=100.0,
                     v2g_share=1.0, soc_mean=0.8, reserve_soc_mean=0.2, availability_by_hour=(1.0,) * 24)


class _Blackout:
    def __init__(self, mode: str, cut: frozenset[str] = frozenset(), tier_exempt: bool = False):
        self.mode, self.cut, self.tier_exempt = mode, cut, tier_exempt

    def decide(self, state, forecast):
        return Actions(forced_off_cells=self.cut, tier_exempt=self.tier_exempt,
                       genset_on={"g1": True}, der_setpoints_kw={"ev-c1": -50.0},
                       islanding_mode=self.mode)


def _run(controller, hosts=None, dark=frozenset({"c1", "c2"})):
    outage = HazardEvent(trigger_tick=0, affected_cell_ids=dark, curve=RestorationCurve.STEP,
                         restoration_start_tick=99)
    stepper = Stepper(city=_city(), hazard_events=(outage,) if dark else (), weather_by_tick=(0.0,) * 2,
                      start=START, gensets=(Genset(id="g1", cell_id="c1", kw=1_000_000.0,
                                                   fuel_hours=100.0, min_load_frac=0.0),),
                      ev_clusters=(_ev(),),
                      asset_host_site_ids={"g1": "h1"} if hosts is None else hosts)
    (record, _) = collect_ticks(lambda on_tick: stepper.run(controller, n_ticks=2, on_tick=on_tick))
    return record


def _cell(record, cell_id: str, tier: Tier):
    return next(row for row in record.cells if row.cell_id == cell_id and row.tier == tier.value)


def _produced(record, asset_id: str) -> float:
    return next(row.produced_kw for row in record.der if row.asset_id == asset_id)


def test_site_local_genset_feeds_only_its_own_hospital():
    record = _run(_Blackout("site_local"))

    hospital = _cell(record, "c1", Tier.T0)
    assert hospital.essential_shed_kw == pytest.approx(0.0)
    assert hospital.comfort_shed_kw == pytest.approx(0.0)
    assert _produced(record, "g1") == pytest.approx(hospital.essential_served_kw + hospital.comfort_served_kw)
    assert _cell(record, "c1", Tier.T1).essential_served_kw == 0.0  # the school next door stays dark
    assert _cell(record, "c2", Tier.T0).essential_served_kw == 0.0  # so does the neighbouring hospital
    assert record.islands == []


def test_site_local_v2g_car_feeds_only_its_own_house():
    record = _run(_Blackout("site_local"))

    residential = _cell(record, "c1", Tier.T3)
    served = residential.essential_served_kw + residential.comfort_served_kw
    assert 0.0 < served <= 50.0 + 1e-6
    assert _produced(record, "ev-c1") == pytest.approx(served)


def test_an_asset_wired_to_no_site_serves_nothing_in_site_local_mode():
    record = _run(_Blackout("site_local"), hosts={})
    assert _produced(record, "g1") == 0.0
    assert _cell(record, "c1", Tier.T0).essential_served_kw == 0.0


def test_a_hospital_genset_idles_while_its_hospital_stays_on_a_priority_feeder():
    record = _run(_Blackout("site_local", cut=frozenset({"c1"}), tier_exempt=True), dark=frozenset())
    assert _produced(record, "g1") == 0.0
    assert _cell(record, "c1", Tier.T0).essential_shed_kw == 0.0


def test_coordinated_islanding_carries_the_same_genset_to_the_school_and_the_neighbour():
    record = _run(_Blackout("coordinated"))

    assert _cell(record, "c1", Tier.T1).essential_shed_kw == pytest.approx(0.0)
    assert _cell(record, "c2", Tier.T0).essential_shed_kw == pytest.approx(0.0)
    assert record.islands[0].dark_cell_ids == ["c1", "c2"]


def test_current_practice_defaults_to_site_local_islanding():
    assert Actions().islanding_mode == "site_local"


def test_an_island_needs_a_grid_forming_source_or_a_live_transit_feeder():
    dark_only = DispatchIsland(dark=frozenset({"a"}), transit=frozenset())
    genset = DerSource("g", "a", DerKind.genset, 10.0)

    assert not island_has_grid_former(dark_only, ())
    assert island_has_grid_former(dark_only, (genset,))
    assert island_has_grid_former(DispatchIsland(dark=frozenset({"a"}), transit=frozenset({"b"})), ())
