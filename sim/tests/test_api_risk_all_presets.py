"""API integration: every case-library preset's risk timeline escalates to the expected severity
at its own hazard tick, with readiness actions available once Readiness is reached
(docs/briefs/S4-fixes.md follow-up: lviv_strike previously never left `normal`).

Every preset runs its own `current_practice_baseline` controller (fast, no MILP solve) for just
past its hazard tick -- this test cares about `TickRecord.risk`, not KPIs.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.data.loaders import load_city
from lumen_sim.scenarios.assets import augment_with_synthetic_assets
from lumen_sim.scenarios.library import PRESETS

client = TestClient(app)
CITY = augment_with_synthetic_assets(load_city("tallinn"))

# `estlink_import_cap`'s only precursor is an import-capacity-loss signal with no cell hazard at
# all -- docs/briefs/S4-fixes.md caps this family at Readiness, one rung below a preset with an
# actual physical outage, which always escalates all the way to Emergency.
IMPORT_CAP_PRESETS = frozenset({"estlink_import_cap"})

_WARNING = 2.0
_READINESS = 3.0
_EMERGENCY = 4.0


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    reset_rate_limits()
    yield


def _wait_for_run(run_id: str, timeout_s: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"/runs/{run_id}")
        body = r.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.1)
    raise TimeoutError(f"run {run_id} did not finish within {timeout_s}s")


@pytest.mark.parametrize("preset_id", sorted(PRESETS))
def test_preset_risk_reaches_expected_severity_at_its_hazard_tick(preset_id):
    preset = PRESETS[preset_id]
    built = preset.build(CITY)
    trigger_tick = built.hazard_events[0].trigger_tick if built.hazard_events else 0
    max_ticks = max(trigger_tick + 4, 4)

    body = client.post(
        "/runs",
        json={
            "scenario_id": preset_id, "controller_name": preset.current_practice_baseline,
            "max_ticks": max_ticks,
        },
    ).json()
    status = _wait_for_run(body["run_id"], timeout_s=90.0)
    assert status["status"] == "completed", status.get("error")

    ticks = [client.get(f"/runs/{body['run_id']}/ticks/{t}").json() for t in range(max_ticks)]
    states = [t["risk"]["state"] for t in ticks]

    if trigger_tick > 0:
        assert any(s >= _WARNING for s in states[:trigger_tick]), (
            f"{preset_id}: risk never reached Warning before its hazard tick {trigger_tick}: {states}"
        )

    expected = _READINESS if preset_id in IMPORT_CAP_PRESETS else _EMERGENCY
    assert states[trigger_tick] == expected, (
        f"{preset_id}: expected state {expected} at hazard tick {trigger_tick}, got {states[trigger_tick]}"
    )

    if states[trigger_tick] >= _READINESS:
        actions = client.get(f"/runs/{body['run_id']}/actions").json()
        assert actions, f"{preset_id}: no readiness actions at Readiness+ (state {states[trigger_tick]})"
