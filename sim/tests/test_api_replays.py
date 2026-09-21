"""FastAPI layer: S8 replays (`POST /replays`, `GET /replays`, `GET /replays/{id}`, docs/API.md).

Bug-fix regression coverage (Lumen supervisor fable): `GET /replays/{id}` must never solve inside
the request thread, `POST /replays` must return immediately regardless of cache state, and the API
must stay responsive (`/health`) while a replay computes.

Bug-fix regression coverage (Opus review, docs/briefs/S8-sim-fixes.md CRITICAL #1): a background
job thread that outlives its test must never reach the *real* `sim/data/replays/` cache directory
or run a *real* engine solve. Every test here patches the route module's `replay_manager` with a
freshly constructed `ReplayManager(cache_dir=tmp_path, compute_controller=<fake>)` -- both injected
at construction, so a leaked thread (bound to that specific manager instance via
`threading.Thread(target=self._execute, ...)`) can only ever use the tmp dir and the fake,
regardless of what `routes_replays.replay_manager` points to by the time the thread wakes up. Each
test also joins every job thread it spawned at teardown, as defence in depth (and so this file
never leaves a background thread running past its own test session)."""

from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from lumen_sim.api import routes_replays as routes_replays_module
from lumen_sim.api.app import app
from lumen_sim.api.rate_limit import reset_rate_limits
from lumen_sim.api.replays import ReplayManager, write_cache
from lumen_sim.api.routes_runs import manager as run_manager

client = TestClient(app)


def _fake_controller_result(preset, controller_name: str) -> dict:
    return {
        "controller_name": controller_name,
        "kpis": {
            "survival_hours_by_tier": {"T0D": 10.0, "T1": 5.0},
            "essential_served_kwh_by_tier": {"T0D": 100.0, "T1": 40.0},
            "essential_shed_kwh_by_tier": {"T0D": 0.0, "T1": 10.0},
            "comfort_served_kwh_by_tier": {"T0D": 0.0, "T1": 20.0},
            "comfort_shed_kwh_by_tier": {"T0D": 0.0, "T1": 5.0},
            "people_hours_sheltered": 100.0,
            "cost_eur": 1_000.0,
            "fuel_cost_eur": 250.0,
            "unserved_essential_value_eur": 700.0,
            "unserved_comfort_value_eur": 50.0,
            "unserved_comfort_value_eur_sensitivity": {"0.05": 25.0, "0.1": 50.0, "0.25": 125.0},
            "unserved_value_eur": 750.0,
            "ev_owner_earnings_eur": 30.0,
            "diesel_co2_kg": 200.0,
        },
        "series": [],
    }


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    reset_rate_limits()
    yield


@pytest.fixture
def isolated_replays(tmp_path, monkeypatch):
    manager = ReplayManager(run_manager, cache_dir=tmp_path, compute_controller=_fake_controller_result)
    monkeypatch.setattr(routes_replays_module, "replay_manager", manager)

    def set_compute(fn):
        manager._compute_controller = fn

    manager.set_compute = set_compute  # test-only convenience, not part of the real API
    yield manager
    for replay in manager._jobs.values():
        if replay.thread is not None:
            replay.thread.join(timeout=5.0)


def test_get_unknown_preset_is_404(isolated_replays):
    r = client.get("/replays/not_a_real_preset")
    assert r.status_code == 404


def test_get_uncached_preset_before_any_post_is_404_and_fast(isolated_replays):
    t0 = time.monotonic()
    r = client.get("/replays/aging_cable")
    elapsed = time.monotonic() - t0
    assert r.status_code == 404
    assert elapsed < 0.2, f"GET on an uncached preset took {elapsed:.3f}s -- must never solve"


def test_post_returns_immediately_even_on_a_cache_miss(isolated_replays):
    t0 = time.monotonic()
    r = client.post("/replays", json={"preset_id": "aging_cable"})
    elapsed = time.monotonic() - t0
    assert r.status_code == 200
    assert elapsed < 0.2, f"POST /replays took {elapsed:.3f}s -- must never block on the compute"
    body = r.json()
    assert body["replay_id"] == "aging_cable"
    assert body["status"] in ("pending", "running")


def test_post_unknown_preset_is_400(isolated_replays):
    r = client.post("/replays", json={"preset_id": "not_a_real_preset"})
    assert r.status_code == 400


def test_get_while_running_returns_202_with_progress_and_never_blocks(isolated_replays):
    def slow_fake(preset, controller_name):
        time.sleep(0.3)
        return _fake_controller_result(preset, controller_name)

    isolated_replays.set_compute(slow_fake)
    client.post("/replays", json={"preset_id": "aging_cable"})

    t0 = time.monotonic()
    r = client.get("/replays/aging_cable")
    elapsed = time.monotonic() - t0
    assert r.status_code == 202
    assert elapsed < 0.2, f"GET while running took {elapsed:.3f}s -- must never block"
    body = r.json()
    assert body["replay_id"] == "aging_cable"
    assert body["status"] in ("pending", "running")
    assert 0.0 <= body["progress"] < 1.0


def test_get_returns_full_payload_once_completed(isolated_replays):
    client.post("/replays", json={"preset_id": "aging_cable"})
    deadline = time.monotonic() + 10.0
    body = None
    while time.monotonic() < deadline:
        r = client.get("/replays/aging_cable")
        if r.status_code == 200:
            body = r.json()
            break
        time.sleep(0.02)
    assert body is not None, "replay never reached completed within 10s"
    assert body["preset_id"] == "aging_cable"
    assert "narrative" in body and "as_happened" in body and "with_lumen" in body and "deltas" in body
    assert body["schema_version"] == 2


def test_failed_job_is_retried_on_the_next_post(isolated_replays):
    def always_fails(preset, controller_name):
        raise RuntimeError("synthetic failure")

    isolated_replays.set_compute(always_fails)
    client.post("/replays", json={"preset_id": "aging_cable"})
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        r = client.get("/replays/aging_cable")
        if r.status_code == 500:
            break
        time.sleep(0.02)
    else:
        raise AssertionError("job never reached failed within 5s")

    # Retry: swap in a working compute fn, POST again -- must not stay stuck as "failed" forever.
    isolated_replays.set_compute(_fake_controller_result)
    r = client.post("/replays", json={"preset_id": "aging_cable"})
    assert r.json()["status"] in ("pending", "running")
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        r = client.get("/replays/aging_cable")
        if r.status_code == 200:
            break
        time.sleep(0.02)
    else:
        raise AssertionError("retried job never completed within 5s")


def test_post_is_idempotent_reuses_in_flight_job(isolated_replays):
    def slow_fake(preset, controller_name):
        time.sleep(0.3)
        return _fake_controller_result(preset, controller_name)

    isolated_replays.set_compute(slow_fake)
    r1 = client.post("/replays", json={"preset_id": "aging_cable"})
    r2 = client.post("/replays", json={"preset_id": "aging_cable"})
    assert r1.json()["status"] == r2.json()["status"]
    assert len(isolated_replays._jobs) == 1


def test_get_replay_on_a_completed_cache_hit_never_starts_a_new_job(isolated_replays, tmp_path):
    def must_not_run(*args, **kwargs):
        raise AssertionError("GET must never solve")

    isolated_replays.set_compute(must_not_run)
    write_cache("aging_cable", {"preset_id": "aging_cable", "fake": True}, tmp_path)

    r = client.get("/replays/aging_cable")
    assert r.status_code == 200
    assert r.json()["preset_id"] == "aging_cable"
    assert r.json()["fake"] is True


def test_stale_cache_version_is_treated_as_a_miss(isolated_replays, tmp_path):
    (tmp_path / "aging_cable.json").write_text(
        '{"preset_id": "aging_cable", "schema_version": 1, "inputs_hash": "stale"}'
    )
    r = client.get("/replays/aging_cable")
    assert r.status_code == 404  # not served as if it were a valid cached replay


def test_corrupt_cache_file_is_treated_as_a_miss(isolated_replays, tmp_path):
    (tmp_path / "aging_cable.json").write_text("{not valid json")
    r = client.get("/replays/aging_cable")
    assert r.status_code == 404


def test_list_replays_reflects_disk_cache_flag(isolated_replays, tmp_path):
    write_cache("aging_cable", {"preset_id": "aging_cable"}, tmp_path)
    r = client.get("/replays")
    assert r.status_code == 200
    entries = {e["preset_id"]: e["cached"] for e in r.json()}
    assert entries["aging_cable"] is True
    assert entries["tallinn_coldsnap"] is False


def test_api_stays_responsive_while_a_replay_computes(isolated_replays):
    def slow_fake(preset, controller_name):
        time.sleep(0.5)
        return _fake_controller_result(preset, controller_name)

    isolated_replays.set_compute(slow_fake)
    client.post("/replays", json={"preset_id": "aging_cable"})

    t0 = time.monotonic()
    r = client.get("/health")
    elapsed = time.monotonic() - t0
    assert r.status_code == 200
    assert elapsed < 0.2, f"/health took {elapsed:.3f}s while a replay was running"


def test_replay_manager_shares_the_run_managers_semaphore_and_has_its_own_dedicated_one():
    manager = ReplayManager(run_manager)
    assert manager._run_semaphore is run_manager.semaphore
    # Dedicated 1-permit semaphore (Opus review HIGH #7): a second acquire must block until the
    # first is released, so two replays can never both hold a shared-cap slot at once.
    assert manager._replay_semaphore.acquire(timeout=0.0)
    assert not manager._replay_semaphore.acquire(timeout=0.0)
    manager._replay_semaphore.release()


def test_inputs_hash_changes_when_the_tallinn_pack_changes(tmp_path, monkeypatch):
    """S8 pilot fix round 2 item 7: `_inputs_hash` used to ignore the city pack entirely -- a
    Tallinn `sites.geojson`/`cells.geojson`/`edges.json` edit left every cached replay looking
    fresh (`schema_version`/`inputs_hash` unchanged) even though the underlying city had changed.
    Isolated to a fake pack directory so this never touches the real committed `sim/data/tallinn/`.
    """
    import lumen_sim.api.replays as replays_module

    tallinn_dir = tmp_path / "tallinn"
    tallinn_dir.mkdir()
    for name in ("sites.geojson", "cells.geojson", "edges.json"):
        (tallinn_dir / name).write_text("[]")

    monkeypatch.setattr(replays_module, "SNAPSHOT_DIR", tmp_path)
    replays_module._tallinn_pack_fingerprint.cache_clear()
    try:
        before = replays_module._inputs_hash("aging_cable")
        (tallinn_dir / "sites.geojson").write_text('["a site changed"]')
        replays_module._tallinn_pack_fingerprint.cache_clear()
        after = replays_module._inputs_hash("aging_cable")
        assert before != after
    finally:
        replays_module._tallinn_pack_fingerprint.cache_clear()


def test_two_concurrent_replays_never_both_hold_a_shared_slot(tmp_path):
    # Regression for the starvation bug: with MAX_CONCURRENT_RUNS=2, two simultaneous replay jobs
    # must not be able to take both slots -- the dedicated semaphore limits replays to one at a
    # time regardless of how many total slots exist.
    gate = threading.Event()

    def blocking_fake(preset, controller_name):
        gate.wait(timeout=5.0)
        return _fake_controller_result(preset, controller_name)

    manager = ReplayManager(run_manager, cache_dir=tmp_path, compute_controller=blocking_fake)
    r1 = manager.get_or_start("aging_cable")
    time.sleep(0.05)
    r2 = manager.get_or_start("tallinn_coldsnap")
    time.sleep(0.2)
    assert r1.status == "running"
    assert r2.status in ("pending", "queued")  # blocked behind the dedicated 1-permit semaphore
    gate.set()
    for r in (r1, r2):
        if r.thread is not None:
            r.thread.join(timeout=5.0)
