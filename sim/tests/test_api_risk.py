"""API integration: risk states over a real run, degraded mode on cyber_scada, actions endpoint
(S4-fixes H2, tests list)."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits

client = TestClient(app)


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


def test_coldsnap_run_reaches_warning_before_blackout_and_beyond_at_it():
    # Blackout hits at tick 24 (6 h); 40 ticks covers well past it. A baseline keeps this fast.
    body = client.post(
        "/runs", json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 40,
        },
    ).json()
    status = _wait_for_run(body["run_id"])
    assert status["status"] == "completed"

    ticks = [client.get(f"/runs/{body['run_id']}/ticks/{t}").json() for t in range(40)]
    states = [t["risk"]["state"] for t in ticks]
    assert states[0] == 0.0  # normal
    assert any(s > 0.0 for s in states[:24]), "risk should escalate before the blackout tick"
    assert states[24] >= 3.0, "readiness or emergency at the blackout tick itself"


def test_cyber_scada_run_shows_degraded_mode_and_site_local_islanding():
    body = client.post(
        "/runs", json={
            "scenario_id": "cyber_scada", "controller_name": "lumen_milp", "max_ticks": 10,
        },
    ).json()
    status = _wait_for_run(body["run_id"], timeout_s=120.0)
    assert status["status"] == "completed"

    trigger_tick = 8  # CYBER_SCADA_LEAD_H (2h) * TICKS_PER_HOUR (4)
    at_trigger = client.get(f"/runs/{body['run_id']}/ticks/{trigger_tick}").json()
    assert at_trigger["risk"]["degraded_mode"] == 1.0
    before = client.get(f"/runs/{body['run_id']}/ticks/0").json()
    assert before["risk"]["degraded_mode"] == 0.0
    # `CyberDegradedController` falls back to the site-local baseline once degraded, even though
    # `lumen_milp` was requested -- the MILP never runs for this tick, so it has no plan to record.
    assert at_trigger["planned_vs_applied"] == []
    assert at_trigger["islanding_mode"] == "site_local"


def test_run_actions_endpoint_lists_proposals_at_current_risk_state():
    body = client.post(
        "/runs", json={
            "scenario_id": "tallinn_coldsnap", "controller_name": "tallinn_line_rotation", "max_ticks": 25,
        },
    ).json()
    _wait_for_run(body["run_id"])

    actions = client.get(f"/runs/{body['run_id']}/actions").json()
    assert isinstance(actions, list)
    assert all(a["autonomy"] in ("L0", "L1", "L2") for a in actions)  # never L3
    assert all(not a["decided"] for a in actions)

    if actions:
        decide = client.post(
            f"/runs/{body['run_id']}/actions",
            json={"action_id": actions[0]["action_id"], "decision": "approved", "tick": 24},
        )
        assert decide.status_code == 200
        actions_after = client.get(f"/runs/{body['run_id']}/actions").json()
        decided = {a["action_id"]: a["decided"] for a in actions_after}
        assert decided[actions[0]["action_id"]] is True
