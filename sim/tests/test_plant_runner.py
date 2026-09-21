"""The live runner: read -> estimate -> degrade -> decide -> gate -> apply -> record (docs/LIVE.md §5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from lumen_sim.engine.clock import TICK_MINUTES
from lumen_sim.engine.degraded import STALE_ALERT
from lumen_sim.engine.records import TickRecord
from lumen_sim.engine.state import Actions, ForecastWindow, SimState
from lumen_sim.plant.estimator import StateEstimator
from lumen_sim.plant.gateway import GatewayPlant
from lumen_sim.plant.point_map import PointMap
from lumen_sim.plant.port import REASON_WATCHDOG, CommandClass
from lumen_sim.plant.runner import LiveRunner
from lumen_sim.plant.safety import LiveMode, SafetyGate
from lumen_sim.plant.sinks import AdvisorySink, OcppSink, aggregate_charger_fleets
from lumen_sim.plant.telemetry import TelemetryPoint
from lumen_sim.plant.twin import TwinPrior

START = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)
CELL = "haabersti-c0"
OTHER = "haabersti-c1"
TICK = timedelta(minutes=TICK_MINUTES)


@pytest.fixture(scope="module")
def twin() -> TwinPrior:
    return TwinPrior.from_scenario("tallinn_coldsnap", start=START, horizon_ticks=32)


def estimator_for(twin: TwinPrior, rows: list[dict]) -> StateEstimator:
    return StateEstimator(
        point_map=PointMap.load({"points": rows}).validate_against_city(twin.city), twin=twin
    )


class ShedTwoCells:
    """A controller with an opinion, so there is something for the gate to demote."""

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        return Actions(forced_off_cells=frozenset({CELL, OTHER}), tier_exempt=True)


class DischargeEverything:
    def __init__(self, asset_ids: list[str]) -> None:
        self.asset_ids = asset_ids

    def decide(self, state: SimState, forecast: ForecastWindow) -> Actions:
        by_id = {c.id: c for c in state.der.ev_clusters}
        return Actions(
            der_setpoints_kw={
                a: -by_id[a].available_kw_discharge for a in self.asset_ids if a in by_id
            },
            islanding_mode="coordinated",
        )


def gateway_runner(twin, rows, controller, *, mode=LiveMode.advisory, **gate_kwargs):
    queue = AdvisorySink()
    accepts = (
        frozenset({CommandClass.advisory, CommandClass.der_setpoint})
        if mode is LiveMode.closed_loop_der
        else frozenset({CommandClass.advisory})
    )
    sinks = [queue]
    if mode is LiveMode.closed_loop_der:
        sinks.append(OcppSink(fleets_by_cluster=aggregate_charger_fleets(twin.ctx.fleet.ev_clusters)))
    plant = GatewayPlant(estimator_for(twin, rows), accepts=accepts, sinks=sinks)
    runner = LiveRunner(
        plant=plant, controller=controller, twin=twin,
        gate=SafetyGate(mode=mode, **gate_kwargs), accel=1e9,
    )
    return runner, plant, queue


# --- the record stream is the same one the console reads ----------------------------------------


def test_a_live_tick_produces_a_valid_tickrecord(twin):
    runner, plant, _ = gateway_runner(twin, [{"tag": "WX", "target": "weather.temp_c"}], ShedTwoCells())
    plant.ingest([TelemetryPoint("WX", -14.0, START)], received_at=START)

    tick = runner.step(START)

    assert isinstance(tick.record, TickRecord)
    assert TickRecord.model_validate_json(tick.record.model_dump_json())
    assert tick.record.tick == 0
    assert tick.record.temperature_c == pytest.approx(-14.0)
    assert len(tick.record.cells) == len(twin.city.cells) * 6  # every cell, every tier


def test_consecutive_ticks_advance_and_carry_der_state_forward(twin):
    cluster = twin.ctx.fleet.ev_clusters[0]
    runner, plant, _ = gateway_runner(
        twin, [], DischargeEverything([cluster.id]), mode=LiveMode.closed_loop_der,
        allow_list=frozenset({cluster.id}),
    )
    # no telemetry is mapped at all: the twin is the entire prior
    socs = []
    for i in range(3):
        tick = runner.step(START + i * TICK)
        row = next(r for r in tick.record.der if r.asset_id == cluster.id)
        socs.append(row.soc)

    assert [t.record.tick for t in runner.ticks] == [0, 1, 2]
    assert socs == sorted(socs, reverse=True)  # the pack drains across ticks


# --- modes ----------------------------------------------------------------------------------------


def test_a_plant_with_no_telemetry_at_all_is_never_commanded(twin):
    """The watchdog's first job: an unproven feed is not a feed."""
    cluster = twin.ctx.fleet.ev_clusters[0]
    runner, _, _ = gateway_runner(
        twin, [], DischargeEverything([cluster.id]), mode=LiveMode.closed_loop_der,
        allow_list=frozenset({cluster.id}),
    )

    tick = runner.step(START)

    assert tick.watchdog_tripped
    assert tick.directive == "release_to_local_control"
    assert tick.accepted.der_setpoints_kw == {}


def test_shadow_mode_sends_nothing_and_says_so_on_the_record(twin):
    runner, plant, queue = gateway_runner(twin, [], ShedTwoCells(), mode=LiveMode.shadow)

    tick = runner.step(START)

    assert queue.pending() == []
    assert {r.status for r in tick.results} == {"advisory_only"}
    assert ("live_mode", "shadow") in {(a.kind, a.detail) for a in tick.record.alerts}
    # the plant record shows what the plant did (nothing Lumen asked); the shadow record shows
    # what Lumen would have done -- the two differ exactly by the proposed cuts.
    assert tick.record.forced_off_cell_ids == []
    assert tick.shadow_record.forced_off_cell_ids == sorted([CELL, OTHER])
    assert ("shadow_counterfactual", ) == tuple(
        a.kind for a in tick.shadow_record.alerts if a.kind == "shadow_counterfactual"
    )


def test_advisory_mode_queues_a_shed_recommendation_for_the_operator(twin):
    runner, plant, queue = gateway_runner(twin, [], ShedTwoCells(), mode=LiveMode.advisory)

    tick = runner.step(START)

    assert sorted(c.asset_id for c in queue.pending()) == [CELL, OTHER]
    assert tick.shadow_record is not None
    assert all(c.command_class is CommandClass.advisory for c in queue.pending())
    assert "does not operate breakers" in str(queue.pending()[0].payload["text"])
    assert tick.accepted.forced_off_cells == frozenset()


def test_closed_loop_mode_sends_an_allow_listed_setpoint_to_the_csms(twin):
    cluster = twin.ctx.fleet.ev_clusters[0]
    runner, plant, _ = gateway_runner(
        twin, [{"tag": "WX", "target": "weather.temp_c", "max_age_s": 86400}],
        DischargeEverything([cluster.id]), mode=LiveMode.closed_loop_der,
        allow_list=frozenset({cluster.id}),
    )
    plant.ingest([TelemetryPoint("WX", -12.0, START)], received_at=START)

    tick = runner.step(START)

    ocpp = [r for r in tick.results if r.sink == "ocpp"]
    assert len(ocpp) == 1
    assert ocpp[0].status == "sent"  # dry run
    assert ocpp[0].payload["clusterSetpointKw"] < 0


def test_closed_loop_still_refuses_a_cell_shed(twin):
    runner, plant, queue = gateway_runner(
        twin, [], ShedTwoCells(), mode=LiveMode.closed_loop_der, allow_list=frozenset({"anything"})
    )

    tick = runner.step(START)

    assert tick.accepted.forced_off_cells == frozenset()
    assert {c.command_class for c in queue.pending()} == {CommandClass.advisory}


# --- degraded mode from a telemetry dropout --------------------------------------------------------


def test_a_dropout_puts_the_affected_cells_into_degraded_mode(twin):
    rows = [
        {"tag": "B0", "target": f"cell.{CELL}.energised", "max_age_s": 600},
        {"tag": "B1", "target": f"cell.{OTHER}.energised", "max_age_s": 600},
    ]
    runner, plant, _ = gateway_runner(twin, rows, ShedTwoCells())

    fresh = [TelemetryPoint("B0", 1, START), TelemetryPoint("B1", 1, START)]
    plant.ingest(fresh, received_at=START)
    first = runner.step(START)
    assert first.degraded_cell_ids == frozenset()

    # B1 keeps updating; B0 goes quiet -- only B0's cell degrades.
    plant.ingest([TelemetryPoint("B1", 1, START + TICK)], received_at=START + TICK)
    second = runner.step(START + TICK)

    assert second.degraded_cell_ids == frozenset({CELL})
    assert second.record.risk["telemetry_cells_degraded"] == 1.0
    assert (STALE_ALERT, CELL) in {(a.kind, a.detail) for a in second.record.alerts}


def test_degraded_cells_freeze_their_commands(twin):
    """`engine/degraded.py`, wired to live telemetry rather than a scripted scenario."""

    class ShedOnlyAfterTickZero:
        def decide(self, state, forecast):
            if state.tick == 0:
                return Actions(forced_off_cells=frozenset({CELL}), tier_exempt=True)
            return Actions(forced_off_cells=frozenset(), tier_exempt=True)

    rows = [{"tag": "B0", "target": f"cell.{CELL}.energised", "max_age_s": 600}]
    runner, plant, _ = gateway_runner(twin, rows, ShedOnlyAfterTickZero())

    plant.ingest([TelemetryPoint("B0", 1, START)], received_at=START)
    first = runner.step(START)
    second = runner.step(START + TICK)  # B0 now stale -> the cell is frozen

    assert first.actions.forced_off_cells == frozenset({CELL})
    assert second.degraded_cell_ids == frozenset({CELL})
    assert second.actions.forced_off_cells == frozenset({CELL})  # held, not recomputed


# --- watchdog ------------------------------------------------------------------------------------


def test_the_watchdog_stops_der_commands_when_the_whole_feed_dies(twin):
    cluster = twin.ctx.fleet.ev_clusters[0]
    runner, plant, _ = gateway_runner(
        twin, [{"tag": "WX", "target": "weather.temp_c", "max_age_s": 60}],
        DischargeEverything([cluster.id]), mode=LiveMode.closed_loop_der,
        allow_list=frozenset({cluster.id}),
    )
    plant.ingest([TelemetryPoint("WX", -10.0, START)], received_at=START)

    healthy = runner.step(START)
    assert not healthy.watchdog_tripped

    dead = runner.step(START + timedelta(hours=1))
    assert dead.watchdog_tripped
    assert dead.directive == "hold_last_safe"
    assert REASON_WATCHDOG in {r.reason for r in dead.results}
    assert dead.accepted.der_setpoints_kw == {}
    assert ("watchdog", "hold_last_safe") in {(a.kind, a.detail) for a in dead.record.alerts}


# --- wall clock ------------------------------------------------------------------------------------


def test_acceleration_shrinks_the_tick_interval_without_touching_the_physics(twin):
    runner, _, _ = gateway_runner(twin, [], ShedTwoCells())
    runner.accel = 900.0

    assert runner.tick_interval_s == pytest.approx(1.0)  # 900 s / 900
    runner.accel = 1.0
    assert runner.tick_interval_s == pytest.approx(900.0)


def test_run_stops_cleanly_at_max_ticks_and_reports_no_error(twin):
    runner, _, _ = gateway_runner(twin, [], ShedTwoCells())
    runner.run(max_ticks=3)

    assert len(runner.ticks) == 3
    assert runner.error is None
    assert [r.tick for r in runner.records()] == [0, 1, 2]


def test_a_plant_that_runs_out_ends_the_session_without_raising(twin):
    from lumen_sim.plant.simulated import SimulatedPlant
    from lumen_sim.scenarios.assets import build_baselines

    plant = SimulatedPlant(
        twin, build_baselines(twin.ctx.city, twin.ctx.fleet)["tallinn_line_rotation"], n_ticks=2
    )
    runner = LiveRunner(plant=plant, controller=ShedTwoCells(), twin=twin, accel=1e9)
    runner.run(max_ticks=10)

    assert len(runner.ticks) == 2
    assert "complete" in runner.error
    runner.stop()


# --- reporting ----------------------------------------------------------------------------------------


def test_quality_rows_describe_the_latest_tick(twin):
    rows = [{"tag": "WX", "target": "weather.temp_c", "max_age_s": 60}]
    runner, plant, _ = gateway_runner(twin, rows, ShedTwoCells())
    plant.ingest([TelemetryPoint("WX", -10.0, START)], received_at=START)
    runner.step(START)

    quality = runner.quality_rows()
    assert quality[0]["tag"] == "WX"
    assert quality[0]["quality"] == "good"
    assert quality[0]["degrading"] is False
    assert runner.quality_counts()["good"] == 1


def test_the_command_log_spans_every_tick(twin):
    runner, _, _ = gateway_runner(twin, [], ShedTwoCells())
    runner.run(max_ticks=2)

    assert len(runner.command_log()) == 4  # two cells advised, twice
