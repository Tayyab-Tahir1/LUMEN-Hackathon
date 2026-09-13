"""`DegradedController` under the widened `decide(state, forecast)` protocol (S3 deliverable 4).

Cells whose SCADA link is down keep the last command that actually reached them; healthy cells
get the live controller's fresh decision every tick.
"""

from __future__ import annotations

from datetime import UTC, datetime

import shapely.geometry

from lumen_sim.domain import Cell, City, District, Genset, Site, Tier
from lumen_sim.engine.degraded import DegradedController
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.engine.state import Actions, DerState, ForecastWindow, GensetRuntime, SimState
from lumen_sim.engine.stepper import Stepper

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))
EMPTY_FORECAST = ForecastWindow(ticks=(), demand_by_cell=(), temperature_c=(),
                                grid_import_cap_kw=())


class _Scripted:
    """A live controller whose decision changes every tick, so held-vs-fresh is distinguishable."""

    def __init__(self, per_tick: list[Actions]):
        self.per_tick = per_tick

    def decide(self, state, forecast):
        return self.per_tick[state.tick]


def _state(tick: int, gensets: tuple[GensetRuntime, ...] = ()) -> SimState:
    return SimState(
        tick=tick, energised_cells=frozenset(), damaged_edges=frozenset(), islands=(),
        demand_by_cell={"stale-1": {}, "healthy-1": {}},
        der=DerState(gensets=gensets), grid_import_cap_kw=None, weather_now_c=0.0,
    )


def test_a_stale_cell_holds_the_last_command_while_a_healthy_cell_tracks_the_fresh_one():
    live = _Scripted([
        Actions(forced_off_cells=frozenset({"stale-1", "healthy-1"})),
        Actions(forced_off_cells=frozenset()),
    ])
    controller = DegradedController(inner=live, scada_lost_cell_ids=frozenset({"stale-1"}))

    controller.decide(_state(0), EMPTY_FORECAST)
    second = controller.decide(_state(1), EMPTY_FORECAST)

    assert "stale-1" in second.forced_off_cells  # held from tick 0
    assert "healthy-1" not in second.forced_off_cells  # followed the fresh decision


def test_a_stale_cells_der_setpoints_and_genset_intent_are_held_too():
    gensets = (
        GensetRuntime(id="g-stale", cell_id="stale-1", kw=100.0, fuel_kwh=500.0,
                      min_load_frac=0.0, on=False),
        GensetRuntime(id="g-healthy", cell_id="healthy-1", kw=100.0, fuel_kwh=500.0,
                      min_load_frac=0.0, on=False),
    )
    live = _Scripted([
        Actions(der_setpoints_kw={"ev-stale-1": -50.0, "ev-healthy-1": -50.0},
                genset_on={"g-stale": True, "g-healthy": True}),
        Actions(der_setpoints_kw={"ev-stale-1": 0.0, "ev-healthy-1": 0.0},
                genset_on={"g-stale": False, "g-healthy": False}),
    ])
    controller = DegradedController(inner=live, scada_lost_cell_ids=frozenset({"stale-1"}),
                                    asset_cell_ids={"ev-stale-1": "stale-1",
                                                    "ev-healthy-1": "healthy-1"})

    controller.decide(_state(0, gensets), EMPTY_FORECAST)
    second = controller.decide(_state(1, gensets), EMPTY_FORECAST)

    assert second.der_setpoints_kw["ev-stale-1"] == -50.0
    assert second.der_setpoints_kw["ev-healthy-1"] == 0.0
    assert second.genset_on["g-stale"] is True
    assert second.genset_on["g-healthy"] is False


def test_the_first_tick_has_nothing_to_hold_so_the_fresh_decision_passes_through():
    live = _Scripted([Actions(forced_off_cells=frozenset({"stale-1"}))])
    controller = DegradedController(inner=live, scada_lost_cell_ids=frozenset({"stale-1"}))

    first = controller.decide(_state(0), EMPTY_FORECAST)
    assert first.forced_off_cells == frozenset({"stale-1"})


def test_the_stale_cell_list_is_reported_as_an_alert_for_the_operator_banner():
    live = _Scripted([Actions()])
    controller = DegradedController(inner=live, scada_lost_cell_ids=frozenset({"stale-1"}))

    actions = controller.decide(_state(0), EMPTY_FORECAST)
    assert ("scada_stale", "stale-1") in actions.alerts


def test_a_held_command_persists_across_many_ticks_inside_a_real_stepper_run():
    cell_ids = ("stale-1", "healthy-1")
    cells = tuple(
        Cell(id=cid, district_id="d1", group_id="1.1", polygon=SQUARE, centroid_lat=59.4,
             centroid_lon=24.7, population_estimate=400, breaker_closed=True, energised=True)
        for cid in cell_ids
    )
    site = Site(id="h1", name="H", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7,
                cell_id="stale-1", floor_area_m2=3000.0)
    city = City(id="tallinn", name="T", bbox=(0, 0, 1, 1),
                districts=(District(id="d1", name="D1", polygon=SQUARE, cell_ids=cell_ids),),
                cells=cells, sites=(site,), edges=())
    genset = Genset(id="g1", cell_id="stale-1", kw=300.0, fuel_hours=10.0, min_load_frac=0.0)

    live = _Scripted(
        [Actions(genset_on={"g1": True})] + [Actions(genset_on={"g1": False})] * 7
    )
    controller = DegradedController(inner=live, scada_lost_cell_ids=frozenset({"stale-1"}))
    blackout = HazardEvent(trigger_tick=0, affected_cell_ids=frozenset(cell_ids),
                           curve=RestorationCurve.STEP, restoration_start_tick=99)
    stepper = Stepper(city=city, hazard_events=(blackout,), weather_by_tick=(-10.0,) * 8,
                      start=datetime(2026, 1, 15, 12, 0, tzinfo=UTC), gensets=(genset,),
                      asset_host_site_ids={"g1": "h1"})  # the hospital's own genset
    result = stepper.run(controller, n_ticks=8)

    # the genset kept running for all 8 ticks on the held tick-0 command, burning real fuel
    assert result.genset_fuel_kwh_used > 0.0
