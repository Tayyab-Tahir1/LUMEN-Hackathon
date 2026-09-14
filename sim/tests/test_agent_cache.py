"""`BudgetTracker` atomicity and `scenario_state_hash` key coverage (docs/briefs/S6-agent-fixes.md
#2 and #5). Never touches the network -- pure unit tests over `agent/cache.py`.
"""

from __future__ import annotations

import threading

import pytest

from lumen_sim.agent.cache import BudgetTracker, scenario_state_hash


def test_try_reserve_is_atomic_under_concurrent_threads():
    """S6 fix #2: FastAPI's sync route handlers run in a threadpool -- real OS threads sharing one
    `BudgetTracker`. `try_reserve` must serialize under its lock so concurrent reservations can never
    together exceed the usable cap, even though each thread's own "read spent+reserved, then write"
    would race without it. Deterministic: exactly `floor(cap / amount)` of 20 racing threads may
    succeed -- any more would prove the lock let two threads both see room for the same dollar."""
    tracker = BudgetTracker(cap_usd=1.0, demo_reserve_usd=0.0)
    outcomes: list[bool] = []
    lock = threading.Lock()

    def worker() -> None:
        ok = tracker.try_reserve(0.11)
        with lock:
            outcomes.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    successes = sum(outcomes)
    assert successes == 9  # floor(1.0 / 0.11) -- 9 * 0.11 = 0.99 fits, a 10th (1.10) does not
    assert tracker.reserved_usd == pytest.approx(successes * 0.11)
    assert tracker.reserved_usd <= tracker.usable_cap_usd + 1e-9


def test_reconcile_releases_the_reservation_and_books_the_actual_cost():
    tracker = BudgetTracker(cap_usd=1.0, demo_reserve_usd=0.0)
    assert tracker.try_reserve(0.5)

    tracker.reconcile(reserved_amount=0.5, actual_amount=0.3)

    assert tracker.reserved_usd == pytest.approx(0.0)
    assert tracker.spent_usd == pytest.approx(0.3)


def test_reconcile_on_a_failed_call_releases_the_reservation_with_nothing_spent():
    tracker = BudgetTracker(cap_usd=1.0, demo_reserve_usd=0.0)
    assert tracker.try_reserve(0.5)

    tracker.reconcile(reserved_amount=0.5, actual_amount=0.0)  # the call raised before returning

    assert tracker.reserved_usd == pytest.approx(0.0)
    assert tracker.spent_usd == pytest.approx(0.0)


def test_try_reserve_refuses_once_spent_plus_reserved_would_exceed_the_usable_cap():
    tracker = BudgetTracker(cap_usd=1.0, demo_reserve_usd=0.0)
    tracker.record(0.9)

    assert tracker.try_reserve(0.05) is True  # 0.9 + 0.05 = 0.95, still fits
    assert tracker.try_reserve(0.06) is False  # 0.95 + 0.06 > 1.0 -- refused, nothing reserved
    assert tracker.reserved_usd == pytest.approx(0.05)


def test_scenario_state_hash_distinguishes_different_messages_at_the_same_state():
    """S6 fix #5: the cache key must not ignore the user message -- two citizens in different cells
    (or the same cell asking different questions) must never collide on one cache entry."""
    base = ("tallinn_coldsnap", 16, "warning", "citizen")

    key_a = scenario_state_hash(*base, message="cell c1: is my power back on?")
    key_b = scenario_state_hash(*base, message="cell c9: is my power back on?")
    key_c = scenario_state_hash(*base, message="cell c1: where is the nearest shelter?")

    assert len({key_a, key_b, key_c}) == 3


def test_scenario_state_hash_defaults_to_no_message_for_backward_compatible_callers():
    key = scenario_state_hash("tallinn_coldsnap", 16, "warning", "watcher_raise_state")
    assert isinstance(key, str) and len(key) == 16
