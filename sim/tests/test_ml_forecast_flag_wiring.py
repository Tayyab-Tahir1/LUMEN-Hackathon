"""S7 fix round 2 item 1: `LUMEN_ML_FORECAST=1` was only a comment in `optim/controller.py` --
nothing read it. `api.runs._ml_forecast_enabled()` now reads it at call time, and
`RunManager._execute` sets `use_ml_forecast=True` on a run's `MilpController` when it's truthy.
Uses `test_run_manager_limits.py`'s pattern of monkeypatching `build_stepper`/`compute_kpis` so this
never actually invokes the MILP solver."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from lumen_sim.api import registry
from lumen_sim.api import runs as runs_module
from lumen_sim.api.registry import build_context
from lumen_sim.api.runs import RunManager
from lumen_sim.optim.controller import MilpController

FAST_SCENARIO = "tallinn_coldsnap"
LUMEN_MILP_NAME = registry.LUMEN_CONTROLLER_NAME


class _ImmediateStepper:
    def run(self, controller, n_ticks, on_tick=None):
        return SimpleNamespace(to_dict=lambda: {})


def _wait_until(predicate, timeout_s: float = 5.0, interval_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return predicate()


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, False),
        ("", False),
        ("0", False),
        ("false", False),
        ("no", False),
        ("1", True),
        ("true", True),
        ("TRUE", True),
        ("on", True),
        ("yes", True),
    ],
)
def test_ml_forecast_enabled_reads_env_at_call_time(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("LUMEN_ML_FORECAST", raising=False)
    else:
        monkeypatch.setenv("LUMEN_ML_FORECAST", value)
    assert runs_module._ml_forecast_enabled() is expected


def _fake_controller_and_manager(monkeypatch) -> tuple[MilpController, RunManager]:
    ctx = build_context(FAST_SCENARIO)
    controller = MilpController(city=ctx.city)
    monkeypatch.setattr(runs_module, "build_controller", lambda name, ctx: controller)
    monkeypatch.setattr(runs_module, "wrap_for_risk", lambda controller, ctx, n_ticks: controller)
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _ImmediateStepper())
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})
    return controller, RunManager()


def test_execute_flips_use_ml_forecast_on_when_env_set(monkeypatch):
    monkeypatch.setenv("LUMEN_ML_FORECAST", "1")
    controller, manager = _fake_controller_and_manager(monkeypatch)
    run = manager.create(FAST_SCENARIO, LUMEN_MILP_NAME, max_ticks=1)
    assert _wait_until(lambda: run.status in ("completed", "failed"))
    assert run.status == "completed"
    assert controller.use_ml_forecast is True


def test_execute_leaves_use_ml_forecast_off_when_env_unset(monkeypatch):
    monkeypatch.delenv("LUMEN_ML_FORECAST", raising=False)
    controller, manager = _fake_controller_and_manager(monkeypatch)
    run = manager.create(FAST_SCENARIO, LUMEN_MILP_NAME, max_ticks=1)
    assert _wait_until(lambda: run.status in ("completed", "failed"))
    assert run.status == "completed"
    assert controller.use_ml_forecast is False


def test_execute_never_sets_use_ml_forecast_on_a_non_milp_controller(monkeypatch):
    """A baseline controller has no `use_ml_forecast` attribute at all -- `is_milp` must gate the
    assignment, or this would raise `AttributeError` (baselines are plain, unrelated classes)."""
    monkeypatch.setenv("LUMEN_ML_FORECAST", "1")
    baseline = object()  # anything that is not a MilpController
    monkeypatch.setattr(runs_module, "build_controller", lambda name, ctx: baseline)
    monkeypatch.setattr(runs_module, "wrap_for_risk", lambda controller, ctx, n_ticks: controller)
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _ImmediateStepper())
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})
    manager = RunManager()
    run = manager.create(FAST_SCENARIO, "tallinn_line_rotation", max_ticks=1)
    assert _wait_until(lambda: run.status in ("completed", "failed"))
    assert run.status == "completed"
    assert not hasattr(baseline, "use_ml_forecast")
