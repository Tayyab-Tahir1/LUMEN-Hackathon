"""The three plants and the command sinks (docs/LIVE.md §4)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from lumen_sim.engine.state import Actions
from lumen_sim.plant.estimator import StateEstimator
from lumen_sim.plant.gateway import GatewayPlant
from lumen_sim.plant.point_map import PointMap
from lumen_sim.plant.port import (
    REASON_NOT_CAPABLE,
    CommandClass,
    PlantCommand,
    SwitchingRefused,
)
from lumen_sim.plant.replay import ReplayPlant
from lumen_sim.plant.simulated import PlantExhausted, SimulatedPlant, merge_actions
from lumen_sim.plant.sinks import AdvisorySink, OcppSink, WebhookSink, aggregate_charger_fleets
from lumen_sim.plant.telemetry import TelemetryPoint
from lumen_sim.plant.twin import TwinPrior
from lumen_sim.scenarios.assets import build_baselines

START = datetime(2026, 1, 15, 0, 0, tzinfo=UTC)
CELL = "haabersti-c0"


@pytest.fixture(scope="module")
def twin() -> TwinPrior:
    return TwinPrior.from_scenario(
        "tallinn_coldsnap", start=START, horizon_ticks=24, hazard_aware=True
    )


def baseline(twin: TwinPrior, name: str = "tallinn_line_rotation"):
    return build_baselines(twin.ctx.city, twin.ctx.fleet)[name]


def estimator_for(twin: TwinPrior, rows: list[dict] | None = None) -> StateEstimator:
    point_map = PointMap.load({"points": rows or []}).validate_against_city(twin.city)
    return StateEstimator(point_map=point_map, twin=twin)


# --- SimulatedPlant -------------------------------------------------------------------------


def test_simulated_plant_hands_over_one_tick_at_a_time(twin):
    plant = SimulatedPlant(twin, baseline(twin), n_ticks=3)
    try:
        for expected in range(3):
            snapshot = plant.read_state(START)
            assert snapshot.state.tick == expected
            assert snapshot.quality == ()  # a simulator has no missing telemetry
            plant.apply(Actions(), commands=())
            assert plant.last_tick_record().tick == expected
        with pytest.raises(PlantExhausted):
            plant.read_state(START)
    finally:
        plant.close()


def test_simulated_plant_is_read_only_unless_der_is_enabled(twin):
    plant = SimulatedPlant(twin, baseline(twin), n_ticks=1)
    try:
        caps = plant.capabilities()
        assert caps.accepts == frozenset({CommandClass.advisory})
        assert caps.read_only
    finally:
        plant.close()

    commanding = SimulatedPlant(twin, baseline(twin), n_ticks=1, accepts_der=True)
    try:
        assert CommandClass.der_setpoint in commanding.capabilities().accepts
        assert not commanding.capabilities().read_only
    finally:
        commanding.close()


def test_a_der_command_to_a_read_only_simulated_plant_is_rejected(twin):
    plant = SimulatedPlant(twin, baseline(twin), n_ticks=1)
    try:
        plant.read_state(START)
        command = PlantCommand("c1", CommandClass.der_setpoint, "ev-private-haabersti-c0")
        report = plant.apply(Actions(der_setpoints_kw={"ev-private-haabersti-c0": -5.0}), commands=(command,))
        assert report.rejected
        assert report.accepted.der_setpoints_kw == {}  # the plant kept its own decision
    finally:
        plant.close()


def test_closing_a_simulated_plant_unwinds_its_stepper_thread(twin):
    plant = SimulatedPlant(twin, baseline(twin), n_ticks=100)
    plant.read_state(START)
    plant.close()

    assert not plant._thread.is_alive()
    plant.close()  # idempotent


def test_merge_actions_returns_the_plant_decision_untouched_when_nothing_is_approved():
    plant_actions = Actions(forced_off_cells=frozenset({"c1"}), der_setpoints_kw={"a": 1.0})
    assert merge_actions(plant_actions, Actions()) is plant_actions


def test_merge_actions_never_takes_switching_from_lumen():
    plant_actions = Actions(forced_off_cells=frozenset({"c1"}))
    lumen = Actions(forced_off_cells=frozenset({"c2"}), der_setpoints_kw={"a": -5.0})

    merged = merge_actions(plant_actions, lumen)

    assert merged.forced_off_cells == frozenset({"c1"})
    assert merged.der_setpoints_kw == {"a": -5.0}


# --- ReplayPlant ------------------------------------------------------------------------------


def write_export(tmp_path, rows: list[tuple[str, object, datetime]]):
    path = tmp_path / "export.jsonl"
    path.write_text(
        "\n".join(json.dumps({"tag": t, "value": v, "ts": ts.isoformat()}) for t, v, ts in rows)
    )
    return path


def test_replay_plant_is_read_only_by_construction(tmp_path, twin):
    path = write_export(tmp_path, [("WX", -12.0, START)])
    plant = ReplayPlant(
        estimator_for(twin, [{"tag": "WX", "target": "weather.temp_c"}]), path, session_start=START
    )

    caps = plant.capabilities()
    assert caps.accepts == frozenset({CommandClass.advisory})
    assert caps.read_only
    with pytest.raises(SwitchingRefused):
        PlantCommand("x", CommandClass.switching, CELL)


def test_replay_plant_feeds_points_only_as_their_replay_time_arrives(tmp_path, twin):
    rows = [("WX", -10.0 - i, START + timedelta(minutes=15 * i)) for i in range(4)]
    plant = ReplayPlant(
        estimator_for(twin, [{"tag": "WX", "target": "weather.temp_c", "max_age_s": 3600}]),
        write_export(tmp_path, rows),
        session_start=START,
    )

    first = plant.read_state(START)
    assert first.state.weather_now_c == pytest.approx(-10.0)
    assert plant.remaining_points == 3

    plant.apply(Actions(), commands=())
    second = plant.read_state(START + timedelta(minutes=15))
    assert second.state.weather_now_c == pytest.approx(-11.0)


def test_replay_plant_reports_the_recording_window(tmp_path, twin):
    recorded_start = datetime(2024, 1, 8, 3, 0, tzinfo=UTC)
    rows = [("WX", -5.0, recorded_start), ("WX", -6.0, recorded_start + timedelta(hours=6))]
    plant = ReplayPlant(
        estimator_for(twin, [{"tag": "WX", "target": "weather.temp_c"}]),
        write_export(tmp_path, rows),
        session_start=START,
    )

    assert plant.window.first_recorded_at == recorded_start
    assert plant.window.span_hours == pytest.approx(6.0)
    assert plant.window.ticks == 24
    assert plant.window.shift_seconds > 0  # a 2024 export replayed in 2026


def test_an_empty_export_is_refused(tmp_path, twin):
    path = tmp_path / "export.jsonl"
    path.write_text("")
    with pytest.raises(ValueError, match="no points"):
        ReplayPlant(estimator_for(twin), path, session_start=START)


# --- GatewayPlant ------------------------------------------------------------------------------


def test_gateway_plant_ingests_pushed_telemetry_and_drops_unmapped_tags(twin):
    plant = GatewayPlant(estimator_for(twin, [{"tag": "WX", "target": "weather.temp_c"}]))

    kept = plant.ingest(
        [TelemetryPoint("WX", -9.0, START), TelemetryPoint("NOISE", 1.0, START)], received_at=START
    )

    assert kept == 1
    assert plant.read_state(START).state.weather_now_c == pytest.approx(-9.0)


def test_gateway_plant_advances_a_tick_per_apply(twin):
    plant = GatewayPlant(estimator_for(twin))
    assert plant.read_state(START).state.tick == 0
    plant.apply(Actions(), commands=())
    assert plant.read_state(START).state.tick == 1


def test_gateway_plant_routes_advisories_to_the_operator_queue(twin):
    queue = AdvisorySink()
    plant = GatewayPlant(estimator_for(twin), sinks=(queue,))
    command = PlantCommand("c1", CommandClass.advisory, CELL, {"text": "shed"}, START)

    report = plant.apply(Actions(), commands=(command,))

    assert report.results[0].status == "advisory_only"
    assert [c.command_id for c in queue.pending()] == ["c1"]


def test_a_der_command_to_an_advisory_only_gateway_is_rejected(twin):
    plant = GatewayPlant(estimator_for(twin))
    command = PlantCommand("c1", CommandClass.der_setpoint, "ev-1", {"setpoint_kw": -5.0}, START)

    report = plant.apply(Actions(), commands=(command,))

    assert report.results[0].status == "rejected"
    assert report.results[0].reason == REASON_NOT_CAPABLE


def test_gateway_plant_accepting_der_routes_to_the_ocpp_sink(twin):
    cluster = twin.ctx.fleet.ev_clusters[0]
    ocpp = OcppSink(fleets_by_cluster=aggregate_charger_fleets(twin.ctx.fleet.ev_clusters))
    plant = GatewayPlant(
        estimator_for(twin),
        accepts=frozenset({CommandClass.advisory, CommandClass.der_setpoint}),
        sinks=(AdvisorySink(), ocpp),
    )
    command = PlantCommand("c1", CommandClass.der_setpoint, cluster.id, {"setpoint_kw": -7.5}, START)

    report = plant.apply(Actions(der_setpoints_kw={cluster.id: -7.5}), commands=(command,))

    assert report.results[0].status == "sent"  # dry run by default
    assert "dry run" in report.results[0].reason
    assert report.accepted.der_setpoints_kw == {cluster.id: -7.5}


# --- sinks ---------------------------------------------------------------------------------------


def test_ocpp_sink_builds_a_setchargingprofile_at_the_signed_limit(twin):
    cluster = twin.ctx.fleet.ev_clusters[0]
    sink = OcppSink(fleets_by_cluster=aggregate_charger_fleets((cluster,)))

    result = sink.send(
        PlantCommand("c1", CommandClass.der_setpoint, cluster.id, {"setpoint_kw": -11.0}, START)
    )

    payload = result.payload
    assert payload["messageType"] == "SetChargingProfile"
    period = payload["chargingProfiles"][0]["chargingProfile"]["chargingSchedule"][0][
        "chargingSchedulePeriod"
    ][0]
    assert period["limit"] == pytest.approx(-11_000.0)  # W, negative = V2G export


def test_ocpp_sink_rejects_a_cluster_it_has_no_charge_point_for():
    sink = OcppSink(fleets_by_cluster={})
    result = sink.send(PlantCommand("c1", CommandClass.der_setpoint, "unknown", {"setpoint_kw": -1.0}))

    assert result.status == "rejected"
    assert "no dispatchable charge point" in result.reason


def test_webhook_sink_is_dry_run_by_default():
    sink = WebhookSink()
    result = sink.send(PlantCommand("c1", CommandClass.advisory, CELL, {"text": "hi"}, START))

    assert result.status == "sent"
    assert sink.sent[0]["command_class"] == "advisory"


def test_advisory_queue_is_bounded():
    from lumen_sim.plant.sinks import ADVISORY_QUEUE_MAX

    sink = AdvisorySink()
    for i in range(ADVISORY_QUEUE_MAX + 10):
        sink.send(PlantCommand(f"c{i}", CommandClass.advisory, CELL))

    assert len(sink.pending()) == ADVISORY_QUEUE_MAX


# --- accepted means delivered ------------------------------------------------------------------


def test_only_commands_a_sink_actually_took_count_as_accepted(twin):
    """The DER ledger and the next tick's rate limit both key off `accepted`; a command the CSMS
    refused must not appear there, however cleanly the safety gate approved it."""
    cluster = twin.ctx.fleet.ev_clusters[0]
    battery = twin.ctx.fleet.batteries[0]
    ocpp = OcppSink(fleets_by_cluster=aggregate_charger_fleets((cluster,)))
    plant = GatewayPlant(
        estimator_for(twin),
        accepts=frozenset({CommandClass.advisory, CommandClass.der_setpoint}),
        sinks=(AdvisorySink(), ocpp),
    )
    requested = {cluster.id: -7.5, battery.id: -20.0}
    commands = (
        PlantCommand("c1", CommandClass.der_setpoint, cluster.id, {"setpoint_kw": -7.5}, START),
        PlantCommand("c2", CommandClass.der_setpoint, battery.id, {"setpoint_kw": -20.0}, START),
    )

    report = plant.apply(Actions(der_setpoints_kw=requested), commands=commands)

    by_asset = {r.asset_id: r for r in report.results}
    assert by_asset[cluster.id].status == "sent"
    assert by_asset[battery.id].status == "rejected"  # the OCPP sink has no charge point for it
    assert report.accepted.der_setpoints_kw == {cluster.id: -7.5}


def test_a_plant_publishes_the_assets_its_sinks_can_actually_reach(twin):
    cluster = twin.ctx.fleet.ev_clusters[0]
    ocpp_only = GatewayPlant(
        estimator_for(twin),
        accepts=frozenset({CommandClass.advisory, CommandClass.der_setpoint}),
        sinks=(AdvisorySink(), OcppSink(fleets_by_cluster=aggregate_charger_fleets((cluster,)))),
    )
    generic = GatewayPlant(
        estimator_for(twin),
        accepts=frozenset({CommandClass.advisory, CommandClass.der_setpoint}),
        sinks=(AdvisorySink(), WebhookSink()),
    )

    assert ocpp_only.capabilities().commandable_asset_ids == frozenset({cluster.id})
    assert generic.capabilities().commandable_asset_ids == twin.asset_ids()


def test_closing_a_simulated_plant_mid_tick_releases_a_waiting_caller(twin):
    plant = SimulatedPlant(twin, baseline(twin), n_ticks=50)
    plant.read_state(START)
    plant.close()

    with pytest.raises(PlantExhausted):
        plant.apply(Actions(), commands=())
