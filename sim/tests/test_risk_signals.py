"""Precursor signal severity thresholds (docs/PLAN.md §6.3)."""

from __future__ import annotations

import pytest

from lumen_sim.risk.signals import SIGNAL_SPECS, Severity, inject_live_grid_signals, make_signal


def test_grid_frequency_severity_escalates_with_deviation():
    normal = make_signal("grid_frequency_hz", 0.02)
    watch = make_signal("grid_frequency_hz", 0.12)
    emergency = make_signal("grid_frequency_hz", 0.5)
    assert normal.severity() == Severity.NORMAL
    assert watch.severity() == Severity.WATCH
    assert emergency.severity() == Severity.EMERGENCY


def test_reserve_margin_is_worse_when_lower():
    healthy = make_signal("reserve_margin_pct", 25.0)
    tight = make_signal("reserve_margin_pct", 2.0)
    assert healthy.severity() == Severity.NORMAL
    assert tight.severity() == Severity.EMERGENCY


def test_cold_snap_is_worse_when_colder():
    mild = make_signal("weather_cold_snap_c", 5.0)
    severe = make_signal("weather_cold_snap_c", -27.0)
    assert mild.severity() == Severity.NORMAL
    assert severe.severity() >= Severity.READINESS


def test_cyber_indicator_reaches_emergency():
    quiet = make_signal("security_cyber_indicator", 0.05)
    attack = make_signal("security_cyber_indicator", 0.95)
    assert quiet.severity() == Severity.NORMAL
    assert attack.severity() == Severity.EMERGENCY


def test_every_signal_family_is_covered():
    families = {spec["family"] for spec in SIGNAL_SPECS.values()}
    assert families == {"grid", "weather", "security", "supply", "asset", "space_weather"}


def test_unknown_signal_id_raises():
    with pytest.raises(KeyError):
        make_signal("not_a_real_signal", 1.0)


def test_signal_carries_lead_time_and_source():
    sig = make_signal("weather_cold_snap_c", -10.0, lead_time_h=48.0)
    assert sig.lead_time_h == 48.0
    assert sig.source
    assert sig.unit


# --- S8: live Elering grid-signal injection (docs/API.md "Live toggle") ------


def test_inject_live_grid_signals_adds_both_signals_to_every_tick():
    updated = inject_live_grid_signals({}, frequency_hz=50.4, balance_mw=-120.0, n_ticks=3)
    assert set(updated) == {0, 1, 2}
    for tick in updated:
        ids = {s.id for s in updated[tick]}
        assert ids == {"grid_frequency_hz", "grid_balance_mw"}


def test_inject_live_grid_signals_uses_deviation_from_50hz_and_absolute_balance():
    updated = inject_live_grid_signals({}, frequency_hz=49.7, balance_mw=-250.0, n_ticks=1)
    by_id = {s.id: s for s in updated[0]}
    assert by_id["grid_frequency_hz"].value == pytest.approx(0.3)
    assert by_id["grid_balance_mw"].value == pytest.approx(250.0)
    assert by_id["grid_frequency_hz"].severity() >= Severity.WATCH
    assert by_id["grid_balance_mw"].severity() >= Severity.READINESS


def test_inject_live_grid_signals_replaces_scripted_signal_without_duplicating():
    scripted = {0: (make_signal("grid_frequency_hz", 0.01), make_signal("weather_cold_snap_c", -5.0))}
    updated = inject_live_grid_signals(scripted, frequency_hz=50.5, balance_mw=10.0, n_ticks=1)
    ids = [s.id for s in updated[0]]
    assert ids.count("grid_frequency_hz") == 1
    assert "weather_cold_snap_c" in ids  # every other signal untouched
    frequency_signal = next(s for s in updated[0] if s.id == "grid_frequency_hz")
    assert frequency_signal.value == pytest.approx(0.5)  # the live reading, not the scripted 0.01


def test_inject_live_grid_signals_does_not_touch_import_capacity_loss_pct():
    scripted = {0: (make_signal("import_capacity_loss_pct", 40.0),)}
    updated = inject_live_grid_signals(scripted, frequency_hz=50.0, balance_mw=0.0, n_ticks=1)
    import_signal = next(s for s in updated[0] if s.id == "import_capacity_loss_pct")
    assert import_signal.value == 40.0  # untouched -- no live source for this signal
