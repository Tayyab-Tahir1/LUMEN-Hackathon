"""S7: `ml.forecast` works identically (no exceptions, sane shapes) with `sim/models/` present or
absent -- the DoD explicitly requires both paths (docs/briefs/S7-lumen-ml.md)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from lumen_sim.domain import FleetType
from lumen_sim.ml import forecast, loader

START = datetime(2026, 1, 15, 6, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _reset_cache():
    loader.clear_cache()
    yield
    loader.clear_cache()


@pytest.fixture
def no_artifacts(monkeypatch, tmp_path):
    for attr in ("DEMAND_PATH", "PV_PATH", "EV_AVAILABILITY_PATH", "CYBER_PATH"):
        monkeypatch.setattr(loader, attr, tmp_path / "missing.pkl")
    loader.clear_cache()
    yield
    loader.clear_cache()


def test_demand_band_shape_with_model_present():
    band = forecast.demand_band(START, horizon_h=72)
    assert len(band.hours) == len(band.p10_mw) == len(band.p50_mw) == len(band.p90_mw) == 72
    assert all(p10 <= p50 <= p90 for p10, p50, p90 in zip(band.p10_mw, band.p50_mw, band.p90_mw, strict=True))
    assert all(mw > 0 for mw in band.p50_mw)


def test_demand_band_falls_back_when_no_artifact(no_artifacts):
    band = forecast.demand_band(START, horizon_h=24)
    assert band.source == "fallback_climatology"
    assert len(band.p50_mw) == 24
    assert all(p10 <= p50 <= p90 for p10, p50, p90 in zip(band.p10_mw, band.p50_mw, band.p90_mw, strict=True))


def test_pv_kw_per_kwp_is_zero_overnight_and_bounded():
    values = forecast.pv_kw_per_kwp(START, horizon_h=48)
    assert len(values) == 48
    assert all(0.0 <= v <= 1.5 for v in values)
    midnight_index = 18  # START is 06:00, so +18h = 00:00
    assert values[midnight_index] < 0.05


def test_pv_kw_per_kwp_falls_back_when_no_artifact(no_artifacts):
    values = forecast.pv_kw_per_kwp(START, horizon_h=24)
    assert len(values) == 24
    assert all(v >= 0.0 for v in values)


@pytest.mark.parametrize("fleet_type", list(FleetType))
def test_ev_availability_shape_and_range_with_model(fleet_type):
    values = forecast.ev_availability(fleet_type, START, horizon_h=72)
    assert len(values) == 72
    assert all(0.0 <= v <= 1.0 for v in values)


@pytest.mark.parametrize("fleet_type", list(FleetType))
def test_ev_availability_falls_back_when_no_artifact(no_artifacts, fleet_type):
    values = forecast.ev_availability(fleet_type, START, horizon_h=24)
    assert len(values) == 24
    assert all(0.0 <= v <= 1.0 for v in values)
