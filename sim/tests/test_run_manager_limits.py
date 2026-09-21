"""M1: RunManager concurrency cap (Semaphore(2)) and in-memory run cap (MAX_RUNS=20, evicting only
completed/failed runs), plus the TTL reaper and DELETE-releases-the-slot hygiene. Uses a fake
blocking stepper so concurrency behaviour is deterministic instead of racing against real
MILP/stepper wall-clock time."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from lumen_sim.api import runs as runs_module
from lumen_sim.api.runs import Run, RunManager

FAST_SCENARIO = "tallinn_coldsnap"
FAST_CONTROLLER = "tallinn_line_rotation"


class _BlockingStepper:
    """Stands in for a real `Stepper`: blocks in `run()` until `gate` is set, so a test can control
    exactly when a run's background thread "finishes" its work."""

    def __init__(self, gate: threading.Event) -> None:
        self._gate = gate

    def run(self, controller, n_ticks, on_tick=None):
        self._gate.wait(timeout=10.0)
        return SimpleNamespace(to_dict=lambda: {})


def _wait_until(predicate, timeout_s: float = 5.0, interval_s: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval_s)
    return predicate()


def test_run_manager_caps_concurrent_execution_at_two(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _BlockingStepper(gate))
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})

    manager = RunManager()
    created = [manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1) for _ in range(3)]

    assert _wait_until(lambda: sum(r.status == "running" for r in created) == 2)
    # the 3rd run was accepted immediately (create() returned) but its thread is still waiting on
    # the semaphore, so it must not have started real work yet
    assert created[2].status == "pending"
    assert sum(r.status == "running" for r in created) == 2

    gate.set()
    assert _wait_until(lambda: all(r.status == "completed" for r in created))
    assert all(r.error is None for r in created)


def test_create_returns_immediately_even_when_at_concurrency_cap(monkeypatch):
    """POST /runs (via manager.create) must not block the caller even when 2 runs are already
    occupying the semaphore -- only the run's own background thread waits."""
    gate = threading.Event()
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _BlockingStepper(gate))
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})

    manager = RunManager()
    manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: sum(r.status == "running" for r in manager._runs.values()) == 2)

    start = time.monotonic()
    third = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    elapsed = time.monotonic() - start
    assert elapsed < 1.0
    assert third.status == "pending"

    gate.set()
    assert _wait_until(lambda: third.status == "completed")


def test_max_runs_evicts_oldest_completed_run(monkeypatch):
    monkeypatch.setattr(runs_module, "MAX_RUNS", 3)
    manager = RunManager()

    ids = []
    for _ in range(3):
        run = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
        ids.append(run.id)
        assert _wait_until(lambda r=run: r.status in ("completed", "failed"))

    fourth = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: fourth.status in ("completed", "failed"))

    assert manager.get(ids[0]) is None  # oldest completed run evicted to make room
    assert manager.get(ids[1]) is not None
    assert manager.get(ids[2]) is not None
    assert manager.get(fourth.id) is not None
    assert len(manager._runs) <= 3


def test_register_adopts_a_run_this_manager_did_not_create():
    # docs/LIVE.md §7 item 3: plant.session publishes a live plant session as a Run this way.
    manager = RunManager()
    adopted = Run(id="external-1", scenario_id=FAST_SCENARIO, controller_name="external",
                  n_ticks=1, status="running")
    manager.register(adopted)
    assert manager.get("external-1") is adopted


def test_register_respects_max_runs_eviction(monkeypatch):
    monkeypatch.setattr(runs_module, "MAX_RUNS", 2)
    manager = RunManager()
    old_completed = Run(id="r1", scenario_id=FAST_SCENARIO, controller_name="x", n_ticks=1,
                        status="completed", created_at=datetime.now(UTC) - timedelta(minutes=5))
    still_running = Run(id="r2", scenario_id=FAST_SCENARIO, controller_name="x", n_ticks=1,
                        status="running")
    manager.register(old_completed)
    manager.register(still_running)

    new_run = Run(id="r3", scenario_id=FAST_SCENARIO, controller_name="x", n_ticks=1, status="pending")
    manager.register(new_run)

    assert manager.get("r1") is None  # oldest completed run evicted to make room
    assert manager.get("r2") is not None  # still running -- never evicted
    assert manager.get("r3") is not None
    assert len(manager._runs) <= 2


def test_max_runs_never_evicts_a_pending_or_running_run(monkeypatch):
    monkeypatch.setattr(runs_module, "MAX_RUNS", 2)
    gate = threading.Event()
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _BlockingStepper(gate))
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})

    manager = RunManager()
    r1 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    r2 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: r1.status == "running" and r2.status == "running")

    # a 3rd create with both existing runs still live must not evict either of them, even though
    # that means the registry briefly holds 3 runs (over MAX_RUNS=2) -- never evict live work
    r3 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert manager.get(r1.id) is not None
    assert manager.get(r2.id) is not None
    assert manager.get(r3.id) is not None

    gate.set()
    assert _wait_until(lambda: all(r.status == "completed" for r in (r1, r2, r3)))


def test_delete_removes_a_run(monkeypatch):
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})
    manager = RunManager()
    run = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: run.status in ("completed", "failed"))
    assert manager.delete(run.id) is True
    assert manager.get(run.id) is None


def test_delete_unknown_run_returns_false():
    manager = RunManager()
    assert manager.delete("does-not-exist") is False


def test_max_concurrent_runs_and_run_ttl_are_configurable_via_env():
    """Both are read once at import time (module-level constants, docs/API.md "Run registry
    limits") -- checked in a subprocess so this test never mutates the live `lumen_sim.api.runs`
    module every other test in this file/session shares (including `routes_runs.manager`'s
    module-level `RunManager()` singleton)."""
    script = (
        "import os; "
        "os.environ['LUMEN_MAX_CONCURRENT_RUNS'] = '5'; "
        "os.environ['LUMEN_RUN_TTL_MIN'] = '10'; "
        "from lumen_sim.api import runs as m; "
        "print(m.MAX_CONCURRENT_RUNS, m.RUN_TTL_MIN)"
    )
    sim_root = Path(__file__).resolve().parents[1]  # sim/ -- so `import lumen_sim` resolves
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True, cwd=sim_root,
    )
    assert result.stdout.split() == ["5", "10.0"]


def test_creating_a_third_run_at_concurrency_two_leaves_it_pending_and_deleting_one_starts_it(
    monkeypatch,
):
    """The exact scenario docs/API.md's "Run registry limits" describes: two runs occupy both
    concurrency slots, a third is created and stays `pending`, and `DELETE /runs/{id}` on one of
    the running two immediately frees its slot for the pending run to start."""
    gate = threading.Event()
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _BlockingStepper(gate))
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})

    manager = RunManager()
    r1 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    r2 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: r1.status == "running" and r2.status == "running")

    r3 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert r3.status == "pending"

    assert manager.delete(r1.id) is True
    assert manager.get(r1.id) is None
    assert _wait_until(lambda: r3.status == "running")

    gate.set()
    assert _wait_until(lambda: r2.status == "completed" and r3.status == "completed")


def test_reap_stale_drops_old_completed_runs(monkeypatch):
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})
    manager = RunManager()
    run = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: run.status == "completed")
    run.last_accessed_at = datetime.now(UTC) - timedelta(minutes=runs_module.RUN_TTL_MIN + 1)

    assert manager.reap_stale() == 1
    assert manager.get(run.id) is None


def test_reap_stale_leaves_fresh_completed_runs_alone(monkeypatch):
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})
    manager = RunManager()
    run = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: run.status == "completed")

    assert manager.reap_stale() == 0
    assert manager.get(run.id) is not None


def test_reap_stale_cancels_old_pending_runs_before_they_ever_start(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _BlockingStepper(gate))
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})
    monkeypatch.setattr(runs_module, "MAX_CONCURRENT_RUNS", 1)

    manager = RunManager()
    r1 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: r1.status == "running")

    r2 = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert r2.status == "pending"
    r2.last_accessed_at = datetime.now(UTC) - timedelta(minutes=runs_module.RUN_TTL_MIN + 1)

    assert manager.reap_stale() == 1
    assert manager.get(r2.id) is None

    # r2's background thread must notice the cancellation and give up -- never flip to "running",
    # even once r1 finishes and its slot becomes free.
    gate.set()
    assert _wait_until(lambda: r1.status == "completed")
    time.sleep(runs_module._SEMAPHORE_POLL_S * 3)
    assert r2.status == "pending"


def test_reap_stale_never_touches_a_running_run(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(runs_module, "build_stepper", lambda ctx, n_ticks: _BlockingStepper(gate))
    monkeypatch.setattr(runs_module, "compute_kpis", lambda **kwargs: {})

    manager = RunManager()
    run = manager.create(FAST_SCENARIO, FAST_CONTROLLER, max_ticks=1)
    assert _wait_until(lambda: run.status == "running")
    run.last_accessed_at = datetime.now(UTC) - timedelta(minutes=runs_module.RUN_TTL_MIN + 1)

    assert manager.reap_stale() == 0
    assert manager.get(run.id) is not None

    gate.set()
    assert _wait_until(lambda: run.status == "completed")
