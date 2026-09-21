"""The safety gate: mode ladder, allow-list, bounds, reserve floor, watchdog (docs/LIVE.md §6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from lumen_sim.engine.state import (
    Actions,
    BatteryRuntime,
    DerState,
    EVClusterRuntime,
    GensetRuntime,
    SimState,
)
from lumen_sim.plant.port import (
    REASON_NOT_ALLOW_LISTED,
    REASON_RESERVE_FLOOR,
    REASON_SHADOW_MODE,
    REASON_WATCHDOG,
    CommandClass,
    PlantSnapshot,
)
from lumen_sim.plant.safety import AssetLimits, LiveMode, SafetyGate, Watchdog, limits_from

NOW = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)
EV = "ev-1"
BATT = "batt-1"
GEN = "gen-1"


def der_state(*, soc: float = 0.8, reserve: float = 0.2) -> DerState:
    return DerState(
        ev_clusters=(
            EVClusterRuntime(
                id=EV, cell_id="c1", soc_mean=soc, available_kwh=100.0,
                available_kw_charge=50.0, available_kw_discharge=40.0,
                reserve_soc=reserve, v2g_share=0.5,
            ),
        ),
        batteries=(
            BatteryRuntime(id=BATT, cell_id="c1", capacity_kwh=200.0, p_charge_kw=60.0,
                           p_discharge_kw=60.0, soc=0.9),
        ),
        gensets=(
            GensetRuntime(id=GEN, cell_id="c2", kw=100.0, fuel_kwh=500.0, min_load_frac=0.3, on=False),
        ),
    )


def snapshot(*, der: DerState | None = None, telemetry_age_s: float = 0.0, tick: int = 0) -> PlantSnapshot:
    state = SimState(
        tick=tick, energised_cells=frozenset({"c1", "c2"}), damaged_edges=frozenset(),
        islands=(), demand_by_cell={}, der=der or der_state(), grid_import_cap_kw=None,
        weather_now_c=-5.0,
    )
    return PlantSnapshot(
        state=state, taken_at=NOW,
        newest_telemetry_at=NOW - timedelta(seconds=telemetry_age_s),
    )


# --- switching is demoted in every mode --------------------------------------------------------


@pytest.mark.parametrize("mode", list(LiveMode))
def test_forced_off_cells_never_become_a_switching_command(mode):
    gate = SafetyGate(mode=mode, allow_list=frozenset({EV, BATT, GEN}))
    actions = Actions(forced_off_cells=frozenset({"c1"}))

    decision = gate.screen(actions, snapshot(), now=NOW)

    assert CommandClass.switching not in {c.command_class for c in decision.commands}
    assert decision.approved.forced_off_cells == frozenset()
    produced = {c.command_class for c in decision.commands} | {r.command_class for r in decision.results}
    assert produced <= {CommandClass.advisory, CommandClass.der_setpoint}


# --- shadow -------------------------------------------------------------------------------------


def test_shadow_sends_nothing_and_records_what_it_would_have_done():
    gate = SafetyGate(mode=LiveMode.shadow, allow_list=frozenset({EV}))
    actions = Actions(forced_off_cells=frozenset({"c1"}), der_setpoints_kw={EV: -30.0})

    decision = gate.screen(actions, snapshot(), now=NOW)

    assert decision.commands == ()
    assert decision.approved == Actions()
    assert {r.status for r in decision.results} == {"advisory_only"}
    assert {r.reason for r in decision.results} == {REASON_SHADOW_MODE}
    der_row = next(r for r in decision.results if r.asset_id == EV)
    assert der_row.payload["would_have_set_kw"] == -30.0


# --- advisory ------------------------------------------------------------------------------------


def test_advisory_turns_setpoints_into_operator_proposals_and_applies_nothing():
    gate = SafetyGate(mode=LiveMode.advisory, allow_list=frozenset({EV}))
    actions = Actions(der_setpoints_kw={EV: -30.0}, genset_on={GEN: True})

    decision = gate.screen(actions, snapshot(), now=NOW)

    assert {c.command_class for c in decision.commands} == {CommandClass.advisory}
    assert decision.approved.der_setpoints_kw == {}
    assert decision.approved.genset_on == {}
    proposal = next(c for c in decision.commands if c.asset_id == EV)
    assert "discharge at 30.0 kW" in str(proposal.payload["text"])


# --- closed loop ----------------------------------------------------------------------------------


def test_closed_loop_passes_an_allow_listed_setpoint_through():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({EV}))

    decision = gate.screen(Actions(der_setpoints_kw={EV: -10.0}), snapshot(), now=NOW)

    command = next(c for c in decision.commands if c.asset_id == EV)
    assert command.command_class is CommandClass.der_setpoint
    assert command.payload["setpoint_kw"] == pytest.approx(-10.0)
    assert decision.approved.der_setpoints_kw == {EV: pytest.approx(-10.0)}


def test_closed_loop_rejects_an_asset_outside_the_allow_list():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({BATT}))

    decision = gate.screen(Actions(der_setpoints_kw={EV: -10.0}), snapshot(), now=NOW)

    assert decision.commands == ()
    assert [r.reason for r in decision.rejected] == [REASON_NOT_ALLOW_LISTED]


def test_closed_loop_rejects_discharge_below_the_reserve_floor():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({EV}))
    at_reserve = snapshot(der=der_state(soc=0.2, reserve=0.2))

    decision = gate.screen(Actions(der_setpoints_kw={EV: -10.0}), at_reserve, now=NOW)

    assert [r.reason for r in decision.rejected] == [REASON_RESERVE_FLOOR]


def test_charging_is_still_allowed_at_the_reserve_floor():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({EV}))
    at_reserve = snapshot(der=der_state(soc=0.2, reserve=0.2))

    decision = gate.screen(Actions(der_setpoints_kw={EV: 10.0}), at_reserve, now=NOW)

    assert decision.rejected == ()
    assert decision.approved.der_setpoints_kw[EV] == pytest.approx(10.0)


def test_a_setpoint_beyond_the_rating_is_clamped_not_rejected():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({EV}), rate_limit_fraction=10.0)

    decision = gate.screen(Actions(der_setpoints_kw={EV: -500.0}), snapshot(), now=NOW)

    command = decision.commands[0]
    assert command.payload["setpoint_kw"] == pytest.approx(-40.0)  # available_kw_discharge
    assert any("clamped to rating" in note for note in command.payload["clamps"])


def test_rate_of_change_is_limited_between_ticks():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({BATT}))
    # rating 60 kW, 0.5 fraction -> at most 30 kW of movement per tick, from 0.
    first = gate.screen(Actions(der_setpoints_kw={BATT: -60.0}), snapshot(), now=NOW)
    second = gate.screen(Actions(der_setpoints_kw={BATT: -60.0}), snapshot(tick=1), now=NOW)

    assert first.commands[0].payload["setpoint_kw"] == pytest.approx(-30.0)
    assert any("rate-limited" in n for n in first.commands[0].payload["clamps"])
    assert second.commands[0].payload["setpoint_kw"] == pytest.approx(-60.0)


def test_genset_dispatch_is_a_der_command_in_closed_loop():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({GEN}))

    decision = gate.screen(
        Actions(genset_on={GEN: True}, genset_level_kw={GEN: 40.0}), snapshot(), now=NOW
    )

    assert decision.commands[0].command_class is CommandClass.der_setpoint
    assert decision.approved.genset_on == {GEN: True}
    assert decision.approved.genset_level_kw == {GEN: 40.0}


# --- watchdog ---------------------------------------------------------------------------------------


def test_watchdog_refuses_every_der_command_once_telemetry_goes_quiet():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({EV, GEN}))
    quiet = snapshot(telemetry_age_s=3600.0)

    decision = gate.screen(
        Actions(der_setpoints_kw={EV: -10.0}, genset_on={GEN: True}), quiet, now=NOW
    )

    assert decision.watchdog_tripped
    assert decision.directive == "hold_last_safe"
    assert {r.reason for r in decision.rejected} == {REASON_WATCHDOG}
    assert decision.approved.der_setpoints_kw == {}


def test_watchdog_releases_to_local_control_after_long_silence():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({EV}))
    decision = gate.screen(Actions(), snapshot(telemetry_age_s=10_000.0), now=NOW)

    assert decision.directive == "release_to_local_control"


def test_watchdog_treats_no_telemetry_at_all_as_released():
    assert Watchdog().verdict(None) == (True, "release_to_local_control")
    assert Watchdog().verdict(0.0) == (False, None)


def test_advisories_still_go_out_while_the_watchdog_is_tripped():
    """A dead feed is exactly when an operator most needs the message."""
    gate = SafetyGate(mode=LiveMode.advisory)
    decision = gate.screen(
        Actions(forced_off_cells=frozenset({"c1"})), snapshot(telemetry_age_s=9999.0), now=NOW
    )

    assert decision.watchdog_tripped
    assert [c.command_class for c in decision.commands] == [CommandClass.advisory]


# --- limits derived from telemetry ----------------------------------------------------------------


def test_limits_come_from_the_estimated_der_runtime():
    limits = limits_from(der_state())

    assert limits[EV].min_kw == pytest.approx(-40.0)
    assert limits[EV].max_kw == pytest.approx(50.0)
    assert limits[GEN].max_kw == pytest.approx(100.0)
    assert not limits[EV].below_reserve


def test_asset_limits_clamp_reports_both_reasons():
    limits = AssetLimits("a", min_kw=-10.0, max_kw=10.0, max_delta_kw=2.0)
    applied, notes = limits.clamp(-50.0, previous_kw=0.0)

    assert applied == pytest.approx(-2.0)
    assert len(notes) == 2


def test_an_asset_the_plant_cannot_reach_is_refused_with_a_reason():
    """A live gateway's OCPP sink reaches EV clusters; a battery setpoint has no path at all."""
    from lumen_sim.plant.port import REASON_NOT_COMMANDABLE

    gate = SafetyGate(
        mode=LiveMode.closed_loop_der,
        allow_list=frozenset({EV, BATT}),
        commandable_asset_ids=frozenset({EV}),
    )

    decision = gate.screen(
        Actions(der_setpoints_kw={EV: -5.0, BATT: -5.0}), snapshot(), now=NOW
    )

    assert [r.asset_id for r in decision.rejected] == [BATT]
    assert decision.rejected[0].reason == REASON_NOT_COMMANDABLE
    assert set(decision.approved.der_setpoints_kw) == {EV}


def test_a_genset_dispatch_level_is_clamped_to_its_rating():
    gate = SafetyGate(mode=LiveMode.closed_loop_der, allow_list=frozenset({GEN}),
                      rate_limit_fraction=10.0)

    decision = gate.screen(
        Actions(genset_on={GEN: True}, genset_level_kw={GEN: 900.0}), snapshot(), now=NOW
    )

    assert decision.commands[0].payload["level_kw"] == pytest.approx(100.0)  # the genset's kW
    assert decision.approved.genset_level_kw[GEN] == pytest.approx(100.0)
    assert any("clamped to rating" in n for n in decision.commands[0].payload["clamps"])
