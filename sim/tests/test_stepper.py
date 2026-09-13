from datetime import UTC, datetime

import pytest
import shapely.geometry

from lumen_sim.domain import Cell, City, District, Genset, Site, Tier
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.engine.state import Actions
from lumen_sim.engine.stepper import TICK_HOURS, Stepper

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))


class _NoOpController:
    """Never cuts anything, never runs a genset -- used to check the "grid always up" baseline."""

    def decide(self, state, forecast):
        return Actions()


class _AlwaysCutAndRunAllGensets:
    """Forces `cut_cells` off and requests every genset the state shows it -- how much DER that
    actually delivers depends entirely on the Stepper-owned genset fleet/fuel for the scenario."""

    def __init__(self, cut_cells: frozenset[str]):
        self.cut_cells = frozenset(cut_cells)

    def decide(self, state, forecast):
        genset_on = {g.id: True for g in state.der.gensets}
        # these tests exercise cross-site pooling, which only a coordinated controller gets
        return Actions(forced_off_cells=self.cut_cells, genset_on=genset_on, islanding_mode="coordinated")


class _TierExemptCut:
    def __init__(self, cut_cells: frozenset[str]):
        self.cut_cells = frozenset(cut_cells)

    def decide(self, state, forecast):
        return Actions(forced_off_cells=self.cut_cells, tier_exempt=True)


def make_city() -> City:
    cell = Cell(
        id="c1", district_id="d1", group_id="1.1", polygon=SQUARE,
        centroid_lat=59.4, centroid_lon=24.7, population_estimate=1000,
        breaker_closed=True, energised=True, site_ids=("h1",),
    )
    site = Site(id="h1", name="Hospital", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7, cell_id="c1")
    district = District(id="d1", name="D1", polygon=SQUARE, cell_ids=("c1",))
    return City(
        id="tallinn", name="Test", bbox=(0, 0, 1, 1),
        districts=[district], cells=[cell], sites=[site], edges=[],
    )


def test_stepper_with_grid_always_up_has_no_shed():
    city = make_city()
    stepper = Stepper(
        city=city, hazard_events=(), weather_by_tick=(0.0,) * 4,
        start=datetime(2026, 1, 1, tzinfo=UTC),
    )
    result = stepper.run(_NoOpController(), n_ticks=4)
    assert all(v == 0.0 for v in result.essential_shed_kwh_by_tier.values())
    assert all(v == 0.0 for v in result.comfort_shed_kwh_by_tier.values())
    assert result.survival_hours_by_tier[Tier.T0] == 4 * TICK_HOURS


def test_stepper_records_shed_and_shortened_survival_when_der_is_insufficient():
    city = make_city()
    stepper = Stepper(
        city=city, hazard_events=(), weather_by_tick=(0.0,) * 4,
        start=datetime(2026, 1, 1, tzinfo=UTC), gensets=(),  # no genset at all -> zero DER
    )
    controller = _AlwaysCutAndRunAllGensets(cut_cells=frozenset({"c1"}))
    result = stepper.run(controller, n_ticks=4)
    assert result.essential_shed_kwh_by_tier[Tier.T0] > 0
    assert result.survival_hours_by_tier[Tier.T0] == 0.0  # essential shed from the very first tick


def test_stepper_survival_ignores_comfort_only_shedding():
    # DER covers the hospital's essential demand fully but not its comfort demand -> essential
    # survival must span the whole run even though comfort is shed throughout.
    city = make_city()
    genset = Genset(id="g1", cell_id="c1", kw=1_000_000.0, fuel_hours=1_000.0, min_load_frac=0.0)
    stepper = Stepper(
        city=city, hazard_events=(), weather_by_tick=(0.0,) * 4,
        start=datetime(2026, 1, 1, tzinfo=UTC), gensets=(genset,),
    )
    controller = _AlwaysCutAndRunAllGensets(cut_cells=frozenset({"c1"}))
    result = stepper.run(controller, n_ticks=4)
    assert result.essential_shed_kwh_by_tier[Tier.T0] == 0.0
    assert result.survival_hours_by_tier[Tier.T0] == 4 * TICK_HOURS


def test_stepper_applies_hazard_events_before_controller_forced_off():
    city = make_city()
    event = HazardEvent(
        trigger_tick=0, affected_cell_ids=frozenset({"c1"}),
        curve=RestorationCurve.STEP, restoration_start_tick=2,
    )
    stepper = Stepper(
        city=city, hazard_events=(event,), weather_by_tick=(0.0,) * 4,
        start=datetime(2026, 1, 1, tzinfo=UTC),
    )
    result = stepper.run(_NoOpController(), n_ticks=4)
    # de-energised for ticks 0-1 (no DER offered), grid back for ticks 2-3 -> some shed, not all
    total_t0_essential = (
        result.essential_served_kwh_by_tier[Tier.T0] + result.essential_shed_kwh_by_tier[Tier.T0]
    )
    assert 0 < result.essential_shed_kwh_by_tier[Tier.T0] < total_t0_essential


def test_stepper_keeps_exempt_tiers_on_grid_for_a_tier_exempt_forced_off_cell():
    city = make_city()
    stepper = Stepper(
        city=city, hazard_events=(), weather_by_tick=(0.0,) * 4,
        start=datetime(2026, 1, 1, tzinfo=UTC),
    )
    result = stepper.run(_TierExemptCut(frozenset({"c1"})), n_ticks=4)
    assert result.essential_shed_kwh_by_tier[Tier.T0] == 0.0  # hospital (T0) stays on grid
    assert result.survival_hours_by_tier[Tier.T0] == 4 * TICK_HOURS
    assert result.comfort_shed_kwh_by_tier[Tier.T3] > 0.0  # residential (T3) is actually curtailed


def test_stepper_reports_island_pooling_across_two_connected_deenergised_cells():
    # a hospital cell with no genset served from a neighbour's genset via the feeder edge --
    # demonstrates C1's island pooling through the real Stepper/controller path, not just the
    # synthetic islands.py unit tests.
    from lumen_sim.domain import FeederEdge

    hospital_cell = Cell(
        id="hosp", district_id="d1", group_id="1.1", polygon=SQUARE,
        centroid_lat=59.4, centroid_lon=24.7, population_estimate=0,
        breaker_closed=True, energised=True, site_ids=("h1",),
    )
    genset_cell = Cell(
        id="gen", district_id="d1", group_id="1.1", polygon=SQUARE,
        centroid_lat=59.4, centroid_lon=24.7, population_estimate=0,
        breaker_closed=True, energised=True, site_ids=("r1",),
    )
    hospital_site = Site(
        id="h1", name="Hospital", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7, cell_id="hosp",
    )
    resilience_site = Site(
        id="r1", name="Resilience", tier=Tier.T0D, kind="resilience_centre",
        lat=59.4, lon=24.7, cell_id="gen",
    )
    district = District(id="d1", name="D1", polygon=SQUARE, cell_ids=("hosp", "gen"))
    edge = FeederEdge(a="hosp", b="gen", cap_kw=1_000_000.0, energised=True)
    city = City(
        id="tallinn", name="Test", bbox=(0, 0, 1, 1),
        districts=[district], cells=[hospital_cell, genset_cell],
        sites=[hospital_site, resilience_site], edges=[edge],
    )
    genset = Genset(id="g1", cell_id="gen", kw=1_000_000.0, fuel_hours=1_000.0, min_load_frac=0.0)
    stepper = Stepper(
        city=city, hazard_events=(), weather_by_tick=(0.0,) * 4,
        start=datetime(2026, 1, 1, tzinfo=UTC), gensets=(genset,),
    )
    controller = _AlwaysCutAndRunAllGensets(cut_cells=frozenset({"hosp", "gen"}))
    result = stepper.run(controller, n_ticks=4)
    assert result.essential_shed_kwh_by_tier[Tier.T0] == 0.0  # hospital served via the island
    assert result.max_island_cell_count == 2
    assert result.ticks_with_active_pooling == 4


def test_stepper_energy_balance_holds_over_a_full_multi_tick_run():
    # served + shed must equal total demand for every tier, summed over the whole run -- no
    # tick's dispatch may fabricate or drop energy, whichever controller/hazard mix is in play.
    city = make_city()
    event = HazardEvent(
        trigger_tick=1, affected_cell_ids=frozenset({"c1"}),
        curve=RestorationCurve.STEP, restoration_start_tick=3,
    )
    genset = Genset(id="g1", cell_id="c1", kw=10.0, fuel_hours=1.0, min_load_frac=0.3)
    stepper = Stepper(
        city=city, hazard_events=(event,), weather_by_tick=(0.0,) * 6,
        start=datetime(2026, 1, 1, tzinfo=UTC), gensets=(genset,),
    )
    controller = _AlwaysCutAndRunAllGensets(cut_cells=frozenset({"c1"}))
    result = stepper.run(controller, n_ticks=6)

    sites_by_cell = stepper._sites_by_cell()
    total_essential_demand_kwh = 0.0
    total_comfort_demand_kwh = 0.0
    for tick in range(6):
        demand = stepper.demand_by_cell(tick, sites_by_cell)
        for tier_demand in demand["c1"].values():
            total_essential_demand_kwh += tier_demand.essential_kw * TICK_HOURS
            total_comfort_demand_kwh += tier_demand.comfort_kw * TICK_HOURS

    total_essential_accounted = sum(result.essential_served_kwh_by_tier.values()) + sum(
        result.essential_shed_kwh_by_tier.values()
    )
    total_comfort_accounted = sum(result.comfort_served_kwh_by_tier.values()) + sum(
        result.comfort_shed_kwh_by_tier.values()
    )
    assert total_essential_accounted == pytest.approx(total_essential_demand_kwh, abs=1e-6)
    assert total_comfort_accounted == pytest.approx(total_comfort_demand_kwh, abs=1e-6)


def test_stepper_grid_import_cap_lets_controller_shed_while_grid_is_up():
    # H3: a controller can see a demand-exceeding-cap deficit and shed even though the hazard
    # timeline never de-energises the cell at all.
    city = make_city()

    class _CutOnDeficit:
        def decide(self, state, forecast):
            total_demand = sum(td.total_kw for td in state.demand_by_cell["c1"].values())
            if state.grid_import_cap_kw is not None and total_demand > state.grid_import_cap_kw:
                return Actions(forced_off_cells=frozenset({"c1"}))
            return Actions()

    stepper = Stepper(
        city=city, hazard_events=(), weather_by_tick=(0.0,) * 4,
        start=datetime(2026, 1, 1, tzinfo=UTC), grid_import_cap_kw=0.0,
    )
    result = stepper.run(_CutOnDeficit(), n_ticks=4)
    assert result.essential_shed_kwh_by_tier[Tier.T0] > 0.0
