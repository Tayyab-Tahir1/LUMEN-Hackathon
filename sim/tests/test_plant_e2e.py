"""End to end: an external SCADA process feeds Lumen over HTTP (docs/LIVE.md §4).

Two real processes -- `uvicorn` serving the Lumen API, and `scripts/scada_emulator.py` standing in
for a control room -- talking over HTTP on port 8123 (deliberately not 8000 or 3000, which the
demo stack uses). Lumen's side sees tagged numbers and nothing else: no `SimState`, no `Stepper`,
no shared memory. This is the "swap the simulator for a real system" claim, executed.

Marked `slow`: it starts two processes and solves the MILP on every tick.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from lumen_sim.engine.records import TickRecord

pytestmark = pytest.mark.slow

SIM_ROOT = Path(__file__).resolve().parents[1]
API_PORT = 8123  # not 8000 (API) or 3000 (web): this test must never collide with the demo stack
TOKEN = "e2e-plant-token"
TICKS = 8
FREEZE_FROM = 3
FREEZE_CELLS = 3
STARTUP_TIMEOUT_S = 90.0
RUN_TIMEOUT_S = 300.0


def _port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture(scope="module")
def api_process():
    if not _port_is_free(API_PORT):
        pytest.skip(f"port {API_PORT} is already in use")
    env = {**os.environ, "LUMEN_PLANT_TOKEN": TOKEN, "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "lumen_sim.api.app:app",
         "--host", "127.0.0.1", "--port", str(API_PORT), "--log-level", "warning"],
        cwd=SIM_ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    base = f"http://127.0.0.1:{API_PORT}"
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(f"API process exited early:\n{process.stdout.read()}")
        try:
            if httpx.get(f"{base}/health", timeout=2.0).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        process.kill()
        pytest.fail("API did not come up in time")
    yield base
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


@pytest.fixture(scope="module")
def emulated_session(api_process: str) -> dict:
    """Runs the emulator to completion against the live API and returns the session's final state."""
    env = {**os.environ, "LUMEN_PLANT_TOKEN": TOKEN, "PYTHONUNBUFFERED": "1"}
    emulator = subprocess.Popen(
        [sys.executable, str(SIM_ROOT / "scripts" / "scada_emulator.py"),
         "--api", api_process, "--scenario", "tallinn_coldsnap", "--controller", "lumen_milp",
         "--mode", "advisory", "--ticks", str(TICKS), "--accel", "900",
         "--cells", "8", "--freeze-from", str(FREEZE_FROM), "--freeze-cells", str(FREEZE_CELLS),
         "--ocpp-port", "0"],
        cwd=SIM_ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    session_id = None
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while time.monotonic() < deadline:
        line = emulator.stdout.readline()
        if not line:
            break
        if line.strip().startswith("{"):
            session_id = json.loads(line)["session_id"]
            break
    if session_id is None:
        emulator.kill()
        pytest.fail(f"emulator never announced a session:\n{emulator.stdout.read()}")

    deadline = time.monotonic() + RUN_TIMEOUT_S
    ticks = 0
    while time.monotonic() < deadline:
        status = httpx.get(f"{api_process}/plant/sessions/{session_id}", timeout=10.0).json()
        ticks = status["ticks_completed"]
        if ticks >= TICKS or status["status"] in ("completed", "failed"):
            break
        time.sleep(0.5)
    emulator.terminate()
    try:
        emulator.wait(timeout=15)
    except subprocess.TimeoutExpired:
        emulator.kill()

    return {
        "api": api_process,
        "session_id": session_id,
        "ticks": ticks,
        "status": httpx.get(f"{api_process}/plant/sessions/{session_id}", timeout=10.0).json(),
        "quality": httpx.get(f"{api_process}/plant/sessions/{session_id}/quality", timeout=10.0).json(),
        "commands": httpx.get(
            f"{api_process}/plant/sessions/{session_id}/commands?limit=1000", timeout=10.0
        ).json(),
        "log": emulator.stdout.read(),
    }


# --- the claims ---------------------------------------------------------------------------------


def test_an_external_process_drives_a_full_lumen_session(emulated_session):
    assert emulated_session["ticks"] >= TICKS, emulated_session["log"]
    assert emulated_session["status"]["plant_kind"] == "gateway"
    assert emulated_session["status"]["controller_name"] == "lumen_milp"
    assert emulated_session["status"]["error"] is None


def test_every_tick_is_a_valid_tickrecord_on_the_existing_route(emulated_session):
    api, session_id = emulated_session["api"], emulated_session["session_id"]

    for tick in range(TICKS):
        response = httpx.get(f"{api}/runs/{session_id}/ticks/{tick}", timeout=10.0)
        assert response.status_code == 200, response.text
        record = TickRecord.model_validate(response.json())
        assert record.tick == tick
        assert record.cells
        assert ("live_mode", "advisory") in {(a.kind, a.detail) for a in record.alerts}


def test_the_session_is_visible_to_the_ordinary_run_endpoint(emulated_session):
    api, session_id = emulated_session["api"], emulated_session["session_id"]
    run = httpx.get(f"{api}/runs/{session_id}", timeout=10.0).json()

    assert run["run_id"] == session_id
    assert run["controller_name"] == "lumen_milp"
    assert run["ticks_completed"] >= TICKS


def test_real_telemetry_reached_the_estimator(emulated_session):
    quality = emulated_session["quality"]

    assert quality["counts"]["good"] > 0
    sources = {row["source"] for row in quality["points"]}
    assert "telemetry" in sources


def test_a_frozen_feed_puts_its_cells_into_degraded_mode(emulated_session):
    quality = emulated_session["quality"]

    assert quality["degraded_cell_ids"], "the frozen feed should have degraded its cells"
    frozen = [row for row in quality["points"] if row["degrading"]]
    assert frozen
    assert {row["quality"] for row in frozen} <= {"stale", "missing", "substituted"}


def test_no_switching_command_was_ever_produced(emulated_session):
    commands = emulated_session["commands"]

    classes = {row["command_class"] for row in commands["commands"]}
    assert "switching" not in classes
    assert classes <= {"advisory", "der_setpoint"}


def test_shed_recommendations_went_to_the_operator_queue_as_advisories(emulated_session):
    commands = emulated_session["commands"]

    assert commands["counts"].get("advisory_only", 0) > 0
    assert all(
        row["status"] in ("advisory_only", "sent", "acknowledged", "rejected")
        for row in commands["commands"]
    )
