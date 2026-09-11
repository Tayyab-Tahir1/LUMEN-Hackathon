import pytest

from lumen_sim.data.chargers import (
    Charger,
    ChargerStatus,
    aggregate_to_cluster_kw,
    apply_boot_notification,
    apply_status_notification,
    apply_transaction_event,
    disaggregate_cluster_setpoint,
    set_charging_profile,
)


def make_charger(**overrides) -> Charger:
    fields = dict(id="chg-1", cell_id="cell-1", max_kw=11.0, connected=True, setpoint_kw=0.0)
    fields.update(overrides)
    return Charger(**fields)


def test_boot_notification_creates_a_charger():
    charger = apply_boot_notification("chg-1", "cell-1", max_kw=11.0)
    assert charger.id == "chg-1"
    assert charger.status is ChargerStatus.AVAILABLE
    assert charger.connected is False


def test_status_notification_updates_status():
    charger = apply_boot_notification("chg-1", "cell-1", max_kw=11.0)
    charging = apply_status_notification(charger, ChargerStatus.CHARGING)
    assert charging.status is ChargerStatus.CHARGING
    assert charger.status is ChargerStatus.AVAILABLE  # original untouched (immutable)


def test_transaction_event_marks_connected():
    charger = apply_boot_notification("chg-1", "cell-1", max_kw=11.0)
    connected = apply_transaction_event(charger, connected=True)
    assert connected.connected is True


def test_set_charging_profile_with_positive_limit_produces_charging():
    charger = make_charger()
    updated = set_charging_profile(charger, limit_kw=8.0)
    assert updated.setpoint_kw == 8.0
    assert updated.discharge_kw == 0.0
    assert updated.charge_kw == 8.0


def test_set_charging_profile_with_negative_limit_produces_discharge():
    charger = make_charger()
    updated = set_charging_profile(charger, limit_kw=-6.0)
    assert updated.setpoint_kw == -6.0
    assert updated.discharge_kw == 6.0
    assert updated.charge_kw == 0.0


def test_set_charging_profile_clamps_to_max_kw():
    charger = make_charger(max_kw=11.0)
    over_charge = set_charging_profile(charger, limit_kw=50.0)
    over_discharge = set_charging_profile(charger, limit_kw=-50.0)
    assert over_charge.setpoint_kw == 11.0
    assert over_discharge.setpoint_kw == -11.0


def test_set_charging_profile_on_disconnected_charger_forces_zero():
    charger = make_charger(connected=False)
    updated = set_charging_profile(charger, limit_kw=8.0)
    assert updated.setpoint_kw == 0.0


def test_aggregate_to_cluster_kw_sums_all_chargers():
    chargers = (make_charger(id="a", setpoint_kw=5.0), make_charger(id="b", setpoint_kw=-3.0))
    assert aggregate_to_cluster_kw(chargers) == 2.0


def test_disaggregate_cluster_setpoint_sums_back_to_cluster_setpoint():
    chargers = (
        make_charger(id="a", max_kw=11.0),
        make_charger(id="b", max_kw=11.0),
        make_charger(id="c", max_kw=22.0),
    )
    updated = disaggregate_cluster_setpoint(chargers, cluster_setpoint_kw=-20.0)
    assert sum(c.setpoint_kw for c in updated) == -20.0
    assert all(c.setpoint_kw <= 0 for c in updated)


def test_disaggregate_cluster_setpoint_respects_headroom_by_max_kw():
    chargers = (make_charger(id="a", max_kw=11.0), make_charger(id="b", max_kw=22.0))
    updated = disaggregate_cluster_setpoint(chargers, cluster_setpoint_kw=33.0)
    by_id = {c.id: c for c in updated}
    assert by_id["b"].setpoint_kw > by_id["a"].setpoint_kw
    assert sum(c.setpoint_kw for c in updated) == 33.0


def test_disaggregate_cluster_setpoint_skips_disconnected_chargers():
    chargers = (make_charger(id="a", connected=False, max_kw=11.0), make_charger(id="b", max_kw=11.0))
    updated = disaggregate_cluster_setpoint(chargers, cluster_setpoint_kw=10.0)
    by_id = {c.id: c for c in updated}
    assert by_id["a"].setpoint_kw == 0.0
    assert by_id["b"].setpoint_kw == 10.0


def test_disaggregate_cluster_setpoint_clamps_when_total_headroom_exceeded():
    chargers = (make_charger(id="a", max_kw=11.0), make_charger(id="b", max_kw=11.0))
    updated = disaggregate_cluster_setpoint(chargers, cluster_setpoint_kw=100.0)
    assert all(c.setpoint_kw == 11.0 for c in updated)


def test_disaggregate_cluster_setpoint_skips_faulted_chargers():
    chargers = (
        make_charger(id="a", status=ChargerStatus.FAULTED, max_kw=11.0),
        make_charger(id="b", max_kw=11.0),
    )
    updated = disaggregate_cluster_setpoint(chargers, cluster_setpoint_kw=10.0)
    by_id = {c.id: c for c in updated}
    assert by_id["a"].setpoint_kw == 0.0
    assert by_id["b"].setpoint_kw == 10.0


def test_disaggregate_cluster_setpoint_uses_real_headroom_not_just_max_kw():
    # "a" already has 8kW committed (e.g. from a prior sub-allocation this tick); its remaining
    # headroom is max_kw - setpoint_kw = 3kW, not the full 11kW max_kw.
    chargers = (
        make_charger(id="a", max_kw=11.0, setpoint_kw=8.0),
        make_charger(id="b", max_kw=11.0, setpoint_kw=0.0),
    )
    updated = disaggregate_cluster_setpoint(chargers, cluster_setpoint_kw=6.0)
    by_id = {c.id: c for c in updated}
    # "b" has 4x the headroom of "a" (11 vs 3) -> gets the larger share
    assert by_id["b"].setpoint_kw > by_id["a"].setpoint_kw
    assert by_id["a"].setpoint_kw + by_id["b"].setpoint_kw == pytest.approx(6.0)
