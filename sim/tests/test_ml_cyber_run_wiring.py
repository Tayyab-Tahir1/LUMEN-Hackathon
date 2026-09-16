"""S7 fix round 2 item 2: `inject_cyber_signals` (fix round 1) was written and unit-tested in
isolation (`test_ml_cyber_wiring.py`) but nothing on the real run path called it -- only its own
docstring referenced it. `api.runs._risk_signals_for` now wires it into both places a `Stepper`'s
`risk_signals_by_tick` is built (`build_stepper`, `wrap_for_risk`) for `cyber_scada` specifically,
whenever `sim/models/cyber_iforest.pkl` is present. Full-stack test over the real FastAPI app:
a `cyber_scada` run reaches >= Warning with a live `signal:security_cyber_indicator` present in the
tick's risk dict when the artifact exists, and still completes normally (today's scripted-ramp
behaviour, unchanged) when it does not."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.ml import loader as ml_loader

client = TestClient(app)

# CYBER_SCADA_LEAD_H (2h) * TICKS_PER_HOUR (4) -- matches test_api_risk.py's
# test_cyber_scada_run_shows_degraded_mode_and_site_local_islanding, the hazard's own trigger tick.
CYBER_SCADA_TRIGGER_TICK = 8


def setup_function() -> None:
    reset_rate_limits()


def _wait_for_run(run_id: str, timeout_s: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"/runs/{run_id}")
        body = r.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.1)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


def _run_cyber_scada_and_get_trigger_tick() -> dict:
    body = client.post(
        "/runs", json={
            "scenario_id": "cyber_scada", "controller_name": "tallinn_line_rotation", "max_ticks": 10,
        },
    ).json()
    status = _wait_for_run(body["run_id"])
    assert status["status"] == "completed"
    return client.get(f"/runs/{body['run_id']}/ticks/{CYBER_SCADA_TRIGGER_TICK}").json()


def test_cyber_scada_run_shows_live_anomaly_signal_when_artifact_present():
    if ml_loader.load_cyber() is None:
        pytest.skip("sim/models/cyber_iforest.pkl not present in this environment")
    at_trigger = _run_cyber_scada_and_get_trigger_tick()
    assert "signal:security_cyber_indicator" in at_trigger["risk"]
    assert at_trigger["risk"]["state"] >= 2.0  # >= Warning


def test_cyber_scada_run_still_completes_without_the_artifact(monkeypatch, tmp_path):
    monkeypatch.setattr(ml_loader, "CYBER_PATH", tmp_path / "missing.pkl")
    ml_loader.clear_cache()
    try:
        assert ml_loader.load_cyber() is None
        at_trigger = _run_cyber_scada_and_get_trigger_tick()
    finally:
        ml_loader.clear_cache()
    # Today's scripted `ramp_precursor` demo ramp, completely unaffected by this fix round.
    assert "signal:security_cyber_indicator" in at_trigger["risk"]
    assert at_trigger["risk"]["state"] >= 2.0
