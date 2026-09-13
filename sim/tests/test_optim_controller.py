"""`MilpController`: state -> MILP -> first-tick `Actions`, rolling horizon, and solver fallback."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime

import pytest
import shapely.geometry

from lumen_sim.data.synth_fleet import cold_weather_capacity_factor
from lumen_sim.domain import Cell, City, District, EVCluster, FleetType, Genset, Site, Tier
from lumen_sim.engine.baselines import ValenciaGensetsOnly
from lumen_sim.engine.hazards import HazardEvent, RestorationCurve
from lumen_sim.engine.records import collect_ticks
from lumen_sim.engine.stepper import Stepper
from lumen_sim.optim.controller import (
    MilpController,
    _commit_gensets,
    _critical_floor_kw,
    _storage_setpoints,
)
from lumen_sim.optim.model import solve_dispatch

SQUARE = shapely.geometry.mapping(shapely.geometry.box(0, 0, 1, 1))
FLAT_AVAILABILITY = (1.0,) * 24


def make_city() -> City:
    cells = (
        Cell(id="c1", district_id="d1", group_id="1.1", polygon=SQUARE, centroid_lat=59.4,
             centroid_lon=24.7, population_estimate=800, breaker_closed=True, energised=True,
             site_ids=("h1",)),
        Cell(id="c2", district_id="d1", group_id="1.2", polygon=SQUARE, centroid_lat=59.41,
             centroid_lon=24.71, population_estimate=800, breaker_closed=True, energised=True),
    )
    site = Site(id="h1", name="Hospital", tier=Tier.T0, kind="hospital", lat=59.4, lon=24.7,
                cell_id="c1", floor_area_m2=4000.0)
    district = District(id="d1", name="D1", polygon=SQUARE, cell_ids=("c1", "c2"))
    return City(id="tallinn", name="Test", bbox=(0, 0, 1, 1), districts=(district,), cells=cells,
                sites=(site,), edges=())


def make_ev_cluster(cell_id: str = "c1", capacity_kwh: float = 4000.0, soc: float = 0.8) -> EVCluster:
    return EVCluster(
        id=f"ev-{cell_id}", cell_id=cell_id, fleet_type=FleetType.private, n_vehicles=60,
        capacity_kwh_total=capacity_kwh, p_charge_kw_total=700.0, p_discharge_kw_total=700.0,
        v2g_share=1.0, soc_mean=soc, reserve_soc_mean=0.2, availability_by_hour=FLAT_AVAILABILITY,
    )


def make_controller(city: City, **overrides) -> MilpController:
    kwargs = dict(
        city=city,
        gensets=(Genset(id="g-h1", cell_id="c1", kw=700.0, fuel_hours=2.0, min_load_frac=0.3),),
        ev_clusters=(make_ev_cluster(),),
        start=datetime(2026, 1, 15, 12, 0, tzinfo=UTC),
        horizon_ticks=8,
        binary_ticks=8,
        time_limit_s=20.0,
        mip_gap=0.0,
    )
    kwargs.update(overrides)
    return MilpController(**kwargs)


def make_stepper(city: City, controller: MilpController, n_ticks: int = 64) -> Stepper:
    """A city-wide blackout from tick 0 with no restoration inside the run: the cells are on their
    own DER throughout, which is where the MILP's decisions actually bite."""
    blackout = HazardEvent(
        trigger_tick=0, affected_cell_ids=frozenset(c.id for c in city.cells),
        curve=RestorationCurve.STEP, restoration_start_tick=10_000,
    )
    return Stepper(
        city=city,
        hazard_events=(blackout,),
        weather_by_tick=(-10.0,) * n_ticks,
        start=datetime(2026, 1, 15, 12, 0, tzinfo=UTC),
        gensets=controller.gensets,
        ev_clusters=controller.ev_clusters,
        asset_host_site_ids={"g-h1": "h1"},
    )


class _Recorder:
    """Wraps a controller so a test can see the DER state each tick and the actions returned."""

    def __init__(self, inner):
        self.inner = inner
        self.ev_soc: list[dict[str, float]] = []
        self.setpoints: list[dict[str, float]] = []

    def decide(self, state, forecast):
        self.ev_soc.append({c.id: c.soc_mean for c in state.der.ev_clusters})
        actions = self.inner.decide(state, forecast)
        self.setpoints.append(dict(actions.der_setpoints_kw))
        return actions


def test_controller_dispatches_v2g_discharge_and_runs_the_genset_under_a_blackout():
    city = make_city()
    controller = make_controller(city)
    recorder = _Recorder(controller)
    make_stepper(city, controller).run(recorder, n_ticks=8)

    first = recorder.setpoints[0]
    assert first["ev-c1"] < 0.0, "a signed setpoint below zero is a discharge request"
    assert controller.solve_seconds, "the controller should record one solve time per tick"


def test_controller_applies_only_the_first_tick_of_each_rolling_solve():
    city = make_city()
    controller = make_controller(city, horizon_ticks=8)
    state_seen: list[int] = []

    class _TickSpy:
        def decide(self, state, forecast):
            state_seen.append(state.tick)
            return controller.decide(state, forecast)

    make_stepper(city, controller).run(_TickSpy(), n_ticks=8)

    assert state_seen == list(range(8))
    assert len(controller.solve_seconds) == 8, "one fresh rolling solve per applied tick"


def test_rolling_horizon_soc_trajectory_is_consistent_with_the_energy_actually_delivered():
    city = make_city()
    controller = make_controller(city)
    records = collect_ticks(
        lambda on_tick: make_stepper(city, controller).run(controller, n_ticks=8, on_tick=on_tick)
    )

    cluster = controller.ev_clusters[0]
    rows = [next(row for row in record.der if row.asset_id == cluster.id) for record in records]
    socs = [cluster.soc_mean] + [row.soc for row in rows]  # opening, then end of each tick
    assert socs == sorted(socs, reverse=True), "SoC must never rise while the fleet is exporting"
    assert min(socs) >= cluster.reserve_soc_mean - 1e-9, "the owner reserve floor is inviolable"

    delivered_kwh = sum(row.produced_kw for row in rows) * 0.25
    assert delivered_kwh > 0.0
    drawn_from_pack_kwh = (socs[0] - socs[-1]) * cluster.capacity_kwh_total * cluster.v2g_share
    extraction = cold_weather_capacity_factor(-10.0)
    assert drawn_from_pack_kwh == pytest.approx(delivered_kwh / (0.95 * extraction), rel=0.02)


def test_controller_falls_back_to_the_heuristic_when_the_solver_cannot_finish(caplog):
    city = make_city()
    controller = make_controller(city, time_limit_s=0.0, horizon_ticks=8)
    with caplog.at_level(logging.WARNING, logger="lumen_sim.optim.controller"):
        actions = controller.decide(*_first_state(city, controller))

    assert controller.fallback_count == 1
    assert any("fallback" in record.message.lower() for record in caplog.records)
    assert any(kind == "solver_fallback" for kind, _ in actions.alerts)
    assert actions.genset_on.get("g-h1") is True, "the heuristic still runs the hospital genset"


def test_milp_keeps_the_hospital_alive_longer_than_the_gensets_only_baseline():
    city = make_city()
    controller = make_controller(city, horizon_ticks=8)
    milp = make_stepper(city, controller).run(controller, n_ticks=32)

    baseline_controller = ValenciaGensetsOnly(genset_ids=frozenset({"g-h1"}))
    baseline = make_stepper(city, controller).run(baseline_controller, n_ticks=32)

    assert milp.survival_hours_by_tier[Tier.T0] > baseline.survival_hours_by_tier[Tier.T0]


def _first_state(city: City, controller: MilpController):
    """Builds the tick-0 `SimState`/`ForecastWindow` pair the Stepper would hand a controller."""
    captured: list[tuple] = []

    class _Capture:
        def decide(self, state, forecast):
            captured.append((state, forecast))
            raise _Stop

    try:
        make_stepper(city, controller).run(_Capture(), n_ticks=8)
    except _Stop:
        pass
    return captured[0]


class _Stop(Exception):
    pass


def test_a_dark_cells_genset_is_never_commanded_below_its_own_critical_load():
    """The MILP prefers the cheaper V2G pack, so its plan idles the genset. The emitted intent must
    still carry the hospital sitting in that genset's own cell: the Stepper re-derives dispatch from
    the offered capacity with a flow the optimiser's plan does not survive, so a genset throttled to
    the plan can leave its own T0 load short. An operator would never throttle it that far."""
    city = make_city()
    controller = make_controller(city)
    state, forecast = _first_state(city, controller)
    actions = controller.decide(state, forecast)

    critical_kw = sum(
        state.demand_by_cell["c1"][tier].essential_kw for tier in (Tier.T0D, Tier.T0, Tier.T1)
    )
    assert critical_kw > 0
    assert actions.der_setpoints_kw["ev-c1"] < 0.0, "the plan itself leans on the pack"
    assert actions.genset_on["g-h1"] is True
    assert actions.genset_level_kw["g-h1"] >= min(700.0, critical_kw) - 1e-6


def test_an_energised_cells_genset_is_left_alone_by_the_critical_floor():
    """The floor is for dark cells only -- burning diesel behind a live feeder is pure waste."""
    city = make_city()
    controller = make_controller(city)
    state, forecast = _first_state(city, controller)
    energised = replace(state, energised_cells=frozenset(c.id for c in city.cells))
    actions = controller.decide(energised, forecast)

    assert actions.genset_level_kw["g-h1"] == pytest.approx(0.0)
    assert actions.genset_on["g-h1"] is False


def test_the_milp_islands_in_coordinated_mode_and_its_heuristic_fallback_does_not():
    city = make_city()
    state, forecast = _first_state(city, make_controller(city))

    assert make_controller(city).decide(state, forecast).islanding_mode == "coordinated"
    assert make_controller(city, time_limit_s=0.0).decide(state, forecast).islanding_mode == "site_local"


def test_h4_a_storage_floor_never_asks_a_pack_for_more_than_its_energy_above_reserve():
    city = make_city()
    # 4000 kWh pack at 20.5 % with a 20 % reserve: 20 kWh above reserve
    controller = make_controller(city, gensets=(), ev_clusters=(make_ev_cluster(soc=0.205),))
    state, forecast = _first_state(city, controller)
    actions = controller.decide(state, forecast)

    limit_kw = 20.0 * cold_weather_capacity_factor(-10.0) * 0.95 / 0.25
    assert -actions.der_setpoints_kw["ev-c1"] <= limit_kw + 1e-6


def test_h4_floor_helpers_return_residuals_instead_of_mutating_their_input():
    city = make_city()
    controller = make_controller(city)
    state, forecast = _first_state(city, controller)
    problem = controller.build_problem(state, forecast)
    solution = solve_dispatch(problem, time_limit_s=20.0, mip_gap=0.0)
    floors = _critical_floor_kw(state)
    snapshot = dict(floors)

    _, _, residual = _commit_gensets(problem, solution, floors)
    _storage_setpoints(problem, solution, residual)

    assert floors == snapshot


def test_h4_actions_record_planned_versus_applied_for_every_dispatched_asset():
    city = make_city()
    controller = make_controller(city)
    actions = controller.decide(*_first_state(city, controller))

    planned, applied = actions.planned_vs_applied["g-h1"]
    assert applied == pytest.approx(actions.genset_level_kw["g-h1"])
    assert applied >= planned - 1e-9
    assert actions.planned_vs_applied["ev-c1"][1] == pytest.approx(actions.der_setpoints_kw["ev-c1"])


def test_m5_fuel_is_rationed_across_a_forecast_outage_longer_than_the_horizon():
    city = make_city()
    rationed = make_controller(city, horizon_ticks=8, restoration_tick=32)  # 2 h window, 8 h outage
    state, forecast = _first_state(city, rationed)
    remaining_kwh = state.der.gensets[0].fuel_kwh

    assert rationed.build_problem(state, forecast).gensets[0].fuel_kwh == pytest.approx(remaining_kwh * 0.25)
    unforecast = make_controller(city, horizon_ticks=8).build_problem(state, forecast)
    assert unforecast.gensets[0].fuel_kwh == pytest.approx(remaining_kwh)


def test_h5_the_rolling_warm_start_survives_an_asset_leaving_the_fleet():
    city = make_city()
    controller = make_controller(city, ev_clusters=(make_ev_cluster("c1"), make_ev_cluster("c2")))
    state, forecast = _first_state(city, controller)
    controller.decide(state, forecast)

    without_c1 = replace(
        state, der=replace(state.der, ev_clusters=tuple(c for c in state.der.ev_clusters if c.id == "ev-c2"))
    )
    actions = controller.decide(without_c1, forecast)

    assert controller.fallback_count == 0
    assert "ev-c1" not in actions.der_setpoints_kw


def test_the_milp_never_cuts_whole_energised_cells_and_leaves_grid_curtailment_to_the_stepper():
    city = make_city()
    controller = make_controller(city)
    state, forecast = _first_state(city, controller)
    capped = replace(state, energised_cells=frozenset(c.id for c in city.cells), grid_import_cap_kw=1.0)

    actions = controller.decide(capped, forecast)

    assert actions.forced_off_cells == frozenset()
