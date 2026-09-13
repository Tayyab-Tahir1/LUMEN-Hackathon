"""M1: RunManager concurrency cap (Semaphore(2)) and in-memory run cap (MAX_RUNS=20, evicting only
completed/failed runs). Uses a fake blocking stepper so concurrency behaviour is deterministic
instead of racing against real MILP/stepper wall-clock time."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from lumen_sim.api import runs as runs_module
from lumen_sim.api.runs import RunManager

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
