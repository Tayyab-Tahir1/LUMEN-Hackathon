"""S7 fix round 1, CRITICAL items 1-2, 10: `MilpController`'s ML demand-growth hook
(`_apply_ml_demand_growth`, used by `_project`) is opt-in via `use_ml_forecast` (default `False`)
and its ratio is clamped to [0.5, 1.5] with a bail-out on a non-positive band -- the two findings
that let a merely-present `demand_lgbm.pkl` silently change every quoted KPI with no test on
either side. Unit-level: exercises `_project`/`_apply_ml_demand_growth` directly (fast, no MILP
solve) rather than a full `Stepper` run -- the property under test lives entirely in that method.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from lumen_sim.data.synth_loads import TierDemand
from lumen_sim.domain import Tier
from lumen_sim.engine.state import DerState, ForecastWindow, SimState
from lumen_sim.ml import forecast as ml_forecast
from lumen_sim.ml import loader as ml_loader
from lumen_sim.optim.controller import CRITICAL_TIERS, MilpController


class _FakeBand:
    def __init__(self, p50_mw: list[float]) -> None:
        self.p50_mw = p50_mw


def _demand(essential: float = 100.0, comfort: float = 50.0, tier: Tier = Tier.T2):
    """Defaults to a non-`CRITICAL_TIERS` tier so ratio-clamp tests can assert `essential_kw`
    scaling directly -- `test_critical_tier_essential_kw_never_scaled` covers the T0/T1 exemption."""
    return {"c1": {tier: TierDemand(essential, comfort)}}


def _state(demand=None) -> SimState:
    return SimState(
        tick=0, energised_cells=frozenset({"c1"}), damaged_edges=frozenset(),
        islands=(), demand_by_cell=demand or _demand(), der=DerState(),
        grid_import_cap_kw=None, weather_now_c=-10.0,
    )


def _forecast() -> ForecastWindow:
    return ForecastWindow(ticks=(), demand_by_cell=(), temperature_c=(), grid_import_cap_kw=())


def _controller(**overrides) -> MilpController:
    # fine_ticks=0 + coarse_tick_span=4 (native TICK_HOURS=0.25h) -> four 1h-spaced horizon
    # entries, so index 1/2/3 land exactly on hours_ahead 1/2/3 -- easy to reason about in ratio
    # assertions below (a finer/native spacing would round some indices' hours_ahead to 0).
    kwargs = dict(
        city=None, start=datetime(2026, 1, 15, 0, 0, tzinfo=UTC),
        horizon_ticks=16, fine_ticks=0, coarse_tick_span=4,
    )
    kwargs.update(overrides)
    return MilpController(**kwargs)


@pytest.fixture(autouse=True)
def _reset_cache():
    ml_loader.clear_cache()
    yield
    ml_loader.clear_cache()


def test_flag_off_is_a_no_op_regardless_of_artifact_presence(monkeypatch, tmp_path):
    state, forecast = _state(), _forecast()
    controller_off = _controller(use_ml_forecast=False)
    with_whatever_artifact_state = controller_off._project(state, forecast).demand

    monkeypatch.setattr(ml_loader, "DEMAND_PATH", tmp_path / "missing.pkl")
    ml_loader.clear_cache()
    without_artifact = controller_off._project(state, forecast).demand

    assert with_whatever_artifact_state == without_artifact == (state.demand_by_cell,) * 4


def test_flag_on_changes_projection_only_when_artifact_present(monkeypatch):
    monkeypatch.setattr(ml_loader, "load_demand", lambda: {"models": {}, "feature_cols": []})
    monkeypatch.setattr(ml_forecast, "demand_band", lambda *a, **k: _FakeBand([100, 120, 120, 120]))
    state, forecast = _state(), _forecast()

    horizon_off = _controller(use_ml_forecast=False)._project(state, forecast)
    horizon_on = _controller(use_ml_forecast=True)._project(state, forecast)

    assert horizon_off.demand == (state.demand_by_cell,) * 4
    assert horizon_on.demand[0] == state.demand_by_cell  # anchor tick untouched
    assert horizon_on.demand[1:] != horizon_off.demand[1:]


def test_growth_ratio_clamped_to_1_5x(monkeypatch):
    monkeypatch.setattr(ml_loader, "load_demand", lambda: {"models": {}, "feature_cols": []})
    # raw ratio at +1h would be 1000/100 = 10x -- must clamp to 1.5x, not apply as-is.
    monkeypatch.setattr(ml_forecast, "demand_band", lambda *a, **k: _FakeBand([100, 1000, 1000, 1000]))
    controller = _controller(use_ml_forecast=True)
    horizon = controller._project(_state(), _forecast())
    scaled = horizon.demand[1]["c1"][Tier.T2]
    assert scaled.essential_kw == pytest.approx(100.0 * 1.5)
    assert scaled.comfort_kw == pytest.approx(50.0 * 1.5)


def test_growth_ratio_clamped_to_0_5x_floor(monkeypatch):
    monkeypatch.setattr(ml_loader, "load_demand", lambda: {"models": {}, "feature_cols": []})
    # raw ratio at +1h would be 10/100 = 0.1x -- must clamp to 0.5x floor.
    monkeypatch.setattr(ml_forecast, "demand_band", lambda *a, **k: _FakeBand([100, 10, 10, 10]))
    controller = _controller(use_ml_forecast=True)
    horizon = controller._project(_state(), _forecast())
    scaled = horizon.demand[1]["c1"][Tier.T2]
    assert scaled.essential_kw == pytest.approx(100.0 * 0.5)


def test_bails_out_on_non_positive_band(monkeypatch):
    monkeypatch.setattr(ml_loader, "load_demand", lambda: {"models": {}, "feature_cols": []})
    monkeypatch.setattr(ml_forecast, "demand_band", lambda *a, **k: _FakeBand([100, -5, 100, 100]))
    controller = _controller(use_ml_forecast=True)
    state = _state()
    horizon = controller._project(state, _forecast())
    assert horizon.demand == (state.demand_by_cell,) * 4


def test_critical_tier_essential_kw_never_scaled(monkeypatch):
    """CRITICAL_TIERS' essential_kw (the life-safety floor) is never touched -- only comfort_kw
    moves for those tiers (item 10); a non-critical tier scales both."""
    assert Tier.T0 in CRITICAL_TIERS
    assert Tier.T1 in CRITICAL_TIERS
    non_critical = next(t for t in Tier if t not in CRITICAL_TIERS)

    monkeypatch.setattr(ml_loader, "load_demand", lambda: {"models": {}, "feature_cols": []})
    monkeypatch.setattr(ml_forecast, "demand_band", lambda *a, **k: _FakeBand([100, 150, 150, 150]))
    demand = {
        "c1": {
            Tier.T0: TierDemand(essential_kw=200.0, comfort_kw=20.0),
            non_critical: TierDemand(essential_kw=200.0, comfort_kw=20.0),
        }
    }
    controller = _controller(use_ml_forecast=True)
    horizon = controller._project(_state(demand), _forecast())
    scaled = horizon.demand[1]["c1"]

    assert scaled[Tier.T0].essential_kw == pytest.approx(200.0)  # unscaled
    assert scaled[Tier.T0].comfort_kw == pytest.approx(20.0 * 1.5)  # scaled
    assert scaled[non_critical].essential_kw == pytest.approx(200.0 * 1.5)  # scaled too
    assert scaled[non_critical].comfort_kw == pytest.approx(20.0 * 1.5)


def test_pv_forecast_flag_off_returns_zero_even_with_artifact(monkeypatch):
    from lumen_sim.domain import PV
    from lumen_sim.optim.controller import _Horizon

    monkeypatch.setattr(ml_loader, "load_pv", lambda: {"model": None, "feature_cols": []})
    pv = PV(id="pv1", cell_id="c1", capacity_kw=100.0)
    horizon = _Horizon((0.25,), ({},), (0.0,), (None,), (0,), (datetime(2026, 1, 15, tzinfo=UTC),))
    controller = _controller(use_ml_forecast=False)
    assert controller._pv_forecast_kw(pv, horizon) == (0.0,)
