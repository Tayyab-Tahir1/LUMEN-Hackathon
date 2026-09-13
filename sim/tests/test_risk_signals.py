"""Precursor signal severity thresholds (docs/PLAN.md §6.3)."""

from __future__ import annotations

import pytest

from lumen_sim.risk.signals import SIGNAL_SPECS, Severity, make_signal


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
